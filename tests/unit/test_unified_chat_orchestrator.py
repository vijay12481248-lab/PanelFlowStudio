"""Unit tests for Phase 2 CapsuleCompiler, ChatOrchestrator auto-failover, 2nd opinion, broadcast, and /api/chat SSE."""
from __future__ import annotations

import asyncio
import json
from typing import List, Tuple

from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.api.routers import browser_bridge
from engine.api.routers.chat import get_orchestrator
from engine.database.session import SessionLocal, init_db
from engine.memory import (
    ChatOrchestrator,
    ProviderCallResult,
    clear_provider_cooldown,
    compile_prompt_for_provider,
    create_thread,
    ensure_memory_tables,
    extract_state_delta,
    record_decision,
    append_turn,
    update_provider_cursor,
)


def test_capsule_compiler_modes_direct_delta_and_full_capsule():
    init_db()
    with SessionLocal() as db:
        ensure_memory_tables(db.get_bind())
        t = create_thread(
            db,
            title="Compiler Mode Check",
            project_id="comp-proj",
            active_provider="chatgpt",
            objective="Validate direct vs delta vs full_capsule prompt compilation",
        )
        tid = t["id"]

        # 1. Empty thread -> direct
        c1 = compile_prompt_for_provider(db, thread_id=tid, target_provider="chatgpt", user_message="Start design")
        assert c1.mode == "direct"
        assert c1.compiled_text.startswith("Start design")

        t1 = append_turn(db, thread_id=tid, role="user", provider_id="owner", content="Start design")
        t2 = append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="chatgpt",
            external_session_url="https://chatgpt.com/c/s1",
            content="Let us store state in SQLite WAL.",
        )
        update_provider_cursor(
            db,
            thread_id=tid,
            provider_id="chatgpt",
            tab_url="https://chatgpt.com/c/s1",
            last_synced_seq=t2["seq"],
        )

        # Same provider next turn (excluding pending user_turn) -> still direct, no bloat
        t3_user = append_turn(db, thread_id=tid, role="user", provider_id="owner", content="What about search?")
        c2 = compile_prompt_for_provider(
            db,
            thread_id=tid,
            target_provider="chatgpt",
            user_message="What about search?",
            current_tab_url="https://chatgpt.com/c/s1",
            exclude_turn_id=t3_user["id"],
        )
        assert c2.mode == "direct"

        # Claude adds an external turn -> chatgpt is now behind -> delta mode
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="claude",
            content="Use SQLite FTS5 with BM25 ranking.",
        )
        t5_user = append_turn(db, thread_id=tid, role="user", provider_id="owner", content="Summarize next step")
        c3_delta = compile_prompt_for_provider(
            db,
            thread_id=tid,
            target_provider="chatgpt",
            user_message="Summarize next step",
            current_tab_url="https://chatgpt.com/c/s1",
            exclude_turn_id=t5_user["id"],
        )
        assert c3_delta.mode == "delta"
        assert "INCREMENTAL DELTA" in c3_delta.compiled_text
        assert "Use SQLite FTS5 with BM25 ranking." in c3_delta.compiled_text

        # ChatGPT opens a brand-new tab URL -> resets cursor -> full_capsule mode
        record_decision(db, project_id="comp-proj", title="Use SQLite FTS5", kind="decision")
        c4_capsule = compile_prompt_for_provider(
            db,
            thread_id=tid,
            target_provider="chatgpt",
            user_message="Continue design",
            current_tab_url="https://chatgpt.com/c/brand-new-session",
            exclude_turn_id=t5_user["id"],
        )
        assert c4_capsule.mode == "full_capsule"
        assert "PANELFLOW CONTEXT HANDOFF CAPSULE" in c4_capsule.compiled_text
        assert "Use SQLite FTS5" in c4_capsule.compiled_text
        assert "What about search?" in c4_capsule.compiled_text


def test_extract_state_delta_cleanly_strips_footer():
    raw = (
        "Here is the clean architecture proposal.\n"
        '<pf_state_delta>{"decisions":["Single Source DB"],"constraints":["Zero Docker"],"open_questions":["Phase 4 vectors?"],"summary":"DB owns chat"}</pf_state_delta>'
    )
    clean, delta = extract_state_delta(raw)
    assert clean == "Here is the clean architecture proposal."
    assert delta["decisions"] == ["Single Source DB"]
    assert delta["constraints"] == ["Zero Docker"]


def test_chat_api_failover_second_opinion_broadcast_and_sse():
    init_db()
    calls: List[Tuple[str, str]] = []
    chatgpt_attempts = {"count": 0}

    async def fake_dispatcher(
        provider_id: str,
        compiled_prompt: str,
        project_id: str,
        reset_session: bool,
        timeout_seconds: float,
    ) -> ProviderCallResult:
        calls.append((provider_id, compiled_prompt))
        if provider_id == "chatgpt":
            chatgpt_attempts["count"] += 1
            # Simulate a 429 rate limit specifically on the 2nd ChatGPT call
            if chatgpt_attempts["count"] == 2:
                return ProviderCallResult(
                    success=False,
                    provider_id="chatgpt",
                    rate_limited=True,
                    http_status=429,
                    retry_after_seconds=120,
                    tab_url="https://chatgpt.com/c/c1",
                    error="HTTP 429 usage_limit",
                )
        if provider_id == "claude":
            return ProviderCallResult(
                success=True,
                provider_id="claude",
                text=(
                    "Claude took over seamlessly with full context.\n"
                    '<pf_state_delta>{"decisions":["Failover worked cleanly"],"constraints":[],"open_questions":[],"summary":"Claude active"}</pf_state_delta>'
                ),
                tab_url="https://claude.ai/chat/cl1",
                latency_ms=42,
            )
        if provider_id == "gemini":
            return ProviderCallResult(
                success=True,
                provider_id="gemini",
                text="Gemini 2nd opinion: confirm SQLite FTS5 + cursor sync.",
                tab_url="https://gemini.google.com/app/g1",
                latency_ms=35,
            )
        return ProviderCallResult(
            success=True,
            provider_id=provider_id,
            text=f"{provider_id} initial architecture reply.",
            tab_url="https://chatgpt.com/c/c1",
            latency_ms=25,
        )

    fake_orch = ChatOrchestrator(dispatcher=fake_dispatcher)
    app = create_app(allow_insecure=True)
    app.dependency_overrides[get_orchestrator] = lambda: fake_orch
    client = TestClient(app)

    try:
        # 1. Create thread
        ct = client.post(
            "/api/chat/threads",
            json={
                "title": "Failover Walkthrough",
                "project_id": "orch-proj",
                "active_provider": "chatgpt",
                "fallback_chain": ["chatgpt", "claude", "gemini", "ollama"],
                "objective": "Never lose context on 429",
            },
        )
        assert ct.status_code == 200
        tid = ct.json()["thread"]["id"]

        # 2. Normal first turn on chatgpt (direct)
        s1 = client.post(f"/api/chat/threads/{tid}/send", json={"prompt": "Outline the router"})
        assert s1.status_code == 200
        d1 = s1.json()
        assert d1["success"] is True
        assert d1["provider_used"] == "chatgpt"
        assert d1["compile_mode"] == "direct"

        # 3. Turn #2 hits 429 on chatgpt -> SSE stream emits failover -> claude takes over with full_capsule!
        with client.stream(
            "POST",
            f"/api/chat/threads/{tid}/send-stream",
            json={"prompt": "Now trigger rate limit and continue"},
        ) as resp:
            assert resp.status_code == 200
            sse_events = [
                json.loads(line[6:])
                for line in resp.iter_lines()
                if line and line.startswith("data: ")
            ]

        event_names = [e["event"] for e in sse_events]
        assert "failover" in event_names
        assert "completed" in event_names
        completed_evt = [e for e in sse_events if e["event"] == "completed"][-1]
        assert completed_evt["provider_used"] == "claude"
        assert completed_evt["compile_mode"] == "full_capsule"
        assert "Failover worked cleanly" in completed_evt["capsule"]["decisions"]
        # Verify Claude actually received the Turn 1 context inside its capsule prompt!
        claude_prompt = [p for pid, p in calls if pid == "claude"][-1]
        assert "Outline the router" in claude_prompt
        assert "PANELFLOW CONTEXT HANDOFF CAPSULE" in claude_prompt

        # 4. Request 2nd opinion from Gemini without switching primary (active stays claude)
        op2 = client.post(
            f"/api/chat/threads/{tid}/second-opinion",
            json={"target_provider": "gemini", "question": "Any risks with SQLite FTS5?", "switch_active": False},
        )
        assert op2.status_code == 200
        assert op2.json()["provider_used"] == "gemini"
        assert op2.json()["compile_mode"] == "full_capsule"

        # 5. Broadcast compare across Claude (delta with Gemini turn!) and Gemini (direct/delta)
        bc = client.post(
            f"/api/chat/threads/{tid}/broadcast",
            json={"prompt": "Final go/no-go check?", "providers": ["claude", "gemini"]},
        )
        assert bc.status_code == 200
        bc_data = bc.json()
        assert bc_data["success"] is True
        by_pid = {r["provider_id"]: r for r in bc_data["responses"]}
        assert by_pid["claude"]["compile_mode"] == "delta"
        # Ensure Claude saw Gemini's 2nd opinion in its delta!
        last_claude_prompt = [p for pid, p in calls if pid == "claude"][-1]
        assert "Gemini 2nd opinion" in last_claude_prompt

        # 6. Clear cooldown manually (simulating cooldown expiry) -> send to chatgpt -> receives delta of Claude+Gemini turns!
        with SessionLocal() as db:
            clear_provider_cooldown(db, tid, "chatgpt")
        s_back = client.post(f"/api/chat/threads/{tid}/send", json={"prompt": "Back on ChatGPT now", "provider_id": "chatgpt"})
        assert s_back.status_code == 200
        assert s_back.json()["provider_used"] == "chatgpt"
        assert s_back.json()["compile_mode"] == "delta"

        # 7. Verify canonical timeline + FTS5 search
        detail = client.get(f"/api/chat/threads/{tid}").json()
        assert len(detail["turns"]) >= 9
        assert any(c["provider_id"] == "claude" for c in detail["cursors"])
        search = client.get("/api/chat/search", params={"q": "fts5", "project_id": "orch-proj"}).json()
        assert len(search["results"]) >= 1
    finally:
        app.dependency_overrides.clear()


def test_bridge_state_manager_wait_for_command_event():
    async def _run():
        cmd_id = "waiter-test-cmd-1"
        browser_bridge.state_manager.command_history[cmd_id] = {
            "id": cmd_id,
            "status": "QUEUED",
            "steps": [],
        }

        async def _complete_soon():
            await asyncio.sleep(0.05)
            browser_bridge.state_manager.command_history[cmd_id]["status"] = "COMPLETED"
            browser_bridge.state_manager.command_history[cmd_id]["text"] = "Done quickly"
            browser_bridge.state_manager.notify_command(cmd_id)

        asyncio.create_task(_complete_soon())
        cmd = await browser_bridge.state_manager.wait_for_command(cmd_id, timeout_seconds=2.0)
        assert cmd is not None
        assert cmd["status"] == "COMPLETED"
        assert cmd["text"] == "Done quickly"

    asyncio.run(_run())


def test_unified_chat_image_mode_defaults_to_local_zimage(monkeypatch):
    import io
    from PIL import Image
    from engine.comfyui import art as art_mod

    init_db()
    calls = []
    buf = io.BytesIO()
    Image.new("RGB", (64, 32), "navy").save(buf, "PNG")
    fake_png = buf.getvalue()

    class FakeArtEngine:
        def generate(self, prompt, negative_prompt="", width=1344, height=768, seed=None, prefix="panelflow_art", workflow_id="zimage_turbo", **kw):
            calls.append((prompt, width, height, workflow_id))
            return art_mod.ArtImage(png=fake_png, width=64, height=32, prompt_id="p-local", workflow_id=workflow_id,
                                    workflow_sha256="a" * 64, model_files=[], source_output={}, seed=1)

    monkeypatch.setattr(art_mod, "ArtEngine", FakeArtEngine)
    app = create_app(allow_insecure=True)
    client = TestClient(app)
    ct = client.post("/api/chat/threads", json={"title": "Local Img", "project_id": "img-proj", "active_provider": "chatgpt"})
    tid = ct.json()["thread"]["id"]

    res = client.post(
        f"/api/chat/threads/{tid}/send",
        json={"prompt": "Rainy alley", "modality": "image", "provider_id": "zimage_turbo", "aspect_ratio": "16:9"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["success"] is True
    assert body["provider_used"] == "zimage_turbo"
    assert calls == [("Rainy alley", 1344, 768, "zimage_turbo")]
