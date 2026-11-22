"""Executive Producer Human-in-the-Loop Mode (Option 3).

Enables stateful, turn-by-turn collaboration with review gates:
1. Technical Constraints (Prompt Director)
2. Directorial Brief Gate (Executive Producer can approve or issue notes)
3. Pitch & Treatment Gate (Executive Producer can approve casting & beats or revise)
4. Directorial Notes Gate (Executive Producer can tweak actor performance mandates)
5. Screenplay Draft Gate (Executive Producer can approve Hollywood script or edit)
6. Shot Blueprint Gate (Executive Producer can adjust lenses, lighting, framing)
7. Final Greenlight (Master Production Bundle compiled and ready for GPU dispatch)
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .adapters import screenplay_to_original_story, screenplay_to_reel_spec
from .director import DirectorAgent
from .models import (
    CollaborationTranscript,
    CollaborationTurn,
    DirectorialBrief,
    DirectorialNotes,
    ProductionPackage,
    RawCopyInput,
    Screenplay,
    ShotBlueprint,
    ScriptTreatment,
    TargetFormat,
)
from .presentation import (
    format_courier_screenplay,
    format_executive_presentation,
    format_fountain_screenplay,
)
from .prompt_director import PromptDirectorAgent
from .prompt_director_models import MasterProductionAssetBundle, TechnicalConstraints
from .scriptwriter import ScriptwriterAgent

log = logging.getLogger("panelflow.script_director.interactive_session")


class ProducerGate(str, Enum):
    INITIAL = "initial"
    CONSTRAINTS = "constraints"
    BRIEF = "brief"
    TREATMENT = "treatment"
    DIRECTORIAL_NOTES = "directorial_notes"
    SCREENPLAY = "screenplay"
    BLUEPRINT = "blueprint"
    GREENLIT = "greenlit"


class InteractiveSessionState(BaseModel):
    session_id: str
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    current_gate: ProducerGate = ProducerGate.INITIAL
    next_expected_action: str = "submit_raw_copy"
    raw_input: RawCopyInput
    constraints: Optional[TechnicalConstraints] = None
    brief: Optional[DirectorialBrief] = None
    treatment: Optional[ScriptTreatment] = None
    directorial_notes: Optional[DirectorialNotes] = None
    screenplay: Optional[Screenplay] = None
    blueprint: Optional[List[ShotBlueprint]] = None
    compiled_bundle: Optional[Dict[str, Any]] = None
    turns: List[CollaborationTurn] = Field(default_factory=list)
    producer_history: List[Dict[str, Any]] = Field(default_factory=list)
    is_complete: bool = False
    production_package: Optional[ProductionPackage] = None


class ExecutiveProducerSessionManager:
    """Manages stateful interactive human-in-the-loop sessions."""

    def __init__(
        self,
        storage_dir: Optional[Path] = None,
        scriptwriter: Optional[ScriptwriterAgent] = None,
        director: Optional[DirectorAgent] = None,
        prompt_director: Optional[PromptDirectorAgent] = None,
    ) -> None:
        self.storage_dir = storage_dir or Path(r"output/producer_sessions")
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.scriptwriter = scriptwriter or ScriptwriterAgent()
        self.director = director or DirectorAgent()
        self.prompt_director = prompt_director or PromptDirectorAgent()
        self._sessions: Dict[str, InteractiveSessionState] = {}

    def start_session(
        self,
        raw_copy: str,
        target_format: str = "cinematic_short_film",
        genre: Optional[str] = None,
        visual_style: Optional[str] = None,
        target_duration_s: float = 30.0,
        session_id: Optional[str] = None,
    ) -> InteractiveSessionState:
        """Initializes a new interactive session and executes Turn 1 & 2 up to the Brief Gate."""
        sess_id = session_id or f"prod_{uuid.uuid4().hex[:10]}"
        raw_input = RawCopyInput(
            raw_copy=raw_copy,
            target_format=target_format,  # type: ignore[arg-type]
            genre=genre,
            visual_style=visual_style,
            target_duration_s=target_duration_s,
        )

        turns: List[CollaborationTurn] = []

        # Turn 1: Prompt Director Technical Constraints
        constraints = self.prompt_director.establish_constraints(raw_input)
        turn_1 = CollaborationTurn(
            turn_number=1,
            sender="prompt_director",
            recipient="director",
            stage="technical_constraints",
            summary=(
                f"Prompt Director established technical constraints: "
                f"Image={constraints.image_engine.value}, Video={constraints.video_engine.value}, "
                f"Voice={constraints.voice_engine.value} ({constraints.words_per_second_ceiling} WPS ceiling)."
            ),
            content_payload=constraints.model_dump(),
        )
        turns.append(turn_1)

        # Turn 2: Director Brief
        brief = self.director.create_brief(raw_input)
        turn_2 = CollaborationTurn(
            turn_number=2,
            sender="director",
            recipient="executive_producer",
            stage="directorial_brief",
            summary=f"Director pitched Directorial Brief: '{brief.title}' ({brief.genre}). Theme: {brief.theme}.",
            content_payload={
                "title": brief.title,
                "high_concept": brief.high_concept,
                "theme": brief.theme,
                "aspect_ratio": brief.aspect_ratio,
                "color_palette": brief.color_palette,
                "vision": brief.directorial_vision_statement,
            },
        )
        turns.append(turn_2)

        state = InteractiveSessionState(
            session_id=sess_id,
            current_gate=ProducerGate.BRIEF,
            next_expected_action="review_brief",
            raw_input=raw_input,
            constraints=constraints,
            brief=brief,
            turns=turns,
            is_complete=False,
        )
        self._persist(state)
        return state

    def get_session(self, session_id: str) -> InteractiveSessionState:
        """Retrieves session from memory or disk."""
        if session_id in self._sessions:
            return self._sessions[session_id]
        path = self.storage_dir / f"{session_id}.json"
        if not path.exists():
            raise KeyError(f"Interactive producer session '{session_id}' not found.")
        state = InteractiveSessionState.model_validate_json(path.read_text(encoding="utf-8"))
        self._sessions[session_id] = state
        return state

    def advance_gate(
        self,
        session_id: str,
        producer_notes: Optional[str] = None,
        overrides: Optional[Dict[str, Any]] = None,
    ) -> InteractiveSessionState:
        """Approves the current gate with optional executive notes, and triggers the next agent."""
        state = self.get_session(session_id)
        if state.is_complete:
            return state

        now = time.time()
        state.updated_at = now
        notes_str = (producer_notes or "").strip()
        overrides_dict = overrides or {}

        if notes_str:
            state.producer_history.append({
                "gate": state.current_gate.value,
                "timestamp": now,
                "notes": notes_str,
                "overrides": overrides_dict,
            })

        # Gate-specific transitions
        if state.current_gate == ProducerGate.BRIEF:
            # Executive notes on Brief
            if notes_str and state.brief:
                state.brief.directorial_vision_statement += f"\n[Executive Producer Note]: {notes_str}"
            if "theme" in overrides_dict and state.brief:
                state.brief.theme = overrides_dict["theme"]
            if "color_palette" in overrides_dict and state.brief:
                state.brief.color_palette = overrides_dict["color_palette"]

            # Turn 3: Scriptwriter Treatment
            treatment = self.scriptwriter.create_treatment(state.brief, state.raw_input)
            turn_3 = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="scriptwriter",
                recipient="executive_producer",
                stage="treatment_pitch",
                summary=f"Scriptwriter pitched treatment: '{treatment.logline}'. Cast: {', '.join(c.name for c in treatment.characters)}.",
                content_payload={
                    "logline": treatment.logline,
                    "characters": [c.model_dump() for c in treatment.characters],
                    "beats_count": len(treatment.beat_outlines),
                    "writer_statement": treatment.writers_artistic_statement,
                },
            )
            state.turns.append(turn_3)
            state.treatment = treatment
            state.current_gate = ProducerGate.TREATMENT
            state.next_expected_action = "review_treatment"

        elif state.current_gate == ProducerGate.TREATMENT:
            # Executive notes on Treatment
            if notes_str and state.treatment:
                state.treatment.writers_artistic_statement += f"\n[Executive Producer Mandate]: {notes_str}"

            # Turn 4: Director Critique & Notes
            directorial_notes = self.director.critique_treatment(state.treatment, state.brief)
            if notes_str:
                directorial_notes.actionable_revision_requests.append(f"Executive Producer Note: {notes_str}")

            turn_4 = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="director",
                recipient="executive_producer",
                stage="directorial_critique",
                summary=f"Director reviewed treatment ({directorial_notes.overall_verdict}) and issued reaction mandates.",
                content_payload={
                    "verdict": directorial_notes.overall_verdict,
                    "pacing_critique": directorial_notes.pacing_critique,
                    "revisions": directorial_notes.actionable_revision_requests,
                },
            )
            state.turns.append(turn_4)
            state.directorial_notes = directorial_notes
            state.current_gate = ProducerGate.DIRECTORIAL_NOTES
            state.next_expected_action = "review_directorial_notes"

        elif state.current_gate == ProducerGate.DIRECTORIAL_NOTES:
            # Turn 5: Scriptwriter Screenplay
            screenplay = self.scriptwriter.write_screenplay(state.treatment, state.brief, state.directorial_notes)
            turn_5 = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="scriptwriter",
                recipient="executive_producer",
                stage="master_screenplay",
                summary=f"Scriptwriter delivered production screenplay ({len(screenplay.scenes)} scenes).",
                content_payload={
                    "title": screenplay.title,
                    "scene_count": len(screenplay.scenes),
                    "revisions_addressed": len(screenplay.revision_log),
                },
            )
            state.turns.append(turn_5)
            state.screenplay = screenplay
            state.current_gate = ProducerGate.SCREENPLAY
            state.next_expected_action = "review_screenplay"

        elif state.current_gate == ProducerGate.SCREENPLAY:
            # Turn 6: Director Shot Blueprint
            blueprint = self.director.create_shot_blueprint(state.screenplay, state.brief)
            turn_6 = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="director",
                recipient="executive_producer",
                stage="shot_blueprint",
                summary=f"Director designed cinematic shot blueprint ({len(blueprint)} shots).",
                content_payload={
                    "shot_count": len(blueprint),
                    "aspect_ratio": state.brief.aspect_ratio,
                    "sample_lens": blueprint[0].lens_choice if blueprint else "",
                },
            )
            state.turns.append(turn_6)
            state.blueprint = blueprint
            state.current_gate = ProducerGate.BLUEPRINT
            state.next_expected_action = "review_blueprint"

        elif state.current_gate == ProducerGate.BLUEPRINT:
            # Turn 7: Prompt Director Final Master Compilation & Greenlight
            compiled_bundle = self.prompt_director.compile_master_bundle(
                screenplay=state.screenplay,
                shot_blueprint=state.blueprint,
                brief=state.brief,
                constraints=state.constraints,
            )
            turn_7 = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="prompt_director",
                recipient="executive_producer",
                stage="resource_compilation",
                summary="Prompt Director compiled master model assets across image, video, voice, and score.",
                content_payload=compiled_bundle.audit_report,
            )
            state.turns.append(turn_7)
            state.compiled_bundle = compiled_bundle.model_dump()
            state.current_gate = ProducerGate.GREENLIT
            state.next_expected_action = "dispatch_production"
            state.is_complete = True

            # Assemble full ProductionPackage
            transcript = CollaborationTranscript(
                session_id=state.session_id,
                target_format=state.raw_input.target_format,
                total_turns=len(state.turns),
                turns=state.turns,
            )
            courier = format_courier_screenplay(state.screenplay)
            fountain = format_fountain_screenplay(state.screenplay)
            state.screenplay.formatted_courier_text = courier
            state.screenplay.fountain_text = fountain
            pkg = ProductionPackage(
                package_id=f"pkg_{state.session_id}",
                raw_user_input=state.raw_input,
                directorial_brief=state.brief,
                treatment=state.treatment,
                directorial_notes=state.directorial_notes,
                screenplay=state.screenplay,
                shot_blueprint=state.blueprint,
                collaboration_transcript=transcript,
                executive_presentation_markdown="",
                compiled_bundle=state.compiled_bundle,
            )
            pkg.executive_presentation_markdown = format_executive_presentation(pkg)
            try:
                pkg.reel_spec = screenplay_to_reel_spec(pkg)
                pkg.original_story = screenplay_to_original_story(pkg).model_dump()
            except Exception as e:
                log.warning("Adapters encountered minor warning during interactive package assembly: %s", e)

            state.production_package = pkg

        self._persist(state)
        return state

    def revise_gate(
        self,
        session_id: str,
        revision_directives: str,
    ) -> InteractiveSessionState:
        """Demands an in-place revision of the current gate by the owning creative agent."""
        state = self.get_session(session_id)
        if state.is_complete:
            return state

        now = time.time()
        state.updated_at = now
        rev_notes = revision_directives.strip()

        state.producer_history.append({
            "action": "revision_request",
            "gate": state.current_gate.value,
            "timestamp": now,
            "directives": rev_notes,
        })

        if state.current_gate == ProducerGate.BRIEF:
            # Director re-issues brief with revisions
            state.raw_input.raw_copy += f"\n[Executive Revision]: {rev_notes}"
            state.brief = self.director.create_brief(state.raw_input)
            turn = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="director",
                recipient="executive_producer",
                stage="directorial_brief_revision",
                summary=f"Director revised Directorial Brief per Producer directives: '{state.brief.title}'.",
                content_payload={"title": state.brief.title, "vision": state.brief.directorial_vision_statement},
            )
            state.turns.append(turn)

        elif state.current_gate == ProducerGate.TREATMENT:
            # Scriptwriter re-issues treatment
            if state.brief:
                state.brief.directorial_vision_statement += f"\n[Executive Revision]: {rev_notes}"
            state.treatment = self.scriptwriter.create_treatment(state.brief, state.raw_input)
            turn = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="scriptwriter",
                recipient="executive_producer",
                stage="treatment_revision",
                summary=f"Scriptwriter revised Treatment: '{state.treatment.logline}'.",
                content_payload={"logline": state.treatment.logline, "characters": [c.name for c in state.treatment.characters]},
            )
            state.turns.append(turn)

        elif state.current_gate == ProducerGate.SCREENPLAY:
            # Scriptwriter re-writes screenplay
            if state.directorial_notes:
                state.directorial_notes.actionable_revision_requests.append(f"Executive Revision: {rev_notes}")
            state.screenplay = self.scriptwriter.write_screenplay(state.treatment, state.brief, state.directorial_notes)
            turn = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="scriptwriter",
                recipient="executive_producer",
                stage="screenplay_revision",
                summary=f"Scriptwriter revised Screenplay ({len(state.screenplay.scenes)} scenes).",
                content_payload={"revisions": state.screenplay.revision_log},
            )
            state.turns.append(turn)

        elif state.current_gate == ProducerGate.BLUEPRINT:
            # Director re-designs blueprint
            state.blueprint = self.director.create_shot_blueprint(state.screenplay, state.brief)
            turn = CollaborationTurn(
                turn_number=len(state.turns) + 1,
                sender="director",
                recipient="executive_producer",
                stage="blueprint_revision",
                summary=f"Director revised Blueprint ({len(state.blueprint)} shots).",
                content_payload={"shots": len(state.blueprint)},
            )
            state.turns.append(turn)

        self._persist(state)
        return state

    def _persist(self, state: InteractiveSessionState) -> None:
        self._sessions[state.session_id] = state
        path = self.storage_dir / f"{state.session_id}.json"
        path.write_text(state.model_dump_json(indent=2), encoding="utf-8")


# Global singleton
producer_session_manager = ExecutiveProducerSessionManager()
