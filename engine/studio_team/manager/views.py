"""Read models for the manager: agents, budget and inbox cards. Computed from the stores, never from a stored flag."""
from __future__ import annotations

import time
from typing import Any, List, Optional

from ..agents import AGENTS
from ..approvals import gates_ready
from ..defaults import ROLE_IDS

ESTIMATED_BASELINE_NOTE = "estimated, not measured: see docs/STUDIO_TEAM.md (Plan G section)"


def agents_view(profiles: Any, ledger: Any, bus: Any) -> List[dict]:
    """One row per role: brain (backend and model of the first target), tier, cost, last activity (latest ledger call or bus message)."""
    spend = ledger.breakdown()["by_agent"]
    out = []
    for role in ROLE_IDS:
        prof = profiles.get(role)
        first = prof.targets[0] if prof.targets else None
        row = spend.get(role, {})
        last_msg = 0.0
        try:
            msgs = bus.inbox(role, limit=1)
            last_msg = max((m["ts"] for m in msgs), default=0.0)
        except Exception:  # noqa: BLE001 - an unreadable bus only blanks the "last activity" cell
            pass
        out.append({
            "role": role, "title": AGENTS[role].title, "job": AGENTS[role].job, "tier": prof.tier.name,
            "brain": {"backend": first.backend.value, "model": first.model} if first else None,
            "allow_cloud": prof.allow_cloud, "calls": row.get("calls", 0), "tokens": row.get("tokens", 0),
            "cost_usd": row.get("cost_usd", "0.000000"), "last_activity": max(row.get("last_ts", 0.0), last_msg) or None,
        })
    return out


def budget_view(ledger: Any, work_orders: Any, baseline: Optional[dict] = None) -> dict:
    """Ledger totals (frontier share is the ledger's own definition) plus tokens per finished video and per role."""
    summary = ledger.summary()
    parts = ledger.breakdown()
    orders = work_orders.list(500)
    done = [o for o in orders if o["status"] == "done"]
    done_tokens = sum(parts["by_brief"].get(o["id"], {}).get("tokens", 0) for o in done)
    return {
        "summary": summary,
        "by_role": {k: {"tokens": v["tokens"], "calls": v["calls"], "cost_usd": v["cost_usd"]} for k, v in parts["by_agent"].items()},
        "finished_videos": len(done),
        "tokens_per_finished_video": (done_tokens // len(done)) if done else None,
        "baseline": baseline or {"status": "not recorded"},
    }


def card_view(card: dict, approvals: Any) -> dict:
    """An inbox card as the manager sees it: gate evidence stays in the payload; ``ready_effective`` is false while a
    licence question for the same work order is still open (the store also refuses the approval)."""
    out = dict(card)
    blockers: List[str] = []
    if card["kind"] == "finished_video":
        payload = card.get("payload") or {}
        if "gates" in payload and not gates_ready(payload):
            blockers.append("quality gates not all passed (override each open gate with a reason)")
        elif "gates" not in payload and payload.get("ready") is False:
            blockers.append("quality gates not all passed")
        if card.get("work_order_id"):
            open_q = [c for c in approvals.list(kind="licence_question", state="pending") if c["work_order_id"] == card["work_order_id"]]
            if open_q:
                blockers.append(f"licence question #{open_q[0]['id']} is still open")
    out["blockers"] = blockers
    out["ready_effective"] = card["kind"] == "finished_video" and not blockers
    return out


def age_text(ts: Optional[float]) -> str:
    if not ts:
        return "never"
    s = max(0, int(time.time() - ts))
    return f"{s}s ago" if s < 120 else f"{s // 60}m ago" if s < 7200 else f"{s // 3600}h ago"
