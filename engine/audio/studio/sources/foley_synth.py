"""Physically-modeled parametric Foley synthesizer: footsteps (7 surfaces), cloth, blade/parry, slash, jump, land, impacts, and explosions (100% deterministic, zero VRAM, CC0)."""
from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

from engine.audio.studio.plan import Candidate, Cue, Provenance, SoundPlan
from engine.audio.studio.sources.base import Availability

SR = 48000
_MODEL = "panelflow-foley-v2"

FOLEY_KINDS = {
    "footstep",
    "cloth_rustle",
    "blade_clash",
    "sword_ring",
    "heavy_impact",
    "explosion",
    "jump",
    "land",
    "slash",
    "parry",
}

_DEFAULT_DUR = {
    "footstep": 0.22,
    "cloth_rustle": 0.45,
    "blade_clash": 0.65,
    "sword_ring": 1.10,
    "heavy_impact": 0.85,
    "explosion": 1.80,
    "jump": 0.24,
    "land": 0.22,
    "slash": 0.26,
    "parry": 0.55,
}


def _apply_edge_fades(x: np.ndarray, sr: int = SR, attack_ms: float = 2.0, release_ms: float = 12.0) -> np.ndarray:
    y = np.asarray(x, dtype=np.float32).copy()
    n = len(y)
    a_n = min(max(2, int(sr * attack_ms / 1000.0)), n // 4)
    r_n = min(max(4, int(sr * release_ms / 1000.0)), n // 3)
    if a_n > 1:
        y[:a_n] *= np.linspace(0.0, 1.0, a_n, dtype=np.float32)
    if r_n > 1:
        y[-r_n:] *= np.linspace(1.0, 0.0, r_n, dtype=np.float32)
    return y


def _norm(x: np.ndarray, peak: float = 0.85) -> np.ndarray:
    y = _apply_edge_fades(x)
    y = y - float(np.mean(y))
    y = _apply_edge_fades(y, attack_ms=1.5, release_ms=10.0)
    m = float(np.max(np.abs(y))) or 1.0
    return (y / m * peak).astype(np.float32)


def _bandpass(data: np.ndarray, low_hz: float, high_hz: float, sr: int = SR, order: int = 2) -> np.ndarray:
    nyq = sr / 2.0
    low = max(10.0, low_hz) / nyq
    high = min(nyq - 10.0, high_hz) / nyq
    if low >= high:
        low = high * 0.5
    sos = butter(order, [low, high], btype="band", output="sos")
    return sosfilt(sos, data)


def _lowpass(data: np.ndarray, cutoff_hz: float, sr: int = SR, order: int = 2) -> np.ndarray:
    nyq = sr / 2.0
    cutoff = min(nyq - 10.0, max(20.0, cutoff_hz)) / nyq
    sos = butter(order, cutoff, btype="low", output="sos")
    return sosfilt(sos, data)


def render_footstep(surface: str, duration: float, seed: int, sr: int = SR, intensity: float = 0.7) -> np.ndarray:
    """Physically modeled footfall transient + surface acoustic texture across 7 materials."""
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    pitch_v = 1.0 + 0.09 * (rng.random() - 0.5)
    thump_freq = (105.0 + 20.0 * intensity) * pitch_v
    thump = np.sin(2 * np.pi * np.cumsum(42.0 + thump_freq * np.exp(-t * 52)) / sr) * np.exp(-t * 32)
    raw_noise = rng.standard_normal(n)

    if "wood" in surface:
        cavity = np.sin(2 * np.pi * 195.0 * pitch_v * t) * np.exp(-t * 28) * 0.35
        texture = _bandpass(raw_noise, 280, 1400, sr) * np.exp(-t * 34)
        out = 0.65 * thump + cavity + 0.55 * texture
    elif "dirt" in surface or "gravel" in surface or "grass" in surface:
        crunch = _bandpass(raw_noise, 900, 3800, sr) * np.exp(-t * 24) * (1.0 + 0.4 * np.sin(2 * np.pi * 55 * t))
        out = 0.45 * thump + 0.80 * crunch
    elif "water" in surface or "wet" in surface:
        spray = _bandpass(raw_noise, 1400, 5800, sr) * np.exp(-t * 17)
        bubble = np.sin(2 * np.pi * np.cumsum(480.0 + 420.0 * np.exp(-t * 24)) / sr) * np.exp(-t * 20)
        out = 0.35 * thump + 0.45 * bubble + 0.70 * spray
    elif "metal" in surface or "iron" in surface or "foundry" in surface:
        clang = sum(a * np.sin(2 * np.pi * 420.0 * pitch_v * r * t) * np.exp(-t * d)
                    for r, a, d in ((1.0, 0.5, 16.0), (1.73, 0.32, 22.0), (2.81, 0.18, 30.0)))
        tap = _bandpass(raw_noise, 1800, 5200, sr) * np.exp(-t * 70)
        out = 0.55 * thump + 0.55 * clang + 0.45 * tap
    elif "crystal" in surface or "glass" in surface or "astral" in surface:
        chime = sum(a * np.sin(2 * np.pi * 1650.0 * pitch_v * r * t) * np.exp(-t * d)
                    for r, a, d in ((1.0, 0.35, 18.0), (2.14, 0.22, 24.0)))
        tap = _bandpass(raw_noise, 2200, 6200, sr) * np.exp(-t * 85)
        out = 0.50 * thump + 0.55 * tap + 0.40 * chime
    else:  # stone / concrete
        click = _bandpass(raw_noise, 1400, 4200, sr) * np.exp(-t * 72)
        grit = _bandpass(raw_noise, 400, 1200, sr) * np.exp(-t * 42)
        out = 0.75 * thump + 0.55 * click + 0.30 * grit

    return _norm(out, peak=0.55 + 0.25 * intensity)


def render_cloth_rustle(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    filtered = _bandpass(rng.standard_normal(n), 600, 3400, sr)
    env = np.where(t / duration < 0.25, (t / (duration * 0.25)) ** 1.5, ((1.0 - t / duration) / 0.75) ** 1.8)
    out = filtered * env * (1.0 + 0.2 * np.sin(2 * np.pi * 14 * t))
    return _norm(out, peak=0.80)


def render_blade_resonance(is_clash: bool, duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    base_f = 1950.0 + 120.0 * (rng.random() - 0.5)
    partials = [(1.00, 1.0, 4.2), (1.58, 0.62, 5.4), (2.32, 0.38, 7.0), (3.41, 0.22, 9.5)]
    ring = sum(amp * np.sin(2 * np.pi * base_f * mult * t) * np.exp(-t * dec) for mult, amp, dec in partials)
    if is_clash:
        clack = _bandpass(rng.standard_normal(n), 1500, 7500, sr) * np.exp(-t * 95)
        thud = np.sin(2 * np.pi * np.cumsum(70.0 + 140.0 * np.exp(-t * 50)) / sr) * np.exp(-t * 36)
        out = 0.7 * clack + 0.45 * thud + 0.75 * ring
    else:
        out = ring
    return _norm(out, peak=0.86)


def render_slash(duration: float, seed: int, sr: int = SR, intensity: float = 0.8) -> np.ndarray:
    """Crisp bladed air-cleave + subtle steel edge shimmer."""
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    env = np.sin(np.pi * np.clip(t / max(duration * 0.65, 0.05), 0.0, 1.0)) ** 1.6 * np.exp(-t * 9.0)
    air = _bandpass(rng.standard_normal(n), 700, 4800, sr) * env
    body = _bandpass(rng.standard_normal(n), 220, 780, sr) * np.exp(-t * 16.0)
    shimmer = np.sin(2 * np.pi * (2400.0 + 500.0 * intensity) * t) * np.exp(-t * 22.0) * 0.22
    return _norm(0.75 * air + 0.45 * body + shimmer, peak=0.82)


def render_jump(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """Organic cloth-whoosh + upward breath impulse (not a cheesy 8-bit sine sweep)."""
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    air = _bandpass(rng.standard_normal(n), 450, 2600, sr) * np.exp(-t * 16.0)
    thump = np.sin(2 * np.pi * np.cumsum(90.0 + 170.0 * (1.0 - np.exp(-t * 20.0))) / sr) * np.exp(-t * 19.0) * 0.45
    return _norm(0.70 * air + thump, peak=0.72)


def render_land(surface: str, duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """Dual-foot impact thud + surface settle."""
    s1 = render_footstep(surface, duration, seed, sr, intensity=0.95)
    n = len(s1)
    s2 = render_footstep(surface, duration, seed + 17, sr, intensity=0.7)
    off = min(n // 4, int(sr * 0.022))
    out = s1.copy()
    if off < n:
        out[off:] += 0.65 * s2[:n - off]
    return _norm(out, peak=0.80)


def render_heavy_impact(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    sub = np.sin(2 * np.pi * np.cumsum(34.0 + 58.0 * np.exp(-t * 14)) / sr) * np.exp(-t * 4.2)
    crack = _bandpass(rng.standard_normal(n), 750, 4200, sr) * np.exp(-t * 45)
    rumble = _lowpass(rng.standard_normal(n), 130, sr) * np.exp(-t * 4.5)
    return _norm(0.85 * sub + 0.55 * crack + 0.45 * rumble, peak=0.88)


def render_explosion(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    impulse = np.sin(2 * np.pi * 48 * t) * np.exp(-t * 14)
    sub_rumble = _lowpass(noise, 95, sr) * np.exp(-t * 1.8)
    fireball_env = np.where(t < 0.03, t / 0.03, np.exp(-(t - 0.03) * 2.5))
    fireball = _bandpass(noise, 140, 1400, sr) * fireball_env
    debris = _bandpass(noise, 2200, 6800, sr) * np.where(t < 0.08, 0.0, np.exp(-(t - 0.08) * 2.1))
    return _norm(0.75 * impulse + 0.85 * sub_rumble + 0.7 * fireball + 0.35 * debris, peak=0.90)


def render_foley(kind: str, duration: float, seed: int, sr: int = SR, surface: str = "stone", intensity: float = 0.75) -> np.ndarray:
    if kind == "footstep":
        return render_footstep(surface, duration, seed, sr, intensity=intensity)
    if kind == "cloth_rustle":
        return render_cloth_rustle(duration, seed, sr)
    if kind in ("blade_clash", "parry"):
        return render_blade_resonance(True, duration, seed, sr)
    if kind == "sword_ring":
        return render_blade_resonance(False, duration, seed, sr)
    if kind == "slash":
        return render_slash(duration, seed, sr, intensity=intensity)
    if kind == "jump":
        return render_jump(duration, seed, sr)
    if kind == "land":
        return render_land(surface, duration, seed, sr)
    if kind == "heavy_impact":
        return render_heavy_impact(duration, seed, sr)
    if kind == "explosion":
        return render_explosion(duration, seed, sr)
    raise ValueError(f"Unknown foley kind {kind!r}")


def detect_foley_kind(cue: Cue) -> str | None:
    if cue.kind in FOLEY_KINDS:
        return cue.kind
    target = f"{cue.kind} {cue.intent or ''}".lower()
    if any(k in target for k in ("footstep", "step", "walk", "tread", "boot", "shoe")):
        return "footstep"
    if any(k in target for k in ("land", "landing")):
        return "land"
    if any(k in target for k in ("jump", "leap", "hop")):
        return "jump"
    if any(k in target for k in ("slash", "swipe", "glaive", "swing")):
        return "slash"
    if any(k in target for k in ("parry", "deflect", "clang", "blade", "sword", "katana", "clash", "steel")):
        return "blade_clash"
    if any(k in target for k in ("sword_ring", "sheathe", "unsheathe", "ring", "blade_ring")):
        return "sword_ring"
    if any(k in target for k in ("cloth", "rustle", "fabric", "jacket", "coat", "movement")):
        return "cloth_rustle"
    if any(k in target for k in ("heavy_impact", "slam", "smash", "thud", "bodyfall", "punch", "strike")):
        return "heavy_impact"
    if any(k in target for k in ("explosion", "blast", "detonation", "bomb", "explode", "grenade")):
        return "explosion"
    return None


class FoleySynthProvider:
    name = "foley"

    def availability(self) -> Availability:
        return Availability(True)

    def find(self, cue: Cue, out_dir: Path, plan: SoundPlan, limit: int = 3) -> list[Candidate]:
        kind = detect_foley_kind(cue)
        if not kind:
            return []

        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dur = float(cue.hints.get("duration_sec") or _DEFAULT_DUR.get(kind, 0.6))
        if cue.t_out and cue.t_in and (cue.t_out > cue.t_in):
            dur = max(0.08, min(cue.t_out - cue.t_in, 8.0))

        surface = str(cue.hints.get("surface") or "stone").lower()
        target_text = f"{cue.kind} {cue.intent or ''}".lower()
        if "surface" not in cue.hints:
            for s in ("concrete", "dirt", "gravel", "grass", "water", "wet", "wood", "metal", "iron", "crystal", "glass", "stone"):
                if s in target_text:
                    surface = s
                    break
        intensity = float(cue.hints.get("intensity", 0.75))

        cands: list[Candidate] = []
        for i in range(limit):
            seed = 2000 + i * 37
            path = out_dir / f"{cue.id}_foley_{kind}_{seed}.wav"
            data = render_foley(kind, dur, seed, surface=surface, intensity=intensity)
            sf.write(str(path), data, SR, subtype="PCM_16")
            cands.append(
                Candidate(
                    id=uuid.uuid4().hex[:10],
                    path=str(path),
                    provider=self.name,
                    label=f"Foley {kind.replace('_', ' ').title()} ({surface}) #{i + 1}",
                    provenance=Provenance(source="foley", licence="CC0", model=_MODEL, seed=seed),
                )
            )
        return cands
