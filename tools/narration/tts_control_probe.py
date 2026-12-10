"""Probe whether the speech engine actually obeys the direction it is given.

It synthesises one sentence through the narration adapter at two paces and through the
studio batch path at two emotions, then prints the duration and pitch of each take. The
paces 0.80 and 1.20 should differ in duration by roughly 50 %; if they do not, the pace
never reached the model. Pitch must stay put while the pace moves (pitch-preserving
stretch), so a large pitch swing is a bug, not expressiveness.

Uses the installed model and the GPU. Read-only: writes only temp WAVs.

Usage:
    python tools/narration/tts_control_probe.py
"""
from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

import numpy as np

TEXT = "But when he saw his friend lying there, his entire world fell silent."
SR = 24000


def f0_stats(x: np.ndarray, sr: int = SR) -> tuple[float, float]:
    frame, hop = int(0.04 * sr), int(0.02 * sr)
    lo, hi = int(sr / 400), int(sr / 70)
    out: list[float] = []
    for i in range(0, max(0, len(x) - frame), hop):
        f = x[i:i + frame].astype(np.float64)
        if np.sqrt((f ** 2).mean()) < 0.01:
            continue
        f = f - f.mean()
        ac = np.correlate(f, f, "full")[frame - 1:]
        window = ac[lo:hi]
        if ac[0] <= 0 or window.size == 0:
            continue
        peak = int(np.argmax(window)) + lo
        if ac[peak] / ac[0] > 0.35:
            out.append(sr / peak)
    a = np.array(out)
    return (float(np.median(a)), float(a.std())) if a.size else (0.0, 0.0)


def main() -> int:
    from engine.narration.runtime.audio import Qwen3Tts

    results: dict[str, tuple[float, float, float]] = {}
    tts = Qwen3Tts()
    print("== narration adapter: pace 0.80 vs 1.20 (the same sentence) ==", flush=True)
    for rate in (0.80, 1.20):
        audio = tts.synth(TEXT, voice="narrator", rate=rate)
        dur = len(audio) / SR
        med, sd = f0_stats(audio)
        results[f"pace_{rate}"] = (dur, med, sd)
        print(f"pace {rate}: {dur:.2f}s  F0 median {med:.1f} Hz  sd {sd:.1f}", flush=True)

    print("\n== studio batch path: same text, same voice, two emotions ==", flush=True)
    try:
        from engine.audio.synthesis import local_synthesizer

        root = Path(tempfile.mkdtemp(prefix="pf_probe_"))
        directory = root / "ws" / "audio" / "dialogue"
        directory.mkdir(parents=True, exist_ok=True)
        import soundfile as sf

        for emo in ("grief", "angry"):
            wav = local_synthesizer.synthesize(
                directory=directory, text=TEXT, voice="narrator", emotion=emo,
                intensity=0.9, pace=1.0, provider_id="qwen3_tts",
                text_revision=int(hashlib.md5(emo.encode()).hexdigest()[:4], 16), force=True,
            )
            x, sr = sf.read(str(wav), dtype="float32")
            if x.ndim > 1:
                x = x.mean(axis=1)
            med, sd = f0_stats(x, sr)
            results[f"emo_{emo}"] = (len(x) / sr, med, sd)
            print(f"emotion {emo:6}: {len(x) / sr:.2f}s  F0 median {med:.1f} Hz  sd {sd:.1f}", flush=True)
    except Exception as exc:  # the studio path is optional for this probe
        print(f"studio path not probed: {exc}")

    print("\n== verdict ==")
    slow = results.get("pace_0.8")
    fast = results.get("pace_1.2")
    if slow and fast:
        ratio = slow[0] / fast[0]
        verdict = "PASS" if ratio >= 1.35 else "FAIL"
        print(f"pace separation {ratio:.2f}x (want >= 1.35x for 0.80 vs 1.20) -> {verdict}")
        pitch_drift = abs(slow[1] - fast[1]) / max(1.0, (slow[1] + fast[1]) / 2)
        print(f"pitch drift while pacing {pitch_drift:.1%} (want < 10%: the stretch is pitch-preserving)")
    ds = [v[0] for v in results.values()]
    print(f"all durations {min(ds):.2f}-{max(ds):.2f}s across {len(results)} settings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
