from __future__ import annotations

import shutil
import subprocess

import pytest

from engine.studio_team.gates.watch import PROFILES, PictureVerdict, RenderProfile, probe, run_watch_gate

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
SMALL = RenderProfile("test_small", 320, 240, 2.0, 30.0)
V = "{n}=s=320x240:r=25:d={d}"


def _make(path, segments, audio="tone", audio_d=None):
    """segments: list of (kind, seconds), kind in testsrc2 | black | red."""
    args = [FFMPEG, "-v", "error", "-y"]
    for kind, d in segments:
        if kind == "testsrc2":
            args += ["-f", "lavfi", "-i", f"testsrc2=s=320x240:r=25:d={d}"]
        else:
            args += ["-f", "lavfi", "-i", f"color=c={kind}:s=320x240:r=25:d={d}"]
    n = len(segments)
    total = sum(d for _, d in segments)
    graph = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0,format=yuv420p[v]"
    if audio:
        src = "sine=f=997:r=48000" if audio == "tone" else "anullsrc=r=48000:cl=mono"
        args += ["-f", "lavfi", "-t", str(audio_d or total), "-i", src]
    args += ["-filter_complex", graph, "-map", "[v]"]
    if audio:
        args += ["-map", f"{n}:a", "-c:a", "aac"]
    args += ["-c:v", "libx264", str(path)]
    subprocess.run(args, check=True)
    return path


def ok_checker(frames):
    return [PictureVerdict(str(f), i * 1.0, "pass", "clean") for i, f in enumerate(frames)]


def test_probe_reads_basics(tmp_path):
    p = _make(tmp_path / "a.mp4", [("testsrc2", 4)])
    info = probe(p)
    assert (info["width"], info["height"]) == (320, 240) and info["duration_s"] == pytest.approx(4.0, abs=0.2)
    assert info["has_audio"] and info["fps"] == pytest.approx(25.0)


def test_clean_video_passes(tmp_path):
    p = _make(tmp_path / "a.mp4", [("testsrc2", 6)])
    r = run_watch_gate(p, profile=SMALL, frames=3, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "pass", r.to_dict()
    assert len(r.evidence["frames"]) == 3 and all((tmp_path / "w").glob("*.png"))


def test_wrong_resolution_fails(tmp_path):
    p = _make(tmp_path / "a.mp4", [("testsrc2", 6)])
    r = run_watch_gate(p, profile=RenderProfile("big", 1080, 1920, 2, 30), frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "fail" and r.evidence["width"] == 320
    assert any(x.role == "editor" for x in r.redo)


def test_duration_outside_profile_fails(tmp_path):
    p = _make(tmp_path / "a.mp4", [("testsrc2", 6)])
    r = run_watch_gate(p, profile=RenderProfile("long", 320, 240, 20, 30), frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "fail" and "duration" in r.summary


def test_black_frames_in_the_middle_fail(tmp_path):
    p = _make(tmp_path / "b.mp4", [("testsrc2", 3), ("black", 1.5), ("testsrc2", 3)])
    r = run_watch_gate(p, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "fail" and r.evidence["black"] and "black" in r.summary


def test_fade_from_black_at_the_start_is_allowed(tmp_path):
    p = _make(tmp_path / "b.mp4", [("black", 0.8), ("testsrc2", 5)])
    r = run_watch_gate(p, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "pass", r.to_dict()


def test_frozen_picture_fails(tmp_path):
    p = _make(tmp_path / "f.mp4", [("testsrc2", 2), ("red", 4), ("testsrc2", 2)])
    r = run_watch_gate(p, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "fail" and r.evidence["frozen"]
    assert any(x.role == "animator" for x in r.redo)


def test_long_silence_fails(tmp_path):
    p = _make(tmp_path / "s.mp4", [("testsrc2", 6)], audio="silence")
    r = run_watch_gate(p, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "fail" and r.evidence["silence"]


def test_audio_video_length_gap_fails(tmp_path):
    p = _make(tmp_path / "g.mp4", [("testsrc2", 8)], audio_d=3)
    r = run_watch_gate(p, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "fail" and r.evidence["av_gap_s"] > 2


def test_picture_defect_fails_and_names_the_frame(tmp_path):
    p = _make(tmp_path / "a.mp4", [("testsrc2", 6)])

    def bad(frames):
        return [PictureVerdict(str(frames[0]), 1.0, "fail", "extra hand"), *ok_checker(frames[1:])]

    r = run_watch_gate(p, profile=SMALL, frames=3, workdir=tmp_path / "w", picture_check=bad)
    assert r.status == "fail" and "extra hand" in str(r.evidence["picture_problems"])
    assert any(x.role == "image_artist" for x in r.redo)


def test_picture_checker_error_is_not_verified(tmp_path):
    p = _make(tmp_path / "a.mp4", [("testsrc2", 6)])

    def boom(frames):
        raise RuntimeError("models missing")

    r = run_watch_gate(p, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=boom)
    assert r.status == "not_verified" and any("picture" in x for x in r.not_verified)
    assert "models missing" not in str(r.to_dict())  # class name only


def test_unreadable_file_is_not_verified(tmp_path):
    r = run_watch_gate(tmp_path / "nope.mp4", profile=SMALL, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "not_verified"


def test_profiles_exist():
    assert PROFILES["short_vertical"].width == 1080 and PROFILES["short_vertical"].height == 1920


def test_container_without_audio_length_is_not_verified(tmp_path):
    p = _make(tmp_path / "m.mp4", [("testsrc2", 6)])
    mkv = tmp_path / "m.mkv"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(p), "-c:v", "copy", "-c:a", "pcm_s16le", str(mkv)], check=True)
    r = run_watch_gate(mkv, profile=SMALL, frames=2, workdir=tmp_path / "w", picture_check=ok_checker)
    assert r.status == "not_verified" and any("audio/video length gap" in x for x in r.not_verified)
