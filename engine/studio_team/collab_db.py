"""Collaboration tables (messages, work orders, stages, approvals) on the app's main declarative Base.

Every table carries ``channel_id``. Privacy: messages hold what agents tell each other (a task, a result, a
question) but log lines never repeat it; there is no column for model prompts.
"""
from __future__ import annotations

import time
from typing import Callable, TypeVar

from sqlalchemy import JSON, Boolean, Column, Float, Integer, String, Text
from sqlalchemy.exc import OperationalError

from engine.database import session as db_session
from engine.database.models import Base

T = TypeVar("T")
_LOCK_RETRIES = 6


class StudioMessageRecord(Base):
    __tablename__ = "studio_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(Float, nullable=False, index=True)
    channel_id = Column(String(128), nullable=False, index=True)
    work_order_id = Column(String(64), nullable=True, index=True)
    stage_key = Column(String(64), nullable=True)
    kind = Column(String(16), nullable=False)
    sender = Column(String(32), nullable=False)
    recipient = Column(String(32), nullable=False, index=True)
    subject = Column(String(200), nullable=False, default="")
    body = Column(JSON, nullable=True)
    in_reply_to = Column(Integer, nullable=True)


class StudioWorkOrderRecord(Base):
    __tablename__ = "studio_work_orders"

    id = Column(String(64), primary_key=True)
    channel_id = Column(String(128), nullable=False, index=True)
    template = Column(String(64), nullable=False)
    params = Column(JSON, nullable=False, default=dict)
    status = Column(String(24), nullable=False, default="planned")  # planned running done failed
    project_id = Column(String(36), nullable=True)
    job_id = Column(String(36), nullable=True)
    budget_usd = Column(Float, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(Float, nullable=False)
    updated_at = Column(Float, nullable=False)


class StudioStageRecord(Base):
    __tablename__ = "studio_stages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    work_order_id = Column(String(64), nullable=False, index=True)
    channel_id = Column(String(128), nullable=False, index=True)
    stage_key = Column(String(64), nullable=False)
    role = Column(String(32), nullable=False)
    handler = Column(String(64), nullable=False, default="noop")
    depends_on = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default="pending")  # pending running done failed
    attempts = Column(Integer, nullable=False, default=0)
    t3_consulted = Column(Boolean, nullable=False, default=False)  # the ONE frontier consult, kept across re-runs
    result = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    updated_at = Column(Float, nullable=False)


class StudioApprovalRecord(Base):
    __tablename__ = "studio_approvals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    channel_id = Column(String(128), nullable=False, index=True)
    work_order_id = Column(String(64), nullable=True, index=True)
    kind = Column(String(32), nullable=False)
    title = Column(String(200), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    state = Column(String(16), nullable=False, default="pending", index=True)
    requires_human_prompt = Column(Boolean, nullable=False, default=False)
    requested_by = Column(String(64), nullable=False)
    created_at = Column(Float, nullable=False)
    decided_at = Column(Float, nullable=True)
    decision_source = Column(String(64), nullable=True)
    owner_statement = Column(Text, nullable=True)
    note = Column(Text, nullable=True)


_TABLES = [
    StudioMessageRecord.__table__,
    StudioWorkOrderRecord.__table__,
    StudioStageRecord.__table__,
    StudioApprovalRecord.__table__,
]


def ensure_collab_tables() -> None:
    """Create only the collaboration tables (idempotent)."""
    Base.metadata.create_all(bind=db_session.engine, tables=_TABLES)
    # create_all never adds a column to an existing table: add the ones introduced after the first release.
    from sqlalchemy import inspect, text  # noqa: PLC0415

    columns = {c["name"] for c in inspect(db_session.engine).get_columns("studio_stages")}
    if "t3_consulted" not in columns:
        with db_session.engine.begin() as conn:
            conn.execute(text("ALTER TABLE studio_stages ADD COLUMN t3_consulted BOOLEAN NOT NULL DEFAULT 0"))


def run_in_session(fn: Callable, *, write: bool = False):
    """Run ``fn(session)`` in a fresh session; writes are committed and retried while SQLite reports a lock."""
    delay = 0.05
    for attempt in range(_LOCK_RETRIES):
        session = db_session.SessionLocal()
        try:
            out = fn(session)
            if write:
                session.commit()
            return out
        except OperationalError as exc:
            session.rollback()
            if "locked" not in str(exc).lower() or attempt == _LOCK_RETRIES - 1:
                raise
            time.sleep(delay)
            delay *= 2
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
