"""Deterministic DSP tests — no GPU required (spec Phase 2)."""
import numpy as np
import pytest

from audio_studio.dsp.cleaner import fade, lead_silence_ms, remove_dc, trim_silence
from audio_studio.dsp.io import read_wav
from audio_studio.dsp.looper import loop_seam_db, make_seamless_loop
from audio_studio.dsp.master import master_to_target, true_peak_dbtp
from audio_studio.dsp.mixer import layer_and_mix
from audio_studio.dsp.processor import apply_gain_db, apply_operations, parametric_eq, resample_speed


def test_trim_removes_lead_silence(tone, sr):
    assert lead_silence_ms(tone, sr) == pytest.approx(100.0, abs=3.0)
    trimmed = trim_silence(tone, sr)
    assert lead_silence_ms(trimmed, sr) < 5.0


def test_remove_dc_and_fade(tone, sr):
    biased = tone + 0.05
    assert np.max(np.abs(np.mean(remove_dc(biased), axis=0))) < 1e-9
    faded = fade(tone, sr, fade_in_ms=10, fade_out_ms=10)
    assert faded[0, 0] == 0.0 and faded[-1, 0] == 0.0


def test_gain_and_eq_and_speed(tone, sr):
    assert np.max(np.abs(apply_gain_db(tone, 0))) == pytest.approx(np.max(np.abs(tone)))
    eqed = parametric_eq(tone, sr, 440, 6.0, q=1.0)
    assert np.isfinite(eqed).all()
    faster = resample_speed(tone, 2.0)
    assert faster.shape[0] == pytest.approx(tone.shape[0] / 2, abs=1)


def test_operations_pipeline(tone, sr):
    ops = [
        {"op": "trim_silence"},
        {"op": "remove_dc"},
        {"op": "highpass", "cutoff_hz": 60},
        {"op": "eq", "freq_hz": 440, "gain_db": 3},
        {"op": "gain_db", "gain_db": -3},
        {"op": "fade", "fade_in_ms": 5, "fade_out_ms": 5},
        {"op": "reverb_ir", "wet_mix": 0.12},
    ]
    out, applied = apply_operations(tone, sr, ops)
    assert applied == [o["op"] for o in ops]
    assert np.isfinite(out).all() and out.shape[0] > 1000


def test_master_to_target_lufs_and_ceiling(tone, sr):
    mastered, metrics = master_to_target(tone, sr, target_lufs=-14.0, ceiling_dbtp=-1.0)
    assert metrics["integrated_lufs"] == pytest.approx(-14.0, abs=1.5)
    assert metrics["true_peak_dbtp"] <= -0.9
    assert true_peak_dbtp(mastered) <= -0.9


def test_seamless_loop_reduces_seam(tone, sr):
    looped = make_seamless_loop(tone, sr, crossfade_ms=100)
    assert loop_seam_db(looped) <= loop_seam_db(tone)
    assert np.isfinite(looped).all()


def test_layer_and_mix(tmp_wav, sr):
    path, tone, _ = tmp_wav
    mix, metrics = layer_and_mix(
        [{"file": path, "offset_ms": 0, "gain_db": 0, "pan": 0},
         {"file": path, "offset_ms": 200, "gain_db": -6, "pan": 0.5}],
        sr, wet_mix=0.12)
    assert mix.shape[1] == 2
    assert metrics["duration_sec"] > 0.7
    assert np.isfinite(mix).all()


def test_wav_round_trip(tmp_wav, tmp_path):
    from audio_studio.dsp.io import write_wav
    path, tone, sr = tmp_wav
    out = tmp_path / "roundtrip.wav"
    write_wav(out, tone, sr)
    back, back_sr = read_wav(out)
    assert back_sr == sr
    assert back.shape == tone.shape
    assert np.allclose(back, tone, atol=1e-3)
