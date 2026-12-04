"""The Bilateral Collaboration Protocol between Scriptwriter and Director.

Coordinates the multi-turn creative dialogue:
  Turn 1: Intake & Directorial Creative Brief (Director analyzes user copy)
  Turn 2: High-Concept Pitch & Treatment (Scriptwriter drafts premise & characters)
  Turn 3: Directorial Critique & Notes (Director critiques pacing, visual show-don't-tell, model performance)
  Turn 4: Master Production Screenplay (Scriptwriter executes revisions & formats industry script)
  Turn 5: Master Cinematography & Shot Blueprint (Director breaks down shots, lenses, reactions & AI prompts)
  Turn 6: Packaging & Executive Presentation (Complete assembled deliverable)
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from .director import DirectorAgent
from .models import (
    CollaborationTranscript,
    CollaborationTurn,
    DirectorialBrief,
    DirectorialNotes,
    ProductionPackage,
    RawCopyInput,
    Screenplay,
    ScriptTreatment,
    ShotBlueprint,
)
from .presentation import (
    format_courier_screenplay,
    format_executive_presentation,
    format_fountain_screenplay,
)
from .prompt_director import PromptDirectorAgent
from .scriptwriter import ScriptwriterAgent

log = logging.getLogger("panelflow.script_director.collab")


class ScriptDirectorCollaborator:
    """Orchestrates 3-tier bilateral creative communication: Prompt Director -> Scriptwriter & Director -> Compiler."""

    def __init__(
        self,
        scriptwriter: Optional[ScriptwriterAgent] = None,
        director: Optional[DirectorAgent] = None,
        prompt_director: Optional[PromptDirectorAgent] = None,
        message_bus: Optional[Any] = None,
        brain_router: Optional[Any] = None,
        use_frontier: bool = False,
        frontier_provider: str = "auto",
    ) -> None:
        self.router = brain_router
        self.use_frontier = use_frontier
        self.frontier_provider = frontier_provider
        self.scriptwriter = scriptwriter or ScriptwriterAgent(
            brain_router=self.router,
            use_frontier=use_frontier,
            frontier_provider=frontier_provider,
        )
        self.director = director or DirectorAgent(brain_router=self.router)
        self.prompt_director = prompt_director or PromptDirectorAgent(brain_router=self.router)
        self.bus = message_bus

    def collaborate(
        self,
        raw_copy: str,
        target_format: str = "cinematic_short_film",
        genre: Optional[str] = None,
        visual_style: Optional[str] = None,
        target_duration_s: float = 30.0,
        session_id: Optional[str] = None,
        include_adapters: bool = True,
    ) -> ProductionPackage:
        """Runs the complete 3-tier creative & technical compilation cycle."""
        sess_id = session_id or f"collab_{uuid.uuid4().hex[:10]}"
        turns: List[CollaborationTurn] = []

        raw_input = RawCopyInput(
            raw_copy=raw_copy,
            target_format=target_format,  # type: ignore[arg-type]
            genre=genre,
            visual_style=visual_style,
            target_duration_s=target_duration_s,
        )

        log.info("[%s] Initiating Showrunner & Script-Director collaboration for %r", sess_id, raw_copy[:40])

        # ---------------------------------------------------------------------
        # Turn 0: PROMPT DIRECTOR [Upstream Showrunner Guardrails]
        # ---------------------------------------------------------------------
        constraints = self.prompt_director.establish_constraints(raw_input)
        turn_0 = CollaborationTurn(
            turn_number=1,
            sender="prompt_director",
            recipient="director",
            stage="technical_constraints",
            summary=(
                f"Prompt Director established showrunner technical bounding box: "
                f"Image={constraints.image_engine.value} ({constraints.resolution[0]}x{constraints.resolution[1]}), "
                f"Video={constraints.video_engine.value}, Voice={constraints.voice_engine.value} ({constraints.words_per_second_ceiling} WPS ceiling)."
            ),
            content_payload=constraints.model_dump(),
        )
        turns.append(turn_0)
        self._record_to_bus("director", "director", turn_0)

        # ---------------------------------------------------------------------
        # Turn 1: DIRECTOR -> SCRIPTWRITER [Directorial Creative Brief]
        # ---------------------------------------------------------------------
        brief: DirectorialBrief = self.director.create_brief(raw_input)
        turn_1 = CollaborationTurn(
            turn_number=2,
            sender="director",
            recipient="scriptwriter",
            stage="directorial_brief",
            summary=(
                f"Director evaluated raw input and issued Directorial Brief for {brief.title!r} "
                f"({brief.target_format.value}, {brief.genre}). Theme: {brief.theme}."
            ),
            content_payload={
                "title": brief.title,
                "high_concept": brief.high_concept,
                "theme": brief.theme,
                "aspect_ratio": brief.aspect_ratio,
                "color_palette": brief.color_palette,
            },
        )
        turns.append(turn_1)
        self._record_to_bus("director", "scriptwriter", turn_1)

        # ---------------------------------------------------------------------
        # Turn 2: SCRIPTWRITER -> DIRECTOR [Pitch & Treatment]
        # ---------------------------------------------------------------------
        treatment: ScriptTreatment = self.scriptwriter.create_treatment(brief, raw_input)
        turn_2 = CollaborationTurn(
            turn_number=3,
            sender="scriptwriter",
            recipient="director",
            stage="treatment_pitch",
            summary=(
                f"Scriptwriter pitched treatment with logline: {treatment.logline!r}. "
                f"Cast: {', '.join(c.name for c in treatment.characters)}."
            ),
            content_payload={
                "logline": treatment.logline,
                "characters": [c.model_dump() for c in treatment.characters],
                "beats_count": len(treatment.beat_outlines),
            },
        )
        turns.append(turn_2)
        self._record_to_bus("scriptwriter", "director", turn_2)

        # ---------------------------------------------------------------------
        # Turn 3: DIRECTOR -> SCRIPTWRITER [Directorial Critique & Notes]
        # ---------------------------------------------------------------------
        notes: DirectorialNotes = self.director.critique_treatment(treatment, brief)
        turn_3 = CollaborationTurn(
            turn_number=4,
            sender="director",
            recipient="scriptwriter",
            stage="directorial_critique",
            summary=(
                f"Director reviewed treatment. Verdict: {notes.overall_verdict}. "
                f"Issued {len(notes.actionable_revision_requests)} specific revision directives."
            ),
            content_payload={
                "verdict": notes.overall_verdict,
                "pacing_critique": notes.pacing_critique,
                "model_performance_critique": notes.model_performance_critique,
                "revisions_demanded": notes.actionable_revision_requests,
            },
        )
        turns.append(turn_3)
        self._record_to_bus("director", "scriptwriter", turn_3)

        # ---------------------------------------------------------------------
        # Turn 4: SCRIPTWRITER -> DIRECTOR [Production Screenplay Draft]
        # ---------------------------------------------------------------------
        screenplay: Screenplay = self.scriptwriter.write_screenplay(treatment, brief, notes)
        turn_4 = CollaborationTurn(
            turn_number=5,
            sender="scriptwriter",
            recipient="director",
            stage="master_screenplay",
            summary=(
                f"Scriptwriter completed production screenplay ({len(screenplay.scenes)} scenes). "
                f"Resolved {len(screenplay.revision_log)} directorial notes."
            ),
            content_payload={
                "title": screenplay.title,
                "scenes_count": len(screenplay.scenes),
                "revision_log": screenplay.revision_log,
            },
        )
        turns.append(turn_4)
        self._record_to_bus("scriptwriter", "director", turn_4)

        # ---------------------------------------------------------------------
        # Turn 5: DIRECTOR -> PROMPT DIRECTOR [Cinematography & Shot Blueprint]
        # ---------------------------------------------------------------------
        blueprint: List[ShotBlueprint] = self.director.create_shot_blueprint(screenplay, brief)
        turn_5 = CollaborationTurn(
            turn_number=6,
            sender="director",
            recipient="prompt_director",
            stage="shot_blueprint",
            summary=(
                f"Director approved screenplay and created Shot Blueprint with {len(blueprint)} "
                f"cinematographic setups and actor micro-expression directives."
            ),
            content_payload={
                "shots_count": len(blueprint),
                "framings": [s.framing.value for s in blueprint],
                "lenses": [s.lens_choice for s in blueprint],
            },
        )
        turns.append(turn_5)
        self._record_to_bus("director", "director", turn_5)

        # ---------------------------------------------------------------------
        # Turn 6: PROMPT DIRECTOR -> PRODUCTION [Model-Specific Asset Compilation]
        # ---------------------------------------------------------------------
        compiled_bundle = self.prompt_director.compile_master_bundle(
            screenplay=screenplay,
            shot_blueprint=blueprint,
            brief=brief,
            constraints=constraints,
        )
        turn_6 = CollaborationTurn(
            turn_number=7,
            sender="prompt_director",
            recipient="user",
            stage="compiled_bundle",
            summary=(
                f"Prompt Director compiled precision-tuned model prompts for {len(compiled_bundle.shots)} shots. "
                f"Audit: WPS Compliant={compiled_bundle.audit_report.get('wps_compliant')}, "
                f"Camera Words Zero={compiled_bundle.audit_report.get('camera_words_zero_compliant')}."
            ),
            content_payload=compiled_bundle.audit_report,
        )
        turns.append(turn_6)
        self._record_to_bus("director", "user", turn_6)

        transcript = CollaborationTranscript(
            session_id=sess_id,
            turns=turns,
        )

        package = ProductionPackage(
            package_id=sess_id,
            created_at=time.time(),
            raw_user_input=raw_input,
            directorial_brief=brief,
            treatment=treatment,
            directorial_notes=notes,
            screenplay=screenplay,
            shot_blueprint=blueprint,
            collaboration_transcript=transcript,
            compiled_bundle=compiled_bundle.model_dump(),
        )

        # Generate Executive Pitch Presentation Markdown
        package.executive_presentation_markdown = format_executive_presentation(package)

        # Attach pipeline adapters if requested
        if include_adapters:
            try:
                from .adapters import screenplay_to_original_story, screenplay_to_reel_spec
                package.reel_spec = screenplay_to_reel_spec(package)
                package.original_story = screenplay_to_original_story(package).model_dump()
            except Exception as exc:
                log.warning("Pipeline adapters assembly noted: %s", exc)

        log.info("[%s] Showrunner & Script-Director collaboration completed successfully.", sess_id)
        return package

    def _record_to_bus(self, sender: str, recipient: str, turn: CollaborationTurn) -> None:
        """Optionally logs the message to the Studio Team MessageBus."""
        if not self.bus:
            return
        try:
            self.bus.send(
                kind="result",
                sender="director" if sender == "director" else "director",  # bus limits to ROLE_IDS
                recipient="director" if recipient == "director" else "producer",
                channel_id="script_director",
                subject=f"Turn {turn.turn_number}: {turn.stage}",
                body=turn.summary[:300],
            )
        except Exception as exc:
            log.debug("MessageBus logging skipped: %s", exc)
