"""Deterministic acoustic QC metrics (spec §6C): lead silence, clipping, LUFS, LRA, true peak, loop seam, spectrum."""
from __future__ import annotations

import numpy as np
from scipy import signal

from ..dsp.cleaner import lead_silence_ms
from ..dsp.looper import loop_seam_db
from ..dsp.master import integrated_lufs, loudness_range, true_peak_dbtp


def spectral_stats(x: np.ndarray, sr: int) -> dict:
    mono = np.mean(x, axis=1) if x.ndim > 1 else x
    if mono.size == 0 or not np.any(np.abs(mono) > 0):
        return {"spectral_centroid_hz": None, "spectral_rolloff_hz": None, "zero_crossing_rate": None}
    freqs, psd = signal.welch(mono, fs=sr, nperseg=min(4096, len(mono)))
    total = psd.sum()
    if total <= 0:
        return {"spectral_centroid_hz": None, "spectral_rolloff_hz": None, "zero_crossing_rate": None}
    centroid = float(np.sum(freqs * psd) / total)
    cumsum = np.cumsum(psd) / total
    rolloff = float(freqs[np.searchsorted(cumsum, 0.85)]) if len(freqs) else None
    zcr = float(np.mean(np.abs(np.diff(np.sign(mono))) > 0) / 2.0)
    return {"spectral_centroid_hz": centroid, "spectral_rolloff_hz": rolloff, "zero_crossing_rate": zcr}


def acoustic_metrics(x: np.ndarray, sr: int) -> dict:
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    clipped = float(np.mean(np.abs(x) >= 0.999)) if x.size else 0.0
    return {
        "lead_silence_ms": lead_silence_ms(x, sr),
        "clipping_fraction": clipped,
        "peak_dbfs": float(20 * np.log10(peak + 1e-12)),
        "true_peak_dbtp": true_peak_dbtp(x),
        "integrated_lufs": integrated_lufs(x, sr),
        "lra_lu": loudness_range(x, sr),
        "loop_seam_db": loop_seam_db(x),
        "duration_sec": float(x.shape[0] / sr) if x.size else 0.0,
        "rms_dbfs": float(20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-12)) if x.size else -120.0,
        **spectral_stats(x, sr),
    }
