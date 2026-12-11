"""Phase 1 tests: multi-crew role registration, per-agent max_steps, and /api/team/crews + ?crew= profiles."""
from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import team
from engine.studio_team import defaults
from engine.studio_team.agents import AgentDef, get_agent, validate_registry
from engine.studio_team.bus import MessageBus
from engine.studio_team.runtime import AgentRuntime
from engine.studio_team.schemas import Backend, BrainProfile, BrainResult, BrainTarget, Tier
from engine.studio_team.tools import ToolRegistry, build_default_registry


class _FakeRouter:
    def __init__(self, max_calls: int = 12):
        self.calls = 0
        self.max_calls = max_calls

    async def complete(self, req, escalate_reason=None):
        self.calls += 1
        if self.calls < self.max_calls:
            payload = {"action": "tool", "name": "read_inbox", "args": {}}
        else:
            payload = {"action": "final", "result": "done"}
        return BrainResult(
            text="{}",
            data=payload,
            backend=Backend.OLLAMA,
            model="qwen3.5:9b",
            tokens_in=5,
            tokens_out=5,
            cost_usd=0,
            latency_ms=1,
        )


def test_agent_max_steps_overrides_default(monkeypatch):
    bus = MessageBus()
    reg = build_default_registry(bus, crew_id="video_crew")
    custom_agent = AgentDef(
        role="director",
        title="Director",
        job="direct",
        system_prompt="You are Director. You cannot approve.",
        tools=("read_inbox",),
        atlas_roles=("director",),
        atlas_guides=(),
        handoff_to=(),
        ask_when_stuck="producer",
        max_steps=14,
    )
    router = _FakeRouter(max_calls=11)
    rt = AgentRuntime(router, reg, agents={"director": custom_agent}, bus=bus, default_max_steps=3)
    res = asyncio.run(rt.run("director", "test steps"))
    assert res.status == "final"
    assert len(res.steps) == 11


def test_multi_crew_registration_and_team_api(tmp_path, monkeypatch):
    # Ensure registering an isolated test crew does not pollute video_crew ROLE_IDS
    monkeypatch.setitem(defaults._CREWS, "test_crew", ("lead_a", "dev_b"))
    monkeypatch.setitem(defaults._TIERS, "lead_a", Tier.T3)
    monkeypatch.setitem(defaults._TIERS, "dev_b", Tier.T2)

    assert len(defaults.ROLE_IDS) == 9
    assert defaults.crew_role_ids("test_crew") == ("lead_a", "dev_b")

    bus = MessageBus()
    reg = build_default_registry(bus, crew_id="test_crew")
    lead = AgentDef(
        role="lead_a",
        title="Lead A",
        job="lead",
        system_prompt="Lead A. You cannot approve.",
        tools=("atlas_ask", "send_message", "read_inbox"),
        atlas_roles=("lead_a",),
        atlas_guides=(),
        handoff_to=("dev_b",),
        ask_when_stuck=None,
        max_steps=20,
    )
    dev = AgentDef(
        role="dev_b",
        title="Dev B",
        job="build",
        system_prompt="Dev B. You cannot approve.",
        tools=("atlas_ask", "send_message", "read_inbox"),
        atlas_roles=("dev_b",),
        atlas_guides=(),
        handoff_to=("lead_a",),
        ask_when_stuck="lead_a",
        max_steps=25,
    )
    validate_registry(reg, {"lead_a": lead, "dev_b": dev}, expected_roles=("lead_a", "dev_b"))

    services = team.build_services(tmp_path / "config")
    monkeypatch.setattr(team, "get_services", lambda: services)
    app = FastAPI()
    app.include_router(team.router)
    client = TestClient(app)

    crews_resp = client.get("/api/team/crews")
    assert crews_resp.status_code == 200
    crews = {c["crew_id"]: c["roles"] for c in crews_resp.json()}
    assert "video_crew" in crews and len(crews["video_crew"]) == 9
    assert crews["test_crew"] == ["lead_a", "dev_b"]

    prof_default = client.get("/api/team/profiles").json()
    assert len(prof_default) == 9

    prof_custom = client.get("/api/team/profiles?crew=test_crew").json()
    assert [p["agent_id"] for p in prof_custom] == ["lead_a", "dev_b"]

    # SDK profile can be saved once allow_cloud=True
    put_sdk = client.put(
        "/api/team/profiles/lead_a",
        json=BrainProfile(
            agent_id="lead_a",
            tier=Tier.T3,
            targets=[BrainTarget(backend=Backend.SDK, model="gemini-2.5-pro")],
            allow_cloud=True,
        ).model_dump(mode="json"),
    )
    assert put_sdk.status_code == 200
    assert put_sdk.json()["targets"][0]["backend"] == "sdk"
