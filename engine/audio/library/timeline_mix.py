"""Mix the Video Studio timeline's sounds (A2 voice, A3 music, A4 effects) onto the rendered picture master.

Reuses the Sound Plan mixer (engine/audio/studio/mix.py): each timeline item becomes a ready cue whose take is the item's part of the sound,
so music ducks under voice and the clip sound, the master is limited and normalised to the loudness target exactly as the Audio page does.
The clip sound already in the master (A1) is kept as part of the dialogue stem.

A timeline with named rows (the Sound page) marks its items `exact`: `mix_exact` then adds the sounds just as the page plays them - own volumes and fades,
music under voice, no auto-levelling and no loudness target, only a limiter on peaks - so the file sounds like the preview.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from engine.audio.library.store import SR, SoundStore, decode
from engine.audio.studio.measure import measure_take
from engine.audio.studio.mix import render_master, render_roles
from engine.audio.studio.plan import Cue, Provenance, SoundPlan, Take, Track

CURVE = (-60.0, 12.0)   # dB limits of a volume curve, as in static/nle/model.js
_ROLE = {"voice": "dialogue", "music": "music", "effect": "sfx"}


def _probe(video: Path) -> tuple[float, float, bool]:
    from engine.chronoflow.media_tools import probe
    info = probe(video)
    return float(info["fps"]), float(info["duration"]), bool(info["has_audio"])


def check_items(items: list[dict[str, Any]], store: SoundStore) -> list[dict[str, Any]]:
    """Validated items: {sound, version, track, start, in, out, gain_db, fade_in, fade_out}. Bad input is a ValueError naming the item."""
    out = []
    for i, raw in enumerate(items or []):
        try:
            sid, track = str(raw["sound"]), str(raw.get("track", "effect"))
            if track not in _ROLE:
                raise ValueError(f"track must be voice, music or effect, not {track!r}")
            s = store.load(sid)
            v = int(raw.get("version") or s.current)
            dur = s.version(v).duration_s
            a, b = float(raw.get("in", 0.0)), float(raw.get("out", dur))
            a, b = max(0.0, min(a, dur)), max(0.0, min(b, dur))
            if b - a < 0.01:
                raise ValueError("the item is empty")
            out.append({"sound": sid, "version": v, "track": track, "start": max(0.0, float(raw.get("start", 0.0))), "in": a, "out": b,
                        "gain_db": max(-60.0, min(float(raw.get("gain_db", 0.0)), 24.0)),
                        "fade_in": max(0.0, float(raw.get("fade_in", 0.0))), "fade_out": max(0.0, float(raw.get("fade_out", 0.0))),
                        "provenance": s.provenance, "exact": bool(raw.get("exact")), "pan": max(-1.0, min(float(raw.get("pan") or 0.0), 1.0)),
                        "tone": {k: max(lo, min(float((raw.get("tone") or {}).get(k) or 0.0), hi)) for k, lo, hi in (("low", -18.0, 18.0), ("high", -18.0, 18.0), ("muffle", 0.0, 1.0))},
                        "curve": sorted([float(t), max(CURVE[0], min(float(v), CURVE[1]))] for t, v in raw.get("curve") or [])})
        except FileNotFoundError:
            raise ValueError(f"sound {i + 1}: {raw.get('sound')!r} is not in the library (deleted?)")
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"sound {i + 1}: {e}")
    return out


DUCK_GAIN, DUCK_ATTACK, DUCK_RELEASE = 0.398, 0.25, 0.4   # the same numbers as DUCK in static/nle/model.js
CEILING = 0.89                                            # about -1 dBFS


def _stereo(x: np.ndarray) -> np.ndarray:
    return np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x


def _duck_curve(items: list[dict[str, Any]], n: int) -> np.ndarray | None:
    spans: list[list[float]] = []
    for s, e in sorted((it["start"], it["start"] + it["out"] - it["in"]) for it in items if it["track"] == "voice"):
        if spans and s - spans[-1][1] < DUCK_ATTACK + DUCK_RELEASE:
            spans[-1][1] = max(spans[-1][1], e)
        else:
            spans.append([s, e])
    if not spans:
        return None
    pts = [p for s, e in spans for p in ((s - DUCK_ATTACK, 1.0), (s, DUCK_GAIN), (e, DUCK_GAIN), (e + DUCK_RELEASE, 1.0))]
    return np.interp(np.arange(n) / SR, [p[0] for p in pts], [p[1] for p in pts]).astype(np.float32)


def _limit(y: np.ndarray) -> np.ndarray:
    """Turn down only the moments that would pass the ceiling (5 ms look-ahead); everything else is untouched."""
    peak = np.abs(y).max(axis=1)
    if peak.max(initial=0.0) <= CEILING:
        return y
    w = int(0.005 * SR)
    need = np.minimum(1.0, CEILING / np.maximum(peak, 1e-9))
    held = np.lib.stride_tricks.sliding_window_view(np.pad(need, (w, w), constant_values=1.0), 2 * w + 1).min(axis=1)
    c = np.cumsum(np.concatenate(([0.0], np.pad(held, (w // 2, w // 2), mode="edge"))))   # a moving average no longer than the hold stays under `need`
    k = 2 * (w // 2) + 1
    return y * ((c[k:] - c[:-k]) / k)[:, None].astype(np.float32)


def _biquad(kind: str, freq: float, gain: float) -> np.ndarray:
    """One Web Audio biquad (the same formulas the browser uses for lowshelf, highshelf and a Butterworth lowpass) as a scipy section."""
    w, A = 2 * np.pi * freq / SR, 10 ** (gain / 40)
    c, s = np.cos(w), np.sin(w)
    if kind == "lowpass":
        al = s / (2 * 10 ** (-3.0103 / 20))
        b, a = [(1 - c) / 2, 1 - c, (1 - c) / 2], [1 + al, -2 * c, 1 - al]
    else:
        q, k = 2 * np.sqrt(A) * s / np.sqrt(2), 1 if kind == "lowshelf" else -1
        b = [A * ((A + 1) - k * (A - 1) * c + q), k * 2 * A * ((A - 1) - k * (A + 1) * c), A * ((A + 1) - k * (A - 1) * c - q)]
        a = [(A + 1) + k * (A - 1) * c + q, -k * 2 * ((A - 1) + k * (A + 1) * c), (A + 1) + k * (A - 1) * c - q]
    return np.array([[v / a[0] for v in (*b, *a)]])


def _shape(x: np.ndarray, it: dict[str, Any]) -> np.ndarray:
    """Tone, volume curve and left/right of one sound, as soundShape in nle.js plays them. x is the part that is heard, stereo."""
    t, sos = it["tone"], []
    if t["low"]:
        sos.append(_biquad("lowshelf", 200, t["low"]))
    if t["high"]:
        sos.append(_biquad("highshelf", 4000, t["high"]))
    if t["muffle"]:
        sos.append(_biquad("lowpass", 20000 * (300 / 20000) ** t["muffle"], 0))
    if sos:
        from scipy.signal import sosfilt
        x = sosfilt(np.vstack(sos), x, axis=0)
    if it["curve"]:
        at = it["in"] + np.arange(len(x)) / SR
        x = x * (10 ** (np.interp(at, [p[0] for p in it["curve"]], [p[1] for p in it["curve"]]) / 20))[:, None]
    if it["pan"]:
        far = np.cos(it["pan"] * np.pi / 2)
        x = x * np.array([far if it["pan"] > 0 else 1.0, far if it["pan"] < 0 else 1.0])
    return x


def render_exact(items: list[dict[str, Any]], store: SoundStore, duration: float, base: np.ndarray | None = None) -> np.ndarray:
    """The timeline's sounds (checked items) added up as the Sound page plays them, over `base` (the clip's own sound)."""
    n = int(round(duration * SR))
    y = np.zeros((n, 2), dtype=np.float32)
    if base is not None:
        b = _stereo(base)[:n]
        y[:len(b)] += b
    duck = _duck_curve(items, n)
    for it in items:
        x = _stereo(store.read(it["sound"], it["version"])[int(round(it["in"] * SR)):int(round(it["out"] * SR))])
        at = int(round(it["start"] * SR))
        x = x[:max(0, n - at)]
        if not len(x):
            continue
        x = _shape(x, it)
        length, t = it["out"] - it["in"], np.arange(len(x)) / SR
        env = np.ones(len(x))
        if it["fade_in"] > 0:
            env = np.minimum(env, t / it["fade_in"])
        if it["fade_out"] > 0:
            env = np.minimum(env, np.maximum(0.0, (length - t) / it["fade_out"]))
        env *= 10 ** (it["gain_db"] / 20)
        if duck is not None and it["track"] == "music":
            env = env * duck[at:at + len(x)]
        y[at:at + len(x)] += (x * env[:, None]).astype(np.float32)
    return _limit(y)


def mix_exact(video: Path, items: list[dict[str, Any]], store: SoundStore) -> dict:
    """Replace the video's sound with clip sound + timeline sounds at the levels the owner set. Returns the loudness measured on the result."""
    from engine.audio.studio.mix import _FFMPEG, _run, measure_loudness
    _, duration, has_audio = _probe(video)
    with tempfile.TemporaryDirectory(prefix="pf-tl-exact-") as tmp:
        wav, out = Path(tmp) / "mix.wav", Path(tmp) / f"mixed{video.suffix or '.mp4'}"
        sf.write(str(wav), render_exact(items, store, duration, decode(video) if has_audio else None), SR, subtype="PCM_24")
        _run([_FFMPEG, "-v", "error", "-y", "-i", str(video), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
              "-movflags", "+faststart", str(out)])
        loud = measure_loudness(wav)
        shutil.move(str(out), str(video))
    return loud


def mix_onto_video(video: Path, items: list[dict[str, Any]], store: SoundStore | None = None, target_lufs: float = -14.0) -> dict:
    """Replace the video's sound with clip sound + timeline sounds, mixed and normalised. Returns the loudness measured on the result."""
    store = store or SoundStore()
    video = Path(video)
    ok = check_items(items, store)
    if not ok:
        return {}
    if any(it["exact"] for it in ok):
        return mix_exact(video, ok, store)
    fps, duration, has_audio = _probe(video)
    with tempfile.TemporaryDirectory(prefix="pf-tl-mix-") as tmp:
        tmp_p = Path(tmp)
        tracks = [Track(id=r, role=r, duck_under="dialogue" if r == "music" else None) for r in ("dialogue", "music", "sfx", "ambience", "foley")]
        plan = SoundPlan(id="timeline", video_path=str(video), fps=fps, duration=duration, dialogue_path=str(video) if has_audio else None,
                         keep_original_audio=True, tracks=tracks)
        for n, it in enumerate(ok):
            x = store.read(it["sound"], it["version"])[int(it["in"] * SR):int(it["out"] * SR)]
            part = tmp_p / f"item_{n:03d}.wav"
            sf.write(str(part), x, SR, subtype="FLOAT")
            m = measure_take(part)
            take = Take(id=f"t{n}", path=str(part), provenance=it["provenance"] if isinstance(it["provenance"], Provenance) else Provenance(**it["provenance"]),
                        onset_s=m.onset_s, peak_s=m.peak_s, duration_s=m.duration_s, peak_db=m.peak_db, rms_db=m.rms_db, clipped_samples=m.clipped_samples)
            length = it["out"] - it["in"]
            plan.cues.append(Cue(id=f"tl_{n:03d}", track=_ROLE[it["track"]], kind="narration" if it["track"] == "voice" else "music" if it["track"] == "music" else "timeline",
                                 t_in=it["start"], takes=[take], chosen_take=take.id, gain_db=it["gain_db"], status="ready",
                                 fade_in=min(it["fade_in"], length / 2), fade_out=min(it["fade_out"], length / 2)))
        roles = render_roles(plan, tmp_p / "roles")
        out_video = tmp_p / f"mixed{video.suffix or '.mp4'}"
        loud = render_master(plan, tmp_p / "master.wav", target_lufs, video_in=video, out_video=out_video, roles=roles)
        shutil.move(str(out_video), str(video))
    return loud
