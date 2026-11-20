"""A repair is accepted only when the defect it was asked to fix is gone and the revalidation is a real PASS.

Found 2026-11-20: `success = PASS or any score increase`, and a candidate was kept when its score merely beat the original, so a picture that still had its
extra hands could be reported as repaired (the score rises when a different, smaller flag replaces the big one, or when the stages that find it are off).
"""
from __future__ import annotations

from unittest.mock import MagicMock

from engine.comfyui.art import ArtImage
from engine.inspector.repair import ImageRepairEngine
from engine.inspector.schema import DefectRecord, QualityDecision
from tests.unit.test_inspector_localisation import _mock_art, _png

HANDS = dict(category="extra_hands", severity="severe", confidence=0.92, tile="lower", bbox=(0.0, 0.62, 1.0, 1.0), recommended_action="inpaint",
             details={"bbox_source": "tile"})


def _original():
    return QualityDecision(overall_score=72.4, status="RETRY", clean=False, defects=[DefectRecord(**HANDS)])


def _candidate(status, score, defects=(), incomplete=()):
    return QualityDecision(overall_score=score, status=status, clean=(status == "PASS" and not defects and not incomplete), defects=list(defects),
                           incomplete=list(incomplete))


def _art_with_redraw(png: bytes):
    art = _mock_art(png)
    art.generate.return_value = ArtImage(png=png, width=768, height=1344, prompt_id="p", workflow_id="w", workflow_sha256="s", model_files=[], source_output={}, seed=1)
    return art


def _repair(candidates):
    """Every revalidation returns the next decision in `candidates` (the last one repeats)."""
    inspector = MagicMock()
    inspector.inspect.side_effect = list(candidates) + [candidates[-1]] * 10
    return ImageRepairEngine(art_engine=_art_with_redraw(_png()), inspector=inspector).repair_image(_png(), decision=_original(), prompt="a girl sitting", max_attempts=2)


def test_a_higher_score_with_the_same_defect_still_there_is_not_a_success():
    still_broken = _candidate("RETRY", 80.0, [DefectRecord(**HANDS)])  # score rose 72.4 -> 80, extra hands still present
    res = _repair([still_broken])
    assert res.success is False
    assert res.resolved is False
    assert any(d.category == "extra_hands" for d in res.revalidated_decision.defects)


def test_defect_gone_and_a_real_pass_is_a_success():
    res = _repair([_candidate("PASS", 100.0)])
    assert res.success is True and res.resolved is True


def test_a_minor_suspected_flag_of_another_kind_does_not_block_a_success():
    other = DefectRecord(category="stray_text", severity="minor", confidence=0.65)
    res = _repair([_candidate("PASS", 94.8, [other])])
    assert res.success is True


def test_defect_gone_but_the_candidate_could_not_be_fully_checked_is_not_a_success():
    res = _repair([_candidate("MANUAL_REVIEW", 100.0, incomplete=["vlm: no judge available"])])
    assert res.success is False


def test_replacing_the_defect_with_a_different_severe_one_is_not_a_success():
    worse = DefectRecord(category="extra_head", severity="severe", confidence=0.88)
    res = _repair([_candidate("RETRY", 75.0, [worse])])
    assert res.success is False


def test_the_loop_keeps_trying_until_a_candidate_resolves_the_defect():
    still_broken = _candidate("RETRY", 80.0, [DefectRecord(**HANDS)])
    res = _repair([still_broken, _candidate("PASS", 100.0)])
    assert res.success is True
    assert res.attempts >= 2


def test_when_nothing_resolves_the_best_candidate_is_returned_but_flagged_unsuccessful(tmp_path):
    worse_score = _candidate("RETRY", 60.0, [DefectRecord(**HANDS)])
    better_score = _candidate("RETRY", 81.0, [DefectRecord(**HANDS)])
    inspector = MagicMock()
    inspector.inspect.side_effect = [worse_score, better_score] + [worse_score] * 10
    res = ImageRepairEngine(art_engine=_art_with_redraw(_png()), inspector=inspector).repair_image(
        _png(), decision=_original(), prompt="x", output_dir=tmp_path, max_attempts=2)
    assert res.success is False
    assert res.final_score == 81.0  # the best attempt is kept for the owner to look at, never presented as a fix
