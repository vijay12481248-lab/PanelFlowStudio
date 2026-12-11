"""Benchmark the Comic Intelligence Engine against the legacy cutter on real pages.

Usage:
    python tools/cie_benchmark.py --chapter 928
    python tools/cie_benchmark.py --synthetic
    python tools/cie_benchmark.py --project <workspace> --manifest labels.json

The report is written to ``output/cie_benchmark/<run>.json`` and printed.
No score is invented: every number comes from boxes in this run.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from engine.comic_intelligence.extraction import recommended_mode
from engine.comic_intelligence.pipeline import analyze_page, analyze_strip, StripPageInput
from engine.comic_intelligence.types import CieSettings, ReadingMode
from engine.comic_intelligence.geometry import iou
from engine.comic_intelligence.transforms import box_intersection

ROOT = Path(__file__).resolve().parents[1]
APP_PROJECTS = Path.home() / "AppData/Local/PanelFlow Studio/projects"
TRUTH = ROOT / "tests/fixtures/panel_truth"
OUT = ROOT / "output/cie_benchmark"


def match(detections, truth, threshold: float):
    """Greedy one-to-one matching by IoU."""
    pairs = []
    for di, det in enumerate(detections):
        for ti, box in enumerate(truth):
            score = iou(det, box)
            if score >= threshold:
                pairs.append((score, di, ti))
    pairs.sort(reverse=True)
    used_d, used_t, matched = set(), set(), []
    for score, di, ti in pairs:
        if di in used_d or ti in used_t:
            continue
        used_d.add(di)
        used_t.add(ti)
        matched.append((di, ti, score))
    return matched


def scores(detections, truth, threshold):
    matched = match(detections, truth, threshold)
    tp = len(matched)
    precision = tp / len(detections) if detections else 0.0
    recall = tp / len(truth) if truth else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    mean_iou = sum(score for _, _, score in matched) / tp if tp else 0.0
    return {"tp": tp, "detections": len(detections), "truth": len(truth),
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4), "mean_iou": round(mean_iou, 4)}


def merged_crops(detections, truth) -> int:
    count = 0
    for det in detections:
        inside = 0
        for box in truth:
            inter = box_intersection(box, det)
            if inter >= 0.5 * box[2] * box[3]:
                inside += 1
        if inside >= 2:
            count += 1
    return count


def splits(detections, truth) -> int:
    count = 0
    for box in truth:
        covers = sum(1 for det in detections
                     if box_intersection(box, det) >= 0.3 * box[2] * box[3])
        if covers >= 2:
            count += 1
    return count


def load_chapter(chapter: str):
    truth_file = TRUTH / f"magic_emperor_{chapter}.json"
    data = json.loads(truth_file.read_text(encoding="utf-8"))
    source = APP_PROJECTS / data["project_id"] / "source"
    if not source.is_dir():
        raise SystemExit(f"chapter {chapter}: source pages are no longer on disk ({source})")
    pages = []
    for path in sorted(source.iterdir()):
        with Image.open(path) as image:
            pages.append((path, image.size[0], image.size[1]))
    return data, pages


def evaluate_chapter(chapter: str, detector: str, window: int) -> dict:
    data, pages = load_chapter(chapter)
    width = pages[0][1]
    scale = width / 1920.0
    truth_all = [(int(round(b["box"][0] * scale)), int(round(b["box"][1] * scale)),
                  int(round(b["box"][2] * scale)), int(round(b["box"][3] * scale)), b["kind"])
                 for b in data["panels"]]
    truth_story = [box[:4] for box in truth_all if box[4] in ("story", "panel")]

    settings = CieSettings(max_analysis_side=window, tile_overlap=min(640, window // 4))
    inputs = [StripPageInput(f"page-{index}", path, w, h) for index, (path, w, h) in enumerate(pages, start=1)]

    started = time.perf_counter()
    strip = analyze_strip(inputs, settings=settings, reading_mode=ReadingMode.VERTICAL, detector=detector,
                          window_height=window)
    strip_seconds = time.perf_counter() - started

    detections = []
    for panel in strip.analysis.panels:
        strip_box = panel.evidence.get("strip_box")
        if strip_box:
            detections.append((int(strip_box[0]), int(strip_box[1]), int(strip_box[2]), int(strip_box[3])))

    # legacy production cutter, page by page
    from engine.imaging.panels.detector import ContourPanelDetector
    legacy = ContourPanelDetector()
    legacy_boxes = []
    started = time.perf_counter()
    for path, _w, _h in pages:
        for box in legacy.detect_panels(path, reading_direction="vertical", page_id=path.stem, profile="WEBTOON"):
            legacy_boxes.append((box.x, box.y, box.width, box.height))
    legacy_seconds = time.perf_counter() - started

    # CIE page by page
    started = time.perf_counter()
    per_page = []
    offset = 0
    for index, (path, w, h) in enumerate(pages, start=1):
        analysis = analyze_page(path, f"page-{index}", settings=settings,
                                reading_mode=ReadingMode.VERTICAL, detector=detector)
        for panel in analysis.panels:
            x, y, pw, ph = panel.box
            per_page.append((x, y + offset, pw, ph))
        offset += h
    per_page_seconds = time.perf_counter() - started

    report = {
        "chapter": chapter,
        "pages": len(pages),
        "page_width": width,
        "truth_story_panels": len(truth_story),
        "detector": detector,
        "window": window,
        "legacy_per_page": {
            **scores(legacy_boxes, truth_story, 0.5),
            "iou70": scores(legacy_boxes, truth_story, 0.7),
            "merged_crops": merged_crops(legacy_boxes, truth_story),
            "split_panels": splits(legacy_boxes, truth_story),
            "seconds": round(legacy_seconds, 1),
        },
        "cie_per_page": {
            **scores(per_page, truth_story, 0.5),
            "iou70": scores(per_page, truth_story, 0.7),
            "merged_crops": merged_crops(per_page, truth_story),
            "split_panels": splits(per_page, truth_story),
            "seconds": round(per_page_seconds, 1),
        },
        "cie_strip": {
            **scores(detections, truth_story, 0.5),
            "iou70": scores(detections, truth_story, 0.7),
            "merged_crops": merged_crops(detections, truth_story),
            "split_panels": splits(detections, truth_story),
            "seconds": round(strip_seconds, 1),
            "state": strip.analysis.qa.state.value,
            "order_confidence": strip.analysis.order_confidence,
            "qa": strip.analysis.qa.metrics,
        },
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chapter", default="928")
    parser.add_argument("--detector", default="classical", choices=["classical", "rtdetr", "auto"])
    parser.add_argument("--window", type=int, default=6000)
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.synthetic:
        from tools.cie_synthetic_benchmark import run_synthetic
        report = run_synthetic()
        target = OUT / "synthetic.json"
    else:
        report = evaluate_chapter(args.chapter, args.detector, args.window)
        target = OUT / f"chapter_{args.chapter}_{args.detector}.json"
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
