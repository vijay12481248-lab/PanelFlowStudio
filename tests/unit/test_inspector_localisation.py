"""A defect the VLM finds must carry a location, so local inpainting can run.

Found 2026-11-20: the VLM names its views whole/upper/middle/lower/left_third/right_third/left/right, but the mask generator only knew zoom_hands / zoom_head, so no
VLM defect was ever inpaintable and every repair fell back to a full redraw. The phase-3 tests passed because they used the invented tile name 'zoom_hands'.
"""
from __future__ import annotations

import asyncio
import io
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest
from PIL import Image

from engine.inspector.image_inspector import ImageInspector
from engine.inspector.mask_gen import DefectMaskGenerator
from engine.inspector.repair import ImageRepairEngine
from engine.inspector.schema import DefectRecord, InspectorConfig, QualityDecision
from engine.original.anatomy.questions import ENUM_PROMPT, TILE_FLAGS_PROMPT, WHOLE_FLAGS_PROMPT
from engine.original.anatomy.review import review_picture
from engine.original.anatomy.tiles import tile_box

TALL = (768, 1344)
WIDE = (1344, 768)


def _png(size=TALL, colour="orange") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return buf.getvalue()


class _PerViewJudge:
    """Lists `hands_per_view[i]` hands on the i-th view asked (tall picture, one person: whole, upper, middle, lower)."""

    def __init__(self, hands_per_view, name="fake"):
        self.name, self.views, self.i = name, list(hands_per_view), 0

    async def ask(self, image, prompt):
        if prompt == WHOLE_FLAGS_PROMPT:
            return "PEOPLE: 1\nTEXT: no\nDOUBLE: no\nMERGED: no\nEVIDENCE: a person sitting"
        if prompt == TILE_FLAGS_PROMPT:
            return "TEXT: no\nDOUBLE: no\nEVIDENCE: a crop"
        if prompt == ENUM_PROMPT:
            n = self.views[min(self.i, len(self.views) - 1)]
            self.i += 1
            return "\n".join(f"HAND {k + 1}: somewhere" for k in range(n))
        return "Yes, clearly"


# --- geometry ---------------------------------------------------------------------------------------------------------------

def test_tile_box_lower_band_of_a_tall_picture():
    x1, y1, x2, y2 = tile_box("lower", *TALL)
    assert (x1, x2, y2) == (0.0, 1.0, 1.0)
    assert 0.55 < y1 < 0.70  # the same overlapping third the VLM was shown


def test_tile_box_bands_of_a_wide_picture_run_along_x():
    x1, y1, x2, y2 = tile_box("left_third", *WIDE)
    assert (x1, y1, y2) == (0.0, 0.0, 1.0)
    assert 0.30 < x2 < 0.45


def test_tile_box_halves():
    assert tile_box("left", *TALL) == (0.0, 0.0, 0.5, 1.0)
    left, right = tile_box("left", *TALL), tile_box("right", *TALL)
    assert right[0] == 0.5 and right[2] == 1.0 and left[2] == right[0]


def test_tile_box_has_no_location_for_the_whole_picture_or_unknown_names():
    assert tile_box("whole", *TALL) is None
    assert tile_box("zoom_hands", *TALL) is None


# --- the review keeps WHERE it saw the defect --------------------------------------------------------------------------------

def test_confirmed_defect_lists_every_view_it_was_seen_in():
    judge = _PerViewJudge([4, 2, 2, 4])  # whole 4, upper 2, middle 2, lower 4
    report = asyncio.run(review_picture([judge], _png(), ""))
    assert [d.kind for d in report.confirmed] == ["extra_hands"]
    assert report.confirmed[0].tiles == ["whole", "lower"]


# --- the inspector turns those views into a bbox ----------------------------------------------------------------------------

def _inspect_four_hands():
    judge = _PerViewJudge([4, 2, 2, 4])
    insp = ImageInspector(config=InspectorConfig(enable_vlm=True, enable_cv_topology=False, enable_face_check=False), judges=[judge])
    return insp.inspect(_png(), prompt="a girl sitting")


def test_inspector_gives_a_vlm_defect_the_bbox_of_the_band_it_was_seen_in():
    d = _inspect_four_hands()
    hands = next(x for x in d.defects if x.category == "extra_hands")
    assert hands.tile == "lower"
    assert hands.bbox is not None
    x1, y1, x2, y2 = hands.bbox
    assert (x1, x2, y2) == (0.0, 1.0, 1.0) and 0.55 < y1 < 0.70


def test_a_defect_seen_only_on_the_whole_picture_has_no_bbox():
    judge = _PerViewJudge([4, 2, 2, 2])  # only the whole picture shows 4 hands: suspected, no confirming second view
    insp = ImageInspector(config=InspectorConfig(enable_vlm=True, enable_cv_topology=False, enable_face_check=False), judges=[judge])
    d = insp.inspect(_png(), prompt="a girl sitting")
    suspected = [x for x in d.defects if x.category == "extra_hands"]
    assert suspected and all(x.bbox is None for x in suspected)


# --- the mask generator resolves real tile names ----------------------------------------------------------------------------

def test_mask_generator_resolves_real_tile_names_by_picture_shape():
    gen = DefectMaskGenerator()
    lower = DefectRecord(category="extra_hands", tile="lower")
    box = gen.resolve_bbox(lower, *TALL)
    assert box is not None and box[3] == 1.0
    assert gen.resolve_bbox(DefectRecord(category="extra_hands", tile="whole"), *TALL) is None
    assert gen.resolve_bbox(DefectRecord(category="extra_hands", tile="zoom_hands"), *TALL) is not None  # legacy names keep working


def test_mask_covers_the_lower_band_and_leaves_the_top_untouched():
    gen = DefectMaskGenerator()
    w, h = TALL
    mask, coverage = gen.generate_mask_with_coverage(w, h, [DefectRecord(category="extra_hands", tile="lower")])
    assert 0.2 < coverage < 0.45
    assert mask[: int(h * 0.4), :].max() == 0
    assert mask[int(h * 0.8) :, :].min() > 200


# --- end to end into the inpaint call ---------------------------------------------------------------------------------------

def _mock_art(repaired: bytes):
    art = MagicMock()
    art.client.upload_image_bytes.side_effect = lambda b: f"img_{len(b)}.png"
    art.registry.load.return_value = ({
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        "4": {"class_type": "LoadImage", "inputs": {"image": ""}},
        "5": {"class_type": "LoadImageMask", "inputs": {"image": ""}},
        "8": {"class_type": "KSampler", "inputs": {"seed": 0, "denoise": 0.75}},
        "11": {"class_type": "SaveImage", "inputs": {"filename_prefix": ""}},
    }, "sha")
    art.registry.metadata.return_value = {"patch_slots": {
        "prompt": {"node_id": "2", "input": "text", "class_type": "CLIPTextEncode"},
        "negative_prompt": {"node_id": "3", "input": "text", "class_type": "CLIPTextEncode"},
        "seed": {"node_id": "8", "input": "seed", "class_type": "KSampler"},
        "reference_image": {"node_id": "4", "input": "image", "class_type": "LoadImage"},
        "mask_image": {"node_id": "5", "input": "image", "class_type": "LoadImageMask"},
        "denoise": {"node_id": "8", "input": "denoise", "class_type": "KSampler"},
        "filename_prefix": {"node_id": "11", "input": "filename_prefix", "class_type": "SaveImage"},
    }}
    art.run.return_value = (repaired, "pid", {})
    return art


def _clean():
    return QualityDecision(overall_score=100.0, status="PASS", clean=True, defects=[])


def test_a_real_vlm_defect_reaches_the_inpaint_call_with_a_lower_band_mask():
    decision = _inspect_four_hands()
    assert decision.status == "RETRY"
    art = _mock_art(_png())
    inspector = MagicMock()
    inspector.inspect.return_value = _clean()
    res = ImageRepairEngine(art_engine=art, inspector=inspector).repair_image(_png(), decision=decision, prompt="a girl sitting")
    assert res.strategy_used == "inpaint"
    assert art.run.called and not art.generate.called
    mask = cv2.imdecode(np.frombuffer(res.mask_png, np.uint8), cv2.IMREAD_GRAYSCALE)
    assert mask[: int(TALL[1] * 0.4), :].max() == 0


def test_a_defect_with_no_location_is_not_inpainted_it_is_redrawn():
    d = QualityDecision(overall_score=60.0, status="RETRY", clean=False,
                        defects=[DefectRecord(category="extra_hands", severity="severe", tile="whole", recommended_action="inpaint")])
    art = MagicMock()
    art.generate.side_effect = RuntimeError("redraw attempted")  # proves the redraw branch ran, without a ComfyUI
    inspector = MagicMock()
    ImageRepairEngine(art_engine=art, inspector=inspector).repair_image(_png(), decision=d, prompt="x")
    assert not art.run.called
    assert art.generate.called
