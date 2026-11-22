"""Unit tests for the Prompt Director (AI Technical Director & Showrunner Agent)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.script_director import (
    CompiledAudioPrompt,
    CompiledImagePrompt,
    CompiledMusicPrompt,
    CompiledVideoPrompt,
    DirectorAgent,
    DirectorialBrief,
    FourTierStyleAnchor,
    Genre,
    ImageEngineModel,
    MasterProductionAssetBundle,
    PromptDirectorAgent,
    RawCopyInput,
    Screenplay,
    ScriptDirectorCollaborator,
    ScriptTreatment,
    ScriptwriterAgent,
    ShotBlueprint,
    TargetFormat,
    TechnicalConstraints,
    VideoEngineModel,
    VoiceEngineModel,
)


# -----------------------------------------------------------------------------
# 1. Technical Constraints (Upstream Showrunner)
# -----------------------------------------------------------------------------
def test_prompt_director_establish_constraints_reel():
    pd = PromptDirectorAgent()
    raw = RawCopyInput(
        raw_copy="POV: You open your fridge at 2 AM hoping food will appear.",
        target_format=TargetFormat.VERTICAL_REEL_SHORT,
        target_duration_s=25.0,
    )
    constraints = pd.establish_constraints(raw)
    assert constraints.aspect_ratio == "9:16"
    assert constraints.resolution == (768, 1344)
    assert constraints.image_engine == ImageEngineModel.ZIMAGE_TURBO
    assert constraints.video_engine == VideoEngineModel.FAST_H3
    assert constraints.voice_engine == VoiceEngineModel.KOKORO
    assert constraints.words_per_second_ceiling == 2.8
    assert constraints.max_actors_per_frame == 2


def test_prompt_director_establish_constraints_cinema():
    pd = PromptDirectorAgent()
    raw = RawCopyInput(
        raw_copy="A cybernetic detective meets an informant in a rainy alley.",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
        genre=Genre.CYBERPUNK.value,
        target_duration_s=40.0,
    )
    constraints = pd.establish_constraints(raw)
    assert constraints.aspect_ratio == "16:9"
    assert constraints.resolution == (1344, 768)
    assert constraints.image_engine == ImageEngineModel.HIDREAM_I1_FAST
    assert constraints.positive_framing_required is True
    assert constraints.camera_drift_lock is True


# -----------------------------------------------------------------------------
# 2. Four-Tier Style Anchor Compilation
# -----------------------------------------------------------------------------
def test_compile_style_anchor():
    pd = PromptDirectorAgent()
    anchor = pd.compile_style_anchor(
        genre="cyberpunk",
        visual_style="35mm Panavision anamorphic",
        color_palette="deep midnight cyan and hot magenta highlights",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
    )
    assert isinstance(anchor, FourTierStyleAnchor)
    assert "35mm" in anchor.tier1_medium
    assert "cyan" in anchor.tier3_palette
    anchor_str = anchor.to_anchor_prompt()
    assert "Panavision" in anchor_str
    assert "volumetric" in anchor.tier4_lighting_physics


# -----------------------------------------------------------------------------
# 3. Image Compiler: Unnaming & Positive Framing
# -----------------------------------------------------------------------------
def test_compile_image_prompt_unnaming_and_positive():
    pd = PromptDirectorAgent()
    raw = RawCopyInput(
        raw_copy="Marcus Cole confronts Elena in the neon rain.",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
        genre="cyberpunk",
    )
    constraints = pd.establish_constraints(raw)
    director = DirectorAgent()
    brief = director.create_brief(raw)
    scriptwriter = ScriptwriterAgent()
    treatment = scriptwriter.create_treatment(brief, raw)
    script = scriptwriter.write_screenplay(treatment, brief)
    blueprint = director.create_shot_blueprint(script, brief)

    style_anchor = pd.compile_style_anchor(
        genre=brief.genre,
        visual_style=brief.visual_style,
        color_palette=brief.color_palette,
        target_format=brief.target_format,
    )

    shot1 = blueprint[0]
    compiled_img = pd.compile_image_prompt(shot1, style_anchor, script, constraints)

    assert isinstance(compiled_img, CompiledImagePrompt)
    assert compiled_img.workflow_id == "hidream_i1_fast"
    assert compiled_img.cfg_scale == 1.0
    # Verify camera words are eliminated
    assert "camera" not in compiled_img.positive_prompt.lower()
    assert "close-up" not in compiled_img.positive_prompt.lower()
    # Verify negative prompt traps are eliminated
    assert "no text" not in compiled_img.positive_prompt.lower()
    assert "no letters" not in compiled_img.positive_prompt.lower()


# -----------------------------------------------------------------------------
# 4. Video Motion Compiler: Anti-Zoom & Single Kinetic Vector
# -----------------------------------------------------------------------------
def test_compile_video_prompt_anti_zoom():
    pd = PromptDirectorAgent()
    raw = RawCopyInput(raw_copy="Warrior draws sword.", target_format=TargetFormat.CINEMATIC_SHORT_FILM)
    constraints = pd.establish_constraints(raw)
    director = DirectorAgent()
    brief = director.create_brief(raw)
    scriptwriter = ScriptwriterAgent()
    treatment = scriptwriter.create_treatment(brief, raw)
    script = scriptwriter.write_screenplay(treatment, brief)
    blueprint = director.create_shot_blueprint(script, brief)

    shot1 = blueprint[0]
    compiled_vid = pd.compile_video_prompt(shot1, constraints)

    assert isinstance(compiled_vid, CompiledVideoPrompt)
    assert compiled_vid.engine_id == "fasth3"
    assert "static locked camera shot" in compiled_vid.camera_lock_clause
    assert "zero zoom drift" in compiled_vid.camera_lock_clause
    assert compiled_vid.fps == 24


# -----------------------------------------------------------------------------
# 5. Narration Audio Compiler: WPS Auditing
# -----------------------------------------------------------------------------
def test_compile_audio_prompt_wps_auditing():
    pd = PromptDirectorAgent()
    raw = RawCopyInput(raw_copy="Voice test.", target_format=TargetFormat.CINEMATIC_SHORT_FILM)
    constraints = pd.establish_constraints(raw)
    director = DirectorAgent()
    brief = director.create_brief(raw)
    scriptwriter = ScriptwriterAgent()
    treatment = scriptwriter.create_treatment(brief, raw)
    script = scriptwriter.write_screenplay(treatment, brief)
    blueprint = director.create_shot_blueprint(script, brief)

    shot1 = blueprint[0]
    scene1 = script.scenes[0]

    compiled_aud = pd.compile_audio_prompt(shot1, scene1, constraints)
    assert isinstance(compiled_aud, CompiledAudioPrompt)
    assert compiled_aud.engine_id == "kokoro"
    assert compiled_aud.voice_id == "af_heart"
    assert compiled_aud.is_pace_compliant is True
    assert compiled_aud.wps_pace <= constraints.words_per_second_ceiling + 0.1


# -----------------------------------------------------------------------------
# 6. Music & SFX Compiler
# -----------------------------------------------------------------------------
def test_compile_music_and_sfx():
    pd = PromptDirectorAgent()
    brief = DirectorialBrief(
        brief_id="b1",
        title="Cyber Test",
        high_concept="Hacker in rain",
        dramatic_question="Will he survive?",
        theme="Redemption",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
        genre="cyberpunk",
        tone_and_mood="dark ambient",
        visual_style="neon noir",
        color_palette="cyan and magenta",
        target_duration_s=30.0,
        directorial_vision_statement="Atmospheric focus.",
    )

    music = pd.compile_music_prompt(brief, 1, 4)
    assert isinstance(music, CompiledMusicPrompt)
    assert music.engine_id == "ace_step"
    assert music.bpm == 90
    assert music.musical_key == "D Minor"
    assert music.ducking_db == -14.0
    assert "analog_synth" in music.instrument_stems


# -----------------------------------------------------------------------------
# 7. 3-Tier Showrunner Collaboration End-to-End
# -----------------------------------------------------------------------------
def test_3tier_collaboration_end_to_end():
    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy="A cybernetic hacker infiltrates a decaying data vault to rescue an archived consciousness.",
        target_format="cinematic_short_film",
        genre="cyberpunk",
        target_duration_s=35.0,
    )

    assert pkg.compiled_bundle is not None
    bundle = MasterProductionAssetBundle.model_validate(pkg.compiled_bundle)
    assert bundle.bundle_id.startswith("bundle_")
    assert len(bundle.shots) >= 3
    assert bundle.audit_report["wps_compliant"] is True
    assert bundle.audit_report["camera_words_zero_compliant"] is True

    # Check 7 turns in the transcript
    assert len(pkg.collaboration_transcript.turns) == 7
    stages = [t.stage for t in pkg.collaboration_transcript.turns]
    assert stages == [
        "technical_constraints",
        "directorial_brief",
        "treatment_pitch",
        "directorial_critique",
        "master_screenplay",
        "shot_blueprint",
        "compiled_bundle",
    ]


# -----------------------------------------------------------------------------
# 8. FastAPI Endpoints for Prompt Director
# -----------------------------------------------------------------------------
def test_api_prompt_director_endpoints():
    app = create_app()
    client = TestClient(app)

    # 1. Constraints endpoint
    res_c = client.post(
        "/api/script-director/prompt-director/constraints",
        json={"raw_copy": "A funny meme about sleep.", "target_format": "vertical_reel_short"},
    )
    assert res_c.status_code == 200
    c_data = res_c.json()
    assert c_data["aspect_ratio"] == "9:16"
    assert c_data["image_engine"] == "zimage_turbo"

    # 2. Collaborate endpoint returns compiled_bundle
    res_collab = client.post(
        "/api/script-director/collaborate",
        json={
            "raw_copy": "An astronaut finds an ancient flower on Mars.",
            "target_format": "cinematic_short_film",
            "genre": "sci_fi",
            "target_duration_s": 30.0,
        },
    )
    assert res_collab.status_code == 200
    pkg_data = res_collab.json()
    assert "compiled_bundle" in pkg_data
    assert pkg_data["compiled_bundle"] is not None
    assert "shots" in pkg_data["compiled_bundle"]
    assert len(pkg_data["compiled_bundle"]["shots"]) >= 3
