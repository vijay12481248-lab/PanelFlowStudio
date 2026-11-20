"""Escalation ladder: rung order, skipping, one T3 consult, inbox ending, logging, work-order integration."""
from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.ladder import (
    HOOK_RUNGS,
    EscalationLadder,
    Offer,
    Rung,
    StageError,
    make_t3_consult,
)
from engine.studio_team.schemas import Backend, BrainResult
from engine.studio_team.workorders import StageContext, WorkOrderStore, parameterise, run_work_order, noop_handler


@pytest.fixture()
def env():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        for table in ("studio_messages", "studio_approvals", "studio_work_orders", "studio_stages"):
            conn.execute(text(f"DELETE FROM {table}"))
    return MessageBus(), ApprovalStore()


def _ctx(**kw):
    kw.setdefault("work_order_id", "wo1")
    kw.setdefault("channel_id", "ch1")
    kw.setdefault("stage_key", "pictures")
    kw.setdefault("role", "image_artist")
    return StageContext(params={}, upstream={}, **kw)


class Exec:
    """execute(settings): fails until a setting `fixed` is true (or N calls), records every settings dict."""

    def __init__(self, ok_when=lambda s: bool(s.get("fixed"))):
        self.calls, self.ok_when = [], ok_when

    async def __call__(self, settings):
        self.calls.append(dict(settings))
        if not self.ok_when(settings):
            raise RuntimeError("still broken")
        return {"made": "it", "settings": settings}


def run(ladder, ctx, execute, **kw):
    return asyncio.run(ladder.run_stage(ctx, execute, error="first failure", **kw))


def _rungs(bus):
    return [(m["body"]["rung"], m["body"]["action"]) for m in bus.read_all("system") if m["kind"] == "escalation"]


def test_first_rung_fix_succeeds(env):
    bus, approvals = env
    ladder = EscalationLadder({Rung.RETRY_FIX: lambda f, c: Offer({"fixed": True, "steps": 30}, "recipe says more steps")}, bus, approvals)
    ex = Exec()
    out = run(ladder, _ctx(), ex)
    assert out.ok and out.rung == "retry_fix" and out.attempts == 2 and out.result["made"] == "it"
    assert ex.calls == [{"fixed": True, "steps": 30}]
    assert approvals.list() == []


def test_rungs_in_documented_order(env):
    bus, approvals = env
    order = []

    def hook(rung):
        def fn(failure, ctx):
            order.append(rung)
            return Offer({"n": len(order)}, f"{rung.value} idea")
        return fn

    ladder = EscalationLadder({r: hook(r) for r in HOOK_RUNGS}, bus, approvals)
    out = run(ladder, _ctx(), Exec(ok_when=lambda s: False))
    assert order == [Rung.RETRY_FIX, Rung.ALT_RECIPE, Rung.ASK_PEER, Rung.REPLAN, Rung.T3_CONSULT]
    assert not out.ok and out.rung == "inbox" and out.approval_id
    assert [r for r, a in _rungs(bus) if a == "retry failed"] == [r.value for r in HOOK_RUNGS]


def test_later_rung_can_fix_and_earlier_failures_are_not_forgotten(env):
    bus, approvals = env
    ladder = EscalationLadder({
        Rung.RETRY_FIX: lambda f, c: Offer({"a": 1}, "r1"),
        Rung.ALT_RECIPE: lambda f, c: Offer({"fixed": True}, "alt"),
    }, bus, approvals)
    ex = Exec()
    out = run(ladder, _ctx(), ex)
    assert out.ok and out.rung == "alt_recipe" and out.attempts == 3
    assert ex.calls[1] == {"a": 1, "fixed": True}, "settings accumulate across rungs"


def test_none_hook_is_skipped_and_logged(env):
    bus, approvals = env
    seen = []

    def boom(f, c):
        raise RuntimeError("hook exploded SECRET-TEXT")

    ladder = EscalationLadder({Rung.RETRY_FIX: lambda f, c: None, Rung.ALT_RECIPE: boom,
                               Rung.ASK_PEER: lambda f, c: "not an offer"}, bus, approvals)
    out = run(ladder, _ctx(), Exec())
    assert not out.ok
    notes = [m["body"] for m in bus.read_all("system") if m["kind"] == "escalation"]
    reasons = {n["rung"]: n["reason"] for n in notes if n["action"] == "skipped"}
    assert reasons["retry_fix"] == "nothing to offer"
    assert reasons["alt_recipe"] == "hook failed (RuntimeError)" and "SECRET" not in str(notes)
    assert reasons["ask_peer"] == "hook returned an invalid offer"
    assert reasons["replan"] == "no hook for this rung"


def test_only_one_t3_consult(env):
    bus, approvals = env
    calls = []
    ladder = EscalationLadder({Rung.T3_CONSULT: lambda f, c: calls.append(1) or Offer({"x": 1}, "t3")}, bus, approvals)
    run(ladder, _ctx(), Exec(ok_when=lambda s: False))
    run(ladder, _ctx(), Exec(ok_when=lambda s: False))  # same stage again: no second frontier call
    assert len(calls) == 1
    run(ladder, _ctx(stage_key="music"), Exec(ok_when=lambda s: False))  # another stage may consult once
    assert len(calls) == 2


def test_ends_in_inbox_item_with_kind_by_category(env):
    bus, approvals = env
    ladder = EscalationLadder({}, bus, approvals)
    for category, kind in (("generic", "stuck_stage"), ("engine_defect", "code_fix"), ("licence", "licence_question"),
                           ("budget", "spend_over_budget"), ("made-up", "stuck_stage")):
        out = run(ladder, _ctx(), Exec(), category=category)
        item = approvals.get(out.approval_id)
        assert item["kind"] == kind and item["state"] == "pending" and item["requested_by"] == "producer"
        assert item["payload"]["stage"] == "pictures" and item["payload"]["last_error"] == "first failure"
    # the ladder never decides the item it raised
    assert all(i["state"] == "pending" for i in approvals.list())


def test_every_rung_logged_with_reason(env):
    bus, approvals = env
    ladder = EscalationLadder({Rung.RETRY_FIX: lambda f, c: Offer({"a": 1}, "because the recipe says so")}, bus, approvals)
    run(ladder, _ctx(), Exec(ok_when=lambda s: False))
    notes = [m for m in bus.read_all("system") if m["kind"] == "escalation"]
    seen_rungs = {n["body"]["rung"] for n in notes}
    assert seen_rungs == {r.value for r in Rung}
    assert all(n["body"]["reason"] for n in notes) and all(n["work_order_id"] == "wo1" and n["stage_key"] == "pictures" for n in notes)
    assert any(n["body"]["reason"] == "because the recipe says so" for n in notes)
    assert notes[-1]["recipient"] == "manager"


def test_engine_defect_alerts_engineer(env):
    bus, approvals = env
    run(EscalationLadder({}, bus, approvals), _ctx(), Exec(), category="engine_defect")
    alerts = bus.inbox("engineer")
    assert len(alerts) == 1 and alerts[0]["kind"] == "alert" and alerts[0]["stage_key"] == "pictures"
    run(EscalationLadder({}, bus, approvals), _ctx(), Exec(), category="generic")
    assert len(bus.inbox("engineer")) == 1


def test_stage_error_category():
    assert StageError("x", "licence").category == "licence"
    assert StageError("x", "weird").category == "generic"


class Router:
    def __init__(self, data=None, exc=None):
        self.data, self.exc, self.calls = data, exc, []

    async def complete(self, req, *, escalate_reason=None):
        self.calls.append((req, escalate_reason))
        if self.exc:
            raise self.exc
        return BrainResult(text="x", data=self.data, backend=Backend.OLLAMA, model="m", tokens_in=1, tokens_out=1,
                           cost_usd=Decimal("0"), latency_ms=1)


def test_t3_consult_uses_escalate_reason_and_returns_offer():
    router = Router({"give_up": False, "settings": {"steps": 50}, "reason": "use more steps"})
    hook = make_t3_consult(router, atlas_ask=lambda q, role, k: {"results": [{"snippet": "raise steps"}]})
    ctx = _ctx(rights_gated=True, brief_id="wo1")
    from engine.studio_team.ladder import Failure
    offer = asyncio.run(hook(Failure("pictures", "image_artist", "wo1", "ch1", "boom"), ctx))
    assert offer.settings == {"steps": 50}
    req, reason = router.calls[0]
    assert reason and "pictures" in reason and req.contains_rights_gated is True and req.brief_id == "wo1"
    assert "raise steps" in req.prompt and req.max_tokens == 4096


def test_t3_consult_gives_up_or_errors():
    from engine.studio_team.ladder import Failure
    from engine.studio_team.schemas import AllBrainsFailed
    f = Failure("pictures", "image_artist", "wo1", "ch1", "boom")
    for data in ({"give_up": True, "settings": {"a": 1}}, {"give_up": False, "settings": {}}, {"give_up": False}, {}):
        assert asyncio.run(make_t3_consult(Router(data))(f, _ctx())) is None
    with pytest.raises(AllBrainsFailed):
        asyncio.run(make_t3_consult(Router(exc=AllBrainsFailed(["x"])))(f, _ctx()))


def test_failing_t3_hook_is_skipped_then_inbox(env):
    from engine.studio_team.schemas import AllBrainsFailed
    bus, approvals = env
    ladder = EscalationLadder({Rung.T3_CONSULT: make_t3_consult(Router(exc=AllBrainsFailed(["x"])))}, bus, approvals)
    out = run(ladder, _ctx(), Exec())
    assert out.rung == "inbox"
    assert any(m["body"]["reason"] == "hook failed (AllBrainsFailed)" for m in bus.read_all("system") if m["kind"] == "escalation")


def test_ladder_rejects_a_hook_for_the_inbox_rung(env):
    bus, approvals = env
    with pytest.raises(ValueError):
        EscalationLadder({Rung.INBOX: lambda f, c: None}, bus, approvals)


# ----- through the work-order runner -----

def _plan():
    return parameterise("short_stickman", channel_id="ch1", length_s=25, style="stickman", budget_usd=1)


def test_work_order_continues_after_ladder_fix(env):
    bus, approvals = env
    store = WorkOrderStore()
    wo = store.create(_plan())

    def handler(ctx):
        if ctx.stage_key == "pictures" and not ctx.settings.get("fixed"):
            raise RuntimeError("bad picture")
        return noop_handler(ctx)

    ladder = EscalationLadder({Rung.RETRY_FIX: lambda f, c: Offer({"fixed": True}, "recipe")}, bus, approvals)
    out = asyncio.run(run_work_order(wo, handlers={"noop": handler}, ladder=ladder, bus=bus, store=store))
    assert out["status"] == "done"
    assert {s["key"]: s for s in store.stages(wo)}["pictures"]["status"] == "done"


def test_work_order_waits_for_manager_when_ladder_ends_in_inbox(env):
    bus, approvals = env
    store = WorkOrderStore()
    wo = store.create(_plan())

    def handler(ctx):
        if ctx.stage_key == "music":
            raise StageError("licence of the track is unknown", "licence")
        return noop_handler(ctx)

    out = asyncio.run(run_work_order(wo, handlers={"noop": handler}, ladder=EscalationLadder({}, bus, approvals), bus=bus, store=store))
    assert out["status"] == "waiting_manager" and store.get(wo)["status"] == "waiting_manager"
    item = approvals.list(state="pending")[0]
    assert item["kind"] == "licence_question" and item["work_order_id"] == wo


def test_work_order_stage_context_is_rights_gated_for_third_party_templates(env, monkeypatch):
    from dataclasses import replace
    from engine.studio_team import workorders
    store = WorkOrderStore()
    seen = []

    def handler(ctx):
        seen.append(ctx.rights_gated)
        return {}

    wo = store.create(_plan())
    asyncio.run(run_work_order(wo, handlers={"noop": handler}, store=store))
    assert set(seen) == {False}  # the stickman template is the owner's own material

    review = replace(workorders.SHORT_STICKMAN, rights_status="COMMENTARY_REVIEW")
    monkeypatch.setitem(workorders.TEMPLATES, "short_stickman", review)
    seen.clear()
    wo2 = store.create(_plan())
    asyncio.run(run_work_order(wo2, handlers={"noop": handler}, store=store))
    assert set(seen) == {True}
    assert "UNKNOWN" not in workorders.NOT_RIGHTS_GATED


def test_t3_consult_is_remembered_across_ladder_instances_and_restarts(env):
    bus, approvals = env
    store = WorkOrderStore()
    wo = store.create(_plan())
    calls = []
    hooks = {Rung.T3_CONSULT: lambda f, c: calls.append(1) or Offer({"x": 1}, "t3")}
    ctx = _ctx(work_order_id=wo, stage_key="pictures")
    run(EscalationLadder(hooks, bus, approvals), ctx, Exec(ok_when=lambda s: False))
    run(EscalationLadder(hooks, bus, approvals), ctx, Exec(ok_when=lambda s: False))  # a fresh ladder = a restart
    assert len(calls) == 1 and store.t3_used(wo, "pictures")


def test_rerun_of_a_stuck_stage_reuses_the_pending_inbox_item(env):
    bus, approvals = env
    ladder = EscalationLadder({}, bus, approvals)
    first = run(ladder, _ctx(), Exec())
    second = run(ladder, _ctx(), Exec())
    assert first.approval_id == second.approval_id and len(approvals.list(state="pending")) == 1
    other = run(ladder, _ctx(stage_key="music"), Exec())
    assert other.approval_id != first.approval_id
    approvals.decide(first.approval_id, "redo", source="desktop")
    third = run(ladder, _ctx(), Exec())  # the manager answered: a new stuck card is allowed
    assert third.approval_id != first.approval_id


def test_stage_error_text_is_stored_only_when_the_handler_wrote_it(env):
    bus, approvals = env
    store = WorkOrderStore()
    wo = store.create(_plan())

    def handler(ctx):
        if ctx.stage_key == "concept":
            raise RuntimeError("SELECT secret FROM prompts WHERE text=PROMPT-TEXT")
        return {}

    asyncio.run(run_work_order(wo, handlers={"noop": handler}, ladder=EscalationLadder({}, bus, approvals), bus=bus, store=store))
    everything = str(bus.read_all("system")) + str(approvals.list()) + str(store.stages(wo))
    assert "PROMPT-TEXT" not in everything and "secret" not in everything
    assert {s["key"]: s for s in store.stages(wo)}["concept"]["error"] == "RuntimeError"
