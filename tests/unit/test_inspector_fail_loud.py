"""The inspector must never report PASS for a picture it could not fully inspect.

Found 2026-11-20: every `except: pass` and every "no judge available" path ended in PASS 100, so a broken detector looked like a clean picture.
An enabled stage that did not produce a result is listed in `incomplete`, and the decision becomes MANUAL_REVIEW (the spec's "uncertain" outcome).
"""
from __future__ import annotations

import cv2
import numpy as np

from engine.inspector.decision import QualityDecisionEngine
from engine.inspector.face_engine import OpenFaceEngine
from engine.inspector.image_inspector import ImageInspector
from engine.inspector.repair import ImageRepairEngine
from engine.inspector.schema import DefectRecord, InspectorConfig, QualityDecision
from engine.inspector.temporal import TemporalVideoInspector


def _grey_png(side: int = 300) -> bytes:
    _, buf = cv2.imencode(".png", np.full((side, side, 3), 128, dtype=np.uint8))
    return buf.tobytes()


class _UselessJudge:
    """A judge that answers, but nothing the review can read: the review reports 'unverified'."""
    name = "useless"

    async def ask(self, image, prompt):
        return "I think it looks nice"


def test_decision_engine_never_passes_an_incomplete_inspection():
    d = QualityDecisionEngine().evaluate(defects=[], incomplete=["vlm: no judge available"])
    assert d.status == "MANUAL_REVIEW"
    assert d.clean is False
    assert d.incomplete == ["vlm: no judge available"]
    assert "incomplete" in d.summary.lower()


def test_decision_engine_keeps_retry_when_defects_exist_and_stage_missing():
    defect = DefectRecord(category="extra_hands", severity="severe", confidence=0.92)
    d = QualityDecisionEngine().evaluate(defects=[defect], incomplete=["face_check: models missing"])
    assert d.status == "RETRY"
    assert d.incomplete == ["face_check: models missing"]


def test_vlm_enabled_without_a_judge_is_not_a_pass():
    d = ImageInspector(config=InspectorConfig(enable_vlm=True), judges=[]).inspect(_grey_png())
    assert d.status == "MANUAL_REVIEW" and d.clean is False
    assert any(s.startswith("vlm") for s in d.incomplete)


def test_judge_that_gives_no_usable_answer_is_not_a_pass():
    d = ImageInspector(config=InspectorConfig(enable_vlm=True), judges=[_UselessJudge()]).inspect(_grey_png())
    assert d.status == "MANUAL_REVIEW" and d.clean is False
    assert any(s.startswith("vlm") for s in d.incomplete)


def test_missing_face_models_are_not_a_pass(tmp_path):
    insp = ImageInspector(config=InspectorConfig(enable_vlm=False))
    insp.face_engine = OpenFaceEngine(models_dir=tmp_path)  # empty folder: no weights
    d = insp.inspect(_grey_png())
    assert d.status == "MANUAL_REVIEW"
    assert any(s.startswith("face_check") for s in d.incomplete)


def test_detector_exception_is_reported_not_swallowed():
    insp = ImageInspector(config=InspectorConfig(enable_vlm=False))

    def boom(*a, **k):
        raise RuntimeError("onnx exploded")

    insp.face_engine.detect_and_embed = boom
    d = insp.inspect(_grey_png())
    assert d.status == "MANUAL_REVIEW"
    assert any("face_check" in s and "onnx exploded" in s for s in d.incomplete)


def test_pose_exception_is_reported_not_swallowed():
    insp = ImageInspector(config=InspectorConfig(enable_vlm=False))

    def boom(*a, **k):
        raise RuntimeError("dwpose exploded")

    insp.dwpose.extract_frame_pose = boom
    d = insp.inspect(_grey_png())
    assert d.status == "MANUAL_REVIEW"
    assert any("cv_topology" in s and "dwpose exploded" in s for s in d.incomplete)


def test_everything_enabled_and_working_still_passes():
    """Regression: a stage the owner switched off is not 'incomplete', and a healthy CPU run on a plain canvas stays PASS."""
    d = ImageInspector(config=InspectorConfig(enable_vlm=False)).inspect(_grey_png())
    assert d.status == "PASS" and d.clean is True and d.incomplete == []


def test_repair_does_not_call_an_unverified_picture_repaired():
    d = QualityDecision(overall_score=100.0, status="MANUAL_REVIEW", clean=False, defects=[], incomplete=["vlm: no judge available"])
    res = ImageRepairEngine(inspector=ImageInspector(config=InspectorConfig(enable_vlm=False))).repair_image(_grey_png(), decision=d)
    assert res.success is False
    assert res.actions_taken == ["inspection_incomplete"]


def test_video_inspector_reports_missing_face_models(tmp_path):
    video = tmp_path / "tiny.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (64, 64))
    for _ in range(12):
        writer.write(np.full((64, 64, 3), 128, dtype=np.uint8))
    writer.release()
    insp = TemporalVideoInspector(config=InspectorConfig(enable_vlm=False), face_engine=OpenFaceEngine(models_dir=tmp_path))
    d = insp.inspect_video(video)
    assert d.status == "MANUAL_REVIEW" and d.clean is False
    assert any(s.startswith("face_check") for s in d.incomplete)
