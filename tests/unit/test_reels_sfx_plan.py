"""tools/reels/sfx_plan.py: every sound effect comes from what its own shot shows and says."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "reels"))
import sfx_plan as sp  # noqa: E402


def words(line, t0, step=0.3):
    return [(t0 + k * step, t0 + k * step + 0.25, w) for k, w in enumerate(line.split())]


def shot(i=1, start=0.0, end=5.0, act="", img="", line="", t0=0.12, **kw):
    return sp.Shot(i, start, end, img, act, line, words(line, start + t0) if line else [], **kw)


def effects(plan):
    return [c.effect for c in plan.cues]


def test_phone_ring_needs_a_phone_in_the_shot():
    none = sp.plan_shots([shot(act="the boy stares at the wall and sighs")], 5.0)
    assert "ring" not in effects(none)
    ringing = sp.plan_shots([shot(act="the phone rings and buzzes on the desk")], 5.0)
    assert "ring" in effects(ringing)
    ring = next(c for c in ringing.cues if c.effect == "ring")
    assert "phone" in ring.evidence and "rings" in ring.evidence


def test_a_hand_written_whistle_without_a_whistle_is_refused():
    s = shot(act="the grandma winks and gives a thumbs up", sfx=(("whistle", 3.0),))
    plan = sp.plan_shots([s], 6.0)
    assert plan.cues == []
    assert plan.rejected[0]["effect"] == "whistle" and "not in this shot" in plan.rejected[0]["reason"]


def test_the_moment_is_the_spoken_word_not_a_guess_into_the_shot():
    s = shot(start=14.0, end=19.0, act="he slaps his own cheek hard", line="Lights off. It's back. So you slap your own face.", sfx=(("slap", 0.9),))
    plan = sp.plan_shots([s], 30.0)
    slap = [c for c in plan.cues if c.effect == "slap"]
    assert len(slap) == 1 and slap[0].timing == "word"
    spoken_slap = next(a for a, _b, w in s.words if w == "slap")
    assert slap[0].t == pytest.approx(spoken_slap, abs=0.001)
    assert any("replaced by the time derived" in r["reason"] for r in plan.rejected)    # the hand-written 14.9 s lost


def test_figures_of_speech_are_not_falling_objects():
    s = shot(act="a sweat drop slides down his cheek and his jaws dropped, a faint golden glow behind him")
    assert "thud" not in effects(sp.plan_shots([s], 5.0))
    assert "thud" in effects(sp.plan_shots([shot(act="the boy falls off his chair")], 5.0))


def test_sounds_with_no_source_need_a_named_story_beat():
    s = shot(act="he grins at the screen", line="It is the GTA six fever.")
    assert "rimshot" not in effects(sp.plan_shots([s], 5.0))
    tagged = shot(act="he grins at the screen", line="It is the GTA six fever.", beat="punchline")
    plan = sp.plan_shots([tagged], 5.0)
    rim = next(c for c in plan.cues if c.effect == "rimshot")
    assert rim.t == pytest.approx(tagged.line_end + 0.05, abs=0.001)                     # after the last spoken word
    bad = shot(act="he grins", sfx=(("stinger", 0.1),))
    assert sp.plan_shots([bad], 5.0).rejected[0]["effect"] == "stinger"


def test_a_speech_free_gap_is_used_for_long_sounds():
    s = shot(start=0.0, end=5.0, act="the phone rings on the desk", line="Wait, it is already nine?")
    ring = next(c for c in sp.plan_shots([s], 5.0).cues if c.effect == "ring")
    assert ring.timing == "gap" and ring.t >= s.line_end        # after the line: the ring does not sit on top of the words


def test_two_hits_within_80_ms_collapse_into_one():
    a = shot(1, 0.0, 3.0, act="the plate crashes")
    b = shot(2, 3.0, 6.0, act="he slams the table", sfx=())
    b.motion_t = a.motion_t = 3.0
    a.motion_t = 3.04
    plan = sp.plan_shots([a, b], 6.0)
    assert sum(1 for c in plan.cues if c.effect in sp.PERCUSSIVE) == 1
    assert any("merged" in r["reason"] for r in plan.rejected)


def test_nothing_lands_outside_the_video():
    s = shot(start=60.0, end=66.0, act="a mosquito circles the room")
    s.sfx = (("buzz", 6.43),)
    plan = sp.plan_shots([s], 66.36)
    assert all(c.t < 66.36 - 0.05 for c in plan.cues)
    s2 = shot(start=0.0, end=1.0, act="a mosquito circles", sfx=(("buzz", 3.0),))
    assert any("outside the video" in r["reason"] or "replaced" in r["reason"] for r in sp.plan_shots([s2], 1.0).rejected)


def test_a_flash_cut_makes_no_boom_unless_the_picture_has_an_impact_and_a_whip_is_a_whoosh():
    flash = shot(2, 5.0, 8.0, act="the boy looks bored", tr="flash")
    whip = shot(3, 8.0, 11.0, act="the boy looks bored", tr="whip")
    plan = sp.plan_shots([shot(1), flash, whip], 11.0, cine=True)
    assert effects(plan) == ["whoosh"] and plan.cues[0].shot == 3


def test_narrated_off_screen_source_is_accepted_for_a_request_but_marked():
    s = shot(act="his eyes snap open wide", line="A mosquito is right next to your ear.", sfx=(("buzz", 0.2),))
    plan = sp.plan_shots([s], 5.0)
    assert plan.cues and "off-screen" in plan.cues[0].evidence


def test_shot_caps_at_three_sounds():
    s = shot(act="he runs, the plate crashes, the phone rings, the clock alarm rings, he jumps and falls", img="a phone, a clock, a door")
    assert len(sp.plan_shots([s], 8.0).cues) <= sp.MAX_PER_SHOT


def test_effects_duck_under_speech_and_stay_in_range():
    sr = 16000
    voice = np.zeros(sr * 4, dtype=np.float32)
    voice[sr:2 * sr] = 0.6 * np.sin(2 * np.pi * 200 * np.arange(sr) / sr)
    p = sp.Plan(total=4.0, cues=[sp.Cue(0.2, "ring", 1, "r", "e", "gap", -15, 9), sp.Cue(1.2, "ring", 1, "r", "e", "gap", -15, 9)])
    bus = sp.render(p, voice, sr)
    clear, over = np.abs(bus[int(0.3 * sr):int(0.5 * sr)]).max(), np.abs(bus[int(1.3 * sr):int(1.5 * sr)]).max()
    assert over < clear * 0.5 and clear > 0.05
    assert bus.size == voice.size and np.abs(bus).max() < 0.5
    nums = sp.mix_numbers(voice, bus, sr)
    assert 0 <= nums["share_of_effect_time_over_speech"] <= 1


def test_report_lists_cues_refusals_and_silent_shots(tmp_path):
    shots = [shot(1, act="the phone rings", line="Hello?"), shot(2, 5.0, 9.0, act="he sits still", sfx=(("whistle", 1.0),))]
    plan = sp.plan_shots(shots, 9.0)
    md = sp.write_report(plan, shots, tmp_path, "r99_test", {"effects_peak_db": -12.0})
    text = md.read_text(encoding="utf-8")
    assert "| ring |" in text and "Effects refused" in text and "whistle" in text and "Shots with no effect" in text
    data = json.loads((tmp_path / "cue_report.json").read_text(encoding="utf-8"))
    assert data["cues"][0]["effect"] == "ring" and data["mix"]["effects_peak_db"] == -12.0


def test_shots_from_cine_reads_timeline_and_word_files(tmp_path):
    (tmp_path / "audio").mkdir()
    (tmp_path / "timeline.json").write_text(json.dumps([{"i": 1, "start": 0.0, "d": 4.0, "tr": "dip", "cam": ["push"]},
                                                         {"i": 2, "start": 4.0, "d": 3.0, "tr": "whip", "cam": ["punch"]}]), encoding="utf-8")
    (tmp_path / "audio" / "s1.words.json").write_text(json.dumps([[0.1, 0.4], [0.5, 0.9]]), encoding="utf-8")
    reel = {"scenes": [{"img": "a clock", "act": "the clock rings", "line": "Wake up"}, {"img": "x", "act": "y"}]}
    shots, total = sp.shots_from_cine(reel, tmp_path)
    assert total == 7.0 and shots[0].words[1][:2] == pytest.approx((0.65, 1.05)) and shots[1].tr == "whip"


def test_every_synth_effect_is_audible_and_finite():
    for name in sp.OWN:
        x = sp.get_fx(name, 16000)
        assert np.isfinite(x).all() and np.abs(x).max() == pytest.approx(1.0, abs=1e-3) and x.size > 100


def test_source_and_action_must_be_close_together():
    far = shot(img="a wall clock above the desk and a big TV in the room, the gamer is playing with a glowing screen showing a bright cartoon city")
    assert "tick" not in effects(sp.plan_shots([far], 5.0))
    near = shot(img="a wall clock above the TV showing nine o'clock")
    assert "tick" in effects(sp.plan_shots([near], 5.0))


def test_a_sweat_drop_gets_its_own_small_sound_but_is_not_a_falling_object():
    plan = sp.plan_shots([shot(act="a sweat drop slides down his cheek")], 5.0)
    assert effects(plan) == ["drop"]
    assert "fly" not in " ".join(c.evidence for c in sp.plan_shots([shot(act="sweat drops fly off his head")], 5.0).cues)
