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


# ---- the returned picture, decision and strategy label must describe the same candidate ----------------------------------

from unittest.mock import MagicMock  # noqa: E402

from engine.comfyui.art import ArtImage  # noqa: E402
from engine.inspector.repair import ImageRepairEngine  # noqa: E402
from engine.inspector.schema import DefectRecord  # noqa: E402
from tests.unit.test_inspector_localisation import _mock_art, _png as _coloured_png  # noqa: E402

_HANDS = dict(category="extra_hands", severity="severe", confidence=0.92, tile="lower", bbox=(0.0, 0.62, 1.0, 1.0), recommended_action="inpaint",
              details={"bbox_source": "tile"})
INPAINT_PNG = _coloured_png(colour="red")
REDRAW_PNG = _coloured_png(colour="blue")


def _orig() -> QualityDecision:
    return QualityDecision(overall_score=72.4, status="RETRY", clean=False, defects=[DefectRecord(**_HANDS)])


def _cand(status, score, defects=(), incomplete=()) -> QualityDecision:
    return QualityDecision(overall_score=score, status=status, clean=(status == "PASS" and not defects and not incomplete), defects=list(defects),
                           incomplete=list(incomplete))


def _run(inpaint_decision, redraw_decision, tmp_path):
    """Inpaint (red picture) is revalidated first, then redraw (blue picture); max_attempts=1 so each strategy runs once."""
    art = _mock_art(INPAINT_PNG)
    art.generate.return_value = ArtImage(png=REDRAW_PNG, width=768, height=1344, prompt_id="p", workflow_id="w", workflow_sha256="s", model_files=[],
                                         source_output={}, seed=1)
    inspector = MagicMock()
    inspector.inspect.side_effect = [inpaint_decision, redraw_decision, redraw_decision]
    res = ImageRepairEngine(art_engine=art, inspector=inspector).repair_image(
        _coloured_png(), decision=_orig(), prompt="x", output_dir=tmp_path, max_attempts=1)
    return res, inspector


def test_a_resolving_redraw_wins_over_a_higher_scoring_unresolved_inpaint(tmp_path):
    unresolved_inpaint = _cand("MANUAL_REVIEW", 100.0, incomplete=["vlm: no judge available"])
    res, _ = _run(unresolved_inpaint, _cand("PASS", 90.0), tmp_path)
    assert res.success is True
    assert res.strategy_used == "redraw"
    assert res.repaired_png == REDRAW_PNG
    assert res.revalidated_decision.overall_score == 90.0 and res.revalidated_decision.status == "PASS"
    assert res.final_score == 90.0
    assert res.publishable is True
    assert "attempt_unresolved" not in res.repaired_image_path.name and "_repaired_" in res.repaired_image_path.name
    assert res.repaired_image_path.read_bytes() == REDRAW_PNG


def test_a_resolving_inpaint_is_labelled_inpaint_and_is_not_publishable(tmp_path):
    res, inspector = _run(_cand("PASS", 95.0), _cand("PASS", 99.0), tmp_path)
    assert res.success is True
    assert res.strategy_used == "inpaint"
    assert res.repaired_png == INPAINT_PNG
    assert res.publishable is False
    assert inspector.inspect.call_count == 1  # redraw never ran


def test_nothing_resolving_returns_the_best_candidate_labelled_with_its_own_strategy(tmp_path):
    best_inpaint = _cand("RETRY", 85.0, [DefectRecord(**_HANDS)])
    worse_redraw = _cand("RETRY", 70.0, [DefectRecord(**_HANDS)])  # redraw ran last but is not the returned candidate
    res, _ = _run(best_inpaint, worse_redraw, tmp_path)
    assert res.success is False
    assert res.strategy_used == "inpaint"
    assert res.repaired_png == INPAINT_PNG
    assert res.final_score == 85.0
    assert res.publishable is False
    assert "attempt_unresolved" in res.repaired_image_path.name


def test_nothing_resolving_and_redraw_is_best_is_labelled_redraw(tmp_path):
    res, _ = _run(_cand("RETRY", 60.0, [DefectRecord(**_HANDS)]), _cand("RETRY", 81.0, [DefectRecord(**_HANDS)]), tmp_path)
    assert res.success is False and res.strategy_used == "redraw" and res.repaired_png == REDRAW_PNG


# ---- a PASS picture carrying only minor 'suspected' flags is left alone -------------------------------------------------

import io  # noqa: E402

from PIL import Image  # noqa: E402

_MINOR_LOWER = dict(category="stray_text", severity="minor", confidence=0.65, tile="lower", bbox=(0.0, 0.62, 1.0, 1.0), recommended_action="inpaint",
                    details={"bbox_source": "tile"})
_MINOR_UPPER = dict(category="duplicate_object", severity="minor", confidence=0.6, tile="upper", bbox=(0.0, 0.0, 1.0, 0.3), recommended_action="inpaint",
                    details={"bbox_source": "tile"})


def test_pass_with_only_minor_flags_is_not_repainted():
    original = _coloured_png()
    decision = QualityDecision(overall_score=94.8, status="PASS", clean=False, defects=[DefectRecord(**_MINOR_LOWER)])
    art = _mock_art(INPAINT_PNG)
    inspector = MagicMock()
    res = ImageRepairEngine(art_engine=art, inspector=inspector).repair_image(original, decision=decision, prompt="x")
    assert not art.run.called and not art.generate.called and not inspector.inspect.called
    assert res.strategy_used == "none" and res.attempts == 0
    assert res.repaired_png == original
    # Choice: the original is already acceptable, so this is a success and publishable (same as a clean original with strategy "none").
    assert res.success is True and res.publishable is True


def test_pass_with_minor_flags_but_an_incomplete_inspection_is_still_not_a_noop_success():
    decision = QualityDecision(overall_score=94.8, status="MANUAL_REVIEW", clean=False, defects=[DefectRecord(**_MINOR_LOWER)], incomplete=["vlm"])
    art = _mock_art(INPAINT_PNG)
    res = ImageRepairEngine(art_engine=art, inspector=MagicMock()).repair_image(_coloured_png(), decision=decision, prompt="x")
    assert res.publishable is False


def test_blocking_defect_with_a_minor_flag_alongside_repairs_without_masking_the_minor_box(tmp_path):
    decision = QualityDecision(overall_score=72.4, status="RETRY", clean=False, defects=[DefectRecord(**_HANDS), DefectRecord(**_MINOR_UPPER)])
    art = _mock_art(INPAINT_PNG)
    inspector = MagicMock()
    inspector.inspect.return_value = _cand("PASS", 100.0)
    res = ImageRepairEngine(art_engine=art, inspector=inspector).repair_image(_coloured_png(), decision=decision, prompt="x", output_dir=tmp_path, max_attempts=1)
    assert art.run.called and res.strategy_used == "inpaint" and res.success is True
    mask = Image.open(io.BytesIO(res.mask_png)).convert("L")
    w, h = mask.size
    assert mask.crop((0, 0, w, int(h * 0.3))).getextrema()[1] == 0, "the minor flag's box (upper band) must not be repainted"
    assert mask.crop((0, int(h * 0.7), w, h)).getextrema()[1] > 0, "the blocking defect's box (lower band) must be masked"
