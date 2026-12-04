"""Git-portable plaintext export and fresh-machine auto-rehydration for PanelFlow memory."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from engine.memory.models import (
    ChatCapsuleRecord,
    ChatThreadRecord,
    ChatTurnRecord,
    ProjectDecisionRecord,
)
from engine.memory.store import _fts_upsert_turn, _normalize_tab_url, ensure_memory_tables

SNAPSHOT_FORMAT_VERSION = 1


def default_portable_dir(repo_root: Optional[Path] = None) -> Path:
    root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[2]
    return root / ".panelflow" / "memory"


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _parse_iso(raw: Optional[str]) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _format_capsule_markdown(thread: ChatThreadRecord, capsule: ChatCapsuleRecord) -> str:
    header = {
        "thread_id": thread.id,
        "project_id": thread.project_id,
        "title": thread.title,
        "active_provider": thread.active_provider,
        "fallback_chain": list(thread.fallback_chain or []),
        "auto_failover": bool(thread.auto_failover),
        "version": capsule.version,
        "last_turn_seq": capsule.last_turn_seq,
        "updated_at": (capsule.updated_at or datetime.now(timezone.utc)).isoformat(),
    }
    lines = [
        "<!-- panelflow-capsule-meta",
        json.dumps(header, indent=2, ensure_ascii=False),
        "-->",
        f"# {thread.title}",
        "",
        "## Objective",
        capsule.objective.strip() or "_None recorded yet._",
        "",
        "## Summary",
        capsule.summary_md.strip() or "_None recorded yet._",
        "",
        "## Locked Decisions",
    ]
    decisions = list(capsule.decisions_json or [])
    lines.extend([f"- {d}" for d in decisions] if decisions else ["- _None_"])
    lines.append("")
    lines.append("## Constraints & Rejected Paths")
    constraints = list(capsule.constraints_json or [])
    lines.extend([f"- {c}" for c in constraints] if constraints else ["- _None_"])
    lines.append("")
    lines.append("## Open Questions")
    questions = list(capsule.open_questions_json or [])
    lines.extend([f"- {q}" for q in questions] if questions else ["- _None_"])
    lines.append("")
    return "\n".join(lines)


def _parse_capsule_markdown(raw: str) -> Dict[str, Any]:
    meta: Dict[str, Any] = {}
    marker_start = "<!-- panelflow-capsule-meta"
    marker_end = "-->"
    body = raw
    if raw.startswith(marker_start) and marker_end in raw:
        end_idx = raw.index(marker_end)
        meta_json = raw[len(marker_start) : end_idx].strip()
        meta = json.loads(meta_json)
        body = raw[end_idx + len(marker_end) :]

    sections: Dict[str, List[str]] = {
        "Objective": [],
        "Summary": [],
        "Locked Decisions": [],
        "Constraints & Rejected Paths": [],
        "Open Questions": [],
    }
    current: Optional[str] = None
    for line in body.splitlines():
        if line.startswith("## "):
            heading = line[3:].strip()
            current = heading if heading in sections else None
            continue
        if current is not None:
            sections[current].append(line)

    def _clean_text(lines_list: List[str]) -> str:
        joined = "\n".join(lines_list).strip()
        return "" if joined == "_None recorded yet._" else joined

    def _clean_bullets(lines_list: List[str]) -> List[str]:
        out: List[str] = []
        for ln in lines_list:
            stripped = ln.strip()
            if stripped.startswith("- "):
                val = stripped[2:].strip()
                if val and val != "_None_":
                    out.append(val)
        return out

    return {
        "meta": meta,
        "objective": _clean_text(sections["Objective"]),
        "summary_md": _clean_text(sections["Summary"]),
        "decisions": _clean_bullets(sections["Locked Decisions"]),
        "constraints": _clean_bullets(sections["Constraints & Rejected Paths"]),
        "open_questions": _clean_bullets(sections["Open Questions"]),
    }


def export_portable_snapshot(
    db: Session,
    sync_dir: Path,
    *,
    project_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Export canonical threads, turns, capsules, and decisions into Git-friendly plaintext."""
    sync_path = Path(sync_dir)
    sync_path.mkdir(parents=True, exist_ok=True)
    capsules_dir = sync_path / "capsules"
    threads_dir = sync_path / "threads"
    capsules_dir.mkdir(parents=True, exist_ok=True)
    threads_dir.mkdir(parents=True, exist_ok=True)

    dq = db.query(ProjectDecisionRecord)
    if project_id:
        dq = dq.filter(ProjectDecisionRecord.project_id == project_id)
    decisions = dq.order_by(ProjectDecisionRecord.created_at.asc(), ProjectDecisionRecord.id.asc()).all()
    decisions_payload = [
        {
            "id": d.id,
            "project_id": d.project_id,
            "source_thread_id": d.source_thread_id,
            "source_turn_id": d.source_turn_id,
            "provider_id": d.provider_id,
            "kind": d.kind,
            "title": d.title,
            "detail": d.detail,
            "active": bool(d.active),
            "created_at": (d.created_at or datetime.now(timezone.utc)).isoformat(),
            "updated_at": (d.updated_at or datetime.now(timezone.utc)).isoformat(),
        }
        for d in decisions
    ]
    _atomic_write_text(
        sync_path / "project_decisions.json",
        json.dumps(decisions_payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )

    tq = db.query(ChatThreadRecord)
    if project_id:
        tq = tq.filter(ChatThreadRecord.project_id == project_id)
    threads = tq.order_by(ChatThreadRecord.created_at.asc(), ChatThreadRecord.id.asc()).all()

    total_turns = 0
    for thread in threads:
        capsule = db.get(ChatCapsuleRecord, thread.id) or ChatCapsuleRecord(
            thread_id=thread.id,
            version=1,
            objective="",
            summary_md="",
            decisions_json=[],
            constraints_json=[],
            open_questions_json=[],
            last_turn_seq=0,
        )
        _atomic_write_text(capsules_dir / f"{thread.id}.md", _format_capsule_markdown(thread, capsule))

        turns = (
            db.query(ChatTurnRecord)
            .filter(ChatTurnRecord.thread_id == thread.id)
            .order_by(ChatTurnRecord.seq.asc())
            .all()
        )
        jsonl_lines: List[str] = []
        for t in turns:
            total_turns += 1
            jsonl_lines.append(
                json.dumps(
                    {
                        "id": t.id,
                        "thread_id": t.thread_id,
                        "project_id": t.project_id,
                        "seq": t.seq,
                        "role": t.role,
                        "provider_id": t.provider_id,
                        "model_label": t.model_label,
                        "external_session_url": _normalize_tab_url(t.external_session_url),
                        "status": t.status,
                        "latency_ms": t.latency_ms,
                        "content": t.content,
                        "pin_kind": t.pin_kind,
                        "metadata": dict(t.metadata_json or {}),
                        "created_at": (t.created_at or datetime.now(timezone.utc)).isoformat(),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
            )
        _atomic_write_text(
            threads_dir / f"{thread.id}.jsonl",
            ("\n".join(jsonl_lines) + "\n") if jsonl_lines else "",
        )

    manifest = {
        "format_version": SNAPSHOT_FORMAT_VERSION,
        "project_id": project_id or "ALL",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "threads": len(threads),
        "turns": total_turns,
        "decisions": len(decisions_payload),
    }
    _atomic_write_text(
        sync_path / "manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
    )
    return manifest


def import_portable_snapshot(
    db: Session,
    sync_dir: Path,
    *,
    only_if_empty: bool = False,
) -> Dict[str, Any]:
    """Rehydrate threads, turns, capsules, decisions, and FTS5 index from plaintext snapshot."""
    ensure_memory_tables(db.get_bind())
    sync_path = Path(sync_dir)
    if not sync_path.exists():
        return {"imported": False, "reason": "snapshot_dir_missing", "threads": 0, "turns": 0, "decisions": 0}

    if only_if_empty:
        has_threads = db.query(ChatThreadRecord.id).first() is not None
        has_decisions = db.query(ProjectDecisionRecord.id).first() is not None
        if has_threads or has_decisions:
            return {"imported": False, "reason": "db_already_populated", "threads": 0, "turns": 0, "decisions": 0}

    imported_decisions = 0
    decisions_file = sync_path / "project_decisions.json"
    if decisions_file.exists():
        items = json.loads(decisions_file.read_text(encoding="utf-8") or "[]")
        for item in items:
            did = item["id"]
            existing = db.get(ProjectDecisionRecord, did)
            if existing is None:
                existing = ProjectDecisionRecord(
                    id=did,
                    project_id=item.get("project_id", "default"),
                    source_thread_id=item.get("source_thread_id"),
                    source_turn_id=item.get("source_turn_id"),
                    provider_id=item.get("provider_id", ""),
                    kind=item.get("kind", "decision"),
                    title=item["title"],
                    detail=item.get("detail", ""),
                    active=bool(item.get("active", True)),
                    created_at=_parse_iso(item.get("created_at")),
                    updated_at=_parse_iso(item.get("updated_at")),
                )
                db.add(existing)
                imported_decisions += 1

    imported_threads = 0
    capsules_dir = sync_path / "capsules"
    if capsules_dir.exists():
        for cap_path in sorted(capsules_dir.glob("*.md")):
            parsed = _parse_capsule_markdown(cap_path.read_text(encoding="utf-8"))
            meta = parsed["meta"]
            tid = meta.get("thread_id") or cap_path.stem
            thread = db.get(ChatThreadRecord, tid)
            if thread is None:
                thread = ChatThreadRecord(
                    id=tid,
                    project_id=meta.get("project_id", "default"),
                    title=meta.get("title", tid),
                    active_provider=meta.get("active_provider", "chatgpt"),
                    fallback_chain=list(meta.get("fallback_chain") or ["chatgpt", "claude", "gemini", "meta_ai", "ollama"]),
                    auto_failover=bool(meta.get("auto_failover", True)),
                )
                db.add(thread)
                db.flush()
                imported_threads += 1

            capsule = db.get(ChatCapsuleRecord, tid)
            if capsule is None:
                capsule = ChatCapsuleRecord(thread_id=tid)
                db.add(capsule)
            capsule.version = int(meta.get("version", 1))
            capsule.objective = parsed["objective"]
            capsule.summary_md = parsed["summary_md"]
            capsule.decisions_json = parsed["decisions"]
            capsule.constraints_json = parsed["constraints"]
            capsule.open_questions_json = parsed["open_questions"]
            capsule.last_turn_seq = int(meta.get("last_turn_seq", 0))
            capsule.updated_at = _parse_iso(meta.get("updated_at"))

    imported_turns = 0
    threads_dir = sync_path / "threads"
    if threads_dir.exists():
        for jsonl_path in sorted(threads_dir.glob("*.jsonl")):
            tid = jsonl_path.stem
            if db.get(ChatThreadRecord, tid) is None:
                db.add(ChatThreadRecord(id=tid, project_id="default", title=tid))
                db.flush()
                imported_threads += 1
            for line in jsonl_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                item = json.loads(line)
                if db.get(ChatTurnRecord, item["id"]) is None:
                    turn = ChatTurnRecord(
                        id=item["id"],
                        thread_id=item.get("thread_id", tid),
                        project_id=item.get("project_id", "default"),
                        seq=int(item["seq"]),
                        role=item["role"],
                        provider_id=item.get("provider_id", ""),
                        model_label=item.get("model_label", ""),
                        external_session_url=_normalize_tab_url(item.get("external_session_url")),
                        status=item.get("status", "ok"),
                        latency_ms=int(item.get("latency_ms", 0)),
                        content=item.get("content", ""),
                        pin_kind=item.get("pin_kind"),
                        metadata_json=dict(item.get("metadata") or {}),
                        created_at=_parse_iso(item.get("created_at")),
                    )
                    db.add(turn)
                    db.flush()
                    _fts_upsert_turn(db, turn)
                    imported_turns += 1

    db.commit()
    return {
        "imported": True,
        "threads": imported_threads,
        "turns": imported_turns,
        "decisions": imported_decisions,
    }
