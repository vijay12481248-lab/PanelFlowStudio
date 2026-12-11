"""CIE unit tests: ingestion, detection, geometry, order, QA, extraction, tiling."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from engine.comic_intelligence import (
    CieSettings,
    CropMode,
    ReadingMode,
    analyze_page,
    analyze_rgb,
    analyze_strip,
    extract_polygon,
    extract_rect,
    load_page,
    order_panels,
    plan_tiles,
    merge_tiled_panels,
    verify_pixel_mapping,
)
from engine.comic_intelligence.annotations import export_training_records, log_event
from engine.comic_intelligence.extraction import extract_canvas
from engine.comic_intelligence.pipeline import StripPageInput
from engine.comic_intelligence.types import Bubble, PanelCandidate, PanelKind, ReviewState
from engine.comic_intelligence.validation import validate_page


SETTINGS = CieSettings(max_analysis_side=4096)


def draw_art(img, box, index=0):
    x, y, w, h = box
    x1, y1 = x + w, y + h
    cv2.rectangle(img, (x + 2, y + 2), (x1 - 2, y1 - 2), (232, 226, 214), -1)
    cv2.rectangle(img, (x, y), (x1, y1), (20, 20, 20), 4)
    cv2.putText(img, f"PANEL {index}", (x + 30, y + 70), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (180, 40, 40), 5)
    cv2.circle(img, (x + w // 2, y + h // 2), max(10, min(w, h) // 5), (40, 120, 200), -1)
    for k in range(5):
        yy = y + int(h * (0.35 + k * 0.1))
        if yy < y1 - 10:
            cv2.line(img, (x + 20, yy), (x1 - 20, yy + 8), (30, 140, 60), 3)


def grid_page(size=(1200, 1800), boxes=None) -> np.ndarray:
    width, height = size
    img = np.full((height, width, 3), 250, np.uint8)
    boxes = boxes or [
        (40, 40, 480, 620), (640, 40, 480, 620),
        (40, 760, 480, 500), (640, 760, 480, 900),
    ]
    for index, box in enumerate(boxes):
        draw_art(img, box, index)
    return img


@pytest.fixture()
def page_file(tmp_path: Path) -> Path:
    path = tmp_path / "page_0001.png"
    Image.fromarray(grid_page()).save(path)
    return path


# --------------------------------------------------------------------------- ingestion
def test_ingest_preserves_original_bytes_and_maps_preview(page_file, tmp_path):
    page = load_page(page_file, max_analysis_side=800)
    assert page.original_bytes == page_file.read_bytes()
    assert (page.width, page.height) == (1200, 1800)
    assert page.analysis.shape[:2] == (800, 533)
    x, y = page.transform.to_original(10, 20)
    assert abs(x - 10 / page.transform.scale_x) < 0.01
    assert abs(y - 20 / page.transform.scale_y) < 0.01
    box = page.transform.scale_box((0, 0, page.analysis.shape[1], page.analysis.shape[0]))
    assert abs(box[2] - 1200) <= 1 and abs(box[3] - 1800) <= 1


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_supported_formats(tmp_path: Path, fmt: str):
    path = tmp_path / f"page.{fmt.lower()}"
    Image.fromarray(grid_page()).save(path, format=fmt)
    page = load_page(path)
    assert page.container_format == fmt
    assert page.original_bytes


def test_unsupported_format_is_refused(tmp_path: Path):
    path = tmp_path / "page.gif"
    Image.fromarray(grid_page((100, 100))).save(path, format="GIF")
    with pytest.raises(ValueError):
        load_page(path)


# --------------------------------------------------------------------------- detection
def test_detects_standard_grid_in_reading_order():
    analysis = analyze_rgb(grid_page(), "p1", settings=SETTINGS, detector="classical")
    assert analysis.detector == "classical"
    assert len(analysis.panels) == 4
    by_order = {pid: index for index, pid in enumerate(analysis.order)}
    ordered = sorted(analysis.panels, key=lambda p: by_order[p.id])
    assert ordered[0].box[0] < 600 and ordered[0].box[1] < 400
    assert ordered[1].box[0] >= 600 and ordered[1].box[1] < 400
    assert ordered[2].box[1] > 500 and ordered[3].box[1] > 500
    # boundary accuracy: at least 0.90 IoU against the drawn panels
    truth = [(40, 40, 480, 620), (640, 40, 480, 620), (40, 760, 480, 500), (640, 760, 480, 900)]
    for panel, box in zip(ordered, truth):
        inter = max(0, min(panel.box[0] + panel.box[2], box[0] + box[2]) - max(panel.box[0], box[0])) * \
                max(0, min(panel.box[1] + panel.box[3], box[1] + box[3]) - max(panel.box[1], box[1]))
        union = panel.box[2] * panel.box[3] + box[2] * box[3] - inter
        assert inter / union >= 0.90, (panel.box, box)


def test_borderless_full_width_bands_are_separate_panels():
    width, height = 1000, 1600
    img = np.full((height, width, 3), 30, np.uint8)
    bands = [(0, 0, 1000, 480), (0, 600, 1000, 400), (0, 1080, 1000, 500)]
    for index, (x, y, w, h) in enumerate(bands):
        cv2.rectangle(img, (x + 5, y + 5), (x + w - 5, y + h - 5), (200, 180, 160), -1)
        cv2.putText(img, f"B{index}", (x + 100, y + 150), cv2.FONT_HERSHEY_SIMPLEX, 3, (20, 20, 20), 6)
        cv2.line(img, (x + 40, y + 300), (x + w - 40, y + 320), (0, 0, 0), 5)
    analysis = analyze_rgb(img, "borderless", settings=SETTINGS, detector="classical")
    assert len(analysis.panels) == 3
    assert all(panel.box[2] > 900 for panel in analysis.panels)


def test_inset_panel_is_kept_separate_without_losing_the_parent():
    width, height = 1000, 1400
    img = np.full((height, width, 3), 245, np.uint8)
    cv2.rectangle(img, (30, 30), (970, 1370), (0, 0, 0), 5)
    draw_art(img, (60, 60, 880, 1280), 1)
    cv2.rectangle(img, (600, 850), (900, 1150), (0, 0, 0), 5)
    draw_art(img, (610, 860, 280, 280), 2)
    analysis = analyze_rgb(img, "inset", settings=SETTINGS, detector="classical")
    kinds = {panel.panel_kind for panel in analysis.panels}
    assert PanelKind.INSET in kinds
    assert any(panel.box[2] > 800 for panel in analysis.panels)


def test_long_webtoon_strip_splits_at_coloured_gutters():
    width, height = 800, 6000
    img = np.full((height, width, 3), 15, np.uint8)  # dark gutters
    y = 100
    boxes = []
    for index in range(5):
        h = 700 + index * 40
        draw_art(img, (20, y, width - 40, h), index)
        boxes.append((20, y, width - 40, h))
        y += h + 220
    analysis = analyze_rgb(img, "webtoon", settings=SETTINGS, detector="classical")
    assert len(analysis.panels) == 5
    for panel, truth in zip(sorted(analysis.panels, key=lambda p: p.box[1]), boxes):
        assert abs(panel.box[1] - truth[1]) < 30


def test_panel_spanning_two_page_files_stays_one_panel(tmp_path: Path):
    width, height = 600, 900
    top = np.full((height, width, 3), 20, np.uint8)
    bottom = np.full((height, width, 3), 240, np.uint8)
    # artwork starts near the bottom of page 1 and continues into page 2
    cv2.rectangle(top, (40, 700), (560, 900), (200, 80, 40), -1)
    cv2.rectangle(bottom, (40, 0), (560, 300), (200, 80, 40), -1)
    cv2.putText(top, "ONE PANEL", (60, 820), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 4)
    p1, p2 = tmp_path / "p1.png", tmp_path / "p2.png"
    Image.fromarray(top).save(p1)
    Image.fromarray(bottom).save(p2)
    strip = analyze_strip([
        StripPageInput("page-1", p1, width, height),
        StripPageInput("page-2", p2, width, height),
    ], settings=SETTINGS)
    spanning = [p for p in strip.analysis.panels if p.evidence.get("spans_pages")]
    assert spanning, [p.box for p in strip.analysis.panels]
    assert spanning[0].evidence["strip_box"][3] > height * 0.8


# --------------------------------------------------------------------------- geometry / tiling
def test_tiling_never_turns_a_seam_into_a_panel_edge():
    plan = plan_tiles(1000, 1000, max_tile=600, overlap=200)
    assert 400 in plan.seams_x
    a = PanelCandidate(id="a", box=(0, 100, 400, 300), detection_confidence=0.8)
    b = PanelCandidate(id="b", box=(400, 100, 300, 300), detection_confidence=0.8,
                       source_tile="t0_1")
    merged = merge_tiled_panels([a, b], plan)
    assert len(merged) == 1
    assert merged[0].box == (0, 100, 700, 300)


def test_tiling_does_not_join_across_a_real_gutter():
    plan = plan_tiles(1000, 1000, max_tile=600, overlap=200)
    a = PanelCandidate(id="a", box=(0, 100, 400, 300), detection_confidence=0.8)
    b = PanelCandidate(id="b", box=(400, 100, 300, 300), detection_confidence=0.8)
    merged = merge_tiled_panels([a, b], plan, gutter_cols={400})
    assert len(merged) == 2


# --------------------------------------------------------------------------- reading order
def test_reading_order_uses_bands_not_raw_y():
    rows = [
        PanelCandidate(id="a", box=(0, 0, 400, 300)),
        PanelCandidate(id="b", box=(500, 120, 400, 300)),  # lower top, same band
        PanelCandidate(id="c", box=(0, 500, 900, 300)),
    ]
    result = order_panels(rows, ReadingMode.LTR, page_height=800, page_width=900)
    assert result.order == ["a", "b", "c"]
    assert result.confidence > 0.8


def test_reading_order_rtl_and_vertical():
    rows = [
        PanelCandidate(id="left", box=(0, 0, 400, 300)),
        PanelCandidate(id="right", box=(500, 0, 400, 300)),
    ]
    rtl = order_panels(rows, ReadingMode.RTL, page_height=600, page_width=900)
    assert rtl.order == ["right", "left"]
    vertical = order_panels(rows, ReadingMode.VERTICAL, page_height=600, page_width=900)
    assert vertical.order == ["left", "right"]


def test_inset_follows_its_parent():
    parent = PanelCandidate(id="parent", box=(0, 0, 900, 1200))
    child = PanelCandidate(id="child", box=(100, 100, 300, 300), panel_kind=PanelKind.INSET)
    result = order_panels([child, parent], ReadingMode.LTR, page_height=1200, page_width=900)
    assert result.order == ["parent", "child"]


# --------------------------------------------------------------------------- extraction
def test_rect_extraction_is_pixel_exact(tmp_path: Path, page_file: Path):
    page = load_page(page_file)
    target = tmp_path / "crop.png"
    crop, result = extract_rect(page, (100, 200, 300, 250), target, padding=0)
    assert target.exists() and result.width == 300 and result.height == 250
    proof = verify_pixel_mapping(page, crop, result.approved_box)
    assert proof["verified"], proof


def test_polygon_extraction_makes_the_exterior_transparent(tmp_path: Path, page_file: Path):
    page = load_page(page_file)
    polygon = [(140, 230), (380, 220), (360, 430), (120, 440)]
    target = tmp_path / "poly.png"
    crop, result = extract_polygon(page, (100, 200, 300, 250), polygon, target)
    assert crop.mode == "RGBA"
    alpha = np.asarray(crop)[:, :, 3]
    assert alpha[0, 0] == 0 and alpha[100, 150] == 255
    proof = verify_pixel_mapping(page, crop, result.approved_box, polygon)
    assert proof["verified"], proof


def test_canvas_extraction_keeps_artwork_pixels_unscaled(tmp_path: Path, page_file: Path):
    page = load_page(page_file)
    target = tmp_path / "canvas.png"
    crop, result = extract_canvas(page, (100, 200, 300, 250), None, target,
                                  canvas_width=640, canvas_height=360)
    assert (result.width, result.height) == (640, 360)
    arr = np.asarray(crop)
    assert arr[0, 0, 3] == 0
    # artwork is centred and untouched
    assert arr[55:305, 170:470, 3].min() == 255


# --------------------------------------------------------------------------- QA
def test_qa_reports_duplicates_and_bubble_damage():
    img = grid_page()
    panels = [
        PanelCandidate(id="a", box=(40, 40, 480, 620), detection_confidence=0.9, boundary_confidence=0.9),
        PanelCandidate(id="dup", box=(40, 40, 480, 620), detection_confidence=0.9, boundary_confidence=0.9),
    ]
    bubble = Bubble((400, 40, 240, 160))  # straddles the right edge of panel a
    order = order_panels(panels, ReadingMode.VERTICAL, page_height=img.shape[0], page_width=img.shape[1])
    report = validate_page(rgb=img, panels=panels, bubbles=[bubble], order=order, settings=SETTINGS)
    assert report.duplicates
    assert any(row.bubble_integrity < 1.0 for row in report.panels)
    assert report.state is not ReviewState.AUTO_APPROVE


def test_qa_flags_artwork_outside_all_panels():
    img = grid_page()
    one = PanelCandidate(id="a", box=(40, 40, 480, 620), detection_confidence=0.95, boundary_confidence=0.95)
    order = order_panels([one], ReadingMode.VERTICAL, page_height=img.shape[0], page_width=img.shape[1])
    report = validate_page(rgb=img, panels=[one], bubbles=[], order=order, settings=SETTINGS)
    assert report.metrics["uncovered_content"] > 0.02
    assert report.state is ReviewState.REVIEW


# --------------------------------------------------------------------------- annotations
def test_training_export_contains_only_verified_panels(tmp_path: Path, page_file: Path):
    analysis = analyze_page(page_file, "page-1", settings=SETTINGS)
    log_event(tmp_path, "page-1", "approve", panel_id=analysis.panels[0].id, verified=True)
    records = export_training_records(tmp_path, "page-1", analysis)
    assert len(records) == 1
    assert records[0]["panel_id"] == analysis.panels[0].id
    assert records[0]["bbox"] == list(analysis.panels[0].box)


def test_failed_page_is_never_exported(tmp_path: Path, page_file: Path):
    analysis = analyze_page(page_file, "page-1", settings=SETTINGS)
    analysis.qa.state = ReviewState.FAILED
    for panel in analysis.panels:
        log_event(tmp_path, "page-1", "approve", panel_id=panel.id, verified=True)
    assert export_training_records(tmp_path, "page-1", analysis) == []
