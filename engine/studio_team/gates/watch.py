"""Sampled-frame final watch of the finished file (T0 rules + the existing picture gates).

Checks: render profile (size, duration, audio present, A/V length gap), black / frozen picture and long silence over the WHOLE file
(ffmpeg blackdetect / freezedetect / silencedetect), and N frames sampled at full resolution and handed to a picture checker
(default: the existing ImageInspector; never thumbnails). Thresholds marked OUR_* are ours, not YouTube's.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from .schema import GateResult, Redo, derive_status
from .loudness import FFMPEG, FFPROBE

OUR_MIN_BLACK_S = 0.5      # black shorter than this is ignored
OUR_EDGE_BLACK_S = 1.5     # black touching the first/last frame is allowed up to this (fade in/out)
OUR_MIN_FROZEN_S = 2.5     # a picture that does not change at all for this long
OUR_MIN_SILENCE_S = 3.0    # no sound at all (below -50 dB) for this long
OUR_MAX_AV_GAP_S = 0.6     # difference between audio and video stream length


@dataclass(frozen=True)
class RenderProfile:
    name: str
    width: int
    height: int
    min_s: float
    max_s: float
    pix_fmt: str = "yuv420p"
    freeze_limit_s: float = OUR_MIN_FROZEN_S  # a stills-only video may need a longer limit (a render-profile setting, not a constant)


PROFILES = {
    # 20-32 s is the crew's own Shorts length target (AGENTS.md / shorts-reels-production skill), not a YouTube limit.
    "short_vertical": RenderProfile("short_vertical", 1080, 1920, 15.0, 60.0),
    "landscape_1080p": RenderProfile("landscape_1080p", 1920, 1080, 30.0, 3600.0),
}


@dataclass
class PictureVerdict:
    frame: str
    time_s: float
    status: str  # pass | fail | not_verified
    detail: str = ""


PictureCheck = Callable[[Sequence[Path]], List[PictureVerdict]]


def probe(path: Path) -> dict:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, timeout=60)
    data = json.loads(out.stdout or "{}")
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise ValueError("no video stream")

    def dur(s: Optional[dict]) -> Optional[float]:
        try:
            return float(s["duration"]) if s and s.get("duration") not in (None, "N/A") else None
        except (TypeError, ValueError):
            return None

    num, _, den = str(video.get("avg_frame_rate", "0/1")).partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    fmt_dur = float((data.get("format") or {}).get("duration") or 0.0)
    return {"width": int(video["width"]), "height": int(video["height"]), "fps": round(fps, 3), "pix_fmt": video.get("pix_fmt"),
            "codec": video.get("codec_name"), "duration_s": dur(video) or fmt_dur, "has_audio": audio is not None,
            "audio_duration_s": dur(audio), "format_duration_s": fmt_dur}


def _detect(path: Path, has_audio: bool, freeze_s: float = OUR_MIN_FROZEN_S) -> tuple:
    args = [FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vf",
            f"blackdetect=d={OUR_MIN_BLACK_S}:pix_th=0.10,freezedetect=d={freeze_s}"]
    if has_audio:
        args += ["-af", f"silencedetect=n=-50dB:d={OUR_MIN_SILENCE_S}"]
    args += ["-f", "null", "-"]
    done = subprocess.run(args, capture_output=True, text=True, timeout=1800)
    return done.returncode, done.stderr


def _intervals(text: str, total: float) -> dict:
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+)\s+black_end:([\d.]+)", text)]
    starts = [float(x) for x in re.findall(r"freeze_start:\s*([\d.]+)", text)]
    durs = [float(x) for x in re.findall(r"freeze_duration:\s*([\d.]+)", text)]
    frozen = [(s, s + (durs[i] if i < len(durs) else max(total - s, 0.0))) for i, s in enumerate(starts)]
    sil_s = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", text)]
    sil_d = [float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", text)]
    silence = [(max(s, 0.0), max(s, 0.0) + (sil_d[i] if i < len(sil_d) else max(total - s, 0.0))) for i, s in enumerate(sil_s)]
    r = lambda xs: [(round(a, 2), round(b, 2)) for a, b in xs]
    return {"black": r(black), "frozen": r(frozen), "silence": r(silence)}


def _extract_frames(path: Path, duration: float, count: int, workdir: Path) -> List[tuple]:
    workdir.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(count):
        t = duration * (i + 0.5) / count
        f = workdir / f"frame_{i:02d}_{t:07.2f}s.png"
        subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", str(f)],
                       check=True, timeout=120)
        if f.is_file():
            out.append((f, t))
    return out


def default_picture_check(run_text_check: bool = False) -> PictureCheck:
    """The existing ImageInspector on each full-resolution frame (anatomy, faces, stray text). Raises when the models are not ready, so
    the gate reports `not_verified` instead of a pass. Stray-text judging is only for videos WITHOUT burned-in captions."""
    def check(frames: Sequence[Path]) -> List[PictureVerdict]:
        from engine.inspector.image_inspector import ImageInspector

        inspector = ImageInspector()
        if not inspector.is_ready():
            raise RuntimeError("inspector models are not ready")
        verdicts = []
        for i, f in enumerate(frames):
            d = inspector.inspect(f)
            vlm_ran = bool(getattr(getattr(inspector, "config", None), "enable_vlm", True)) and bool(getattr(inspector, "judges", True))
            if d.incomplete:
                verdicts.append(PictureVerdict(str(f), float(i), "not_verified", "stages not run: " + ", ".join(d.incomplete)))
            elif d.status == "PASS" and (not vlm_ran or (d.metadata or {}).get("skipped_rules")):
                # A PASS from the CPU stages alone (audit 2026-11-20: 0 of 14 defects caught) or with rules skipped is not a verification.
                verdicts.append(PictureVerdict(str(f), float(i), "not_verified", "CPU-only or partial inspector run: a PASS does not count"))
            elif d.status == "PASS":
                verdicts.append(PictureVerdict(str(f), float(i), "pass", d.summary[:160]))
            else:
                verdicts.append(PictureVerdict(str(f), float(i), "fail", (d.summary or d.status)[:160]))
        if run_text_check:
            import asyncio

            from engine.original.anatomy.text_check import has_stray_text

            if not inspector.judges:
                raise RuntimeError("no vision judge for the stray-text check")
            for i, f in enumerate(frames):
                found = asyncio.run(has_stray_text(inspector.judges[0], Path(f).read_bytes()))
                if found is True:
                    verdicts.append(PictureVerdict(str(f), float(i), "fail", "stray text in the picture"))
                elif found is None:
                    verdicts.append(PictureVerdict(str(f), float(i), "not_verified", "text judge gave no clear answer"))
        return verdicts

    return check


def run_watch_gate(video: Path, *, profile: RenderProfile, frames: int = 6, workdir: Path,
                   picture_check: Optional[PictureCheck] = None, burned_in_captions: bool = True) -> GateResult:
    video = Path(video)
    evidence: dict = {"file": str(video), "profile": profile.name}
    try:
        info = probe(video)
        total = float(info["duration_s"])
        if total <= 0:
            raise ValueError("zero duration")
    except Exception as exc:
        return GateResult("final_watch", "not_verified", f"could not read the video ({type(exc).__name__})", evidence, [],
                          ["render profile", "black/frozen/silent check", "sampled frames"])
    evidence.update(info)
    checks: List[str] = []
    notes: List[str] = []
    redo: List[Redo] = []
    unverified: List[str] = []

    def bad(note: str, role: str, what: str) -> None:
        checks.append("fail")
        notes.append(note)
        redo.append(Redo(role, what))

    if (info["width"], info["height"]) != (profile.width, profile.height):
        bad(f"size {info['width']}x{info['height']} instead of {profile.width}x{profile.height}", "editor",
            f"render at {profile.width}x{profile.height}")
    if info["pix_fmt"] != profile.pix_fmt:
        bad(f"pixel format {info['pix_fmt']} instead of {profile.pix_fmt}", "editor", f"render with pix_fmt {profile.pix_fmt}")
    if not (profile.min_s <= total <= profile.max_s):
        bad(f"duration {total:.1f}s outside {profile.min_s:g}-{profile.max_s:g}s", "producer",
            "re-plan the length or re-cut to the profile")
    if not info["has_audio"]:
        bad("no audio stream", "editor", "render with the audio track")
    else:
        if info["audio_duration_s"] is None:  # e.g. Matroska does not report a stream length: say so, do not assume a gap of zero
            checks.append("not_verified")
            unverified.append("audio/video length gap: this container does not report the audio stream length")
        else:
            gap = abs(info["audio_duration_s"] - total)
            evidence["av_gap_s"] = round(gap, 2)
            if gap > OUR_MAX_AV_GAP_S:
                bad(f"audio and video differ by {gap:.1f}s", "editor", "re-cut so audio and picture end together")
    if True:  # always scan: every defect is listed, not only the first
        try:
            rc, log_text = _detect(video, info["has_audio"], profile.freeze_limit_s)
            if rc != 0:
                raise RuntimeError("scan failed")
            iv = _intervals(log_text, total)
        except Exception as exc:
            iv = None
            checks.append("not_verified")
            unverified.append(f"black/frozen/silence scan failed ({type(exc).__name__})")
        if iv is not None:
            evidence.update(iv)
            checks.append("pass")  # the scan ran to the end; each defect found below adds its own fail
            mid_black = [(a, b) for a, b in iv["black"]
                         if not ((a <= 0.1 or b >= total - 0.1) and (b - a) <= OUR_EDGE_BLACK_S)]
            if mid_black:
                bad(f"black picture {mid_black[0][0]:.1f}-{mid_black[0][1]:.1f}s", "editor", "replace the black section with the intended shot")
            if iv["frozen"]:
                bad(f"picture frozen {iv['frozen'][0][0]:.1f}-{iv['frozen'][0][1]:.1f}s", "animator", "the clip stalls: regenerate or re-time it")
            if iv["silence"]:
                bad(f"silence {iv['silence'][0][0]:.1f}-{iv['silence'][0][1]:.1f}s", "voice_audio", "narration/sound drops out: re-render the audio")
    frames_dir = Path(workdir)
    picture_problems: List[str] = []
    try:
        sampled = _extract_frames(video, total, max(1, frames), frames_dir)
        evidence["frames"] = [{"file": str(f), "time_s": round(t, 2)} for f, t in sampled]
        checker = picture_check or default_picture_check(run_text_check=not burned_in_captions)
        verdicts = checker([f for f, _ in sampled]) if sampled else []
        if len(sampled) != max(1, frames):
            raise RuntimeError("not every frame could be extracted")
        if not verdicts or {Path(v.frame).name for v in verdicts} != {f.name for f, _ in sampled}:
            raise RuntimeError("picture verdicts do not cover every sampled frame")
        for v in verdicts:
            if v.status == "fail":
                picture_problems.append(f"{Path(v.frame).name}: {v.detail}")
        evidence["picture_problems"] = picture_problems
        evidence["picture_verdicts"] = [{"frame": Path(v.frame).name, "status": v.status} for v in verdicts]
        if picture_problems:
            bad(f"{len(picture_problems)} sampled picture(s) failed the picture checks", "image_artist", "redo the flagged pictures")
        elif any(v.status == "not_verified" for v in verdicts):
            checks.append("not_verified")
            unverified.append("picture checks: some stages did not run on the sampled frames")
        else:
            checks.append("pass")
    except Exception as exc:
        checks.append("not_verified")
        unverified.append(f"picture checks did not run ({type(exc).__name__})")
    if burned_in_captions:
        evidence["stray_text_check"] = "skipped on final frames: burned-in captions are legitimate text (run it on the source pictures)"
    evidence["sampling"] = f"{len(evidence.get('frames', []))} full-resolution frames of {total:.0f}s; black/frozen/silence scan covers the whole file"
    status = derive_status(checks)
    summary = "; ".join(notes) if notes else ("all checks passed" if status == "pass" else "; ".join(unverified) or "not verified")
    return GateResult("final_watch", status, summary, evidence, redo if status == "fail" else [], unverified)
