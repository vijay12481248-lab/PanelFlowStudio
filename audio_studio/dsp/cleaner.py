"""Deterministic cleanup: silence trim, DC-offset removal, de-click, micro-fades (NumPy/SciPy)."""
from __future__ import annotations

import numpy as np
from scipy import signal


def remove_dc(x: np.ndarray) -> np.ndarray:
    return x - np.mean(x, axis=0, keepdims=True)


def _active_mask(x: np.ndarray, threshold_db: float = -50.0) -> np.ndarray:
    peak = np.max(np.abs(x)) if x.size else 0.0
    if peak <= 0:
        return np.zeros(x.shape[0], dtype=bool)
    thr = peak * (10 ** (threshold_db / 20.0))
    return np.any(np.abs(x) >= thr, axis=1)


def trim_silence(x: np.ndarray, sr: int, threshold_db: float = -50.0,
                 pad_ms: float = 2.0, leading_only: bool = False) -> np.ndarray:
    """Trim leading (and trailing unless leading_only) silence below threshold; keep pad_ms context."""
    mask = _active_mask(x, threshold_db)
    if not mask.any():
        return x[:0] if x.ndim else x
    pad = int(sr * pad_ms / 1000.0)
    first = max(0, int(np.argmax(mask)) - pad)
    if leading_only:
        return x[first:]
    last = min(x.shape[0], int(len(mask) - np.argmax(mask[::-1])) + pad)
    return x[first:last]


def lead_silence_ms(x: np.ndarray, sr: int, threshold_db: float = -50.0) -> float:
    mask = _active_mask(x, threshold_db)
    if not mask.any():
        return float(x.shape[0] / sr * 1000.0)
    return float(np.argmax(mask) / sr * 1000.0)


def fade(x: np.ndarray, sr: int, fade_in_ms: float = 5.0, fade_out_ms: float = 5.0) -> np.ndarray:
    y = np.array(x, dtype=np.float64, copy=True)
    n = y.shape[0]
    for ms, at_start in ((fade_in_ms, True), (fade_out_ms, False)):
        samples = int(sr * ms / 1000.0)
        if samples <= 0 or n == 0:
            continue
        samples = min(samples, n)
        ramp = np.linspace(0.0, 1.0, samples, endpoint=False)
        if at_start:
            y[:samples] *= ramp[:, None]
        else:
            y[-samples:] *= ramp[::-1][:, None]
    return y


def de_click(x: np.ndarray, sr: int, threshold_db: float = 20.0) -> np.ndarray:
    """Repair isolated click transients: samples deviating strongly from a median-filtered version are interpolated."""
    if x.shape[0] < 5:
        return x
    y = np.array(x, dtype=np.float64, copy=True)
    med = signal.medfilt(y, kernel_size=(5, 1))
    resid = np.abs(y - med)
    scale = np.median(resid) * 10 ** (threshold_db / 20.0) + 1e-9
    bad = resid > max(scale, 0.05)
    if bad.any():
        idx = np.arange(y.shape[0])
        for ch in range(y.shape[1]):
            b = bad[:, ch]
            if b.any() and (~b).any():
                y[b, ch] = np.interp(idx[b], idx[~b], y[~b, ch])
    return y
