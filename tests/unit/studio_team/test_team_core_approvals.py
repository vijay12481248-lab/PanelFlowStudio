"""Approval store: kinds, risky flags, sources, owner statements, one decision only."""
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.approvals import (
    KINDS,
    AgentCannotApprove,
    AlreadyDecided,
    ApprovalStore,
    InvalidApproval,
    OwnerStatementRequired,
    UnknownApproval,
    agent_context,
)
from engine.studio_team.collab_db import ensure_collab_tables


@pytest.fixture()
def store():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_approvals"))
    return ApprovalStore()


def _submit(store, kind="finished_video", payload=None, **kw):
    return store.submit(
        kind=kind, channel_id="ch1", title="item", payload=payload if payload is not None else {},
        requested_by=kw.pop("requested_by", "producer"), **kw,
    )


def test_all_kinds_can_be_submitted(store):
    for kind in KINDS:
        payload = {"file": "m.safetensors", "size_bytes": 5, "source": "hf"} if kind == "model_download" else {}
        assert _submit(store, kind, payload)
    assert {i["kind"] for i in store.list(state="pending")} == set(KINDS)


def test_model_download_needs_file_size_source(store):
    for bad in ({}, {"file": "a", "size_bytes": 1}, {"file": "a", "source": "x"}, {"size_bytes": 1, "source": "x"},
                {"file": "a", "size_bytes": 0, "source": "x"}, {"file": "a", "size_bytes": True, "source": "x"},
                {"file": " ", "size_bytes": 3, "source": "x"}):
        with pytest.raises(InvalidApproval):
            _submit(store, "model_download", bad)


def test_unknown_kind_and_bad_fields_refused(store):
    with pytest.raises(InvalidApproval):
        _submit(store, "free_money")
    with pytest.raises(InvalidApproval):
        store.submit(kind="code_fix", channel_id="", title="t", payload={}, requested_by="engineer")
    with pytest.raises(InvalidApproval):
        _submit(store, "code_fix", {"x": "a" * 21000})


def test_risky_kinds_flagged_requires_human_prompt(store):
    flags = {}
    for kind in KINDS:
        payload = {"file": "m", "size_bytes": 5, "source": "hf"} if kind == "model_download" else {}
        flags[kind] = store.get(_submit(store, kind, payload))["requires_human_prompt"]
    assert {k for k, v in flags.items() if v} == {
        "model_download", "spend_over_budget", "code_fix", "public_publish", "made_for_kids", "licence_question"}  # Plan G ruling


def test_decide_requires_human_source(store):
    aid = _submit(store)
    for bad in ("producer", "agent:producer", "mcp:producer", "mcp:crew-bot", "mcp:", "mcp:a b", "", "Desktop",
                "desktop ", "system", "mcp:runtime", None):
        with pytest.raises(AgentCannotApprove):
            store.decide(aid, "approved", source=bad)
    assert store.get(aid)["state"] == "pending"
    out = store.decide(aid, "approved", source="mcp:claude-code")
    assert out["state"] == "approved" and out["decision_source"] == "mcp:claude-code"


def test_decide_refused_inside_agent_context(store):
    aid = _submit(store)
    with agent_context("producer"):
        with pytest.raises(AgentCannotApprove):
            store.decide(aid, "approved", source="desktop")
    assert store.get(aid)["state"] == "pending"
    assert store.decide(aid, "redo", source="desktop")["state"] == "redo"


def test_decide_refused_in_agent_context_through_to_thread(store):
    aid = _submit(store)

    async def go():
        with agent_context("editor"):
            await asyncio.to_thread(store.decide, aid, "approved", source="desktop")

    with pytest.raises(AgentCannotApprove):
        asyncio.run(go())
    assert store.get(aid)["state"] == "pending"


def test_owner_statement_rules(store):
    pub = _submit(store, "public_publish")
    for bad in (None, "", "   "):
        with pytest.raises(OwnerStatementRequired):
            store.decide(pub, "approved", source="desktop", owner_statement=bad)
    assert store.get(pub)["state"] == "pending"
    # rejecting a publish needs no words (nothing goes public)
    assert store.decide(pub, "rejected", source="desktop")["state"] == "rejected"

    kids = _submit(store, "made_for_kids")
    for decision in ("approved", "rejected"):
        with pytest.raises(OwnerStatementRequired):
            store.decide(kids, decision, source="desktop")
    out = store.decide(kids, "approved", source="mcp:claude-code", owner_statement="  Not made for kids.  ")
    assert out["owner_statement"] == "Not made for kids."

    ok = _submit(store, "finished_video")
    assert store.decide(ok, "approved", source="desktop")["owner_statement"] is None


def test_double_decision_refused(store):
    aid = _submit(store)
    store.decide(aid, "approved", source="desktop")
    with pytest.raises(AlreadyDecided):
        store.decide(aid, "rejected", source="desktop")
    assert store.get(aid)["state"] == "approved"
    with pytest.raises(UnknownApproval):
        store.decide(99999, "approved", source="desktop")


def test_invalid_decision_word_refused(store):
    aid = _submit(store)
    with pytest.raises(InvalidApproval):
        store.decide(aid, "maybe", source="desktop")


def test_decision_records_source_and_statement(store):
    aid = _submit(store, "public_publish")
    out = store.decide(aid, "approved", source="mcp:antigravity", owner_statement="Publish it now", note="n")
    row = store.get(aid)
    assert (row["state"], row["decision_source"], row["owner_statement"], row["note"]) == (
        "approved", "mcp:antigravity", "Publish it now", "n")
    assert out["decided_at"] is not None


def test_two_concurrent_deciders_only_one_wins(store):
    import threading

    aid = _submit(store)
    results = []

    def go(decision):
        try:
            store.decide(aid, decision, source="desktop")
            results.append(decision)
        except AlreadyDecided:
            results.append("lost")

    threads = [threading.Thread(target=go, args=(d,)) for d in ("approved", "rejected")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results).count("lost") == 1
    assert store.get(aid)["state"] in ("approved", "rejected")


@pytest.mark.parametrize("client", ["Producer", "DIRECTOR", "image-artist", "Image.Artist", "compliance-publisher",
                                    "engineer2", "quality_reviewer_x", "Voice_Audio", "mcp-crew", "agent7", "imageartist", "qualityreviewer", "team-producer", "panelflow.director"])
def test_agent_looking_client_names_in_any_spelling_are_refused(store, client):
    aid = _submit(store)
    with pytest.raises(AgentCannotApprove):
        store.decide(aid, "approved", source=f"mcp:{client}")
    assert store.get(aid)["state"] == "pending"


def test_real_client_names_still_work(store):
    for client in ("claude-code", "antigravity", "claude.desktop"):
        aid = _submit(store)
        assert store.decide(aid, "approved", source=f"mcp:{client}")["decision_source"] == f"mcp:{client}"


def test_owner_statement_needs_real_words(store):
    pub = _submit(store, "public_publish")
    for bad in (".", "ok", "yes", "123456789"):
        with pytest.raises(OwnerStatementRequired):
            store.decide(pub, "approved", source="desktop", owner_statement=bad)
    assert store.decide(pub, "approved", source="desktop", owner_statement="Yes, go ahead")["state"] == "approved"
