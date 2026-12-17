"""MCP contract tests: server exposes all 11 tools; DSP/QA/manifest tools work end-to-end on synthetic audio."""
import asyncio
import json

import pytest

from audio_studio.mcp_server.server import mcp
from audio_studio.mcp_server import tools_editing, tools_mixing, tools_qa_manifest

EXPECTED_TOOLS = {
    "inspect_project_audio", "generate_sfx", "generate_music", "generate_voice",
    "edit_voice_expression", "separate_stems", "edit_audio_clip", "layer_and_mix",
    "master_and_export", "evaluate_audio_qc", "update_audio_asset",
}


def test_all_eleven_tools_registered():
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert EXPECTED_TOOLS <= names


def test_generation_without_model_returns_structured_error():
    from audio_studio.mcp_server import tools_generation
    result = asyncio.run(tools_generation.generate_sfx("heavy oak door creak", duration_sec=1.0,
                                                       layer_role="body", variations=1, seed=5,
                                                       engine="ming-omni-tts"))
    assert result["error_code"] == "MODEL_NOT_FOUND"
    assert result["recoverable"] is True


def test_edit_master_qc_update_roundtrip(tmp_wav, tmp_path, monkeypatch):
    from audio_studio import paths
    # Redirect workspace outputs to tmp so the repo workspace stays clean.
    for attr in ("MASTERED_DIR", "RAW_DIR", "STEMS_DIR"):
        monkeypatch.setattr(paths, attr, tmp_path / attr.lower().replace("_dir", ""))
        (tmp_path / attr.lower().replace("_dir", "")).mkdir(parents=True, exist_ok=True)
    import audio_studio.mcp_server.tools_editing as te
    import audio_studio.mcp_server.tools_mixing as tm
    monkeypatch.setattr(te, "MASTERED_DIR", tmp_path / "mastered")
    monkeypatch.setattr(tm, "MASTERED_DIR", tmp_path / "mastered")
    monkeypatch.setattr(paths, "MANIFEST_PATH", tmp_path / "audio_manifest.json")
    monkeypatch.setattr("audio_studio.manifest.MANIFEST_PATH", tmp_path / "audio_manifest.json")
    (tmp_path / "audio_manifest.json").write_text('{"schema_version":"1.0.0","project":"PanelFlow Studio","assets":[]}')

    src, _tone, _sr = tmp_wav
    edited = te.edit_audio_clip(src, [{"op": "trim_silence"}, {"op": "gain_db", "gain_db": -2}], output_name="edited.wav")
    assert "error_code" not in edited, edited
    assert edited["applied_ops"] == ["trim_silence", "gain_db"]

    mastered = tm.master_and_export(edited["output_file"], "sfx", formats=["wav", "ogg"], sample_rate=48000)
    assert "error_code" not in mastered, mastered
    assert mastered["integrated_lufs"] == pytest.approx(-12.0, abs=2.0)
    assert mastered["true_peak_dbtp"] <= -0.9

    qc = tools_qa_manifest.evaluate_audio_qc_tool(mastered["exported_files"]["wav"], "", "sfx")
    assert qc["passed"], qc["failures"]

    updated = tools_qa_manifest.update_audio_asset(
        "sfx_test_tone", [mastered["exported_files"]["wav"]], mastered["recipe_path"],
        {"passed": True, "metrics": qc["metrics"]}, "approved", bus="sfx",
        description="synthetic test tone", sources=[{"raw_file": edited["output_file"], "engine": "test-fixture", "license": "MIT", "seed": 1}])
    assert "error_code" not in updated, updated
    assert updated["version"] == 1

    manifest = json.loads((tmp_path / "audio_manifest.json").read_text())
    asset = manifest["assets"][0]
    assert asset["status"] == "approved" and asset["active_version"] == 1
    assert asset["variations"][0]["sources"][0]["license"] == "MIT"


def test_license_blocklist():
    from audio_studio.errors import AudioStudioError
    from audio_studio.licensing import assert_license_allowed
    with pytest.raises(AudioStudioError) as ei:
        assert_license_allowed("Spotify Pedalboard", "GPL-3.0")
    assert ei.value.error_code == "LICENSE_BLOCKED"
    assert_license_allowed("ACE-Step", "MIT")  # does not raise
