"""Synthetic QA gate tests: clipping/silence/loudness pass+fail (spec Phase 2)."""
import numpy as np
import soundfile as sf

from audio_studio.mcp_server.helpers import evaluate_qc
from audio_studio.qa.acoustic_metrics import acoustic_metrics


def _write(tmp_path, name, data, sr=48000):
    p = tmp_path / name
    sf.write(str(p), np.clip(data, -1, 1).astype("float32"), sr)
    return str(p)


def test_clean_tone_passes_sfx_after_mastering(tmp_path, tone, sr):
    from audio_studio.dsp.master import master_to_target
    x, _ = master_to_target(tone, sr, target_lufs=-12.0, ceiling_dbtp=-1.0)
    # Remove the 100ms lead so sfx lead-silence (<5ms) passes too.
    from audio_studio.dsp.cleaner import trim_silence
    x = trim_silence(x, sr)
    path = _write(tmp_path, "clean.wav", x, sr)
    result = evaluate_qc(path, intended_prompt="", bus="sfx")
    assert result["passed"], result["failures"]


def test_clipping_fails(tmp_path, sr):
    t = np.arange(int(0.5 * sr)) / sr
    loud = np.column_stack([np.sin(2 * np.pi * 220 * t), np.sin(2 * np.pi * 220 * t)]) * 1.5
    path = _write(tmp_path, "clipped.wav", loud, sr)  # clipped on write to [-1,1]
    metrics = acoustic_metrics(np.column_stack([np.ones(int(0.5 * sr)), np.ones(int(0.5 * sr))]), sr)
    assert metrics["clipping_fraction"] > 0.9
    result = evaluate_qc(path, intended_prompt="", bus="sfx")
    assert not result["passed"]


def test_lead_silence_fails_sfx(tmp_path, tone, sr):
    path = _write(tmp_path, "lead.wav", tone, sr)
    result = evaluate_qc(path, intended_prompt="", bus="sfx")
    assert not result["passed"]
    assert any("Lead silence" in f for f in result["failures"])
    assert any("Trim" in f for f in result["suggested_fixes"])


def test_silent_file_fails(tmp_path, sr):
    silent = np.zeros((sr // 2, 2))
    path = _write(tmp_path, "silent.wav", silent, sr)
    result = evaluate_qc(path, intended_prompt="", bus="voice")
    assert not result["passed"]


def test_unknown_bus_rejected(tmp_path, tone, sr):
    path = _write(tmp_path, "x.wav", tone, sr)
    try:
        evaluate_qc(path, bus="bogus")
        raise AssertionError("expected INVALID_INPUT")
    except Exception as exc:
        assert getattr(exc, "error_code", None) == "INVALID_INPUT"
