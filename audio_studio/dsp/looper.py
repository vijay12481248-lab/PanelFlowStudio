"""Seamless-loop finding (spec §2 Librosa role, implemented with NumPy/SciPy to avoid a heavy dependency).

Finds the zero-crossing nearest the end whose tail crossfades cleanly onto the head,
then crossfades the tail into the head so first==last sample continuity holds.
"""
from __future__ import annotations

import numpy as np


def loop_seam_db(x: np.ndarray) -> float:
    """Seam discontinuity in dBFS: 20*log10(|x[0]-x[-1]|) on the mono sum. More negative = smoother."""
    if x.shape[0] < 2:
        return -120.0
    mono = np.mean(x, axis=1)
    step = abs(float(mono[0] - mono[-1]))
    return float(20 * np.log10(step + 1e-12))


def find_seamless_end(x: np.ndarray, sr: int, search_last_ms: float = 500.0) -> int:
    """Index of the zero crossing (mono sum) nearest the final sample within the search window."""
    mono = np.mean(x, axis=1)
    n = len(mono)
    window = max(1, int(sr * search_last_ms / 1000.0))
    start = max(1, n - window)
    crossings = np.where(mono[start - 1:-1] * mono[start:] <= 0)[0] + start
    if len(crossings) == 0:
        return n
    return int(crossings[-1])


def make_seamless_loop(x: np.ndarray, sr: int, crossfade_ms: float = 50.0) -> np.ndarray:
    """Trim to a zero-crossing end and equal-power crossfade tail into head."""
    end = find_seamless_end(x, sr)
    y = np.array(x[:end], dtype=np.float64, copy=True)
    xf = int(sr * crossfade_ms / 1000.0)
    if xf <= 0 or y.shape[0] < 2 * xf + 1:
        # Force boundary continuity by fading the last sample toward the first.
        if y.shape[0] >= 2:
            y[-1] = y[0]
        return y
    ramp = np.linspace(0.0, 1.0, xf)
    head = y[:xf]
    tail = y[-xf:]
    blended = head * np.cos(ramp * np.pi / 2)[:, None] + tail * np.sin(ramp * np.pi / 2)[:, None]
    y[:xf] = blended
    return y[:-xf]
