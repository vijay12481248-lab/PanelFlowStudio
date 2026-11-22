"""Unit tests for the Scriptwriter & Director Agentic Collaboration System."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.script_director import (
    CameraAngle,
    CameraMovement,
    CharacterDossier,
    DirectorAgent,
    DirectorialBrief,
    DirectorialNotes,
    ElementType,
    Framing,
    Genre,
    ModelReactionDirective,
    NarrativeBeat,
    ProductionPackage,
    RawCopyInput,
    SceneElement,
    Screenplay,
    ScreenplayScene,
    ScriptDirectorCollaborator,
    ScriptTreatment,
    ScriptwriterAgent,
    ShotBlueprint,
    TargetFormat,
    format_courier_screenplay,
    format_executive_presentation,
    format_fountain_screenplay,
    sanitize_image_prompt,
)
from engine.script_director.adapters import (
    screenplay_to_original_story,
    screenplay_to_reel_spec,
)


# -----------------------------------------------------------------------------
# 1. Models & Validation Tests
# -----------------------------------------------------------------------------
def test_models_instantiation_and_validation():
    rx = ModelReactionDirective(
        character_id="kael",
        facial_micro_expression="Jaw clenched, left eye twitching slightly",
        eye_line_and_gaze="Screen-right directly at opponent",
        breath_and_chest="Shallow, rapid chest rise",
        body_posture_dynamics="Rigid, weight shifted to back foot",
        hand_and_finger_action="Right fist clenched around a device",
        emotional_subtext="Panic masked by bravado",
    )
    assert rx.character_id == "kael"

    char = CharacterDossier(
        id="kael",
        name="Kaelen Cross",
        archetype="Disillusioned Tech Infiltrator",
        dramatic_want="Escape the perimeter",
        internal_need="Accept responsibility",
        fatal_flaw="Chronic cynicism",
        visual_signature="charcoal tactical jacket, amber cybernetic eye",
        voice_profile="Gravelly whisper",
        body_language_profile="Guarded stance, sharp glances",
    )
    assert char.name == "Kaelen Cross"

    beat = NarrativeBeat(
        beat_number=1,
        name="The Breach",
        dramatic_function="Establish immediate threat",
        emotional_polarity="calm to crisis",
        action_summary="Kael trips a laser tripwire",
    )
    assert beat.beat_number == 1


# -----------------------------------------------------------------------------
# 2. Camera Word & Negative Phrasing Sanitization
# -----------------------------------------------------------------------------
def test_sanitize_image_prompt():
    raw_prompt = "Close-up camera shot of a man standing in a wide shot, low angle, no text, no letters, neon rain"
    cleaned = sanitize_image_prompt(raw_prompt)
    assert "camera" not in cleaned.lower()
    assert "close-up" not in cleaned.lower()
    assert "low angle" not in cleaned.lower()
    assert "wide shot" not in cleaned.lower()
    assert "no text" not in cleaned.lower()
    assert "neon rain" in cleaned


# -----------------------------------------------------------------------------
# 3. Director Agent Unit Tests
# -----------------------------------------------------------------------------
def test_director_agent_create_brief():
    director = DirectorAgent()
    raw = RawCopyInput(
        raw_copy="A cybernetic hacker infiltrates a decaying data vault to find his sister's memory core.",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
        genre=Genre.CYBERPUNK.value,
        target_duration_s=45.0,
    )
    brief = director.create_brief(raw)
    assert isinstance(brief, DirectorialBrief)
    assert brief.genre == Genre.CYBERPUNK.value
    assert brief.target_format == TargetFormat.CINEMATIC_SHORT_FILM
    assert brief.aspect_ratio == "16:9"
    assert len(brief.structural_beats) >= 4
    assert len(brief.cinematic_rules) >= 3
    assert "Show-Don't-Tell" in brief.cinematic_rules[0]


def test_director_agent_critique():
    director = DirectorAgent()
    brief = director.create_brief(
        RawCopyInput(raw_copy="Brothers meet at dawn.", target_format=TargetFormat.CINEMATIC_SHORT_FILM)
    )
    scriptwriter = ScriptwriterAgent()
    treatment = scriptwriter.create_treatment(brief, RawCopyInput(raw_copy="Brothers meet at dawn."))

    notes = director.critique_treatment(treatment, brief)
    assert isinstance(notes, DirectorialNotes)
    assert notes.overall_verdict in ("approved_with_notes", "needs_revision", "exceptional_proceed")
    assert len(notes.actionable_revision_requests) >= 2
    assert len(notes.generative_feasibility_notes) >= 2


# -----------------------------------------------------------------------------
# 4. Scriptwriter Agent Unit Tests
# -----------------------------------------------------------------------------
def test_scriptwriter_agent_treatment_and_screenplay():
    director = DirectorAgent()
    raw = RawCopyInput(
        raw_copy="Two rival samurai confront each other under a blood moon after ten years of exile.",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
        genre="action",
    )
    brief = director.create_brief(raw)
    scriptwriter = ScriptwriterAgent()

    treatment = scriptwriter.create_treatment(brief, raw)
    assert isinstance(treatment, ScriptTreatment)
    assert len(treatment.characters) >= 1
    assert treatment.logline
    assert treatment.dramatic_premise

    notes = director.critique_treatment(treatment, brief)
    script = scriptwriter.write_screenplay(treatment, brief, notes)

    assert isinstance(script, Screenplay)
    assert len(script.scenes) >= 3
    assert len(script.revision_log) >= 1
    # Check that scenes contain embedded action, dialogue, and reactions
    first_scene = script.scenes[0]
    assert first_scene.slugline.upper().startswith(("INT.", "EXT.", "INT/EXT."))
    has_dialogue = any(e.type == ElementType.DIALOGUE for e in first_scene.elements)
    assert has_dialogue
    # Check model reaction directive
    diag_element = next(e for e in first_scene.elements if e.type == ElementType.DIALOGUE)
    assert diag_element.model_reaction is not None
    assert diag_element.model_reaction.facial_micro_expression


# -----------------------------------------------------------------------------
# 5. Presentation Formatters Tests
# -----------------------------------------------------------------------------
def test_format_courier_and_fountain():
    director = DirectorAgent()
    raw = RawCopyInput(raw_copy="Test noir investigation.", target_format=TargetFormat.CINEMATIC_SHORT_FILM)
    brief = director.create_brief(raw)
    scriptwriter = ScriptwriterAgent()
    treatment = scriptwriter.create_treatment(brief, raw)
    script = scriptwriter.write_screenplay(treatment, brief)

    courier_text = format_courier_screenplay(script)
    assert "Written by" in courier_text
    assert "LOGLINE:" in courier_text
    assert "SCENE 1:" in courier_text
    assert "FADE OUT." in courier_text

    fountain_text = format_fountain_screenplay(script)
    assert "Title:" in fountain_text
    assert "Author:" in fountain_text
    assert "> FADE OUT. <" in fountain_text


def test_format_executive_presentation():
    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy="An astronaut receives a voice transmission from Earth 50 years after silence.",
        target_format="cinematic_short_film",
        genre="sci_fi",
    )
    md = format_executive_presentation(pkg)
    assert "# Executive Pitch Bible & Master Production Package" in md
    assert "### 1. Directorial Vision & Creative Foundation" in md
    assert "### 2. Character Dossiers & Casting Profiles" in md
    assert "### 3. Bilateral Agent Collaboration Log" in md
    assert "### 5. Production Screenplay (Shooting Draft)" in md
    assert "### 6. Director's Technical Shot Breakdown" in md


# -----------------------------------------------------------------------------
# 6. Bilateral Collaboration End-to-End Tests
# -----------------------------------------------------------------------------
def test_collaboration_cinematic_film():
    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy="A cybernetic detective tracks an illegal memory dealer to a rainy neon fish market.",
        target_format="cinematic_short_film",
        genre="cyberpunk",
        target_duration_s=40.0,
    )
    assert isinstance(pkg, ProductionPackage)
    assert len(pkg.collaboration_transcript.turns) == 7
    assert len(pkg.screenplay.scenes) >= 3
    assert len(pkg.shot_blueprint) >= 3

    # Check that blueprint shots have sanitized prompts and model reaction directives
    shot1 = pkg.shot_blueprint[0]
    assert "camera" not in shot1.image_prompt.lower()
    assert shot1.actor_model_reaction.facial_micro_expression
    assert shot1.actor_model_reaction.breath_and_chest
    assert shot1.lens_choice


def test_collaboration_vertical_reel():
    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy="POV: You tell your mom you are on your way home but you haven't even left the chair.",
        target_format="vertical_reel_short",
        genre="comedy",
        target_duration_s=25.0,
    )
    assert pkg.directorial_brief.aspect_ratio == "9:16"
    assert pkg.reel_spec is not None
    assert pkg.reel_spec["slug"].startswith("reel_")
    assert len(pkg.reel_spec["scenes"]) == 5
    for sc in pkg.reel_spec["scenes"]:
        assert "img" in sc and "act" in sc and "line" in sc


# -----------------------------------------------------------------------------
# 7. Pipeline Adapters Tests
# -----------------------------------------------------------------------------
def test_pipeline_adapters():
    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy="The last keeper of a lighthouse atop a floating cloud island.",
        target_format="cinematic_short_film",
        genre="fantasy",
    )
    # Test OriginalStory adapter
    orig_story = screenplay_to_original_story(pkg)
    assert orig_story.bible.premise.title
    assert len(orig_story.bible.characters) >= 1
    assert len(orig_story.scenes) >= 1
    assert len(orig_story.panels) >= 1

    # Test Reel spec adapter
    reel = screenplay_to_reel_spec(pkg)
    assert isinstance(reel, dict)
    assert "slug" in reel
    assert "scenes" in reel
    assert len(reel["scenes"]) == 5


# -----------------------------------------------------------------------------
# 8. FastAPI API Endpoints Tests
# -----------------------------------------------------------------------------
def test_api_script_director_endpoints():
    app = create_app()
    client = TestClient(app)

    # 1. GET formats
    res_formats = client.get("/api/script-director/formats")
    assert res_formats.status_code == 200
    data = res_formats.json()
    assert "formats" in data
    assert "cinematic_short_film" in data["formats"]

    # 2. POST collaborate
    payload = {
        "raw_copy": "A lone warrior reaches the summit of the Frozen Peak to challenge the Storm Titan.",
        "target_format": "cinematic_short_film",
        "genre": "fantasy",
        "target_duration_s": 35.0,
    }
    res_collab = client.post("/api/script-director/collaborate", json=payload)
    assert res_collab.status_code == 200
    collab_data = res_collab.json()
    assert "package_id" in collab_data
    assert "screenplay" in collab_data
    assert "shot_blueprint" in collab_data
    assert "collaboration_transcript" in collab_data
    assert len(collab_data["collaboration_transcript"]["turns"]) == 7
