"""The manager's briefs: a brief is a work order plus the owner's topic text. Submit, list, stage board, redo."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from ..workorders import InvalidParams, WorkOrderStore, parameterise

FORMATS = ("short_stickman",)  # one template exists; more join when their templates do
MAX_TOPIC = 200
MAX_BRIEF = 2000
Enqueue = Callable[[str], Tuple[str, str]]


class BriefError(ValueError):
    pass


def submit_brief(*, channel_id: str, fmt: str, topic: str, text: str = "", budget_usd: float = 0.0, length_s: int = 25,
                 channels: Any, enqueue: Optional[Enqueue] = None, store: Optional[WorkOrderStore] = None) -> dict:
    """Plan a work order from the brief and (when ``enqueue`` is given) queue its job. Returns the order id, the spec slug and the job id."""
    from ..shorts import parameterise_real  # noqa: PLC0415
    from ..shorts.director import slug_for  # noqa: PLC0415

    if fmt not in FORMATS:
        raise BriefError(f"unknown format {fmt!r}; known: {', '.join(FORMATS)}")
    topic = " ".join(str(topic).split())
    text = str(text or "").strip()
    if not 3 <= len(topic) <= MAX_TOPIC:
        raise BriefError(f"the topic must be 3-{MAX_TOPIC} characters")
    if len(text) > MAX_BRIEF:
        raise BriefError(f"the brief text may be at most {MAX_BRIEF} characters")
    if not channels.known(channel_id):
        raise BriefError(f"unknown channel {channel_id!r}")
    store = store or WorkOrderStore()
    import uuid  # noqa: PLC0415 - the slug needs a unique prefix before the order exists

    slug = slug_for(uuid.uuid4().hex, topic)
    try:
        plan = parameterise_real(channel_id=channel_id, length_s=length_s, style="stickman", budget_usd=budget_usd,
                                 spec_slug=slug, brief={"topic": topic, "text": text})
    except InvalidParams as exc:
        raise BriefError(str(exc)) from None
    wo_id = store.create(plan)
    job_id = None
    if enqueue is not None:
        _, job_id = enqueue(wo_id)
    return {"id": wo_id, "spec_slug": slug, "job_id": job_id, "status": store.get(wo_id)["status"]}


def board(wo_id: str, *, store: Optional[WorkOrderStore] = None, approvals: Any = None, views: Any = None) -> dict:
    """Work order with its stage board and the inbox cards that belong to it."""
    store = store or WorkOrderStore()
    order = store.get(wo_id)
    stages = store.stages(wo_id)
    done = sum(1 for s in stages if s["status"] == "done")
    cards: List[dict] = []
    if approvals is not None:
        cards = [(views(c, approvals) if views else c) for c in approvals.list() if c["work_order_id"] == wo_id]
    params = order.get("params") or {}
    brief = params.get("brief") or {}
    return {
        "id": order["id"], "channel_id": order["channel_id"], "template": order["template"], "status": order["status"],
        "error": order["error"], "topic": brief.get("topic"), "spec_slug": params.get("spec_slug"), "progress": f"{done}/{len(stages)}",
        "budget_usd": order["budget_usd"], "created_at": order["created_at"], "updated_at": order["updated_at"],
        "stages": [{"key": s["key"], "role": s["role"], "status": s["status"], "attempts": s["attempts"], "error": s["error"],
                    "result": _small(s["result"])} for s in stages],
        "cards": [{"id": c["id"], "kind": c["kind"], "state": c["state"], "title": c["title"]} for c in cards],
    }


def _small(result: Any, limit: int = 300) -> Any:
    if result is None:
        return None
    text = str(result)
    return result if len(text) <= limit else text[: limit - 1] + "…"


def list_briefs(*, store: Optional[WorkOrderStore] = None, limit: int = 50) -> List[dict]:
    store = store or WorkOrderStore()
    out = []
    for o in store.list(limit):
        params = o.get("params") or {}
        done = sum(1 for s in store.stages(o["id"]) if s["status"] == "done")
        total = len(store.stages(o["id"]))
        out.append({"id": o["id"], "channel_id": o["channel_id"], "template": o["template"], "status": o["status"],
                    "topic": (params.get("brief") or {}).get("topic"), "progress": f"{done}/{total}", "created_at": o["created_at"]})
    return out


def redo(wo_id: str, stage: str, *, source: str, approvals: Any, enqueue: Optional[Enqueue] = None,
         store: Optional[WorkOrderStore] = None, note: str = "redo requested") -> dict:
    """The manager asks for a stage (and everything after it) to run again. Pending finished-video and stuck-stage cards of this order are closed
    as `redo` (their evidence is of the old run); finished stages before ``stage`` never run again."""
    store = store or WorkOrderStore()
    try:
        n = store.reset_from(wo_id, stage)
    except KeyError as exc:
        raise BriefError(str(exc.args[0])) from None
    except ValueError as exc:
        raise BriefError(str(exc)) from None
    for kind in ("finished_video", "stuck_stage"):
        for card in approvals.list(state="pending", kind=kind):
            if card["work_order_id"] == wo_id:
                approvals.decide(card["id"], "redo", source=source, note=note[:1000])
    job_id = None
    if enqueue is not None:
        _, job_id = enqueue(wo_id)
    return {"id": wo_id, "reset_stages": n, "job_id": job_id}
