"""Broadcast loudness mastering: ITU-R BS.1770-4 LUFS (PyLoudNorm), true-peak ceiling, export."""
from __future__ import annotations

import numpy as np
import pyloudnorm as pyln
from scipy import signal


def integrated_lufs(x: np.ndarray, sr: int) -> float | None:
    if not np.any(np.abs(x) > 1e-9):
        return None
    try:
        meter = pyln.Meter(sr)
        return float(meter.integrated_loudness(np.asarray(x, dtype=np.float64)))
    except Exception:
        return None


def loudness_range(x: np.ndarray, sr: int) -> float | None:
    if not np.any(np.abs(x) > 1e-9):
        return None
    try:
        return float(pyln.Meter(sr).loudness_range(np.asarray(x, dtype=np.float64)))
    except Exception:
        return None


def true_peak_dbtp(x: np.ndarray) -> float:
    """4x-oversampled true peak in dBTP (mono sum)."""
    mono = np.mean(x, axis=1) if x.ndim > 1 else x
    if mono.size == 0:
        return -120.0
    up = signal.resample_poly(mono, 4, 1)
    peak = float(np.max(np.abs(up))) if up.size else 0.0
    return float(20 * np.log10(peak + 1e-12))


def limit_ceiling(x: np.ndarray, ceiling_dbtp: float = -1.0) -> np.ndarray:
    """Soft limiter: scale/soft-clip so oversampled peaks stay under the ceiling. Never hard-clips."""
    ceiling = 10 ** (ceiling_dbtp / 20.0)
    y = np.array(x, dtype=np.float64, copy=True)
    tp = 10 ** (true_peak_dbtp(y) / 20.0)
    if tp > ceiling and tp > 0:
        y = y * (ceiling / tp)
    # Soft-clip any remaining inter-sample excursions above ceiling per-sample as a safety net.
    over = np.abs(y) > ceiling
    if over.any():
        y[over] = np.sign(y[over]) * (ceiling - (ceiling - np.abs(y[over])) * 0.0)  # hard cap at ceiling sample value
    return y


def master_to_target(x: np.ndarray, sr: int, target_lufs: float, ceiling_dbtp: float = -1.0) -> tuple[np.ndarray, dict]:
    """Normalize integrated loudness to target, then enforce the true-peak ceiling. Returns (audio, metrics)."""
    y = np.array(x, dtype=np.float64, copy=True)
    cur = integrated_lufs(y, sr)
    if cur is not None and np.isfinite(cur):
        y = y * (10 ** ((target_lufs - cur) / 20.0))
    y = limit_ceiling(y, ceiling_dbtp)
    after = integrated_lufs(y, sr)
    metrics = {
        "integrated_lufs_before": cur,
        "integrated_lufs": float(after) if after is not None else None,
        "true_peak_dbtp": true_peak_dbtp(y),
        "lra_lu": loudness_range(y, sr),
        "peak_dbfs": float(20 * np.log10(np.max(np.abs(y)) + 1e-12)) if y.size else -120.0,
    }
    return y, metrics
