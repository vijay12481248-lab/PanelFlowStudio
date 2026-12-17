import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture()
def sr() -> int:
    return 48000


@pytest.fixture()
def tone(sr) -> np.ndarray:
    """0.5s 440Hz sine, stereo, -20 dBFS-ish, with 100ms lead silence (stereo float64)."""
    t = np.arange(int(0.6 * sr)) / sr
    mono = 0.1 * np.sin(2 * np.pi * 440 * t)
    lead = int(0.1 * sr)
    mono[:lead] = 0.0
    return np.column_stack([mono, mono])


@pytest.fixture()
def tmp_wav(tmp_path, tone, sr):
    import soundfile as sf
    path = tmp_path / "tone.wav"
    sf.write(str(path), tone.astype("float32"), sr)
    return str(path), tone, sr
