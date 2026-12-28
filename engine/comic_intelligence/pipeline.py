"""End-to-end orchestration: ingest -> detect -> geometry -> order -> QA -> persist.

Reuses the existing ``PanelRecord``/``JobManager`` infrastructure: a CIE run
produces ordinary project panels, so the current UI, OCR, story and video stages
keep working without a parallel pipeline.
"""
from __future__ import annotations

import io
import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import cv2
import numpy as np
from PIL import Image

from . import annotations, storage
from .detection import base as detection
from .detection.classical import ClassicalPanelDetector
from .detection.learned import LearnedPanelDetector, ModelUnavailable
from .geometry import box_intersection, iou
from .extraction import (
    CropMode,
    ExtractionResult,
    extract_canvas,
    extract_polygon,
    extract_rect,
    recommended_mode,
    verify_pixel_mapping,
)
from .ingest import PageImage, load_page, open_original
from .reading_order import OrderResult, order_panels
from .tiling import Tile, TilingPlan, merge_tiled_panels, plan_tiles, split_at_gutters
from .types import (
    BBox,
    Bubble,
    CieSettings,
    PageAnalysis,
    PageQAReport,
    PanelCandidate,
    PanelKind,
    ReadingMode,
    ReviewState,
)
from .validation import validate_page

logger = logging.getLogger("panelflow.comic_intelligence")

ENGINE_VERSION = "cie-1.0"


@dataclass
class StripPageInput:
    page_id: str
    path: Path
    width: int
    height: int
    y0: int = 0


@dataclass
class StripAnalysis:
    analysis: PageAnalysis
    page_boxes: dict[str, list[PanelCandidate]] = field(default_factory=dict)


def _merge_bubbles(primary: list[Bubble], extra: list[Bubble]) -> list[Bubble]:
    merged = list(primary)
    for bubble in extra:
        if all(iou(bubble.box, other.box) < 0.4 for other in merged):
            merged.append(bubble)
    return merged


def _select_detector(detector: str) -> tuple[object, list[str]]:
    detection.load_default_adapters()
    warnings: list[str] = []
    if detector in ("", "auto"):
        learned = LearnedPanelDetector()
        if learned.available():
            return learned, warnings
        return ClassicalPanelDetector(), warnings
    if detector in ("classical", "cie"):
        return ClassicalPanelDetector(), warnings
    if detector in ("rtdetr", "learned", "model"):
        learned = LearnedPanelDetector()
        if not learned.available():
            warnings.append("learned panel model is not installed; used the classical layout detector")
            return ClassicalPanelDetector(), warnings
        return learned, warnings
    raise ValueError(f"unknown panel detector {detector!r}")


def analyze_rgb(
    rgb: np.ndarray,
    page_id: str,
    *,
    settings: CieSettings | None = None,
    reading_mode: ReadingMode | str = ReadingMode.VERTICAL,
    detector: str = "auto",
    segmentation: str = "off",
) -> PageAnalysis:
    settings = settings or CieSettings.from_env()
    adapter, warnings = _select_detector(detector)
    try:
        result = adapter.detect(rgb, page_id, settings=settings)  # type: ignore[attr-defined]
        detector_name = getattr(adapter, "name", "unknown")
    except ModelUnavailable as error:
        warnings.append(f"{error}; used the classical layout detector")
        result = ClassicalPanelDetector().detect(rgb, page_id, settings=settings)
        detector_name = "classical"

    panels = result.panels
    height, width = rgb.shape[:2]
    if getattr(adapter, "name", "") != "classical":
        from .detection.bubbles import detect_bubbles
        result.bubbles = _merge_bubbles(result.bubbles, detect_bubbles(rgb))
    if settings.expand_for_bubbles:
        from .geometry import bubble_extraction_boxes
        extraction_boxes = bubble_extraction_boxes(panels, result.bubbles, width, height)
        if extraction_boxes:
            warnings.append(f"extraction boundary includes speech bubbles for {len(extraction_boxes)} panel(s)")
        for panel in panels:
            if panel.id in extraction_boxes:
                panel.evidence["extraction_box"] = list(extraction_boxes[panel.id])
    mode = ReadingMode(reading_mode) if not isinstance(reading_mode, ReadingMode) else reading_mode
    if segmentation in ("sam2", "sam2.1", "auto"):
        from .segmentation import SamSegmenter, refine_low_confidence
        warnings.extend(refine_low_confidence(panels, rgb, SamSegmenter()))

    order = order_panels(panels, mode, page_height=height, page_width=width)

    # Assign stable IDs in reading order and insist every panel is named.
    rename: dict[str, str] = {}
    for index, pid in enumerate(order.order, start=1):
        for panel in panels:
            if panel.id == pid:
                new_id = str(uuid.uuid4())
                rename[pid] = new_id
                panel.id = new_id
                panel.evidence["reading_order"] = index
                break
    order.order = [rename.get(pid, pid) for pid in order.order]
    order.per_panel = {rename.get(pid, pid): value for pid, value in order.per_panel.items()}

    for panel in panels:
        if panel.polygon:
            panel.crop_mode = recommended_mode(panel)
        else:
            panel.crop_mode = CropMode.RECT

    report = validate_page(
        rgb=rgb, panels=panels, bubbles=result.bubbles, order=order, settings=settings,
        tiling=plan_tiles(width, height, settings.max_tile_side, settings.tile_overlap),
        gutter_rows=result.gutter_rows,
    )
    report.page_id = page_id
    for row in report.panels:
        row.panel_id = rename.get(row.panel_id, row.panel_id)
    report.duplicates = [(rename.get(a, a), rename.get(b, b)) for a, b in report.duplicates]

    return PageAnalysis(
        page_id=page_id, page_path="", width=width, height=height,
        panels=panels, bubbles=result.bubbles, order=order.order,
        order_confidence=order.confidence, qa=report, detector=detector_name,
        warnings=warnings + list(result.notes),
    )


def analyze_page(
    path: Path | str,
    page_id: str,
    *,
    root: Path | str | None = None,
    settings: CieSettings | None = None,
    reading_mode: ReadingMode | str = ReadingMode.VERTICAL,
    detector: str = "auto",
    segmentation: str = "off",
) -> PageAnalysis:
    settings = settings or CieSettings.from_env()
    page = load_page(path, root=root, max_analysis_side=settings.max_analysis_side)
    if (page.height > settings.max_analysis_side * 1.2
            and page.width <= settings.max_analysis_side * 1.2):
        # A single very tall manhwa page is analysed exactly like a chapter
        # strip: in overlapping native-resolution windows.
        strip = analyze_strip(
            [StripPageInput(page_id, Path(path), page.width, page.height)],
            settings=settings, reading_mode=reading_mode, detector=detector,
            window_height=min(6000, max(1024, settings.max_analysis_side)),
            segmentation=segmentation,
        )
        analysis = strip.analysis
        analysis.page_id = page_id
        analysis.page_path = str(Path(path))
        analysis.width = page.width
        analysis.height = page.height
        analysis.transform = page.transform
        return analysis
    analysis = analyze_rgb(page.analysis, page_id, settings=settings,
                           reading_mode=reading_mode, detector=detector, segmentation=segmentation)
    analysis.page_path = str(Path(path))
    analysis.width = page.width
    analysis.height = page.height
    analysis.transform = page.transform
    analysis.warnings.extend(
        [] if page.orientation_applied in (0, 1) else [f"EXIF orientation {page.orientation_applied} applied"]
    )
    # Analysis coordinates -> original page coordinates.
    if page.transform.scale_x != 1.0 or page.transform.scale_y != 1.0:
        for panel in analysis.panels:
            panel.box = page.transform.scale_box(panel.box)
            if panel.polygon:
                from .transforms import clamp_polygon
                panel.polygon = clamp_polygon(
                    [page.transform.to_original(x, y) for x, y in panel.polygon], page.width, page.height
                )
        analysis.bubbles = [
            Bubble(page.transform.scale_box(b.box), b.confidence, b.kind, b.source) for b in analysis.bubbles
        ]
    return analysis


def _read_strip_window(pages: list[StripPageInput], x: int, y: int, width: int, height: int) -> np.ndarray:
    """Cut a window out of stacked page files without loading the whole strip."""
    canvas = np.full((max(1, height), max(1, width), 3), 255, np.uint8)
    for page in pages:
        top = page.y0
        bottom = page.y0 + page.height
        if bottom <= y or top >= y + height:
            continue
        with Image.open(page.path) as image:
            rgb = image.convert("RGB")
            left = max(0, x)
            right = min(page.width, x + width)
            upper = max(0, y - top)
            lower = min(page.height, y + height - top)
            if right <= left or lower <= upper:
                continue
            part = np.asarray(rgb.crop((left, upper, right, lower)), dtype=np.uint8)
        canvas[upper + (top - y):lower + (top - y), left - x:right - x] = part
    return canvas


def _strip_preview(pages: list[StripPageInput], width: int, total_height: int,
                   max_side: int) -> tuple[np.ndarray, float]:
    """Downscaled preview of a whole strip without ever holding the full strip."""
    scale = min(1.0, float(max_side) / max(1, max(width, total_height)))
    out_w = max(1, int(round(width * scale)))
    out_h = max(1, int(round(total_height * scale)))
    preview = np.full((out_h, out_w, 3), 255, np.uint8)
    for page in pages:
        top = int(round(page.y0 * scale))
        with Image.open(page.path) as image:
            resized = image.convert("RGB").resize(
                (out_w, max(1, int(round(page.height * scale)))), Image.Resampling.BOX)
        part = np.asarray(resized, dtype=np.uint8)
        preview[top:top + part.shape[0]] = part[:max(0, out_h - top)]
    return preview, scale


def _scaled_panels(panels: list[PanelCandidate], scale: float) -> list[PanelCandidate]:
    copies = []
    for panel in panels:
        x, y, w, h = panel.box
        copy = PanelCandidate(
            id=panel.id, box=(int(round(x * scale)), int(round(y * scale)),
                              max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            detection_confidence=panel.detection_confidence,
            boundary_confidence=panel.boundary_confidence, panel_kind=panel.panel_kind,
            detection_method=panel.detection_method, evidence=panel.evidence, crop_mode=panel.crop_mode,
        )
        if panel.polygon:
            copy.polygon = [(int(round(px * scale)), int(round(py * scale))) for px, py in panel.polygon]
        copies.append(copy)
    return copies


def analyze_strip(
    pages: list[StripPageInput],
    *,
    settings: CieSettings | None = None,
    reading_mode: ReadingMode | str = ReadingMode.VERTICAL,
    detector: str = "auto",
    window_height: int | None = None,
    segmentation: str = "off",
) -> StripAnalysis:
    """Analyse uniform-width pages as one strip, in overlapping windows.

    A panel that starts on one page file and continues on the next is stored on
    its starting page with a box that runs past the page height; the extractor
    stitches the pixels from both files. Windows exist only to bound memory:
    their seams never become panel boundaries.
    """
    if not pages:
        raise ValueError("strip analysis needs at least one page")
    settings = settings or CieSettings.from_env()
    widths = {page.width for page in pages}
    if len(widths) != 1:
        raise ValueError("strip analysis requires pages of equal width")

    width = pages[0].width
    y0 = 0
    for page in pages:
        page.y0 = y0
        y0 += page.height
    total_height = y0

    adapter, warnings = _select_detector(detector)
    win_h = int(window_height or settings.max_analysis_side)
    win_h = max(512, min(win_h, max(512, total_height)))
    # Learned detectors truncate boxes at a window edge; a third-window overlap
    # gives the fusion both a whole box and its neighbour piece.
    overlap = max(16, min(max(settings.tile_overlap, win_h // 3), win_h // 2))
    step = max(1, win_h - overlap)
    tops = list(range(0, max(1, total_height - win_h) + 1, step))
    if tops[-1] + win_h < total_height:
        tops.append(total_height - win_h)
    tiles = [Tile(f"w{i}", 0, top, width, min(win_h, total_height - top)) for i, top in enumerate(tops)]
    plan = TilingPlan(width=width, height=total_height, tile_width=width, tile_height=win_h,
                      overlap=overlap, tiles=tiles)

    panels: list[PanelCandidate] = []
    bubbles: list[Bubble] = []
    gutter_rows: set[int] = set()
    local_gutters: list[tuple[int, int]] = []
    from .detection.bubbles import bubble_mask as _bubble_mask
    from .detection.classical import _gutter_runs, _page_background
    for index, window in enumerate(tiles):
        rgb = _read_strip_window(pages, window.x, window.y, window.width, window.height)
        try:
            result = adapter.detect(rgb, f"strip:{pages[0].page_id}:{window.id}", settings=settings)  # type: ignore[attr-defined]
        except ModelUnavailable as error:
            warnings.append(f"{error}; used the classical layout detector")
            result = ClassicalPanelDetector().detect(rgb, f"strip:{window.id}", settings=settings)
            adapter = ClassicalPanelDetector()
        # The gutter profile is independent of the detector and is used to
        # prevent window seams from becoming boundaries and to split an
        # over-merged detection at a real full-width gutter.
        if getattr(adapter, "name", "") != "classical":
            from .detection.bubbles import detect_bubbles as _detect_bubbles
            result.bubbles = _merge_bubbles(result.bubbles, _detect_bubbles(rgb))
        gray_window = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        window_bubbles = _bubble_mask(result.bubbles, rgb.shape[1], rgb.shape[0])
        window_gutters = _gutter_runs(gray_window, axis=1, settings=settings,
                                      background=_page_background(gray_window), bubble=window_bubbles)
        for panel in result.panels:
            x, y, w, h = panel.box
            panel.box = (x + window.x, y + window.y, w, h)
            panel.source_tile = window.id
            if panel.polygon:
                panel.polygon = [(px + window.x, py + window.y) for px, py in panel.polygon]
            panels.append(panel)
        bubbles.extend(Bubble((b.box[0] + window.x, b.box[1] + window.y, b.box[2], b.box[3]),
                               b.confidence, b.kind, b.source) for b in result.bubbles)
        for start, end in window_gutters:
            local_gutters.append((start + window.y, end + window.y))
            gutter_rows.update(range(start + window.y, end + window.y))

    merged = merge_tiled_panels(panels, plan, gutter_rows=gutter_rows,
                                iou_threshold=min(0.5, settings.duplicate_iou))
    merged = split_at_gutters(merged, local_gutters, width)
    if settings.expand_for_bubbles:
        from .geometry import bubble_extraction_boxes
        extraction_boxes = bubble_extraction_boxes(merged, bubbles, width, total_height)
        if extraction_boxes:
            warnings.append(f"extraction boundary includes speech bubbles for {len(extraction_boxes)} panel(s)")
        for panel in merged:
            if panel.id in extraction_boxes:
                panel.evidence["extraction_box"] = list(extraction_boxes[panel.id])
    if segmentation in ("sam2", "sam2.1", "auto"):
        from .segmentation import SamSegmenter, refine_low_confidence
        preview_rgb = _read_strip_window(pages, 0, 0, width, min(total_height, 4096))
        warnings.extend(refine_low_confidence(merged, preview_rgb, SamSegmenter()))
    mode = ReadingMode(reading_mode) if not isinstance(reading_mode, ReadingMode) else reading_mode
    order = order_panels(merged, mode, page_height=total_height, page_width=width)

    rename: dict[str, str] = {}
    for index, pid in enumerate(order.order, start=1):
        for panel in merged:
            if panel.id == pid:
                new_id = str(uuid.uuid4())
                rename[pid] = new_id
                panel.id = new_id
                panel.evidence["reading_order"] = index
                break
    order.order = [rename.get(pid, pid) for pid in order.order]
    order.per_panel = {rename.get(pid, pid): value for pid, value in order.per_panel.items()}

    # QA on a bounded preview; ids and reading order stay in native coordinates.
    preview, qa_scale = _strip_preview(pages, width, total_height, settings.max_analysis_side)
    scaled = _scaled_panels(merged, qa_scale)
    scaled_bubbles = [Bubble((int(b.box[0] * qa_scale), int(b.box[1] * qa_scale),
                              max(1, int(b.box[2] * qa_scale)), max(1, int(b.box[3] * qa_scale))),
                             b.confidence, b.kind, b.source) for b in bubbles]
    scaled_order = OrderResult(order=list(order.order), confidence=order.confidence,
                               per_panel=dict(order.per_panel), groups=order.groups)
    report = validate_page(rgb=preview, panels=scaled, bubbles=scaled_bubbles,
                           order=scaled_order, settings=settings, gutter_rows=[])
    report.page_id = f"strip:{pages[0].page_id}"
    report.duplicates = [(a, b) for a, b in report.duplicates]

    analysis = PageAnalysis(
        page_id=f"strip:{pages[0].page_id}", page_path=str(pages[0].path),
        width=width, height=total_height, panels=merged, bubbles=bubbles,
        order=order.order, order_confidence=order.confidence, qa=report,
        detector=getattr(adapter, "name", detector), warnings=warnings,
    )
    analysis.warnings.append(f"analysed as one vertical strip in {len(tiles)} overlapping windows; "
                             "panels may span page files")

    page_boxes: dict[str, list[PanelCandidate]] = {page.page_id: [] for page in pages}
    for panel in analysis.panels:
        sx, sy, sw, sh = panel.box  # native strip coordinates
        ox, oy, ow, oh = sx, sy, sw, sh
        target = pages[-1]
        for page in pages:
            if page.y0 <= oy < page.y0 + page.height:
                target = page
                break
        relative = (int(round(ox)), int(round(oy - target.y0)), max(1, int(round(ow))), max(1, int(round(oh))))
        panel.box = relative
        panel.evidence["strip_box"] = [round(sx, 2), round(sy, 2), round(sw, 2), round(sh, 2)]
        panel.evidence["strip_page_count"] = len(pages)
        if panel.evidence.get("extraction_box"):
            ex, ey, ew, eh = panel.evidence["extraction_box"]
            panel.evidence["strip_extraction_box"] = [round(ex, 2), round(ey, 2), round(ew, 2), round(eh, 2)]
            panel.evidence["extraction_box"] = [
                int(round(ex)), int(round(ey - target.y0)), max(1, int(round(ew))), max(1, int(round(eh))),
            ]
        if panel.polygon:
            panel.evidence["strip_polygon"] = [[round(px, 2), round(py, 2)] for px, py in panel.polygon]
            panel.polygon = [(int(round(px)), int(round(py - target.y0))) for px, py in panel.polygon]
        page_boxes[target.page_id].append(panel)
        panel.evidence["source_page_id"] = target.page_id
        panel.evidence["spans_pages"] = relative[1] + relative[3] > target.height
    return StripAnalysis(analysis=analysis, page_boxes=page_boxes)


# --------------------------------------------------------------------------- persistence
def _panel_status(state: ReviewState) -> str:
    if state is ReviewState.FAILED:
        return "NEEDS_REVIEW"
    if state is ReviewState.REVIEW:
        return "NEEDS_REVIEW"
    return "DETECTED"


def _save_image(image: Image.Image, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=6)
    try:
        from engine.security.paths import write_contained_bytes
        write_contained_bytes(target.parent.parent, target, buffer.getvalue())
    except Exception:
        target.write_bytes(buffer.getvalue())


def extract_candidate(
    page_image: PageImage,
    candidate: PanelCandidate,
    target: Path,
    *,
    mode: CropMode | None = None,
    padding: int = 0,
    canvas: tuple[int, int] | None = None,
    write: bool = True,
) -> tuple[Image.Image, ExtractionResult]:
    mode = mode or candidate.crop_mode
    if mode is CropMode.CANVAS:
        return extract_canvas(page_image, candidate.box, candidate.polygon, target,
                              canvas_width=(canvas or (1920, 1080))[0],
                              canvas_height=(canvas or (1920, 1080))[1],
                              padding=padding, write=write)
    if mode is CropMode.POLYGON:
        return extract_polygon(page_image, candidate.box, candidate.polygon, target,
                               padding=padding, write=write)
    return extract_rect(page_image, candidate.box, target, padding=padding, write=write)


def persist_page(
    db,
    project,
    page,
    analysis: PageAnalysis,
    *,
    settings: CieSettings | None = None,
    page_image: PageImage | None = None,
    strip_pages: list[StripPageInput] | None = None,
    replace: bool = True,
    approved: Iterable[str] | None = None,
) -> int:
    """Write a CIE page analysis into the project's ordinary panel records.

    Crops are lossless PNG cut from the untouched page file. Approved extraction
    boundaries are the same pixels the reviewer saw.
    """
    from engine.database.models import PanelRecord, PageRecord, utc_now
    from engine.projects.service import project_path  # local import avoids a cycle

    settings = settings or CieSettings.from_env()
    workspace = Path(project.workspace_path)
    panels_dir = workspace / "panels"
    panels_dir.mkdir(parents=True, exist_ok=True)

    if replace:
        for existing in db.query(PanelRecord).filter(PanelRecord.page_id == page.id).all():
            crop = panels_dir / existing.crop_filename
            if crop.is_file():
                try:
                    from engine.security.paths import unlink_contained_file
                    unlink_contained_file(workspace, Path("panels") / existing.crop_filename)
                except Exception:
                    try:
                        crop.unlink()
                    except OSError:
                        pass
            db.delete(existing)
        db.flush()

    if page_image is None:
        needs_page = (not strip_pages) or any(
            not candidate.evidence.get("strip_box") for candidate in analysis.panels
        )
        if needs_page:
            source = project_path(workspace, "normalized", f"page_{page.sequence:04d}.jpg")
            if not source.is_file():
                source = project_path(workspace, "source", page.filename)
            page_image = load_page(source, root=workspace, max_analysis_side=settings.max_analysis_side)

    qa_by_id = {row.panel_id: row for row in analysis.qa.panels}
    approved = set(approved or [])
    count = 0
    order_index = {pid: index + 1 for index, pid in enumerate(analysis.order)}
    for candidate in sorted(analysis.panels, key=lambda p: order_index.get(p.id, 10_000)):
        panel_id = candidate.id
        crop_filename = f"cie_{panel_id}.png"
        target = panels_dir / crop_filename
        mode = candidate.crop_mode
        if panel_id in approved and candidate.polygon:
            mode = CropMode.POLYGON
        extraction_box = candidate.evidence.get("extraction_box")
        crop_candidate = candidate
        if extraction_box:
            crop_candidate = PanelCandidate(
                id=candidate.id, box=tuple(extraction_box), polygon=candidate.polygon,
                detection_confidence=candidate.detection_confidence,
                boundary_confidence=candidate.boundary_confidence,
                panel_kind=candidate.panel_kind, detection_method=candidate.detection_method,
                evidence=candidate.evidence, crop_mode=candidate.crop_mode,
            )
        try:
            if candidate.evidence.get("strip_box") and strip_pages:
                image = _crop_strip_candidate(strip_pages, crop_candidate, mode)
                if settings.trim_white_margins and mode is CropMode.RECT:
                    from .filters import trim_outer_blank_margins
                    image = trim_outer_blank_margins(image)
                _save_image(image, target)
            else:
                image, result = extract_candidate(page_image, crop_candidate, target, mode=mode,
                                                  padding=settings.rect_padding, write=not settings.trim_white_margins)
                if settings.trim_white_margins and mode is CropMode.RECT:
                    from .filters import trim_outer_blank_margins
                    image = trim_outer_blank_margins(image)
                    _save_image(image, target)
        except Exception as error:
            logger.warning("CIE crop failed for %s: %s", panel_id, error)
            continue

        row = qa_by_id.get(panel_id)
        status = _panel_status(row.state) if row else "NEEDS_REVIEW"
        if settings.filter_non_story:
            from .filters import classify_non_story_panel
            seq_num = int(candidate.evidence.get("reading_order") or order_index.get(panel_id, count + 1))
            total_in_scope = int(analysis.qa.metrics.get("chapter_total") or len(analysis.order) or len(analysis.panels))
            decision = classify_non_story_panel(
                image,
                seq=seq_num,
                total_panels=total_in_scope,
                promo_hits=candidate.evidence.get("promo_hits"),
            )
            if decision.exclude:
                status = "IGNORED"
                candidate.evidence["excluded_reason"] = decision.reason
        x, y, w, h = candidate.box
        record = PanelRecord(
            id=panel_id, project_id=project.id, page_id=page.id,
            sequence=order_index.get(panel_id, count + 1), page_sequence=order_index.get(panel_id, count + 1),
            x=max(0, x), y=max(0, y), width=max(1, w), height=max(1, h),
            normalized_x=round(max(0.0, min(1.0, x / float(page.width or 1))), 4),
            normalized_y=round(max(0.0, min(1.0, y / float(page.height or 1))), 4),
            normalized_width=round(max(0.0, min(1.0, w / float(page.width or 1))), 4),
            normalized_height=round(max(0.0, min(1.0, h / float(page.height or 1))), 4),
            polygon_json=candidate.polygon_json(),
            crop_filename=crop_filename,
            reading_direction=str(analysis.qa.metrics.get("reading_mode", "vertical")),
            detection_method=f"CIE_{analysis.detector.upper()}",
            confidence=round(float(candidate.detection_confidence), 4),
            panel_type=candidate.panel_kind.value,
            status=status,
            manually_modified=False, created_at=utc_now(), updated_at=utc_now(),
        )
        db.add(record)
        count += 1

    db.flush()
    storage.write_page_record(workspace, page.id, {
        "schema": 1,
        "engine_version": ENGINE_VERSION,
        "page_id": page.id,
        "detector": analysis.detector,
        "source": {"path": analysis.page_path, "width": analysis.width, "height": analysis.height},
        "detected_at": _now(),
        "panel_ids": [p.id for p in analysis.panels],
        "order": analysis.order,
        "qa": analysis.qa.as_dict(),
        "extraction_boxes": {p.id: list(p.evidence["extraction_box"])
                             for p in analysis.panels if p.evidence.get("extraction_box")},
        "warnings": analysis.warnings,
    })
    annotations.record_detection(workspace, analysis)
    return count


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _mark_chapter_edge_promos(db, project, panels_dir: Path, *, edge_window: int = 2) -> int:
    """Use real OCR (when available) to mark cover/ending promo cards as IGNORED."""
    from engine.database.models import PanelRecord
    from engine.imaging.content_cleanup import is_promo_text, load_rules
    try:
        from engine.ocr.providers.registry import ocr_registry
        ocr = ocr_registry.get_default_engine()
        if not ocr.is_available() or "mock" in ocr.engine_id.lower():
            return 0
    except Exception:
        return 0
    rows = (
        db.query(PanelRecord)
        .filter(PanelRecord.project_id == project.id)
        .order_by(PanelRecord.sequence.asc())
        .all()
    )
    if not rows:
        return 0
    edges = rows[:edge_window] + [r for r in rows[-edge_window:] if r not in rows[:edge_window]]
    labels = load_rules().labels
    marked = 0
    for row in edges:
        if row.status == "IGNORED" or not row.crop_filename:
            continue
        crop_path = panels_dir / row.crop_filename
        if not crop_path.is_file():
            continue
        try:
            regions = ocr.extract_text(crop_path, row.id).regions
            text = " | ".join(r.detected_text.strip() for r in regions if r.detected_text.strip())
            if text and is_promo_text(text, labels):
                row.status = "IGNORED"
                row.updated_at = utc_now()
                db.add(row)
                marked += 1
        except Exception as error:
            logger.debug("edge promo OCR skipped for %s: %s", row.id, error)
    if marked:
        db.flush()
    return marked


def _crop_strip_candidate(pages: list[StripPageInput], candidate: PanelCandidate, mode: CropMode) -> Image.Image:
    from engine.imaging.panels.strip_detector import StripPage, crop_strip
    strip_box = candidate.evidence.get("strip_extraction_box") or candidate.evidence["strip_box"]
    layout = [StripPage(page.page_id, page.path, page.y0, page.height) for page in pages]
    image = crop_strip(layout, strip_box).convert("RGB")
    if mode is CropMode.POLYGON and candidate.polygon:
        from .geometry import mask_from_polygon
        ox, oy = strip_box[0], strip_box[1]
        local = [(int(px - ox), int(py - oy)) for px, py in candidate.evidence.get("strip_polygon", candidate.polygon)]
        mask = mask_from_polygon(local, image.width, image.height)
        image = Image.fromarray(np.dstack([np.asarray(image, np.uint8), mask]), mode="RGBA")
    return image


def detect_project(
    db,
    project,
    pages: list,
    *,
    detector: str = "auto",
    reading_mode: ReadingMode | str = ReadingMode.VERTICAL,
    settings: CieSettings | None = None,
    progress: Callable[[float, str], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    replace: bool = True,
) -> dict:
    settings = settings or CieSettings.from_env()
    progress = progress or (lambda _fraction, _message: None)
    cancelled = cancelled or (lambda: False)
    workspace = Path(project.workspace_path)

    def source_for(page):
        from engine.projects.service import project_path
        path = project_path(workspace, "normalized", f"page_{page.sequence:04d}.jpg")
        if not path.is_file():
            path = project_path(workspace, "source", page.filename)
        return path

    inputs: list[StripPageInput] = []
    for page in pages:
        path = source_for(page)
        inputs.append(StripPageInput(page.id, path, page.width or 0, page.height or 0))

    strip_mode = (
        str(reading_mode) in (str(ReadingMode.VERTICAL), "vertical")
        and len(inputs) > 1
        and len({item.width for item in inputs}) == 1
        and all(item.width > 0 and item.height > 0 for item in inputs)
    )

    total = 0
    summaries = []
    if strip_mode:
        progress(0.05, f"Reading {len(inputs)} pages as one vertical strip")
        strip = analyze_strip(inputs, settings=settings, reading_mode=reading_mode, detector=detector)
        by_page = {page.id: page for page in pages}
        for page_id, panels in strip.page_boxes.items():
            if cancelled():
                raise RuntimeError("Panel detection cancelled")
            if page_id not in by_page:
                continue
            subset = PageAnalysis(
                page_id=page_id, page_path=str(next((i.path for i in inputs if i.page_id == page_id), "")),
                width=by_page[page_id].width, height=by_page[page_id].height,
                panels=panels, bubbles=strip.analysis.bubbles,
                order=[p.id for p in sorted(panels, key=lambda p: p.evidence.get("reading_order", 0))],
                order_confidence=strip.analysis.order_confidence,
                qa=strip.analysis.qa, detector=strip.analysis.detector,
                warnings=strip.analysis.warnings,
            )
            subset.qa.metrics["reading_mode"] = "vertical"
            subset.qa.metrics["chapter_total"] = len(strip.analysis.order) or len(strip.analysis.panels)
            total += persist_page(db, project, by_page[page_id], subset, settings=settings,
                                  strip_pages=inputs, replace=replace)
            summaries.append({"page_id": page_id, "panels": len(panels),
                              "state": subset.qa.state.value})
            progress(0.05 + 0.9 * (len(summaries) / max(1, len(strip.page_boxes))),
                     f"Saved panels for page {by_page[page_id].sequence}")
    else:
        for index, (page, item) in enumerate(zip(pages, inputs), start=1):
            if cancelled():
                raise RuntimeError("Panel detection cancelled")
            progress((index - 1) / max(1, len(pages)), f"Analysing page {index}/{len(pages)}")
            analysis = analyze_page(item.path, page.id, root=workspace, settings=settings,
                                    reading_mode=reading_mode, detector=detector)
            analysis.qa.metrics["reading_mode"] = str(reading_mode)
            count = persist_page(db, project, page, analysis, settings=settings, replace=replace)
            total += count
            summaries.append({"page_id": page.id, "panels": count, "state": analysis.qa.state.value})
            progress(index / max(1, len(pages)), f"Detected {count} panels on page {index}/{len(pages)}")

    if settings.filter_non_story:
        _mark_chapter_edge_promos(db, project, workspace / "panels")
    project.settings = {
        **(project.settings or {}),
        "cie": {
            "engine_version": ENGINE_VERSION,
            "detector": detector,
            "reading_mode": str(reading_mode),
            "pages": {summary["page_id"]: summary for summary in summaries},
            "total_panels": total,
        },
    }
    db.add(project)
    db.flush()
    return {
        "engine": ENGINE_VERSION,
        "detector": detector,
        "total_panels": total,
        "pages": len(summaries),
        "strip": strip_mode,
        "states": {
            state: sum(1 for summary in summaries if summary["state"] == state)
            for state in ("AUTO_APPROVE", "REVIEW", "FAILED")
        },
    }
