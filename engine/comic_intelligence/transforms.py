"""Coordinate mapping helpers. No transform may lose the original pixels."""
from __future__ import annotations

from .types import BBox, Point, Transform


def fit_transform(source_width: int, source_height: int, max_side: int) -> tuple[Transform, int, int]:
    """Return a transform for a preview whose longest side is ``max_side``.

    The preview is never larger than the source: if the source already fits,
    the returned transform is the identity.
    """
    if source_width <= 0 or source_height <= 0:
        raise ValueError("source dimensions must be positive")
    longest = max(source_width, source_height)
    scale = min(1.0, float(max_side) / float(longest))
    out_w = max(1, int(round(source_width * scale)))
    out_h = max(1, int(round(source_height * scale)))
    transform = Transform(
        scale_x=out_w / float(source_width),
        scale_y=out_h / float(source_height),
        source_width=source_width,
        source_height=source_height,
    )
    return transform, out_w, out_h


def clamp_box(box: BBox, width: int, height: int, padding: int = 0) -> BBox:
    x, y, w, h = [int(round(v)) for v in box]
    x -= padding
    y -= padding
    w += padding * 2
    h += padding * 2
    x = max(0, min(x, max(0, width - 1)))
    y = max(0, min(y, max(0, height - 1)))
    w = max(1, min(w, width - x))
    h = max(1, min(h, height - y))
    return (x, y, w, h)


def clamp_polygon(points: list[Point], width: int, height: int) -> list[Point]:
    result: list[Point] = []
    for px, py in points:
        result.append((max(0, min(int(round(px)), width - 1)), max(0, min(int(round(py)), height - 1))))
    return result


def box_intersection(a: BBox, b: BBox) -> int:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    return ix * iy


def box_union(a: BBox, b: BBox) -> BBox:
    x0 = min(a[0], b[0])
    y0 = min(a[1], b[1])
    x1 = max(a[0] + a[2], b[0] + b[2])
    y1 = max(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0)


def merge_boxes(boxes: list[BBox]) -> BBox:
    if not boxes:
        raise ValueError("no boxes to merge")
    result = boxes[0]
    for box in boxes[1:]:
        result = box_union(result, box)
    return result
