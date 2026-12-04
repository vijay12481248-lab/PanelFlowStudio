"""Shared Memory, Decision Ledger, Capsule, FTS5 & MessageBus adapter for Researcher Agent."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from engine.memory.store import (
    create_thread,
    ensure_memory_tables,
    get_capsule,
    list_decisions,
    record_decision,
    search_turns_fts,
    upsert_capsule,
)
from engine.studio_team.bus import MessageBus

from .schemas import ResearchHandoffPacket

log = logging.getLogger("panelflow.studio_team.viral.researcher_memory")


def _bus_send(bus: Optional[MessageBus], **kw: Any) -> Optional[int]:
    if bus is None:
        return None
    try:
        body = kw.get("body")
        if body is not None:
            raw = json.dumps(body, default=str)
            if len(raw) > 7600:
                kw["body"] = {"summary": raw[:7200], "truncated": True}
        return bus.send(**kw)
    except Exception as exc:  # noqa: BLE001
        log.warning("Researcher MessageBus write skipped (%s)", type(exc).__name__)
        return None


def ensure_research_thread(
    db: Session,
    *,
    project_id: str,
    work_order_id: str,
    niche_hint: str,
) -> Dict[str, Any]:
    """Create a canonical cross-provider Shared Memory thread for this research cycle."""
    ensure_memory_tables(db.get_bind())
    return create_thread(
        db,
        title=f"Researcher [{work_order_id[:8]}]: {niche_hint[:60]}",
        project_id=project_id,
        active_provider="chatgpt",
        fallback_chain=["chatgpt", "meta_ai", "gemini", "ollama"],
        auto_failover=True,
        objective=f"Discover trending topic, pass 3/3 view consensus, and draft script for {niche_hint[:120]}",
    )


def fetch_prior_research_context(
    db: Session,
    *,
    project_id: str,
    query: str,
    limit: int = 8,
) -> Dict[str, Any]:
    """Retrieve previously approved/rejected research topics & relevant memory turns via FTS5."""
    ensure_memory_tables(db.get_bind())
    decs = list_decisions(db, project_id=project_id, active_only=True)
    avoided: List[str] = []
    approved_topics: List[str] = []
    for d in decs[-24:]:
        if d["kind"] in ("angle_rejected", "script_rejected", "rejection"):
            avoided.append(d["title"])
        elif d["kind"] in ("angle_approved", "script_approved", "decision"):
            approved_topics.append(d["title"])

    fts_hits: List[Dict[str, Any]] = []
    if (query or "").strip():
        try:
            hits = search_turns_fts(db, query, project_id=project_id, limit=max(1, min(limit, 12)))
            fts_hits = [
                {
                    "seq": h["seq"],
                    "provider_id": h.get("provider_id") or h.get("role"),
                    "content": str(h.get("content") or "")[:400],
                }
                for h in hits
            ]
        except Exception:  # noqa: BLE001
            fts_hits = []

    return {
        "avoided_topics": avoided[-10:],
        "past_approved": approved_topics[-10:],
        "recent_decisions": [
            {"id": d["id"], "kind": d["kind"], "title": d["title"]} for d in decs[-12:]
        ],
        "fts_hits": fts_hits,
    }


def log_research_decision(
    db: Session,
    *,
    project_id: str,
    thread_id: Optional[str],
    kind: str,
    title: str,
    detail_obj: Any,
    provider_id: str = "agent:researcher",
) -> str:
    """Persist a structured decision/rejection/vote record into Shared Memory."""
    ensure_memory_tables(db.get_bind())
    detail = (
        detail_obj
        if isinstance(detail_obj, str)
        else json.dumps(detail_obj, ensure_ascii=False, default=str)
    )
    if len(detail) > 2500:
        detail = detail[:2490] + "..."
    rec = record_decision(
        db,
        project_id=project_id,
        source_thread_id=thread_id,
        provider_id=provider_id,
        kind=kind,
        title=title[:255],
        detail=detail,
    )
    return str(rec["id"])


def update_research_capsule(
    db: Session,
    *,
    thread_id: str,
    objective: Optional[str] = None,
    summary_md: Optional[str] = None,
    decisions: Optional[List[str]] = None,
    constraints: Optional[List[str]] = None,
    open_questions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Update the phase Working Memory Capsule cleanly without losing prior decisions."""
    cur = get_capsule(db, thread_id) or {}
    merged_decs = list(cur.get("decisions") or [])
    for d in decisions or []:
        if d and d not in merged_decs:
            merged_decs.append(d)
    merged_cons = list(cur.get("constraints") or [])
    for c in constraints or []:
        if c and c not in merged_cons:
            merged_cons.append(c)
    return upsert_capsule(
        db,
        thread_id=thread_id,
        objective=objective if objective is not None else cur.get("objective"),
        summary_md=summary_md if summary_md is not None else cur.get("summary_md"),
        decisions=merged_decs[-20:],
        constraints=merged_cons[-20:],
        open_questions=open_questions if open_questions is not None else cur.get("open_questions"),
    )


def publish_handoff_to_bus(
    bus: Optional[MessageBus],
    *,
    handoff: ResearchHandoffPacket,
    channel_id: str,
) -> Optional[int]:
    """Publish ResearchHandoffPacket onto MessageBus for Director or Manager review."""
    if handoff.consensus_status == "APPROVED_3_OF_3":
        return _bus_send(
            bus,
            kind="handoff",
            sender="producer",
            recipient="director",
            channel_id=channel_id,
            work_order_id=handoff.work_order_id,
            stage_key="concept",
            subject=f"Research 3/3 Approved: {handoff.chosen_topic[:110]}",
            body=handoff.model_dump(mode="json"),
        )
    return _bus_send(
        bus,
        kind="escalation",
        sender="producer",
        recipient="manager",
        channel_id=channel_id,
        work_order_id=handoff.work_order_id,
        stage_key="trend_research",
        subject=f"Research needs owner decision ({handoff.consensus_status})",
        body={
            "chosen_topic": handoff.chosen_topic,
            "consensus_status": handoff.consensus_status,
            "angle_consensus": handoff.angle_consensus,
            "script_consensus": handoff.script_consensus,
            "watchout_retention_risks": handoff.watchout_retention_risks,
        },
    )
