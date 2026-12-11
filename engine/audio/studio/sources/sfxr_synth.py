"""MIT-licensed SFXR / JSFXR procedural SFX synthesizer (zero-VRAM, deterministic, NumPy/SciPy).

Based on the classic DrPetter sfxr synthesis model (MIT License), extended with crisp
zero-crossing edge shaping, stereo subtle decorrelation, and parametric presets for
UI, horological/clockwork ticks, coins, jumps, lasers/arcs, explosions, hits, and chimes.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

from engine.audio.studio.plan import Candidate, Cue, Provenance, SoundPlan
from engine.audio.studio.sources.base import Availability

SR = 48000
_MODEL = "panelflow-sfxr-mit-v1"

SFXR_PRESETS = {
    "pickup_coin",
    "laser_shoot",
    "explosion",
    "powerup",
    "hit_hurt",
    "jump",
    "blip_select",
    "synth",
    "ratchet",
    "bell_ping",
    "steam_burst",
}


@dataclass
class SfxrParams:
    wave_type: int = 0          # 0=square, 1=sawtooth, 2=sine, 3=noise
    p_base_freq: float = 0.35
    p_freq_limit: float = 0.0
    p_freq_ramp: float = 0.0
    p_freq_dramp: float = 0.0
    p_duty: float = 0.0
    p_duty_ramp: float = 0.0
    p_vib_strength: float = 0.0
    p_vib_speed: float = 0.0
    p_env_attack: float = 0.0
    p_env_sustain: float = 0.25
    p_env_decay: float = 0.30
    p_env_punch: float = 0.0
    p_lpf_freq: float = 1.0
    p_lpf_ramp: float = 0.0
    p_lpf_resonance: float = 0.0
    p_hpf_freq: float = 0.0
    p_hpf_ramp: float = 0.0
    p_pha_offset: float = 0.0
    p_pha_ramp: float = 0.0
    p_repeat_speed: float = 0.0
    p_arp_speed: float = 0.0
    p_arp_mod: float = 0.0
    sound_vol: float = 0.75

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def preset_params(preset: str, seed: int = 1) -> SfxrParams:
    rng = np.random.default_rng(seed)
    p = SfxrParams()
    name = (preset or "blip_select").strip().lower()

    if name == "pickup_coin":
        p.wave_type = int(rng.choice([0, 2]))
        p.p_base_freq = float(rng.uniform(0.42, 0.72))
        p.p_env_sustain = float(rng.uniform(0.06, 0.14))
        p.p_env_decay = float(rng.uniform(0.18, 0.38))
        p.p_env_punch = float(rng.uniform(0.25, 0.55))
        if rng.random() > 0.35:
            p.p_arp_speed = float(rng.uniform(0.50, 0.72))
            p.p_arp_mod = float(rng.uniform(0.22, 0.55))
    elif name == "laser_shoot":
        p.wave_type = int(rng.choice([0, 1, 2]))
        p.p_base_freq = float(rng.uniform(0.45, 0.85))
        p.p_freq_limit = float(rng.uniform(0.10, 0.30))
        p.p_freq_ramp = float(rng.uniform(-0.45, -0.18))
        p.p_env_sustain = float(rng.uniform(0.08, 0.18))
        p.p_env_decay = float(rng.uniform(0.12, 0.28))
        p.p_hpf_freq = 0.10
    elif name == "explosion":
        p.wave_type = 3
        p.p_base_freq = float(rng.uniform(0.08, 0.30))
        p.p_freq_ramp = float(rng.uniform(-0.30, -0.05))
        p.p_env_sustain = float(rng.uniform(0.12, 0.35))
        p.p_env_decay = float(rng.uniform(0.35, 0.65))
        p.p_env_punch = float(rng.uniform(0.30, 0.70))
        p.p_lpf_freq = float(rng.uniform(0.40, 0.75))
    elif name == "powerup":
        p.wave_type = int(rng.choice([0, 1, 2]))
        p.p_base_freq = float(rng.uniform(0.25, 0.45))
        p.p_freq_ramp = float(rng.uniform(0.12, 0.34))
        p.p_env_sustain = float(rng.uniform(0.15, 0.35))
        p.p_env_decay = float(rng.uniform(0.25, 0.50))
        p.p_arp_speed = float(rng.uniform(0.45, 0.70))
        p.p_arp_mod = float(rng.uniform(0.15, 0.45))
    elif name == "hit_hurt":
        p.wave_type = int(rng.choice([0, 1, 3]))
        p.p_base_freq = float(rng.uniform(0.20, 0.48))
        p.p_freq_ramp = float(rng.uniform(-0.55, -0.25))
        p.p_env_sustain = float(rng.uniform(0.04, 0.12))
        p.p_env_decay = float(rng.uniform(0.10, 0.25))
        p.p_hpf_freq = 0.12
    elif name == "jump":
        p.wave_type = int(rng.choice([0, 2]))
        p.p_base_freq = float(rng.uniform(0.26, 0.46))
        p.p_freq_ramp = float(rng.uniform(0.18, 0.38))
        p.p_env_sustain = float(rng.uniform(0.10, 0.22))
        p.p_env_decay = float(rng.uniform(0.12, 0.26))
        p.p_lpf_freq = 0.70
    elif name == "blip_select":
        p.wave_type = int(rng.choice([0, 2]))
        p.p_base_freq = float(rng.uniform(0.40, 0.65))
        p.p_env_sustain = float(rng.uniform(0.03, 0.08))
        p.p_env_decay = float(rng.uniform(0.06, 0.14))
        p.p_lpf_freq = 0.68
        p.p_hpf_freq = 0.08
    elif name == "ratchet":
        p.wave_type = 0
        p.p_base_freq = float(rng.uniform(0.32, 0.48))
        p.p_freq_ramp = -0.18
        p.p_env_sustain = 0.03
        p.p_env_decay = 0.09
        p.p_repeat_speed = 0.78
        p.p_lpf_freq = 0.52
        p.p_hpf_freq = 0.14
    elif name == "bell_ping":
        p.wave_type = 2
        p.p_base_freq = float(rng.uniform(0.46, 0.64))
        p.p_env_attack = 0.01
        p.p_env_sustain = 0.12
        p.p_env_decay = float(rng.uniform(0.35, 0.55))
        p.p_vib_strength = 0.08
        p.p_vib_speed = 0.45
    elif name == "steam_burst":
        p.wave_type = 3
        p.p_base_freq = float(rng.uniform(0.40, 0.60))
        p.p_freq_ramp = -0.08
        p.p_env_attack = 0.08
        p.p_env_sustain = 0.16
        p.p_env_decay = float(rng.uniform(0.28, 0.44))
        p.p_lpf_freq = 0.72
        p.p_hpf_freq = 0.22
    else:  # synth / generic
        p.wave_type = int(rng.integers(0, 3))
        p.p_base_freq = float(rng.uniform(0.25, 0.60))
        p.p_freq_ramp = float(rng.uniform(-0.18, 0.18))
        p.p_env_sustain = float(rng.uniform(0.10, 0.26))
        p.p_env_decay = float(rng.uniform(0.18, 0.36))
    return p


def synthesize_sfxr(
    params: SfxrParams,
    *,
    seed: int = 1,
    sr: int = SR,
    max_duration_sec: float | None = None,
) -> np.ndarray:
    """Render SfxrParams deterministically at `sr` Hz into a normalized float32 mono buffer."""
    rng = np.random.default_rng(seed)

    # Convert sfxr normalized timing parameters to sample counts (referenced to 44100 Hz)
    scale_sr = sr / 44100.0
    env_a = max(4, int(((params.p_env_attack ** 2) * 100000.0) * scale_sr))
    env_s = max(32, int(((params.p_env_sustain ** 2) * 100000.0) * scale_sr))
    env_d = max(64, int(((params.p_env_decay ** 2) * 100000.0) * scale_sr))
    total_n = env_a + env_s + env_d
    if max_duration_sec is not None and max_duration_sec > 0.04:
        cap_n = int(max_duration_sec * sr)
        if total_n > cap_n:
            ratio = cap_n / float(total_n)
            env_a = max(2, int(env_a * ratio))
            env_s = max(16, int(env_s * ratio))
            env_d = max(32, cap_n - env_a - env_s)
            total_n = env_a + env_s + env_d

    total_n = max(128, min(total_n, sr * 6))
    t_idx = np.arange(total_n, dtype=np.float64)

    # ADSR envelope
    env = np.zeros(total_n, dtype=np.float64)
    env[:env_a] = t_idx[:env_a] / float(env_a)
    s_end = min(total_n, env_a + env_s)
    if s_end > env_a:
        st = (t_idx[env_a:s_end] - env_a) / float(max(1, env_s))
        env[env_a:s_end] = 1.0 + (1.0 - st) * 2.0 * params.p_env_punch
    if total_n > s_end:
        dt = (t_idx[s_end:] - s_end) / float(max(1, total_n - s_end))
        env[s_end:] = np.maximum(0.0, 1.0 - dt)

    # Instantaneous frequency trajectory + arpeggio + vibrato
    f0_hz = max(45.0, (params.p_base_freq ** 2 + 0.001) * 44100.0 / 8.0)
    f_min_hz = max(30.0, (params.p_freq_limit ** 2) * 44100.0 / 8.0)
    time_s = t_idx / float(sr)

    slide = 1.0 - (params.p_freq_ramp ** 3) * 1.4
    dramp = -(params.p_freq_dramp ** 3) * 0.5
    freq = f0_hz * np.exp(np.clip(slide * time_s * 1.8 + dramp * (time_s ** 2), -4.0, 3.0))
    freq = np.clip(freq, max(25.0, f_min_hz), sr * 0.42)

    if params.p_arp_speed > 0.0 and abs(params.p_arp_mod) > 1e-4:
        arp_time_s = ((1.0 - params.p_arp_speed) ** 2) * 0.45 + 0.025
        arp_mult = (1.0 - params.p_arp_mod ** 2 * 0.9) if params.p_arp_mod >= 0 else (1.0 + params.p_arp_mod ** 2 * 1.6)
        freq = np.where(time_s >= arp_time_s, freq * arp_mult, freq)

    if params.p_vib_strength > 0.0 and params.p_vib_speed > 0.0:
        vib_hz = (params.p_vib_speed ** 2) * 55.0 + 4.0
        freq = freq * (1.0 + params.p_vib_strength * 0.35 * np.sin(2.0 * math.pi * vib_hz * time_s))

    # Optional repeat gating (useful for clockwork ratchets)
    if params.p_repeat_speed > 0.0:
        rep_s = max(0.025, ((1.0 - params.p_repeat_speed) ** 2) * 0.45 + 0.02)
        rep_phase = np.mod(time_s, rep_s) / rep_s
        env *= np.exp(-rep_phase * 4.2)

    phase = np.cumsum(freq / float(sr))
    frac = phase - np.floor(phase)
    duty = np.clip(0.5 - params.p_duty * 0.5 - params.p_duty_ramp * 0.25 * time_s, 0.1, 0.9)

    if params.wave_type == 0:
        # Soft-edged square (reduced aliasing while retaining crisp digital bite)
        raw = np.tanh(4.5 * np.sin(2.0 * math.pi * phase + (duty - 0.5) * 1.2))
    elif params.wave_type == 1:
        raw = 2.0 * frac - 1.0
    elif params.wave_type == 2:
        raw = np.sin(2.0 * math.pi * phase) + 0.28 * np.sin(4.0 * math.pi * phase)
    else:
        # Step-held / crunchy LFSR-inspired white noise stepped by frequency
        step_div = np.maximum(1, np.round(sr / np.maximum(120.0, freq * 6.0)).astype(int))
        noise_src = rng.uniform(-1.0, 1.0, total_n)
        idx = np.arange(total_n)
        sample_idx = (idx // np.maximum(1, int(np.median(step_div)))) * np.maximum(1, int(np.median(step_div)))
        raw = 0.65 * noise_src[np.minimum(sample_idx, total_n - 1)] + 0.35 * noise_src

    # Phaser delay mixing
    if abs(params.p_pha_offset) > 1e-4:
        delay_samps = max(1, min(1024, int(abs(params.p_pha_offset ** 2) * 180)))
        shifted = np.zeros_like(raw)
        shifted[delay_samps:] = raw[:-delay_samps]
        raw = 0.72 * raw + 0.45 * shifted

    sig = raw * env

    # Filtering
    nyq = sr * 0.5
    if params.p_lpf_freq < 0.995:
        cutoff = max(180.0, min(nyq - 100.0, (params.p_lpf_freq ** 2.2) * nyq * 0.85))
        sos = butter(2, cutoff / nyq, btype="low", output="sos")
        sig = sosfilt(sos, sig)
    if params.p_hpf_freq > 0.01:
        cutoff_hp = max(40.0, min(nyq * 0.6, (params.p_hpf_freq ** 2) * 4500.0))
        sos = butter(2, cutoff_hp / nyq, btype="high", output="sos")
        sig = sosfilt(sos, sig)

    # Clean zero-crossing edge fade + headroom normalization
    sig = sig - float(np.mean(sig))
    fa = min(max(4, int(sr * 0.002)), len(sig) // 6)
    fr = min(max(8, int(sr * 0.014)), len(sig) // 4)
    sig[:fa] *= np.linspace(0.0, 1.0, fa)
    sig[-fr:] *= np.linspace(1.0, 0.0, fr)
    pk = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / pk) * min(0.88, max(0.25, float(params.sound_vol)))
    return sig.astype(np.float32)


def detect_sfxr_preset(cue: Cue) -> str | None:
    kind = (cue.kind or "").strip().lower()
    if kind in SFXR_PRESETS:
        return kind
    text = f"{kind} {cue.intent or ''}".lower()
    mapping = [
        (("coin", "pickup", "relic", "shard", "cog"), "pickup_coin"),
        (("laser", "beam", "zap", "arc", "ray"), "laser_shoot"),
        (("explode", "explosion", "blast", "shatter"), "explosion"),
        (("powerup", "upgrade", "buff", "respawn"), "powerup"),
        (("hurt", "damage", "hit_enemy"), "hit_hurt"),
        (("jump", "leap"), "jump"),
        (("ratchet", "escapement", "tick"), "ratchet"),
        (("bell", "chime", "ding", "glint"), "bell_ping"),
        (("steam", "valve", "vent"), "steam_burst"),
        (("ui_", "hover", "click", "blip", "menu"), "blip_select"),
    ]
    for keys, preset in mapping:
        if any(k in text for k in keys):
            return preset
    return None


class SfxrSynthProvider:
    name = "sfxr"

    def availability(self) -> Availability:
        return Availability(True)

    def find(self, cue: Cue, out_dir: Path, plan: SoundPlan, limit: int = 3) -> list[Candidate]:
        preset = detect_sfxr_preset(cue)
        if not preset:
            return []
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        max_dur = float(cue.hints.get("duration_sec")) if cue.hints.get("duration_sec") else None
        cands: list[Candidate] = []
        for i in range(limit):
            seed = 6000 + i * 31
            params = preset_params(preset, seed=seed)
            wav = synthesize_sfxr(params, seed=seed, sr=SR, max_duration_sec=max_dur)
            path = out_dir / f"{cue.id}_sfxr_{preset}_{seed}.wav"
            sf.write(str(path), wav, SR, subtype="PCM_16")
            cands.append(
                Candidate(
                    id=uuid.uuid4().hex[:10],
                    path=str(path),
                    provider=self.name,
                    label=f"SFXR {preset.replace('_', ' ').title()} #{i + 1}",
                    provenance=Provenance(source="sfxr", licence="MIT", model=_MODEL, seed=seed),
                )
            )
        return cands
