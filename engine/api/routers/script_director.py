"""FastAPI Router for the Scriptwriter & Director Agentic Collaboration System."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pathlib import Path

from engine.script_director import (
    CharacterDossier,
    CharacterTurnaroundPackage,
    DirectorAgent,
    DirectorialBrief,
    DirectorialNotes,
    InteractiveSessionState,
    MasterProductionAssetBundle,
    MultiCharacterTurnaroundManifest,
    ProductionPackage,
    PromptDirectorAgent,
    RawCopyInput,
    Screenplay,
    ScriptDirectorCollaborator,
    ScriptTreatment,
    ScriptwriterAgent,
    ShotBlueprint,
    TargetFormat,
    TechnicalConstraints,
    producer_session_manager,
    turnaround_generator,
)

log = logging.getLogger("panelflow.api.script_director")

router = APIRouter()


class CollaborateRequest(BaseModel):
    raw_copy: str = Field(description="Raw user story idea, concept, or copy")
    target_format: str = Field(default="cinematic_short_film")
    genre: Optional[str] = None
    visual_style: Optional[str] = None
    target_duration_s: float = Field(default=30.0)
    session_id: Optional[str] = None
    use_frontier: bool = Field(default=False, description="Generate screenplay via frontier browser AI (ChatGPT / Gemini)")
    frontier_provider: Optional[str] = Field(default="auto", description="Target provider: auto, chatgpt, gemini, meta_ai")


class TreatmentRequest(BaseModel):
    brief: DirectorialBrief
    raw_copy: str


class CritiqueRequest(BaseModel):
    treatment: ScriptTreatment
    brief: DirectorialBrief


class ScreenplayRequest(BaseModel):
    treatment: ScriptTreatment
    brief: DirectorialBrief
    notes: Optional[DirectorialNotes] = None


class BlueprintRequest(BaseModel):
    screenplay: Screenplay
    brief: DirectorialBrief


class CompileBundleRequest(BaseModel):
    screenplay: Screenplay
    blueprint: List[ShotBlueprint]
    brief: DirectorialBrief
    constraints: Optional[TechnicalConstraints] = None


class StartSessionRequest(BaseModel):
    raw_copy: str
    target_format: str = "cinematic_short_film"
    genre: Optional[str] = None
    visual_style: Optional[str] = None
    target_duration_s: float = 30.0
    session_id: Optional[str] = None


class AdvanceSessionRequest(BaseModel):
    producer_notes: Optional[str] = None
    overrides: Optional[Dict[str, Any]] = None


class ReviseSessionRequest(BaseModel):
    revision_directives: str


class CharacterTurnaroundRequest(BaseModel):
    character: CharacterDossier
    visual_style: str = "cinematic film aesthetic"
    color_palette: str = "neutral studio lighting"
    workflow_id: str = "zimage_turbo"
    seed: Optional[int] = None


class BatchCharacterTurnaroundRequest(BaseModel):
    characters: List[CharacterDossier]
    visual_style: str = "cinematic film aesthetic"
    color_palette: str = "neutral studio lighting"
    workflow_id: str = "zimage_turbo"
    package_id: Optional[str] = None


@router.post("/collaborate", response_model=ProductionPackage)
def collaborate_script_director(req: CollaborateRequest) -> ProductionPackage:
    """Runs full bilateral collaboration between Scriptwriter and Director to produce a master production package."""
    try:
        collab = ScriptDirectorCollaborator(
            use_frontier=req.use_frontier,
            frontier_provider=req.frontier_provider or "auto",
        )
        package = collab.collaborate(
            raw_copy=req.raw_copy,
            target_format=req.target_format,
            genre=req.genre,
            visual_style=req.visual_style,
            target_duration_s=req.target_duration_s,
            session_id=req.session_id,
        )
        return package
    except Exception as exc:
        log.exception("Collaboration failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc



@router.post("/collaborate-frontier", response_model=ProductionPackage)
def collaborate_script_director_frontier(req: CollaborateRequest) -> ProductionPackage:
    """Explicitly runs collaboration leveraging frontier browser AI (ChatGPT / Gemini / Meta AI)."""
    req.use_frontier = True
    return collaborate_script_director(req)


@router.post("/brief", response_model=DirectorialBrief)
def create_directorial_brief(req: RawCopyInput) -> DirectorialBrief:
    """Director evaluates raw copy and issues the Directorial Brief."""
    try:
        director = DirectorAgent()
        return director.create_brief(req)
    except Exception as exc:
        log.exception("Brief generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/pitch", response_model=ScriptTreatment)
def create_script_treatment(req: TreatmentRequest) -> ScriptTreatment:
    """Scriptwriter drafts treatment and high-concept pitch from the Directorial Brief."""
    try:
        scriptwriter = ScriptwriterAgent()
        raw_in = RawCopyInput(raw_copy=req.raw_copy, target_format=req.brief.target_format)
        return scriptwriter.create_treatment(req.brief, raw_in)
    except Exception as exc:
        log.exception("Treatment formulation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/critique", response_model=DirectorialNotes)
def critique_treatment(req: CritiqueRequest) -> DirectorialNotes:
    """Director reviews the Scriptwriter's treatment and issues directorial notes & revision demands."""
    try:
        director = DirectorAgent()
        return director.critique_treatment(req.treatment, req.brief)
    except Exception as exc:
        log.exception("Critique generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/screenplay", response_model=Screenplay)
def write_screenplay(req: ScreenplayRequest) -> Screenplay:
    """Scriptwriter writes the master production screenplay, incorporating all directorial notes."""
    try:
        scriptwriter = ScriptwriterAgent()
        return scriptwriter.write_screenplay(req.treatment, req.brief, req.notes)
    except Exception as exc:
        log.exception("Screenplay drafting failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/blueprint", response_model=List[ShotBlueprint])
def create_shot_blueprint(req: BlueprintRequest) -> List[ShotBlueprint]:
    """Director creates cinematography breakdown and AI generative prompts from the screenplay."""
    try:
        director = DirectorAgent()
        return director.create_shot_blueprint(req.screenplay, req.brief)
    except Exception as exc:
        log.exception("Blueprint generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/prompt-director/constraints", response_model=TechnicalConstraints)
def establish_technical_constraints(req: RawCopyInput) -> TechnicalConstraints:
    """Prompt Director (Showrunner) establishes technical bounding box and engine specs."""
    try:
        pd = PromptDirectorAgent()
        return pd.establish_constraints(req)
    except Exception as exc:
        log.exception("Constraint determination failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/prompt-director/compile", response_model=MasterProductionAssetBundle)
def compile_production_bundle(req: CompileBundleRequest) -> MasterProductionAssetBundle:
    """Prompt Director compiles precision-tuned prompts for Image, Video, Voice, Music, and SFX engines."""
    try:
        pd = PromptDirectorAgent()
        constraints = req.constraints or pd.establish_constraints(
            RawCopyInput(raw_copy=req.screenplay.title, target_format=req.brief.target_format)
        )
        return pd.compile_master_bundle(
            screenplay=req.screenplay,
            shot_blueprint=req.blueprint,
            brief=req.brief,
            constraints=constraints,
        )
    except Exception as exc:
        log.exception("Bundle compilation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/formats")
def get_supported_formats() -> Dict[str, Any]:
    """Returns supported formats, genres, and preset configurations."""
    return {
        "formats": [f.value for f in TargetFormat],
        "default_format": TargetFormat.CINEMATIC_SHORT_FILM.value,
        "sample_prompts": [
            "A hardboiled detective realizes the android he has been hunting is actually his late daughter's digital ghost.",
            "POV: You try to sleep at 2 AM but your brain reminds you of an embarrassing thing you did in 2014.",
            "An ancient warrior returns to his ruined temple to shatter his cursed blade before it claims his mind.",
            "A solitary botanist on an icy exoplanet discovers the first blooming flower inside an abandoned reactor core.",
        ],
    }


# -----------------------------------------------------------------------------
# Option 3: Executive Producer Human-in-the-Loop Endpoints
# -----------------------------------------------------------------------------
@router.post("/session/start", response_model=InteractiveSessionState)
def start_producer_session(req: StartSessionRequest) -> InteractiveSessionState:
    """Initializes an interactive human-in-the-loop session and executes up to Brief gate."""
    try:
        return producer_session_manager.start_session(
            raw_copy=req.raw_copy,
            target_format=req.target_format,
            genre=req.genre,
            visual_style=req.visual_style,
            target_duration_s=req.target_duration_s,
            session_id=req.session_id,
        )
    except Exception as exc:
        log.exception("Failed to start producer session: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/session/{session_id}", response_model=InteractiveSessionState)
def get_producer_session(session_id: str) -> InteractiveSessionState:
    """Retrieves current state, transcript turns, and next expected review gate."""
    try:
        return producer_session_manager.get_session(session_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    except Exception as exc:
        log.exception("Failed to get producer session: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/session/{session_id}/advance", response_model=InteractiveSessionState)
def advance_producer_session(session_id: str, req: AdvanceSessionRequest) -> InteractiveSessionState:
    """Approves the current gate with executive producer notes and advances to next stage."""
    try:
        return producer_session_manager.advance_gate(
            session_id=session_id,
            producer_notes=req.producer_notes,
            overrides=req.overrides,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    except Exception as exc:
        log.exception("Failed to advance producer session: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/session/{session_id}/revise", response_model=InteractiveSessionState)
def revise_producer_session(session_id: str, req: ReviseSessionRequest) -> InteractiveSessionState:
    """Demands a revision of the current stage with executive directives."""
    try:
        return producer_session_manager.revise_gate(
            session_id=session_id,
            revision_directives=req.revision_directives,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
    except Exception as exc:
        log.exception("Failed to revise producer session: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# -----------------------------------------------------------------------------
# Option 4: Multi-Character Turnaround Sheet Endpoints
# -----------------------------------------------------------------------------
@router.post("/characters/turnaround", response_model=CharacterTurnaroundPackage)
def generate_character_turnaround(req: CharacterTurnaroundRequest) -> CharacterTurnaroundPackage:
    """Generates an orthographic 4-view turnaround model sheet for a single character."""
    try:
        return turnaround_generator.generate_single_turnaround(
            character=req.character,
            visual_style=req.visual_style,
            color_palette=req.color_palette,
            workflow_id=req.workflow_id,
            seed=req.seed,
        )
    except Exception as exc:
        log.exception("Turnaround generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/characters/batch-turnaround", response_model=MultiCharacterTurnaroundManifest)
def generate_batch_character_turnarounds(req: BatchCharacterTurnaroundRequest) -> MultiCharacterTurnaroundManifest:
    """Generates turnaround model sheets for an entire ensemble cast."""
    try:
        return turnaround_generator.generate_batch_turnarounds(
            characters=req.characters,
            visual_style=req.visual_style,
            color_palette=req.color_palette,
            workflow_id=req.workflow_id,
            package_id=req.package_id,
        )
    except Exception as exc:
        log.exception("Batch turnaround generation failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/characters/{character_id}/turnaround", response_model=CharacterTurnaroundPackage)
def get_character_turnaround(character_id: str) -> CharacterTurnaroundPackage:
    """Retrieves saved turnaround package metadata for a character."""
    pkg_path = turnaround_generator.storage_dir / character_id / f"{character_id}_package.json"
    if not pkg_path.exists():
        raise HTTPException(status_code=404, detail=f"Turnaround sheet for character '{character_id}' not found.")
    try:
        return CharacterTurnaroundPackage.model_validate_json(pkg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        log.exception("Failed to read turnaround package: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/characters/{character_id}/sheet")
def get_character_sheet_image(character_id: str):
    """Serves full 4-view model sheet image."""
    sheet_path = turnaround_generator.storage_dir / character_id / f"{character_id}_full_turnaround.png"
    if not sheet_path.exists():
        raise HTTPException(status_code=404, detail=f"Model sheet image for character '{character_id}' not found.")
    return FileResponse(str(sheet_path), media_type="image/png")


@router.get("/characters/{character_id}/view/{view_name}")
def get_character_view_image(character_id: str, view_name: str):
    """Serves individual sliced orthographic view ('front', 'three_quarter', 'profile', 'back')."""
    view_path = turnaround_generator.storage_dir / character_id / f"{character_id}_view_{view_name}.png"
    if not view_path.exists():
        raise HTTPException(status_code=404, detail=f"View '{view_name}' for character '{character_id}' not found.")
    return FileResponse(str(view_path), media_type="image/png")


