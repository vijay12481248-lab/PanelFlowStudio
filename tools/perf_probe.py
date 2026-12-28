"""Performance probe for the Gatekeeper batch pipeline (read-only).

Parses existing batch logs (UTF-16 Tee-Object logs handled) for per-stage
timings, inventories final videos (ffprobe durations) and workspace disk use.
No GPU/CPU load beyond ffprobe headers. Usage:
  perf_probe.py [--logs manhua_reviews/gatekeeper_batch_ch3-20.log manhua_reviews/gatekeeper_rerun.log]
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_log(p: Path) -> str:
    raw = p.read_bytes()
    return raw.decode("utf-16", errors="ignore") if raw[:400].count(b"\x00") > 10 else raw.decode("utf-8", errors="ignore")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--logs", nargs="*", default=["manhua_reviews/gatekeeper_batch_ch3-20.log",
                                                  "manhua_reviews/gatekeeper_rerun.log",
                                                  "manhua_reviews/gatekeeper_rerun2.log"])
    args = ap.parse_args()
    per_stage = collections.defaultdict(list)
    per_chapter_log = {}
    subseg_files = 0
    for lp in args.logs:
        p = ROOT / lp
        if not p.exists():
            continue
        per_ch = collections.defaultdict(float)
        for line in read_log(p).splitlines():
            m = re.search(r"ch(\d+) \[(\w+)\] ok ([\d.]+)s", line)
            if m:
                per_stage[m.group(2)].append(float(m.group(3)))
                per_ch[int(m.group(1))] += float(m.group(3))
            m2 = re.search(r"rendered s\d+ ref subsegs (\d+)", line)
            if m2:
                subseg_files += int(m2.group(1))
        per_chapter_log[lp] = {f"ch{k}": round(v) for k, v in sorted(per_ch.items())}
    print("=== per-stage seconds across logs (executed stages only, sec>0) ===")
    for st in sorted(per_stage):
        v = per_stage[st]
        print(f"  {st:10s} n={len(v):3d} avg={sum(v)/len(v):7.1f}s min={min(v):.0f}s max={max(v):.0f}s total={sum(v):.0f}s")
    print("\n=== per-chapter stage-sum seconds (per log) ===")
    for lp, d in per_chapter_log.items():
        print(f"  {lp}: {d}")
    print(f"\nsubsegment render files (summed 'ref subsegs' counts): {subseg_files}")
    print("\n=== finals inventory ===")
    total_dur = 0.0
    for n in range(1, 21):
        cand = [ROOT / f"manhua_reviews/gatekeeper_ch{n}" / f"Gatekeeper_Ch{n}_Review.mp4"]
        if n == 1:
            cand.append(ROOT / "manhua_reviews/gatekeeper_ch1/Gatekeeper_of_the_Boundless_World_Chapter_1_Review_v5_Ref.mp4")
        for f in cand:
            if f.exists():
                r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size",
                                    "-of", "default=noprint_wrappers=1", str(f)], capture_output=True, text=True)
                kv = dict(l.split("=", 1) for l in r.stdout.strip().splitlines() if "=" in l)
                try:
                    dur = float(kv["duration"]); size = int(kv["size"])
                except Exception:
                    continue
                total_dur += dur
                print(f"  ch{n}: {dur/60:.2f} min, {size/1e6:.0f} MB")
                break
    print(f"  TOTAL finished footage: {total_dur/60:.2f} min")
    print("\n=== workspace disk use (manhua_reviews) ===")
    base = ROOT / "manhua_reviews"
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        total = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        print(f"  {d.name}: {total/1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
