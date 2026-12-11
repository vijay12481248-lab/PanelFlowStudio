"""Tests for 12-agent company hierarchy, Junior->Senior->Manager->CEO live consults, research, and overnight workflow."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.api.routers import game_studio as gs_router
from engine.api.routers import team as team_router
from engine.game_studio import crew as crew_mod
from engine.game_studio.crew import (
    CREW_ID,
    GAME_OVERNIGHT_2D,
    GAME_STUDIO_AGENTS,
    register_game_studio_crew,
)
from engine.game_studio.hierarchy import (
    ORG_CHART,
    consult_colleague,
    escalation_chain,
    list_workorder_comms,
    research_game_inspiration,
)
from engine.game_studio.tools import build_game_studio_registry
from engine.game_studio.workspace import bootstrap_game_project
from engine.studio_team.agents import validate_registry
from engine.studio_team.bus import MessageBus
from engine.studio_team.schemas import Backend, BrainResult
from engine.studio_team.workorders import StageContext, WorkOrderStore, get_template


def test_org_chart_hierarchy_and_overnight_template():
    register_game_studio_crew()
    assert escalation_chain("godot_gameplay_dev") == ["godot_architect", "producer_pm", "game_director"]
    assert escalation_chain("narrative_writer") == ["level_designer", "producer_pm", "game_director"]
    assert escalation_chain("game_director") == []
    assert ORG_CHART["game_director"]["level"] == 4

    tpl = get_template("game_overnight_2d")
    assert tpl.stages[0].key == "s0_research"
    assert tpl.stages[-2].key == "s4_morning_report"
    assert tpl.stages[-1].key == "s4_release_signoff"

    reg = build_game_studio_registry(MessageBus())
    validate_registry(
        reg,
        GAME_STUDIO_AGENTS,
        expected_roles=tuple(GAME_STUDIO_AGENTS.keys()),
        max_prompt_chars=2000,
    )
    assert "consult_agent" in reg.names()
    assert "research_reference" in reg.names()


@pytest.mark.asyncio
async def test_live_company_consultation_chain_junior_to_senior_to_ceo(tmp_path: Path):
    register_game_studio_crew()
    proj = bootstrap_game_project(title="Island Hopper", target_dir=tmp_path / "island_proj")
    bus = MessageBus()
    reg = build_game_studio_registry(bus)

    # Mock BrainRouter: Senior Architect escalates to CEO (game_director), CEO answers clearly!
    class _HierarchyRouter:
        async def complete(self, req, escalate_reason=None):
            if req.agent_id == "godot_architect":
                if "OBSERVATION:" not in req.prompt:
                    payload = {
                        "action": "tool",
                        "name": "consult_agent",
                        "args": {"to_role": "game_director", "question": "Approve stamina bar twist?"},
                    }
                else:
                    payload = {
                        "action": "final",
                        "result": "CEO approved hunger/vitality meter with fruit pickups. Use ToolkitPlayer2D.",
                    }
            elif req.agent_id == "game_director":
                payload = {"action": "final", "result": "Approved: original Ember Vitality meter, zero copied names."}
            else:
                payload = {"action": "final", "result": "OK"}
            return BrainResult(
                text=json.dumps(payload),
                data=payload,
                backend=Backend.OLLAMA,
                model="qwen3.5:9b",
                tokens_in=20,
                tokens_out=20,
                cost_usd=0,
                latency_ms=10,
            )

    reply = await consult_colleague(
        sender_role="godot_gameplay_dev",
        to_role="godot_architect",
        question="Should player stamina decay continuously or only on sprint?",
        channel_id=proj["id"],
        work_order_id="wo-chain-1",
        stage_key="s2_gameplay",
        bus=bus,
        router=_HierarchyRouter(),
        registry=reg,
        agents=GAME_STUDIO_AGENTS,
    )
    assert reply["answered"] is True
    assert "CEO approved" in reply["reply"]

    comms = list_workorder_comms(proj["id"], work_order_id="wo-chain-1")
    pairs = [(m["sender"], m["recipient"], m["kind"]) for m in comms]
    assert ("godot_gameplay_dev", "godot_architect", "question") in pairs
    assert ("godot_architect", "game_director", "question") in pairs
    assert ("game_director", "godot_architect", "result") in pairs
    assert ("godot_architect", "godot_gameplay_dev", "result") in pairs


@pytest.mark.asyncio
async def test_research_inspiration_overnight_qa_rework_and_morning_report(tmp_path: Path, monkeypatch):
    register_game_studio_crew()
    proj = bootstrap_game_project(
        title="Coral Quest",
        target_dir=tmp_path / "coral_quest",
        seed_brief="Classic island platformer inspiration (non-copying) with stamina fruit pickups",
    )

    # 1. Research saves docs/RESEARCH_NOTES.md cleanly
    res = await research_game_inspiration(
        "Adventure Island mechanics inspiration",
        project_root=Path(proj["root_dir"]),
        save_rel_path="docs/RESEARCH_NOTES.md",
        fetcher=lambda q: [{"title": "Island Platformer Loop", "snippet": "Constant forward momentum + vitality pickups + mystery eggs."}],
    )
    assert res["web_used"] is True
    assert (Path(proj["root_dir"]) / "docs" / "RESEARCH_NOTES.md").is_file()

    # 2. Overnight QA Gate automatically triggers rework once parse fails, fixes, and re-verifies cleanly!
    calls = {"parse": 0}

    class _MockRunner:
        def warm_and_parse(self, _root):
            calls["parse"] += 1
            if calls["parse"] == 1:
                return {"ok": False, "returncode": 1, "duration_ms": 10, "stdout": "", "stderr": "Parse error in player.gd:5"}
            return {"ok": True, "returncode": 0, "duration_ms": 10, "stdout": "OK", "stderr": ""}

        def run_gut_tests(self, _root):
            return {"ok": True, "returncode": 0, "duration_ms": 10, "stdout": "All passed", "stderr": ""}

        def run_validate_toolkit(self, _root):
            return {"ok": True, "returncode": 0, "duration_ms": 10, "stdout": "Valid", "stderr": ""}

    class _StubRouter:
        async def complete(self, req, escalate_reason=None):
            data = {"action": "final", "result": f"{req.agent_id} finished"}
            return BrainResult(text="{}", data=data, backend=Backend.OLLAMA, model="qwen3.5:9b", tokens_in=5, tokens_out=5, cost_usd=0, latency_ms=5)

    services = team_router.build_services(tmp_path / "cfg")
    monkeypatch.setattr(team_router, "get_services", lambda: services)
    monkeypatch.setattr(crew_mod, "GodotHeadlessRunner", lambda: _MockRunner())
    monkeypatch.setattr(crew_mod, "_effective_router", lambda prefer_frontier=True: _StubRouter())

    ctx = StageContext(
        work_order_id="wo-ov-1",
        channel_id=proj["id"],
        stage_key="s2_qa_gate",
        role="qa_verifier",
        params={"overnight": True},
        upstream={},
        brief_id="wo-ov-1",
        rights_gated=False,
    )
    qa_out = await crew_mod._run_qa_gate(ctx)
    assert calls["parse"] == 2
    assert len(qa_out["rework_history"]) == 1
    assert qa_out["rework_history"][0]["resolved"] is True

    # 3. Morning Report creates docs/MORNING_REPORT.md
    report_out = await crew_mod._run_morning_report_stage(
        StageContext(
            work_order_id="wo-ov-1",
            channel_id=proj["id"],
            stage_key="s4_morning_report",
            role="producer_pm",
            params={"overnight": True},
            upstream={"s2_qa_gate": qa_out},
            brief_id="wo-ov-1",
            rights_gated=False,
        )
    )
    assert (Path(proj["root_dir"]) / "docs" / "MORNING_REPORT.md").is_file()
    assert "Coral Quest" in report_out["morning_report"]["summary_md"]


def test_overnight_launch_and_comms_api_routes(tmp_path: Path, monkeypatch):
    services = team_router.build_services(tmp_path / "cfg_api")
    monkeypatch.setattr(team_router, "get_services", lambda: services)

    from engine.jobs import manager as jm_mod

    monkeypatch.setattr(jm_mod.job_manager, "enqueue", lambda *a, **k: "job-ov-99", raising=False)
    # Stub enqueue_work_order so test never spawns real background daemon
    monkeypatch.setattr(
        "engine.studio_team.workorders.enqueue_work_order",
        lambda plan, project_id, job_manager: ("wo-ov-99", "job-ov-99"),
    )

    app = create_app(allow_insecure=True)
    client = TestClient(app)

    r_launch = client.post(
        "/api/game-studio/launch-overnight",
        json={
            "brief": "Research classic island platformers without copying and build an original volcanic island game.",
            "target_dir": str(tmp_path / "volcanic_isle"),
            "genre": "platformer",
        },
    )
    assert r_launch.status_code == 200
    data = r_launch.json()
    assert data["template"] == "game_overnight_2d"
    assert data["overnight"] is True
    assert "game_director" in data["org_chart"]

    pid = data["project"]["id"]
    comms_r = client.get(f"/api/game-studio/projects/{pid}/comms")
    assert comms_r.status_code == 200
    assert "org_chart" in comms_r.json()

    mr_r = client.get(f"/api/game-studio/projects/{pid}/morning-report")
    assert mr_r.status_code == 200
    assert mr_r.json()["project_id"] == pid

    assert "ucLaunchOvernightCrew" in client.get("/chronoflow/static/unified_chat.js").text
    assert "ucOvernightBtn" in client.get("/chronoflow/ui").text
