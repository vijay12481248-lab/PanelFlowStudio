"""Record owner feedback for a Gatekeeper chapter (rating + note).

Entries append to manhua_reviews/gatekeeper_feedback.jsonl and are injected
into later chapters' script prompts via gatekeeper_batch._lessons_text()
(next batch launch; a running batch process is unaffected). --dry-run prints
the entry without writing (used for testing).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "manhua_reviews" / "gatekeeper_feedback.jsonl"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--rating", type=float, required=True, help="0-10")
    ap.add_argument("--note", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not (0 <= args.rating <= 10):
        ap.error("--rating must be between 0 and 10")
    entry = {"chapter": args.chapter, "rating": args.rating, "note": args.note,
             "ts": datetime.now().isoformat(timespec="seconds")}
    print(json.dumps(entry, ensure_ascii=False))
    if args.dry_run:
        print("(dry-run: not written)")
        return 0
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with STORE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"recorded -> {STORE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
