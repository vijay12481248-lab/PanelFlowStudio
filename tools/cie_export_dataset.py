"""Export a CIE training dataset from a PanelFlow project (approved panels only).

Usage:
    python tools/cie_export_dataset.py <project_id> <out_dir> [--all]

Then fine-tune the existing detector on the exported tiles:
    python scripts/panel_truth/train_detector.py <out_model_dir> 8 <out_dir>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine.comic_intelligence.training import export_coco, export_strip_tiles
from engine.database.models import ProjectRecord
from engine.database.session import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_id")
    parser.add_argument("out_dir")
    parser.add_argument("--all", action="store_true", help="include unapproved panels (not recommended)")
    args = parser.parse_args()
    out = Path(args.out_dir)
    with SessionLocal() as db:
        project = db.get(ProjectRecord, args.project_id)
        if project is None:
            raise SystemExit(f"project {args.project_id} not found")
        approved_only = not args.all
        coco = export_coco(db, project, out / "annotations.json", approved_only=approved_only)
        tiles = export_strip_tiles(db, project, out / "tiles", approved_only=approved_only)
    print(json.dumps({"coco": coco, "tiles": tiles}, indent=2))


if __name__ == "__main__":
    main()
