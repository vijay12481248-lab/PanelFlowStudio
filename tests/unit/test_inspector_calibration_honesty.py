"""The calibration scoring must not flatter the inspector.

Found 2026-11-20: the committed report showed recall 0/14 and still said PASS (VLM off, so only the false-positive rate was ever measured), counted ANY defect on a
defective picture as a hit, handed the labelled people count to the inspector, and wrote "all 51 clean pictures" as fixed text.
"""
from __future__ import annotations

from tools.inspector.calibrate_inspector import kind_of, render_gate_rows, score_results


def row(expected, detected, unverified=False):
    return {"expected": expected, "detected": detected, "unverified": unverified}


def test_kind_of_strips_the_pose_suffix():
    assert kind_of("pose_missing|hands_on_knees") == "pose_missing"
    assert kind_of("extra_hands") == "extra_hands"


def test_a_wrong_kind_of_defect_is_not_a_hit():
    m = score_results([row(["extra_hands"], ["stray_text"])], enable_vlm=True)
    assert m["true_positives"] == 0 and m["false_negatives"] == 1 and m["recall_tpr"] == 0.0


def test_the_right_kind_is_a_hit():
    m = score_results([row(["extra_hands"], ["extra_hands", "stray_text"])], enable_vlm=True)
    assert m["true_positives"] == 1 and m["recall_by_kind"]["extra_hands"] == 1.0


def test_any_defect_on_a_clean_picture_is_a_false_positive():
    m = score_results([row([], ["distorted_face"]), row([], [])], enable_vlm=True)
    assert m["false_positives"] == 1 and m["true_negatives"] == 1 and m["false_positive_rate"] == 0.5


def test_unverified_pictures_are_counted_apart_not_as_clean_or_missed():
    m = score_results([row(["extra_hands"], [], unverified=True), row([], [], unverified=True)], enable_vlm=True)
    assert m["unverified"] == 2
    assert m["false_negatives"] == 0 and m["true_negatives"] == 0


def test_recall_gate_is_not_measured_when_the_vlm_is_off():
    m = score_results([row(["extra_hands"], [])], enable_vlm=False)
    assert m["recall_gate"].startswith("NOT MEASURED")


def test_recall_gate_fails_when_gated_defects_are_missed():
    m = score_results([row(["extra_hands"], []), row(["duplicate_object"], ["duplicate_object"])], enable_vlm=True)
    assert m["recall_gate"] == "FAIL"


def test_recall_gate_passes_only_with_high_recall_on_gated_kinds():
    m = score_results([row(["extra_hands"], ["extra_hands"]), row(["duplicate_object"], ["duplicate_object"])], enable_vlm=True)
    assert m["recall_gate"] == "PASS"


def test_poses_do_not_count_toward_the_gate():
    """pose_missing is not trustworthy yet (docs/ANATOMY_REVIEW.md), so it is reported but never gates."""
    m = score_results([row(["pose_missing|hands_on_knees"], [])], enable_vlm=True)
    assert m["recall_gate"].startswith("NO GATED LABELS")


def test_report_rows_never_print_pass_for_a_failed_or_unmeasured_recall():
    failed = render_gate_rows(score_results([row(["extra_hands"], [])], enable_vlm=True))
    unmeasured = render_gate_rows(score_results([row(["extra_hands"], [])], enable_vlm=False))
    recall_failed = next(line for line in failed if "Recall" in line)
    recall_unmeasured = next(line for line in unmeasured if "Recall" in line)
    assert "PASS" not in recall_failed and "FAIL" in recall_failed
    assert "PASS" not in recall_unmeasured and "NOT MEASURED" in recall_unmeasured
    assert not any("Strictly Satisfied" in line for line in failed + unmeasured)
