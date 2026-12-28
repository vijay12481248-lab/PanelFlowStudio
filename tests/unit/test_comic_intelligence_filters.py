"""Unit tests for CIE generic white-margin trimming and non-story panel filtering."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from engine.comic_intelligence.filters import (
    classify_non_story_panel,
    trim_outer_blank_margins,
)


def _art_panel(w: int = 600, h: int = 600, top_white: int = 0, bot_white: int = 0) -> Image.Image:
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    y0, y1 = top_white, h - bot_white
    draw.rectangle([0, y0, w, y1], fill=(55, 85, 130))
    # Give the artwork realistic horizontal + vertical variation (character silhouette + strokes).
    draw.ellipse([w // 4, y0 + 20, 3 * w // 4, max(y0 + 30, y1 - 20)], fill=(215, 165, 125), outline=(20, 20, 20), width=4)
    draw.rectangle([w // 3, y0 + 40, 2 * w // 3, min(y1, y0 + 90)], fill=(40, 40, 50))
    return img


def test_trim_outer_blank_margins_removes_white_bubble_bands():
    img = _art_panel(600, 900, top_white=220, bot_white=0)
    # Place a small white speech bubble with thin outline in the white top margin.
    draw = ImageDraw.Draw(img)
    draw.ellipse([220, 40, 380, 180], fill=(255, 255, 255), outline=(0, 0, 0), width=3)
    trimmed = trim_outer_blank_margins(img)
    assert trimmed.height < img.height - 190
    assert trimmed.width == 600


def test_trim_outer_blank_margins_preserves_full_bleed_story_panel():
    img = _art_panel(600, 600, top_white=0, bot_white=0)
    trimmed = trim_outer_blank_margins(img)
    assert trimmed.size == img.size


def test_filter_excludes_cover_and_outro_promo_only_at_edges():
    art = _art_panel(600, 600)
    hit = [{"confidence": 0.96, "area_share": 0.05}]
    assert classify_non_story_panel(art, seq=1, total_panels=40, promo_hits=hit).exclude is True
    assert classify_non_story_panel(art, seq=1, total_panels=40, promo_hits=hit).reason == "cover_promo"
    assert classify_non_story_panel(art, seq=40, total_panels=40, promo_hits=hit).reason == "outro_promo"
    # Mid-chapter story panel is NOT excluded just for a promo hit/watermark.
    assert classify_non_story_panel(art, seq=15, total_panels=40, promo_hits=hit).exclude is False


def test_filter_excludes_speedline_filler():
    arr = np.zeros((800, 600, 3), dtype=np.uint8)
    for x in range(0, 600, 8):
        arr[:, x : x + 3] = 240
    filler = Image.fromarray(arr)
    dec = classify_non_story_panel(filler, seq=10, total_panels=40)
    assert dec.exclude is True
    assert dec.reason == "speedline_filler"


def test_filter_excludes_bubble_only_white_slab():
    img = Image.new("RGB", (600, 500), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse([100, 80, 500, 420], fill=(255, 255, 255), outline=(10, 10, 10), width=5)
    draw.rectangle([180, 210, 420, 290], fill=(30, 30, 30))
    dec = classify_non_story_panel(img, seq=10, total_panels=40)
    assert dec.exclude is True
    assert dec.reason == "bubble_only_or_blank"


def test_filter_keeps_normal_story_panel():
    art = _art_panel(600, 600)
    dec = classify_non_story_panel(art, seq=10, total_panels=40)
    assert dec.exclude is False
    assert dec.reason == "story_panel"
