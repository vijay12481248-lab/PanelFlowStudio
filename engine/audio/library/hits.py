"""Where a sound strikes: the moment it first reaches half of its loudest level. Used to put a hit on a frame and to swap a sound without moving the hit."""
from __future__ import annotations

import numpy as np


def hit_time(x: np.ndarray, sr: int = 48000) -> float:
    """Seconds from the start of x (n, channels). A silent piece gives 0."""
    w = max(1, int(sr * 0.002))
    n = len(x) // w
    if n < 1:
        return 0.0
    env = np.sqrt((x[: n * w].reshape(n, -1) ** 2).mean(axis=1))
    return float(np.argmax(env >= 0.5 * env.max()) * w / sr) if env.max() > 1e-5 else 0.0
