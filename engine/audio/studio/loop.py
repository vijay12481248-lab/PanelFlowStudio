"""Seamless infinite loop crossfading, dead-silence trimming, acoustic QA analysis, and score stem isolation."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

SR = 48000


def _find_zero_crossing(signal: np.ndarray, search_idx: int, window: int = 1600) -> int:
    """Locate the nearest zero-crossing with positive slope around search_idx."""
    n = len(signal)
    if n < 4:
        return max(0, min(search_idx, n - 1))
    start = max(0, search_idx - window)
    end = min(n - 1, search_idx + window)
    segment = signal[start:end + 1]
    if len(segment) < 2:
        return max(0, min(search_idx, n - 1))

    crossings = np.where((segment[:-1] <= 0) & (segment[1:] > 0))[0]
    if len(crossings) > 0:
        closest = crossings[np.argmin(np.abs(crossings - (search_idx - start)))]
        return int(start + closest)
    return max(0, min(search_idx, n - 1))


def trim_dead_silence(
    data: np.ndarray,
    sr: int,
    *,
    threshold_db: float = -50.0,
    pad_ms: float = 20.0,
    fade_ms: float = 8.0,
) -> np.ndarray:
    """Strip leading and trailing dead silence while preserving musical reverb decay down to threshold_db."""
    if data.size == 0:
        return data
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    mono = np.max(np.abs(arr), axis=1)
    thresh = float(10.0 ** (threshold_db / 20.0))
    active = np.flatnonzero(mono >= thresh)
    if len(active) == 0:
        return arr

    pad = int(sr * (pad_ms / 1000.0))
    start = max(0, int(active[0]) - pad)
    end = min(len(arr), int(active[-1]) + 1 + pad)
    trimmed = arr[start:end].copy()

    fade_n = min(int(sr * (fade_ms / 1000.0)), len(trimmed) // 8)
    if fade_n >= 4:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)[:, None]
        trimmed[:fade_n] *= ramp
        trimmed[-fade_n:] *= ramp[::-1]
    return trimmed


def analyze_audio_quality(audio_path: Path | str, *, silence_threshold_db: float = -50.0) -> dict[str, Any]:
    """Measure real objective acoustic & loop-readiness metrics from an audio file."""
    p = Path(audio_path)
    data, sr = sf.read(str(p), dtype="float32", always_2d=True)
    n, ch = data.shape
    dur = round(n / float(sr), 4) if sr > 0 else 0.0
    if n == 0:
        return {
            "duration_s": 0.0,
            "sample_rate": int(sr),
            "channels": int(ch),
            "peak_dbfs": -120.0,
            "rms_dbfs": -120.0,
            "crest_factor_db": 0.0,
            "dc_offset": 0.0,
            "clipped_samples": 0,
            "leading_silence_ms": 0.0,
            "trailing_silence_ms": 0.0,
            "loop_seam_jump": 0.0,
            "loop_rms_delta_db": 0.0,
            "spectral_centroid_hz": 0.0,
            "warnings": ["Audio file is empty (0 samples)"],
            "passed": False,
        }

    mono = np.mean(data, axis=1)
    abs_all = np.abs(data)
    peak = float(np.max(abs_all))
    rms = float(np.sqrt(np.mean(mono ** 2)))
    peak_db = round(20.0 * math.log10(max(peak, 1e-6)), 2)
    rms_db = round(20.0 * math.log10(max(rms, 1e-6)), 2)
    crest_db = round(peak_db - rms_db, 2)
    dc_offset = round(float(np.mean(mono)), 5)
    clipped = int(np.sum(abs_all >= 0.999))

    thresh = float(10.0 ** (silence_threshold_db / 20.0))
    abs_mono = np.abs(mono)
    nz = np.flatnonzero(abs_mono >= thresh)
    if len(nz) > 0:
        lead_ms = round(float(nz[0]) / sr * 1000.0, 1)
        trail_ms = round(float(n - 1 - int(nz[-1])) / sr * 1000.0, 1)
    else:
        lead_ms = round(dur * 1000.0, 1)
        trail_ms = round(dur * 1000.0, 1)

    # Loop boundary continuity: raw sample jump, slope-corrected discontinuity, and 50ms RMS delta
    seam_jump = round(float(np.max(np.abs(data[-1] - data[0]))), 5)
    if n >= 4:
        pred_0 = 2.0 * data[-1] - data[-2]
        seam_error = round(float(np.max(np.abs(data[0] - pred_0))), 5)
    else:
        seam_error = seam_jump
    win = min(n // 2, max(1, int(sr * 0.05)))
    head_rms = float(np.sqrt(np.mean(mono[:win] ** 2)))
    tail_rms = float(np.sqrt(np.mean(mono[-win:] ** 2)))
    head_db = 20.0 * math.log10(max(head_rms, 1e-6))
    tail_db = 20.0 * math.log10(max(tail_rms, 1e-6))
    loop_rms_delta_db = round(abs(head_db - tail_db), 2)

    # Spectral centroid (first 12s)
    seg = mono[:min(n, sr * 12)]
    mag = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(len(seg), 1.0 / sr)
    centroid = round(float(np.sum(freqs * mag) / max(float(np.sum(mag)), 1e-9)), 1)

    warnings: list[str] = []
    if clipped > 0:
        warnings.append(f"Digital clipping detected on {clipped} samples")
    if peak_db < -40.0:
        warnings.append(f"Near-silent peak level ({peak_db:.1f} dBFS)")
    if abs(dc_offset) > 0.02:
        warnings.append(f"Significant DC offset ({dc_offset:+.4f})")
    if trail_ms > 500.0:
        warnings.append(f"Excess trailing silence ({trail_ms:.0f} ms)")
    if seam_error > 0.05:
        warnings.append(f"High loop boundary discontinuity ({seam_error:.4f}) — risk of click/pop")

    return {
        "duration_s": dur,
        "sample_rate": int(sr),
        "channels": int(ch),
        "peak_dbfs": peak_db,
        "rms_dbfs": rms_db,
        "crest_factor_db": crest_db,
        "dc_offset": dc_offset,
        "clipped_samples": clipped,
        "leading_silence_ms": lead_ms,
        "trailing_silence_ms": trail_ms,
        "loop_seam_jump": seam_jump,
        "loop_seam_error": seam_error,
        "loop_rms_delta_db": loop_rms_delta_db,
        "spectral_centroid_hz": centroid,
        "warnings": warnings,
        "passed": len(warnings) == 0,
    }


def create_seamless_loop(
    audio_path: Path | str,
    out_path: Path | str,
    crossfade_sec: float = 1.50,
    *,
    bpm: float | None = None,
    trim_silence: bool = True,
    silence_threshold_db: float = -48.0,
) -> Path:
    """Create a seamless infinite loop by trimming dead silence, snapping optionally to beat multiples,
    aligning zero-crossings, and equal-power crossfading the tail into the head.
    """
    in_p = Path(audio_path)
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    data, sr = sf.read(str(in_p), dtype="float32", always_2d=True)
    if trim_silence and len(data) > int(sr * 1.0):
        data = trim_dead_silence(data, sr, threshold_db=silence_threshold_db, pad_ms=20.0, fade_ms=0.0)

    num_samples = len(data)
    if num_samples < 128:
        sf.write(str(out_p), data, sr)
        return out_p

    # Remove tiny DC offset before splicing
    data = data - np.mean(data, axis=0, keepdims=True)

    fade_len = int(max(0.05, crossfade_sec) * sr)
    if num_samples < fade_len * 2.5:
        fade_len = max(int(num_samples * 0.20), 64)

    # Optional beat-grid snap: align resulting loop length to nearest integer multiple of 4-beat bars (or 2-beat half-bars)
    if bpm and bpm >= 40.0:
        beat_samples = (60.0 / float(bpm)) * sr
        bar_samples = beat_samples * 4.0
        raw_loop_len = num_samples - fade_len
        if raw_loop_len >= bar_samples * 2.0:
            bars = max(1, int(round(raw_loop_len / bar_samples)))
            target_len = int(round(bars * bar_samples))
            candidate_fade = num_samples - target_len
            if int(sr * 0.35) <= candidate_fade <= int(num_samples * 0.35):
                fade_len = candidate_fade

    mono_ref = np.mean(data, axis=1)
    # Align the splice boundary at both the end of head_block and start of body_block / end of tail_block
    head_cut = _find_zero_crossing(mono_ref, fade_len)
    tail_cut = _find_zero_crossing(mono_ref, num_samples - head_cut)

    actual_fade = min(head_cut, num_samples - tail_cut)
    if actual_fade < 32 or actual_fade >= num_samples // 2:
        actual_fade = fade_len

    # Equal-power constant-power sin/cos crossfade (sin^2 + cos^2 == 1.0)
    t = np.linspace(0.0, 1.0, actual_fade, dtype=np.float32)[:, None]
    fade_in = np.sin(t * (np.pi / 2.0))
    fade_out = np.cos(t * (np.pi / 2.0))

    tail_block = data[-actual_fade:]
    head_block = data[:actual_fade]
    body_block = data[actual_fade:-actual_fade]

    blended_seam = (tail_block * fade_out) + (head_block * fade_in)
    loop_data = np.vstack([blended_seam, body_block])

    # Safety soft-clip headroom guard at -0.3 dBFS
    pk = float(np.max(np.abs(loop_data)))
    if pk > 0.966:
        loop_data = loop_data * (0.966 / pk)

    sf.write(str(out_p), loop_data.astype(np.float32), sr, subtype="PCM_16")
    return out_p


def isolate_score_stems(
    audio_path: Path | str,
    out_dir: Path | str,
) -> dict[str, Path]:
    """Split a musical score into 3 operational crossover layers:

    1. Bass (< 250 Hz): Sub fundamentals & low root movement
    2. Body (250 Hz - 2500 Hz): Harmonic core, percussion body & mids
    3. Air (> 2500 Hz): Shimmer, tops, and melody presence
    """
    in_p = Path(audio_path)
    out_d = Path(out_dir)
    out_d.mkdir(parents=True, exist_ok=True)

    data, sr = sf.read(str(in_p), dtype="float32", always_2d=True)
    nyq = sr / 2.0

    sos_low = butter(2, 250.0 / nyq, btype="low", output="sos")
    bass = sosfilt(sos_low, data, axis=0)
    rest = data - bass

    sos_high = butter(2, 2500.0 / nyq, btype="high", output="sos")
    air = sosfilt(sos_high, rest, axis=0)
    body = rest - air

    bass_p = out_d / f"{in_p.stem}_bass.wav"
    body_p = out_d / f"{in_p.stem}_body.wav"
    air_p = out_d / f"{in_p.stem}_air.wav"

    sf.write(str(bass_p), bass.astype(np.float32), sr)
    sf.write(str(body_p), body.astype(np.float32), sr)
    sf.write(str(air_p), air.astype(np.float32), sr)

    return {
        "bass": bass_p,
        "body": body_p,
        "air": air_p,
    }
