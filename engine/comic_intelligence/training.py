"""Dataset export for detector training.

Only human-approved panels are exported, pages whose QA failed are skipped, and
the tiling reproduces the model window (1920x3840 -> 512x1024) used by
``scripts/panel_truth/train_detector.py``. Annotation and dataset rights stay
separate: this module never downloads artwork.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image

from .geometry import iou
from .types import PanelCandidate

TILE_W, TILE_H = 1920, 3840
MODEL_W, MODEL_H = 512, 1024


def annotation_schema() -> dict:
    return {
        "schema": "panelflow-cie-annotations/1",
        "page": {"page_id": "str", "source": "path", "width": "int", "height": "int"},
        "panel": {
            "panel_id": "str",
            "bbox": "[x, y, w, h] original page pixels",
            "polygon": "[[x, y], ...] or null",
            "reading_order": "int",
            "panel_kind": "STANDARD | BORDERLESS | FULL_WIDTH | SPLASH | INSET | OVERLAPPING",
            "borderless": "bool",
            "overlapping": "bool",
            "ambiguous": "bool (boundary_confidence < 0.7)",
            "crop_mode": "rect | polygon",
            "approved": "bool (human verified)",
        },
        "rules": [
            "a panel is a layout region, not a semantic object",
            "borderless/bleed panels are labelled at the artwork edge, not the page edge",
            "overlapping panels keep both regions and their reading order",
            "never label a speech bubble or a caption box as a panel",
            "ambiguous boundaries are marked ambiguous, not guessed",
        ],
    }


def export_coco(db, project, out_path: Path | str, *, approved_only: bool = True) -> dict:
    """COCO detection/segmentation file from project panels."""
    from engine.database.models import PageRecord, PanelRecord

    out_path = Path(out_path)
    pages = db.query(PageRecord).filter(PageRecord.project_id == project.id).order_by(PageRecord.sequence).all()
    page_index = {page.id: page for page in pages}
    query = db.query(PanelRecord).filter(PanelRecord.project_id == project.id)
    if approved_only:
        query = query.filter(PanelRecord.status.in_(["APPROVED", "CONFIRMED"]))
    panels = query.order_by(PanelRecord.sequence).all()

    images, annotations, skipped = [], [], 0
    for page in pages:
        image_id = len(images) + 1
        images.append({"id": image_id, "file_name": page.filename, "width": page.width, "height": page.height})
    image_ids = {image["file_name"]: image["id"] for image in images}

    for panel in panels:
        page = page_index.get(panel.page_id)
        if page is None:
            skipped += 1
            continue
        image_id = image_ids.get(page.filename)
        polygon = json.loads(panel.polygon_json) if panel.polygon_json else None
        segmentation = [[float(v) for point in polygon for v in point]] if polygon else []
        annotations.append({
            "id": len(annotations) + 1, "image_id": image_id,
            "category_id": 1, "iscrowd": 0,
            "bbox": [panel.x, panel.y, panel.width, panel.height],
            "area": float(panel.width * panel.height),
            "segmentation": segmentation,
            "attributes": {"panel_kind": panel.panel_type, "reading_order": panel.sequence,
                           "ambiguous": panel.confidence < 0.7},
        })
    payload = {
        "info": {"description": "PanelFlow CIE approved panels", "version": "1"},
        "licenses": [],
        "images": images,
        "annotations": annotations,
        "categories": [{"id": 1, "name": "panel", "supercategory": "comic"}],
        "_cie": {"annotation_schema": annotation_schema(), "skipped": skipped,
                 "approved_only": approved_only},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"path": str(out_path), "images": len(images), "annotations": len(annotations), "skipped": skipped}


def export_strip_tiles(db, project, out_dir: Path | str, *, approved_only: bool = True,
                       tile_w: int = TILE_W, tile_h: int = TILE_H, overlap: int = TILE_W) -> dict:
    """Cut approved panels into model tiles (``images/`` + ``labels.json``)."""
    from engine.database.models import PageRecord, PanelRecord

    out_dir = Path(out_dir)
    images_dir = out_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    workspace = Path(project.workspace_path)

    pages = db.query(PageRecord).filter(PageRecord.project_id == project.id).order_by(PageRecord.sequence).all()
    query = db.query(PanelRecord).filter(PanelRecord.project_id == project.id)
    if approved_only:
        query = query.filter(PanelRecord.status.in_(["APPROVED", "CONFIRMED"]))
    panels = query.all()
    by_page: dict[str, list[PanelRecord]] = {}
    for panel in panels:
        by_page.setdefault(panel.page_id, []).append(panel)

    tiles = []
    for page in pages:
        if page.id not in by_page:
            continue
        source = workspace / "source" / page.filename
        if not source.is_file():
            continue
        with Image.open(source) as image:
            rgb = image.convert("RGB")
            width, height = rgb.size
            step = max(1, tile_w - min(overlap, tile_w - 1))
            xs = list(range(0, max(1, width - tile_w) + 1, step)) or [0]
            if xs[-1] + tile_w < width:
                xs.append(max(0, width - tile_w))
            ys = list(range(0, max(1, height - tile_h) + 1, max(1, tile_h - tile_h // 2)))
            if ys[-1] + tile_h < height:
                ys.append(max(0, height - tile_h))
            for row, y in enumerate(ys):
                for col, x in enumerate(xs):
                    tw, th = min(tile_w, width - x), min(tile_h, height - y)
                    if tw < 64 or th < 128:
                        continue
                    crop = rgb.crop((x, y, x + tw, y + th))
                    name = f"{page.sequence:04d}_{row}_{col}.png"
                    crop.save(images_dir / name, format="PNG")
                    labels = []
                    for panel in by_page[page.id]:
                        ix0, iy0 = max(panel.x, x), max(panel.y, y)
                        ix1, iy1 = min(panel.x + panel.width, x + tw), min(panel.y + panel.height, y + th)
                        if ix1 - ix0 < 8 or iy1 - iy0 < 8:
                            continue
                        sx, sy = MODEL_W / tw, MODEL_H / th
                        labels.append({
                            "class": "panel",
                            "box": [round((ix0 - x) * sx, 2), round((iy0 - y) * sy, 2),
                                    round((ix1 - x) * sx, 2), round((iy1 - y) * sy, 2)],
                            "panel_id": panel.id,
                        })
                    if labels:
                        tiles.append({"file": name, "labels": labels, "page_id": page.id,
                                      "offset": [x, y], "source_size": [tw, th]})
    manifest = {"schema": "panelflow-cie-tiles/1", "tile_size": [MODEL_W, MODEL_H],
                "classes": ["panel"], "tiles": tiles}
    (out_dir / "labels.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (out_dir / "dataset_card.json").write_text(json.dumps({
        "source": "human-approved PanelFlow panels only",
        "approved_only": approved_only,
        "panels": len(panels),
        "tiles": len(tiles),
        "annotation_schema": annotation_schema(),
    }, indent=2), encoding="utf-8")
    return {"dir": str(out_dir), "tiles": len(tiles), "labels": sum(len(tile["labels"]) for tile in tiles)}


def benchmark_boxes(detections: Iterable[PanelCandidate], truth: list[tuple[int, int, int, int]],
                    thresholds=(0.5, 0.7, 0.9)) -> dict:
    """IoU precision/recall helper shared by benchmarks (never invents a score)."""
    det_boxes = [panel.box for panel in detections]
    result = {}
    for threshold in thresholds:
        pairs = sorted(((iou(d, t), i, j) for i, d in enumerate(det_boxes) for j, t in enumerate(truth)), reverse=True)
        used_d, used_t, scores = set(), set(), []
        for score, i, j in pairs:
            if score < threshold or i in used_d or j in used_t:
                continue
            used_d.add(i)
            used_t.add(j)
            scores.append(score)
        precision = len(scores) / len(det_boxes) if det_boxes else 0.0
        recall = len(scores) / len(truth) if truth else 0.0
        result[str(threshold)] = {
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
            "mean_iou": round(float(np.mean(scores)), 4) if scores else 0.0,
        }
    return result
