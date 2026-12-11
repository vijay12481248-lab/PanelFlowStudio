"""Labelled synthetic corpus for layout classes the real chapter does not cover.

Each page is drawn with a known set of panel boxes, then the legacy cutter and
the CIE classical detector are scored against those boxes. Synthetic pages are
supplementary: the real-data benchmark (chapter 928) is the headline number.
"""
from __future__ import annotations

import random
from pathlib import Path

import cv2
import numpy as np

from engine.comic_intelligence.pipeline import analyze_rgb
from engine.comic_intelligence.types import CieSettings, ReadingMode
from engine.imaging.panels.detector import ContourPanelDetector

OUT = Path(__file__).resolve().parents[1] / "output" / "cie_benchmark"


def _art(img, box, index, rng):
    x, y, w, h = box
    tint = (int(rng.randint(150, 245)), int(rng.randint(150, 235)), int(rng.randint(150, 225)))
    cv2.rectangle(img, (x + 3, y + 3), (x + w - 3, y + h - 3), tint, -1)
    cv2.rectangle(img, (x, y), (x + w, y + h), (15, 15, 15), 4)
    cv2.putText(img, f"P{index}", (x + 20, y + min(h - 10, 90)), cv2.FONT_HERSHEY_SIMPLEX,
                max(0.8, min(w, h) / 500), (150, 30, 30), 3)
    cv2.circle(img, (x + w // 2, y + h // 2), max(8, min(w, h) // 6), (40, 110, 190), -1)
    for k in range(4):
        yy = y + int(h * (0.4 + 0.12 * k))
        if yy < y + h - 12:
            cv2.line(img, (x + 15, yy), (x + w - 15, yy + 6), (40, 130, 60), 3)


def _page(width, height, boxes, bg=250, seed=0):
    rng = random.Random(seed)
    img = np.full((height, width, 3), bg, np.uint8)
    for index, box in enumerate(boxes):
        _art(img, box, index, rng)
    return img


def standard_grid(seed=0):
    return _page(1200, 1800, [(40, 40, 480, 640), (660, 40, 480, 640),
                              (40, 780, 480, 520), (660, 780, 480, 900)], seed=seed)


def two_column_staggered(seed=0):
    return _page(1200, 1900, [(40, 40, 520, 700), (650, 260, 500, 700),
                              (650, 1100, 500, 680), (40, 1300, 520, 500)], seed=seed)


def borderless_bands(seed=0):
    img = np.full((1800, 1200, 3), 20, np.uint8)
    boxes = [(0, 0, 1200, 520), (0, 700, 1200, 420), (0, 1220, 1200, 500)]
    rng = random.Random(seed)
    for index, (x, y, w, h) in enumerate(boxes):
        tint = (170 + 20 * index, 160 + 15 * index, 150 + 10 * index)
        cv2.rectangle(img, (x + 4, y + 4), (x + w - 4, y + h - 4), tint, -1)
        cv2.putText(img, f"B{index}", (x + 60, y + 180), cv2.FONT_HERSHEY_SIMPLEX, 3, (25, 25, 25), 6)
        cv2.line(img, (x + 50, y + 360), (x + w - 50, y + 380), (0, 0, 0), 5)
        cv2.circle(img, (x + w // 2, y + h // 2), 70, (40, 100, 180), -1)
    return img


def inset_over_splash(seed=0):
    img = _page(1000, 1400, [(30, 30, 940, 1340)], seed=seed)
    cv2.rectangle(img, (600, 840), (910, 1150), (0, 0, 0), 6)
    _art(img, (615, 855, 280, 280), 9, random.Random(seed + 1))
    return img


def long_webtoon(seed=0):
    img = np.full((6200, 900, 3), 18, np.uint8)
    boxes = []
    y = 90
    rng = random.Random(seed)
    for index in range(6):
        h = 720 + index * 30
        box = (20, y, 860, h)
        _art(img, box, index, rng)
        boxes.append(box)
        y += h + 180
    return img


CASES = {
    "standard_grid": (standard_grid, [(40, 40, 480, 640), (660, 40, 480, 640),
                                      (40, 780, 480, 520), (660, 780, 480, 900)]),
    "two_column_staggered": (two_column_staggered, [(40, 40, 520, 700), (650, 260, 500, 700),
                                                    (650, 1100, 500, 680), (40, 1300, 520, 500)]),
    "borderless_bands": (borderless_bands, [(0, 0, 1200, 520), (0, 700, 1200, 420), (0, 1220, 1200, 500)]),
    "inset_over_splash": (inset_over_splash, [(30, 30, 940, 1340), (600, 840, 310, 310)]),
    "long_webtoon": (long_webtoon, [(20, 90 + sum(750 + i * 30 + 180 for i in range(k)), 860, 720 + k * 30)
                                    for k in range(6)]),
}


def _iou(a, b):
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union else 0.0


def _score(detections, truth, threshold):
    pairs = sorted(((_iou(d, t), i, j) for i, d in enumerate(detections) for j, t in enumerate(truth)), reverse=True)
    used_d, used_t, matched_scores = set(), set(), []
    for score, i, j in pairs:
        if score < threshold or i in used_d or j in used_t:
            continue
        used_d.add(i)
        used_t.add(j)
        matched_scores.append(score)
    matched = len(matched_scores)
    precision = matched / len(detections) if detections else 0.0
    recall = matched / len(truth) if truth else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    mean_iou = float(np.mean(matched_scores)) if matched else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "mean_iou": round(float(mean_iou), 4), "detections": len(detections), "truth": len(truth)}


def run_synthetic() -> dict:
    legacy = ContourPanelDetector()
    settings = CieSettings.from_env()
    report = {"corpus": "synthetic", "classes": {}}
    for name, (builder, truth) in CASES.items():
        image = builder()
        legacy_boxes = [(box.x, box.y, box.width, box.height) for box in
                        legacy.detect_panels(_write_temp(image), reading_direction="ltr", page_id=name, profile="AUTO")]
        analysis = analyze_rgb(image, name, settings=settings, reading_mode=ReadingMode.VERTICAL,
                               detector="classical")
        cie_boxes = [panel.box for panel in analysis.panels]
        report["classes"][name] = {
            "legacy": {**_score(legacy_boxes, truth, 0.5), "iou70": _score(legacy_boxes, truth, 0.7)},
            "cie_classical": {**_score(cie_boxes, truth, 0.5), "iou70": _score(cie_boxes, truth, 0.7)},
            "qa_state": analysis.qa.state.value,
            "order_confidence": analysis.order_confidence,
        }
    return report


def _write_temp(image) -> Path:
    import tempfile
    handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    cv2.imwrite(handle.name, cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    return Path(handle.name)


if __name__ == "__main__":
    import json
    OUT.mkdir(parents=True, exist_ok=True)
    result = run_synthetic()
    (OUT / "synthetic.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
