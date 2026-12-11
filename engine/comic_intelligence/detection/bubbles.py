"""Speech-bubble and caption detection kept independent from panels."""
from __future__ import annotations

import cv2
import numpy as np

from ..types import Bubble


def detect_bubbles(rgb: np.ndarray, *, max_bubbles: int = 400) -> list[Bubble]:
    """Find bright outlined balloons and white caption boxes.

    Deliberately conservative: a false bubble never removes a panel, it only
    protects a gutter and informs QA, so the cost of a miss is a weaker signal.
    """
    if rgb.size == 0:
        return []
    height, width = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    page_area = float(width * height)

    bright = (gray >= 238).astype(np.uint8) * 255
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

    count, labels, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=8)
    bubbles: list[Bubble] = []
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        if area < 0.0002 * page_area or area > 0.08 * page_area:
            continue
        if w < 12 or h < 10 or w > 0.95 * width:
            continue
        aspect = w / float(max(1, h))
        if aspect > 6.0 or aspect < 1 / 6.0:
            continue
        fill = area / float(max(1, w * h))
        if fill < 0.42:
            continue
        # A balloon has a darker outline just outside its bright interior.
        x0, y0 = max(0, x - 3), max(0, y - 3)
        x1, y1 = min(width, x + w + 3), min(height, y + h + 3)
        patch = gray[y0:y1, x0:x1]
        ring_mask = np.ones_like(patch, bool)
        ring_mask[y - y0:y - y0 + h, x - x0:x - x0 + w] = False
        ring = patch[ring_mask]
        if ring.size and float(np.median(ring)) > 238:
            continue
        bubbles.append(Bubble((int(x), int(y), int(w), int(h)), confidence=0.62, kind="bubble"))
        if len(bubbles) >= max_bubbles:
            break
    return bubbles


def bubble_mask(bubbles: list[Bubble], width: int, height: int, grow: int = 3) -> np.ndarray:
    mask = np.zeros((height, width), np.uint8)
    for bubble in bubbles:
        x, y, w, h = bubble.box
        cv2.rectangle(mask, (max(0, x - grow), max(0, y - grow)),
                      (min(width - 1, x + w + grow), min(height - 1, y + h + grow)), 255, -1)
    return mask


def bubble_integrity(
    bubble: Bubble,
    panel_box: tuple[int, int, int, int],
) -> float:
    """1.0 when the balloon is wholly inside or wholly outside the crop."""
    bx, by, bw, bh = bubble.box
    px, py, pw, ph = panel_box
    inter_w = max(0, min(bx + bw, px + pw) - max(bx, px))
    inter_h = max(0, min(by + bh, py + ph) - max(by, py))
    inter = inter_w * inter_h
    area = max(1, bw * bh)
    inside = inter / float(area)
    if inside <= 0.02 or inside >= 0.98:
        return 1.0
    # A balloon straddling the boundary loses the part outside; report the loss.
    return round(float(np.clip(1.0 - min(inside, 1.0 - inside), 0.0, 1.0)), 4)
