"""A repair is publishable only when it is a complete PASS, and an inpainted one also needs the owner's review."""
from __future__ import annotations

import dataclasses
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from engine.api.app import app
from engine.api.routers.inspector import _visual_repair_operation, get_image_inspector, get_image_repair
from engine.inspector.repair import RepairResult
from engine.inspector.schema import QualityDecision

PASS = dict(overall_score=95, status="PASS", clean=True)


def _result(strategy: str, success: bool = True, decision: QualityDecision | None = None, **kw) -> RepairResult:
    return RepairResult(
        repaired_png=b"x",
        revalidated_decision=decision or QualityDecision(**PASS),
        attempts=1,
        actions_taken=[],
        success=success,
        strategy_used=strategy,
        **kw,
    )


def test_redraw_success_is_publishable():
    assert _result("redraw").publishable is True


def test_inpaint_success_is_not_publishable_until_reviewed():
    assert _result("inpaint").publishable is False
    assert _result("inpaint", owner_reviewed=True).publishable is True


def test_failed_repair_never_publishable():
    for strategy in ("inpaint", "redraw"):
        assert _result(strategy, success=False).publishable is False
        assert _result(strategy, success=False, owner_reviewed=True).publishable is False


def test_incomplete_revalidation_never_publishable():
    dec = QualityDecision(overall_score=95, status="MANUAL_REVIEW", clean=False, incomplete=["vlm"])
    for strategy in ("inpaint", "redraw"):
        assert _result(strategy, decision=dec).publishable is False
        assert _result(strategy, decision=dec, owner_reviewed=True).publishable is False


def test_incomplete_with_pass_status_never_publishable():
    dec = QualityDecision(overall_score=95, status="PASS", clean=False, incomplete=["vlm"])
    assert _result("redraw", decision=dec).publishable is False


def test_non_pass_status_never_publishable_even_if_success_flag_set():
    dec = QualityDecision(overall_score=60, status="RETRY", clean=False)
    assert _result("redraw", decision=dec).publishable is False


def test_redraw_resolving_with_complete_pass_stays_publishable_without_review():
    res = _result("redraw", owner_reviewed=False)
    assert res.owner_reviewed is False and res.publishable is True


def test_clean_original_with_no_strategy_is_publishable():
    assert _result("none").publishable is True


def test_old_results_without_the_new_field_still_load():
    """Saved/serialised results from before the field existed carry no owner_reviewed: it must default to False."""
    fields = {f.name: f for f in dataclasses.fields(RepairResult)}
    assert fields["owner_reviewed"].default is False
    old = {k: v for k, v in dataclasses.asdict(_result("inpaint")).items() if k != "owner_reviewed"}
    restored = RepairResult(**old)
    assert restored.owner_reviewed is False
    assert restored.publishable is False


# ---- router -------------------------------------------------------------------------------------------------------------


def _png(path: Path) -> Path:
    _, buf = cv2.imencode(".png", np.full((64, 64, 3), 128, dtype=np.uint8))
    path.write_bytes(buf.tobytes())
    return path


@pytest.fixture
def client():
    with patch("engine.api.app.insecure_local_api_enabled", return_value=True):
        yield TestClient(app)


def test_repair_endpoint_exposes_publishable_and_owner_reviewed(client, tmp_path):
    img = _png(tmp_path / "a.png")
    with patch.object(get_image_repair(), "repair_image", return_value=_result("inpaint", repaired_image_path=img, original_image_path=img)):
        data = client.post("/api/inspector/repair/image", json={"image_path": str(img), "prompt": "p"}).json()
    assert data["success"] is True
    assert data["strategy_used"] == "inpaint"
    assert data["owner_reviewed"] is False
    assert data["publishable"] is False

    with patch.object(get_image_repair(), "repair_image", return_value=_result("redraw", repaired_image_path=img)):
        data = client.post("/api/inspector/repair/image", json={"image_path": str(img), "prompt": "p"}).json()
    assert data["publishable"] is True


def test_repair_job_operation_exposes_publishable(tmp_path):
    img = _png(tmp_path / "b.png")
    with patch.object(get_image_inspector(), "inspect_image", return_value=QualityDecision(**PASS)), patch.object(
        get_image_repair(), "repair_image", return_value=_result("inpaint", repaired_image_path=img)
    ):
        op = _visual_repair_operation("p", {"target_path": str(img), "is_video": False})
        out = op({}, lambda *a, **k: None, lambda: False)
    assert out["owner_reviewed"] is False
    assert out["publishable"] is False
