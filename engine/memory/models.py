"""SQLAlchemy models for PanelFlow's unified cross-provider chat and 3-tier memory."""
from __future__ import annotations

import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from engine.database.models import Base, utc_now


class ChatThreadRecord(Base):
    """Canonical conversation thread owned by PanelFlow across all providers."""

    __tablename__ = "chat_threads"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(64), default="default", nullable=False, index=True)
    title = Column(String(255), default="Untitled Session", nullable=False)
    active_provider = Column(String(32), default="chatgpt", nullable=False)
    fallback_chain = Column(
        JSON,
        default=lambda: ["chatgpt", "claude", "gemini", "meta_ai", "ollama"],
        nullable=False,
    )
    auto_failover = Column(Boolean, default=True, nullable=False)
    status = Column(String(24), default="active", nullable=False)  # active | archived
    metadata_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    turns = relationship(
        "ChatTurnRecord",
        back_populates="thread",
        cascade="all, delete-orphan",
        order_by="ChatTurnRecord.seq",
    )
    capsule = relationship(
        "ChatCapsuleRecord",
        back_populates="thread",
        uselist=False,
        cascade="all, delete-orphan",
    )
    cursors = relationship(
        "ChatProviderCursorRecord",
        back_populates="thread",
        cascade="all, delete-orphan",
    )


class ChatTurnRecord(Base):
    """Single canonical turn in a unified multi-provider thread."""

    __tablename__ = "chat_turns"
    __table_args__ = (UniqueConstraint("thread_id", "seq", name="uq_chat_turn_thread_seq"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    thread_id = Column(
        String(36),
        ForeignKey("chat_threads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id = Column(String(64), default="default", nullable=False, index=True)
    seq = Column(Integer, nullable=False)
    role = Column(String(24), nullable=False)  # user | assistant | system | tool
    provider_id = Column(String(32), default="", nullable=False, index=True)
    model_label = Column(String(64), default="", nullable=False)
    external_session_url = Column(String(1024), default="", nullable=False)
    status = Column(String(24), default="ok", nullable=False)  # ok | rate_limited | partial | error
    latency_ms = Column(Integer, default=0, nullable=False)
    content = Column(Text, default="", nullable=False)
    pin_kind = Column(String(32), nullable=True)  # decision | constraint | rejection | None
    metadata_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    thread = relationship("ChatThreadRecord", back_populates="turns")


class ChatCapsuleRecord(Base):
    """Tier-2 Working Memory Capsule distilled for zero-loss handoffs and resets."""

    __tablename__ = "chat_capsules"

    thread_id = Column(
        String(36),
        ForeignKey("chat_threads.id", ondelete="CASCADE"),
        primary_key=True,
    )
    version = Column(Integer, default=1, nullable=False)
    objective = Column(Text, default="", nullable=False)
    summary_md = Column(Text, default="", nullable=False)
    decisions_json = Column(JSON, default=list, nullable=False)
    constraints_json = Column(JSON, default=list, nullable=False)
    open_questions_json = Column(JSON, default=list, nullable=False)
    last_turn_seq = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    thread = relationship("ChatThreadRecord", back_populates="capsule")


class ChatProviderCursorRecord(Base):
    """Tracks how far each provider's current browser tab session is synced on a thread."""

    __tablename__ = "chat_provider_cursors"
    __table_args__ = (UniqueConstraint("thread_id", "provider_id", name="uq_cursor_thread_provider"),)

    id = Column(String(64), primary_key=True)  # f"{thread_id}:{provider_id}"
    thread_id = Column(
        String(36),
        ForeignKey("chat_threads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider_id = Column(String(32), nullable=False, index=True)
    tab_url = Column(String(1024), default="", nullable=False)
    last_synced_seq = Column(Integer, default=0, nullable=False)
    cooldown_until = Column(DateTime, nullable=True)
    last_error = Column(Text, default="", nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    thread = relationship("ChatThreadRecord", back_populates="cursors")


class ProjectDecisionRecord(Base):
    """Long-lived project decisions & constraints shared across threads and agents."""

    __tablename__ = "memory_project_decisions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(64), default="default", nullable=False, index=True)
    source_thread_id = Column(String(36), nullable=True, index=True)
    source_turn_id = Column(String(36), nullable=True)
    provider_id = Column(String(32), default="", nullable=False)
    kind = Column(String(24), default="decision", nullable=False)  # decision | constraint | rejection
    title = Column(String(255), nullable=False)
    detail = Column(Text, default="", nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)
