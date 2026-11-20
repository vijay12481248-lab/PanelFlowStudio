"""Escalation ladder (spec 5.4): what happens when a stage fails.

Rungs, in order, each logged as an ``escalation`` message with its reason:
1. ``retry_fix``  - retry with changed settings from the Atlas fix recipe;
2. ``alt_recipe`` - the alternative recipe the decision guide names;
3. ``ask_peer``   - ask the relevant peer (e.g. the Editor asks the Image Artist for a redraw);
4. ``replan``     - the Producer re-plans;
5. ``t3_consult`` - ONE frontier consult (``BrainRouter.complete(..., escalate_reason=...)``);
6. ``inbox``      - an item for the manager (an approval-store item; the ladder never decides it).

Pure logic: what each rung actually does is an injected hook ``hook(failure, ctx) -> Offer | None`` (sync or
async). ``None`` means the rung has nothing to offer (logged as skipped, with why); a hook that raises is logged by
class name and skipped. An ``Offer`` carries changed settings, and the stage is run again with them; success ends
the ladder. A defect in PanelFlow itself (category ``engine_defect``) also alerts the Engineer.
"""
from __future__ import annotations

import inspect
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple, Union

from .approvals import ApprovalStore
from .bus import MessageBus
from .schemas import BrainRequest
from .tools import cap_result
from .workorders import CATEGORIES, StageContext, StageError, WorkOrderStore, safe_error  # noqa: F401 (StageError re-exported)

log = logging.getLogger("panelflow.studio_team.ladder")


class Rung(str, Enum):
    RETRY_FIX = "retry_fix"
    ALT_RECIPE = "alt_recipe"
    ASK_PEER = "ask_peer"
    REPLAN = "replan"
    T3_CONSULT = "t3_consult"
    INBOX = "inbox"


RUNGS: Tuple[Rung, ...] = tuple(Rung)
HOOK_RUNGS = RUNGS[:-1]

INBOX_KIND_BY_CATEGORY = {
    "engine_defect": "code_fix",
    "licence": "licence_question",
    "budget": "spend_over_budget",
    "generic": "stuck_stage",
}


@dataclass
class Failure:
    stage_key: str
    role: str
    work_order_id: str
    channel_id: str
    error: str
    category: str = "generic"
    settings: dict = field(default_factory=dict)  # settings of the latest attempt


@dataclass
class Offer:
    settings: dict
    reason: str


@dataclass
class LadderOutcome:
    ok: bool
    result: Any = None
    rung: Optional[str] = None  # the rung that fixed it, or "inbox"
    attempts: int = 1  # includes the failed attempt that started the ladder
    approval_id: Optional[int] = None


Hook = Callable[[Failure, StageContext], Union[Optional[Offer], Awaitable[Optional[Offer]]]]
Execute = Callable[[dict], Awaitable[Any]]


class EscalationLadder:
    def __init__(self, hooks: Dict[Rung, Hook], bus: MessageBus, approvals: ApprovalStore,
                 store: Optional[WorkOrderStore] = None) -> None:
        for rung in hooks:
            if rung not in HOOK_RUNGS:
                raise ValueError(f"{rung!r} is not a rung with a hook")
        self._hooks = dict(hooks)
        self._bus = bus
        self._approvals = approvals
        self._store = store or WorkOrderStore()
        self._t3_used: Set[Tuple[str, str]] = set()  # (work order, stage): one consult only

    def _note(self, ctx: StageContext, rung: Rung, action: str, reason: str, ok: Optional[bool], attempt: int) -> None:
        """Log one rung. The trail must survive a bus problem, so failures are only logged by class name."""
        try:
            self._bus.send(
                kind="escalation", sender=ctx.role, recipient="manager" if rung == Rung.INBOX else "producer",
                channel_id=ctx.channel_id, work_order_id=ctx.work_order_id, stage_key=ctx.stage_key,
                subject=f"{rung.value}: {action}"[:200],
                body={"rung": rung.value, "action": action, "reason": reason[:500], "ok": ok, "attempt": attempt},
            )
        except Exception as exc:  # noqa: BLE001
            log.error("escalation note failed (%s)", type(exc).__name__)
        log.info("ladder wo=%s stage=%s rung=%s action=%s ok=%s", ctx.work_order_id, ctx.stage_key, rung.value, action, ok)

    async def run_stage(self, ctx: StageContext, execute: Execute, *, error: str = "", category: str = "generic") -> LadderOutcome:
        failure = Failure(ctx.stage_key, ctx.role, ctx.work_order_id, ctx.channel_id, error[:300],
                          category if category in INBOX_KIND_BY_CATEGORY else "generic", dict(ctx.settings))
        attempts = 1
        if failure.category == "engine_defect":
            try:
                self._bus.send(
                    kind="alert", sender=ctx.role, recipient="engineer", channel_id=ctx.channel_id,
                    work_order_id=ctx.work_order_id, stage_key=ctx.stage_key,
                    subject=f"defect suspected in stage {ctx.stage_key}", body={"error": failure.error},
                )
            except Exception as exc:  # noqa: BLE001
                log.error("engineer alert failed (%s)", type(exc).__name__)

        for rung in HOOK_RUNGS:
            hook = self._hooks.get(rung)
            if hook is None:
                self._note(ctx, rung, "skipped", "no hook for this rung", None, attempts)
                continue
            if rung == Rung.T3_CONSULT:
                token = (ctx.work_order_id, ctx.stage_key)
                if token in self._t3_used or self._store.t3_used(*token):
                    self._note(ctx, rung, "skipped", "the one frontier consult for this stage was already used", None, attempts)
                    continue
                self._t3_used.add(token)
                self._store.mark_t3(*token)  # survives a re-run or a restart
            try:
                offer = hook(failure, ctx)
                if inspect.isawaitable(offer):
                    offer = await offer
            except Exception as exc:  # noqa: BLE001 - class name only
                self._note(ctx, rung, "skipped", f"hook failed ({type(exc).__name__})", None, attempts)
                continue
            if offer is None:
                self._note(ctx, rung, "skipped", "nothing to offer", None, attempts)
                continue
            if not isinstance(offer, Offer) or not isinstance(offer.settings, dict):
                self._note(ctx, rung, "skipped", "hook returned an invalid offer", None, attempts)
                continue
            settings = {**failure.settings, **offer.settings}
            attempts += 1
            self._note(ctx, rung, "retry with changed settings", offer.reason, None, attempts)
            try:
                result = await execute(settings)
            except Exception as exc:  # noqa: BLE001 - a failed retry is the normal case, not an error here
                failure.error = safe_error(exc)
                failure.settings = settings
                self._note(ctx, rung, "retry failed", failure.error, False, attempts)
                continue
            self._note(ctx, rung, "retry succeeded", offer.reason, True, attempts)
            return LadderOutcome(ok=True, result=result, rung=rung.value, attempts=attempts)

        kind = INBOX_KIND_BY_CATEGORY[failure.category]
        existing = [i for i in self._approvals.list(state="pending", kind=kind, channel_id=ctx.channel_id)
                    if i["work_order_id"] == ctx.work_order_id and (i["payload"] or {}).get("stage") == ctx.stage_key]
        if existing:  # a re-run of a stuck order must not file a second card for the same stage
            approval_id = existing[0]["id"]
            self._note(ctx, Rung.INBOX, "inbox item reused", f"approval item {approval_id} ({kind}) is still pending", None, attempts)
            return LadderOutcome(ok=False, rung=Rung.INBOX.value, attempts=attempts, approval_id=approval_id)
        approval_id = self._approvals.submit(
            kind=kind, channel_id=ctx.channel_id, work_order_id=ctx.work_order_id, requested_by="producer",
            title=f"Stage {ctx.stage_key} is stuck",
            payload={"work_order_id": ctx.work_order_id, "stage": ctx.stage_key, "role": ctx.role,
                     "last_error": failure.error, "attempts": attempts,
                     "note": cap_result("every rung of the escalation ladder was tried", 200)},
        )
        self._note(ctx, Rung.INBOX, "inbox item raised", f"approval item {approval_id} ({kind})", None, attempts)
        return LadderOutcome(ok=False, rung=Rung.INBOX.value, attempts=attempts, approval_id=approval_id)


T3_SCHEMA = {
    "type": "object",
    "properties": {"give_up": {"type": "boolean"}, "settings": {"type": "object"}, "reason": {"type": "string"}},
    "required": ["give_up"],
}


def make_t3_consult(router: Any, agent_id: str = "producer", atlas_ask: Optional[Callable] = None) -> Hook:
    """The rung-5 hook: one structured question through ``router.complete(..., escalate_reason=...)``.

    A ``BrainError`` is NOT caught here: the ladder logs a failing hook by class name and moves on to the inbox.
    """
    async def hook(failure: Failure, ctx: StageContext) -> Optional[Offer]:
        import asyncio  # noqa: PLC0415

        recipe = ""
        if atlas_ask is not None:
            found = await asyncio.to_thread(atlas_ask, f"fix: {failure.error}", failure.role, 3)
            recipe = cap_result([r.get("snippet") for r in found.get("results", [])], 1500)
        prompt = (
            f"A stage of a video work order is stuck after every cheaper step failed.\n"
            f"Stage: {failure.stage_key} (role {failure.role})\nLast error: {failure.error}\n"
            f"Latest settings: {cap_result(failure.settings, 500)}\nKnown recipes: {recipe or 'none found'}\n"
            'Answer with JSON {"give_up": bool, "settings": {changed settings for one more attempt}, "reason": "why"}. '
            "Give up if you cannot name a concrete change."
        )
        req = BrainRequest(
            agent_id=agent_id, prompt=prompt, system="You are the senior consultant of a video crew. Be concrete and brief.",
            output_schema=T3_SCHEMA, brief_id=ctx.brief_id, channel_id=ctx.channel_id, temperature=0.0,
            contains_rights_gated=ctx.rights_gated, max_tokens=4096,
        )
        result = await router.complete(req, escalate_reason=f"stage {failure.stage_key} stuck after all cheaper rungs")
        data = result.data or {}
        settings = data.get("settings")
        if data.get("give_up") is not False or not isinstance(settings, dict) or not settings:
            return None
        return Offer(settings=settings, reason=str(data.get("reason") or "frontier consult")[:300])

    return hook
