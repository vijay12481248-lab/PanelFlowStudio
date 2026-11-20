from __future__ import annotations

import pytest

from engine.studio_team.gates.sync import Scene, Word, parse_ass, parse_srt, run_sync_gate

SRT = """1
00:00:00,000 --> 00:00:02,000
Mom has a radar for lies

2
00:00:02,100 --> 00:00:04,500
and she never misses
"""
SCRIPT = "Mom has a radar for lies. And she never misses."


def _srt(tmp_path, text=SRT):
    p = tmp_path / "c.srt"
    p.write_text(text, encoding="utf-8")
    return p


def test_parse_srt():
    cues = parse_srt(SRT)
    assert len(cues) == 2 and cues[0].start == 0.0 and cues[1].end == 4.5 and cues[0].text == "Mom has a radar for lies"


def test_matching_script_passes_but_scene_timing_missing_is_listed(tmp_path):
    r = run_sync_gate(5.0, srt=_srt(tmp_path), script=SCRIPT)
    assert r.evidence["script_similarity"] == pytest.approx(1.0)
    assert r.status == "not_verified"  # no scene timing and no ASR: sync was not measured
    assert any("scene timing" in x for x in r.not_verified) and any("speech recognition" in x for x in r.not_verified)


def test_all_checks_present_passes(tmp_path):
    scenes = [Scene(0, 0.0, 2.0, 0.1, 1.9), Scene(1, 2.0, 5.0, 2.1, 4.4)]
    words = [Word(w, 0.1 + i * 0.35, 0.4 + i * 0.35) for i, w in enumerate("mom has a radar for lies".split())]
    words += [Word(w, 2.1 + i * 0.4, 2.4 + i * 0.4) for i, w in enumerate("and she never misses".split())]
    r = run_sync_gate(5.0, srt=_srt(tmp_path), script=SCRIPT, scenes=scenes, asr=lambda: words)
    assert r.status == "pass", r.to_dict()
    assert r.evidence["median_caption_offset_s"] < 0.3


def test_caption_differs_from_script_fails(tmp_path):
    bad = SRT.replace("radar for lies", "banana for pies")
    r = run_sync_gate(5.0, srt=_srt(tmp_path, bad), script=SCRIPT)
    assert r.status == "fail" and r.evidence["script_similarity"] < 0.9
    assert any(x.role == "editor" for x in r.redo)


def test_overlap_and_bad_order_fail(tmp_path):
    bad = SRT.replace("00:00:02,100", "00:00:01,500")
    r = run_sync_gate(5.0, srt=_srt(tmp_path, bad), script=SCRIPT)
    assert r.status == "fail" and "overlap" in r.summary


def test_caption_past_video_end_fails(tmp_path):
    r = run_sync_gate(3.0, srt=_srt(tmp_path), script=SCRIPT)
    assert r.status == "fail" and "after the video ends" in r.summary


def test_reading_speed_too_fast_fails(tmp_path):
    fast = "1\n00:00:00,000 --> 00:00:00,500\n" + "word " * 20 + "\n"
    r = run_sync_gate(5.0, srt=_srt(tmp_path, fast), script=None)
    assert r.status == "fail" and "reading speed" in r.summary


def test_scene_voice_outside_picture_fails(tmp_path):
    scenes = [Scene(0, 0.0, 2.0, 0.1, 3.5)]  # voice runs 1.5 s past its picture
    r = run_sync_gate(5.0, srt=_srt(tmp_path), script=SCRIPT, scenes=scenes)
    assert r.status == "fail" and r.evidence["scene_problems"]
    assert any(x.role == "editor" for x in r.redo)


def test_captions_late_against_speech_fail(tmp_path):
    words = [Word(w, 1.0 + i * 0.35, 1.3 + i * 0.35) for i, w in enumerate("mom has a radar for lies and she never misses".split())]
    r = run_sync_gate(5.0, srt=_srt(tmp_path), script=SCRIPT, asr=lambda: words)
    assert r.status == "fail" and r.evidence["median_caption_offset_s"] < -0.5


def test_asr_unavailable_is_listed_not_guessed(tmp_path):
    def boom():
        raise RuntimeError("model missing")

    r = run_sync_gate(5.0, srt=_srt(tmp_path), script=SCRIPT, asr=boom, scenes=[Scene(0, 0, 2, 0.1, 1.9)])
    assert r.status == "not_verified" and any("speech recognition" in x for x in r.not_verified)
    assert "model missing" not in str(r.to_dict())


def test_missing_srt_is_not_verified(tmp_path):
    r = run_sync_gate(5.0, srt=tmp_path / "none.srt", script=SCRIPT)
    assert r.status == "not_verified"


ASS = """[Events]
Dialogue: 1,0:00:00.00,0:00:02.60,Hook,,0,0,0,,POV: TITLE
Dialogue: 0,0:00:00.12,0:00:02.00,Cap,,0,0,0,,{\an8}MOM HAS A RADAR
Dialogue: 0,0:00:02.10,0:00:04.50,Cap,,0,0,0,,FOR LIES, comma kept
"""


def test_parse_ass_styles_and_tags():
    assert [c.text for c in parse_ass(ASS, ("Cap",))] == ["MOM HAS A RADAR", "FOR LIES, comma kept"]
    assert len(parse_ass(ASS)) == 3


def test_srt_font_tags_are_stripped():
    raw = '1\n00:00:00,000 --> 00:00:01,000\n<font size="9">{\an8}HELLO</font>\n'
    assert parse_srt(raw)[0].text == "HELLO"


def test_ass_file_goes_through_the_gate(tmp_path):
    p = tmp_path / "c.ass"
    p.write_text(ASS, encoding="utf-8")
    r = run_sync_gate(5.0, srt=p, script="mom has a radar for lies comma kept", styles=("Cap",))
    assert r.evidence["cues"] == 2 and r.evidence["script_similarity"] == pytest.approx(1.0)
