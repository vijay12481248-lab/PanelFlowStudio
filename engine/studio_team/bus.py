"""Durable message bus between the crew's roles (spec 5.4).

Typed messages are stored in the app database, linked to a work order and stage, and addressed by role.
An agent reads only what is addressed to it; the Producer (and the manager / system) can read everything.
Log lines carry ids and kinds only, never the subject or body.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, List, Optional

from sqlalchemy import select

from .collab_db import StudioMessageRecord, ensure_collab_tables, run_in_session
from .defaults import all_role_ids

log = logging.getLogger("panelflow.studio_team.bus")

KINDS = ("task", "result", "question", "handoff", "escalation", "alert")
SPECIAL_PARTIES = ("manager", "system")
READ_ALL = ("producer", "producer_pm", "game_director", "manager", "system")
MAX_SUBJECT_CHARS = 200
MAX_BODY_CHARS = 8000


def _party(value: str, what: str) -> str:
    if value not in all_role_ids() and value not in SPECIAL_PARTIES:
        raise ValueError(f"unknown {what} {value!r}")
    return value


def _to_dict(row: StudioMessageRecord) -> dict:
    return {
        "id": row.id, "ts": row.ts, "channel_id": row.channel_id, "work_order_id": row.work_order_id,
        "stage_key": row.stage_key, "kind": row.kind, "sender": row.sender, "recipient": row.recipient,
        "subject": row.subject, "body": row.body, "in_reply_to": row.in_reply_to,
    }


class MessageBus:
    def __init__(self) -> None:
        ensure_collab_tables()

    def send(
        self,
        *,
        kind: str,
        sender: str,
        recipient: str,
        channel_id: str,
        work_order_id: Optional[str] = None,
        stage_key: Optional[str] = None,
        subject: str = "",
        body: Any = None,
        in_reply_to: Optional[int] = None,
    ) -> int:
        if kind not in KINDS:
            raise ValueError(f"unknown message kind {kind!r}")
        _party(sender, "sender")
        _party(recipient, "recipient")
        if not channel_id:
            raise ValueError("channel_id is required")
        if len(subject) > MAX_SUBJECT_CHARS:
            raise ValueError(f"subject longer than {MAX_SUBJECT_CHARS} characters")
        try:
            body_chars = len(json.dumps(body))
        except (TypeError, ValueError):
            raise ValueError("body must be JSON serialisable") from None
        if body_chars > MAX_BODY_CHARS:
            raise ValueError(f"body longer than {MAX_BODY_CHARS} characters")

        def write(session) -> int:
            row = StudioMessageRecord(
                ts=time.time(), channel_id=channel_id, work_order_id=work_order_id, stage_key=stage_key,
                kind=kind, sender=sender, recipient=recipient, subject=subject, body=body,
                in_reply_to=in_reply_to,
            )
            session.add(row)
            session.flush()
            return row.id

        message_id = run_in_session(write, write=True)
        log.info("message %s kind=%s %s->%s wo=%s", message_id, kind, sender, recipient, work_order_id)
        return message_id

    def inbox(self, role: str, *, after_id: int = 0, limit: int = 50) -> List[dict]:
        """Messages addressed to ``role``, oldest first, with id greater than ``after_id``."""
        _party(role, "role")
        limit = max(1, min(int(limit), 200))

        def read(session) -> List[dict]:
            stmt = (
                select(StudioMessageRecord)
                .where(StudioMessageRecord.recipient == role, StudioMessageRecord.id > after_id)
                .order_by(StudioMessageRecord.id).limit(limit)
            )
            return [_to_dict(r) for r in session.execute(stmt).scalars()]

        return run_in_session(read)

    def read_all(self, reader: str, *, work_order_id: Optional[str] = None, after_id: int = 0, limit: int = 200) -> List[dict]:
        """Every message (optionally of one work order). Only the Producer, the manager and the system may."""
        if reader not in READ_ALL:
            raise PermissionError(f"{reader!r} may only read its own inbox")
        limit = max(1, min(int(limit), 1000))

        def read(session) -> List[dict]:
            stmt = select(StudioMessageRecord).where(StudioMessageRecord.id > after_id)
            if work_order_id is not None:
                stmt = stmt.where(StudioMessageRecord.work_order_id == work_order_id)
            stmt = stmt.order_by(StudioMessageRecord.id).limit(limit)
            return [_to_dict(r) for r in session.execute(stmt).scalars()]

        return run_in_session(read)
