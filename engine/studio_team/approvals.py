"""Approval store: the manager's inbox (spec 6 and 13).

THE RULE: crew agents never approve. It is enforced by tooling, in layers:

1. no tool that approves, rejects or decides exists in any agent allowlist (``tools.py`` refuses to register one);
2. ``decide`` accepts only the sources ``desktop`` and ``mcp:<client>`` (an outside client acting for the owner),
   never a role id or any other label;
3. ``decide`` refuses while an agent's tool call is running (``agent_context``; the contextvar follows
   ``asyncio.to_thread`` and tasks, but NOT a hand-made thread or ``run_in_executor``, so layers 1 and 2 are the
   real wall and this is defence in depth).

``public_publish`` and ``made_for_kids`` additionally need the owner's own words (``owner_statement``); so does approving a
``licence_question`` (Plan G ruling), and a ``finished_video`` cannot be approved while a licence question of its work order is pending.
"""
from __future__ import annotations

import json
import logging
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, List, Optional

from sqlalchemy import select, update

from .collab_db import StudioApprovalRecord, ensure_collab_tables, run_in_session
from .defaults import all_role_ids

log = logging.getLogger("panelflow.studio_team.approvals")

KINDS = (
    "finished_video", "model_download", "code_fix", "spend_over_budget",
    "public_publish", "made_for_kids", "licence_question", "stuck_stage",
    "vertical_slice_gate", "release_signoff",
)
RISKY_KINDS = frozenset({"model_download", "spend_over_budget", "code_fix", "public_publish", "made_for_kids", "licence_question"})
STATES = ("pending", "approved", "rejected", "redo")
DECISIONS = ("approved", "rejected", "redo")
_SOURCE = re.compile(r"(desktop|mcp:([A-Za-z0-9._-]{1,40}))")
_AGENT_LOOKING = re.compile(r"(agent|crew|runtime|system|bot)", re.IGNORECASE)
MAX_PAYLOAD_CHARS = 20000
MAX_STATEMENT_CHARS = 2000
MIN_STATEMENT_CHARS = 10  # "." is not the owner's words; a real limit is that the deciding client writes the text


class ApprovalError(Exception):
    pass


class AgentCannotApprove(ApprovalError):
    """An agent (or a source that is not the desktop / an outside MCP client) tried to decide."""


class OwnerStatementRequired(ApprovalError):
    pass


class UnknownApproval(ApprovalError):
    pass


class AlreadyDecided(ApprovalError):
    pass


class InvalidApproval(ApprovalError):
    pass


class NotReady(ApprovalError):
    """A finished_video card whose gates did not all pass cannot be approved until the owner records an override."""


_ACTING_AGENT: ContextVar[Optional[str]] = ContextVar("studio_team_acting_agent", default=None)


@contextmanager
def agent_context(agent_id: str) -> Iterator[None]:
    """Mark the code running inside as an agent's tool call (the runtime wraps every tool call in this)."""
    token = _ACTING_AGENT.set(agent_id)
    try:
        yield
    finally:
        _ACTING_AGENT.reset(token)


def acting_agent() -> Optional[str]:
    return _ACTING_AGENT.get()


def _to_dict(row: StudioApprovalRecord) -> dict:
    return {
        "id": row.id, "channel_id": row.channel_id, "work_order_id": row.work_order_id, "kind": row.kind,
        "title": row.title, "payload": row.payload, "state": row.state,
        "requires_human_prompt": bool(row.requires_human_prompt), "requested_by": row.requested_by,
        "created_at": row.created_at, "decided_at": row.decided_at, "decision_source": row.decision_source,
        "owner_statement": row.owner_statement, "note": row.note,
    }


def _check_source(source: str) -> str:
    match = _SOURCE.fullmatch(source) if isinstance(source, str) else None
    if match is None:
        raise AgentCannotApprove("a decision must come from the desktop app or from an outside MCP client (mcp:<client>)")
    client = match.group(2)
    if client is not None:
        norm = re.sub(r"[^a-z0-9]", "", client.lower())  # "Image-Artist", "image.artist", "imageartist" all alike
        roles = [re.sub(r"[^a-z0-9]", "", r) for r in all_role_ids()]
        if _AGENT_LOOKING.search(norm) or any(r in norm for r in roles):
            raise AgentCannotApprove("that MCP client name looks like a crew agent")
    return source


def gates_ready(payload: dict) -> bool:
    """Computed from the gate list and the recorded overrides, never from a stored flag."""
    gates = payload.get("gates")
    if not isinstance(gates, list) or not gates:
        return False
    over = {o.get("gate_id") for o in payload.get("overrides", []) if isinstance(o, dict)}
    return all(isinstance(g, dict) and (g.get("status") == "pass" or g.get("gate_id") in over) for g in gates)


def _check_model_download(payload: dict) -> None:
    file = payload.get("file")
    size = payload.get("size_bytes")
    source = payload.get("source")
    if not (isinstance(file, str) and file.strip()):
        raise InvalidApproval("a model download needs the exact file name")
    if not (isinstance(size, int) and not isinstance(size, bool) and size > 0):
        raise InvalidApproval("a model download needs the size in bytes")
    if not (isinstance(source, str) and source.strip()):
        raise InvalidApproval("a model download needs the source (where it comes from)")


class ApprovalStore:
    def __init__(self) -> None:
        ensure_collab_tables()

    def submit(
        self,
        *,
        kind: str,
        channel_id: str,
        title: str,
        payload: dict,
        requested_by: str,
        work_order_id: Optional[str] = None,
    ) -> int:
        if kind not in KINDS:
            raise InvalidApproval(f"unknown approval kind {kind!r}")
        if not channel_id:
            raise InvalidApproval("channel_id is required")
        if not title or len(title) > 200:
            raise InvalidApproval("title must be 1-200 characters")
        if not isinstance(payload, dict):
            raise InvalidApproval("payload must be an object")
        if not requested_by or len(requested_by) > 64:
            raise InvalidApproval("requested_by must be 1-64 characters")
        try:
            if len(json.dumps(payload)) > MAX_PAYLOAD_CHARS:
                raise InvalidApproval("payload is too large")
        except (TypeError, ValueError):
            raise InvalidApproval("payload must be JSON serialisable") from None
        if kind == "model_download":
            _check_model_download(payload)
        if kind == "finished_video" and "gates" in payload:
            if payload.get("overrides"):
                raise InvalidApproval("a new card carries no overrides: only the owner records them")
            if payload.get("ready") is not gates_ready(payload):
                raise InvalidApproval("the ready flag does not match the gate results")

        def write(session) -> int:
            row = StudioApprovalRecord(
                channel_id=channel_id, work_order_id=work_order_id, kind=kind, title=title, payload=payload,
                state="pending", requires_human_prompt=kind in RISKY_KINDS, requested_by=requested_by,
                created_at=time.time(),
            )
            session.add(row)
            session.flush()
            return row.id

        approval_id = run_in_session(write, write=True)
        log.info("approval %s kind=%s requested_by=%s", approval_id, kind, requested_by)
        return approval_id

    def get(self, approval_id: int) -> dict:
        def read(session) -> dict:
            row = session.get(StudioApprovalRecord, approval_id)
            if row is None:
                raise UnknownApproval(f"no approval item {approval_id}")
            return _to_dict(row)

        return run_in_session(read)

    def list(self, *, state: Optional[str] = None, kind: Optional[str] = None, channel_id: Optional[str] = None) -> List[dict]:
        def read(session) -> List[dict]:
            stmt = select(StudioApprovalRecord).order_by(StudioApprovalRecord.id)
            if state is not None:
                stmt = stmt.where(StudioApprovalRecord.state == state)
            if kind is not None:
                stmt = stmt.where(StudioApprovalRecord.kind == kind)
            if channel_id is not None:
                stmt = stmt.where(StudioApprovalRecord.channel_id == channel_id)
            return [_to_dict(r) for r in session.execute(stmt).scalars()]

        return run_in_session(read)

    def decide(
        self,
        approval_id: int,
        decision: str,
        *,
        source: str,
        owner_statement: Optional[str] = None,
        note: Optional[str] = None,
    ) -> dict:
        if acting_agent() is not None:
            raise AgentCannotApprove("a crew agent cannot decide an approval item")
        _check_source(source)
        if decision not in DECISIONS:
            raise InvalidApproval(f"decision must be one of {', '.join(DECISIONS)}")
        statement = owner_statement.strip() if isinstance(owner_statement, str) else ""
        if len(statement) > MAX_STATEMENT_CHARS:
            raise InvalidApproval("owner_statement is too long")
        if note is not None and len(note) > 1000:
            raise InvalidApproval("note is too long")

        def write(session) -> dict:
            row = session.get(StudioApprovalRecord, approval_id)
            if row is None:
                raise UnknownApproval(f"no approval item {approval_id}")
            if row.state != "pending":
                raise AlreadyDecided(f"item {approval_id} is already {row.state}")
            needs_words = (row.kind in ("public_publish", "licence_question") and decision == "approved") or (
                row.kind == "made_for_kids" and decision in ("approved", "rejected")
            )
            if row.kind == "finished_video" and decision == "approved" and isinstance(row.payload, dict) and (
                ("gates" in row.payload and not gates_ready(row.payload)) or ("gates" not in row.payload and row.payload.get("ready") is False)
            ):
                raise NotReady("the quality gates did not all pass: record an override with a reason for each open gate first")
            if row.kind == "finished_video" and decision == "approved" and row.work_order_id:
                still_open = session.execute(select(StudioApprovalRecord.id).where(
                    StudioApprovalRecord.kind == "licence_question", StudioApprovalRecord.work_order_id == row.work_order_id,
                    StudioApprovalRecord.state == "pending")).first()
                if still_open is not None:
                    raise NotReady("a licence question for this video is still open: the owner must answer it first")
            if needs_words and len(statement) < MIN_STATEMENT_CHARS:
                raise OwnerStatementRequired(
                    f"{row.kind} needs the owner's own words (at least {MIN_STATEMENT_CHARS} characters) in owner_statement"
                )
            # Atomic: only a still-pending row changes (two clients deciding at once: one wins).
            result = session.execute(
                update(StudioApprovalRecord)
                .where(StudioApprovalRecord.id == approval_id, StudioApprovalRecord.state == "pending")
                .values(
                    state=decision, decided_at=time.time(), decision_source=source,
                    owner_statement=statement or None, note=note,
                )
            )
            if result.rowcount != 1:
                raise AlreadyDecided(f"item {approval_id} was decided by someone else")
            session.flush()
            session.expire(row)
            return _to_dict(session.get(StudioApprovalRecord, approval_id))

        out = run_in_session(write, write=True)
        log.info("approval %s decided %s via %s", approval_id, decision, source)
        return out

    def record_override(self, approval_id: int, gate_ids: List[str], reason: str, *, source: str) -> dict:
        """The owner accepts open gates (fail or not_verified) on a pending finished_video card, with a recorded reason. Agents cannot."""
        if acting_agent() is not None:
            raise AgentCannotApprove("a crew agent cannot override a gate")
        _check_source(source)
        why = reason.strip() if isinstance(reason, str) else ""
        if len(why) < MIN_STATEMENT_CHARS or len(why) > 1000:
            raise InvalidApproval(f"an override needs a reason of {MIN_STATEMENT_CHARS}-1000 characters")
        if not gate_ids or not all(isinstance(g, str) for g in gate_ids):
            raise InvalidApproval("name the gates to override")

        def write(session) -> dict:
            row = session.get(StudioApprovalRecord, approval_id)
            if row is None:
                raise UnknownApproval(f"no approval item {approval_id}")
            if row.kind != "finished_video" or not isinstance(row.payload, dict) or "gates" not in row.payload:
                raise InvalidApproval("only a finished_video card with gate results can be overridden")
            if row.state != "pending":
                raise AlreadyDecided(f"item {approval_id} is already {row.state}")
            payload = json.loads(json.dumps(row.payload))
            open_ids = {g.get("gate_id") for g in payload["gates"] if isinstance(g, dict) and g.get("status") != "pass"}
            unknown = [g for g in gate_ids if g not in open_ids]
            if unknown:
                raise InvalidApproval(f"not an open gate on this card: {', '.join(unknown)}")
            now = time.time()
            done = {o.get("gate_id") for o in payload.get("overrides", []) if isinstance(o, dict)}
            payload.setdefault("overrides", []).extend(
                {"gate_id": g, "reason": why, "source": source, "at": now} for g in dict.fromkeys(gate_ids) if g not in done)
            payload["ready"] = gates_ready(payload)
            if len(json.dumps(payload)) > MAX_PAYLOAD_CHARS:
                raise InvalidApproval("payload is too large")
            result = session.execute(
                update(StudioApprovalRecord)
                .where(StudioApprovalRecord.id == approval_id, StudioApprovalRecord.state == "pending")
                .values(payload=payload)
            )
            if result.rowcount != 1:
                raise AlreadyDecided(f"item {approval_id} was decided by someone else")
            session.flush()
            session.expire(row)
            return _to_dict(session.get(StudioApprovalRecord, approval_id))

        out = run_in_session(write, write=True)
        log.info("approval %s gates overridden via %s", approval_id, source)
        return out
