from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.approvals import (
    AgentCannotApprove,
    AlreadyDecided,
    ApprovalStore,
    InvalidApproval,
    NotReady,
    agent_context,
)
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.gates.aggregate import GateReport, VideoSpec, run_gates, submit_for_approval
from engine.studio_team.gates.schema import GateResult, Redo
from engine.studio_team.gates.watch import RenderProfile


@pytest.fixture()
def store():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_approvals"))
    return ApprovalStore()


def G(gid, status, **kw):
    return GateResult(gid, status, kw.pop("summary", f"{gid} {status}"), kw.pop("evidence", {}), kw.pop("redo", []), kw.pop("not_verified", []))


def spec(tmp_path, **kw):
    return VideoSpec(video=tmp_path / "v.mp4", channel_id="ch1", profile=RenderProfile("t", 320, 240, 1, 30), workdir=tmp_path / "w",
                     cache_path=tmp_path / "c.json", **kw)


def runners(**statuses):
    return {gid: (lambda s, st=st, gid=gid: G(gid, st)) for gid, st in statuses.items()}


ALL = ("loudness", "final_watch", "sync_captions", "youtube_policy")


def test_all_pass_is_ready(tmp_path):
    rep = run_gates(spec(tmp_path), runners=runners(**{g: "pass" for g in ALL}))
    assert rep.verdict == "ready" and rep.ready and [g.gate_id for g in rep.gates] == list(ALL)


def test_one_not_verified_blocks_ready(tmp_path):
    rep = run_gates(spec(tmp_path), runners=runners(**dict({g: "pass" for g in ALL}, sync_captions="not_verified")))
    assert rep.verdict == "not_verified" and not rep.ready and rep.blocking == ["sync_captions"]


def test_fail_beats_not_verified_and_collects_redo(tmp_path):
    r = runners(**{g: "pass" for g in ALL})
    r["loudness"] = lambda s: G("loudness", "fail", redo=[Redo("voice_audio", "re-master")])
    r["youtube_policy"] = lambda s: G("youtube_policy", "not_verified")
    rep = run_gates(spec(tmp_path), runners=r)
    assert rep.verdict == "failed" and rep.redo[0].role == "voice_audio"


def test_crashing_runner_is_not_a_pass(tmp_path):
    r = runners(**{g: "pass" for g in ALL})

    def boom(s):
        raise RuntimeError("secret detail")

    r["final_watch"] = boom
    rep = run_gates(spec(tmp_path), runners=r)
    assert rep.verdict == "not_verified" and "secret detail" not in json.dumps(rep.to_dict())


def test_missing_captions_make_sync_not_verified(tmp_path):
    from engine.studio_team.gates import aggregate

    r = aggregate.default_runners()
    res = r["sync_captions"](spec(tmp_path))  # no srt given
    assert res.status == "not_verified"


def test_card_is_created_not_ready_and_pending(tmp_path, store):
    rep = run_gates(spec(tmp_path), runners=runners(**dict({g: "pass" for g in ALL}, loudness="not_verified")))
    aid = submit_for_approval(rep, store=store, channel_id="ch1", work_order_id="wo1")
    card = store.get(aid)
    assert card["kind"] == "finished_video" and card["state"] == "pending" and card["payload"]["ready"] is False
    assert card["payload"]["gates"][0]["gate_id"] == "loudness" and len(json.dumps(card["payload"])) < 20000


def test_ready_card_can_be_approved_by_owner_only(tmp_path, store):
    rep = run_gates(spec(tmp_path), runners=runners(**{g: "pass" for g in ALL}))
    aid = submit_for_approval(rep, store=store, channel_id="ch1")
    assert store.get(aid)["payload"]["ready"] is True
    with agent_context("quality_reviewer"):
        with pytest.raises(AgentCannotApprove):
            store.decide(aid, "approved", source="desktop")
    assert store.decide(aid, "approved", source="desktop")["state"] == "approved"


def test_not_ready_card_refuses_approval_but_allows_reject_and_redo(tmp_path, store):
    rep = run_gates(spec(tmp_path), runners=runners(**dict({g: "pass" for g in ALL}, loudness="fail")))
    aid = submit_for_approval(rep, store=store, channel_id="ch1")
    with pytest.raises(NotReady):
        store.decide(aid, "approved", source="desktop")
    assert store.decide(aid, "redo", source="desktop")["state"] == "redo"
    aid2 = submit_for_approval(rep, store=store, channel_id="ch1")
    assert store.decide(aid2, "rejected", source="desktop")["state"] == "rejected"


def test_override_with_reason_flips_ready(tmp_path, store):
    rep = run_gates(spec(tmp_path), runners=runners(**dict({g: "pass" for g in ALL}, sync_captions="not_verified", youtube_policy="not_verified")))
    aid = submit_for_approval(rep, store=store, channel_id="ch1")
    out = store.record_override(aid, ["sync_captions"], "No ASR model on this PC, owner watched the captions", source="desktop")
    assert out["payload"]["ready"] is False  # youtube_policy still open
    out = store.record_override(aid, ["youtube_policy"], "Owner read the policy pages by hand today", source="mcp:claude-desktop")
    assert out["payload"]["ready"] is True and len(out["payload"]["overrides"]) == 2
    assert out["payload"]["overrides"][0]["reason"].startswith("No ASR")
    assert store.decide(aid, "approved", source="desktop")["state"] == "approved"


def test_override_refusals(tmp_path, store):
    rep = run_gates(spec(tmp_path), runners=runners(**dict({g: "pass" for g in ALL}, loudness="not_verified")))
    aid = submit_for_approval(rep, store=store, channel_id="ch1")
    with agent_context("editor"):
        with pytest.raises(AgentCannotApprove):
            store.record_override(aid, ["loudness"], "an agent trying to wave it through", source="desktop")
    with pytest.raises(AgentCannotApprove):
        store.record_override(aid, ["loudness"], "from a role-named client source", source="mcp:editor")
    with pytest.raises(InvalidApproval):
        store.record_override(aid, ["loudness"], "short", source="desktop")
    with pytest.raises(InvalidApproval):
        store.record_override(aid, ["final_watch"], "this gate already passed, nothing to override", source="desktop")
    assert store.get(aid)["payload"]["ready"] is False
    store.decide(aid, "redo", source="desktop")
    with pytest.raises(AlreadyDecided):
        store.record_override(aid, ["loudness"], "too late, the card was decided", source="desktop")


def test_old_finished_video_payloads_without_ready_still_approve(store):
    aid = store.submit(kind="finished_video", channel_id="ch1", title="old", payload={"file": "x.mp4"}, requested_by="producer")
    assert store.decide(aid, "approved", source="desktop")["state"] == "approved"
    with pytest.raises(InvalidApproval):
        store.record_override(store.submit(kind="finished_video", channel_id="ch1", title="o2", payload={"file": "y"}, requested_by="producer"),
                              ["loudness"], "no gates on this card at all", source="desktop")


def test_report_roundtrip_file(tmp_path):
    rep = run_gates(spec(tmp_path), runners=runners(**{g: "pass" for g in ALL}))
    path = rep.save(tmp_path / "r.json")
    assert json.loads(path.read_text())["verdict"] == "ready"
