"""Physically-modeled parametric Ambient synthesizer: rain, wind, thunder, fire, night, room_tone, cavern_water, forge_ambience, astral_wind (100% deterministic, zero VRAM, CC0, seamless loops)."""
from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

from engine.audio.studio.plan import Candidate, Cue, Provenance, SoundPlan
from engine.audio.studio.sources.base import Availability

SR = 48000
_MODEL = "panelflow-ambient-v3"

AMBIENT_KINDS = {
    "rain",
    "wind",
    "thunder",
    "fire",
    "night",
    "room_tone",
    "cavern_water",
    "forge_ambience",
    "astral_wind",
    "belfry_wind",
    "waterwheel_abbey",
}

_DEFAULT_DUR = {
    "rain": 12.0,
    "wind": 16.0,
    "thunder": 4.5,
    "fire": 12.0,
    "night": 14.0,
    "room_tone": 12.0,
    "cavern_water": 18.0,
    "forge_ambience": 18.0,
    "astral_wind": 18.0,
    "belfry_wind": 16.0,
    "waterwheel_abbey": 16.0,
}


def _make_stereo_loop(left: np.ndarray, right: np.ndarray, sr: int = SR, xfade_sec: float = 1.2, peak: float = 0.65) -> np.ndarray:
    """Equal-power tail-to-head splice for true seamless stereo ambience looping."""
    stereo = np.column_stack([left, right]).astype(np.float32)
    stereo = stereo - np.mean(stereo, axis=0, keepdims=True)
    n = len(stereo)
    fade_n = min(int(xfade_sec * sr), n // 3)
    if fade_n >= 64:
        t = np.linspace(0.0, np.pi * 0.5, fade_n, dtype=np.float32)[:, None]
        blended = stereo[-fade_n:] * np.cos(t) + stereo[:fade_n] * np.sin(t)
        stereo = np.vstack([blended, stereo[fade_n:-fade_n]])
    m = float(np.max(np.abs(stereo))) or 1.0
    return (stereo / m * peak).astype(np.float32)


def _norm_mono(x: np.ndarray, peak: float = 0.70) -> np.ndarray:
    m = float(np.max(np.abs(x))) or 1.0
    return (x / m * peak).astype(np.float32)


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


def render_rain(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int((duration + 1.2) * sr), 256)
    rng = np.random.default_rng(seed)
    l_wash = _bandpass(rng.standard_normal(n), 600, 4200, sr)
    r_wash = _bandpass(rng.standard_normal(n), 600, 4200, sr)
    return _make_stereo_loop(l_wash, r_wash, sr, xfade_sec=1.2, peak=0.55)


def render_wind(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """Organic multi-harmonic atmospheric wind without mechanical LFO pumping."""
    extra = 1.5
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _wind_ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        rumble = _lowpass(noise, 180, sr) * 0.70
        # Non-periodic organic gust drift using incommensurate slow sines
        gust = 0.45 + 0.30 * np.sin(2 * np.pi * 0.09 * t + ch_rng.uniform(0, 6.28)) + 0.25 * np.sin(2 * np.pi * 0.147 * t + ch_rng.uniform(0, 6.28))
        gust = np.clip(gust, 0.15, 1.0) ** 1.4
        air = _bandpass(noise, 260, 1100, sr) * gust * 0.55
        foliage = _bandpass(ch_rng.standard_normal(n), 1400, 3200, sr) * (gust ** 1.8) * 0.14
        return rumble + air + foliage

    return _make_stereo_loop(_wind_ch(rng), _wind_ch(np.random.default_rng(seed + 101)), sr, xfade_sec=extra, peak=0.52)


def render_cavern_water(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """Subterranean aqueduct water flow + cavern air + gentle echoing water drips."""
    extra = 1.5
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        sub_cavern = _lowpass(noise, 160, sr) * 0.45
        flow = _bandpass(noise, 320, 1650, sr) * (0.65 + 0.25 * np.sin(2 * np.pi * 0.13 * t + ch_rng.uniform(0, 6.28))) * 0.45
        drips = np.zeros(n)
        num_drips = max(4, int(duration * 0.9))
        for idx in ch_rng.integers(sr // 2, n - sr // 2, size=num_drips):
            dlen = min(int(sr * 0.14), n - idx)
            dt = np.arange(dlen) / sr
            f0 = ch_rng.uniform(750, 1550)
            blip = np.sin(2 * np.pi * np.cumsum(f0 + 450 * dt * 4.0) / sr) * np.exp(-dt * 28.0) * ch_rng.uniform(0.12, 0.26)
            drips[idx:idx + dlen] += blip
        return sub_cavern + flow + drips

    return _make_stereo_loop(_ch(rng), _ch(np.random.default_rng(seed + 202)), sr, xfade_sec=extra, peak=0.50)


def render_forge_ambience(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """Volcanic foundry furnace rumble, warm magma shimmer, and distant muted steam breath."""
    extra = 1.5
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        furnace = _lowpass(noise, 140, sr) * (0.75 + 0.2 * np.sin(2 * np.pi * 0.11 * t))
        heat_hiss = _bandpass(noise, 280, 950, sr) * (0.55 + 0.25 * np.sin(2 * np.pi * 0.23 * t + ch_rng.uniform(0, 6.28))) * 0.32
        embers = np.zeros(n)
        for idx in ch_rng.integers(sr // 3, n - sr // 3, size=max(5, int(duration * 2.5))):
            clen = min(int(sr * 0.04), n - idx)
            ct = np.arange(clen) / sr
            embers[idx:idx + clen] += _bandpass(ch_rng.standard_normal(clen), 1200, 3200, sr) * np.exp(-ct * 75.0) * 0.18
        return furnace + heat_hiss + embers

    return _make_stereo_loop(_ch(rng), _ch(np.random.default_rng(seed + 303)), sr, xfade_sec=extra, peak=0.48)


def render_astral_wind(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """High-altitude celestial breeze with faint harmonic crystalline air resonance."""
    extra = 1.5
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        breeze = _bandpass(noise, 220, 1200, sr) * (0.55 + 0.3 * np.sin(2 * np.pi * 0.11 * t + ch_rng.uniform(0, 6.28))) * 0.55
        sub = _lowpass(noise, 130, sr) * 0.35
        # Very subtle harmonic pad breath (F#3/C#4/A4)
        shimmer = (
            0.035 * np.sin(2 * np.pi * 185.0 * t)
            + 0.025 * np.sin(2 * np.pi * 277.18 * t)
            + 0.015 * np.sin(2 * np.pi * 440.0 * t)
        ) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.08 * t + ch_rng.uniform(0, 3.14)))
        return breeze + sub + shimmer

    return _make_stereo_loop(_ch(rng), _ch(np.random.default_rng(seed + 404)), sr, xfade_sec=extra, peak=0.45)


def render_thunder(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    n = max(int(duration * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    crack_env = np.where(t < 0.08, t / 0.08, np.exp(-(t - 0.08) * 6.0))
    crack = _bandpass(noise, 200, 2400, sr) * crack_env
    sub = np.sin(2 * np.pi * np.cumsum(26.0 + 35.0 * np.exp(-t * 2.5)) / sr) * np.exp(-t * 1.2)
    tail_env = np.where(t < 0.15, 0.2 + 0.8 * (t / 0.15), np.exp(-(t - 0.15) * 0.95))
    rumble = _lowpass(noise, 110, sr) * tail_env * (1.0 + 0.35 * np.sin(2 * np.pi * 3.5 * t))
    return _norm_mono(0.6 * crack + 0.8 * sub + 0.9 * rumble, peak=0.85)


def render_fire(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    extra = 1.0
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        warmth = _lowpass(noise, 220, sr) * (1.0 + 0.2 * np.sin(2 * np.pi * 1.3 * t))
        crackles = np.zeros(n)
        for idx in ch_rng.integers(sr // 4, max(sr // 4 + 1, n - 100), size=int(duration * 10)):
            c_len = min(80, n - idx)
            crackles[idx:idx + c_len] += ch_rng.standard_normal(c_len) * np.exp(-np.arange(c_len) / 9.0) * ch_rng.uniform(0.3, 0.8)
        return 0.55 * warmth + 0.65 * crackles

    return _make_stereo_loop(_ch(rng), _ch(np.random.default_rng(seed + 505)), sr, xfade_sec=extra, peak=0.58)


def render_night(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    extra = 1.0
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    crickets = np.sin(2 * np.pi * 4850.0 * t) * (np.maximum(0, np.sin(2 * np.pi * 5.2 * t)) ** 3) * 0.35
    floor = _lowpass(rng.standard_normal(n), 280, sr) * 0.2
    return _make_stereo_loop(crickets + floor, crickets * 0.85 + _lowpass(rng.standard_normal(n), 280, sr) * 0.2, sr, xfade_sec=extra, peak=0.50)


def render_room_tone(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    extra = 1.0
    n = max(int((duration + extra) * sr), 256)
    rng = np.random.default_rng(seed)
    l = _lowpass(rng.standard_normal(n), 180, sr)
    r = _lowpass(np.random.default_rng(seed + 11).standard_normal(n), 180, sr)
    return _make_stereo_loop(l, r, sr, xfade_sec=extra, peak=0.45)


def render_belfry_wind(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """High-altitude Pendulum Belfry tower wind + brass bell-wire resonance + distant steam valve sighs & bell shimmer."""
    extra = 1.5
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        draft = _bandpass(noise, 180, 1250, sr) * (0.50 + 0.32 * np.sin(2 * np.pi * 0.11 * t + ch_rng.uniform(0, 6.28)) + 0.18 * np.sin(2 * np.pi * 0.19 * t)) * 0.55
        sub = _lowpass(noise, 135, sr) * 0.36
        # F#3 (185.0 Hz) & C#4 (277.18 Hz) faint wire hum
        wire = (0.045 * np.sin(2 * np.pi * 185.0 * t) + 0.032 * np.sin(2 * np.pi * 369.99 * t) + 0.022 * np.sin(2 * np.pi * 554.37 * t))
        wire *= 0.65 + 0.35 * np.sin(2 * np.pi * 0.07 * t + ch_rng.uniform(0, 3.14))
        bells = np.zeros(n)
        for idx in ch_rng.integers(sr // 2, max(sr // 2 + 1, n - sr // 2), size=max(3, int(duration * 0.38))):
            blen = min(int(sr * 1.1), n - idx)
            bt = np.arange(blen) / sr
            bf = ch_rng.choice([739.99, 1108.73, 1479.98])
            tone = (np.sin(2 * np.pi * bf * bt) + 0.4 * np.sin(2 * np.pi * bf * 2.0 * bt) * np.exp(-bt * 4.0)) * np.minimum(1.0, bt / 0.012) * np.exp(-bt * 3.8) * 0.14
            bells[idx:idx + blen] += tone
        return draft + sub + wire + bells

    return _make_stereo_loop(_ch(rng), _ch(np.random.default_rng(seed + 606)), sr, xfade_sec=extra, peak=0.50)


def render_waterwheel_abbey(duration: float, seed: int, sr: int = SR) -> np.ndarray:
    """Flooded Nave of Weights ambience: deep D Dorian drone, waterwheel rush, and cavern drops."""
    extra = 1.5
    n = max(int((duration + extra) * sr), 256)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)

    def _ch(ch_rng):
        noise = ch_rng.standard_normal(n)
        drone = 0.055 * np.sin(2 * np.pi * 73.42 * t) + 0.035 * np.sin(2 * np.pi * 110.0 * t)
        wheel = _bandpass(noise, 110, 520, sr) * (0.55 + 0.42 * np.sin(2 * np.pi * 0.25 * t + ch_rng.uniform(0, 6.28))) * 0.50
        drips = np.zeros(n)
        for idx in ch_rng.integers(sr // 3, max(sr // 3 + 1, n - sr // 3), size=max(5, int(duration * 1.1))):
            dlen = min(int(sr * 0.12), n - idx)
            dt = np.arange(dlen) / sr
            f0 = ch_rng.choice([880.0, 1174.66, 1396.91, 1760.0]) * ch_rng.uniform(0.96, 1.04)
            drips[idx:idx + dlen] += np.sin(2 * np.pi * np.cumsum(f0 * (1.0 + 0.5 * dt / 0.12)) / sr) * np.exp(-dt * 38.0) * 0.24
        return drone + wheel + drips

    return _make_stereo_loop(_ch(rng), _ch(np.random.default_rng(seed + 707)), sr, xfade_sec=extra, peak=0.52)


def render_ambient(kind: str, duration: float, seed: int, sr: int = SR) -> np.ndarray:
    if kind == "rain":
        return render_rain(duration, seed, sr)
    if kind == "wind":
        return render_wind(duration, seed, sr)
    if kind == "cavern_water":
        return render_cavern_water(duration, seed, sr)
    if kind == "forge_ambience":
        return render_forge_ambience(duration, seed, sr)
    if kind == "astral_wind":
        return render_astral_wind(duration, seed, sr)
    if kind == "belfry_wind":
        return render_belfry_wind(duration, seed, sr)
    if kind == "waterwheel_abbey":
        return render_waterwheel_abbey(duration, seed, sr)
    if kind == "thunder":
        return render_thunder(duration, seed, sr)
    if kind == "fire":
        return render_fire(duration, seed, sr)
    if kind == "night":
        return render_night(duration, seed, sr)
    if kind in ("room_tone", "interior", "noise_bed"):
        return render_room_tone(duration, seed, sr)
    raise ValueError(f"Unknown ambient kind {kind!r}")


def detect_ambient_kind(cue: Cue) -> str | None:
    if cue.kind in AMBIENT_KINDS:
        return cue.kind
    target = f"{cue.kind} {cue.intent or ''}".lower()
    if any(k in target for k in ("belfry", "clock_tower", "pendulum_hall")):
        return "belfry_wind"
    if any(k in target for k in ("waterwheel", "nave", "flooded_abbey")):
        return "waterwheel_abbey"
    if any(k in target for k in ("forge", "foundry", "lava", "magma", "furnace", "volcan")):
        return "forge_ambience"
    if any(k in target for k in ("aqueduct", "cavern", "ocean", "water", "drip", "stream", "river")):
        return "cavern_water"
    if any(k in target for k in ("astral", "star", "observatory", "space", "celestial")):
        return "astral_wind"
    if any(k in target for k in ("rain", "storm", "downpour", "drizzle", "shower")):
        return "rain"
    if any(k in target for k in ("wind", "breeze", "gust", "stormy", "mountain", "forest")):
        return "wind"
    if any(k in target for k in ("thunder", "lightning", "storm_strike")):
        return "thunder"
    if any(k in target for k in ("fire", "flame", "campfire", "torch", "burning", "blaze")):
        return "fire"
    if any(k in target for k in ("night", "cricket", "dusk", "evening", "midnight")):
        return "night"
    if any(k in target for k in ("room", "interior", "hall", "indoor", "office", "dungeon", "castle", "ambient", "ambience")):
        return "room_tone"
    return None


class AmbientSynthProvider:
    name = "ambient"

    def availability(self) -> Availability:
        return Availability(True)

    def find(self, cue: Cue, out_dir: Path, plan: SoundPlan, limit: int = 3) -> list[Candidate]:
        kind = detect_ambient_kind(cue)
        if not kind:
            return []

        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        dur = float(cue.hints.get("duration_sec") or _DEFAULT_DUR.get(kind, 12.0))
        if cue.t_out and cue.t_in and (cue.t_out > cue.t_in):
            dur = max(1.0, cue.t_out - cue.t_in)

        cands: list[Candidate] = []
        for i in range(limit):
            seed = 3000 + i * 41
            path = out_dir / f"{cue.id}_ambient_{kind}_{seed}.wav"
            data = render_ambient(kind, dur, seed)
            sf.write(str(path), data, SR, subtype="PCM_16")
            cands.append(
                Candidate(
                    id=uuid.uuid4().hex[:10],
                    path=str(path),
                    provider=self.name,
                    label=f"Ambient {kind.replace('_', ' ').title()} #{i + 1}",
                    provenance=Provenance(source="ambient", licence="CC0", model=_MODEL, seed=seed),
                )
            )
        return cands
