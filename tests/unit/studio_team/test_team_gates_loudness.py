from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest
import soundfile as sf

from engine.studio_team.gates.loudness import ducking_depth, measure_audio, run_loudness_gate

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")


def _tone(path, db_peak: float, seconds: float = 6.0, fmt: str = "pcm_s16le"):
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f=997:d={seconds}:r=48000",
                    "-af", f"volume={db_peak + 18.06}dB:precision=float", "-c:a", fmt, str(path)], check=True)
    return path


def test_good_level_passes(tmp_path):
    p = _tone(tmp_path / "good.wav", -10.3)  # sine at -10.3 dBFS peak is about -14 LUFS
    r = run_loudness_gate(p)
    assert r.status == "pass", r.to_dict()
    assert abs(r.evidence["integrated_lufs"] + 14.0) < 1.0
    assert r.evidence["true_peak_db"] <= -1.0


def test_too_loud_and_clipped_fails_with_numbers(tmp_path):
    p = _tone(tmp_path / "loud.wav", 9.0)  # int16 output clamps: a hard clip
    r = run_loudness_gate(p)
    assert r.status == "fail"
    assert r.evidence["integrated_lufs"] > -10 and r.evidence["clipped_runs"] > 0
    assert any(x.role == "voice_audio" for x in r.redo)


def test_too_quiet_fails(tmp_path):
    r = run_loudness_gate(_tone(tmp_path / "quiet.wav", -40.0))
    assert r.status == "fail" and r.evidence["integrated_lufs"] < -20


def test_silent_file_fails(tmp_path):
    p = tmp_path / "s.wav"
    sf.write(str(p), np.zeros(48000 * 3, dtype="float32"), 48000)
    r = run_loudness_gate(p)
    assert r.status == "fail" and "silent" in r.summary.lower()


def test_no_audio_stream_fails(tmp_path):
    p = tmp_path / "v.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=160x90:d=2", "-pix_fmt", "yuv420p", str(p)], check=True)
    r = run_loudness_gate(p)
    assert r.status == "fail" and "no audio" in r.summary.lower()
    assert any(x.role == "editor" for x in r.redo)


def test_missing_file_is_not_verified(tmp_path):
    r = run_loudness_gate(tmp_path / "nope.wav")
    assert r.status == "not_verified"


def _stems(tmp_path, duck_db: float):
    sr = 16000
    t = np.arange(sr * 10) / sr
    voice = np.where((t % 4) < 2, 0.3 * np.sin(2 * np.pi * 220 * t), 0.0).astype("float32")  # voice on 0-2, 4-6, 8-10 s
    rng = np.random.default_rng(1)
    music = (0.1 * rng.standard_normal(t.size)).astype("float32")
    music = np.where((t % 4) < 2, music * 10 ** (duck_db / 20), music).astype("float32")
    vp, mp = tmp_path / "voice.wav", tmp_path / "music.wav"
    sf.write(str(vp), voice, sr)
    sf.write(str(mp), music, sr)
    return vp, mp


def test_ducking_measured(tmp_path):
    vp, mp = _stems(tmp_path, -12.0)
    d = ducking_depth(vp, mp)
    assert d is not None and 10 < d["duck_db"] < 14


def test_music_without_stems_is_not_verified(tmp_path):
    p = _tone(tmp_path / "good.wav", -10.3)
    r = run_loudness_gate(p, has_music=True)
    assert r.status == "not_verified" and any("ducking" in x for x in r.not_verified)


def test_ducking_too_shallow_fails(tmp_path):
    vp, mp = _stems(tmp_path, -1.0)
    p = _tone(tmp_path / "good.wav", -10.3, seconds=10)
    r = run_loudness_gate(p, voice_stem=vp, music_stem=mp, has_music=True)
    assert r.status == "fail" and r.evidence["duck_db"] < 4


def test_ducking_ok_passes(tmp_path):
    vp, mp = _stems(tmp_path, -12.0)
    p = _tone(tmp_path / "good.wav", -10.3, seconds=10)
    r = run_loudness_gate(p, voice_stem=vp, music_stem=mp, has_music=True)
    assert r.status == "pass", r.to_dict()


def test_measure_audio_reports_numbers(tmp_path):
    m = measure_audio(_tone(tmp_path / "t.wav", -10.3))
    assert m["has_audio"] and m["channels"] == 1 and m["duration_s"] == pytest.approx(6.0, abs=0.1)
