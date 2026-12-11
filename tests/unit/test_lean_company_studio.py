"""Tests for Lean Commercial 2D Game Studio: employee dossiers, zero-token scaffolder, craft audit, and token-economy runtime."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import game_studio as gs_router
from engine.game_studio.craft_audit import audit_game_craft
from engine.game_studio.crew import (
    CREW_ID,
    GAME_COMPANY_2D,
    GAME_STUDIO_AGENTS,
    register_game_studio_crew,
)
from engine.game_studio.employees import EMPLOYEE_DOSSIERS, extract_stage_contract
from engine.game_studio.scaffolder import prescaffold_stage
from engine.game_studio.tools import build_game_studio_registry
from engine.game_studio.workspace import bootstrap_game_project
from engine.studio_team.bus import MessageBus
from engine.studio_team.defaults import LeanCompanyProfileStore
from engine.studio_team.runtime import AgentRuntime
from engine.studio_team.schemas import Backend, BrainProfile, BrainResult, Tier
from engine.studio_team.workorders import get_template


def test_employee_dossiers_and_company_template():
    register_game_studio_crew()
    assert set(EMPLOYEE_DOSSIERS) == set(GAME_STUDIO_AGENTS)
    for role_id, dossier in EMPLOYEE_DOSSIERS.items():
        assert dossier.experience_years >= 7
        assert dossier.owned_deliverables
        assert dossier.max_tokens_per_turn <= 2000
        assert role_id == dossier.role_id

    tpl = get_template("game_company_2d")
    assert tpl.name == GAME_COMPANY_2D.name
    assert tpl.stages[0].key == "s0_research"
    assert tpl.stages[-1].key == "s4_release_signoff"


def test_zero_token_scaffolder_and_compact_contract(tmp_path: Path):
    ws = tmp_path / "lumina_hollow"
    ws.mkdir(parents=True)
    res1 = prescaffold_stage(ws, "s1_design_specs", {"title": "Lumina Hollow"})
    assert "data/physics_config.json" in res1["scaffolded"]
    res2 = prescaffold_stage(ws, "s1_art_specs", {"title": "Lumina Hollow"})
    assert "assets/shaders/hit_flash.gdshader" in res2["scaffolded"]
    res3 = prescaffold_stage(ws, "s1_audio_specs", {"title": "Lumina Hollow"})
    assert "data/audio_manifest.json" in res3["scaffolded"]

    # Deterministic re-run creates 0 duplicates
    assert prescaffold_stage(ws, "s1_design_specs")["count"] == 0

    contract = extract_stage_contract(ws, "s2_gameplay", "godot_gameplay_dev")
    assert "Role Contract:" in contract
    assert "physics(speed=" in contract
    assert len(contract) <= 900


def test_ori_hollow_knight_craft_audit_scoring(tmp_path: Path):
    ws = tmp_path / "craft_game"
    ws.mkdir(parents=True)
    prescaffold_stage(ws, "s1_design_specs")
    prescaffold_stage(ws, "s1_art_specs")
    prescaffold_stage(ws, "s1_audio_specs")
    prescaffold_stage(ws, "s1_narrative_specs")
    (ws / "docs" / "GDD.md").write_text("# Lumina\n3 pillars\n", encoding="utf-8")
    (ws / "export_presets.cfg").write_text("[preset.0]\nname=\"Windows\"\n", encoding="utf-8")
    (ws / "src" / "player.gd").write_text(
        "extends CharacterBody2D\nclass_name HeroPlayer\n"
        "func _physics_process(delta: float) -> void:\n\tmove_and_slide()\n"
        "func hit_stop() -> void:\n\tpass\n",
        encoding="utf-8",
    )
    (ws / "scenes").mkdir(parents=True, exist_ok=True)
    (ws / "scenes" / "level_01.tscn").write_text(
        '[gd_scene format=3]\n[node name="Root" type="Node2D"]\n'
        '[node name="Ground" type="TileMapLayer" parent="."]\n'
        '[node name="Bg" type="Parallax2D" parent="."]\n'
        '[node name="Cam" type="Camera2D" parent="."]\n',
        encoding="utf-8",
    )
    (ws / "assets" / "sprites" / "hero.png").write_bytes(b"PNG")
    (ws / "assets" / "audio" / "bgm_biome_01.ogg").write_bytes(b"OGG")

    good = audit_game_craft(ws)
    assert good["score_out_of_10"] >= 9.0
    assert good["passed_bar"] is True
    assert not good["gaps"]

    # Adding deprecated TileMap fails compliance bar immediately
    (ws / "scenes" / "legacy.tscn").write_text('[node name="Old" type="TileMap"]\n', encoding="utf-8")
    bad = audit_game_craft(ws)
    assert bad["passed_bar"] is False
    assert any("deprecated TileMap" in g["issue"] for g in bad["gaps"])


def test_lean_company_profile_store_routes_by_tier():
    register_game_studio_crew()

    class _FakeProfiles:
        def get(self, agent_id: str) -> BrainProfile:
            tier = Tier.T3 if agent_id in ("game_director", "godot_architect") else Tier.T1
            return BrainProfile(agent_id=agent_id, tier=tier, targets=[], escalation=[], allow_cloud=False)

    store = LeanCompanyProfileStore(_FakeProfiles(), brain_mode="lean_company")
    director_prof = store.get("game_director")
    qa_prof = store.get("qa_verifier")

    assert director_prof.targets[0].backend == Backend.WEB_BRIDGE
    assert director_prof.max_tokens <= 2048
    assert qa_prof.targets[0].backend == Backend.OLLAMA
    assert qa_prof.targets[1].backend == Backend.WEB_BRIDGE
    assert qa_prof.max_tokens == 1400


@pytest.mark.asyncio
async def test_token_economy_runtime_and_batch_write(tmp_path: Path):
    register_game_studio_crew()
    proj = bootstrap_game_project(
        title="Token Saver Island",
        target_dir=tmp_path / "proj",
        template_dir=tmp_path / "missing_tpl",
        init_git=False,
    )
    bus = MessageBus()
    reg = build_game_studio_registry(bus)

    full_cat = reg.catalog(GAME_STUDIO_AGENTS["level_designer"].tools)
    scoped_tools = ("game_read_file", "game_write_file", "game_batch_write", "consult_agent")
    slim_cat = reg.compact_catalog(scoped_tools)
    assert len(slim_cat) < len(full_cat) * 0.4

    seen_prompts: list[str] = []

    class _FakeRouter:
        def __init__(self):
            self.step = 0

        async def complete(self, req, **_kw):
            seen_prompts.append(req.system + "\n" + req.prompt)
            self.step += 1
            if self.step == 1:
                return BrainResult(
                    text="{}",
                    data={
                        "action": "tool",
                        "name": "game_batch_write",
                        "args": {
                            "files": [
                                {"rel_path": "docs/MECHANICS.md", "content": "# Mechanics\nCrisp jump.\n"},
                                {"rel_path": "levels/level_01.json", "content": json.dumps({"rooms": ["intro", "twist"]})},
                            ]
                        },
                    },
                    backend=Backend.OLLAMA,
                    model="qwen3.5:9b",
                    tokens_in=80,
                    tokens_out=40,
                    cost_usd=0,
                    latency_ms=5,
                )
            return BrainResult(
                text="{}",
                data={"action": "final", "result": "wrote both files"},
                backend=Backend.OLLAMA,
                model="qwen3.5:9b",
                tokens_in=60,
                tokens_out=20,
                cost_usd=0,
                latency_ms=5,
            )

    rt = AgentRuntime(_FakeRouter(), reg, agents=GAME_STUDIO_AGENTS, bus=bus)
    out = await rt.run(
        "level_designer",
        "Write mechanics and level 1.",
        channel_id=proj["id"],
        tools_override=scoped_tools,
        compact_tools=True,
        keep_full_steps=2,
    )
    assert out.status == "final"
    assert (Path(proj["root_dir"]) / "docs" / "MECHANICS.md").is_file()
    assert (Path(proj["root_dir"]) / "levels" / "level_01.json").is_file()
    # Out-of-scope tools never leaked into system prompt
    assert "mcp_list_servers" not in seen_prompts[0]


def test_autonomous_company_api_routes(tmp_path: Path, monkeypatch):
    register_game_studio_crew()
    proj = bootstrap_game_project(
        title="Echoes of Canopy",
        target_dir=tmp_path / "canopy",
        template_dir=tmp_path / "missing_tpl",
        init_git=False,
    )
    monkeypatch.setattr(
        gs_router,
        "launch_autonomous_game_project",
        lambda brief, **kw: {
            "project": proj,
            "work_order_id": "wo_auto_1",
            "job_id": "job_auto_1",
            "project_id": proj["id"],
            "template": "game_company_2d",
            "autonomous": True,
            "brain_mode": kw.get("brain_mode", "lean_company"),
            "lean_tokens": True,
        },
    )

    app = FastAPI()
    app.include_router(gs_router.router)
    client = TestClient(app)

    crew_res = client.get("/api/game-studio/crew")
    assert crew_res.status_code == 200
    assert "employee_dossiers" in crew_res.json()
    assert crew_res.json()["employee_dossiers"]["game_director"]["seniority"] == "L4_CEO"

    launch_res = client.post(
        "/api/game-studio/launch-autonomous",
        json={"brief": "Original 2D metroidvania inspired by luminous forest exploration", "brain_mode": "lean_company"},
    )
    assert launch_res.status_code == 200
    assert launch_res.json()["brain_mode"] == "lean_company"
    assert launch_res.json()["template"] == "game_company_2d"

    craft_res = client.post(f"/api/game-studio/projects/{proj['id']}/craft-audit")
    assert craft_res.status_code == 200
    assert "score_out_of_10" in craft_res.json()

    deliv_res = client.get(f"/api/game-studio/projects/{proj['id']}/delivery-report")
    assert deliv_res.status_code == 200
    assert deliv_res.json()["project_id"] == proj["id"]


def test_real_launch_game_work_order_creates_db_order(tmp_path: Path, monkeypatch):
    from engine.game_studio.crew import launch_game_work_order
    from engine.jobs import workflow as wf_mod
    from engine.studio_team.workorders import WorkOrderStore

    register_game_studio_crew()
    proj = bootstrap_game_project(
        title="Real Queue Path",
        target_dir=tmp_path / "real_q",
        template_dir=tmp_path / "missing_tpl",
        init_git=False,
    )
    seen = {}
    monkeypatch.setattr(
        wf_mod,
        "enqueue_project_operation",
        lambda project_id, job_type, op, **kw: seen.update({"pid": project_id, "job_type": job_type}) or "job-real-42",
    )
    res = launch_game_work_order(proj["id"], autonomous=True, brain_mode="lean_company", lean_tokens=True)
    assert res["job_id"] == "job-real-42"
    assert res["template"] == "game_company_2d"
    assert WorkOrderStore().get(res["work_order_id"])["template"] == "game_company_2d"
