"""Pure geometry and OpenCV refinement helpers (no model, no I/O)."""
from __future__ import annotations

import math

import cv2
import numpy as np

from .types import BBox, Bubble, PanelCandidate, Point
from .transforms import box_intersection


def iou(a: BBox, b: BBox) -> float:
    inter = box_intersection(a, b)
    if inter <= 0:
        return 0.0
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / float(union) if union > 0 else 0.0


def containment(inner: BBox, outer: BBox) -> float:
    inter = box_intersection(inner, outer)
    area = inner[2] * inner[3]
    return inter / float(area) if area > 0 else 0.0


def box_area(box: BBox) -> int:
    return max(0, box[2]) * max(0, box[3])


def expand_box(box: BBox, pad: int, width: int, height: int) -> BBox:
    x, y, w, h = box
    x = max(0, x - pad)
    y = max(0, y - pad)
    w = max(1, min(width - x, w + 2 * pad))
    h = max(1, min(height - y, h + 2 * pad))
    return (x, y, w, h)


def polygon_area(points: list[Point]) -> float:
    if len(points) < 3:
        return 0.0
    area = 0.0
    for i in range(len(points)):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % len(points)]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def polygon_is_convex(points: list[Point]) -> bool:
    if len(points) < 4:
        return True
    sign = 0
    count = len(points)
    for i in range(count):
        ax, ay = points[i]
        bx, by = points[(i + 1) % count]
        cx, cy = points[(i + 2) % count]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if cross != 0:
            current = 1 if cross > 0 else -1
            if sign == 0:
                sign = current
            elif current != sign:
                return False
    return True


def polygon_contains(points: list[Point], x: float, y: float) -> bool:
    inside = False
    count = len(points)
    for i in range(count):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % count]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-9) + x1):
            inside = not inside
    return inside


def normalize_polygon(points: list[Point]) -> list[Point]:
    if len(points) < 3:
        return []
    if points[0] == points[-1]:
        points = points[:-1]
    return [(int(round(x)), int(round(y))) for x, y in points]


def mask_from_polygon(points: list[Point], width: int, height: int, offset: tuple[int, int] = (0, 0)) -> np.ndarray:
    """Solid (0/255) mask; no anti-aliasing so pixels map exactly."""
    mask = np.zeros((max(1, height), max(1, width)), np.uint8)
    if len(points) < 3:
        return mask
    local = np.array([[int(px - offset[0]), int(py - offset[1])] for px, py in points], dtype=np.int32)
    cv2.fillPoly(mask, [local], 255, lineType=cv2.LINE_8)
    return mask


def mask_to_polygon(mask: np.ndarray, epsilon_ratio: float = 0.012, max_points: int = 24) -> list[Point]:
    """Largest external contour of a binary mask, simplified to a polygon."""
    contours, _ = cv2.findContours((mask > 127).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) <= 0:
        return []
    perimeter = cv2.arcLength(contour, True)
    for attempt in range(6):
        epsilon = max(1.0, epsilon_ratio * perimeter * (1.0 + attempt))
        approx = cv2.approxPolyDP(contour, epsilon, True)
        if 3 <= len(approx) <= max_points:
            return normalize_polygon([tuple(map(int, p[0])) for p in approx])
    approx = cv2.approxPolyDP(contour, max(1.0, epsilon_ratio * perimeter * 4), True)
    if len(approx) > max_points:
        # Keep a stable, evenly spaced subset of the contour.
        step = max(1, len(approx) // max_points)
        approx = approx[::step][:max_points]
    return normalize_polygon([tuple(map(int, p[0])) for p in approx]) if len(approx) >= 3 else []


def polygon_fidelity(polygon: list[Point], box: BBox) -> float:
    """How much of the box polygon covers. <1 means concave/curved trimming."""
    area = polygon_area(polygon)
    box_area_ = box_area(box)
    return min(1.0, area / float(box_area_)) if box_area_ else 0.0


def refine_polygon_from_rgb(
    rgb: np.ndarray,
    box: BBox,
    *,
    background_tolerance: int = 16,
    epsilon_ratio: float = 0.012,
    min_fidelity: float = 0.88,
) -> tuple[list[Point] | None, float]:
    """Trace the panel's non-background region inside an expanded box.

    Only used when the traced shape is convex-ish and fills most of the box, so
    a layout region is never replaced by a semantic object mask. Returns the
    polygon and a boundary confidence.
    """
    x, y, w, h = box
    if w < 8 or h < 8:
        return None, 0.0
    region = rgb[y:y + h, x:x + w]
    if region.size == 0:
        return None, 0.0
    gray = cv2.cvtColor(region, cv2.COLOR_RGB2GRAY)
    border = np.concatenate([
        gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1],
    ])
    background = float(np.median(border))
    deviation = np.abs(gray.astype(np.float32) - background)
    content = (deviation > background_tolerance).astype(np.uint8) * 255
    content = cv2.morphologyEx(content, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    # An inset/overlay inside the panel must not punch a hole in the layout region.
    content = cv2.morphologyEx(content, cv2.MORPH_CLOSE, np.ones((max(3, w // 12), max(3, h // 12)), np.uint8))
    contours, _ = cv2.findContours(content, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, 0.0
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < 0.55 * w * h:
        return None, 0.0
    perimeter = cv2.arcLength(contour, True)
    approx = cv2.approxPolyDP(contour, max(1.0, epsilon_ratio * perimeter), True)
    polygon = normalize_polygon([(int(px + x), int(py + y)) for px, py in approx.reshape(-1, 2)])
    if len(polygon) < 4 or len(polygon) > 12 or not polygon_is_convex(polygon):
        return None, 0.0
    fidelity = polygon_fidelity(polygon, (x, y, w, h))
    if fidelity < min_fidelity:
        return None, 0.0
    # Confidence: closeness to the box shape plus the traced coverage.
    confidence = round(min(0.97, 0.55 + 0.45 * fidelity), 4)
    return polygon, confidence


def snap_box_to_gutters(
    box: BBox,
    *,
    gutter_rows: list[tuple[int, int]],
    gutter_cols: list[tuple[int, int]],
    page_width: int,
    page_height: int,
    max_expand: int,
) -> BBox:
    """Grow a detection outward to its surrounding gutter (never shrink into art)."""
    x, y, w, h = box
    right, bottom = x + w, y + h

    for start, end in gutter_cols:
        mid = (start + end) // 2
        if x - max_expand <= end <= x + 2:
            x = min(x, mid)
        if right - 2 <= start <= right + max_expand:
            right = max(right, mid)
    for start, end in gutter_rows:
        mid = (start + end) // 2
        if y - max_expand <= end <= y + 2:
            y = min(y, mid)
        if bottom - 2 <= start <= bottom + max_expand:
            bottom = max(bottom, mid)

    x = max(0, int(x))
    y = max(0, int(y))
    right = min(page_width, int(right))
    bottom = min(page_height, int(bottom))
    return (x, y, max(1, right - x), max(1, bottom - y))


def angle_of(line: tuple[int, int, int, int]) -> float:
    x1, y1, x2, y2 = line
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


def bubble_extraction_boxes(
    panels: list[PanelCandidate],
    bubbles: list[Bubble],
    width: int,
    height: int,
    *,
    max_growth: float = 0.9,
    max_neighbor_gain: float = 0.10,
) -> dict[str, BBox]:
    """Extraction boundary that keeps a sliced balloon whole.

    The detection boundary stays where the layout says it is (that is what the
    benchmark scores); the *crop* is grown just enough to include a balloon the
    boundary crosses, bounded so it cannot steal a neighbouring panel. Returns
    the panels whose extraction boundary differs.
    """
    result: dict[str, BBox] = {}
    for panel in panels:
        original = panel.box
        x, y, w, h = original
        grew = 0
        for _ in range(4):
            changed = False
            for bubble in bubbles:
                bx, by, bw, bh = bubble.box
                if bw <= 0 or bh <= 0:
                    continue
                inter = box_intersection((x, y, w, h), (bx, by, bw, bh))
                share = inter / float(max(1, bw * bh))
                if not (0.10 < share < 0.98):
                    continue
                nx, ny = min(x, bx), min(y, by)
                nx2, ny2 = max(x + w, bx + bw), max(y + h, by + bh)
                nw, nh = nx2 - nx, ny2 - ny
                if (nw - w) > max_growth * max(1, w) or (nh - h) > max_growth * max(1, h):
                    continue
                candidate = (max(0, nx), max(0, ny), min(width, nx2) - max(0, nx), min(height, ny2) - max(0, ny))
                if any(
                    other is not panel
                    and box_intersection(candidate, other.box) - box_intersection(original, other.box)
                    > max_neighbor_gain * max(1, other.box[2] * other.box[3])
                    for other in panels
                ):
                    continue
                x, y, w, h = candidate
                grew += 1
                changed = True
            if not changed:
                break
        if grew:
            result[panel.id] = (x, y, w, h)
            panel.evidence["bubbles_included"] = grew
            panel.boundary_confidence = min(1.0, panel.boundary_confidence + 0.05)
    return result
