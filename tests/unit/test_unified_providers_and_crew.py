"""Tests for OpenCode backend, Unified Key, Custom Providers, continuous frontier prompting, and Live Crew mode."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import ai_studio as ai_router
from engine.api.routers import team as team_router
from engine.memory.orchestrator import ChatOrchestrator, ProviderCallResult
from engine.memory.store import create_thread, ensure_memory_tables
from engine.studio_team.agents import AgentDef
from engine.studio_team.backends.opencode import OpenCodeBackend
from engine.studio_team.bus import MessageBus
from engine.studio_team.runtime import AgentRuntime
from engine.studio_team.schemas import (
    Backend,
    BackendDisabled,
    BrainProfile,
    BrainRequest,
    BrainResult,
    BrainSchemaError,
    BrainTarget,
    Tier,
)
from engine.studio_team.stores import TeamSettings
from engine.studio_team.tools import ToolRegistry, ToolSpec


def _dummy_registry(tmp_path: Path) -> ToolRegistry:
    reg = ToolRegistry()

    def _write_fn(_ctx, rel_path: str, content: str) -> dict:
        p = (tmp_path / rel_path).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(p)}

    def _echo_fn(_ctx, msg: str) -> dict:
        return {"echo": msg}

    reg.register(
        ToolSpec(
            "fs_write",
            "Write file.",
            {"type": "object", "required": ["rel_path", "content"], "properties": {"rel_path": {"type": "string"}, "content": {"type": "string"}}},
            _write_fn,
        )
    )
    reg.register(
        ToolSpec(
            "echo",
            "Echo text.",
            {"type": "object", "required": ["msg"], "properties": {"msg": {"type": "string"}}},
            _echo_fn,
        )
    )
    return reg


@pytest.mark.asyncio
async def test_opencode_backend_executes_ndjson_and_respects_toggle(tmp_path: Path):
    st = TeamSettings(tmp_path / "settings.json")
    profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[BrainTarget(backend=Backend.OPENCODE, model="freellmapi/auto")], allow_cloud=True)
    target = profile.targets[0]
    req = BrainRequest(agent_id="director", prompt="Say ok", output_schema={"type": "object"})

    off_backend = OpenCodeBackend(st, runner=lambda *a: (0, "", ""))
    with pytest.raises(BackendDisabled):
        await off_backend.complete(target, profile, req)

    st.set_opencode_enabled(True)
    ndjson = '\n'.join([
        '{"type":"text","part":{"text":"{\\"action\\": \\"final\\", \\"result\\": \\"ready\\"}"}}',
        '{"type":"step_finish","part":{"tokens":{"input":42,"output":11}}}',
    ])
    calls = []

    def _fake_runner(args, timeout, cwd):
        calls.append((args, cwd))
        return 0, ndjson, ""

    on_backend = OpenCodeBackend(st, runner=_fake_runner)
    res = await on_backend.complete(target, profile, req)
    assert res.backend == Backend.OPENCODE
    assert res.data == {"action": "final", "result": "ready"}
    assert res.tokens_in == 42 and res.tokens_out == 11
    assert "--model" in calls[0][0] and "freellmapi/auto" in calls[0][0]


@pytest.mark.asyncio
async def test_runtime_continuous_prompting_blocks_premature_final_and_supports_batch(tmp_path: Path):
    reg = _dummy_registry(tmp_path)
    agent = AgentDef(
        role="builder",
        title="Builder",
        job="Build files.",
        system_prompt="Build real files.",
        tools=("fs_write", "echo"),
        atlas_roles=(),
        atlas_guides=(),
        handoff_to=(),
        ask_when_stuck=None,
    )

    replies = iter([
        BrainSchemaError("model reply was not a JSON object"),
        BrainResult(text="", data={"action": "final", "result": "Here are instructions to run manually."}, backend=Backend.AGY, model="m", tokens_in=1, tokens_out=1, cost_usd=Decimal("0"), latency_ms=1),
        BrainResult(
            text="",
            data={
                "action": "batch",
                "actions": [
                    {"name": "fs_write", "args": {"rel_path": "src/main.gd", "content": "extends Node\n"}},
                    {"name": "echo", "args": {"msg": "verified"}},
                ],
            },
            backend=Backend.AGY,
            model="m",
            tokens_in=1,
            tokens_out=1,
            cost_usd=Decimal("0"),
            latency_ms=1,
        ),
        BrainResult(text="", data={"action": "final", "result": "Created src/main.gd and verified."}, backend=Backend.AGY, model="m", tokens_in=1, tokens_out=1, cost_usd=Decimal("0"), latency_ms=1),
    ])
    prompts_seen = []

    class _SeqRouter:
        async def complete(self, req):
            prompts_seen.append(req.prompt)
            item = next(replies)
            if isinstance(item, Exception):
                raise item
            return item

    rt = AgentRuntime(_SeqRouter(), reg, agents={"builder": agent}, bus=MessageBus())
    out = await rt.run("builder", "Create game", max_steps=6, max_invalid_in_a_row=4, require_mutation=True)
    assert out.status == "final"
    assert (tmp_path / "src" / "main.gd").is_file()
    assert any("CONTINUATION REQUIRED" in p for p in prompts_seen)
    assert any("STOP BLOCKED" in p for p in prompts_seen)


def test_unified_key_opencode_and_custom_providers_api(tmp_path: Path, monkeypatch):
    from engine.config.settings import settings

    monkeypatch.setattr(settings, "app_data_dir", tmp_path)
    services = team_router.build_services(tmp_path / "config")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    app = FastAPI()
    app.include_router(ai_router.router)
    client = TestClient(app)

    res = client.put(
        "/api/ai-studio/settings",
        json={
            "agy_enabled": True,
            "opencode_enabled": True,
            "opencode_model": "opencode-go/gemini-4-argon",
            "sdk_model": "gemini-2.5-flash",
            "unified_preset": "freellmapi_local",
            "unified_key": "sk-unified-test-1234",
            "unified_endpoint": "http://localhost:3001/v1",
            "unified_model": "auto",
            "default_brain_mode": "opencode",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["agy_enabled"] is True
    assert body["opencode_enabled"] is True
    assert body["opencode_model"] == "opencode-go/gemini-4-argon"
    assert body["unified_has_key"] is True
    assert "sk-unified-test-1234" not in res.text
    assert any(p["provider_id"] == "freellmapi" and p["has_key"] and p["local"] for p in body["providers"])

    res_add = client.put(
        "/api/ai-studio/providers/my_custom_llm",
        json={
            "kind": "openai_compatible",
            "endpoint": "https://api.example.com/v1",
            "models": ["llama-3.3-70b", "qwen-2.5"],
            "api_key": "sk-custom-9999",
        },
    )
    assert res_add.status_code == 200
    assert res_add.json()["has_key"] is True
    assert "sk-custom-9999" not in res_add.text

    res_del = client.delete("/api/ai-studio/providers/my_custom_llm")
    assert res_del.status_code == 200 and res_del.json()["deleted"] == "my_custom_llm"


@pytest.mark.asyncio
async def test_live_crew_mode_shares_knowledge_communicates_and_writes_files(tmp_path: Path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from engine.database.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'chat.db'}")
    Base.metadata.create_all(engine)
    ensure_memory_tables(engine)
    SessionLocal = sessionmaker(bind=engine)

    services = team_router.build_services(tmp_path / "cfg")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    ws = tmp_path / "game_ws"
    ws.mkdir(parents=True, exist_ok=True)

    async def _fake_dispatch(pid: str, prompt: str, project_id: str, reset_session: bool, timeout_s: float) -> ProviderCallResult:
        # Simulate real sequential specialists collaborating & writing files
        if "YOUR ASSIGNMENT (Game Director (CEO))" in prompt:
            if "STEP 1:" not in prompt:
                return ProviderCallResult(
                    success=True,
                    provider_id=pid,
                    text='{"action":"tool","name":"share_knowledge","args":{"topic":"Game Pillars","summary":"Crisp platforming, 3-phase boss, -14 LUFS audio"}}',
                )
            return ProviderCallResult(
                success=True,
                provider_id=pid,
                text='{"action":"final","result":"Pillars locked and handed off."}',
            )
        if "Lead Game & Level Designer" in prompt or "Godot Engineering Architect" in prompt or "Gameplay & World Dev" in prompt:
            if "STEP 1:" not in prompt:
                return ProviderCallResult(
                    success=True,
                    provider_id=pid,
                    text='{"action":"batch","actions":[{"name":"fs_write","args":{"rel_path":"docs/SPEC.md","content":"# Spec\\n"}},{"name":"fs_write","args":{"rel_path":"src/player.gd","content":"extends CharacterBody2D\\n"}},{"name":"crew_message","args":{"to_role":"qa_verifier","subject":"Code ready","message":"Core scripts written."}}]}',
                )
            return ProviderCallResult(success=True, provider_id=pid, text='{"action":"final","result":"Deliverables written and handed off."}')
        return ProviderCallResult(success=True, provider_id=pid, text='{"action":"final","result":"QA verified all files."}')

    events = []

    async def _collect_event(e):
        events.append(e)

    with SessionLocal() as db:
        th = create_thread(db, project_id="game_studio", title="Crew Test", active_provider="antigravity")
        orch = ChatOrchestrator(dispatcher=_fake_dispatch)
        out = await orch.send_message(
            db,
            thread_id=th["id"],
            user_message="Build an end to end 2D game",
            provider_id="antigravity",
            crew_mode=True,
            workspace_dir=str(ws),
            on_event=_collect_event,
        )

    assert out["success"] is True
    assert out["compile_mode"] == "crew_orchestration"
    assert len(out["crew_comms"]) >= 5
    assert len(out["shared_knowledge"]) >= 5
    assert (ws / "docs" / "SPEC.md").is_file()
    assert (ws / "src" / "player.gd").is_file()
    assert any(e.get("event") == "agent_comm" for e in events)


@pytest.mark.asyncio
async def test_dispatch_brain_target_unwraps_factory_backends(tmp_path: Path):
    from engine.memory.orchestrator import _dispatch_brain_target

    svc = team_router.build_services(tmp_path / "cfg_factory")
    called = []

    class _FakeWeb:
        async def complete(self, target, profile, req):
            called.append((target.backend, target.model))
            return BrainResult(text="hi back", data=None, backend=Backend.WEB_BRIDGE, model=target.model, tokens_in=1, tokens_out=2, cost_usd=Decimal("0"), latency_ms=5)

    class _FakeOllama:
        async def complete(self, target, profile, req):
            called.append((target.backend, target.model))
            return BrainResult(text="ollama hi", data=None, backend=Backend.OLLAMA, model=target.model, tokens_in=1, tokens_out=2, cost_usd=Decimal("0"), latency_ms=5)

    svc.router._backends[Backend.WEB_BRIDGE] = lambda target: _FakeWeb()
    svc.router._backends[Backend.OLLAMA] = lambda target: _FakeOllama()

    req = BrainRequest(agent_id="director", prompt="Hi")
    res_web = await _dispatch_brain_target("gemini", req, svc)
    res_ol = await _dispatch_brain_target("ollama", req, svc)
    assert res_web.text == "hi back"
    assert res_ol.text == "ollama hi"
    assert called == [(Backend.WEB_BRIDGE, "gemini"), (Backend.OLLAMA, "qwen3.5:9b")]


def test_explicit_subscription_never_fails_over_to_chatgpt(tmp_path: Path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from engine.database.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'failover.db'}")
    Base.metadata.create_all(engine)
    ensure_memory_tables(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as db:
        th = create_thread(db, project_id="default", title="Sub Test", active_provider="chatgpt", auto_failover=True)
        orch = ChatOrchestrator()
        assert orch._candidate_chain(db, th, "antigravity", None) == ["antigravity"]
        assert orch._candidate_chain(db, th, "opencode", None) == ["opencode"]
        assert orch._candidate_chain(db, th, "freellmapi", None) == ["freellmapi"]
        # Web portals still participate in fallback chain when requested
        web_chain = orch._candidate_chain(db, th, "gemini", None)
        assert web_chain[0] == "gemini" and "chatgpt" in web_chain


def test_cancel_scope_kills_subprocess_immediately(tmp_path: Path):
    import sys
    import threading
    import time
    from engine.studio_team.process_cancel import (
        ProcessCancelledError,
        cancel_scope_processes,
        enter_cancel_scope,
        exit_cancel_scope,
        run_cancellable_subprocess,
    )

    def _trigger():
        time.sleep(0.25)
        cancel_scope_processes("scope_kill_test")

    t0 = time.monotonic()
    tok = enter_cancel_scope("scope_kill_test")
    threading.Thread(target=_trigger, daemon=True).start()
    try:
        with pytest.raises(ProcessCancelledError):
            run_cancellable_subprocess([sys.executable, "-c", "import time; time.sleep(15)"], timeout=20, cwd=str(tmp_path))
    finally:
        exit_cancel_scope(tok, "scope_kill_test")
    assert time.monotonic() - t0 < 2.5


@pytest.mark.asyncio
async def test_opencode_api_key_write_only_and_env_injection(tmp_path: Path, monkeypatch):
    from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF

    services = team_router.build_services(tmp_path / "cfg_oc_key")
    monkeypatch.setattr(team_router, "get_services", lambda: services)
    app = FastAPI()
    app.include_router(ai_router.router)
    client = TestClient(app)

    res_set = client.put(
        "/api/ai-studio/settings",
        json={"opencode_enabled": True, "opencode_key": "oc-zen-secret-9876"},
    )
    assert res_set.status_code == 200
    assert res_set.json()["opencode_has_key"] is True
    assert "oc-zen-secret-9876" not in res_set.text
    assert services.secrets.get(OPENCODE_SECRET_REF) == "oc-zen-secret-9876"

    res_stat = client.get("/api/ai-studio/opencode/status?include_models=false")
    assert res_stat.status_code == 200
    assert res_stat.json()["opencode_has_key"] is True
    assert "oc-zen-secret-9876" not in res_stat.text

    seen = {}

    def _runner(args, timeout, cwd, env=None):
        seen["env"] = dict(env or {})
        return (0, '{"type":"text","part":{"text":"Zen OK"}}', "")

    backend = OpenCodeBackend(services.settings, runner=_runner, secrets=services.secrets)
    target = BrainTarget(backend=Backend.OPENCODE, model="opencode/big-pickle")
    prof = BrainProfile(agent_id="a", tier=Tier.T2, targets=[target], allow_cloud=True)
    res = await backend.complete(target, prof, BrainRequest(agent_id="a", prompt="Hi"))
    assert res.text == "Zen OK"
    assert seen["env"].get("OPENCODE_API_KEY") == "oc-zen-secret-9876"

    res_clr = client.put("/api/ai-studio/settings", json={"clear_opencode_key": True})
    assert res_clr.status_code == 200
    assert res_clr.json()["opencode_has_key"] is False
    assert services.secrets.get(OPENCODE_SECRET_REF) is None


@pytest.mark.asyncio
async def test_sdk_target_uses_agy_subscription_when_gemini_key_absent(tmp_path: Path):
    from engine.memory.orchestrator import _dispatch_brain_target
    from engine.studio_team.schemas import BrainError

    svc = team_router.build_services(tmp_path / "cfg_sdk_sub")
    req = BrainRequest(agent_id="director", prompt="Hi")

    # Neither Gemini key nor agy subscription enabled -> clear actionable error
    with pytest.raises(BrainError, match="Antigravity SDK requires either a Gemini API key or an enabled Antigravity Subscription"):
        await _dispatch_brain_target("sdk", req, svc)

    # Enable signed-in Antigravity Subscription -> sdk target cleanly dispatches via Backend.AGY without any API key
    svc.settings.set_agy_enabled(True)
    svc.settings.set_agy_model("gemini-4-hydrogen-high")
    called = []

    class _FakeAgy:
        async def complete(self, target, profile, req_in):
            called.append((target.backend, target.model))
            return BrainResult(text="Sub OK", data=None, backend=Backend.AGY, model=target.model, tokens_in=1, tokens_out=2, cost_usd=Decimal("0"), latency_ms=5)

    svc.router._backends[Backend.AGY] = _FakeAgy()
    res = await _dispatch_brain_target("sdk", req, svc)
    assert res.text == "Sub OK"
    assert called == [(Backend.AGY, "gemini-4-hydrogen-high")]


@pytest.mark.asyncio
async def test_agy_backend_retries_on_denied_actions_empty_response(tmp_path: Path):
    import json as _json
    from engine.studio_team.backends.agy import AgyBackend

    ts = TeamSettings(tmp_path / "agy_retry_settings.json")
    ts.set_agy_enabled(True)
    calls = []

    def _runner(args, timeout, cwd):
        calls.append(list(args))
        if len(calls) == 1:
            return (0, _json.dumps({"status": "SUCCESS", "response": "", "denied_actions": [{"action": "command", "display_name": "Bash"}]}), "")
        return (0, _json.dumps({"status": "SUCCESS", "response": "Direct answer OK"}), "")

    backend = AgyBackend(ts, runner=_runner)
    tgt = BrainTarget(backend=Backend.AGY, model="gemini-4-hydrogen-high")
    prof = BrainProfile(agent_id="director", tier=Tier.T3, targets=[tgt], allow_cloud=True)
    res = await backend.complete(tgt, prof, BrainRequest(agent_id="director", prompt="hi"))
    assert res.text == "Direct answer OK"
    assert len(calls) == 2
    assert "--disable-slash-commands" in calls[1]


@pytest.mark.asyncio
async def test_openrouter_refresh_models_and_opencode_go_preset(tmp_path: Path, monkeypatch):
    from engine.memory.orchestrator import _CURRENT_MODEL_ID, _dispatch_brain_target
    from engine.studio_team import auto_config

    services = team_router.build_services(tmp_path / "cfg_or_go")
    monkeypatch.setattr(team_router, "get_services", lambda: services)
    app = FastAPI()
    app.include_router(ai_router.router)
    client = TestClient(app)

    async def _fake_fetch(endpoint: str, api_key=None, *, filter_mode="all", limit=200):
        return {
            "ok": True,
            "models": ["openrouter/auto", "google/gemini-4-hydrogen", "google/gemma-4-31b-it:free"],
            "total": 475,
            "error": None,
        }

    monkeypatch.setattr(auto_config, "fetch_gateway_models", _fake_fetch)
    res_put = client.put(
        "/api/ai-studio/settings",
        json={"unified_preset": "openrouter_free", "unified_key": "sk-or-test-key-1234", "opencode_key": "oc-go-key-9999"},
    )
    assert res_put.status_code == 200
    body = res_put.json()
    assert "sk-or-test-key-1234" not in res_put.text
    or_entry = next(p for p in body["providers"] if p["provider_id"] == "openrouter")
    assert "google/gemini-4-hydrogen" in or_entry["models"]
    go_entry = next(p for p in body["providers"] if p["provider_id"] == "opencode_go")
    assert "gemini-4-argon" in go_entry["models"]

    res_ref = client.post("/api/ai-studio/providers/openrouter/refresh-models", json={"save": True})
    assert res_ref.status_code == 200
    assert res_ref.json()["total"] == 475

    # Verify model override flows cleanly through _CURRENT_MODEL_ID
    tok = _CURRENT_MODEL_ID.set("google/gemini-4-hydrogen")
    try:
        from engine.studio_team.backends.openai_compat import OpenAICompatBackend

        captured = {}

        async def _fake_complete(self, target, profile, req_in):
            captured["model"] = target.model
            captured["provider_id"] = target.provider_id
            return BrainResult(text="Gemini OK", data=None, backend=Backend.GATEWAY, model=target.model, tokens_in=1, tokens_out=2, cost_usd=Decimal("0"), latency_ms=5)

        monkeypatch.setattr(OpenAICompatBackend, "complete", _fake_complete)
        out = await _dispatch_brain_target("openrouter", BrainRequest(agent_id="director", prompt="hi"), services)
        assert out.text == "Gemini OK"
        assert captured == {"model": "google/gemini-4-hydrogen", "provider_id": "openrouter"}
    finally:
        _CURRENT_MODEL_ID.reset(tok)


def test_smart_router_task_complexity_and_per_agent_overrides(tmp_path: Path, monkeypatch):
    from engine.studio_team.smart_router import classify_task_complexity, resolve_smart_route
    from engine.studio_team.stores import ProviderEntry

    services = team_router.build_services(tmp_path / "cfg_smart")
    services.settings.set_agy_enabled(True)
    services.settings.set_opencode_enabled(True)
    services.providers.put(
        ProviderEntry(
            provider_id="openrouter",
            kind="openrouter",
            endpoint="https://openrouter.ai/api/v1",
            models=["openrouter/free", "google/gemini-4-hydrogen"],
        ),
        api_key="sk-or-smart-test",
    )
    services.providers.put(
        ProviderEntry(
            provider_id="freellmapi",
            kind="openai_compatible",
            endpoint="http://127.0.0.1:3001/v1",
            models=["auto", "gemini-2.5-flash"],
            local=True,
        ),
        api_key="free-local",
    )

    # 1. Simple Q&A routes away from premium frontier tokens
    t_qa, _ = classify_task_complexity("What is Godot 4.7?")
    assert t_qa == "quick_qa"
    dec_qa = resolve_smart_route(svc=services, requested_provider="auto", requested_model=None, prompt="What is Godot 4.7?")
    assert dec_qa.provider_id in ("freellmapi", "openrouter", "opencode")
    assert dec_qa.tier == "quick_qa"

    # 2. Hard architecture routes to frontier model
    t_hard, _ = classify_task_complexity("Design a multi-agent state machine architecture and debug race condition", agent_role="godot_architect")
    assert t_hard == "frontier_hard"
    dec_hard = resolve_smart_route(
        svc=services,
        requested_provider="auto",
        requested_model=None,
        prompt="Design a multi-agent state machine architecture",
        agent_role="godot_architect",
        crew_mode=True,
    )
    assert dec_hard.provider_id == "antigravity"
    assert dec_hard.tier == "frontier_hard"

    # 3. QA verifier role routes to token-saving routine_work tier
    dec_qa_role = resolve_smart_route(
        svc=services,
        requested_provider="antigravity",
        requested_model=None,
        prompt="Check files in workspace and sign off.",
        agent_role="qa_verifier",
        crew_mode=True,
    )
    assert dec_qa_role.tier == "routine_work"

    # 4. Explicit per-agent override via API persists and wins over auto routing
    monkeypatch.setattr(team_router, "get_services", lambda: services)
    app = FastAPI()
    app.include_router(ai_router.router)
    client = TestClient(app)
    res_put = client.put(
        "/api/ai-studio/settings",
        json={
            "smart_routing_enabled": True,
            "agent_routes": {
                "godot_architect": {"strategy": "fixed", "provider_id": "openrouter", "model": "google/gemini-4-hydrogen"},
            },
        },
    )
    assert res_put.status_code == 200
    assert res_put.json()["agent_routes"]["godot_architect"]["model"] == "google/gemini-4-hydrogen"
    assert any(a["id"] == "godot_architect" for a in res_put.json()["crew_agents"])

    dec_fixed = resolve_smart_route(
        svc=services,
        requested_provider="auto",
        requested_model=None,
        prompt="Design architecture",
        agent_role="godot_architect",
        crew_mode=True,
    )
    assert dec_fixed.provider_id == "openrouter"
    assert dec_fixed.model == "google/gemini-4-hydrogen"
    assert dec_fixed.tier == "fixed"


def test_opencode_inspect_excludes_freellmapi_and_defaults_to_opencode_go(tmp_path: Path, monkeypatch):
    from engine.studio_team.backends import opencode as oc_mod

    def _fake_runner(args, timeout, cwd):
        return (0, "freellmapi/auto\nopencode-go/gemini-4-argon\nopencode/big-pickle\n", "")

    monkeypatch.setattr(oc_mod, "_resolve_opencode_binary", lambda binary="opencode": "opencode")
    monkeypatch.setattr(oc_mod, "_default_runner", _fake_runner)
    info = oc_mod.inspect_opencode_cli(include_models=True)
    ids = [m["id"] for m in info["models"]]
    assert ids[0] == "opencode-go/gemini-4-argon"
    assert all(not mid.startswith("freellmapi/") for mid in ids)
