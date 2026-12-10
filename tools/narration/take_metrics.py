"""Measure a narration run's takes: duration, pitch and loudness per line, and the chapter spread.

This is the baseline instrument for the narration work. It reads one run directory
(`<workspace>/narration/<run_id>/`) and reports, per take, the median fundamental
frequency (F0) and the loudness, then the spread across the whole chapter. A flat
chapter shows a narrow F0 range and a narrow loudness range no matter what the
performance plan asked for; a directed chapter shows both widening with the beats.

Usage:
    python tools/narration/take_metrics.py <run_dir> [--json]

Exit status is 0 even on a flat chapter: this reports, it does not gate.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

import numpy as np


def f0_track(x: np.ndarray, sr: int) -> np.ndarray:
    """Autocorrelation F0 per 40 ms frame; frames quieter than -40 dBFS are skipped."""
    frame, hop = int(0.04 * sr), int(0.02 * sr)
    lo, hi = int(sr / 400), int(sr / 70)  # search 70-400 Hz
    out: list[float] = []
    for i in range(0, max(0, len(x) - frame), hop):
        f = x[i:i + frame].astype(np.float64)
        if np.sqrt((f ** 2).mean()) < 0.01:
            continue
        f = f - f.mean()
        ac = np.correlate(f, f, "full")[frame - 1:]
        if ac[0] <= 0:
            continue
        window = ac[lo:hi]
        if window.size == 0:
            continue
        peak = int(np.argmax(window)) + lo
        if ac[peak] / ac[0] > 0.30:  # voiced frame only
            out.append(sr / peak)
    return np.array(out, dtype=np.float64)


def measure(run_dir: Path) -> list[dict]:
    import soundfile as sf

    takes = json.loads((run_dir / "takes.json").read_text(encoding="utf-8"))
    marks: dict[str, dict] = {}
    try:
        plan = json.loads((run_dir / "performance.json").read_text(encoding="utf-8"))
        marks = {m["line_id"]: m for m in plan.get("lines", [])}
    except (OSError, ValueError, KeyError):
        pass

    rows: list[dict] = []
    for take in takes:
        path = Path(take["audio_path"])
        if not path.exists():
            continue
        audio, sr = sf.read(str(path), dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        f0 = f0_track(audio, sr)
        if f0.size < 5:
            continue
        rms = float(np.sqrt((audio ** 2).mean()))
        mark = marks.get(take["line_id"], {})
        rows.append({
            "line": take["line_id"],
            "emotion": mark.get("emotion", "?"),
            "energy": mark.get("energy", "?"),
            "directed_rate": mark.get("rate"),
            "duration": round(len(audio) / sr, 2),
            "f0_median": round(float(np.median(f0)), 1),
            "f0_iqr": round(float(np.percentile(f0, 75) - np.percentile(f0, 25)), 1),
            "f0_sd": round(float(f0.std()), 1),
            "dbfs": round(float(20 * np.log10(max(rms, 1e-9))), 1),
            "voice_profile": take.get("voice_profile_id", ""),
            "provider": take.get("provider", ""),
            "wer": round(float(take.get("wer", 0.0)), 3),
        })
    return rows


def summary(rows: list[dict]) -> dict:
    if not rows:
        return {"takes": 0}
    f0 = [r["f0_median"] for r in rows]
    db = [r["dbfs"] for r in rows]
    by_emotion: dict[str, list[float]] = {}
    for r in rows:
        by_emotion.setdefault(r["emotion"], []).append(r["f0_median"])
    return {
        "takes": len(rows),
        "voices": sorted({r["voice_profile"] for r in rows}),
        "providers": sorted({r["provider"] for r in rows}),
        "f0_median_mean": round(statistics.mean(f0), 1),
        "f0_median_sd": round(statistics.pstdev(f0), 1),
        "f0_median_range": [round(min(f0), 1), round(max(f0), 1)],
        "loudness_range_db": [round(min(db), 1), round(max(db), 1)],
        "loudness_spread_db": round(max(db) - min(db), 1),
        "mean_wer": round(statistics.mean(r["wer"] for r in rows), 3),
        "emotion_f0": {k: round(statistics.mean(v), 1) for k, v in sorted(by_emotion.items())},
    }


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    run_dir = Path(argv[0])
    if not (run_dir / "takes.json").exists():
        print(f"no takes.json in {run_dir}")
        return 1
    rows = measure(run_dir)
    if "--json" in argv:
        print(json.dumps({"takes": rows, "summary": summary(rows)}, indent=2))
        return 0
    print(f"{'line':6} {'emotion':20} {'energy':6} {'rate':>5} {'dur':>6} {'f0':>7} {'f0sd':>6} {'dB':>6}")
    for r in rows:
        print(f"{r['line']:6} {r['emotion'][:20]:20} {r['energy']:6} "
              f"{(r['directed_rate'] or 0):5.2f} {r['duration']:6.2f} {r['f0_median']:7.1f} "
              f"{r['f0_sd']:6.1f} {r['dbfs']:6.1f}")
    s = summary(rows)
    print()
    print(f"takes {s['takes']} | voices {', '.join(s['voices']) or '-'} | providers {', '.join(s['providers']) or '-'}")
    print(f"median F0 {s['f0_median_mean']} Hz (sd {s['f0_median_sd']}, range {s['f0_median_range'][0]}-{s['f0_median_range'][1]})")
    print(f"loudness spread {s['loudness_spread_db']} dB | mean WER {s['mean_wer']}")
    print("emotion F0: " + ", ".join(f"{k} {v}" for k, v in s["emotion_f0"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
