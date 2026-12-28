"""Generic story-panel filtering and outer blank-margin trimming for CIE.

Applies pixel-based, title-agnostic rules before panels enter a recap video:
- Trim blank white/floating-gutter bands around panel edges (never touching interior art).
- Exclude cover/outro promo & credit cards (first/last 2 panels matching RT-DETR promo or OCR).
- Exclude blank / bubble-only panels with little or no scene artwork.
- Exclude pure speed-line / monotone transition fillers with no subject.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import cv2
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class PanelFilterDecision:
    exclude: bool
    reason: str
    metrics: dict[str, float]


def _white_mask(rgb: np.ndarray, *, white_thresh: int = 232, sat_thresh: int = 28) -> np.ndarray:
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return (hsv[:, :, 1] < sat_thresh) & (hsv[:, :, 2] > white_thresh)


def trim_outer_blank_margins(
    image: Image.Image,
    *,
    white_thresh: int = 232,
    sat_thresh: int = 28,
    band_frac: float = 0.78,
    max_trim_ratio: float = 0.60,
    pad: int = 2,
) -> Image.Image:
    """Remove outer near-white margin bands (e.g. blank space around external speech bubbles).

    Stops as soon as a row/column has real artwork content (< ``band_frac`` near-white pixels),
    so interior bubbles and bright highlights inside a frame remain untouched.
    """
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    h, w = rgb.shape[:2]
    if h < 16 or w < 16:
        return image
    white = _white_mask(rgb, white_thresh=white_thresh, sat_thresh=sat_thresh)
    row_white = white.mean(axis=1)
    col_white = white.mean(axis=0)

    max_y = int(h * max_trim_ratio)
    max_x = int(w * max_trim_ratio)

    top = 0
    while top < max_y and row_white[top] >= band_frac:
        top += 1
    bottom = h
    while (h - bottom) < max_y and row_white[bottom - 1] >= band_frac:
        bottom -= 1
    left = 0
    while left < max_x and col_white[left] >= band_frac:
        left += 1
    right = w
    while (w - right) < max_x and col_white[right - 1] >= band_frac:
        right -= 1

    # Add a tiny breath margin if trimmed, without exceeding original bounds.
    if top > 0:
        top = max(0, top - pad)
    if bottom < h:
        bottom = min(h, bottom + pad)
    if left > 0:
        left = max(0, left - pad)
    if right < w:
        right = min(w, right + pad)

    if (bottom - top) < 32 or (right - left) < 32:
        return image
    if top == 0 and bottom == h and left == 0 and right == w:
        return image
    return image.crop((left, top, right, bottom))


def compute_panel_art_metrics(image: Image.Image) -> dict[str, float]:
    """Compute generic visual-content ratios for a cropped panel."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    h, w = rgb.shape[:2]
    # Downscale huge strips only for fast metric calculation (keeps ratios invariant).
    max_side = 960
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        rgb = cv2.resize(rgb, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)

    white_frac = float(np.mean((hsv[:, :, 1] < 25) & (hsv[:, :, 2] > 235)))
    color_frac = float(np.mean(hsv[:, :, 1] > 35))
    gx = float(np.mean(np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))))
    gy = float(np.mean(np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))))
    dir_ratio = max(gx / max(0.1, gy), gy / max(0.1, gx))
    return {
        "width": float(w),
        "height": float(h),
        "aspect": round(w / max(1.0, float(h)), 3),
        "white_frac": round(white_frac, 3),
        "color_frac": round(color_frac, 3),
        "gx": round(gx, 2),
        "gy": round(gy, 2),
        "dir_ratio": round(dir_ratio, 2),
    }


def classify_non_story_panel(
    image: Image.Image,
    *,
    seq: int = 1,
    total_panels: int = 1,
    promo_hits: Iterable[dict] | None = None,
    ocr_text: str | None = None,
    promo_labels: Iterable[str] | None = None,
    edge_window: int = 2,
) -> PanelFilterDecision:
    """Decide whether a panel crop should be excluded from story video output."""
    metrics = compute_panel_art_metrics(image)
    w, h, ar = metrics["width"], metrics["height"], metrics["aspect"]

    # 1. Cover / ending promotional splash cards (checked only at chapter edges so
    #    mid-chapter story panels bearing small corner watermarks are never dropped).
    is_edge = seq <= edge_window or seq > max(0, total_panels - edge_window)
    if is_edge:
        hits = list(promo_hits or [])
        if any(float(hit.get("confidence", 0.0)) >= 0.70 and float(hit.get("area_share", 0.0)) >= 0.03 for hit in hits):
            kind = "cover_promo" if seq <= edge_window else "outro_promo"
            return PanelFilterDecision(True, kind, metrics)
        if ocr_text and ocr_text.strip():
            from engine.imaging.content_cleanup import is_promo_text, load_rules
            labels = list(promo_labels) if promo_labels is not None else load_rules().labels
            if is_promo_text(ocr_text, labels):
                kind = "cover_promo" if seq <= edge_window else "outro_promo"
                return PanelFilterDecision(True, kind, metrics)

    # 2. Pure speed-line / monotone transition fillers (extreme 1D gradient anisotropy).
    if metrics["dir_ratio"] >= 4.0 and metrics["color_frac"] < 0.60:
        return PanelFilterDecision(True, "speedline_filler", metrics)

    # 3. Blank or speech-bubble-only panels without meaningful scene artwork.
    if metrics["white_frac"] >= 0.55 and metrics["color_frac"] <= 0.25:
        return PanelFilterDecision(True, "bubble_only_or_blank", metrics)

    # 4. Tiny or extreme slivers with unusable framing.
    if min(w, h) < 120 or ar < 0.12 or ar > 6.0:
        return PanelFilterDecision(True, "tiny_or_extreme_sliver", metrics)

    return PanelFilterDecision(False, "story_panel", metrics)
