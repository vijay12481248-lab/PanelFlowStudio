"""Work orders: stage graphs from FIXED templates, run as a durable JobManager job (spec 5.4 and 12.2).

A brief type has a template (stages, the role that owns each, dependencies). The Producer only parameterises it
(channel, length, style, budget) with ``parameterise``; it does not invent stages. Stage state lives in the app
database, so a restart re-runs the job and stages already ``done`` are skipped (a stage left ``running`` by a
crash, or ``failed`` before a re-run, runs again). Real stage handlers arrive in Plan F; Plan D ships a fake ``noop`` handler only.

Log lines carry ids and statuses, never stage results.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import select

from .bus import MessageBus
from .collab_db import (
    StudioStageRecord,
    StudioWorkOrderRecord,
    ensure_collab_tables,
    run_in_session,
)
from .defaults import all_role_ids
from .tools import ToolArgError, cap_result, validate_args

log = logging.getLogger("panelflow.studio_team.workorders")

JOB_TYPE = "STUDIO_WORK_ORDER"


CATEGORIES = ("generic", "engine_defect", "licence", "budget")


class StageError(Exception):
    """A stage handler may raise this to say what kind of failure it is. Its message is written on purpose by the
    handler and is the ONLY handler error text that is stored, shown on an inbox card or sent to a model."""

    def __init__(self, message: str, category: str = "generic"):
        super().__init__(message)
        self.category = category if category in CATEGORIES else "generic"


def safe_error(exc: BaseException) -> str:
    """Error text that may be stored: the class name, plus the message only for a deliberate ``StageError``.
    Any other exception's text can hold SQL, parameters, paths, prompts or tool output."""
    if isinstance(exc, StageError):
        return f"StageError: {str(exc)[:200]}"
    return type(exc).__name__


class WorkOrderStopped(RuntimeError):
    """The work order did not finish (failed, or waiting for the manager). Not retried automatically."""

    retryable = False  # the job manager then shows "Job stopped for review" instead of a success


class UnknownTemplate(ValueError):
    pass


class InvalidParams(ValueError):
    pass


class TemplateError(ValueError):
    pass


# ----- templates -----

@dataclass(frozen=True)
class StageSpec:
    key: str
    role: str
    depends_on: Tuple[str, ...] = ()
    handler: str = "noop"


@dataclass(frozen=True)
class Template:
    name: str
    rights_status: str  # RightsStatus value of the tracking project
    params_schema: dict
    stages: Tuple[StageSpec, ...]

    def validate(self) -> None:
        keys = [s.key for s in self.stages]
        if len(set(keys)) != len(keys) or not keys:
            raise TemplateError(f"{self.name}: stage keys must be unique and non-empty")
        for s in self.stages:
            if s.role not in all_role_ids():
                raise TemplateError(f"{self.name}: stage {s.key!r} has unknown role {s.role!r}")
            missing = [d for d in s.depends_on if d not in keys]
            if missing or s.key in s.depends_on:
                raise TemplateError(f"{self.name}: stage {s.key!r} has bad dependencies {list(s.depends_on)}")
        done: set = set()  # acyclic: repeatedly take stages whose dependencies are met
        remaining = list(self.stages)
        while remaining:
            ready = [s for s in remaining if set(s.depends_on) <= done]
            if not ready:
                raise TemplateError(f"{self.name}: the stage graph has a cycle")
            done |= {s.key for s in ready}
            remaining = [s for s in remaining if s.key not in done]


SHORT_STICKMAN = Template(
    name="short_stickman",
    rights_status="USER_OWNED",
    params_schema={"type": "object", "required": ["channel_id", "length_s", "style", "budget_usd"], "properties": {
        "channel_id": {"type": "string", "minLength": 1, "maxLength": 128},
        "length_s": {"type": "integer", "minimum": 15, "maximum": 60},
        "style": {"type": "string", "enum": ["stickman"]},
        "budget_usd": {"type": "number", "minimum": 0, "maximum": 1000},
    }},
    stages=(
        StageSpec("concept", "director"),
        StageSpec("narration", "voice_audio", ("concept",)),
        StageSpec("pictures", "image_artist", ("concept",)),
        StageSpec("music", "voice_audio", ("concept",)),
        StageSpec("animation", "animator", ("pictures",)),
        StageSpec("assembly", "editor", ("narration", "animation", "music")),
        StageSpec("review", "quality_reviewer", ("assembly",)),
        StageSpec("packaging", "compliance_publisher", ("review",)),
    ),
)

TEMPLATES: Dict[str, Template] = {SHORT_STICKMAN.name: SHORT_STICKMAN}
_EXTRA_TEMPLATES: Dict[str, Template] = {}
for _t in TEMPLATES.values():
    _t.validate()


def register_template(template: Template) -> None:
    """Register an additional validated work-order template (e.g. ``viral_short``)."""
    template.validate()
    _EXTRA_TEMPLATES[template.name] = template


def get_template(name: str) -> Template:
    tpl = TEMPLATES.get(name) or _EXTRA_TEMPLATES.get(name)
    if tpl is None and name.startswith("viral_"):
        from .viral.crew import register_viral_handlers  # noqa: PLC0415

        register_viral_handlers()
        tpl = TEMPLATES.get(name) or _EXTRA_TEMPLATES.get(name)
    if tpl is None and name.startswith("game_"):
        from engine.game_studio.crew import register_game_studio_crew  # noqa: PLC0415

        register_game_studio_crew()
        tpl = TEMPLATES.get(name) or _EXTRA_TEMPLATES.get(name)
    if tpl is None:
        known = sorted(set(TEMPLATES) | set(_EXTRA_TEMPLATES))
        raise UnknownTemplate(f"no template {name!r}; known: {', '.join(known)}")
    return tpl


def parameterise(template: str, *, channel_id: str, length_s: int, style: str, budget_usd: float) -> dict:
    """The Producer's whole job for a known brief type: fill in the parameters. Returns a plan dict."""
    tpl = get_template(template)
    params = {"channel_id": channel_id, "length_s": length_s, "style": style, "budget_usd": budget_usd}
    try:
        validate_args(tpl.params_schema, params)
    except ToolArgError as exc:
        raise InvalidParams(str(exc)) from None
    return {
        "template": tpl.name, "channel_id": channel_id, "params": params, "budget_usd": float(budget_usd),
        "rights_status": tpl.rights_status,
        "stages": [{"key": s.key, "role": s.role, "handler": s.handler, "depends_on": list(s.depends_on)} for s in tpl.stages],
    }


# Only the owner's own or public-domain / CC material may go to a cloud brain; anything else is rights-gated.
NOT_RIGHTS_GATED = frozenset({"USER_OWNED", "PUBLIC_DOMAIN", "CREATIVE_COMMONS"})


# ----- stage handlers -----

@dataclass
class StageContext:
    work_order_id: str
    channel_id: str
    stage_key: str
    role: str
    params: dict
    upstream: Dict[str, Any]  # results of finished stages this one depends on
    settings: dict = field(default_factory=dict)  # changed by the escalation ladder between attempts
    brief_id: Optional[str] = None  # = work order id: pass to the runtime/router so the budget sees the spend
    rights_gated: bool = False  # third-party material: pass to the runtime/router so it never reaches a cloud brain


StageHandler = Callable[[StageContext], Any]


def noop_handler(ctx: StageContext) -> dict:
    """Fake handler used until Plan F: does nothing real."""
    return {"fake": True, "stage": ctx.stage_key, "role": ctx.role}


STAGE_HANDLERS: Dict[str, StageHandler] = {"noop": noop_handler}


def register_stage_handler(name: str, fn: StageHandler) -> None:
    STAGE_HANDLERS[name] = fn


async def _call(fn: Callable, *args: Any) -> Any:
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)
    out = await asyncio.to_thread(fn, *args)
    return await out if inspect.isawaitable(out) else out


# ----- store -----

def _wo_dict(row: StudioWorkOrderRecord) -> dict:
    return {
        "id": row.id, "channel_id": row.channel_id, "template": row.template, "params": row.params,
        "status": row.status, "project_id": row.project_id, "job_id": row.job_id, "budget_usd": row.budget_usd,
        "error": row.error, "created_at": row.created_at, "updated_at": row.updated_at,
    }


def _stage_dict(row: StudioStageRecord) -> dict:
    return {
        "key": row.stage_key, "role": row.role, "handler": row.handler, "depends_on": list(row.depends_on or []),
        "status": row.status, "attempts": row.attempts, "result": row.result, "error": row.error,
        "channel_id": row.channel_id, "work_order_id": row.work_order_id,
    }


def _holds_a_live_job(session, wo) -> bool:
    """Is this order running, or queued with a job? An order whose job has FAILED, finished or vanished (a restart that used up the job's
    retry, a crash) is an ORPHAN: it still says 'running' but nothing works on it, so redo and enqueue must be allowed."""
    if wo.status not in ("running", "planned") or (wo.status == "planned" and not wo.job_id):
        return False
    if not wo.job_id:
        return True
    from engine.database.models import JobRecord  # noqa: PLC0415

    job = session.get(JobRecord, wo.job_id)
    return job is None or str(job.status).upper() not in ("FAILED", "SUCCEEDED", "CANCELLED", "CANCELED")


class WorkOrderStore:
    def __init__(self) -> None:
        ensure_collab_tables()

    def create(self, plan: dict) -> str:
        wo_id = uuid.uuid4().hex[:16]
        now = time.time()

        def write(session) -> None:
            session.add(StudioWorkOrderRecord(
                id=wo_id, channel_id=plan["channel_id"], template=plan["template"], params=plan["params"],
                status="planned", budget_usd=plan.get("budget_usd"), created_at=now, updated_at=now,
            ))
            for s in plan["stages"]:
                session.add(StudioStageRecord(
                    work_order_id=wo_id, channel_id=plan["channel_id"], stage_key=s["key"], role=s["role"],
                    handler=s.get("handler", "noop"), depends_on=list(s["depends_on"]), status="pending",
                    attempts=0, updated_at=now,
                ))

        run_in_session(write, write=True)
        log.info("work order %s created template=%s", wo_id, plan["template"])
        return wo_id

    def get(self, wo_id: str) -> dict:
        def read(session) -> dict:
            row = session.get(StudioWorkOrderRecord, wo_id)
            if row is None:
                raise KeyError(f"no work order {wo_id}")
            return _wo_dict(row)

        return run_in_session(read)

    def stages(self, wo_id: str) -> List[dict]:
        def read(session) -> List[dict]:
            stmt = select(StudioStageRecord).where(StudioStageRecord.work_order_id == wo_id).order_by(StudioStageRecord.id)
            return [_stage_dict(r) for r in session.execute(stmt).scalars()]

        return run_in_session(read)

    @staticmethod
    def ready(stages: List[dict]) -> List[dict]:
        done = {s["key"] for s in stages if s["status"] == "done"}
        return [s for s in stages if s["status"] == "pending" and set(s["depends_on"]) <= done]

    def set_status(self, wo_id: str, status: str, error: Optional[str] = None) -> None:
        def write(session) -> None:
            row = session.get(StudioWorkOrderRecord, wo_id)
            row.status, row.error, row.updated_at = status, error, time.time()

        run_in_session(write, write=True)

    def set_job(self, wo_id: str, project_id: str, job_id: str) -> None:
        def write(session) -> None:
            row = session.get(StudioWorkOrderRecord, wo_id)
            row.project_id, row.job_id, row.updated_at = project_id, job_id, time.time()

        run_in_session(write, write=True)

    def mark_stage(self, wo_id: str, key: str, status: str, *, result: Any = None, error: Optional[str] = None,
                   add_attempt: bool = False) -> None:
        def write(session) -> None:
            row = session.execute(select(StudioStageRecord).where(
                StudioStageRecord.work_order_id == wo_id, StudioStageRecord.stage_key == key)).scalar_one()
            row.status, row.updated_at = status, time.time()
            if result is not None:
                row.result = result
            row.error = error
            if add_attempt:
                row.attempts = (row.attempts or 0) + 1

        run_in_session(write, write=True)

    def t3_used(self, wo_id: str, key: str) -> bool:
        def read(session) -> bool:
            row = session.execute(select(StudioStageRecord).where(
                StudioStageRecord.work_order_id == wo_id, StudioStageRecord.stage_key == key)).scalar_one_or_none()
            return bool(row and row.t3_consulted)

        return run_in_session(read)

    def mark_t3(self, wo_id: str, key: str) -> None:
        def write(session) -> None:
            row = session.execute(select(StudioStageRecord).where(
                StudioStageRecord.work_order_id == wo_id, StudioStageRecord.stage_key == key)).scalar_one_or_none()
            if row is not None:
                row.t3_consulted = True

        run_in_session(write, write=True)

    def list(self, limit: int = 50) -> List[dict]:
        """Newest first."""
        def read(session) -> List[dict]:
            stmt = select(StudioWorkOrderRecord).order_by(StudioWorkOrderRecord.created_at.desc()).limit(max(1, min(int(limit), 500)))
            return [_wo_dict(r) for r in session.execute(stmt).scalars()]

        return run_in_session(read)

    def reset_from(self, wo_id: str, key: str) -> int:
        """The manager's redo: stage ``key`` and every stage downstream of it go back to pending; stages before it stay done.
        The order becomes ``planned`` with no job, so ``enqueue_work_order`` accepts it again. Refuses a running order."""
        def write(session) -> int:
            wo = session.get(StudioWorkOrderRecord, wo_id)
            if wo is None:
                raise KeyError(f"no work order {wo_id}")
            if _holds_a_live_job(session, wo):
                raise ValueError("the work order is running or already queued; wait until it stops")
            rows = session.execute(select(StudioStageRecord).where(StudioStageRecord.work_order_id == wo_id)).scalars().all()
            deps = {r.stage_key: set(r.depends_on or []) for r in rows}
            if key not in deps:
                raise KeyError(f"no stage {key!r}")
            hit = {key}
            changed = True
            while changed:
                changed = False
                for k, d in deps.items():
                    if k not in hit and d & hit:
                        hit.add(k)
                        changed = True
            for r in rows:
                if r.stage_key in hit:
                    r.status, r.error = "pending", None
            wo.status, wo.error, wo.job_id, wo.updated_at = "planned", None, None, time.time()
            return len(hit)

        return run_in_session(write, write=True)

    def holds_live_job(self, wo_id: str) -> bool:
        def read(session) -> bool:
            wo = session.get(StudioWorkOrderRecord, wo_id)
            return bool(wo is not None and _holds_a_live_job(session, wo))

        return run_in_session(read)

    def reset_unfinished(self, wo_id: str) -> int:
        """A crash can leave a stage 'running', and a re-run (job retry, manager's redo) retries a 'failed' one:
        both go back to 'pending'. Stages already 'done' are never touched."""
        def write(session) -> int:
            rows = session.execute(select(StudioStageRecord).where(
                StudioStageRecord.work_order_id == wo_id, StudioStageRecord.status.in_(("running", "failed")))).scalars().all()
            for r in rows:
                r.status = "pending"
            return len(rows)

        return run_in_session(write, write=True)


# ----- runner -----

def _notify(bus: Optional[MessageBus], **kw: Any) -> None:
    """The bus is the trail, not the engine: a failed note must not kill the work order."""
    if bus is None:
        return
    try:
        bus.send(**kw)
    except Exception as exc:  # noqa: BLE001 - class name only
        log.error("bus note failed (%s)", type(exc).__name__)


async def _run_work_order(
    work_order_id: str,
    *,
    handlers: Optional[Dict[str, StageHandler]] = None,
    ladder: Any = None,
    bus: Optional[MessageBus] = None,
    is_cancelled: Callable[[], bool] = lambda: False,
    progress: Callable[[float, str], None] = lambda p, m: None,
    store: Optional[WorkOrderStore] = None,
) -> dict:
    """Run every stage of a work order in dependency order. Returns ``{"status", "stages_done", "stages_total"}``.

    With a ``ladder`` (see ``ladder.py``) a failing stage climbs the escalation ladder; without one the first
    failure fails the work order. A ladder that ends in an inbox item leaves the order ``waiting_manager``.
    """
    store = store or WorkOrderStore()
    handlers = handlers if handlers is not None else STAGE_HANDLERS
    wo = store.get(work_order_id)
    channel_id = wo["channel_id"]
    rights_gated = get_template(wo["template"]).rights_status not in NOT_RIGHTS_GATED
    if wo["status"] == "done":
        stages = store.stages(work_order_id)
        return {"status": "done", "stages_done": len(stages), "stages_total": len(stages)}
    store.reset_unfinished(work_order_id)
    store.set_status(work_order_id, "running")

    while True:
        stages = store.stages(work_order_id)
        total = len(stages)
        done_count = sum(1 for s in stages if s["status"] == "done")
        if done_count == total:
            store.set_status(work_order_id, "done")
            progress(1.0, "work order finished")
            return {"status": "done", "stages_done": total, "stages_total": total}
        ready = store.ready(stages)
        if not ready:
            store.set_status(work_order_id, "failed", "no runnable stage (a stage failed or the graph is stuck)")
            return {"status": "failed", "stages_done": done_count, "stages_total": total}
        results = {s["key"]: s["result"] for s in stages if s["status"] == "done"}
        for stage in ready:
            if is_cancelled():
                raise RuntimeError("work order cancelled")
            key, role = stage["key"], stage["role"]
            progress(done_count / total, f"stage {key}")
            handler = handlers.get(stage["handler"])
            store.mark_stage(work_order_id, key, "running", add_attempt=True)
            _notify(bus, kind="task", sender="producer", recipient=role, channel_id=channel_id,
                    work_order_id=work_order_id, stage_key=key, subject=f"stage {key}")
            ctx = StageContext(
                work_order_id=work_order_id, channel_id=channel_id, stage_key=key, role=role, params=wo["params"],
                upstream={d: results.get(d) for d in stage["depends_on"]}, brief_id=work_order_id,
                rights_gated=rights_gated,
            )

            async def execute(settings: dict, _ctx=ctx, _handler=handler) -> Any:
                if _handler is None:
                    raise RuntimeError(f"no stage handler named {stage['handler']!r}")
                _ctx.settings = dict(settings)
                return await _call(_handler, _ctx)

            failure: Optional[str] = None
            category = "generic"
            result: Any = None
            ok = False
            try:
                result = await execute({})
                ok = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - class name + short text of OUR handler's error
                failure = safe_error(exc)
                category = getattr(exc, "category", "generic")
            if not ok and ladder is not None:
                outcome = await ladder.run_stage(ctx, execute, error=failure or "", category=category)
                if outcome.ok:
                    result, ok = outcome.result, True
                else:
                    store.mark_stage(work_order_id, key, "failed", error=failure)
                    store.set_status(work_order_id, "waiting_manager", f"stage {key} is stuck; see the inbox")
                    return {"status": "waiting_manager", "stages_done": done_count, "stages_total": total}
            if not ok:
                store.mark_stage(work_order_id, key, "failed", error=failure)
                store.set_status(work_order_id, "failed", f"stage {key} failed")
                return {"status": "failed", "stages_done": done_count, "stages_total": total}

            store.mark_stage(work_order_id, key, "done", result=result if result is not None else {})
            results[key] = result
            done_count += 1
            _notify(bus, kind="result", sender=role, recipient="producer", channel_id=channel_id,
                    work_order_id=work_order_id, stage_key=key, subject=f"stage {key} done",
                    body={"result": cap_result(result, 2000)})
            for nxt in stages:
                if key in nxt["depends_on"] and nxt["role"] != role:
                    _notify(bus, kind="handoff", sender=role, recipient=nxt["role"], channel_id=channel_id,
                            work_order_id=work_order_id, stage_key=nxt["key"], subject=f"{key} ready for {nxt['key']}")


async def run_work_order(work_order_id: str, *, store: Optional[WorkOrderStore] = None, **kwargs: Any) -> dict:
    """See ``_run_work_order``. If anything raises (cancel, a store error), the order is marked ``failed`` before the
    exception goes on, so it can never stay ``running`` and lock out ``enqueue_work_order``."""
    store = store or WorkOrderStore()
    try:
        return await _run_work_order(work_order_id, store=store, **kwargs)
    except BaseException as exc:
        try:
            store.set_status(work_order_id, "failed", f"stopped: {type(exc).__name__}")
        except Exception as inner:  # noqa: BLE001 - the original exception is the one to raise
            log.error("could not mark work order failed (%s)", type(inner).__name__)
        raise


# ----- JobManager integration (durable: a restart rehydrates through the registered factory) -----

def build_work_order_operation(project_id: str, payload: dict):
    work_order_id = payload.get("work_order_id")
    if not isinstance(work_order_id, str) or not work_order_id:
        raise ValueError("Persisted work order job input is missing work_order_id")

    def operation(db, progress, is_cancelled):
        from .approvals import ApprovalStore  # noqa: PLC0415 - ladder.py imports this module

        from .shorts import register_shorts_handlers  # noqa: PLC0415 - the real stage handlers of the Shorts crew
        from .viral import register_viral_handlers  # noqa: PLC0415

        register_shorts_handlers()
        register_viral_handlers()
        bus = MessageBus()
        from .shorts.hooks import default_ladder  # noqa: PLC0415 - Plan F: Atlas fix and alternative recipes, peer ask, re-plan, frontier consult

        ladder = default_ladder(bus, ApprovalStore())
        out = asyncio.run(run_work_order(
            work_order_id, handlers=STAGE_HANDLERS, ladder=ladder, bus=bus, is_cancelled=is_cancelled, progress=progress,
        ))
        if out["status"] != "done":
            raise WorkOrderStopped(f"work order {work_order_id} is {out['status']}; see the inbox")
        return out

    return operation


def enqueue_work_order(db, work_order_id: str, *, enqueue: Optional[Callable] = None) -> Tuple[str, str]:
    """Create the tracking project and queue the job. Returns ``(project_id, job_id)``."""
    from engine.jobs.workflow import enqueue_project_operation  # noqa: PLC0415
    from engine.projects.service import project_service  # noqa: PLC0415

    store = WorkOrderStore()
    wo = store.get(work_order_id)
    if store.holds_live_job(work_order_id):
        raise ValueError(f"work order {work_order_id} is already queued or running")
    tpl = get_template(wo["template"])
    project = project_service.create_project(
        db, f"Studio Team {wo['template']} {work_order_id}", "LOCAL_FOLDER", tpl.rights_status,
        project_settings={"kind": "studio_work_order", "channel_id": wo["channel_id"], "work_order_id": work_order_id},
    )
    payload = {"work_order_id": work_order_id}
    job_id = (enqueue or enqueue_project_operation)(
        project.id, JOB_TYPE, build_work_order_operation(project.id, payload),
        requires_gpu=False, max_retries=1, job_input=payload,
    )
    store.set_job(work_order_id, project.id, job_id)
    return project.id, job_id


def _register() -> None:
    from engine.jobs.workflow import register_operation_factory  # noqa: PLC0415

    register_operation_factory(JOB_TYPE, build_work_order_operation)


_register()
