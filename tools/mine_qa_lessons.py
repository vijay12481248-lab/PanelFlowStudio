"""Mine voice-QA diffs across Gatekeeper chapter reports into norm/prompt proposals.

Read-only over existing qa_report.json files (safe while a batch is running:
unreadable/mid-write reports are skipped). A pair is "already handled" when
voice_qa_agent.norm_words already canonicalises both sides to the same tokens;
the rest are actionable proposals for human approval before any norm edit.
Output: manhua_reviews/qa_lesson_proposals.json + printed top actionable pairs.
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIFF_RE = re.compile(r"(replace|insert|delete): exp'(.*?)' got'(.*?)'")


def load_vq():
    spec = importlib.util.spec_from_file_location("voice_qa", str(ROOT / "tools" / "voice_qa_agent.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT / "manhua_reviews")
    ap.add_argument("--out", type=Path, default=ROOT / "manhua_reviews" / "qa_lesson_proposals.json")
    args = ap.parse_args()
    vq = load_vq()
    pair_counts = collections.Counter()
    pair_chapters = collections.defaultdict(set)
    chapters_seen = 0
    for report_path in sorted(args.root.glob("gatekeeper_ch*/qa_report.json")):
        m = re.search(r"gatekeeper_ch(\d+)", str(report_path))
        ch = int(m.group(1)) if m else -1
        try:
            rep = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            continue  # mid-write by the running batch; skip this chapter
        chapters_seen += 1
        for line in rep.get("lines", []):
            for diff in line.get("diffs", []):
                dm = DIFF_RE.match(diff.strip())
                if not dm:
                    continue
                exp, got = dm.group(2), dm.group(3)
                if exp == got:
                    continue
                pair_counts[(exp, got)] += 1
                pair_chapters[(exp, got)].add(ch)
    proposals = []
    for (exp, got), count in pair_counts.most_common():
        handled = vq.norm_words(exp) == vq.norm_words(got)
        proposals.append({
            "exp": exp, "got": got, "count": count,
            "chapters": sorted(pair_chapters[(exp, got)]),
            "already_in_norm": handled,
            "suggestion": None if handled else f"map '{got}' -> '{exp}' in voice_qa norm_words (review before applying)",
        })
    args.out.write_text(json.dumps(proposals, indent=1, ensure_ascii=False), encoding="utf-8")
    actionable = [p for p in proposals if not p["already_in_norm"]]
    print(f"chapters scanned: {chapters_seen}; distinct diff pairs: {len(proposals)}; actionable (not in norm): {len(actionable)}")
    for p in actionable[:25]:
        print(f"  x{p['count']} ch{p['chapters']}: exp={p['exp']!r} got={p['got']!r}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
