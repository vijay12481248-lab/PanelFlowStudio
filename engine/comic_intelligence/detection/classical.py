"""Classical layout detector: gutter profile + XY-cut + frame quads.

Why this algorithm: a comic panel is a *layout region*, not a semantic object.
The most reliable signal for its boundary is the plain gutter the publisher left
between panels. Finding gutters by uniformity (not by brightness) works for white,
black and coloured gutters, for borderless panels and for long webtoon strips.
Rectangular frame quads refine bordered panels; a content trace supplies a polygon
only when it agrees with the layout box.
"""
from __future__ import annotations

import numpy as np
import cv2

from ..geometry import (
    box_area,
    containment,
    iou,
    normalize_polygon,
    polygon_is_convex,
    refine_polygon_from_rgb,
)
from ..types import Bubble, CieSettings, PanelCandidate, PanelKind
from .base import DetectorResult, register
from .bubbles import bubble_mask, detect_bubbles


class ClassicalPanelDetector:
    name = "classical"
    version = "cie-classical-1.0"

    def available(self) -> bool:
        return True

    def detect(self, rgb: np.ndarray, page_id: str, *, settings: CieSettings) -> DetectorResult:
        if rgb.ndim != 3 or rgb.shape[2] < 3:
            raise ValueError("classical detector expects an RGB raster")
        height, width = rgb.shape[:2]
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        bubbles = detect_bubbles(rgb)
        warns: list[str] = []
        if bubbles:
            bmask = bubble_mask(bubbles, width, height)
        else:
            bmask = np.zeros((height, width), np.uint8)

        background = _page_background(gray)
        h_runs = _gutter_runs(gray, axis=1, settings=settings, background=background, bubble=bmask)
        gutter_rows = h_runs

        # Frame quads (bordered and diagonal panels) are found first: a frame
        # defines a panel, so a flat band inside one is artwork, not a gutter.
        frames = _frame_quads(gray)
        leaves = _cut(rgb, gray, 0, 0, width, height, settings, bmask, background, frames, depth=0)
        if not leaves:
            leaves = [(0, 0, width, height)]
            warns.append("no layout cuts found: the page is kept as one panel")

        candidates: list[PanelCandidate] = []
        inset_frames: list[tuple[int, int, int, int]] = []
        used_frames: set[int] = set()
        for cell in leaves:
            cell_box = (cell[0], cell[1], cell[2] - cell[0], cell[3] - cell[1])
            cell_area = max(1, box_area(cell_box))
            box = _content_box(rgb, cell, settings)
            chosen = None
            chosen_area = 0
            for index, frame in enumerate(frames):
                if containment(frame, cell_box) < 0.93:
                    continue
                area = box_area(frame)
                if area >= 0.55 * cell_area and area > chosen_area:
                    chosen, chosen_area = frame, area
                elif 0.06 * cell_area <= area <= 0.45 * cell_area:
                    inset_frames.append(frame)
                    used_frames.add(index)
            if chosen is not None:
                box = chosen
                for index, frame in enumerate(frames):
                    if frame == chosen:
                        used_frames.add(index)
            candidates.append(self._candidate(
                page_id, box, cell, settings, gray, h_runs, gutter_rows, frames=None,
                method="classical-gutter+frame" if chosen else "classical-gutter",
            ))

        for frame in inset_frames:
            candidates.append(self._candidate(
                page_id, frame, frame, settings, gray, h_runs, gutter_rows, frames=None,
                method="classical-frame-inset", kind=PanelKind.INSET,
            ))

        # Frames only refine or subdivide the layout cells found from gutters.
        # A frame that matches no cell is artwork, not a panel: adding it was
        # the main source of junk crops on dense manga art.

        candidates = _deduplicate(candidates, settings, width, height)
        _mark_relationships(candidates, width, height)

        # Refine polygon boundaries (diagonal / curved panel edges) on the preview.
        for panel in candidates:
            poly, confidence = _polygon_for(rgb, panel.box, settings)
            if poly:
                panel.polygon = poly
                panel.boundary_confidence = max(panel.boundary_confidence, confidence)

        return DetectorResult(
            panels=candidates,
            bubbles=bubbles,
            gutter_rows=h_runs,
            gutter_cols=[],
            notes=warns,
        )

    # ------------------------------------------------------------------ helpers
    def _candidate(
        self, page_id, box, cell, settings, gray, h_runs, gutter_rows, *, frames,
        method, kind=None,
    ) -> PanelCandidate:
        height, width = gray.shape
        x, y, w, h = box
        supports = []
        for side, coordinate in (("left", x), ("right", x + w), ("top", y), ("bottom", y + h)):
            supports.append(_side_support(coordinate, side, h_runs, width, height))
        support = sum(supports) / 4.0
        area_ratio = box_area(box) / float(width * height)
        frame_support = 1.0 if "frame" in method else 0.0
        confidence = 0.50 + 0.30 * support + 0.12 * frame_support + 0.08 * min(1.0, area_ratio * 6)
        confidence = float(np.clip(confidence, 0.05, 0.99))
        if kind is None:
            kind = _kind_of(box, width, height, area_ratio)
        return PanelCandidate(
            id=f"{page_id}:p{len(gutter_rows)}-{x}-{y}" if False else f"{page_id}:{x}:{y}:{w}:{h}",
            box=(int(x), int(y), int(w), int(h)),
            detection_confidence=round(confidence, 4),
            boundary_confidence=round(float(np.clip(support, 0, 1)), 4),
            panel_kind=kind,
            detection_method=method,
            evidence={"cell": list(map(int, cell)), "side_support": [round(s, 3) for s in supports]},
        )


# --------------------------------------------------------------------------- gutter finding
def _page_background(gray: np.ndarray) -> float:
    band = max(2, min(gray.shape[-1], gray.shape[0]) // 100)
    border = np.concatenate([
        gray[:band, :].reshape(-1), gray[-band:, :].reshape(-1),
        gray[:, :band].reshape(-1), gray[:, -band:].reshape(-1),
    ])
    return float(np.median(border))


def _uniform_runs(
    values: np.ndarray,
    colors: np.ndarray,
    edges: np.ndarray,
    *,
    settings: CieSettings,
    background: float,
    margin_color: float,
    length: int,
    bubbles: np.ndarray | None,
    vertical: bool,
) -> list[tuple[int, int]]:
    """Rows (axis=1) or columns (axis=0) that look like plain gutter."""
    uniform = values >= settings.gutter_uniformity
    flat = edges <= 0.020
    candidate = uniform & flat

    # A run also breaks when the colour changes: a flat fill next to a real
    # gutter must never be merged with it into one rejected band.
    runs: list[tuple[int, int]] = []
    index = 0
    while index < candidate.shape[0]:
        if not candidate[index]:
            index += 1
            continue
        start = index
        gap = 0
        last_color = float(colors[index])
        while index < candidate.shape[0]:
            if candidate[index]:
                if abs(float(colors[index]) - last_color) > 14.0:
                    break
                last_color = float(colors[index])
                gap = 0
            else:
                gap += 1
                if gap > 2:
                    break
            index += 1
        end = index - gap
        if end > start:
            runs.append((start, end))

    accepted: list[tuple[int, int]] = []
    median_edge = float(np.median(edges)) if edges.size else 0.0
    for start, end in runs:
        if end - start < 3:
            continue
        colors_slice = colors[start:end]
        core_color = float(np.median(colors_slice))
        close = np.abs(colors_slice.astype(np.float32) - core_color) <= 12.0
        if close.mean() < 0.80:
            continue
        first = int(np.argmax(close))
        last = int(len(close) - 1 - np.argmax(close[::-1]))
        start, end = start + first, start + last + 1
        length_px = end - start
        if length_px < settings.min_gutter_px:
            continue
        if bubbles is not None:
            if vertical:
                overlap = (bubbles[:, start:end] > 127).mean() if end > start else 1.0
            else:
                overlap = (bubbles[start:end, :] > 127).mean() if end > start else 1.0
            # A gutter that would slice through a balloon is not used; a balloon
            # sitting wholly in a plain band keeps the band intact.
            if overlap > 0.02:
                continue

        bg_match = abs(core_color - background) <= 38.0
        margin_match = abs(core_color - margin_color) <= 24.0
        if bg_match or margin_match:
            accepted.append((int(start), int(end)))
            continue

        # A different-coloured band (a scene-break gutter) must be wide and
        # sandwiched between genuinely detailed artwork, not a flat fill.
        window = 24
        above = edges[max(0, start - window):start]
        below = edges[end:min(edges.shape[0], end + window)]
        bounded = (above.size > 0 and below.size > 0 and
                   float(np.mean(above)) > max(0.055, 4.0 * median_edge) and
                   float(np.mean(below)) > max(0.055, 4.0 * median_edge))
        support = max(1, min(length, 2 * length_px))
        detail_above = float(np.mean(edges[max(0, start - support):start])) if start > 0 else 0.0
        detail_below = float(np.mean(edges[end:min(edges.shape[0], end + support)])) if end < edges.shape[0] else 0.0
        if (bounded and length_px >= 0.08 * max(1, length)
                and detail_above >= 0.06 and detail_below >= 0.06):
            accepted.append((int(start), int(end)))
    return accepted


def _gutter_runs(
    gray: np.ndarray,
    *,
    axis: int,
    settings: CieSettings,
    background: float,
    bubble: np.ndarray,
) -> list[tuple[int, int]]:
    tolerance = settings.gutter_tolerance
    height, width = gray.shape
    patch = max(2, int(min(height, width) * 0.01))
    corners = np.concatenate([
        gray[:patch, :patch].reshape(-1), gray[:patch, -patch:].reshape(-1),
        gray[-patch:, :patch].reshape(-1), gray[-patch:, -patch:].reshape(-1),
    ])
    margin_color = float(np.median(corners))
    if axis == 1:
        median = np.median(gray, axis=1)
        deviation = np.abs(gray.astype(np.int16) - median[:, None].astype(np.int16))
        uniformity = (deviation <= tolerance).mean(axis=1)
        edges = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)).mean(axis=1) / 255.0
        return _uniform_runs(uniformity, median, edges, settings=settings, background=background,
                             margin_color=margin_color, length=height, bubbles=bubble, vertical=False)
    median = np.median(gray, axis=0)
    deviation = np.abs(gray.astype(np.int16) - median[None, :].astype(np.int16))
    uniformity = (deviation <= tolerance).mean(axis=0)
    edges = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)).mean(axis=0) / 255.0
    return _uniform_runs(uniformity, median, edges, settings=settings, background=background,
                         margin_color=margin_color, length=width, bubbles=bubble, vertical=True)


def _cut(
    rgb: np.ndarray,
    gray: np.ndarray,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    settings: CieSettings,
    bubble: np.ndarray,
    background: float,
    frames: list[tuple[int, int, int, int]],
    depth: int,
) -> list[tuple[int, int, int, int]]:
    """Recursive XY-cut. Cells always meet at gutters, never at invented edges."""
    if depth > 8:
        return [(x0, y0, x1, y1)]
    region = gray[y0:y1, x0:x1]
    area = (x1 - x0) * (y1 - y0)
    if region.size == 0 or area < (settings.min_panel_side_px ** 2):
        return []

    min_side_h = max(12, int(settings.min_panel_side_px * 0.5))
    row_runs = _gutter_runs(region, axis=1, settings=settings, background=background,
                            bubble=bubble[y0:y1, x0:x1])
    row_runs = [(a, b) for a, b in row_runs
                if b - a >= min_side_h and not _inside_frame(y0 + a, y0 + b, frames, vertical=False)]
    if row_runs:
        cells = []
        cursor = 0
        for start, end in row_runs:
            if start - cursor >= settings.min_panel_side_px:
                cells.append((x0, y0 + cursor, x1, y0 + start))
            cursor = max(cursor, end)
        if region.shape[0] - cursor >= settings.min_panel_side_px:
            cells.append((x0, y0 + cursor, x1, y1))
        if len(cells) >= 2:
            out: list[tuple[int, int, int, int]] = []
            for cell in cells:
                out.extend(_cut(rgb, gray, *cell, settings, bubble, background, frames, depth + 1))
            return out
        # one cell means the run was noise; fall through to a vertical attempt
        if len(cells) == 1 and cells[0] == (x0, y0, x1, y1):
            pass

    col_runs = _gutter_runs(region, axis=0, settings=settings, background=background,
                            bubble=bubble[y0:y1, x0:x1])
    col_runs = [(a, b) for a, b in col_runs
                if b - a >= max(8, int(settings.min_panel_side_px * 0.4))
                and not _inside_frame(x0 + a, x0 + b, frames, vertical=True)]
    if col_runs:
        cells = []
        cursor = 0
        for start, end in col_runs:
            if start - cursor >= settings.min_panel_side_px:
                cells.append((x0 + cursor, y0, x0 + start, y1))
            cursor = max(cursor, end)
        if region.shape[1] - cursor >= settings.min_panel_side_px:
            cells.append((x0 + cursor, y0, x1, y1))
        if len(cells) >= 2:
            out = []
            for cell in cells:
                out.extend(_cut(rgb, gray, *cell, settings, bubble, background, frames, depth + 1))
            return out

    return [(x0, y0, x1, y1)]


# --------------------------------------------------------------------------- parts
def _inside_frame(start: int, end: int, frames: list[tuple[int, int, int, int]], *, vertical: bool) -> bool:
    for x, y, w, h in frames:
        low, high = (x, x + w) if vertical else (y, y + h)
        # strictly inside: a gutter that touches a frame edge is the gap between panels
        if low + 2 <= start and end <= high - 2:
            return True
    return False


def _content_box(rgb: np.ndarray, cell: tuple[int, int, int, int], settings: CieSettings) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = cell
    cell_rgb = rgb[y0:y1, x0:x1]
    if cell_rgb.size == 0:
        return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))
    gray = cv2.cvtColor(cell_rgb, cv2.COLOR_RGB2GRAY)
    background = float(np.median(gray))
    deviation = np.abs(gray.astype(np.int16) - int(background))
    content = deviation > settings.gutter_tolerance
    content = cv2.morphologyEx(content.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    rows = np.where(content.mean(axis=1) > 0.004)[0]
    cols = np.where(content.mean(axis=0) > 0.004)[0]
    full = (x0, y0, max(1, x1 - x0), max(1, y1 - y0))
    if rows.size == 0 or cols.size == 0:
        return full
    box = (x0 + int(cols[0]), y0 + int(rows[0]),
           int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))
    if box_area(box) < 0.35 * box_area(full):
        return full
    # Keep 2 px of the frame edge so a border is never shaved off.
    return (max(x0, box[0] - 2), max(y0, box[1] - 2),
            min(x1, box[0] + box[2] + 2) - max(x0, box[0] - 2),
            min(y1, box[1] + box[3] + 2) - max(y0, box[1] - 2))


def _frame_quads(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    height, width = gray.shape
    scale = min(1.0, 2400.0 / max(height, width))
    if scale < 1.0:
        small = cv2.resize(gray, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    else:
        small = gray
    blurred = cv2.GaussianBlur(small, (3, 3), 0)
    edges = cv2.Canny(blurred, 40, 130)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    page_area = float(small.shape[0] * small.shape[1])
    found: list[tuple[int, int, int, int]] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 0.0012 * page_area or area > 0.97 * page_area:
            continue
        perimeter = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
        if len(approx) != 4:
            continue
        if not cv2.isContourConvex(approx):
            continue
        x, y, w, h = cv2.boundingRect(approx)
        if w < 20 or h < 20:
            continue
        if area / float(w * h) < 0.90:
            continue
        # A panel frame is an axis-aligned rectangle. Diagonal/curved panel
        # edges are refined later from the artwork, not guessed here.
        points = approx.reshape(-1, 2)
        inset_x = w * 0.03 + 1
        inset_y = h * 0.03 + 1
        square = all(
            (abs(px - x) <= inset_x or abs(px - (x + w)) <= inset_x)
            and (abs(py - y) <= inset_y or abs(py - (y + h)) <= inset_y)
            for px, py in points
        )
        if not square:
            continue
        found.append((int(x / scale), int(y / scale), int(w / scale + 0.5), int(h / scale + 0.5)))
    # Largest first; drop near-duplicates.
    found.sort(key=box_area, reverse=True)
    unique: list[tuple[int, int, int, int]] = []
    for box in found:
        if all(iou(box, other) < 0.82 for other in unique):
            unique.append(box)
    return unique


def _side_support(coordinate: int, side: str, runs: list[tuple[int, int]], width: int, height: int) -> float:
    if side in ("left", "top") and coordinate <= 2:
        return 0.9
    if side in ("right", "bottom") and coordinate >= (width if side == "right" else height) - 2:
        return 0.9
    for start, end in runs:
        if start - 3 <= coordinate <= end + 3:
            return 1.0
    return 0.45


def _kind_of(box, width, height, area_ratio: float) -> PanelKind:
    x, y, w, h = box
    if w >= 0.9 * width and h >= 0.9 * height:
        return PanelKind.SPLASH
    if w >= 0.85 * width:
        return PanelKind.FULL_WIDTH if h < 0.85 * height else PanelKind.BORDERLESS
    if area_ratio >= 0.55:
        return PanelKind.BORDERLESS
    return PanelKind.STANDARD


def _deduplicate(
    candidates: list[PanelCandidate], settings: CieSettings, width: int, height: int
) -> list[PanelCandidate]:
    candidates = sorted(candidates, key=lambda p: p.area, reverse=True)
    kept: list[PanelCandidate] = []
    for candidate in candidates:
        duplicate = False
        for accepted in kept:
            overlap = iou(candidate.box, accepted.box)
            inside = containment(candidate.box, accepted.box)
            if overlap >= settings.duplicate_iou:
                duplicate = True
                break
            if inside >= 0.90 and candidate.area < settings.inset_area_ratio * accepted.area:
                candidate.panel_kind = PanelKind.INSET
                accepted.evidence["contains_inset"] = candidate.id
                candidate.evidence["parent"] = accepted.id
                kept.append(candidate)
                duplicate = True  # appended already
                break
            if inside >= 0.96 and candidate.area >= settings.inset_area_ratio * accepted.area:
                duplicate = True
                break
        if not duplicate:
            kept.append(candidate)
    kept = [p for p in kept if p.area >= settings.min_panel_area_ratio * width * height]
    # stable ids: sequence assigned later; keep geometry-based id unique
    return kept


def _mark_relationships(candidates: list[PanelCandidate], width: int, height: int) -> None:
    for i, a in enumerate(candidates):
        for j, b in enumerate(candidates):
            if i >= j:
                continue
            overlap = iou(a.box, b.box)
            if 0.02 < overlap < 0.55:
                if a.panel_kind is PanelKind.STANDARD:
                    a.panel_kind = PanelKind.OVERLAPPING
                if b.panel_kind is PanelKind.STANDARD:
                    b.panel_kind = PanelKind.OVERLAPPING


def _polygon_for(rgb: np.ndarray, box, settings: CieSettings) -> tuple[list[tuple[int, int]] | None, float]:
    x, y, w, h = box
    height, width = rgb.shape[:2]
    pad = 4
    expanded = (max(0, x - pad), max(0, y - pad),
                min(width, x + w + pad) - max(0, x - pad),
                min(height, y + h + pad) - max(0, y - pad))
    polygon, confidence = refine_polygon_from_rgb(
        rgb, expanded, epsilon_ratio=settings.polygon_simplify_ratio
    )
    if not polygon:
        return None, 0.0
    # A near-rectangle adds nothing over the box.
    xs = {p[0] for p in polygon}
    ys = {p[1] for p in polygon}
    if len(xs) <= 2 and len(ys) <= 2:
        return None, 0.0
    max_deviation = 0
    for px, py in polygon:
        max_deviation = max(
            max_deviation, abs(px - x), abs(px - (x + w)), abs(py - y), abs(py - (y + h)),
        )
    if max_deviation <= 3:
        return None, 0.0
    return normalize_polygon(polygon), confidence


detector = ClassicalPanelDetector()
register(detector)
