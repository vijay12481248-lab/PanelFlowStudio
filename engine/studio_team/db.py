"""Studio Team ledger table, defined on the app's main declarative Base.

Privacy: there is deliberately no column that can hold prompt text, only a
sha256 hash and the prompt length.
"""
from __future__ import annotations

from sqlalchemy import Boolean, Column, Float, Integer, Numeric, String, Text

from engine.database import session as db_session
from engine.database.models import Base


class StudioLedgerRecord(Base):
    __tablename__ = "studio_ledger"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(Float, nullable=False, index=True)
    agent_id = Column(String(64), nullable=False, index=True)
    brief_id = Column(String(128), nullable=True, index=True)
    channel_id = Column(String(128), nullable=True)
    backend = Column(String(32), nullable=False)
    model = Column(String(128), nullable=False)
    tier = Column(Integer, nullable=False)
    tokens_in = Column(Integer, nullable=False, default=0)
    tokens_out = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Numeric(18, 8), nullable=False, default=0)
    latency_ms = Column(Integer, nullable=False, default=0)
    ok = Column(Boolean, nullable=False, default=True)
    error = Column(Text, nullable=True)
    fallback_from = Column(String(160), nullable=True)
    escalated = Column(Boolean, nullable=False, default=False)
    reason = Column(String(255), nullable=True)
    prompt_hash = Column(String(64), nullable=False)
    prompt_chars = Column(Integer, nullable=False, default=0)
    cloud = Column(Boolean, nullable=False, default=False)


def ensure_tables() -> None:
    """Create only the Studio Team tables (idempotent)."""
    Base.metadata.create_all(bind=db_session.engine, tables=[StudioLedgerRecord.__table__])
