"""Unit tests for open-tab failover priority and chat extras (rename, delete, export-md, retry, cooldown reset)."""
from __future__ import annotations

import json
from typing import List

from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.api.routers import browser_bridge
from engine.api.routers.chat import get_orchestrator
from engine.database.session import SessionLocal, init_db
from engine.memory import ChatOrchestrator, ProviderCallResult, get_provider_cursor


def test_open_tab_failover_priority_and_extras():
    init_db()
    dispatched: List[str] = []

    async def fake_dispatcher(provider_id: str, prompt: str, project_id: str, reset_session: bool, timeout_s: float) -> ProviderCallResult:
        dispatched.append(provider_id)
        if provider_id == "chatgpt":
            return ProviderCallResult(success=False, provider_id="chatgpt", rate_limited=True, http_status=429, error="HTTP 429")
        return ProviderCallResult(success=True, provider_id=provider_id, text=f"{provider_id} answered cleanly.", latency_ms=15)

    app = create_app(allow_insecure=True)
    app.dependency_overrides[get_orchestrator] = lambda: ChatOrchestrator(dispatcher=fake_dispatcher)
    client = TestClient(app)

    # Mark ONLY gemini as open in Chrome while claude/perplexity are closed -> failover should jump straight to gemini!
    browser_bridge.state_manager.providers["gemini"]["isOpen"] = True
    try:
        tid = client.post(
            "/api/chat/threads",
            json={
                "title": "Initial Title",
                "project_id": "extras-proj",
                "active_provider": "chatgpt",
                "fallback_chain": ["chatgpt", "claude", "perplexity", "gemini", "ollama"],
            },
        ).json()["thread"]["id"]

        res = client.post(f"/api/chat/threads/{tid}/send", json={"prompt": "Test open tab failover"}).json()
        assert res["success"] is True
        assert res["provider_used"] == "gemini"
        assert dispatched == ["chatgpt", "gemini"]

        # Reset cooldown manually -> clears DB cursor + state_manager
        rst = client.post("/api/chat/providers/chatgpt/reset-cooldown")
        assert rst.status_code == 200
        assert rst.json()["cleared_cursors"] == 1
        with SessionLocal() as db:
            cur = get_provider_cursor(db, tid, "chatgpt")
            assert cur is not None and cur["cooldown_until"] is None

        # Retry latest turn via Perplexity without duplicating user bubble
        with client.stream("POST", f"/api/chat/threads/{tid}/retry-stream", json={"provider_id": "perplexity"}) as resp:
            assert resp.status_code == 200
            evts = [json.loads(line[6:]) for line in resp.iter_lines() if line and line.startswith("data: ")]
        assert any(e.get("event") == "completed" and e.get("provider_used") == "perplexity" for e in evts)

        detail = client.get(f"/api/chat/threads/{tid}").json()
        user_turns = [t for t in detail["turns"] if t["role"] == "user"]
        assert len(user_turns) == 1

        # Rename + Export Markdown + Delete (clean FTS5)
        upd = client.patch(f"/api/chat/threads/{tid}", json={"title": "Renamed Session"})
        assert upd.status_code == 200
        assert upd.json()["thread"]["title"] == "Renamed Session"

        md = client.get(f"/api/chat/threads/{tid}/export-md")
        assert md.status_code == 200
        assert "# Renamed Session" in md.json()["markdown"]
        assert "PERPLEXITY" in md.json()["markdown"]

        dlt = client.delete(f"/api/chat/threads/{tid}")
        assert dlt.status_code == 200 and dlt.json()["deleted"] is True
        assert client.get(f"/api/chat/threads/{tid}").status_code == 404
        assert client.get("/api/chat/search", params={"q": "failover", "project_id": "extras-proj"}).json()["results"] == []
    finally:
        browser_bridge.state_manager.providers["gemini"]["isOpen"] = False
        app.dependency_overrides.clear()


def test_stop_button_cancels_inflight_thread_and_bridge_command():
    """Calling POST /api/chat/threads/{id}/cancel cancels in-flight bridge command without failover."""
    import threading
    import time

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)
    tid = client.post(
        "/api/chat/threads",
        json={"title": "Cancel Test", "project_id": "cancel-proj", "active_provider": "meta_ai"},
    ).json()["thread"]["id"]

    result_holder = {}

    def _run_send():
        res = client.post(
            f"/api/chat/threads/{tid}/send",
            json={"prompt": "Generate long scene", "provider_id": "meta_ai", "modality": "image"},
        )
        result_holder["status_code"] = res.status_code
        result_holder["json"] = res.json()

    th = threading.Thread(target=_run_send)
    th.start()
    try:
        # Wait briefly for command to be enqueued on browser_bridge
        for _ in range(40):
            if browser_bridge.state_manager.command_queue:
                break
            time.sleep(0.02)
        assert browser_bridge.state_manager.command_queue
        cid = browser_bridge.state_manager.command_queue[0]["id"]

        cancel_res = client.post(f"/api/chat/threads/{tid}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["cancelled_commands"] >= 1
        th.join(timeout=5)
        assert result_holder.get("status_code") == 200
        assert result_holder["json"].get("cancelled") is True
        assert browser_bridge.state_manager.command_history[cid]["status"] == "CANCELLED"

        polled = client.get("/api/browser-bridge/poll-commands").json()
        assert any(c["command_id"] == cid for c in polled.get("cancel_commands", []))

        js = client.get("/chronoflow/static/unified_chat.js").text
        assert "ucStopProcessing" in js and "is-stop" in js

        ui_html = client.get("/chronoflow/ui").text
        assert "AI Studio" in ui_html
        assert 'id="navMoreBtn"' in ui_html
        assert 'id="navMoreMenu"' in ui_html
        # Order check: AI Studio comes before More dropdown containing Gallery, Storyboard, Organizer, Web AI Bridge
        ai_pos = ui_html.index("AI Studio")
        more_pos = ui_html.index('id="navMoreBtn"')
        assert ai_pos < more_pos
        for label in ("Gallery", "Storyboard", "Organizer", "Web AI Bridge"):
            assert label in ui_html[more_pos:]
    finally:
        browser_bridge.state_manager.command_queue.clear()
        browser_bridge.state_manager.pending_cancels.clear()


def test_auto_launch_service_when_down_or_closed(monkeypatch):
    """Explicit closed portal keeps its target provider (launching tab in extension) & Ollama auto-starts if down."""
    import asyncio
    from pathlib import Path
    from engine.memory import orchestrator as orch_mod

    # 1. Verify extension background worker explicitly launches requested provider instead of hijacking another open tab
    sw_src = Path("apps/browser-extension/src/background/service_worker.ts").read_text(encoding="utf-8")
    assert "async function launchFreshTabForProvider" in sw_src
    assert "async function sendCommandToProviderTab" in sw_src
    assert "return await launchFreshTabForProvider(providerId, commandId, targetUrlOverride);" in sw_src

    # 2. Verify ensure_ollama_running launches `ollama serve` when port 11434 is unreachable
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: "C:/ollama/ollama.exe" if name == "ollama" else None)
    conn_checks = {"n": 0}

    class _DummySock:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    def _fake_conn(_addr, timeout=0.35):
        conn_checks["n"] += 1
        if conn_checks["n"] == 1:
            raise OSError("connection refused")
        return _DummySock()

    spawned = []

    def _fake_popen(cmd, **kwargs):
        spawned.append(cmd)
        return object()

    monkeypatch.setattr("socket.create_connection", _fake_conn)
    monkeypatch.setattr("subprocess.Popen", _fake_popen)
    assert asyncio.run(orch_mod.ensure_ollama_running()) is True
    assert spawned == [["C:/ollama/ollama.exe", "serve"]]

    # 3. Verify closed explicit provider (meta_ai closed, gemini open) STILL queues meta_ai so extension launches its tab
    import threading
    import time

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)
    browser_bridge.state_manager.providers["gemini"]["isOpen"] = True
    browser_bridge.state_manager.providers["meta_ai"]["isOpen"] = False
    queued_providers = []
    done_ev = threading.Event()

    def _complete_meta():
        for _ in range(150):
            if done_ev.is_set():
                return
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                queued_providers.append(cmd.get("providerId"))
                cid = cmd["id"]
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["imported_assets"] = [
                    {"asset_id": "meta-auto-1", "provider_id": "meta_ai", "width": 1024, "height": 576}
                ]
                browser_bridge.state_manager.notify_command(cid)
                return
            time.sleep(0.02)

    th = threading.Thread(target=_complete_meta)
    th.start()
    try:
        tid = client.post(
            "/api/chat/threads",
            json={"title": "Auto Launch Tab", "project_id": "launch-proj", "active_provider": "meta_ai"},
        ).json()["thread"]["id"]
        res = client.post(
            f"/api/chat/threads/{tid}/send",
            json={"prompt": "Draw glowing city", "provider_id": "meta_ai", "modality": "image"},
        )
        done_ev.set()
        th.join(timeout=5)
        assert res.status_code == 200
        assert queued_providers == ["meta_ai"]
        assert res.json()["assistant_turn"]["provider_id"] == "meta_ai"
    finally:
        done_ev.set()
        browser_bridge.state_manager.providers["gemini"]["isOpen"] = False
        browser_bridge.state_manager.command_queue.clear()
