"""People-count rules must use the VLM's count, and must not guess when there is none.

Found 2026-11-20 by the honest benchmark (no labelled people count handed in): the CPU rules ran BEFORE the VLM and assumed one person, so every handshake
(two faces) was an `extra_head` and every hug (a wrist whose elbow is hidden by the other body) was `extra_limbs`: 10 of 51 clean pictures flagged.
"""
from __future__ import annotations

import io

from PIL import Image

from engine.inspector.face_engine import OpenFaceEngine
from engine.inspector.image_inspector import ImageInspector
from engine.inspector.schema import FaceDetectionResult, InspectorConfig
from engine.inspector.topology import SkeletonTopologyValidator
from engine.motion_bank.models import FramePoseData
from engine.original.anatomy.questions import ENUM_PROMPT, TILE_FLAGS_PROMPT, WHOLE_FLAGS_PROMPT


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (768, 1344), "orange").save(buf, "PNG")
    return buf.getvalue()


class _Judge:
    def __init__(self, people):
        self.name, self.people = "fake", people

    async def ask(self, image, prompt):
        if prompt == WHOLE_FLAGS_PROMPT:
            return f"PEOPLE: {self.people}\nTEXT: no\nDOUBLE: no\nMERGED: no\nEVIDENCE: people"
        if prompt == TILE_FLAGS_PROMPT:
            return "TEXT: no\nDOUBLE: no\nEVIDENCE: a crop"
        if prompt == ENUM_PROMPT:
            return "\n".join(f"HAND {k + 1}: somewhere" for k in range(2 * self.people))
        return "Yes, clearly"


def _inspector(people_from_vlm, enable_vlm=True):
    """Two different faces and a pose whose right wrist has no elbow/shoulder (hidden behind a second body in a hug)."""
    body = [(0.0, 0.0, 0.0)] * 18
    body[1] = (0.5, 0.2, 0.9)
    body[4] = (0.8, 0.4, 0.85)
    insp = ImageInspector(config=InspectorConfig(enable_vlm=enable_vlm), judges=[_Judge(people_from_vlm)] if enable_vlm else [])
    insp.dwpose.extract_frame_pose = lambda *a, **k: FramePoseData(frame_index=0, timestamp_sec=0.0, body=body)
    faces = [FaceDetectionResult(bbox=(0.1, 0.1, 0.3, 0.3), confidence=0.9, embedding=[1.0] + [0.0] * 127),
             FaceDetectionResult(bbox=(0.5, 0.1, 0.7, 0.3), confidence=0.9, embedding=[0.0, 1.0] + [0.0] * 126)]
    insp.face_engine.detect_and_embed = lambda img: faces
    return insp


def test_two_people_per_the_vlm_means_two_faces_and_a_hidden_elbow_are_normal():
    d = _inspector(people_from_vlm=2).inspect(_png())
    cats = {x.category for x in d.defects}
    assert "extra_head" not in cats and "extra_limbs" not in cats
    assert d.people_detected == 2


def test_one_person_per_the_vlm_still_flags_two_faces_and_a_floating_wrist():
    d = _inspector(people_from_vlm=1).inspect(_png())
    cats = {x.category for x in d.defects}
    assert "extra_head" in cats and "extra_limbs" in cats


def test_unknown_people_count_skips_the_count_rules_and_says_so():
    d = _inspector(people_from_vlm=0, enable_vlm=False).inspect(_png())
    cats = {x.category for x in d.defects}
    assert "extra_head" not in cats and "extra_limbs" not in cats
    assert any("extra_head" in r and "floating_wrist" in r for r in d.metadata.get("skipped_rules", []))


def test_a_given_people_count_is_used():
    d = _inspector(people_from_vlm=0, enable_vlm=False).inspect(_png(), expected_people=1)
    assert "extra_head" in {x.category for x in d.defects}


def test_validator_skips_the_floating_wrist_rule_when_the_count_is_not_known():
    body = [(0.0, 0.0, 0.0)] * 18
    body[1] = (0.5, 0.2, 0.9)
    body[4] = (0.8, 0.4, 0.85)
    pose = FramePoseData(frame_index=0, timestamp_sec=0.0, body=body)
    v = SkeletonTopologyValidator(min_conf=0.4)
    assert any(d.category == "extra_limbs" for d in v.validate_pose(pose, people_count=1))
    assert not any(d.category == "extra_limbs" for d in v.validate_pose(pose, people_count=1, count_known=False))
