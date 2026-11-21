"""The Director's craft: format, plan, picture-safe wording, directing notes and the spec contract (no LLM, no GPU)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from engine.studio_team.agents import AGENTS
from engine.studio_team.atlas import generate as gen
from engine.studio_team.atlas.sources import Sources
from engine.studio_team.bus import MessageBus
from engine.studio_team.shorts import director, director_craft as craft
from engine.studio_team.shorts import tools as shorts_tools
from engine.studio_team.tools import ToolContext, build_default_registry

FILM = re.compile(r"\b(camera|close[- ]?up|wide shot|low[- ]angle|high[- ]angle|eye[- ]level|zoom|dolly|pan|tilt)\b", re.I)


def _good_answer():
    return {
        "title": "Phone at One Percent",
        "hook": "phone at one percent",
        "mood": "comedy",
        "narrator": "male",
        "palette": "pale yellow background",
        "chars": "a stick-figure guy in a red t-shirt with messy black hair and no hat",
        "tags": "shorts phone funny",
        "scenes": [
            {"img": "a guy stares at a phone with a red empty battery icon in a living room",
             "act": "he gasps and holds the phone up",
             "line": "Your phone hits one percent and you freeze."},
            {"img": "the guy crawls across the floor searching under the sofa cushions",
             "act": "he crawls fast and pulls a cushion away",
             "line": "You crawl across the floor looking for the charger."},
            {"img": "the guy stretches a short cable from the wall socket to the sofa",
             "act": "he pulls the cable tight and strains",
             "line": "The cable is short so you sit on the floor."},
            {"img": "the guy hugs the wall socket with a tiny green charging light",
             "act": "he exhales and pats the wall",
             "line": "You hug the socket like a loyal dog."},
            {"img": "two friends wait at the door while the guy shakes his head",
             "act": "the friends wave and the guy shakes his head",
             "line": "Friends invite you out, but you stay with the socket. Tag someone."},
        ],
    }


# ----- format and structure ---------------------------------------------------------------------

@pytest.mark.parametrize("topic,expected", [
    ("POV: your phone hits one percent", "pov"),
    ("how a thunderstorm forms", "explainer"),
    ("3 signs your friend is fake", "listicle"),
    ("my mom stayed awake all night", "emotional_warm"),
    ("the day I learned to ride a bike", "mini_story"),
    ("before and after: my morning routine", "transformation"),
    ("a funny office meeting", "relatable_comedy"),
])
def test_the_briefs_own_words_choose_the_kind_of_film(topic, expected):
    assert craft.classify_format(topic) == expected


def test_an_unknown_brief_falls_back_to_the_channels_home_format():
    assert craft.classify_format("a samurai duel at dusk") == "relatable_comedy"
    assert craft.classify_format("") == "relatable_comedy"


def test_the_spine_stretches_and_squeezes_but_keeps_the_hook_first_and_the_payoff_last():
    fmt = craft.FORMATS["relatable_comedy"]
    assert craft.structure_for(fmt, 5) == ["hook", "setup", "escalation", "turn", "payoff"]
    assert craft.structure_for(fmt, 3) == ["hook", "escalation", "payoff"]
    seven = craft.structure_for(fmt, 7)
    assert seven[0] == "hook" and seven[-1] == "payoff" and seven.count("escalation") == 3
    assert craft.structure_for(fmt, 1) == ["payoff"]


def test_seconds_and_word_budgets_fit_the_medium():
    plan = craft.build_plan("POV: your phone hits one percent", "", 25)
    assert abs(sum(b.seconds for b in plan.beats) - 25) < 0.01
    assert plan.beats[0].function == "hook" and 3 <= plan.beats[0].words <= 8
    assert plan.beats[-1].function == "payoff" and 8 <= plan.beats[-1].words <= 16
    assert all(6 <= b.words <= 14 for b in plan.beats[1:-1])


def test_the_plan_is_deterministic_and_the_palette_varies_by_topic():
    a = craft.build_plan("Lost socks", "", 25)
    b = craft.build_plan("Lost socks", "", 25)
    assert a == b and a.palette == b.palette
    palettes = {craft.build_plan(t, "", 25).palette for t in ("lost socks", "a phone at one percent", "the office printer", "monday morning")}
    assert len(palettes) > 1  # the variety rule: different briefs do not all share one look


# ----- the craft reaches the writer as picture-safe language -------------------------------------

def test_every_beat_translates_the_shot_into_what_is_seen():
    plan = craft.build_plan("a funny office meeting", "", 25)
    for b in plan.beats:
        assert b.shot and b.picture
        assert not FILM.search(b.picture), (b.function, b.picture)
    assert craft.picture_wording("close") == "the face fills the frame"
    assert "waist" in craft.picture_wording("medium")
    assert "full body" in craft.picture_wording("wide")


def test_the_prompt_carries_the_whole_plan_and_the_picture_rule():
    plan = craft.build_plan("my mom stayed awake all night", "", 25)
    text = craft.plan_prompt(plan)
    assert "DIRECTING PLAN" in text and "HOOK" in text and "PAYOFF" in text
    assert plan.dramatic_question in text and plan.continuity[0] in text
    assert "never as a camera" in text
    prompt = director.build_prompt("my mom stayed awake all night", "", 25)
    assert "DIRECTING PLAN" in prompt and "never write the word camera" in prompt and "never repeat the looks" in prompt


def test_only_the_turn_and_the_payoff_earn_a_story_beat_marker():
    assert craft.beat_marker("hook") == "" and craft.beat_marker("setup") == ""
    assert craft.beat_marker("turn") == "twist" and craft.beat_marker("twist") == "twist"
    assert craft.beat_marker("payoff", "comedy") == "punchline"
    assert craft.beat_marker("payoff", "warm") == "win"
    assert craft.beat_marker("takeaway") == "win"


# ----- directing notes -------------------------------------------------------------------------

def test_a_good_spec_has_no_directing_notes():
    plan = craft.build_plan("POV: your phone hits one percent", "", 25)
    reel = director.spec_from_answer(_good_answer(), "bcraft_good", plan)
    assert reel["director"]["notes"] == []
    assert reel["director"]["format"] == "pov"
    assert reel["bpm"] == plan.bpm and reel["palette"] == "pale yellow background"


def test_the_spec_carries_the_directors_decisions_and_the_sound_beats():
    plan = craft.build_plan("POV: your phone hits one percent", "", 25)
    reel = director.spec_from_answer(_good_answer(), "bcraft_good", plan)
    assert [b["function"] for b in reel["director"]["beats"]] == ["hook", "setup", "escalation", "twist", "payoff"]
    assert "beat" not in reel["scenes"][0] and "beat" not in reel["scenes"][1]
    assert reel["scenes"][3]["beat"] == "twist" and reel["scenes"][4]["beat"] == "punchline"


def test_directing_notes_name_what_a_director_would_send_back():
    plan = craft.build_plan("POV: your phone hits one percent", "", 25)
    bad = _good_answer()
    bad["hook"] = "A very long on screen hook line"
    bad["chars"] = "guy"
    for scene in bad["scenes"]:
        scene["line"] = "You do the same thing again."
    notes = craft.check_reel(director.spec_from_answer(bad, "bcraft_bad", None), plan)
    codes = {n.code for n in notes}
    assert {"hook_length", "chars_thin", "repeat_line", "comment_bait"} <= codes
    assert all(n.as_text() for n in notes)


def test_a_line_must_talk_about_its_own_picture():
    plan = craft.build_plan("how a thunderstorm forms", "", 25)
    data = {
        "title": "Storm", "hook": "storm", "mood": "warm", "narrator": "female",
        "palette": "grey sky", "chars": "a stick-figure guide in a blue coat and a small white cat",
        "tags": "shorts weather",
        "scenes": [{"img": "a guide points at a tall cloud above a field", "act": "she points up",
                    "line": "The air rises and cools into a cloud."},
                   {"img": "a guide and a cat stand in the rain", "act": "the rain falls",
                    "line": "The cloud gets heavy and the rain begins."},
                   {"img": "a guide holds a small hail stone", "act": "she holds the stone",
                    "line": "Hail stones grow high inside the storm."},
                   {"img": "the guide looks at a bright flash in the sky", "act": "she looks up",
                    "line": "A bright flash jumps as the charge separates."},
                   {"img": "the guide and the cat watch a rainbow", "act": "they look at the sky",
                    "line": "The storm passes and a rainbow appears. What surprised you?"}],
    }
    reel = director.spec_from_answer(data, "bcraft_storm", plan)
    notes = {n.code for n in craft.check_reel(reel, plan)}
    assert "picture_first" not in notes and "comment_bait" not in notes


def test_a_held_or_frozen_performance_counts_as_directed_action():
    plan = craft.build_plan("POV: your phone hits one percent", "", 25)
    reel = director.spec_from_answer(_good_answer(), "bcraft_hold", plan)
    reel["scenes"][3]["act"] = "he freezes mid-motion and holds the cable"
    reel["scenes"][4]["act"] = "he settles and looks at the viewer"
    codes = {n.code for n in craft.check_reel(reel, plan)}
    assert "no_movement" not in codes


def test_a_hook_that_echoes_the_owners_brief_is_flagged():
    plan = craft.build_plan("my mom stayed awake all night", "quiet, warm, no jokes", 25)
    data = _good_answer()
    data["hook"] = "QUIET WARM NO JOKES"
    data["mood"] = "warm"
    reel = director.spec_from_answer(data, "bcraft_echo", plan)
    codes = {n.code for n in craft.check_reel(reel, plan)}
    assert "hook_echo" in codes


def test_a_direct_question_to_the_viewer_is_comment_bait():
    plan = craft.build_plan("my mom stayed awake all night", "", 25)
    data = _good_answer()
    data["mood"] = "warm"
    data["scenes"][-1]["line"] = "Would you stay up all night for your mom?"
    reel = director.spec_from_answer(data, "bcraft_question", plan)
    codes = {n.code for n in craft.check_reel(reel, plan)}
    assert "comment_bait" not in codes


def test_film_terms_and_text_in_a_picture_are_flagged_even_if_the_pipeline_cleans_them():
    plan = craft.build_plan("a funny office meeting", "", 25)
    data = _good_answer()
    data["scenes"][0]["img"] = "close-up of a guy holding a sign reading hello, camera low angle"
    data["scenes"][0]["act"] = "he holds the sign"
    codes = {n.code for n in craft.check_reel(data, plan)}
    assert "film_term" in codes and "text_in_picture" in codes
    reel = director.spec_from_answer(data, "bcraft_text", plan)
    assert not FILM.search(reel["scenes"][0]["img"])  # the pipeline still gets a clean picture description


# ----- the tool and the agent ------------------------------------------------------------------

def test_the_director_plan_tool_is_registered_and_returns_the_plan():
    reg = build_default_registry(MessageBus())
    spec = reg.get("director_plan")
    assert spec is not None
    out = spec.func(ToolContext("director"), topic="Lost socks", length_s=25)
    assert out["format"] in craft.FORMAT_IDS and len(out["beats"]) == 5
    assert out["beats"][0]["function"] == "hook" and out["beats"][-1]["function"] == "payoff"


def test_the_review_carries_the_directors_intent_and_notes(tmp_path, monkeypatch):
    plan = craft.build_plan("POV: your phone hits one percent", "", 25)
    reel = director.spec_from_answer(_good_answer(), "bcraft_review", plan)
    reel["director"]["notes"] = ["the on-screen hook is too long"]
    folder = tmp_path / reel["slug"]
    folder.mkdir()
    (folder / "gate_report.json").write_text(json.dumps({
        "verdict": "fail", "ready": False,
        "gates": [{"gate_id": "loudness", "status": "fail", "summary": "too quiet",
                   "redo": [{"role": "voice_audio", "what": "raise the mix"}]}],
    }), encoding="utf-8")
    monkeypatch.setattr(shorts_tools, "out_dir", lambda: tmp_path)
    monkeypatch.setattr(shorts_tools, "_reel", lambda slug: reel)
    out = shorts_tools.reel_gate_report(ToolContext("quality_reviewer"), reel["slug"])
    assert out["director_intent"] == {"format": "pov", "dramatic_question": plan.dramatic_question,
                                      "structure": plan.structure_name}
    assert out["directing_notes"] == ["the on-screen hook is too long"]
    assert out["gates"][0]["gate"] == "loudness"


def test_the_reviewer_can_read_the_spec_as_well_as_the_gate_report():
    reviewer = AGENTS["quality_reviewer"]
    assert "reel_spec_check" in reviewer.tools and "reel_gate_report" in reviewer.tools
    assert "intent" in reviewer.job.lower()


def test_the_director_agent_owns_the_craft_and_the_guide_exists():
    agent = AGENTS["director"]
    assert "director_plan" in agent.tools and "reel_spec_check" in agent.tools
    assert "directing" in agent.atlas_guides
    assert "cannot approve" in agent.system_prompt.lower()
    guide = {g.id: g for g in gen.guide_entries(__import__("pathlib").Path(__file__).resolve().parents[3], Sources())}["guide-directing"]
    assert guide.roles == ["director"] and guide.refs and "docs/DIRECTOR.md" in guide.refs
