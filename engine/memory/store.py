"""CRUD, FTS5 archival recall, and cursor/cooldown helpers for unified chat memory."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, text as sql
from sqlalchemy.orm import Session

from engine.database import session as db_session
from engine.database.models import Base, utc_now
from engine.memory.models import (
    ChatCapsuleRecord,
    ChatProviderCursorRecord,
    ChatThreadRecord,
    ChatTurnRecord,
    ProjectDecisionRecord,
)

DEFAULT_FALLBACK_CHAIN = [
    "chatgpt",
    "claude",
    "gemini",
    "perplexity",
    "deepseek",
    "grok",
    "qwen",
    "meta_ai",
    "ollama",
]
_MEMORY_TABLES = [
    ChatThreadRecord.__table__,
    ChatTurnRecord.__table__,
    ChatCapsuleRecord.__table__,
    ChatProviderCursorRecord.__table__,
    ProjectDecisionRecord.__table__,
]
_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}")


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _normalize_tab_url(url: str | None) -> str:
    """Strip query/fragment parameters so tokens never leak and minor params don't thrash cursors."""
    raw = (url or "").strip()
    if not raw:
        return ""
    return raw.split("#", 1)[0].split("?", 1)[0].rstrip("/")


def ensure_memory_tables(db_engine=None) -> None:
    """Create unified chat/memory tables and the FTS5 virtual table idempotently."""
    target_engine = db_engine or db_session.engine
    Base.metadata.create_all(bind=target_engine, tables=_MEMORY_TABLES)
    with target_engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chat_turns_fts "
            "USING fts5(turn_id UNINDEXED, thread_id UNINDEXED, project_id UNINDEXED, provider_id UNINDEXED, content)"
        )


def _fts_upsert_turn(db: Session, turn: ChatTurnRecord) -> None:
    db.execute(sql("DELETE FROM chat_turns_fts WHERE turn_id = :tid"), {"tid": turn.id})
    if (turn.content or "").strip():
        db.execute(
            sql(
                "INSERT INTO chat_turns_fts (turn_id, thread_id, project_id, provider_id, content) "
                "VALUES (:tid, :thread_id, :project_id, :provider_id, :content)"
            ),
            {
                "tid": turn.id,
                "thread_id": turn.thread_id,
                "project_id": turn.project_id,
                "provider_id": turn.provider_id or "",
                "content": turn.content,
            },
        )


def _thread_dict(rec: ChatThreadRecord) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "project_id": rec.project_id,
        "title": rec.title,
        "active_provider": rec.active_provider,
        "fallback_chain": list(rec.fallback_chain or DEFAULT_FALLBACK_CHAIN),
        "auto_failover": bool(rec.auto_failover),
        "status": rec.status,
        "metadata": dict(rec.metadata_json or {}),
        "created_at": _iso(rec.created_at),
        "updated_at": _iso(rec.updated_at),
    }


def _turn_dict(rec: ChatTurnRecord) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "thread_id": rec.thread_id,
        "project_id": rec.project_id,
        "seq": rec.seq,
        "role": rec.role,
        "provider_id": rec.provider_id,
        "model_label": rec.model_label,
        "external_session_url": rec.external_session_url,
        "status": rec.status,
        "latency_ms": rec.latency_ms,
        "content": rec.content,
        "pin_kind": rec.pin_kind,
        "metadata": dict(rec.metadata_json or {}),
        "created_at": _iso(rec.created_at),
    }


def _capsule_dict(rec: ChatCapsuleRecord | None) -> Optional[Dict[str, Any]]:
    if rec is None:
        return None
    return {
        "thread_id": rec.thread_id,
        "version": rec.version,
        "objective": rec.objective,
        "summary_md": rec.summary_md,
        "decisions": list(rec.decisions_json or []),
        "constraints": list(rec.constraints_json or []),
        "open_questions": list(rec.open_questions_json or []),
        "last_turn_seq": rec.last_turn_seq,
        "updated_at": _iso(rec.updated_at),
    }


def _cursor_dict(rec: ChatProviderCursorRecord | None) -> Optional[Dict[str, Any]]:
    if rec is None:
        return None
    return {
        "id": rec.id,
        "thread_id": rec.thread_id,
        "provider_id": rec.provider_id,
        "tab_url": rec.tab_url,
        "last_synced_seq": rec.last_synced_seq,
        "cooldown_until": _iso(rec.cooldown_until),
        "last_error": rec.last_error,
        "updated_at": _iso(rec.updated_at),
    }


def _decision_dict(rec: ProjectDecisionRecord) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "project_id": rec.project_id,
        "source_thread_id": rec.source_thread_id,
        "source_turn_id": rec.source_turn_id,
        "provider_id": rec.provider_id,
        "kind": rec.kind,
        "title": rec.title,
        "detail": rec.detail,
        "active": bool(rec.active),
        "created_at": _iso(rec.created_at),
        "updated_at": _iso(rec.updated_at),
    }


def create_thread(
    db: Session,
    *,
    title: str = "Untitled Session",
    project_id: str = "default",
    active_provider: str = "chatgpt",
    fallback_chain: Optional[List[str]] = None,
    auto_failover: bool = True,
    objective: str = "",
    thread_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a canonical thread and initialize its empty working capsule."""
    tid = thread_id or str(uuid.uuid4())
    rec = ChatThreadRecord(
        id=tid,
        project_id=project_id or "default",
        title=(title or "Untitled Session")[:255],
        active_provider=active_provider or "chatgpt",
        fallback_chain=list(fallback_chain or DEFAULT_FALLBACK_CHAIN),
        auto_failover=auto_failover,
    )
    capsule = ChatCapsuleRecord(
        thread_id=tid,
        version=1,
        objective=objective or "",
        summary_md="",
        decisions_json=[],
        constraints_json=[],
        open_questions_json=[],
        last_turn_seq=0,
    )
    db.add(rec)
    db.add(capsule)
    db.commit()
    db.refresh(rec)
    return _thread_dict(rec)


def get_thread(db: Session, thread_id: str) -> Optional[Dict[str, Any]]:
    rec = db.get(ChatThreadRecord, thread_id)
    return _thread_dict(rec) if rec else None


def list_threads(db: Session, *, project_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    q = db.query(ChatThreadRecord)
    if project_id:
        q = q.filter(ChatThreadRecord.project_id == project_id)
    rows = q.order_by(ChatThreadRecord.updated_at.desc()).limit(max(1, min(limit, 200))).all()
    return [_thread_dict(r) for r in rows]


def update_thread(
    db: Session,
    thread_id: str,
    *,
    title: Optional[str] = None,
    active_provider: Optional[str] = None,
    auto_failover: Optional[bool] = None,
    fallback_chain: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Update thread metadata such as title, active provider, or failover preferences."""
    rec = db.get(ChatThreadRecord, thread_id)
    if rec is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")
    if title is not None and title.strip():
        rec.title = title.strip()[:255]
    if active_provider is not None and active_provider.strip():
        rec.active_provider = active_provider.strip()[:32]
    if auto_failover is not None:
        rec.auto_failover = bool(auto_failover)
    if fallback_chain is not None:
        rec.fallback_chain = list(fallback_chain)
    rec.updated_at = utc_now()
    db.commit()
    db.refresh(rec)
    return _thread_dict(rec)


def delete_thread(db: Session, thread_id: str) -> bool:
    """Delete a thread, cascade its turns/capsule/cursors, and prune its FTS5 entries."""
    rec = db.get(ChatThreadRecord, thread_id)
    if rec is None:
        return False
    db.execute(sql("DELETE FROM chat_turns_fts WHERE thread_id = :tid"), {"tid": thread_id})
    db.delete(rec)
    db.commit()
    return True


def reset_provider_cooldown_global(db: Session, provider_id: str) -> int:
    """Clear cooldown timestamps for `provider_id` across all tracked thread cursors."""
    rows = (
        db.query(ChatProviderCursorRecord)
        .filter(
            ChatProviderCursorRecord.provider_id == provider_id,
            ChatProviderCursorRecord.cooldown_until.isnot(None),
        )
        .all()
    )
    for rec in rows:
        rec.cooldown_until = None
        rec.last_error = ""
        rec.updated_at = utc_now()
    if rows:
        db.commit()
    return len(rows)


def append_turn(
    db: Session,
    *,
    thread_id: str,
    role: str,
    content: str,
    provider_id: str = "",
    model_label: str = "",
    external_session_url: str = "",
    status: str = "ok",
    latency_ms: int = 0,
    pin_kind: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    turn_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Append a sequential turn to a canonical thread and index it in chat_turns_fts."""
    thread = db.get(ChatThreadRecord, thread_id)
    if thread is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")

    max_seq = db.query(func.max(ChatTurnRecord.seq)).filter(ChatTurnRecord.thread_id == thread_id).scalar()
    next_seq = int(max_seq or 0) + 1

    rec = ChatTurnRecord(
        id=turn_id or str(uuid.uuid4()),
        thread_id=thread_id,
        project_id=thread.project_id,
        seq=next_seq,
        role=role,
        provider_id=provider_id or "",
        model_label=model_label or "",
        external_session_url=_normalize_tab_url(external_session_url),
        status=status or "ok",
        latency_ms=max(0, int(latency_ms or 0)),
        content=content or "",
        pin_kind=pin_kind,
        metadata_json=dict(metadata or {}),
    )
    thread.updated_at = utc_now()
    db.add(rec)
    db.flush()
    _fts_upsert_turn(db, rec)
    db.commit()
    db.refresh(rec)
    return _turn_dict(rec)


def list_turns(
    db: Session,
    thread_id: str,
    *,
    after_seq: int = 0,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    rows = (
        db.query(ChatTurnRecord)
        .filter(ChatTurnRecord.thread_id == thread_id, ChatTurnRecord.seq > after_seq)
        .order_by(ChatTurnRecord.seq.asc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
    return [_turn_dict(r) for r in rows]


def get_capsule(db: Session, thread_id: str) -> Optional[Dict[str, Any]]:
    return _capsule_dict(db.get(ChatCapsuleRecord, thread_id))


def upsert_capsule(
    db: Session,
    *,
    thread_id: str,
    objective: Optional[str] = None,
    summary_md: Optional[str] = None,
    decisions: Optional[List[str]] = None,
    constraints: Optional[List[str]] = None,
    open_questions: Optional[List[str]] = None,
    last_turn_seq: Optional[int] = None,
) -> Dict[str, Any]:
    """Update a thread's Tier-2 Working Memory Capsule cleanly and bump its version."""
    if db.get(ChatThreadRecord, thread_id) is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")
    rec = db.get(ChatCapsuleRecord, thread_id)
    if rec is None:
        rec = ChatCapsuleRecord(thread_id=thread_id, version=1)
        db.add(rec)
    else:
        rec.version = int(rec.version or 0) + 1

    if objective is not None:
        rec.objective = objective
    if summary_md is not None:
        rec.summary_md = summary_md
    if decisions is not None:
        rec.decisions_json = list(decisions)
    if constraints is not None:
        rec.constraints_json = list(constraints)
    if open_questions is not None:
        rec.open_questions_json = list(open_questions)
    if last_turn_seq is not None:
        rec.last_turn_seq = int(last_turn_seq)
    rec.updated_at = utc_now()
    db.commit()
    db.refresh(rec)
    return _capsule_dict(rec)  # type: ignore[return-value]


def record_decision(
    db: Session,
    *,
    project_id: str,
    title: str,
    detail: str = "",
    kind: str = "decision",
    provider_id: str = "",
    source_thread_id: Optional[str] = None,
    source_turn_id: Optional[str] = None,
    decision_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist a locked architectural decision, constraint, or rejected idea at project scope."""
    rec = ProjectDecisionRecord(
        id=decision_id or str(uuid.uuid4()),
        project_id=project_id or "default",
        source_thread_id=source_thread_id,
        source_turn_id=source_turn_id,
        provider_id=provider_id or "",
        kind=kind or "decision",
        title=title.strip()[:255],
        detail=detail.strip(),
        active=True,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _decision_dict(rec)


def list_decisions(
    db: Session,
    *,
    project_id: Optional[str] = None,
    active_only: bool = True,
) -> List[Dict[str, Any]]:
    q = db.query(ProjectDecisionRecord)
    if project_id:
        q = q.filter(ProjectDecisionRecord.project_id == project_id)
    if active_only:
        q = q.filter(ProjectDecisionRecord.active.is_(True))
    rows = q.order_by(ProjectDecisionRecord.created_at.asc()).all()
    return [_decision_dict(r) for r in rows]


def _cursor_id(thread_id: str, provider_id: str) -> str:
    return f"{thread_id}:{provider_id}"


def get_provider_cursor(db: Session, thread_id: str, provider_id: str) -> Optional[Dict[str, Any]]:
    rec = db.get(ChatProviderCursorRecord, _cursor_id(thread_id, provider_id))
    return _cursor_dict(rec)


def list_thread_cursors(db: Session, thread_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(ChatProviderCursorRecord)
        .filter(ChatProviderCursorRecord.thread_id == thread_id)
        .order_by(ChatProviderCursorRecord.provider_id.asc())
        .all()
    )
    return [c for r in rows if (c := _cursor_dict(r)) is not None]


def update_provider_cursor(
    db: Session,
    *,
    thread_id: str,
    provider_id: str,
    tab_url: Optional[str] = None,
    last_synced_seq: Optional[int] = None,
    last_error: Optional[str] = None,
) -> Dict[str, Any]:
    """Upsert sync cursor for `(thread_id, provider_id)`, resetting sync seq if tab URL changed."""
    if db.get(ChatThreadRecord, thread_id) is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")
    cid = _cursor_id(thread_id, provider_id)
    rec = db.get(ChatProviderCursorRecord, cid)
    norm_url = _normalize_tab_url(tab_url) if tab_url is not None else None
    if rec is None:
        rec = ChatProviderCursorRecord(
            id=cid,
            thread_id=thread_id,
            provider_id=provider_id,
            tab_url=norm_url or "",
            last_synced_seq=int(last_synced_seq or 0),
            last_error=last_error or "",
        )
        db.add(rec)
    else:
        if norm_url is not None and rec.tab_url and norm_url != rec.tab_url:
            # Provider tab navigated to a new session/URL -> invalidate previous turn delta cursor
            rec.last_synced_seq = 0
            rec.tab_url = norm_url
        elif norm_url is not None:
            rec.tab_url = norm_url
        if last_synced_seq is not None:
            rec.last_synced_seq = int(last_synced_seq)
        if last_error is not None:
            rec.last_error = last_error
        rec.updated_at = utc_now()
    db.commit()
    db.refresh(rec)
    return _cursor_dict(rec)  # type: ignore[return-value]


def mark_provider_url_changed(db: Session, provider_id: str, new_tab_url: str) -> int:
    """Reset `last_synced_seq = 0` for cursors whose tracked provider tab URL changed."""
    norm_new = _normalize_tab_url(new_tab_url)
    if not norm_new:
        return 0
    rows = (
        db.query(ChatProviderCursorRecord)
        .filter(ChatProviderCursorRecord.provider_id == provider_id)
        .all()
    )
    reset_count = 0
    for rec in rows:
        if rec.tab_url and rec.tab_url != norm_new and rec.last_synced_seq > 0:
            rec.last_synced_seq = 0
            rec.tab_url = norm_new
            rec.updated_at = utc_now()
            reset_count += 1
    if reset_count:
        db.commit()
    return reset_count


def set_provider_cooldown(
    db: Session,
    *,
    thread_id: str,
    provider_id: str,
    retry_after_seconds: int = 300,
    reason: str = "rate_limited",
) -> Dict[str, Any]:
    """Record rate-limit cooldown for a provider cursor."""
    if db.get(ChatThreadRecord, thread_id) is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")
    cid = _cursor_id(thread_id, provider_id)
    rec = db.get(ChatProviderCursorRecord, cid)
    until = utc_now() + timedelta(seconds=max(10, int(retry_after_seconds or 300)))
    if rec is None:
        rec = ChatProviderCursorRecord(
            id=cid,
            thread_id=thread_id,
            provider_id=provider_id,
            cooldown_until=until,
            last_error=reason[:1000],
        )
        db.add(rec)
    else:
        rec.cooldown_until = until
        rec.last_error = reason[:1000]
        rec.updated_at = utc_now()
    db.commit()
    db.refresh(rec)
    return _cursor_dict(rec)  # type: ignore[return-value]


def clear_provider_cooldown(db: Session, thread_id: str, provider_id: str) -> Optional[Dict[str, Any]]:
    rec = db.get(ChatProviderCursorRecord, _cursor_id(thread_id, provider_id))
    if rec is None:
        return None
    rec.cooldown_until = None
    rec.last_error = ""
    rec.updated_at = utc_now()
    db.commit()
    db.refresh(rec)
    return _cursor_dict(rec)


def _safe_fts_query(raw_query: str) -> str:
    tokens = _FTS_TOKEN_RE.findall(raw_query or "")
    if not tokens:
        return ""
    # Deduplicate while preserving order; use OR across safe quoted tokens so natural questions work cleanly.
    seen = set()
    uniq: List[str] = []
    for tok in tokens[:12]:
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            uniq.append(f'"{low}"')
    return " OR ".join(uniq)


def search_turns_fts(
    db: Session,
    query: str,
    *,
    project_id: Optional[str] = None,
    thread_id: Optional[str] = None,
    limit: int = 8,
) -> List[Dict[str, Any]]:
    """BM25 full-text search across canonical turns (cross-thread and cross-provider)."""
    fts_expr = _safe_fts_query(query)
    if not fts_expr:
        return []

    clauses = ["chat_turns_fts MATCH :q"]
    params: Dict[str, Any] = {"q": fts_expr, "lim": max(1, min(limit, 50))}
    if project_id:
        clauses.append("f.project_id = :pid")
        params["pid"] = project_id
    if thread_id:
        clauses.append("f.thread_id = :tid")
        params["tid"] = thread_id

    where_sql = " AND ".join(clauses)
    rows = db.execute(
        sql(
            f"SELECT f.turn_id, f.thread_id, f.project_id, f.provider_id, bm25(chat_turns_fts) AS rank "
            f"FROM chat_turns_fts f WHERE {where_sql} ORDER BY rank LIMIT :lim"
        ),
        params,
    ).fetchall()

    results: List[Dict[str, Any]] = []
    for row in rows:
        turn = db.get(ChatTurnRecord, row[0])
        if turn is not None:
            item = _turn_dict(turn)
            item["fts_rank"] = float(row[4])
            results.append(item)
    return results
