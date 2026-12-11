"""Phase 4 unit tests: Game Studio 12-role crew, 4-stage work order DAG, FastAPI routes, and gate cards."""
from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import game_studio as gs_router
from engine.api.routers import team as team_router
from engine.game_studio.crew import (
    CREW_ID,
    GAME_BUILD_2D,
    GAME_STUDIO_AGENTS,
    register_game_studio_crew,
)
from engine.game_studio.tools import build_game_studio_registry
from engine.studio_team.agents import validate_registry
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.bus import MessageBus
from engine.studio_team.defaults import ROLE_IDS, crew_role_ids
from engine.studio_team.schemas import Backend, BrainResult
from engine.studio_team.tools import FORBIDDEN_NAME_PARTS
from engine.studio_team.workorders import StageContext, WorkOrderStore, get_template, parameterise


def test_game_studio_crew_and_template_validate():
    register_game_studio_crew()
    # video_crew stays intact
    assert len(ROLE_IDS) == 9
    roles = crew_role_ids(CREW_ID)
    assert len(roles) == 12

    reg = build_game_studio_registry(MessageBus())
    validate_registry(
        reg,
        GAME_STUDIO_AGENTS,
        expected_roles=roles,
        max_prompt_chars=2000,
    )
    for agent in GAME_STUDIO_AGENTS.values():
        assert not any(p in t for t in agent.tools for p in FORBIDDEN_NAME_PARTS)

    tpl = get_template("game_build_2d")
    assert tpl.name == "game_build_2d"
    assert len(tpl.stages) == 24
    plan = parameterise("game_build_2d", channel_id="proj_1", length_s=60, style="cel_anime", budget_usd=5.0)
    assert [s["key"] for s in plan["stages"]][0] == "s1_market"
    assert [s["key"] for s in plan["stages"]][-1] == "s4_release_signoff"


def test_game_studio_api_endpoints_and_stage_execution(tmp_path, monkeypatch):
    services = team_router.build_services(tmp_path / "config")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    app = FastAPI()
    app.include_router(team_router.router)
    app.include_router(gs_router.router)
    client = TestClient(app)

    crew = client.get("/api/game-studio/crew")
    assert crew.status_code == 200
    assert len(crew.json()["roles"]) == 12

    proj_dir = tmp_path / "my_godot_game"
    created = client.post(
        "/api/game-studio/projects",
        json={
            "title": "Ember Vale",
            "target_dir": str(proj_dir),
            "genre": "platformer",
            "theme": "ember ruins",
            "style_preset": "cel_anime",
            "seed_brief": "Tight 2D action platformer with 1 boss",
        },
    )
    assert created.status_code == 200
    proj = created.json()
    assert proj["slug"] == "ember-vale"

    # Prompt Vault routes
    prompts = client.get("/api/game-studio/prompts?q=sprite")
    assert prompts.status_code == 200 and len(prompts.json()["templates"]) >= 1

    saved = client.post(
        "/api/game-studio/prompts",
        json={
            "slug": "ember.hero",
            "title": "Ember Hero",
            "category": "sprite",
            "prompt_text": "2D {{hero}} hero in ember cloak",
            "approved": False,
            "activate": False,
        },
    )
    assert saved.status_code == 200
    assert saved.json()["version_count"] == 1

    approved = client.post("/api/game-studio/prompts/ember.hero/approve", json={"version": 1, "activate": True})
    assert approved.status_code == 200 and approved.json()["active"]["approved"] is True

    rendered = client.post("/api/game-studio/prompts/ember.hero/render", json={"variables": {"hero": "Kael"}})
    assert rendered.status_code == 200 and "Kael" in rendered.json()["rendered_prompt"]

    # Detail route
    detail = client.get(f"/api/game-studio/projects/{proj['id']}")
    assert detail.status_code == 200
    assert "project.godot" in detail.json()["files"]

    # Simulate _run_owner_gate_card creating an Inbox approval card with fake router
    class _StubRouter:
        async def complete(self, req, escalate_reason=None):
            return BrainResult(
                text="{}",
                data={"action": "final", "result": "Vertical slice passed 9/10"},
                backend=Backend.OLLAMA,
                model="qwen3.5:9b",
                tokens_in=10,
                tokens_out=10,
                cost_usd=0,
                latency_ms=1,
            )

    monkeypatch.setattr("engine.game_studio.crew._effective_router", lambda prefer_frontier: _StubRouter())
    from engine.game_studio.crew import _run_owner_gate_card

    wo_store = WorkOrderStore()
    wo_id = wo_store.create(parameterise("game_build_2d", channel_id=proj["id"], length_s=60, style="cel_anime", budget_usd=5.0))
    gate_out = asyncio.run(
        _run_owner_gate_card(
            StageContext(
                work_order_id=wo_id,
                channel_id=proj["id"],
                stage_key="s2_director_gate",
                role="game_director",
                params={},
                upstream={},
                settings={"prefer_frontier": False},
            )
        )
    )
    card = ApprovalStore().get(gate_out["approval_card_id"])
    assert card["kind"] == "vertical_slice_gate"
    assert card["state"] == "pending"
