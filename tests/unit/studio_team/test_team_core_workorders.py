"""Work orders: templates, parameterise, durable store, runner, JobManager registration and rehydration."""
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.jobs import workflow
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.workorders import (
    JOB_TYPE,
    SHORT_STICKMAN,
    TEMPLATES,
    InvalidParams,
    StageSpec,
    Template,
    TemplateError,
    UnknownTemplate,
    WorkOrderStore,
    build_work_order_operation,
    enqueue_work_order,
    noop_handler,
    parameterise,
    run_work_order,
)


@pytest.fixture()
def store():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        for table in ("studio_work_orders", "studio_stages", "studio_messages"):
            conn.execute(text(f"DELETE FROM {table}"))
    return WorkOrderStore()


def _plan(**kw):
    kw.setdefault("channel_id", "ch1")
    kw.setdefault("length_s", 25)
    kw.setdefault("style", "stickman")
    kw.setdefault("budget_usd", 1.5)
    return parameterise("short_stickman", **kw)


def _tpl(*stages, name="t"):
    return Template(name, "USER_OWNED", {"type": "object"}, tuple(stages))


def test_builtin_template_is_valid_and_names_roles():
    SHORT_STICKMAN.validate()
    roles = {s.role for s in SHORT_STICKMAN.stages}
    assert {"director", "voice_audio", "image_artist", "animator", "editor", "quality_reviewer", "compliance_publisher"} <= roles
    assert list(TEMPLATES) == ["short_stickman"]


def test_template_validation_catches_cycle_unknown_role_missing_dep_duplicates():
    with pytest.raises(TemplateError, match="cycle"):
        _tpl(StageSpec("a", "director", ("b",)), StageSpec("b", "editor", ("a",))).validate()
    with pytest.raises(TemplateError, match="unknown role"):
        _tpl(StageSpec("a", "intern")).validate()
    with pytest.raises(TemplateError, match="dependencies"):
        _tpl(StageSpec("a", "director", ("zzz",))).validate()
    with pytest.raises(TemplateError, match="dependencies"):
        _tpl(StageSpec("a", "director", ("a",))).validate()
    with pytest.raises(TemplateError, match="unique"):
        _tpl(StageSpec("a", "director"), StageSpec("a", "editor")).validate()
    with pytest.raises(TemplateError):
        _tpl().validate()


def test_parameterise_rejects_bad_params():
    for kw in ({"length_s": 5}, {"length_s": 600}, {"style": "anime"}, {"budget_usd": -1}, {"channel_id": ""},
               {"length_s": "25"}, {"length_s": True}):
        with pytest.raises(InvalidParams):
            _plan(**kw)
    with pytest.raises(UnknownTemplate):
        parameterise("long_story", channel_id="c", length_s=20, style="stickman", budget_usd=1)


def test_parameterise_returns_a_plan_with_fixed_stages():
    plan = _plan()
    assert [s["key"] for s in plan["stages"]] == [s.key for s in SHORT_STICKMAN.stages]
    assert plan["params"] == {"channel_id": "ch1", "length_s": 25, "style": "stickman", "budget_usd": 1.5}


def test_noop_run_completes_all_stages_in_order(store):
    bus = MessageBus()
    wo = store.create(_plan())
    order = []

    def handler(ctx):
        order.append(ctx.stage_key)
        assert ctx.brief_id == wo and ctx.channel_id == "ch1"
        return noop_handler(ctx)

    out = asyncio.run(run_work_order(wo, handlers={"noop": handler}, bus=bus, store=store))
    assert out == {"status": "done", "stages_done": 8, "stages_total": 8}
    keys = {s.key: s for s in SHORT_STICKMAN.stages}
    position = {k: i for i, k in enumerate(order)}
    assert sorted(order) == sorted(keys) and all(position[d] < position[k] for k, s in keys.items() for d in s.depends_on)
    assert store.get(wo)["status"] == "done"
    assert all(s["status"] == "done" and s["attempts"] == 1 and s["result"]["fake"] for s in store.stages(wo))
    kinds = {m["kind"] for m in bus.read_all("producer", work_order_id=wo)}
    assert {"task", "result", "handoff"} <= kinds


def test_upstream_results_reach_dependent_stages(store):
    seen = {}

    def handler(ctx):
        seen[ctx.stage_key] = dict(ctx.upstream)
        return {"made": ctx.stage_key}

    wo = store.create(_plan())
    asyncio.run(run_work_order(wo, handlers={"noop": handler}, store=store))
    assert seen["assembly"].keys() == {"narration", "animation", "music"}
    assert seen["assembly"]["music"] == {"made": "music"}


def test_rerun_skips_done_stages_and_reruns_stuck_running(store):
    wo = store.create(_plan())
    calls = []

    def boom_at_animation(ctx):
        calls.append(ctx.stage_key)
        if ctx.stage_key == "animation":
            raise RuntimeError("gpu fell over")
        return {"ok": 1}

    out = asyncio.run(run_work_order(wo, handlers={"noop": boom_at_animation}, store=store))
    assert out["status"] == "failed" and store.get(wo)["status"] == "failed"
    done_before = {s["key"] for s in store.stages(wo) if s["status"] == "done"}
    assert "animation" not in done_before and "pictures" in done_before
    # the failed stage is retried on a re-run (the job manager retry); pretend the process also died mid-stage
    store.mark_stage(wo, "animation", "running")
    calls.clear()

    out = asyncio.run(run_work_order(wo, handlers={"noop": lambda ctx: calls.append(ctx.stage_key) or {"ok": 2}}, store=store))
    assert out["status"] == "done"
    assert not (set(calls) & done_before), "finished stages must not run again"
    assert "animation" in calls


def test_failed_stage_is_retried_on_rerun(store):
    wo = store.create(_plan())
    asyncio.run(run_work_order(wo, handlers={"noop": lambda ctx: (_ for _ in ()).throw(ValueError("bad"))}, store=store))
    stages = {s["key"]: s for s in store.stages(wo)}
    assert stages["concept"]["status"] == "failed"
    out = asyncio.run(run_work_order(wo, handlers={"noop": noop_handler}, store=store))
    assert out["status"] == "done" and {s["key"]: s for s in store.stages(wo)}["concept"]["attempts"] == 2


def test_failed_stage_without_ladder_fails_order(store):
    wo = store.create(_plan())
    out = asyncio.run(run_work_order(wo, handlers={"noop": lambda ctx: (_ for _ in ()).throw(ValueError("bad"))}, store=store))
    assert out["status"] == "failed" and out["stages_done"] == 0
    stage = [s for s in store.stages(wo) if s["status"] == "failed"][0]
    assert stage["key"] == "concept" and stage["error"] == "ValueError"  # class name only: handler text may hold secrets


def test_unknown_handler_name_fails_the_stage(store):
    plan = _plan()
    plan["stages"][0]["handler"] = "nope"
    wo = store.create(plan)
    out = asyncio.run(run_work_order(wo, handlers={"noop": noop_handler}, store=store))
    assert out["status"] == "failed"


def test_cancelled_run_raises(store):
    wo = store.create(_plan())
    with pytest.raises(RuntimeError, match="cancelled"):
        asyncio.run(run_work_order(wo, handlers={"noop": noop_handler}, is_cancelled=lambda: True, store=store))


def test_async_handler_supported(store):
    async def handler(ctx):
        await asyncio.sleep(0)
        return {"a": 1}

    wo = store.create(_plan())
    assert asyncio.run(run_work_order(wo, handlers={"noop": handler}, store=store))["status"] == "done"


def test_channel_id_on_every_row(store):
    wo = store.create(_plan(channel_id="chan-77"))
    asyncio.run(run_work_order(wo, handlers={"noop": noop_handler}, bus=MessageBus(), store=store))
    with db_session.engine.connect() as conn:
        for table in ("studio_work_orders", "studio_stages", "studio_messages"):
            rows = list(conn.execute(text(f"SELECT channel_id FROM {table}")).scalars())
            assert rows and set(rows) == {"chan-77"}, table


def test_factory_registered_and_rehydrates_operation(store):
    wo = store.create(_plan())
    # this is the path a restarted engine takes: persisted job type + input -> operation
    operation = workflow.build_operation(JOB_TYPE, "some-project", {"work_order_id": wo})
    assert operation is not None
    result = operation(None, lambda p, m: None, lambda: False)
    assert result["status"] == "done" and store.get(wo)["status"] == "done"
    with pytest.raises(ValueError):
        build_work_order_operation("p", {})


def test_enqueue_creates_project_and_queues_with_the_job_type(store):
    from engine.database.models import Base
    Base.metadata.create_all(bind=db_session.engine)
    wo = store.create(_plan())
    captured = {}

    def fake_enqueue(project_id, job_type, operation, **kw):
        captured.update(project_id=project_id, job_type=job_type, kw=kw, op=operation)
        return "job-1"

    from engine.database.session import SessionLocal
    with SessionLocal() as db:
        project_id, job_id = enqueue_work_order(db, wo, enqueue=fake_enqueue)
    assert job_id == "job-1" and captured["job_type"] == JOB_TYPE and captured["kw"]["job_input"] == {"work_order_id": wo}
    assert captured["kw"]["requires_gpu"] is False
    row = store.get(wo)
    assert (row["project_id"], row["job_id"]) == (project_id, "job-1")


def test_production_operation_raises_when_the_order_does_not_finish_and_uses_a_ladder(store):
    from engine.studio_team import workorders
    from engine.studio_team.approvals import ApprovalStore
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_approvals"))
    wo = store.create(_plan())
    workorders.register_stage_handler("noop", lambda ctx: (_ for _ in ()).throw(RuntimeError("gpu")))
    try:
        operation = build_work_order_operation("p", {"work_order_id": wo})
        with pytest.raises(workorders.WorkOrderStopped) as info:
            operation(None, lambda p, m: None, lambda: False)
    finally:
        workorders.register_stage_handler("noop", workorders.noop_handler)
    assert info.value.retryable is False  # the job manager shows "stopped for review", not success
    assert store.get(wo)["status"] == "waiting_manager"
    assert [i["kind"] for i in ApprovalStore().list(state="pending")] == ["stuck_stage"]  # the ladder ran


def test_enqueue_refuses_a_work_order_that_is_already_queued(store):
    from engine.database.models import Base
    from engine.database.session import SessionLocal
    Base.metadata.create_all(bind=db_session.engine)
    wo = store.create(_plan())
    with SessionLocal() as db:
        enqueue_work_order(db, wo, enqueue=lambda *a, **k: "job-1")
        with pytest.raises(ValueError, match="already"):
            enqueue_work_order(db, wo, enqueue=lambda *a, **k: "job-2")
        store.set_status(wo, "waiting_manager")
        assert enqueue_work_order(db, wo, enqueue=lambda *a, **k: "job-3")[1] == "job-3"


def test_a_cancelled_run_does_not_leave_the_order_running_so_it_can_be_enqueued_again(store):
    from engine.database.models import Base
    from engine.database.session import SessionLocal
    Base.metadata.create_all(bind=db_session.engine)
    wo = store.create(_plan())
    with pytest.raises(RuntimeError, match="cancelled"):
        asyncio.run(run_work_order(wo, handlers={"noop": noop_handler}, is_cancelled=lambda: True, store=store))
    assert store.get(wo)["status"] == "failed"
    with SessionLocal() as db:
        assert enqueue_work_order(db, wo, enqueue=lambda *a, **k: "job-9")[1] == "job-9"


def test_ensure_tables_adds_the_t3_column_to_an_older_table():
    from engine.studio_team.collab_db import ensure_collab_tables
    with db_session.engine.begin() as conn:
        conn.execute(text("ALTER TABLE studio_stages DROP COLUMN t3_consulted"))
    ensure_collab_tables()
    with db_session.engine.connect() as conn:
        assert conn.execute(text("SELECT t3_consulted FROM studio_stages LIMIT 1")).fetchall() is not None
