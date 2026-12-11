"""Unit tests for AI Studio profiles (switching, custom profiles, crew binding) and Game Asset Review (accept/reject/diagnose)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from engine.api.routers import ai_studio as ai_router
from engine.api.routers import game_studio as gs_router
from engine.api.routers import team as team_router
from engine.database import session as db_session
from engine.game_studio.prompts import record_asset_lineage


def test_ai_studio_profiles_switch_create_update_and_delete():
    app = FastAPI()
    app.include_router(ai_router.router)
    client = TestClient(app)

    listed = client.get("/api/ai-studio/profiles")
    assert listed.status_code == 200
    data = listed.json()
    ids = [p["id"] for p in data["profiles"]]
    assert {"game_studio", "reels_shorts", "video_longform", "general_ai"} <= set(ids)
    assert data["active_profile_id"] == "game_studio"

    # Switch to Reels & Shorts profile
    act = client.post("/api/ai-studio/profiles/reels_shorts/activate")
    assert act.status_code == 200
    assert act.json()["active_profile_id"] == "reels_shorts"
    assert act.json()["profile"]["crew_id"] == "video_crew"
    assert act.json()["profile"]["chat_scope_id"] == "profile:reels_shorts"

    # Create a custom profile
    created = client.post(
        "/api/ai-studio/profiles",
        json={
            "name": "Pixel Roguelike Lab",
            "description": "Custom 2D roguelike studio",
            "crew_id": "game_studio",
            "default_provider": "gemini",
            "system_instructions": "Use 16-bit palette and procedural rooms.",
            "activate": True,
        },
    )
    assert created.status_code == 200
    custom_id = created.json()["profile"]["id"]
    assert created.json()["active_profile_id"] == custom_id
    assert created.json()["profile"]["chat_scope_id"] == f"profile:{custom_id}"

    # Update profile instructions
    upd = client.put(
        f"/api/ai-studio/profiles/{custom_id}",
        json={"system_instructions": "Always enforce #00FF00 chroma green and 16x16 tiles."},
    )
    assert upd.status_code == 200
    assert "#00FF00" in upd.json()["system_instructions"]

    # Built-in cannot be deleted
    assert client.delete("/api/ai-studio/profiles/game_studio").status_code == 422

    # Custom profile can be deleted
    assert client.delete(f"/api/ai-studio/profiles/{custom_id}").status_code == 200


def test_game_asset_accept_reject_diagnose_and_promote(tmp_path, monkeypatch):
    services = team_router.build_services(tmp_path / "config")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    app = FastAPI()
    app.include_router(team_router.router)
    app.include_router(gs_router.router)
    client = TestClient(app)

    proj_dir = tmp_path / "asset_review_game"
    proj = client.post(
        "/api/game-studio/projects",
        json={"title": "Review Quest", "target_dir": str(proj_dir)},
    ).json()

    # Create two staged PNG files: one bad (white background), one good (pure #00FF00 chroma green)
    staged_dir = proj_dir / ".panelflow" / "staged_assets" / "assets" / "sprites"
    staged_dir.mkdir(parents=True, exist_ok=True)
    bad_png = staged_dir / "hero_bad.png"
    good_png = staged_dir / "hero_good.png"
    Image.new("RGBA", (128, 128), (255, 255, 255, 255)).save(bad_png)
    Image.new("RGBA", (128, 128), (0, 255, 0, 255)).save(good_png)

    with db_session.SessionLocal() as db:
        bad_rec = record_asset_lineage(
            db,
            project_id=proj["id"],
            asset_path=".panelflow/staged_assets/assets/sprites/hero_bad.png",
            asset_kind="sprite",
            rendered_prompt="2D knight hero",
            model="zimage_turbo",
            seed=11,
            params={"target_path": "assets/sprites/hero.png"},
        )
        good_rec = record_asset_lineage(
            db,
            project_id=proj["id"],
            asset_path=".panelflow/staged_assets/assets/sprites/hero_good.png",
            asset_kind="sprite",
            rendered_prompt="2D knight hero on #00FF00 green",
            model="zimage_turbo",
            seed=22,
            params={"target_path": "assets/sprites/hero.png"},
        )

    # Preview asset file route works
    preview = client.get(f"/api/game-studio/projects/{proj['id']}/asset-file", params={"path": bad_rec["asset_path"]})
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"

    # Reject bad asset with diagnosis + improved prompt saved to Prompt Vault
    rej = client.post(
        f"/api/game-studio/assets/{bad_rec['id']}/decide",
        json={
            "decision": "reject",
            "reason": "White background and extra hand",
            "improved_prompt": "2D knight hero, two arms, isolated on solid #00FF00 chroma green background",
            "save_prompt_slug": "hero.fixed.v1",
            "run_diagnosis": True,
        },
    )
    assert rej.status_code == 200
    rej_data = rej.json()
    assert rej_data["asset"]["qa_status"] == "failed"
    assert rej_data["asset"]["approved_by_owner"] is False
    assert any("chroma green" in f.lower() for f in rej_data["diagnosis"]["findings"])
    assert rej_data["asset"]["params"]["saved_prompt_slug"] == "hero.fixed.v1"

    # Accept good asset -> promoted to final assets/sprites/hero.png inside Godot workspace
    acc = client.post(
        f"/api/game-studio/assets/{good_rec['id']}/decide",
        json={"decision": "accept", "reason": "Clean silhouette and green key"},
    )
    assert acc.status_code == 200
    acc_data = acc.json()
    assert acc_data["asset"]["qa_status"] == "passed"
    assert acc_data["asset"]["approved_by_owner"] is True
    assert acc_data["asset"]["asset_path"] == "assets/sprites/hero.png"
    assert (proj_dir / "assets" / "sprites" / "hero.png").is_file()


@pytest.mark.asyncio
async def test_active_agent_endpoint_and_orchestrator_turn_tagging():
    from fastapi.testclient import TestClient

    from engine.api.app import create_app
    from engine.database.session import SessionLocal, init_db
    from engine.game_studio.profiles import activate_studio_profile, clear_live_chat_agent, set_live_chat_agent
    from engine.memory.orchestrator import ChatOrchestrator, ProviderCallResult

    init_db()
    activate_studio_profile("game_studio")
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    # Default game_studio profile -> standby lead is Game Director
    r_idle = client.get("/api/ai-studio/active-agent")
    assert r_idle.status_code == 200
    idle_agent = r_idle.json()["active_agent"]
    assert idle_agent["role"] == "game_director"
    assert idle_agent["title"] == "Game Director"
    assert idle_agent["is_working"] is False

    # Live working agent slot surfaces immediately
    set_live_chat_agent("t-live", role="godot_gameplay_dev", title="Godot Gameplay & Combat Dev", crew_id="game_studio")
    try:
        r_live = client.get("/api/ai-studio/active-agent")
        assert r_live.status_code == 200
        live_agent = r_live.json()["active_agent"]
        assert live_agent["role"] == "godot_gameplay_dev"
        assert live_agent["is_working"] is True
    finally:
        clear_live_chat_agent("t-live")

    # ChatOrchestrator attaches agent_role & agent_title on dispatching, completed, and turn metadata
    events = []

    async def fake_dispatcher(provider_id, compiled_prompt, project_id, reset_session, timeout_seconds):
        return ProviderCallResult(success=True, provider_id=provider_id, text="Use CharacterBody2D _physics_process.", latency_ms=120)

    async def on_event(evt):
        events.append(evt)

    tid = client.post(
        "/api/chat/threads",
        json={"title": "Player Physics", "project_id": "profile:game_studio", "active_provider": "gemini"},
    ).json()["thread"]["id"]

    with SessionLocal() as db:
        res = await ChatOrchestrator(dispatcher=fake_dispatcher).send_message(
            db,
            thread_id=tid,
            user_message="Implement coyote time and jump buffer for player combat",
            provider_id="gemini",
            on_event=on_event,
        )

    assert res["success"] is True
    assert res["agent_role"] == "godot_gameplay_dev"
    assert res["agent_title"] == "Godot Gameplay & Combat Dev"
    dispatch_evt = next(e for e in events if e.get("event") == "dispatching")
    assert dispatch_evt["agent_title"] == "Godot Gameplay & Combat Dev"
    assert res["assistant_turn"]["metadata"]["agent_title"] == "Godot Gameplay & Combat Dev"

    # UI carries both header chip and chat model agent badge hooks
    assert "ucHeaderActiveAgent" in client.get("/chronoflow/ui").text
    assert "uc-agent-pill" in client.get("/chronoflow/static/unified_chat.js").text

