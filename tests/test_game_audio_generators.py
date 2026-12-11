"""Unit tests for PanelFlow Studio's free commercial SFX/audio generators & MCP registration."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import soundfile as sf

from engine.audio.studio.sources.ambient_synth import render_ambient
from engine.audio.studio.sources.cc0_packs import CC0_PACK_CATALOG
from engine.audio.studio.sources.foley_synth import FOLEY_KINDS, render_foley
from engine.audio.studio.sources.sfxr_synth import SFXR_PRESETS, preset_params, synthesize_sfxr
from engine.game_assets.pipeline import generate_game_sfx_batch, generate_sfxr_batch, list_sfx_generators, master_game_audio
from engine.mcp.registry import registry
import engine.mcp.tools  # noqa: F401


def test_sfxr_presets_render_cleanly():
    for preset in sorted(SFXR_PRESETS):
        wav = synthesize_sfxr(preset_params(preset, seed=42), seed=42)
        assert wav.dtype == np.float32
        assert len(wav) >= 128
        assert float(np.max(np.abs(wav))) <= 0.90


def test_foley_v3_and_ambient_v3_render_cleanly():
    for kind in ("clockwork_tick", "pendulum_swing", "steam_vent", "steam_lift", "twin_chime", "glint_tell", "hazard_tell"):
        assert kind in FOLEY_KINDS
        wav = render_foley(kind, 0.4, seed=99)
        assert len(wav) > 100
        assert float(np.max(np.abs(wav))) <= 0.95
    belfry = render_ambient("belfry_wind", 4.0, seed=17)
    assert belfry.ndim == 2 and belfry.shape[1] == 2


def test_master_game_audio_loop_and_sfx(tmp_path: Path):
    sr = 44100
    t = np.arange(sr * 4, dtype=np.float32) / sr
    tone = 0.25 * np.sin(2.0 * np.pi * 220.0 * t)
    stereo = np.column_stack([tone, tone])
    in_wav = tmp_path / "loop.wav"
    sf.write(str(in_wav), stereo, sr, subtype="PCM_16")

    out_ogg = tmp_path / "loop_mastered.ogg"
    res = master_game_audio(in_wav, out_ogg, mode="loop", target_lufs=-14.0, make_loopable=True, bpm=120.0)
    assert out_ogg.is_file()
    assert res["passed"] is True
    assert abs(res["integrated_lufs"] - (-14.0)) <= 1.2
    assert res["true_peak_db"] <= -0.5
    assert res["loop_delta"] <= 0.05

    sfx_res = generate_sfxr_batch(
        [{"event_id": "test_coin", "preset": "pickup_coin", "variations": 2}],
        tmp_path / "sfxr_out",
        export_ogg=True,
    )
    assert sfx_res["count"] == 2
    assert Path(sfx_res["assets"][0]["path"]).is_file()

    batch = generate_game_sfx_batch(
        [{"event_id": "vent", "kind": "steam_vent", "category": "world", "variations": 2}],
        tmp_path / "batch_out",
        export_ogg=True,
    )
    assert batch["count"] == 2
    assert Path(batch["assets"][0]["path"]).suffix == ".ogg"


def test_generators_catalog_and_mcp_tools():
    cat = list_sfx_generators()
    assert cat["commercial_safe"] is True
    assert "sfxr" in cat["generators"]
    assert "cc0_packs" in cat["generators"]
    assert "kenney_interface_sounds" in CC0_PACK_CATALOG
    names = {t["name"] for t in registry.list_tools()}
    for required in (
        "panelflow_list_sfx_generators",
        "panelflow_install_cc0_sfx_pack",
        "panelflow_search_cc0_sfx",
        "panelflow_generate_sfxr",
        "panelflow_generate_game_sfx",
        "panelflow_master_game_audio",
        "panelflow_game_audio_qa",
        "panelflow_generate_game_music",
    ):
        assert required in names, f"Missing MCP tool {required}"


def test_ace_step_15_sft_is_default_music_model():
    import inspect
    from engine.api.routers.game_assets import GameMusicRequest
    from engine.audio.models.music_plan import MusicGenerationRequest
    from engine.audio.providers.ace_step import ACEStepProvider
    from engine.game_assets.pipeline import generate_game_music

    sig_pipeline = inspect.signature(generate_game_music)
    assert sig_pipeline.parameters["model"].default == "acestep-v15-sft"
    assert sig_pipeline.parameters["inference_steps"].default == 50
    assert sig_pipeline.parameters["thinking"].default is True
    assert sig_pipeline.parameters["use_adg"].default is True

    sig_provider = inspect.signature(ACEStepProvider.generate_music_take)
    assert sig_provider.parameters["model"].default == "acestep-v15-sft"
    assert sig_provider.parameters["inference_steps"].default == 50
    assert sig_provider.parameters["thinking"].default is True

    req = GameMusicRequest(cue_id="t", out_wav="out.wav", prompt="warm choir hum")
    assert req.model == "acestep-v15-sft"
    assert req.inference_steps == 50
    assert req.thinking is True

    plan_req = MusicGenerationRequest(prompt="warm choir hum")
    assert plan_req.model == "acestep-v15-sft"
    assert plan_req.inference_steps == 50
    assert plan_req.thinking is True

    tool = next(t for t in registry.list_tools() if t["name"] == "panelflow_generate_game_music")
    props = (tool.get("inputSchema") or tool.get("input_schema"))["properties"]
    assert "acestep-v15-sft" in props["model"]["description"]
