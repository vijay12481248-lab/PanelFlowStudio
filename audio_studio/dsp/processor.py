"""Deterministic DSP ops (spec §4 edit_audio_clip): EQ, filters, gain, pitch/speed, dynamics, reverb."""
from __future__ import annotations

import numpy as np
from scipy import signal

from ..errors import invalid_input
from .cleaner import de_click, fade, remove_dc, trim_silence
from .looper import make_seamless_loop


def apply_gain_db(x: np.ndarray, gain_db: float) -> np.ndarray:
    return x * (10 ** (gain_db / 20.0))


def butter_filter(x: np.ndarray, sr: int, cutoff_hz: float, kind: str, order: int = 4) -> np.ndarray:
    if cutoff_hz <= 0 or cutoff_hz >= sr / 2:
        raise invalid_input(f"cutoff {cutoff_hz}Hz invalid for sr={sr}", "Use a cutoff between 1Hz and Nyquist.")
    sos = signal.butter(order, cutoff_hz, btype=kind, fs=sr, output="sos")
    return signal.sosfilt(sos, x, axis=0)


def parametric_eq(x: np.ndarray, sr: int, freq_hz: float, gain_db: float, q: float = 1.0) -> np.ndarray:
    """RBJ peaking EQ biquad (linear phase not guaranteed; deterministic)."""
    if not (0 < freq_hz < sr / 2) or q <= 0:
        raise invalid_input(f"EQ freq {freq_hz}Hz / Q {q} invalid", "freq must be < Nyquist and Q > 0.")
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * np.pi * freq_hz / sr
    alpha = np.sin(w0) / (2 * q)
    b = np.array([1 + alpha * A, -2 * np.cos(w0), 1 - alpha * A])
    a = np.array([1 + alpha / A, -2 * np.cos(w0), 1 - alpha / A])
    a0 = a[0]
    b, a = b / a0, a / a0
    return signal.lfilter(b, a, x, axis=0)


def resample_speed(x: np.ndarray, ratio: float) -> np.ndarray:
    """Speed up/down by linear-interpolation resampling (changes pitch too — classic varispeed)."""
    if ratio <= 0:
        raise invalid_input("speed_ratio must be > 0")
    n = x.shape[0]
    new_n = max(1, int(round(n / ratio)))
    xp = np.linspace(0, n - 1, new_n)
    idx0 = np.floor(xp).astype(int)
    idx1 = np.minimum(idx0 + 1, n - 1)
    frac = (xp - idx0)[:, None]
    return x[idx0] * (1 - frac) + x[idx1] * frac


def pitch_shift_semitones(x: np.ndarray, semitones: float) -> np.ndarray:
    """Varispeed pitch shift (length changes inversely). Labelled honestly: no phase vocoder."""
    return resample_speed(x, 2 ** (semitones / 12.0))


def soft_compress(x: np.ndarray, threshold_db: float = -12.0, ratio: float = 4.0,
                  attack_ms: float = 5.0, release_ms: float = 50.0, sr: int = 48000) -> np.ndarray:
    """Simple program-dependent soft-knee feedforward compressor on the mono sum, applied per-channel."""
    if ratio < 1:
        raise invalid_input("compressor ratio must be >= 1")
    mono = np.mean(np.abs(x), axis=1)
    atk = np.exp(-1.0 / max(1, sr * attack_ms / 1000.0))
    rel = np.exp(-1.0 / max(1, sr * release_ms / 1000.0))
    env = np.zeros_like(mono)
    cur = 0.0
    for i, v in enumerate(mono):
        coeff = atk if v > cur else rel
        cur = coeff * cur + (1 - coeff) * v
        env[i] = cur
    thr = 10 ** (threshold_db / 20.0)
    gain = np.ones_like(env)
    over = env > thr
    if over.any():
        excess_db = 20 * np.log10(np.maximum(env[over], 1e-12) / thr)
        gain[over] = 10 ** (-(excess_db * (1 - 1.0 / ratio)) / 20.0)
    return x * gain[:, None]


def synthetic_room_ir(sr: int, duration_sec: float = 0.35, decay: float = 4.0, seed: int = 7) -> np.ndarray:
    """Deterministic exponentially-decaying noise IR (mono) for shared-room glue when no CC0 IR is supplied."""
    rng = np.random.default_rng(seed)
    n = int(sr * duration_sec)
    t = np.arange(n) / sr
    return (rng.standard_normal(n) * np.exp(-decay * t)).astype(np.float64)


def convolution_reverb(x: np.ndarray, ir: np.ndarray, wet: float = 0.12) -> np.ndarray:
    """FFT convolution with a (mono) IR, wet/dry mixed, length preserved."""
    if wet < 0 or wet > 1:
        raise invalid_input("wet_mix must be 0..1")
    ir = np.asarray(ir, dtype=np.float64).reshape(-1)
    if ir.size == 0:
        raise invalid_input("empty impulse response")
    mix = np.zeros_like(x)
    for ch in range(x.shape[1]):
        wet_sig = signal.fftconvolve(x[:, ch], ir)[: x.shape[0]]
        mix[:, ch] = (1 - wet) * x[:, ch] + wet * wet_sig
    peak = np.max(np.abs(mix)) if mix.size else 0.0
    if peak > 1.0:
        mix = mix / peak * 0.99
    return mix


def load_ir(path: str, sr: int) -> np.ndarray:
    from .io import read_wav
    ir, ir_sr = read_wav(path)
    if ir_sr != sr:
        ir = resample_speed(ir, sr / ir_sr)
    return ir[:, 0] if ir.shape[1] == 1 else np.mean(ir, axis=1)


def apply_operations(x: np.ndarray, sr: int, operations: list[dict]) -> tuple[np.ndarray, list[str]]:
    """Apply a list of DSPOperation dicts (spec §4). Returns (audio, applied_op_names)."""
    applied: list[str] = []
    for op in operations:
        name = op.get("op")
        if name == "trim_silence":
            x = trim_silence(x, sr, threshold_db=float(op.get("threshold_db", -50.0)),
                             pad_ms=float(op.get("pad_ms", 2.0)), leading_only=bool(op.get("leading_only", False)))
        elif name == "remove_dc":
            x = remove_dc(x)
        elif name == "de_click":
            x = de_click(x, sr, threshold_db=float(op.get("threshold_db", 20.0)))
        elif name == "fade":
            x = fade(x, sr, float(op.get("fade_in_ms", 5.0)), float(op.get("fade_out_ms", 5.0)))
        elif name == "gain_db":
            x = apply_gain_db(x, float(op.get("gain_db", 0.0)))
        elif name == "highpass":
            x = butter_filter(x, sr, float(op.get("cutoff_hz", 80.0)), "highpass")
        elif name == "lowpass":
            x = butter_filter(x, sr, float(op.get("cutoff_hz", 12000.0)), "lowpass")
        elif name == "eq":
            x = parametric_eq(x, sr, float(op.get("freq_hz", 1000.0)), float(op.get("gain_db", 0.0)), float(op.get("q", 1.0)))
        elif name == "pitch_semitones":
            x = pitch_shift_semitones(x, float(op.get("semitones", 0.0)))
        elif name == "speed_ratio":
            x = resample_speed(x, float(op.get("ratio", 1.0)))
        elif name == "compress":
            x = soft_compress(x, threshold_db=float(op.get("threshold_db", -12.0)),
                              ratio=float(op.get("ratio", 4.0)), sr=sr)
        elif name == "reverb_ir":
            ir_path = op.get("ir_file")
            ir = load_ir(ir_path, sr) if ir_path else synthetic_room_ir(sr, seed=int(op.get("seed", 7)))
            x = convolution_reverb(x, ir, wet=float(op.get("wet_mix", 0.12)))
        elif name == "make_seamless_loop":
            x = make_seamless_loop(x, sr, crossfade_ms=float(op.get("crossfade_ms", 50.0)))
        elif name == "master":
            from .master import master_to_target
            x, _ = master_to_target(x, sr, target_lufs=float(op.get("target_lufs", -14.0)),
                                    ceiling_dbtp=float(op.get("ceiling_dbtp", -1.0)))
        else:
            raise invalid_input(f"Unknown DSP operation '{name}'",
                                "Allowed: trim_silence, remove_dc, fade, de_click, eq, highpass, lowpass, pitch_semitones, speed_ratio, gain_db, compress, reverb_ir, make_seamless_loop, master")
        applied.append(str(name))
    return x, applied
