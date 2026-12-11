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
_MODEL = "panelflow-foley-v3"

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
    "clockwork_tick",
    "ratchet",
    "pendulum_swing",
    "steam_vent",
    "steam_lift",
    "steam_acolyte_fire",
    "pendulum_drone_pulse",
    "twin_chime",
    "bronze_bell",
    "bell_slam",
    "glint_tell",
    "hazard_tell",
    "boss_phase_shift",
    "boss_stagger_gong",
    "boss_defeat_shatter",
    "checkpoint_chime",
    "relic_pickup",
    "gate_unlock",
    "hit_shield",
    "clock_dash",
    "wall_slide",
    "wall_jump",
    "death_rewind",
    "respawn_chime",
    "ui_confirm",
    "ui_cancel",
    "ui_pause",
    "ui_unpause",
    "ui_error",
    "ui_hover",
    "brass_horn",
    "organ_chord",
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
    "clockwork_tick": 0.08,
    "ratchet": 0.18,
    "pendulum_swing": 0.48,
    "steam_vent": 0.44,
    "steam_lift": 0.72,
    "steam_acolyte_fire": 0.26,
    "pendulum_drone_pulse": 0.28,
    "twin_chime": 0.52,
    "bronze_bell": 0.90,
    "bell_slam": 0.48,
    "glint_tell": 0.36,
    "hazard_tell": 0.46,
    "boss_phase_shift": 0.90,
    "boss_stagger_gong": 0.82,
    "boss_defeat_shatter": 1.25,
    "checkpoint_chime": 0.78,
    "relic_pickup": 0.52,
    "gate_unlock": 0.68,
    "hit_shield": 0.26,
    "clock_dash": 0.28,
    "wall_slide": 0.80,
    "wall_jump": 0.20,
    "death_rewind": 0.62,
    "respawn_chime": 0.55,
    "ui_confirm": 0.14,
    "ui_cancel": 0.12,
    "ui_pause": 0.20,
    "ui_unpause": 0.20,
    "ui_error": 0.22,
    "ui_hover": 0.06,
    "brass_horn": 0.65,
    "organ_chord": 0.95,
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


def _cathedral_tail(sig: np.ndarray, wet: float = 0.22, sr: int = SR) -> np.ndarray:
    """Stereo stone abbey early-reflection halo (works on mono 1D input -> stereo 2D output)."""
    mono = np.asarray(sig, dtype=np.float64)
    if mono.ndim == 2:
        st = mono.copy()
    else:
        st = np.column_stack([mono, mono])
    n = len(st)
    out = st.copy()
    for delay_s, gain, pan in (
        (0.014, 0.38, -0.45),
        (0.029, 0.28, 0.42),
        (0.053, 0.20, -0.35),
        (0.089, 0.13, 0.50),
        (0.137, 0.08, -0.15),
    ):
        d = int(delay_s * sr)
        if 0 < d < n:
            gl = gain * wet * (1.0 - 0.3 * pan)
            gr = gain * wet * (1.0 + 0.3 * pan)
            out[d:, 0] += st[:-d, 0] * gl
            out[d:, 1] += st[:-d, 1] * gr
    return out.astype(np.float32)


def _norm_stereo(x: np.ndarray, peak: float = 0.82, sr: int = SR) -> np.ndarray:
    arr = np.asarray(x, dtype=np.float32)
    if arr.ndim == 1:
        return _norm(arr, peak=peak)
    out = arr - np.mean(arr, axis=0, keepdims=True)
    n = len(out)
    fa = min(max(2, int(sr * 0.002)), n // 4)
    fr = min(max(4, int(sr * 0.012)), n // 3)
    if fa > 1:
        out[:fa] *= np.linspace(0.0, 1.0, fa, dtype=np.float32)[:, None]
    if fr > 1:
        out[-fr:] *= np.linspace(1.0, 0.0, fr, dtype=np.float32)[:, None]
    m = float(np.max(np.abs(out))) or 1.0
    return (out / m * peak).astype(np.float32)


def _modal_bell(freq: float, dur: float, sr: int = SR, rng: np.random.Generator | None = None, brightness: float = 1.1) -> np.ndarray:
    n = max(64, int(dur * sr))
    t = np.arange(n) / sr
    partials = [(1.0, 1.0, 3.2), (2.0, 0.55, 4.4), (2.76, 0.32 * brightness, 6.2), (4.07, 0.18 * brightness, 8.8), (5.43, 0.10 * brightness, 12.0)]
    sig = sum(amp * np.sin(2 * np.pi * freq * r * t) * np.exp(-t * dec / max(0.25, dur)) for r, amp, dec in partials if freq * r < sr * 0.44)
    gen = rng or np.random.default_rng(11)
    strike_n = min(n, int(sr * 0.016))
    strike = _bandpass(gen.standard_normal(strike_n), 2100, 7200, sr) * np.exp(-np.arange(strike_n) / (0.0025 * sr)) * 0.32
    sig[:strike_n] += strike
    return np.asarray(sig, dtype=np.float32)


def _add_into(dst: np.ndarray, src: np.ndarray, offset: int) -> None:
    if offset >= len(dst):
        return
    m = min(len(dst) - offset, len(src))
    if m > 0:
        dst[offset:offset + m] += src[:m]


def render_clockwork_tick(is_ratchet: bool, duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int(duration * sr), 64)
    rng = np.random.default_rng(seed)
    out = np.zeros(n, dtype=np.float64)
    clicks = 3 if is_ratchet else 1
    for k in range(clicks):
        pos = int((k * duration / max(clicks, 1)) * 0.72 * sr)
        cn = min(n - pos, int(sr * 0.045))
        if cn <= 16:
            continue
        ct = np.arange(cn) / sr
        f_res = (1950.0 + k * 240.0) * (1.0 + 0.08 * (rng.random() - 0.5))
        pawl = _bandpass(rng.standard_normal(cn), 2600, 8200, sr) * np.exp(-ct * 145.0) * 0.85
        brass = (np.sin(2 * np.pi * f_res * ct) + 0.45 * np.sin(2 * np.pi * f_res * 1.62 * ct)) * np.exp(-ct * 88.0) * 0.50
        out[pos:pos + cn] += (pawl + brass) * (0.85 ** k)
    return _norm(out, peak=0.76)


def render_pendulum_swing(duration: float, seed: int, sr: int = SR, heavy: bool = False) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    env = np.sin(np.pi * (t / max(duration, 0.05))) ** 0.85
    raw = rng.standard_normal(n)
    low_air = _bandpass(raw, 85, 420 if heavy else 680, sr) * env * 0.90
    blade_air = _bandpass(raw, 480, 2600, sr) * (env ** 1.35) * 0.55
    doppler_f = np.cumsum((78.0 if heavy else 115.0) + 165.0 * np.sin(np.pi * t / max(duration, 0.05))) / sr
    iron = np.sin(2 * np.pi * doppler_f) * env * 0.45
    st = _cathedral_tail(low_air + blade_air + iron, wet=0.22 if heavy else 0.16, sr=sr)
    if heavy:
        for k in range(3):
            pos = int((0.06 + k * 0.10) * sr)
            link = _modal_bell(1320.0 + k * 230.0, 0.09, sr=sr, rng=rng) * 0.22
            _add_into(st[:, 0], link * (1.0 - 0.2 * (k % 2)), pos)
            _add_into(st[:, 1], link * (0.8 + 0.2 * (k % 2)), pos)
    return _norm_stereo(st, peak=0.84, sr=sr)


def render_steam_event(mode: str, duration: float, seed: int, sr: int = SR, intensity: float = 0.8) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    raw = rng.standard_normal(n)
    if mode == "lift":
        latch = _modal_bell(440.0 + 35.0 * (rng.random() - 0.5), 0.12, sr=sr, rng=rng) * 0.45
        piston = np.sin(2 * np.pi * np.cumsum(95.0 + 70.0 * (t / max(duration, 0.1))) / sr) * np.sin(np.pi * np.clip(t / max(duration, 0.1), 0, 1)) * 0.42
        hiss_env = np.minimum(1.0, t / 0.06) * np.exp(-np.maximum(0.0, t - duration * 0.45) * 3.8)
        hiss = _bandpass(raw, 650, 4400, sr) * hiss_env * 0.72
        out = piston + hiss
        _add_into(out, latch, 0)
        _add_into(out, _modal_bell(880.0, 0.10, sr=sr, rng=rng) * 0.28, int(n * 0.72))
        return _norm_stereo(_cathedral_tail(out, wet=0.18, sr=sr), peak=0.78, sr=sr)
    if mode == "acolyte":
        valve = np.sin(2 * np.pi * np.cumsum(140.0 + 380.0 * np.exp(-t * 32.0)) / sr) * np.exp(-t * 24.0) * 0.65
        jet = _bandpass(raw, 1100, 6200, sr) * np.exp(-t * 14.0) * 0.85
        fizz = _bandpass(raw, 3400, 8800, sr) * np.exp(-t * 22.0) * 0.35
        return _norm_stereo(_cathedral_tail(valve + jet + fizz, wet=0.16, sr=sr), peak=0.82, sr=sr)
    # steam_vent
    snap = _bandpass(raw[:min(n, int(sr * 0.03))], 1800, 5200, sr) * np.exp(-np.arange(min(n, int(sr * 0.03))) / (0.005 * sr))
    env = np.minimum(1.0, t / 0.025) * np.exp(-t * (4.8 + 1.8 * (1.0 - intensity))) * (0.85 + 0.15 * np.sin(2 * np.pi * 24.0 * t))
    roar = _bandpass(raw, 280, 1400, sr) * env * 0.55 + _bandpass(raw, 1350, 6800, sr) * env * 0.80
    _add_into(roar, snap * 0.70, 0)
    return _norm_stereo(_cathedral_tail(roar, wet=0.20, sr=sr), peak=0.80, sr=sr)


def render_horological_special(kind: str, duration: float, seed: int, sr: int = SR, intensity: float = 0.8) -> np.ndarray:
    n = max(int(duration * sr), 64)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    st = np.zeros((n, 2), dtype=np.float32)

    if kind == "twin_chime":
        c1 = _modal_bell(739.99 * (1.0 + 0.015 * (rng.random() - 0.5)), duration * 0.88, sr=sr, rng=rng, brightness=1.3)
        c2 = _modal_bell(1108.73 * (1.0 + 0.015 * (rng.random() - 0.5)), duration * 0.85, sr=sr, rng=rng, brightness=1.35)
        st[:len(c1), 0] += c1 * 0.82
        st[:len(c1), 1] += c1 * 0.32
        d2 = min(n - 16, int(0.048 * sr))
        _add_into(st[:, 0], c2 * 0.34, d2)
        _add_into(st[:, 1], c2 * 0.85, d2)
        return _norm_stereo(_cathedral_tail(st, wet=0.26, sr=sr), peak=0.84, sr=sr)

    if kind == "pendulum_drone_pulse":
        bell = _modal_bell(880.0 + 40.0 * rng.random(), duration * 0.9, sr=sr, rng=rng, brightness=1.25)
        tick = render_clockwork_tick(False, 0.06, seed + 5, sr=sr)
        _add_into(st[:, 0], bell * 0.7, 0)
        _add_into(st[:, 1], bell * 0.7, 0)
        _add_into(st[:, 0], tick * 0.55, 0)
        _add_into(st[:, 1], tick * 0.55, 0)
        return _norm_stereo(_cathedral_tail(st, wet=0.18, sr=sr), peak=0.80, sr=sr)

    if kind == "bell_slam":
        sub = np.sin(2 * np.pi * np.cumsum(38.0 + 82.0 * np.exp(-t * 15.0)) / sr) * np.exp(-t * 8.5) * 0.90
        gravel = _bandpass(rng.standard_normal(n), 180, 2100, sr) * np.exp(-t * 17.0) * 0.55
        bell = _modal_bell(293.66 + 15.0 * (rng.random() - 0.5), duration * 0.92, sr=sr, rng=rng, brightness=0.95) * 0.72
        mono = sub + gravel
        _add_into(mono, bell, 0)
        return _norm_stereo(_cathedral_tail(mono, wet=0.25, sr=sr), peak=0.88, sr=sr)

    if kind in ("bronze_bell", "glint_tell", "checkpoint_chime", "relic_pickup", "respawn_chime"):
        notes = {
            "bronze_bell": [(293.66, 0.0, 1.0)],
            "glint_tell": [(1760.0, 0.0, 0.9), (2637.0, 0.015, 0.65)],
            "checkpoint_chime": [(587.33, 0.0, 0.8), (739.99, 0.09, 0.72), (880.0, 0.18, 0.95)],
            "relic_pickup": [(739.99, 0.0, 0.8), (1108.73, 0.06, 0.8), (1479.98, 0.12, 0.9)],
            "respawn_chime": [(440.0, 0.0, 0.75), (587.33, 0.07, 0.82), (880.0, 0.15, 0.92)],
        }[kind]
        for idx, (freq, delay_s, amp) in enumerate(notes):
            pos = int(delay_s * sr)
            ch = _modal_bell(freq * (1.0 + 0.02 * (rng.random() - 0.5)), max(0.18, duration - delay_s), sr=sr, rng=rng, brightness=1.25) * amp
            pan_l = 0.75 - 0.12 * (idx % 2)
            pan_r = 0.65 + 0.15 * (idx % 2)
            _add_into(st[:, 0], ch * pan_l, pos)
            _add_into(st[:, 1], ch * pan_r, pos)
        if kind == "glint_tell":
            sweep = np.sin(2 * np.pi * np.cumsum(3100.0 + 1800.0 * (t / max(duration, 0.1))) / sr) * np.exp(-t * 9.0) * 0.42
            st[:, 0] += sweep
            st[:, 1] += sweep
        return _norm_stereo(_cathedral_tail(st, wet=0.26, sr=sr), peak=0.84, sr=sr)

    if kind == "hazard_tell":
        steam = _bandpass(rng.standard_normal(n), 240, 760, sr) * np.minimum(1.0, t / 0.03) * np.exp(-t * 4.8) * 0.72
        horn = (np.sin(2 * np.pi * 110.0 * t) * 0.6 + np.sin(2 * np.pi * 164.8 * t) * 0.45 + np.sin(2 * np.pi * 220.0 * t) * 0.25)
        horn *= (0.65 + 0.35 * np.sin(2 * np.pi * 15.0 * t)) * np.minimum(1.0, t / 0.025) * np.exp(-t * 4.5) * 0.65
        return _norm_stereo(_cathedral_tail(steam + horn, wet=0.20, sr=sr), peak=0.84, sr=sr)

    if kind in ("brass_horn", "organ_chord"):
        freqs = [146.83, 220.0, 293.66] if kind == "brass_horn" else [185.0, 277.18, 369.99, 554.37]
        mono = np.zeros(n, dtype=np.float64)
        for f in freqs:
            for harm, w in ((1, 0.7), (2, 0.45), (3, 0.25), (4, 0.14)):
                mono += w * np.sin(2 * np.pi * f * harm * (1.0 + 0.002 * np.sin(2 * np.pi * 4.5 * t)) * t)
        env = np.minimum(1.0, t / 0.045) * np.exp(-t * (2.6 if kind == "brass_horn" else 1.9))
        return _norm_stereo(_cathedral_tail(mono * env, wet=0.28, sr=sr), peak=0.82, sr=sr)

    if kind in ("boss_phase_shift", "boss_stagger_gong", "boss_defeat_shatter"):
        gong = _modal_bell(146.83 if kind != "boss_stagger_gong" else 196.0, duration * 0.92, sr=sr, rng=rng, brightness=1.15)
        sub = np.sin(2 * np.pi * np.cumsum(34.0 + 95.0 * np.exp(-t * 9.0)) / sr) * np.exp(-t * 4.2) * 0.78
        st[:, 0] += gong * 0.8 + sub
        st[:, 1] += gong * 0.8 + sub
        if kind == "boss_phase_shift":
            for k in range(5):
                tk = render_clockwork_tick(False, 0.05, seed + k, sr=sr) * 0.45
                _add_into(st[:, k % 2], tk, int((0.05 + k * 0.09) * sr))
        elif kind == "boss_defeat_shatter":
            for k in range(9):
                pos = int((0.04 + k * 0.075) * sr)
                shard = _modal_bell(620.0 + k * 145.0, 0.18, sr=sr, rng=rng) * (0.45 * (0.9 ** k))
                _add_into(st[:, k % 2], shard, pos)
        return _norm_stereo(_cathedral_tail(st, wet=0.30, sr=sr), peak=0.88, sr=sr)

    if kind in ("hit_shield", "clock_dash", "wall_slide", "wall_jump", "gate_unlock", "death_rewind"):
        if kind == "hit_shield":
            clank = _bandpass(rng.standard_normal(n), 900, 3600, sr) * np.exp(-t * 32.0) * 0.65
            bell = _modal_bell(520.0, min(0.24, duration), sr=sr, rng=rng, brightness=0.8) * 0.75
            _add_into(clank, bell, 0)
            return _norm(clank, peak=0.82)
        if kind == "clock_dash":
            whirl = _bandpass(rng.standard_normal(n), 600, 3800, sr) * np.sin(np.pi * t / max(duration, 0.05)) ** 0.7 * 0.75
            for k in range(4):
                _add_into(whirl, render_clockwork_tick(False, 0.04, seed + k, sr=sr) * 0.42, int(k * 0.032 * sr))
            return _norm_stereo(_cathedral_tail(whirl, wet=0.14, sr=sr), peak=0.80, sr=sr)
        if kind == "wall_slide":
            slide = _bandpass(rng.standard_normal(n), 450, 2600, sr) * (0.85 + 0.15 * np.sin(2 * np.pi * 16.0 * t))
            return _norm(slide, peak=0.62)
        if kind == "wall_jump":
            return _norm(render_footstep("stone", duration, seed, sr, intensity=0.8) * 0.6 + render_jump(duration, seed + 3, sr) * 0.7, peak=0.76)
        if kind == "death_rewind":
            rev_bell = _modal_bell(587.33, duration * 0.85, sr=sr, rng=rng)[::-1].copy()
            ticks = render_clockwork_tick(True, duration * 0.55, seed + 9, sr=sr)
            _add_into(rev_bell, ticks * 0.55, 0)
            return _norm_stereo(_cathedral_tail(rev_bell, wet=0.24, sr=sr), peak=0.80, sr=sr)
        # gate_unlock
        latch = render_clockwork_tick(True, 0.22, seed, sr=sr)
        grind = _bandpass(rng.standard_normal(n), 140, 900, sr) * np.exp(-t * 3.8) * 0.55
        chime = _modal_bell(369.99, duration * 0.75, sr=sr, rng=rng) * 0.58
        _add_into(grind, latch * 0.7, 0)
        _add_into(grind, chime, int(0.10 * sr))
        return _norm_stereo(_cathedral_tail(grind, wet=0.24, sr=sr), peak=0.82, sr=sr)

    # UI mechanical/horological accents
    if kind == "ui_hover":
        return render_clockwork_tick(False, duration, seed, sr=sr) * 0.55
    if kind == "ui_confirm":
        return _norm(_modal_bell(987.77, duration, sr=sr, rng=rng) * 0.6 + np.pad(render_clockwork_tick(False, 0.04, seed, sr=sr), (0, max(0, n - int(0.04 * sr))))[:n] * 0.5, peak=0.68)
    if kind == "ui_cancel":
        return _norm(_modal_bell(440.0, duration, sr=sr, rng=rng) * 0.45 + np.pad(render_clockwork_tick(False, 0.04, seed, sr=sr), (0, max(0, n - int(0.04 * sr))))[:n] * 0.5, peak=0.65)
    if kind in ("ui_pause", "ui_unpause"):
        f = 587.33 if kind == "ui_unpause" else 392.0
        return _norm(_modal_bell(f, duration, sr=sr, rng=rng) * 0.6 + np.pad(render_clockwork_tick(True, min(duration, 0.14), seed, sr=sr), (0, max(0, n - int(min(duration, 0.14) * sr))))[:n] * 0.5, peak=0.70)
    # ui_error
    dissonance = (np.sin(2 * np.pi * 220.0 * t) + np.sin(2 * np.pi * 233.08 * t)) * np.exp(-t * 14.0)
    return _norm(dissonance, peak=0.72)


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
    if kind in ("clockwork_tick", "ratchet"):
        return render_clockwork_tick(kind == "ratchet", duration, seed, sr=sr)
    if kind == "pendulum_swing":
        return render_pendulum_swing(duration, seed, sr=sr, heavy=intensity >= 0.8)
    if kind in ("steam_vent", "steam_lift", "steam_acolyte_fire"):
        mode = "lift" if kind == "steam_lift" else ("acolyte" if kind == "steam_acolyte_fire" else "vent")
        return render_steam_event(mode, duration, seed, sr=sr, intensity=intensity)
    if kind in FOLEY_KINDS:
        return render_horological_special(kind, duration, seed, sr=sr, intensity=intensity)
    raise ValueError(f"Unknown foley kind {kind!r}")


def detect_foley_kind(cue: Cue) -> str | None:
    if cue.kind in FOLEY_KINDS:
        return cue.kind
    target = f"{cue.kind} {cue.intent or ''}".lower()
    if any(k in target for k in ("twin_chime", "twin chime")):
        return "twin_chime"
    if any(k in target for k in ("steam_lift", "hydraulic lift", "brass lift")):
        return "steam_lift"
    if any(k in target for k in ("steam_acolyte", "steam_fire", "acolyte")):
        return "steam_acolyte_fire"
    if any(k in target for k in ("steam", "valve", "vent")):
        return "steam_vent"
    if any(k in target for k in ("pendulum_drone", "drone_pulse")):
        return "pendulum_drone_pulse"
    if any(k in target for k in ("pendulum", "chainsaw_swing")):
        return "pendulum_swing"
    if any(k in target for k in ("bell_slam", "sentinel_slam")):
        return "bell_slam"
    if any(k in target for k in ("glint", "parry_tell")):
        return "glint_tell"
    if any(k in target for k in ("hazard_tell", "unparryable")):
        return "hazard_tell"
    if any(k in target for k in ("stagger_gong", "gong")):
        return "boss_stagger_gong"
    if any(k in target for k in ("phase_shift",)):
        return "boss_phase_shift"
    if any(k in target for k in ("defeat_shatter", "enemy_shatter")):
        return "boss_defeat_shatter"
    if any(k in target for k in ("ratchet", "escapement")):
        return "ratchet"
    if any(k in target for k in ("clockwork", "tick")):
        return "clockwork_tick"
    if any(k in target for k in ("checkpoint",)):
        return "checkpoint_chime"
    if any(k in target for k in ("relic", "cog_pickup", "bell_shard", "pickup")):
        return "relic_pickup"
    if any(k in target for k in ("gate_open", "floodgate", "unlock")):
        return "gate_unlock"
    if any(k in target for k in ("dash", "clock_dash")):
        return "clock_dash"
    if any(k in target for k in ("shield",)):
        return "hit_shield"
    if any(k in target for k in ("footstep", "step", "walk", "tread", "boot", "shoe")):
        return "footstep"
    if any(k in target for k in ("wall_jump",)):
        return "wall_jump"
    if any(k in target for k in ("wall_slide",)):
        return "wall_slide"
    if any(k in target for k in ("land", "landing")):
        return "land"
    if any(k in target for k in ("jump", "leap", "hop")):
        return "jump"
    if any(k in target for k in ("slash", "swipe", "glaive", "swing")):
        return "slash"
    if any(k in target for k in ("parry", "deflect", "clang", "blade", "sword", "katana", "clash", "steel")):
        return "blade_clash"
    if any(k in target for k in ("sword_ring", "sheathe", "unsheathe", "ring", "blade_ring", "bell")):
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
