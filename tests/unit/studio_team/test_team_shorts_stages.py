"""Plan F task 1: tools/reels/make_reel.py is callable stage by stage and still produces the same files."""
import hashlib
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "reels"))
sys.path.insert(0, str(ROOT))

import make_reel as mr  # noqa: E402

# sha256 of build_ass(REELS[0], starts=[0,4,8,12,16], voice=[3.1,3.3,3.5,3.7,3.9]) taken from the ORIGINAL make_reel before the split
GOLDEN_ASS = "9e0826dcde26531d61ee5cefa4383d28f19b3e9b089cb0714d4b4fc7528fe86a"
DO_FUNCS = ("do_narration", "do_music", "do_pictures", "do_animation", "do_assembly", "do_captions", "do_thumbnail", "check_spec", "reel_status", "load_reel")


def test_cli_stages_still_registered():
    assert set(mr.STAGES) == {"tts", "music", "art", "clips", "assemble", "status"}


def test_captions_identical_to_original_build_ass():
    r = mr.REELS[0]
    n = len(r["scenes"])
    text = mr.build_ass(r, [i * 4.0 for i in range(n)], [3.1 + i * 0.2 for i in range(n)])
    assert hashlib.sha256(text.encode()).hexdigest() == GOLDEN_ASS


def test_stage_functions_do_not_sys_exit():
    for name in DO_FUNCS:
        assert "sys.exit" not in inspect.getsource(getattr(mr, name)), name


def test_do_assembly_reports_missing_files_instead_of_exit(tmp_path):
    reel = mr.REELS[0]
    with pytest.raises(mr.ReelStageError, match="missing"):
        mr.do_assembly(reel, tmp_path)


def test_do_assembly_skips_when_final_exists(tmp_path):
    reel = mr.REELS[0]
    final = tmp_path / reel["slug"] / f"{reel['slug']}.mp4"
    final.parent.mkdir(parents=True)
    final.write_bytes(b"x")
    assert mr.do_assembly(reel, tmp_path)["skipped"]
    assert mr.do_captions(reel, tmp_path)["skipped"]


def test_do_captions_needs_assembly_first(tmp_path):
    with pytest.raises(mr.ReelStageError, match="assembly first"):
        mr.do_captions(mr.REELS[0], tmp_path)


def test_check_spec_flags_empty_line_and_bad_scene():
    good = mr.REELS[0]
    assert mr.check_spec(good) == []
    bad = dict(good, hook="", scenes=[dict(img="a", act="b", line=" ")])
    problems = mr.check_spec(bad)
    assert "missing hook" in problems and "scene 1: empty line" in problems
    assert mr.check_spec(dict(good, scenes=[])) == ["no scenes"]


def test_status_counts_nothing_in_empty_folder(tmp_path):
    s = mr.reel_status(mr.REELS[0], tmp_path)
    assert (s["voice"], s["art"], s["clips"], s["final"]) == (0, 0, 0, False)


def test_load_reel_unknown_slug():
    with pytest.raises(mr.ReelStageError):
        mr.load_reel("nope")
    assert mr.load_reel(mr.REELS[0]["slug"]) is mr.REELS[0]
