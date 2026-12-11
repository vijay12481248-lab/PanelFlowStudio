"""Tests for Antigravity subscription (`agy`) integration in AI Studio Settings, ChatOrchestrator, and Game Studio."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import ai_studio as ai_router
from engine.api.routers import team as team_router
from engine.memory.orchestrator import ChatOrchestrator, default_provider_dispatcher
from engine.memory.store import create_thread, ensure_memory_tables
from engine.studio_team.backends.agy import inspect_agy_cli
from engine.studio_team.defaults import LeanCompanyProfileStore
from engine.studio_team.schemas import Backend, BrainProfile, BrainResult, Tier


def test_ai_studio_settings_antigravity_and_sdk_routes(tmp_path: Path, monkeypatch):
    services = team_router.build_services(tmp_path / "cfg")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    app = FastAPI()
    app.include_router(ai_router.router)
    client = TestClient(app)

    r_get = client.get("/api/ai-studio/settings")
    assert r_get.status_code == 200
    assert r_get.json()["agy_enabled"] is False
    assert r_get.json()["agy_model"] == "gemini-4-hydrogen-high"

    r_put = client.put(
        "/api/ai-studio/settings",
        json={
            "agy_enabled": True,
            "agy_model": "gemini-4-hydrogen-xhigh",
            "agy_effort": "high",
            "default_brain_mode": "antigravity",
            "sdk_key": "AIzaFakeSecretKeyForDpapiTest",
        },
    )
    assert r_put.status_code == 200
    body = r_put.json()
    assert body["agy_enabled"] is True
    assert body["agy_model"] == "gemini-4-hydrogen-xhigh"
    assert body["agy_effort"] == "high"
    assert body["default_brain_mode"] == "antigravity"
    assert body["sdk_has_key"] is True
    assert "AIzaFakeSecretKeyForDpapiTest" not in r_put.text

    r_clr = client.put("/api/ai-studio/settings", json={"clear_sdk_key": True})
    assert r_clr.status_code == 200
    assert r_clr.json()["sdk_has_key"] is False

    r_st = client.get("/api/ai-studio/antigravity/status?include_models=false&include_usage=false")
    assert r_st.status_code == 200
    assert r_st.json()["agy_enabled"] is True
    assert "models" in r_st.json()


def test_lean_company_profile_store_antigravity_mode():
    from engine.game_studio.crew import register_game_studio_crew

    register_game_studio_crew()

    class _FakeProfiles:
        def get(self, agent_id: str) -> BrainProfile:
            return BrainProfile(agent_id=agent_id, tier=Tier.T2, targets=[], escalation=[], allow_cloud=False)

    store = LeanCompanyProfileStore(_FakeProfiles(), brain_mode="antigravity", agy_model="gemini-4-hydrogen-xhigh", agy_effort="high")
    prof = store.get("godot_architect")
    assert prof.allow_cloud is True
    assert prof.targets[0].backend == Backend.AGY
    assert prof.targets[0].model == "gemini-4-hydrogen-xhigh"
    assert prof.targets[0].effort == "high"


@pytest.mark.asyncio
async def test_orchestrator_dispatches_antigravity_chat_and_agent_mode(tmp_path: Path, monkeypatch):
    services = team_router.build_services(tmp_path / "cfg_orch")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    # Disabled by default -> clear helpful message pointing to Settings
    off_res = await default_provider_dispatcher("antigravity", "Hello", "default")
    assert off_res.success is False
    assert "Settings" in (off_res.error or "")

    # Enable subscription and stub AgyBackend.complete
    services.settings.set_agy_enabled(True)
    services.settings.set_agy_model("gemini-4-hydrogen-high")

    calls = []

    class _MockAgy:
        async def complete(self, target, profile, req):
            calls.append((target.backend, target.model, req.prompt))
            if req.output_schema is not None:
                return BrainResult(
                    text='{"action":"final","result":"Antigravity agent completed workspace check"}',
                    data={"action": "final", "result": "Antigravity agent completed workspace check"},
                    backend=Backend.AGY,
                    model=target.model,
                    tokens_in=20,
                    tokens_out=15,
                    cost_usd=0,
                    latency_ms=12,
                )
            return BrainResult(
                text="Antigravity subscription reply",
                data=None,
                backend=Backend.AGY,
                model=target.model,
                tokens_in=15,
                tokens_out=10,
                cost_usd=0,
                latency_ms=10,
            )

    services.router._backends[Backend.AGY] = _MockAgy()

    chat_res = await default_provider_dispatcher("antigravity", "Explain pixel-art lighting", "default")
    assert chat_res.success is True
    assert chat_res.model_label == "agy:gemini-4-hydrogen-high"
    assert chat_res.text == "Antigravity subscription reply"

    from engine.database import session as db_session

    ensure_memory_tables(db_session.engine)
    with db_session.SessionLocal() as db:
        th = create_thread(db, title="Agy Agent Test", project_id="default", active_provider="antigravity")
        orch = ChatOrchestrator()
        out = await orch.send_message(
            db,
            thread_id=th["id"],
            user_message="Check workspace files",
            provider_id="antigravity",
            agent_mode=True,
            workspace_dir=str(tmp_path / "ws"),
        )
        assert out["success"] is True
        assert out["provider_used"] == "antigravity"
        assert "Antigravity agent completed" in out["assistant_turn"]["content"]


def test_ui_and_cli_inspector_surfaces():
    info = inspect_agy_cli(include_models=False, include_usage=False)
    assert "installed" in info and len(info["models"]) >= 4

    html = Path("engine/chronoflow/static/index.html").read_text(encoding="utf-8", errors="ignore")
    js = Path("engine/chronoflow/static/unified_chat.js").read_text(encoding="utf-8", errors="ignore")
    assert "ucSettingsBtn" in html and "ucSettingsModal" in html and "ucSetAgyEnabled" in html
    assert "ucOpenSettingsModal" in js and "ucSaveSettings" in js and '"antigravity"' in js
