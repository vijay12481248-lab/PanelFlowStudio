"""Unit tests for Phase 4: AgentRuntime shared memory tools, WebBridge 429 failover, and GPU-gated distiller."""
from __future__ import annotations

import asyncio
import json
import time
from decimal import Decimal
from unittest.mock import patch

from engine.api.routers import browser_bridge
from engine.database.session import SessionLocal, init_db
from engine.memory import (
    append_turn,
    create_thread,
    distill_thread_capsule,
    ensure_memory_tables,
    get_capsule,
    list_decisions,
    record_decision,
    upsert_capsule,
)
from engine.studio_team.agents import AGENTS, validate_registry
from engine.studio_team.backends.web_bridge import WebBridgeBackend
from engine.studio_team.bus import MessageBus
from engine.studio_team.runtime import AgentRuntime
from engine.studio_team.schemas import Backend, BrainError, BrainProfile, BrainRequest, BrainResult, BrainTarget, Tier
from engine.studio_team.tools import build_default_registry


class _FakeRouter:
    """Drives AgentRuntime through memory_search -> memory_get_capsule -> memory_record_finding -> final."""

    def __init__(self, thread_id: str, project_id: str) -> None:
        self.thread_id = thread_id
        self.project_id = project_id
        self.prompts: list[str] = []
        self.step = 0

    async def complete(self, req: BrainRequest, escalate_reason=None) -> BrainResult:
        self.prompts.append(req.prompt)
        self.step += 1
        if self.step == 1:
            data = {"action": "tool", "name": "memory_search", "args": {"query": "SQLite WAL", "project_id": self.project_id}}
        elif self.step == 2:
            data = {"action": "tool", "name": "memory_get_capsule", "args": {"thread_id": self.thread_id, "project_id": self.project_id}}
        elif self.step == 3:
            data = {
                "action": "tool",
                "name": "memory_record_finding",
                "args": {
                    "title": "WAL mode verified safe for concurrent reads",
                    "detail": "Observed pragma journal_mode=WAL in session.py",
                    "kind": "decision",
                    "project_id": self.project_id,
                    "thread_id": self.thread_id,
                },
            }
        else:
            data = {"action": "final", "result": "Verified memory context and recorded finding."}
        return BrainResult(
            text=json.dumps(data),
            data=data,
            backend=Backend.OLLAMA,
            model="fake",
            tokens_in=10,
            tokens_out=10,
            cost_usd=Decimal("0"),
            latency_ms=1,
        )


def test_studio_team_registry_valid_with_memory_tools():
    reg = build_default_registry(MessageBus())
    validate_registry(reg)
    for role, agent in AGENTS.items():
        assert {"memory_search", "memory_get_capsule", "memory_record_finding"} <= set(agent.tools), role


def test_agent_runtime_shared_memory_preamble_and_tools():
    init_db()
    with SessionLocal() as db:
        ensure_memory_tables(db.get_bind())
        t = create_thread(
            db,
            title="Agent Shared Brain Check",
            project_id="p4-proj",
            objective="Share chat decisions with Studio Team engineer",
        )
        tid = t["id"]
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="claude",
            content="PanelFlow relies on SQLite WAL mode across readers and writers.",
        )
        upsert_capsule(db, thread_id=tid, summary_md="Use SQLite WAL + FTS5", decisions=["SQLite WAL required"])
        record_decision(db, project_id="p4-proj", source_thread_id=tid, title="No external Docker DB", kind="constraint")

    fake_router = _FakeRouter(tid, "p4-proj")
    reg = build_default_registry(MessageBus())
    runtime = AgentRuntime(fake_router, reg, bus=MessageBus())

    res = asyncio.run(
        runtime.run(
            "engineer",
            "Check memory and log your verification.",
            memory_thread_id=tid,
            memory_project_id="p4-proj",
            max_steps=6,
        )
    )
    assert res.status == "final"
    # 1st prompt injected shared memory preamble
    assert "[SHARED PROJECT MEMORY CONTEXT]" in fake_router.prompts[0]
    assert "No external Docker DB" in fake_router.prompts[0]
    # 2nd & 3rd prompts saw FTS5 hit & capsule data in OBSERVATION
    assert "SQLite WAL mode" in fake_router.prompts[1]
    assert "Use SQLite WAL + FTS5" in fake_router.prompts[2]

    # Finding persisted back to shared SQLite visible to future chats
    with SessionLocal() as db:
        decs = list_decisions(db, project_id="p4-proj")
        titles = [d["title"] for d in decs]
        assert "WAL mode verified safe for concurrent reads" in titles
        eng_dec = next(d for d in decs if d["title"] == "WAL mode verified safe for concurrent reads")
        assert eng_dec["provider_id"] == "agent:engineer"


def test_web_bridge_backend_raises_429_for_cooldown_and_rate_limit():
    backend = WebBridgeBackend(timeout_seconds=1.5)
    target = BrainTarget(backend=Backend.WEB_BRIDGE, provider_id="web_bridge", model="claude")
    profile = BrainProfile(agent_id="engineer", tier=Tier.T3, targets=[target], allow_cloud=True)
    req = BrainRequest(agent_id="engineer", prompt="Hello Claude")

    # 1. Pre-existing cooldown triggers immediate HTTP 429 BrainError without queueing
    browser_bridge.state_manager.providers["claude"]["cooldownUntil"] = time.time() + 60
    try:
        try:
            asyncio.run(backend.complete(target, profile, req))
            raise AssertionError("Expected BrainError on active cooldown")
        except BrainError as exc:
            assert "429" in str(exc)
    finally:
        browser_bridge.state_manager.providers["claude"]["cooldownUntil"] = None

    # 2. Queued command resolving with rate_limited=True raises HTTP 429 BrainError
    async def _run_rate_limit_cmd():
        async def _resolve_soon():
            await asyncio.sleep(0.05)
            assert browser_bridge.state_manager.command_queue
            cmd = browser_bridge.state_manager.command_queue.pop(0)
            cid = cmd["id"]
            browser_bridge.state_manager.command_history[cid]["status"] = "FAILED"
            browser_bridge.state_manager.command_history[cid]["rate_limited"] = True
            browser_bridge.state_manager.command_history[cid]["http_status"] = 429
            browser_bridge.state_manager.command_history[cid]["error"] = "Quota reached"
            browser_bridge.state_manager.notify_command(cid)

        asyncio.create_task(_resolve_soon())
        try:
            await backend.complete(target, profile, req)
            raise AssertionError("Expected BrainError when command finishes rate_limited")
        except BrainError as exc:
            assert "429" in str(exc)

    try:
        asyncio.run(_run_rate_limit_cmd())
    finally:
        browser_bridge.state_manager.command_queue.clear()


def test_distiller_skips_when_gpu_busy_and_compacts_when_idle():
    init_db()
    with SessionLocal() as db:
        ensure_memory_tables(db.get_bind())
        t = create_thread(db, title="Distill Check", project_id="distill-proj", objective="Initial goal")
        tid = t["id"]
        append_turn(db, thread_id=tid, role="user", provider_id="owner", content="Should we avoid Redis?")
        append_turn(db, thread_id=tid, role="assistant", provider_id="gemini", content="Yes, use SQLite WAL only.")

        # 1. GPU busy -> graceful skip, no VRAM contention
        with patch("engine.system.resources.resource_manager.can_admit_gpu_job", return_value=(False, "ComfyUI rendering")):
            skipped = asyncio.run(distill_thread_capsule(db, tid, check_gpu=True))
            assert skipped["distilled"] is False
            assert skipped["reason"] == "gpu_busy"

        # 2. Idle / summarizer available -> merges into capsule & project decisions
        async def fake_summarizer(_prompt: str) -> dict:
            return {
                "objective": "Single-file local storage architecture",
                "summary": "- Chose SQLite WAL without Redis.",
                "decisions": ["Use SQLite WAL only"],
                "constraints": ["Avoid Redis daemon"],
                "open_questions": ["Verify Windows WAL locks"],
            }

        ok = asyncio.run(distill_thread_capsule(db, tid, summarizer=fake_summarizer, check_gpu=True))
        assert ok["distilled"] is True
        assert ok["turns_compacted"] == 2
        cap = get_capsule(db, tid)
        assert cap is not None
        assert "Use SQLite WAL only" in cap["decisions"]
        assert "Avoid Redis daemon" in cap["constraints"]
        decs = list_decisions(db, project_id="distill-proj")
        assert any(d["title"] == "Use SQLite WAL only" for d in decs)
