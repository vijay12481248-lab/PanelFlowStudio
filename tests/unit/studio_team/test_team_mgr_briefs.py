"""Plan G task 2: Director spec writing, brief submit, stage board, redo."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.manager import briefs
from engine.studio_team.manager.channels import ChannelStore
from engine.studio_team.shorts import director
from engine.studio_team.shorts.reel_api import load_reel, reel_module
from engine.studio_team.workorders import StageContext, WorkOrderStore


@pytest.fixture()
def clean(tmp_path, monkeypatch):
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        for table in ("studio_work_orders", "studio_stages", "studio_messages", "studio_approvals"):
            conn.execute(text(f"DELETE FROM {table}"))
    yield
    mod = reel_module()
    mod.REELS[:] = [r for r in mod.REELS if not r["slug"].startswith("b")]


CHANNELS = ChannelStore.__new__(ChannelStore)
CHANNELS.known = lambda cid: cid == "c1"  # type: ignore[method-assign]


def good_answer(n=5, line="Short line."):
    return {"title": "Socks", "hook": "lost sock", "mood": "comedy", "narrator": "female", "palette": "blue room", "chars": "a stick guy in a red shirt",
            "tags": "shorts funny", "scenes": [{"img": f"pic {i}", "act": f"move {i}", "line": line} for i in range(n)]}


class FakeRouter:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    async def complete(self, req):
        self.calls.append(req)
        return SimpleNamespace(data=self.answers.pop(0))


def test_submit_unknown_format_refused(clean):
    with pytest.raises(briefs.BriefError):
        briefs.submit_brief(channel_id="c1", fmt="long_story", topic="A topic", channels=CHANNELS)
    with pytest.raises(briefs.BriefError):
        briefs.submit_brief(channel_id="nope", fmt="short_stickman", topic="A topic", channels=CHANNELS)
    with pytest.raises(briefs.BriefError):
        briefs.submit_brief(channel_id="c1", fmt="short_stickman", topic="ab", channels=CHANNELS)


def test_submit_creates_work_order_with_real_handlers(clean):
    queued = []
    out = briefs.submit_brief(channel_id="c1", fmt="short_stickman", topic="Lost socks", text="funny", budget_usd=1.0,
                              channels=CHANNELS, enqueue=lambda wo: queued.append(wo) or ("p", "job1"))
    assert queued == [out["id"]] and out["job_id"] == "job1"
    stages = WorkOrderStore().stages(out["id"])
    assert all(s["handler"].startswith("shorts.") for s in stages)
    params = WorkOrderStore().get(out["id"])["params"]
    assert params["spec_slug"] == out["spec_slug"] and params["brief"] == {"topic": "Lost socks", "text": "funny"}


def test_director_spec_rejected_when_invalid(clean):
    router = FakeRouter(good_answer(n=3), good_answer(line="x" * 400))
    with pytest.raises(Exception) as exc:
        asyncio.run(director.write_spec(topic="t", brief="", length_s=25, slug="bdead_t", brief_id="w", channel_id="c1", router=router))
    assert "usable spec" in str(exc.value) and len(router.calls) == 2


def test_director_saves_spec_and_load_reel_finds_it(clean):
    router = FakeRouter(good_answer())
    reel = asyncio.run(director.write_spec(topic="Lost socks", brief="", length_s=25, slug="bsock_lost", brief_id="w", channel_id="c1", router=router))
    assert reel["voice"] == "aria_female" and "#shorts" in reel["tags"] and reel["hook"] == "LOST SOCK"
    assert router.calls[0].agent_id == "director" and router.calls[0].output_schema
    mod = reel_module()
    mod.REELS[:] = [r for r in mod.REELS if r["slug"] != "bsock_lost"]  # a fresh process only has the file
    assert load_reel("bsock_lost")["title"] == "Socks"
    assert mod.check_spec(load_reel("bsock_lost")) == []


def test_concept_stage_writes_missing_spec_once(clean, monkeypatch):
    router = FakeRouter(good_answer())
    monkeypatch.setattr(director, "ROUTER_FACTORY", lambda: router)
    from engine.studio_team.shorts.stages import concept
    ctx = StageContext("w1", "c1", "concept", "director", {"spec_slug": "bconc_x", "brief": {"topic": "t", "text": ""}, "length_s": 25}, {})
    assert concept(ctx)["spec_written_by_director"] is True
    assert concept(ctx)["spec_written_by_director"] is False and len(router.calls) == 1


def test_board_lists_stages_and_cards(clean):
    out = briefs.submit_brief(channel_id="c1", fmt="short_stickman", topic="Lost socks", channels=CHANNELS)
    ap = ApprovalStore()
    ap.submit(kind="licence_question", channel_id="c1", title="q", payload={}, requested_by="compliance_publisher", work_order_id=out["id"])
    b = briefs.board(out["id"], approvals=ap)
    assert b["progress"] == "0/8" and len(b["stages"]) == 8 and b["cards"][0]["kind"] == "licence_question" and b["topic"] == "Lost socks"
    assert briefs.list_briefs()[0]["id"] == out["id"]


def test_redo_resets_and_requeues(clean):
    out = briefs.submit_brief(channel_id="c1", fmt="short_stickman", topic="Lost socks", channels=CHANNELS)
    store, ap = WorkOrderStore(), ApprovalStore()
    for s in store.stages(out["id"]):
        store.mark_stage(out["id"], s["key"], "done", result={})
    store.set_status(out["id"], "waiting_manager")
    card = ap.submit(kind="finished_video", channel_id="c1", title="v", payload={"ready": False}, requested_by="quality_reviewer", work_order_id=out["id"])
    queued = []
    r = briefs.redo(out["id"], "assembly", source="desktop", approvals=ap, enqueue=lambda wo: queued.append(wo) or ("p", "j2"))
    assert r["reset_stages"] == 3 and queued == [out["id"]]
    assert ap.get(card)["state"] == "redo" and ap.get(card)["decision_source"] == "desktop"
    with pytest.raises(briefs.BriefError):
        briefs.redo(out["id"], "nope", source="desktop", approvals=ap)


def test_helper_process_failure_is_named_without_folders():
    import subprocess

    from engine.studio_team.shorts.stages import _run
    from engine.studio_team.workorders import StageError

    def boom():
        raise subprocess.CalledProcessError(1, [r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe", r"D:\Tools\Qwen3-TTS\runner.py", "batch"])

    with pytest.raises(StageError) as exc:
        _run(boom)
    assert "runner.py" in str(exc.value) and "exited with code 1" in str(exc.value) and "Tools" not in str(exc.value)


def test_redo_also_closes_stuck_stage_cards(clean):
    out = briefs.submit_brief(channel_id="c1", fmt="short_stickman", topic="Lost socks", channels=CHANNELS)
    ap = ApprovalStore()
    card = ap.submit(kind="stuck_stage", channel_id="c1", title="stuck", payload={}, requested_by="producer", work_order_id=out["id"])
    WorkOrderStore().set_status(out["id"], "waiting_manager")
    briefs.redo(out["id"], "narration", source="desktop", approvals=ap)
    assert ap.get(card)["state"] == "redo"


def test_clean_img_drops_film_terms_that_draw_a_real_camera():
    from engine.studio_team.shorts.director import clean_img

    assert clean_img("the guy holds a sock up in a laundry room, camera close up on his shocked eyes.") == "the guy holds a sock up in a laundry room."
    assert clean_img("the guy kneels on the floor with a flashlight, camera low angle looking up") == "the guy kneels on the floor with a flashlight"
    assert clean_img("the guy hugs a sock") == "the guy hugs a sock"
    assert clean_img("the guy fries an egg in a frying pan while on a Zoom call holding a camera") == "the guy fries an egg in a frying pan while on a Zoom call holding a camera"
    assert "never write the word camera" in director.build_prompt("t", "", 25) and "never repeat the looks" in director.build_prompt("t", "", 25)


def test_subtitle_override_characters_never_reach_the_spec():
    from engine.studio_team.shorts.director import plain

    assert plain("a {" + chr(92) + "an8}b" + chr(92) + "Nc", 20) == "a an8bNc"


def test_redo_refused_while_a_job_is_queued(clean):
    out = briefs.submit_brief(channel_id="c1", fmt="short_stickman", topic="Lost socks", channels=CHANNELS)
    WorkOrderStore().set_job(out["id"], "p", "j")  # queued, not started
    with pytest.raises(briefs.BriefError, match="queued"):
        briefs.redo(out["id"], "concept", source="desktop", approvals=ApprovalStore())


def test_clean_img_keeps_the_subject_when_the_film_term_comes_first():
    from engine.studio_team.shorts.director import clean_img

    assert clean_img("Close-up of a stickman holding a burnt cake, smoke rising.") == "a stickman holding a burnt cake, smoke rising."
    assert clean_img("Wide shot: a stickman runs through the park, dust clouds.") == "a stickman runs through the park, dust clouds."
    assert clean_img("The guy waves. Close-up on his smile.").startswith("The guy waves")
