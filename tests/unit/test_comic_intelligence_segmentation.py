"""Segmentation adapter tests: a mask may refine, never cut artwork."""
import cv2
import numpy as np

from engine.comic_intelligence.segmentation import (
    SegmentationUnavailable,
    SamSegmenter,
    refine_low_confidence,
    refine_with_mask,
)
from engine.comic_intelligence.types import PanelCandidate


def _panel() -> PanelCandidate:
    return PanelCandidate(id="p", box=(100, 100, 400, 600), detection_confidence=0.8,
                          boundary_confidence=0.5)


class _FakeSegmenter:
    name = "fake"
    version = "1"

    def __init__(self, fill: float):
        self.fill = fill
        self.calls = 0

    def available(self):
        return True

    def mask(self, rgb, box, points=None):
        self.calls += 1
        x, y, w, h = box
        mask = np.zeros((h, w), np.uint8)
        inset_x, inset_y = int(w * (1 - self.fill) / 2), int(h * (1 - self.fill) / 2)
        mask[inset_y:h - inset_y, inset_x:w - inset_x] = 255
        return mask


def test_a_mask_that_keeps_the_layout_region_becomes_a_polygon():
    panel = _panel()
    refined, reason = refine_with_mask(panel, np.full((600, 400), 255, np.uint8))
    assert reason == ""
    assert refined.polygon and len(refined.polygon) >= 4
    assert refined.evidence["segmentation"]["refined"] is True


def test_a_mask_that_would_cut_artwork_is_refused():
    panel = _panel()
    small = np.zeros((600, 400), np.uint8)
    small[100:500, 50:350] = 255  # only 2/3 of the layout box
    refined, reason = refine_with_mask(panel, small)
    assert refined is panel
    assert "artwork would be cut" in reason


def test_segmenter_runs_only_for_uncertain_panels():
    confident = PanelCandidate(id="c", box=(0, 0, 10, 10), boundary_confidence=0.95)
    uncertain = _panel()
    fake = _FakeSegmenter(fill=1.0)
    notes = refine_low_confidence([confident, uncertain], np.zeros((700, 500, 3), np.uint8), fake)
    assert fake.calls == 1
    assert isinstance(notes, list)


def test_sam_adapter_says_it_is_unavailable_without_a_checkpoint(monkeypatch):
    monkeypatch.delenv("PANELFLOW_CIE_SAM_CHECKPOINT", raising=False)
    assert SamSegmenter().available() is False
    try:
        SamSegmenter().mask(np.zeros((10, 10, 3), np.uint8), (0, 0, 10, 10))
    except SegmentationUnavailable as error:
        assert "checkpoint" in str(error)
    else:  # pragma: no cover
        raise AssertionError("a missing checkpoint must raise SegmentationUnavailable")
