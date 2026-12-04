"""Unit tests for unified cross-provider chat memory, FTS5 search, portable Git sync, and rate-limit hooks."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from engine.api.app import create_app
from engine.api.routers import browser_bridge
from engine.database.session import SessionLocal, init_db
from engine.memory import (
    append_turn,
    clear_provider_cooldown,
    create_thread,
    ensure_memory_tables,
    export_portable_snapshot,
    get_capsule,
    get_provider_cursor,
    get_thread,
    import_portable_snapshot,
    list_decisions,
    list_turns,
    mark_provider_url_changed,
    record_decision,
    search_turns_fts,
    set_provider_cooldown,
    update_provider_cursor,
    upsert_capsule,
)


def _fresh_sqlite_session(tmp_path: Path, name: str):
    db_file = tmp_path / name
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    ensure_memory_tables(eng)
    return sessionmaker(autocommit=False, autoflush=False, bind=eng)


def test_cross_provider_memory_turns_fts_and_cursors(tmp_path: Path):
    init_db()
    SessionFactory = _fresh_sqlite_session(tmp_path, "mem_a.db")
    with SessionFactory() as db:
        t = create_thread(
            db,
            title="Unified Architecture Design",
            project_id="panelflow-arch",
            active_provider="chatgpt",
            objective="Design zero-loss failover across web providers",
        )
        tid = t["id"]

        append_turn(db, thread_id=tid, role="user", content="How do we avoid losing context on 429 rate limits?")
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="chatgpt",
            external_session_url="https://chatgpt.com/c/abc123?ref=tab",
            content="Store canonical turns in SQLite WAL and inject a Handoff Capsule on new sessions.",
        )
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="claude",
            external_session_url="https://claude.ai/chat/xyz789",
            content="Agreed. Also add FTS5 keyword recall with sanitized tokens like E_QUOTA_429.",
        )

        turns = list_turns(db, tid)
        assert [x["seq"] for x in turns] == [1, 2, 3]
        assert turns[1]["external_session_url"] == "https://chatgpt.com/c/abc123"
        assert turns[2]["provider_id"] == "claude"

        # FTS5 search handles punctuation/identifiers cleanly
        hits = search_turns_fts(db, "E_QUOTA_429: capsule?", project_id="panelflow-arch")
        assert len(hits) >= 2
        assert any("E_QUOTA_429" in h["content"] for h in hits)

        # Capsule update & project decisions
        cap = upsert_capsule(
            db,
            thread_id=tid,
            summary_md="Canonical turns live in PanelFlow SQLite.",
            decisions=["Use SQLite WAL + FTS5"],
            constraints=["No Docker or Qdrant required for v1"],
            open_questions=["Should Phase 4 add sqlite-vec?"],
            last_turn_seq=3,
        )
        assert cap["version"] == 2
        assert cap["last_turn_seq"] == 3

        record_decision(
            db,
            project_id="panelflow-arch",
            source_thread_id=tid,
            provider_id="claude",
            title="PanelFlow is Single Source of Truth",
            detail="Tabs are stateless workers.",
        )
        assert len(list_decisions(db, project_id="panelflow-arch")) == 1

        # Cursor updates & automatic reset when URL changes
        cur = update_provider_cursor(
            db,
            thread_id=tid,
            provider_id="chatgpt",
            tab_url="https://chatgpt.com/c/abc123?foo=bar",
            last_synced_seq=3,
        )
        assert cur["last_synced_seq"] == 3
        assert cur["tab_url"] == "https://chatgpt.com/c/abc123"

        reset_n = mark_provider_url_changed(db, "chatgpt", "https://chatgpt.com/c/brand-new")
        assert reset_n == 1
        cur_after = get_provider_cursor(db, tid, "chatgpt")
        assert cur_after is not None
        assert cur_after["last_synced_seq"] == 0

        cd = set_provider_cooldown(db, thread_id=tid, provider_id="chatgpt", retry_after_seconds=90, reason="HTTP 429")
        assert cd["cooldown_until"] is not None
        cd_cleared = clear_provider_cooldown(db, tid, "chatgpt")
        assert cd_cleared is not None
        assert cd_cleared["cooldown_until"] is None


def test_portable_snapshot_export_and_fresh_clone_rehydrate(tmp_path: Path):
    src_factory = _fresh_sqlite_session(tmp_path, "src.db")
    snap_dir = tmp_path / ".panelflow" / "memory"

    with src_factory() as src_db:
        t = create_thread(src_db, title="Portable Sync Check", project_id="proj-1", objective="Retain across laptops")
        tid = t["id"]
        append_turn(
            src_db,
            thread_id=tid,
            role="user",
            content="Persist everything to plaintext Git snapshots.",
            external_session_url="https://chatgpt.com/c/111?secret_tok=ignoreme",
        )
        append_turn(src_db, thread_id=tid, role="assistant", provider_id="gemini", content="Done with JSONL + Markdown.")
        upsert_capsule(
            src_db,
            thread_id=tid,
            summary_md="Exported to `.panelflow/memory/`.",
            decisions=["Export capsule as Markdown", "Export turns as JSONL"],
            last_turn_seq=2,
        )
        record_decision(src_db, project_id="proj-1", title="Never commit secrets", kind="constraint")

        manifest = export_portable_snapshot(src_db, snap_dir)
        assert manifest["threads"] == 1
        assert manifest["turns"] == 2
        assert manifest["decisions"] == 1

    # Query params stripped before Git export
    turns_jsonl = (snap_dir / "threads" / f"{tid}.jsonl").read_text(encoding="utf-8")
    assert "secret_tok" not in turns_jsonl
    assert "https://chatgpt.com/c/111" in turns_jsonl

    # Rehydrate onto a brand-new empty DB (simulating fresh git clone on new hardware)
    dst_factory = _fresh_sqlite_session(tmp_path, "dst_new_laptop.db")
    with dst_factory() as dst_db:
        res = import_portable_snapshot(dst_db, snap_dir, only_if_empty=True)
        assert res["imported"] is True
        assert res["threads"] == 1
        assert res["turns"] == 2
        assert res["decisions"] == 1

        # Second call with only_if_empty=True should be a no-op
        res2 = import_portable_snapshot(dst_db, snap_dir, only_if_empty=True)
        assert res2["imported"] is False
        assert res2["reason"] == "db_already_populated"

        restored_thread = get_thread(dst_db, tid)
        assert restored_thread is not None
        assert restored_thread["title"] == "Portable Sync Check"
        restored_cap = get_capsule(dst_db, tid)
        assert restored_cap is not None
        assert restored_cap["decisions"] == ["Export capsule as Markdown", "Export turns as JSONL"]

        # Rebuilt FTS5 index searches imported turns cleanly
        hits = search_turns_fts(dst_db, "JSONL Markdown", project_id="proj-1")
        assert len(hits) == 1
        assert hits[0]["provider_id"] == "gemini"


def test_bridge_rate_limit_cooldown_and_sync_tabs_cursor_reset():
    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    # Seed a thread & synced cursor for chatgpt on an active URL
    with SessionLocal() as db:
        ensure_memory_tables(db.get_bind())
        t = create_thread(db, title="Bridge Cooldown Test", project_id="bridge-test")
        tid = t["id"]
        update_provider_cursor(
            db,
            thread_id=tid,
            provider_id="chatgpt",
            tab_url="https://chatgpt.com/c/old-chat",
            last_synced_seq=4,
        )

    browser_bridge.state_manager.providers["chatgpt"]["url"] = "https://chatgpt.com/c/old-chat"
    try:
        # Enqueue text command, drain queue like extension poll, and report a 429 rate limit
        enq = client.post("/api/browser-bridge/execute-text", json={"provider_id": "chatgpt", "prompt": "Hello world"})
        assert enq.status_code == 200
        cmd_id = enq.json()["command_id"]
        poll = client.get("/api/browser-bridge/poll-commands")
        assert poll.status_code == 200

        res = client.post(
            "/api/browser-bridge/command-result",
            json={
                "command_id": cmd_id,
                "success": False,
                "provider_id": "chatgpt",
                "rate_limited": True,
                "http_status": 429,
                "retry_after_seconds": 120,
                "error": "Quota marker usage_limit on /backend-api/conversation",
            },
        )
        assert res.status_code == 200
        status_resp = client.get("/api/browser-bridge/status").json()
        assert status_resp["providers"]["chatgpt"]["cooldownUntil"] is not None
        assert "usage_limit" in status_resp["providers"]["chatgpt"]["rateLimitReason"]

        # Sync tabs with a changed URL -> cursor automatically resets to 0
        sync_resp = client.post(
            "/api/browser-bridge/sync-tabs",
            json={
                "providers": {
                    "chatgpt": {"isOpen": True, "url": "https://chatgpt.com/c/fresh-chat"},
                    "perplexity": {"isOpen": True, "url": "https://www.perplexity.ai/search/123"},
                    "deepseek": {"isOpen": True, "url": "https://chat.deepseek.com/"},
                    "grok": {"isOpen": True, "url": "https://grok.com/"},
                    "qwen": {"isOpen": True, "url": "https://chat.qwen.ai/"},
                }
            },
        )
        assert sync_resp.status_code == 200
        provs = sync_resp.json()["providers"]
        for expected_pid in ("perplexity", "deepseek", "grok", "qwen"):
            assert expected_pid in provs
            assert provs[expected_pid]["isOpen"] is True

        with SessionLocal() as db:
            cur = get_provider_cursor(db, tid, "chatgpt")
            assert cur is not None
            assert cur["last_synced_seq"] == 0
            assert cur["tab_url"] == "https://chatgpt.com/c/fresh-chat"
    finally:
        browser_bridge.state_manager.command_queue.clear()
        for pid in ("chatgpt", "perplexity", "deepseek", "grok", "qwen"):
            browser_bridge.state_manager.providers[pid]["cooldownUntil"] = None
            browser_bridge.state_manager.providers[pid]["rateLimitReason"] = None
            browser_bridge.state_manager.providers[pid]["isOpen"] = False
            browser_bridge.state_manager.providers[pid]["url"] = browser_bridge.state_manager.providers[pid]["default_url"]
