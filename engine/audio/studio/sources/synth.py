"""Effects synthesised in code: deterministic per seed, clean zero-crossing fades, CC0."""
from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt, sosfilt_zi

from engine.audio.studio.plan import Candidate, Cue, Provenance, SoundPlan
from engine.audio.studio.sources.base import Availability

SR = 48000
SYNTH_KINDS = {"whoosh", "impact", "click", "pop", "ding", "riser", "drop", "noise_bed", "ui_click", "ui_hover", "magic_chime", "portal"}
_DEFAULT_DUR = {
    "whoosh": 0.45,
    "impact": 0.60,
    "click": 0.08,
    "pop": 0.14,
    "ding": 0.90,
    "riser": 1.60,
    "drop": 1.00,
    "noise_bed": 6.00,
    "ui_click": 0.08,
    "ui_hover": 0.05,
    "magic_chime": 0.75,
    "portal": 0.90,
}
_MODEL = "panelflow-synth-v2"


def _t(n: int, sr: int) -> np.ndarray:
    return np.arange(n) / sr


def _sweep_noise(rng, n: int, sr: int, f0: float, f1: float, q: float = 1.5) -> np.ndarray:
    noise = rng.standard_normal(n).astype(np.float64)
    out = np.zeros(n)
    chunk = max(16, sr // 100)
    zi = None
    for i in range(0, n, chunk):
        f = f0 * (f1 / f0) ** (i / max(n - 1, 1))
        lo = max(1e-4, f / q / 1.5 / (sr / 2))
        hi = min(max(lo + 1e-3, f * 1.5 / (sr / 2)), 0.99)
        sos = butter(2, [lo, hi], btype="band", output="sos")
        if zi is None:
            zi = sosfilt_zi(sos) * 0
        seg, zi = sosfilt(sos, noise[i:i + chunk], zi=zi)
        out[i:i + chunk] = seg
    return out


def _norm(x: np.ndarray, peak: float = 0.85) -> np.ndarray:
    y = np.asarray(x, dtype=np.float32).copy()
    y = y - float(np.mean(y))
    n = len(y)
    fa = min(max(2, int(SR * 0.002)), n // 4)
    fr = min(max(4, int(SR * 0.010)), n // 3)
    if fa > 1:
        y[:fa] *= np.linspace(0.0, 1.0, fa, dtype=np.float32)
    if fr > 1:
        y[-fr:] *= np.linspace(1.0, 0.0, fr, dtype=np.float32)
    m = float(np.max(np.abs(y))) or 1.0
    return (y / m * peak).astype(np.float32)


def render(kind: str, duration: float, seed: int, sr: int = SR) -> np.ndarray:
    if kind not in SYNTH_KINDS:
        raise ValueError(f"unknown synth kind {kind!r}")
    n = max(int(duration * sr), 32)
    t = _t(n, sr)
    rng = np.random.default_rng(seed)
    j = 1 + 0.08 * (rng.random() - 0.5)
    if kind == "whoosh":
        env = np.where(t / duration < 0.5, (t / duration / 0.5) ** 1.8, ((1 - t / duration) / 0.5) ** 1.6)
        x = _sweep_noise(rng, n, sr, 320, 3800) * env
    elif kind == "riser":
        x = _sweep_noise(rng, n, sr, 220, 5500) * (t / duration) ** 2.2
    elif kind == "impact":
        thump = np.sin(2 * np.pi * np.cumsum(42 * j + 65 * np.exp(-t * 32)) / sr) * np.exp(-t * 6)
        crack = _sweep_noise(rng, n, sr, 1500, 800) * np.exp(-t * 55)
        x = thump + 0.6 * crack
    elif kind == "drop":
        x = np.sin(2 * np.pi * np.cumsum(32 * j + 115 * np.exp(-t * 7)) / sr) * np.exp(-t * 3.5)
    elif kind in ("click", "ui_click"):
        x = _sweep_noise(rng, n, sr, 3200, 1800) * np.exp(-t * 140) + 0.55 * np.sin(2 * np.pi * 1400 * j * t) * np.exp(-t * 95)
    elif kind == "ui_hover":
        x = 0.7 * np.sin(2 * np.pi * 920 * j * t) * np.exp(-t * 110) + 0.3 * _sweep_noise(rng, n, sr, 2400, 3400) * np.exp(-t * 160)
    elif kind == "pop":
        x = np.sin(2 * np.pi * np.cumsum(180 * j + 520 * np.exp(-t * 55)) / sr) * np.exp(-t * 28)
    elif kind in ("ding", "magic_chime"):
        freqs = (880 * j, 1318.5 * j, 1760 * j, 2637 * j) if kind == "magic_chime" else (1400 * j, 2760 * j, 5400 * j)
        x = sum((0.8 ** i) * np.sin(2 * np.pi * f * t) * np.exp(-t * (3.2 + i * 1.4)) for i, f in enumerate(freqs))
    elif kind == "portal":
        swell = np.sin(np.pi * t / duration) ** 1.4
        pad = (np.sin(2 * np.pi * 220 * t) + 0.7 * np.sin(2 * np.pi * 330 * t) + 0.5 * np.sin(2 * np.pi * 440 * t)) * swell
        whoosh = _sweep_noise(rng, n, sr, 400, 2600) * swell * 0.45
        x = 0.65 * pad + whoosh
    else:
        x = np.cumsum(rng.standard_normal(n))
        x = x - np.convolve(x, np.ones(min(2000, n)) / min(2000, n), mode="same")
    return _norm(np.asarray(x), peak=0.78)


class SynthProvider:
    name = "synth"

    def availability(self) -> Availability:
        return Availability(True)

    def find(self, cue: Cue, out_dir: Path, plan: SoundPlan, limit: int = 3) -> list[Candidate]:
        if cue.kind not in SYNTH_KINDS:
            return []
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dur = float(cue.hints.get("duration_sec") or _DEFAULT_DUR[cue.kind])
        if cue.kind == "noise_bed" and cue.t_out:
            dur = max(cue.t_out - cue.t_in, 0.5)
        cands = []
        for i in range(limit):
            seed = 1000 + i * 19
            path = out_dir / f"{cue.id}_synth_{cue.kind}_{seed}.wav"
            sf.write(str(path), render(cue.kind, dur, seed), SR, subtype="PCM_16")
            cands.append(
                Candidate(
                    id=uuid.uuid4().hex[:10],
                    path=str(path),
                    provider=self.name,
                    label=f"{cue.kind} #{i + 1}",
                    provenance=Provenance(source="synth", licence="CC0", model=_MODEL, seed=seed),
                )
            )
        return cands
