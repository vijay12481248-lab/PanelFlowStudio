"""Loudness / true-peak / clipping / ducking gate (T0: ffmpeg ebur128 + numpy, no model).

Targets come from `engine.audio.studio.master` (YouTube: -14 LUFS integrated, -1.0 dBTP). The tolerance, the clipping rule and
the minimum ducking depth are OUR rules (OUR_*), not YouTube's. Ducking needs the voice and music stems; from a finished mix
alone it cannot be measured, so music without stems is `not_verified`.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

from .schema import GateResult, Redo, derive_status

OUR_TOLERANCE_LU = 1.5      # integrated loudness may differ from the target by this much (mastering itself uses 0.5)
OUR_MAX_CLIPPED_RUNS = 0    # runs of >= 3 consecutive samples at full scale
OUR_MIN_DUCK_DB = 4.0       # music must sit at least this much lower while the voice speaks
_WINDOW_S = 0.05
_SR = 16000

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def _float(text: str) -> float:
    return float("-inf") if "inf" in text else float(text)


def _probe_audio(path: Path) -> dict:
    out = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels,codec_name",
                          "-show_entries", "format=duration", "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError("ffprobe could not read the file")
    data = json.loads(out.stdout or "{}")
    streams = data.get("streams") or []
    dur = (data.get("format") or {}).get("duration")
    return {"has_audio": bool(streams), "channels": int(streams[0]["channels"]) if streams else 0,
            "duration_s": float(dur) if dur else 0.0}


def _clipped_runs(path: Path, channels: int) -> int:
    proc = subprocess.Popen([FFMPEG, "-v", "error", "-i", str(path), "-vn", "-map", "0:a:0", "-f", "f32le", "-acodec", "pcm_f32le", "-"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    frame = 4 * channels
    chunk = frame * 48000 * 10
    runs, carry = 0, b""
    tail_m = np.zeros((0, channels), bool)   # last two rows of the previous chunk: a run may straddle the chunk edge
    prev_t = np.zeros((1, channels), bool)
    try:
        while True:
            buf = proc.stdout.read(chunk)
            if not buf:
                break
            buf = carry + buf
            use = len(buf) - len(buf) % frame
            carry = buf[use:]
            a = np.frombuffer(buf[:use], dtype="<f4").reshape(-1, channels)
            m = np.vstack([tail_m, np.abs(a) >= 0.999])
            if len(m) >= 3:
                t = m[:-2] & m[1:-1] & m[2:]
                prev = np.vstack([prev_t, t[:-1]])
                runs += int(np.sum(t & ~prev))  # a run longer than 3 counts once, also across a chunk edge
                prev_t = t[-1:]
            tail_m = m[-2:]
    finally:
        proc.stdout.close()
        rc = proc.wait(timeout=60)
    if rc != 0:
        raise RuntimeError("ffmpeg could not decode the audio")
    return runs


def measure_audio(path: Path) -> dict:
    """Integrated LUFS, loudness range, true peak (dBTP), clipped runs, duration. Raises FileNotFoundError / RuntimeError."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    info = _probe_audio(path)
    if not info["has_audio"]:
        return {**info, "integrated_lufs": None, "lra": None, "true_peak_db": None, "clipped_runs": 0}
    proc = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg ebur128 failed")
    text = proc.stderr
    summary = text[text.rfind("Summary:"):] if "Summary:" in text else ""
    i = re.search(r"\bI:\s+(-?[\d.]+|-?inf)\s+LUFS", summary)
    lra = re.search(r"\bLRA:\s+(-?[\d.]+|-?inf)\s+LU\b", summary)
    peak = re.search(r"\bPeak:\s+(-?[\d.]+|-?inf)\s+dBFS", summary)
    if not (i and peak):
        raise RuntimeError("ffmpeg ebur128 gave no summary")
    return {**info, "integrated_lufs": _float(i.group(1)), "lra": _float(lra.group(1)) if lra else None,
            "true_peak_db": _float(peak.group(1)), "clipped_runs": _clipped_runs(path, info["channels"])}


def _decode_mono(path: Path) -> np.ndarray:
    out = subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(_SR), "-f", "f32le", "-"],
                         capture_output=True, timeout=300)
    return np.frombuffer(out.stdout, dtype="<f4")


def _window_db(x: np.ndarray) -> np.ndarray:
    n = int(_SR * _WINDOW_S)
    k = len(x) // n
    if k == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(x[: k * n].reshape(k, n) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-7))


def ducking_depth(voice: Path, music: Path) -> Optional[dict]:
    """How many dB lower the music sits while the voice speaks (median over 50 ms windows). None when it cannot be measured
    (no speech, no gaps between speech, or no music audible in the gaps)."""
    v, m = _window_db(_decode_mono(voice)), _window_db(_decode_mono(music))
    n = min(len(v), len(m))
    if n < 20:
        return None
    v, m = v[:n], m[:n]
    speaking = v > max(float(v.max()) - 30.0, -60.0)
    if speaking.sum() < 10 or (~speaking).sum() < 10:
        return None
    gap_db, talk_db = float(np.median(m[~speaking])), float(np.median(m[speaking]))
    if gap_db < -60.0:
        return None
    return {"music_in_gaps_db": round(gap_db, 1), "music_under_voice_db": round(talk_db, 1), "duck_db": round(gap_db - talk_db, 1)}


def run_loudness_gate(media: Path, *, voice_stem: Optional[Path] = None, music_stem: Optional[Path] = None,
                      has_music: bool = False, tolerance_lu: float = OUR_TOLERANCE_LU) -> GateResult:
    from engine.audio.studio.master import get_standard_spec

    media = Path(media)
    spec = get_standard_spec("youtube")
    target, ceiling = float(spec["target_lufs"]), float(spec["max_true_peak_db"])
    evidence: dict = {"file": str(media), "target_lufs": target, "tolerance_lu": tolerance_lu, "max_true_peak_db": ceiling,
                      "rule_source": "engine.audio.studio.master (YouTube), tolerance/clipping/ducking are OUR rules"}
    try:
        m = measure_audio(media)
    except Exception as exc:  # unreadable file, ffmpeg missing: we did not measure
        return GateResult("loudness", "not_verified", f"could not measure the audio ({type(exc).__name__})", evidence, [],
                          ["integrated loudness", "true peak", "clipping", "ducking"])
    evidence.update({k: m[k] for k in ("integrated_lufs", "lra", "true_peak_db", "clipped_runs", "duration_s", "channels")})
    if not m["has_audio"]:
        return GateResult("loudness", "fail", "the file has no audio stream", evidence, [Redo("editor", "render the video with its audio track")])
    lufs, tp = m["integrated_lufs"], m["true_peak_db"]
    if lufs is None or not math.isfinite(lufs) or lufs <= -69.0:  # ebur128 reports about -70 for digital silence
        return GateResult("loudness", "fail", "the audio is silent", evidence, [Redo("voice_audio", "the mix has no sound: re-render the audio")])
    checks, redo, notes, unverified = [], [], [], []
    if abs(lufs - target) > tolerance_lu:
        checks.append("fail")
        notes.append(f"integrated {lufs:.1f} LUFS vs target {target:.0f} +-{tolerance_lu:g}")
        redo.append(Redo("voice_audio", f"re-master to {target:.0f} LUFS (measured {lufs:.1f})"))
    else:
        checks.append("pass")
    if tp > ceiling + 0.1:
        checks.append("fail")
        notes.append(f"true peak {tp:.1f} dBTP above {ceiling:.1f}")
        redo.append(Redo("voice_audio", f"limit true peak to {ceiling:.1f} dBTP (measured {tp:.1f})"))
    else:
        checks.append("pass")
    if m["clipped_runs"] > OUR_MAX_CLIPPED_RUNS:
        checks.append("fail")
        notes.append(f"{m['clipped_runs']} clipped runs")
        redo.append(Redo("voice_audio", "remove clipping: lower gain before the limiter"))
    else:
        checks.append("pass")
    if voice_stem and music_stem:
        try:
            d = ducking_depth(Path(voice_stem), Path(music_stem))
        except Exception:
            d = None
        if d is None:
            checks.append("not_verified")
            unverified.append("ducking: the stems gave no measurable speech/gap/music (no speech, no pauses or no music audible)")
        else:
            evidence.update(d)
            if d["duck_db"] < OUR_MIN_DUCK_DB:
                checks.append("fail")
                notes.append(f"music only {d['duck_db']:.1f} dB lower under the voice (needs {OUR_MIN_DUCK_DB:g})")
                redo.append(Redo("voice_audio", f"duck the music at least {OUR_MIN_DUCK_DB:g} dB under the voice"))
            else:
                checks.append("pass")
    elif has_music:
        checks.append("not_verified")
        unverified.append("ducking: the video has music but the voice and music stems were not given, so it cannot be measured from the mix")
    else:
        evidence["ducking"] = "not applicable: no music declared"
    status = derive_status(checks)
    summary = "; ".join(notes) if notes else f"{lufs:.1f} LUFS, true peak {tp:.1f} dBTP, no clipping"
    if status == "not_verified" and not notes:
        summary += " (ducking not verified)"
    return GateResult("loudness", status, summary, evidence, redo if status == "fail" else [], unverified)
