"""Shared PanelFlow persistent memory tools exposed cleanly to Studio Team agents."""
from __future__ import annotations

from typing import Optional

from engine.database.session import SessionLocal
from engine.memory.store import (
    ensure_memory_tables,
    get_capsule,
    list_decisions,
    list_threads,
    record_decision,
    search_turns_fts,
)

from .tools import ToolContext, ToolRegistry, ToolSpec


def build_agent_memory_preamble(
    *,
    thread_id: Optional[str] = None,
    project_id: Optional[str] = None,
) -> str:
    """Build a compact shared-memory preamble for AgentRuntime runs when bound to a project/thread."""
    if not thread_id and not project_id:
        return ""
    with SessionLocal() as db:
        ensure_memory_tables(db.get_bind())
        lines = ["[SHARED PROJECT MEMORY CONTEXT]"]
        eff_project = project_id
        if thread_id:
            cap = get_capsule(db, thread_id)
            if cap:
                if cap.get("objective"):
                    lines.append(f"Objective: {cap['objective']}")
                if cap.get("summary_md"):
                    lines.append(f"Summary: {cap['summary_md']}")
                if cap.get("decisions"):
                    lines.append("Locked Decisions: " + "; ".join(cap["decisions"][:8]))
                if cap.get("constraints"):
                    lines.append("Constraints: " + "; ".join(cap["constraints"][:8]))
            if not eff_project:
                from engine.memory.store import get_thread

                t = get_thread(db, thread_id)
                if t:
                    eff_project = t["project_id"]
        if eff_project:
            decs = list_decisions(db, project_id=eff_project, active_only=True)
            if decs:
                lines.append(
                    "Project Rules: " + "; ".join(f"[{d['kind']}] {d['title']}" for d in decs[-8:])
                )
        return "\n".join(lines) if len(lines) > 1 else ""


def register_memory_tools(registry: ToolRegistry) -> None:
    """Register read/search/record memory tools without touching any approval/publish routes."""

    def memory_search(
        ctx: ToolContext,
        query: str,
        project_id: str = "",
        thread_id: str = "",
        limit: int = 5,
    ) -> dict:
        with SessionLocal() as db:
            ensure_memory_tables(db.get_bind())
            hits = search_turns_fts(
                db,
                query,
                project_id=project_id or None,
                thread_id=thread_id or None,
                limit=max(1, min(int(limit or 5), 15)),
            )
            return {
                "count": len(hits),
                "results": [
                    {
                        "seq": h["seq"],
                        "thread_id": h["thread_id"],
                        "provider_id": h["provider_id"] or h["role"],
                        "content": h["content"][:700],
                    }
                    for h in hits
                ],
            }

    registry.register(
        ToolSpec(
            name="memory_search",
            description="Search shared multi-AI conversation history via SQLite FTS5 for past facts or code context.",
            params={
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string", "minLength": 2, "maxLength": 400},
                    "project_id": {"type": "string", "maxLength": 64},
                    "thread_id": {"type": "string", "maxLength": 64},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 15},
                },
            },
            func=memory_search,
            max_result_chars=3500,
        )
    )

    def memory_get_capsule(
        ctx: ToolContext,
        thread_id: str = "",
        project_id: str = "default",
    ) -> dict:
        with SessionLocal() as db:
            ensure_memory_tables(db.get_bind())
            tid = thread_id
            if not tid:
                threads = list_threads(db, project_id=project_id or None, limit=1)
                tid = threads[0]["id"] if threads else ""
            cap = get_capsule(db, tid) if tid else None
            decisions = list_decisions(db, project_id=project_id or None, active_only=True)
            return {
                "thread_id": tid or None,
                "capsule": cap,
                "project_decisions": [
                    {"kind": d["kind"], "title": d["title"], "detail": d["detail"][:250]}
                    for d in decisions[-12:]
                ],
            }

    registry.register(
        ToolSpec(
            name="memory_get_capsule",
            description="Fetch the current Working Memory Capsule and project-wide locked decisions/constraints.",
            params={
                "type": "object",
                "properties": {
                    "thread_id": {"type": "string", "maxLength": 64},
                    "project_id": {"type": "string", "maxLength": 64},
                },
            },
            func=memory_get_capsule,
            max_result_chars=3500,
        )
    )

    def memory_record_finding(
        ctx: ToolContext,
        title: str,
        detail: str = "",
        kind: str = "decision",
        project_id: str = "default",
        thread_id: str = "",
    ) -> dict:
        rec = None
        with SessionLocal() as db:
            ensure_memory_tables(db.get_bind())
            rec = record_decision(
                db,
                project_id=project_id or "default",
                source_thread_id=thread_id or None,
                provider_id=f"agent:{ctx.agent_id}",
                kind=kind,
                title=title,
                detail=detail,
            )
        return {"recorded": True, "id": rec["id"], "kind": rec["kind"], "title": rec["title"]}

    registry.register(
        ToolSpec(
            name="memory_record_finding",
            description="Record an architectural finding, constraint, or verified technical decision into shared memory.",
            params={
                "type": "object",
                "required": ["title"],
                "properties": {
                    "title": {"type": "string", "minLength": 3, "maxLength": 255},
                    "detail": {"type": "string", "maxLength": 1500},
                    "kind": {"type": "string", "enum": ["decision", "constraint", "rejection"]},
                    "project_id": {"type": "string", "maxLength": 64},
                    "thread_id": {"type": "string", "maxLength": 64},
                },
            },
            func=memory_record_finding,
            max_result_chars=1200,
        )
    )
