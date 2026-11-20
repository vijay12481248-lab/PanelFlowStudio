"""Message bus: durable, typed, addressed by role, Producer reads all."""
from __future__ import annotations

import logging

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables


@pytest.fixture()
def bus():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_messages"))
    return MessageBus()


def _send(bus, **kw):
    kw.setdefault("kind", "task")
    kw.setdefault("sender", "producer")
    kw.setdefault("recipient", "director")
    kw.setdefault("channel_id", "ch1")
    return bus.send(**kw)


def test_send_and_inbox_roundtrip(bus):
    mid = _send(bus, work_order_id="wo1", stage_key="concept", subject="write concept", body={"length_s": 25})
    got = bus.inbox("director")
    assert [m["id"] for m in got] == [mid]
    assert got[0]["kind"] == "task" and got[0]["body"] == {"length_s": 25} and got[0]["stage_key"] == "concept"
    assert bus.inbox("editor") == []
    assert bus.inbox("director", after_id=mid) == []


def test_unknown_role_or_kind_refused(bus):
    with pytest.raises(ValueError):
        _send(bus, kind="gossip")
    with pytest.raises(ValueError):
        _send(bus, recipient="intern")
    with pytest.raises(ValueError):
        _send(bus, sender="nobody")
    with pytest.raises(ValueError):
        _send(bus, channel_id="")


def test_only_producer_reads_everything(bus):
    _send(bus, work_order_id="wo1")
    _send(bus, recipient="editor", work_order_id="wo2")
    assert len(bus.read_all("producer")) == 2
    assert len(bus.read_all("producer", work_order_id="wo2")) == 1
    assert len(bus.read_all("manager")) == 2
    for role in ("director", "image_artist", "engineer", "quality_reviewer"):
        with pytest.raises(PermissionError):
            bus.read_all(role)


def test_body_too_large_refused(bus):
    with pytest.raises(ValueError):
        _send(bus, body={"x": "a" * 9000})
    with pytest.raises(ValueError):
        _send(bus, subject="s" * 201)
    with pytest.raises(ValueError):
        _send(bus, body={"x": object()})


def test_messages_survive_new_store_instance(bus):
    mid = _send(bus, kind="handoff", recipient="editor")
    assert [m["id"] for m in MessageBus().inbox("editor")] == [mid]


def test_log_has_no_body_text(bus, caplog):
    with caplog.at_level(logging.DEBUG, logger="panelflow.studio_team.bus"):
        _send(bus, subject="SECRET-SUBJECT", body={"t": "SECRET-BODY"})
    assert caplog.records
    assert "SECRET" not in caplog.text
