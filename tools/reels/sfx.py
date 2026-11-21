"""Sound design for a dialogue reel: every effect is synthesised here with numpy, on a cue sheet cut to the picture.

  python tools/reels/sfx.py build [slug]     cues -> mix_sfx.wav (voice + music + effects), which make_reel.py burns in
  python tools/reels/sfx.py list  [slug]     the cue sheet and where each hit lands

Why code-made effects: a reel needs hits on exact frames, and downloading sound libraries brings licence questions. Every
sound below is generated (sines, noise, envelopes), so there is nothing to license and nothing to fetch. The music stem
is left as the assembly ducked it; this pass only adds effects and can open a gap in the music for a dramatic beat.

The cue sheet is data: `CUES[slug] = [(scene, seconds_into_scene, effect, gain, *args), ...]`. Effects take optional
arguments (e.g. `("thud", 0.22, 70)` = 0.22 s at 70 Hz), so a future reel writes its own list without touching the synth.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "output" / os.environ.get("REEL_OUT_DIR", "reels")


# ------------------------------------------------------------------ the sounds
def _t(n: int, sr: int) -> np.ndarray:
    return np.arange(n, dtype=np.float32) / sr


def _decay(n: int, sr: int, curve: float = 4.0, attack: float = 0.004) -> np.ndarray:
    t = _t(n, sr)
    a = np.clip(t / attack, 0, 1)
    return (a * np.exp(-curve * t * sr / n)).astype(np.float32)


def thud(sr: int, dur: float = 0.22, f0: float = 70.0) -> np.ndarray:
    """A soft body hit: a fast downward pitch drop, no click."""
    n = int(dur * sr)
    t = _t(n, sr)
    f = f0 * (1.0 + 1.6 * np.exp(-28 * t))
    return (np.sin(2 * np.pi * np.cumsum(f) / sr) * _decay(n, sr, 5.0)).astype(np.float32)


def bass_hit(sr: int, dur: float = 0.9, f0: float = 52.0) -> np.ndarray:
    """The comedy 'dun' under a reveal: saturated low sine with a long tail."""
    n = int(dur * sr)
    t = _t(n, sr)
    f = f0 * (1.0 + 0.5 * np.exp(-12 * t))
    x = np.sin(2 * np.pi * np.cumsum(f) / sr)
    return (np.tanh(2.2 * x) * _decay(n, sr, 3.2, attack=0.008)).astype(np.float32)


def whoosh(sr: int, dur: float = 0.32, bright: float = 0.9) -> np.ndarray:
    """Noise swish: bright noise, humped envelope, one-pole low-pass that opens as it passes."""
    rng = np.random.default_rng(7)
    n = int(dur * sr)
    x = rng.standard_normal(n).astype(np.float32)
    y = np.empty_like(x)
    a = 0.0
    for i in range(n):  # time-varying one-pole: dark -> bright -> dark
        w = 0.05 + 0.85 * bright * np.sin(np.pi * i / n)
        a = a + w * (x[i] - a)
        y[i] = a
    hump = np.sin(np.pi * np.linspace(0, 1, n)) ** 2
    return (y * hump * 1.6).astype(np.float32)


def click(sr: int, dur: float = 0.06) -> np.ndarray:
    n = int(dur * sr)
    rng = np.random.default_rng(11)
    noise = rng.standard_normal(n).astype(np.float32) * _decay(n, sr, 9.0, 0.001)
    ping = np.sin(2 * np.pi * 2600 * _t(n, sr)) * _decay(n, sr, 7.0, 0.001)
    return (0.6 * noise + 0.5 * ping).astype(np.float32)


def boing(sr: int, dur: float = 0.55, f0: float = 230.0) -> np.ndarray:
    """The cartoon spring: pitch wobble falling away."""
    n = int(dur * sr)
    t = _t(n, sr)
    f = f0 * (1.0 + 0.55 * np.exp(-7 * t) * np.sin(2 * np.pi * 22 * t))
    return (np.sin(2 * np.pi * np.cumsum(f) / sr) * _decay(n, sr, 4.5, 0.006)).astype(np.float32)


def sweat_drop(sr: int, dur: float = 0.16, f0: float = 1500.0) -> np.ndarray:
    """Two falling blips: plip-plip."""
    out = np.zeros(int(dur * sr), dtype=np.float32)
    for k, off in enumerate((0.0, 0.075)):
        n = int(0.06 * sr)
        t = _t(n, sr)
        f = f0 * (1.0 - 0.5 * k) * (1.0 - 1.2 * t)
        seg = np.sin(2 * np.pi * np.cumsum(f) / sr) * _decay(n, sr, 6.0, 0.002)
        i = int(off * sr)
        out[i:i + n] += seg[: len(out) - i]
    return out


def footstep(sr: int, dur: float = 0.13, f0: float = 95.0) -> np.ndarray:
    n = int(dur * sr)
    rng = np.random.default_rng(3)
    body = np.sin(2 * np.pi * f0 * _t(n, sr)) * _decay(n, sr, 6.0, 0.002)
    scuff = rng.standard_normal(n).astype(np.float32) * _decay(n, sr, 12.0, 0.001)
    return (0.8 * body + 0.25 * scuff).astype(np.float32)


def run_zip(sr: int, dur: float = 1.1) -> np.ndarray:
    """A stickman sprint: a fast swish with footsteps hammering through it."""
    n = int(dur * sr)
    out = whoosh(sr, dur, bright=1.0)[:n] * 0.7
    out = np.pad(out, (0, max(0, n - out.size)))[:n]
    step = footstep(sr, 0.09, 120.0)
    for k in range(int(dur / 0.14)):
        i = int(k * 0.14 * sr)
        out[i:i + step.size] += 0.8 * step[: max(0, n - i)]
    return out.astype(np.float32)


def door_bell(sr: int, dur: float = 1.1) -> np.ndarray:
    """A shop door chime: two soft bell tones a third apart."""
    n = int(dur * sr)
    t = _t(n, sr)
    out = np.zeros(n, dtype=np.float32)
    for f, off, g in ((1046.5, 0.0, 1.0), (1318.5, 0.09, 0.85)):
        seg = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)) * np.exp(-3.4 * t) * g
        i = int(off * sr)
        out[i:] += seg[: n - i]
    return (out * 0.5).astype(np.float32)


def spoon_ping(sr: int, dur: float = 0.8, f0: float = 1750.0) -> np.ndarray:
    """Metal on a counter: inharmonic partials, long ring."""
    n = int(dur * sr)
    t = _t(n, sr)
    out = np.zeros(n, dtype=np.float32)
    for mult, g, dk in ((1.0, 1.0, 3.0), (1.62, 0.5, 4.5), (2.41, 0.3, 6.0), (3.7, 0.15, 8.0)):
        out += g * np.sin(2 * np.pi * f0 * mult * t) * np.exp(-dk * t)
    return (out * 0.35).astype(np.float32)


def camera_beep(sr: int, dur: float = 0.22) -> np.ndarray:
    """A CCTV camera confirming it is recording."""
    n = int(dur * sr)
    t = _t(n, sr)
    gate = ((t % 0.11) < 0.075).astype(np.float32)
    tone = np.sign(np.sin(2 * np.pi * 1200 * t)) * 0.35 + np.sin(2 * np.pi * 1200 * t) * 0.65
    return (tone * gate * np.clip((dur - t) / 0.02, 0, 1)).astype(np.float32)


def rimshot(sr: int, dur: float = 0.9) -> np.ndarray:
    """Ba-dum-tss."""
    n = int(dur * sr)
    out = np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(5)
    for k, off in enumerate((0.0, 0.10, 0.20)):
        m = int(0.10 * sr)
        snare = (rng.standard_normal(m).astype(np.float32) * _decay(m, sr, 9.0, 0.001)
                 + 0.7 * np.sin(2 * np.pi * 190 * _t(m, sr)) * _decay(m, sr, 10.0, 0.001))
        i = int(off * sr)
        out[i:i + m] += snare[: n - i]
    m = int(0.6 * sr)  # the tss: bright cymbal wash
    t = _t(m, sr)
    cym = (rng.standard_normal(m).astype(np.float32) * np.exp(-7.0 * t)
           + 0.4 * np.sin(2 * np.pi * 5200 * t) * np.exp(-9.0 * t))
    i = int(0.30 * sr)
    out[i:i + m] += 0.8 * cym[: n - i]
    return (out * 0.55).astype(np.float32)


def ta_da(sr: int, dur: float = 0.5) -> np.ndarray:
    """Three bright notes for a tiny victory."""
    n = int(dur * sr)
    out = np.zeros(n, dtype=np.float32)
    for f, off in ((523.3, 0.0), (659.3, 0.09), (784.0, 0.18)):
        m = int(0.28 * sr)
        seg = np.sin(2 * np.pi * f * _t(m, sr)) * _decay(m, sr, 5.0, 0.006)
        i = int(off * sr)
        out[i:i + m] += seg[: max(0, n - i)]
    return (out * 0.55).astype(np.float32)


def pluck(sr: int, f0: float = 392.0, dur: float = 0.22) -> np.ndarray:
    """A sneaky pizzicato step."""
    n = int(dur * sr)
    return (np.sin(2 * np.pi * f0 * _t(n, sr)) * _decay(n, sr, 7.0, 0.002)).astype(np.float32)


def scrape(sr: int, dur: float = 0.28) -> np.ndarray:
    """A cup sliding on a wooden counter."""
    rng = np.random.default_rng(13)
    n = int(dur * sr)
    x = rng.standard_normal(n).astype(np.float32)
    y = np.convolve(x, np.ones(24) / 24, mode="same")  # a dull, woody band
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 1.5
    return (y * env * 3.0).astype(np.float32)


FX = {"thud": thud, "bass": bass_hit, "whoosh": whoosh, "click": click, "boing": boing,
      "drop": sweat_drop, "step": footstep, "run": run_zip, "bell": door_bell, "ping": spoon_ping,
      "beep": camera_beep, "rimshot": rimshot, "tada": ta_da, "pluck": pluck, "scrape": scrape}

# (scene, seconds into the scene, effect, gain, *effect args)
CUES: dict[str, list[tuple]] = {
    "r18_phone_thief": [
        (1, 0.05, "bell", 0.35), (1, 0.55, "step", 0.30), (1, 0.95, "step", 0.26), (1, 1.35, "step", 0.22),
        (2, 0.20, "click", 0.30),                                        # the waiter taps his phone
        (3, 0.25, "pluck", 0.22, 392.0), (3, 0.62, "whoosh", 0.30),      # the rubber arm
        (3, 1.30, "click", 0.34), (3, 1.55, "pluck", 0.20, 330.0),       # the phone comes off the counter
        (4, 0.05, "bass", 0.30, 0.55, 62.0),                             # the question lands
        (5, 0.35, "drop", 0.30), (5, 0.80, "drop", 0.24, 0.16, 1250.0), (5, 1.15, "boing", 0.22),
        (6, 0.30, "whoosh", 0.26), (6, 0.55, "ping", 0.22, 0.5, 2100.0), # the idea
        (7, 0.45, "click", 0.30), (7, 0.95, "tada", 0.26),               # the phone is back
        (8, 0.60, "pluck", 0.16, 262.0),                                 # deadpan tick
        (9, 0.90, "beep", 0.22), (9, 2.60, "beep", 0.18),
        (10, 0.10, "bass", 0.38, 1.1, 46.0),                             # the reveal
        (10, 0.30, "beep", 0.26),
        (11, 0.20, "scrape", 0.30), (11, 1.10, "click", 0.22),
        (12, 0.30, "rimshot", 0.40),                                     # the punchline
        (13, 0.10, "run", 0.42), (13, 1.90, "whoosh", 0.30), (13, 2.30, "bell", 0.30),
        (14, 0.15, "rimshot", 0.34), (14, 0.15, "bass", 0.26, 0.9, 58.0),
    ],
}

# music gaps: (scene, from_s, to_s) in scene-relative seconds - the music drops out for the beat before the reveal
GAPS: dict[str, list[tuple[int, float, float]]] = {
    "r18_phone_thief": [(9, 3.9, 4.6), (10, 0.0, 0.45)],
}


def reel_of(slug: str) -> dict:
    import specs

    return next(r for r in specs.REELS if r["slug"] == slug)


def build(slug: str) -> dict:
    r = reel_of(slug)
    d = OUT / slug
    timing = json.loads((d / "timing.json").read_text(encoding="utf-8"))
    voice, sr = sf.read(str(d / "stem_voice.wav"), dtype="float32")
    music, _ = sf.read(str(d / "stem_music.wav"), dtype="float32")
    n = voice.size
    music = np.pad(music, (0, max(0, n - music.size)))[:n].copy()

    starts = timing["starts"]
    for sc, a, b in GAPS.get(slug, []):  # open a hole in the music for a dramatic beat, with short ramps
        i0 = int((starts[sc - 1] + a) * sr)
        i1 = min(n, int((starts[sc - 1] + b) * sr))
        music[i0:i1] = 0.0
        ramp = int(0.06 * sr)
        j0, k0 = max(0, i0 - ramp), i0 - max(0, i0 - ramp)          # fade out into the hole
        music[j0:i0] *= np.linspace(1, 0, k0, endpoint=False) if k0 > 0 else 1
        k1 = min(ramp, n - i1)                                      # fade back in after it
        if k1 > 0:
            music[i1:i1 + k1] *= np.linspace(0, 1, k1)

    hits = np.zeros(n, dtype=np.float32)
    placed = []
    for cue in CUES.get(slug, []):
        sc, off, name, gain, *args = cue
        sig = FX[name](sr, *args)
        i = int((starts[sc - 1] + off) * sr)
        j = min(n, i + sig.size)
        hits[i:j] += sig[: j - i] * gain
        placed.append({"scene": sc, "at": round(starts[sc - 1] + off, 2), "fx": name, "gain": gain})

    mix = voice + music + hits
    peak = float(np.max(np.abs(mix))) if n else 0.0
    if peak > 0.99:  # only catch true clipping; loudness normalisation happens in do_captions
        mix *= 0.99 / peak
    sf.write(str(d / "mix_sfx.wav"), mix, sr, subtype="PCM_16")
    return {"slug": slug, "seconds": round(n / sr, 2), "cues": len(placed), "peak": round(peak, 3),
            "hits": placed}


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    slug = sys.argv[2]
    if sys.argv[1] == "list":
        for c in CUES.get(slug, []):
            print(c)
    elif sys.argv[1] == "build":
        info = build(slug)
        print(json.dumps({k: v for k, v in info.items() if k != "hits"}, indent=1))
        for h in info["hits"]:
            print(f"  {h['at']:6.2f}s  s{h['scene']:<2} {h['fx']:<8} {h['gain']:.2f}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
