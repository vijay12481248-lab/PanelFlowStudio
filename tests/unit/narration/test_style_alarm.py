"""The chapter-level style alarm: a caption track must not ship silently."""
from engine.narration.artifacts import CritiqueReport, LineCheck, LineCritique
from engine.narration.steps.repair import style_alarm


def _report(passes: list[bool]) -> CritiqueReport:
    lines = [LineCritique(line_id=f"L{i:03d}", checks=[
        LineCheck(rule="voice", passed=ok, severity="warn", reason="") for ok in [p]
    ]) for i, p in enumerate(passes)]
    return CritiqueReport(revision=0, lines=lines, coverage=1.0, pace_estimate=4.0, repetition=0, gate="pass")


def test_the_audited_chapter_shape_would_have_alarmed():
    """34 of 41 lines failed the style judge in the real run and the chapter still shipped."""
    report = _report([False] * 34 + [True] * 7)
    alarm = style_alarm(report)
    assert "34 of 41" in alarm and "not storytelling" in alarm


def test_a_mostly_storytelling_chapter_does_not_alarm():
    report = _report([True] * 38 + [False] * 3)
    assert style_alarm(report) == ""


def test_the_alarm_needs_enough_lines_to_mean_anything():
    assert style_alarm(_report([False] * 4)) == ""


def test_the_alarm_can_be_turned_off():
    assert style_alarm(_report([False] * 20), threshold=0) == ""


def test_the_threshold_is_the_share_not_a_count():
    assert style_alarm(_report([False] * 10 + [True] * 10)) != ""  # exactly half
    assert style_alarm(_report([False] * 9 + [True] * 11)) == ""  # below half
