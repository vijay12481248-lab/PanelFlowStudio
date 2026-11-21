"""Derive extra Qwen3-TTS voice references from the owner's existing ones (no downloads, no new model).

Each derived voice is an existing reference shifted by a few semitones with pitch AND formants moving together
(asetrate + atempo), which reads as a different-sized speaker to the voice-clone encoder. The transcript stays the
source's, so the clone keeps full (not x-vector-only) fidelity.

  .venv\\Scripts\\python.exe tools/reels/make_voices.py          # make missing voices, print median pitch of every voice
  .venv\\Scripts\\python.exe tools/reels/make_voices.py --check  # only print the pitch table

Output goes to %LOCALAPPDATA%\\PanelFlow Studio\\voice_references (outside the repo), as <name>.wav.
Nothing here proves a voice SOUNDS good: the pitch table only proves they differ; a person has to listen.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

VOICE_DIR = Path(os.environ["LOCALAPPDATA"]) / "PanelFlow Studio" / "voice_references"

# derived name -> (source file, semitones). Transcripts come from the source (see REF_TEXT below).
DERIVED = {
    "marcus_deep": ("marcus_male.wav", -5.0),
    "marcus_young": ("marcus_male.wav", +3.0),
    "marcus_boy": ("marcus_male.wav", +5.5),
    "aria_bright": ("aria_female.wav", +2.5),
    "aria_low": ("aria_female.wav", -2.5),
    "seraphina_low": ("seraphina_female.mp3", -2.5),
    "seraphina_main": ("seraphina_female.mp3", 0.0),  # same voice as the mp3, as the .wav make_reel looks for
}
ARIA = "The examination and testimony of the experts enabled the commission to conclude that five shots may have been fired."
MARCUS = "Some call me nature. Others call me Mother Nature."
SERA = "I sleep with the dagger. If you so much as move to touch me, I will save your manhood. You understand?"
# transcript of every voice usable by these reels (the runner only knows the original six file names)
REF_TEXT = {
    "marcus_male": MARCUS, "marcus_deep": MARCUS, "marcus_young": MARCUS, "marcus_boy": MARCUS,
    "aria_female": ARIA, "aria_bright": ARIA, "aria_low": ARIA,
    "seraphina_female": SERA, "seraphina_low": SERA, "seraphina_main": SERA,
}
SR = 24000


def derive(name: str, src: str, semitones: float) -> Path:
    out = VOICE_DIR / f"{name}.wav"
    if out.exists():
        return out
    f = 2 ** (semitones / 12)
    af = f"aresample={SR},asetrate={SR * f:.1f},aresample={SR},atempo={1 / f:.5f}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(VOICE_DIR / src), "-af", af, "-ac", "1", "-ar", str(SR), str(out)], check=True)
    return out


def median_f0(path: Path) -> float:
    """Median pitch (Hz) over voiced 40 ms frames, by autocorrelation. Crude but enough to tell voices apart."""
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "x.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", str(wav)], check=True)
        x, sr = sf.read(str(wav))
    n, hop = int(0.04 * sr), int(0.02 * sr)
    lo, hi = int(sr / 400), int(sr / 70)
    f0s = []
    for i in range(0, len(x) - n, hop):
        fr = x[i:i + n] - x[i:i + n].mean()
        if np.sqrt((fr ** 2).mean()) < 0.02:
            continue
        ac = np.correlate(fr, fr, "full")[n - 1:]
        if ac[0] <= 0:
            continue
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] / ac[0] > 0.5:
            f0s.append(sr / lag)
    return float(np.median(f0s)) if f0s else float("nan")


def main() -> None:
    if "--check" not in sys.argv:
        for name, (src, st) in DERIVED.items():
            derive(name, src, st)
    for p in sorted(VOICE_DIR.glob("*")):
        if p.suffix in (".wav", ".mp3") and "narrator" not in p.stem:
            print(f"{p.name:34s} median F0 {median_f0(p):6.1f} Hz")


if __name__ == "__main__":
    main()
