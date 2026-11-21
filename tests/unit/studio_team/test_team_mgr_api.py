"""Plan G task 3: the manager HTTP API."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from engine.api.routers import team, team_manager
from engine.database import session as db_session
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.db import ensure_tables
from engine.studio_team.manager.channels import ChannelStore
from engine.studio_team.tools import AGENT_HEADER

KEY = "sk-MANAGER-LEAK-CANARY-4242"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    ensure_collab_tables()
    ensure_tables()
    with db_session.engine.begin() as conn:
        for table in ("studio_work_orders", "studio_stages", "studio_messages", "studio_approvals", "studio_ledger"):
            conn.execute(text(f"DELETE FROM {table}"))
    services = team.build_services(tmp_path / "config")
    monkeypatch.setattr(team, "get_services", lambda: services)
    chans = ChannelStore(tmp_path / "ch.json", lambda: [{"id": "c1", "name": "One", "connected": False, "configured": False}])
    monkeypatch.setattr(team_manager, "_channels", lambda: chans)
    queued = []
    monkeypatch.setattr(team_manager, "enqueue_work_order", lambda db, wo: queued.append(wo) or ("p", "job-1"))
    monkeypatch.setattr(team_manager, "_baseline", lambda: {"status": "estimated", "tokens_per_video": 1000})
    app = FastAPI()
    app.include_router(team_manager.router)
    c = TestClient(app)
    c.queued, c.services = queued, services  # type: ignore[attr-defined]
    return c


def _card(kind="finished_video", payload=None, wo=None):
    return ApprovalStore().submit(kind=kind, channel_id="c1", title="card", payload=payload or {}, requested_by="quality_reviewer", work_order_id=wo)


def test_submit_brief_over_http(client):
    r = client.post("/api/team/briefs", json={"channel_id": "c1", "topic": "Lost socks", "brief": "keep it light", "budget_usd": 1.0})
    assert r.status_code == 200, r.text
    wo = r.json()["id"]
    assert client.queued == [wo]
    board = client.get(f"/api/team/briefs/{wo}").json()
    assert board["topic"] == "Lost socks" and board["progress"] == "0/8"
    assert client.get("/api/team/briefs").json()[0]["id"] == wo
    bad = client.post("/api/team/briefs", json={"channel_id": "zzz", "topic": "Lost socks"})
    assert bad.status_code == 422
    assert client.post("/api/team/briefs", json={"channel_id": "c1", "topic": "Lost socks", "oops": 1}).status_code == 422


def test_decide_records_source(client):
    cid = _card("licence_question", {"models": []})
    r = client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "rejected", "client": "mcp:claude-code"})
    assert r.status_code == 200 and r.json()["decision_source"] == "mcp:claude-code" and r.json()["state"] == "rejected"
    assert client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "approved", "client": "desktop"}).status_code == 409
    assert client.get("/api/team/inbox").json() == []
    assert client.get("/api/team/inbox?state=rejected").json()[0]["id"] == cid
    assert client.get("/api/team/inbox/9999").status_code == 404


def test_decide_refuses_agent_header(client):
    cid = _card("stuck_stage")
    r = client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "approved", "client": "desktop"}, headers={AGENT_HEADER: "producer"})
    assert r.status_code == 403
    assert ApprovalStore().get(cid)["state"] == "pending"
    for path, body in (("/api/team/briefs", {"channel_id": "c1", "topic": "Lost socks"}),
                       (f"/api/team/inbox/{cid}/override", {"gate_ids": ["g"], "reason": "twelve chars!", "client": "desktop"})):
        assert client.post(path, json=body, headers={AGENT_HEADER: "editor"}).status_code == 403
    assert client.put("/api/team/channels/c1/profile", json={"look": "flat"}, headers={AGENT_HEADER: "editor"}).status_code == 403


def test_decide_rejects_role_like_client(client):
    cid = _card("stuck_stage")
    for who in ("producer", "mcp:Image-Artist", "mcp:crew-bot", "someone", "x"):
        r = client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "approved", "client": who})
        assert r.status_code in (403, 422), who
    assert ApprovalStore().get(cid)["state"] == "pending"


def test_public_publish_needs_owner_statement(client):
    cid = _card("public_publish", {"x": 1})
    assert client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "approved", "client": "desktop"}).status_code == 422
    ok = client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "approved", "client": "desktop", "owner_statement": "I confirm publishing this one"})
    assert ok.status_code == 200 and ok.json()["owner_statement"]


def test_risky_kind_flagged(client):
    a = _card("model_download", {"file": "x.safetensors", "size_bytes": 5, "source": "hf"})
    b = _card("stuck_stage")
    rows = {r["id"]: r for r in client.get("/api/team/inbox").json()}
    assert rows[a]["requires_human_prompt"] is True and rows[b]["requires_human_prompt"] is False


def test_card_view_not_ready_while_licence_open(client):
    wo = "wo-1"
    gates = [{"gate_id": "loudness", "status": "pass"}]
    vid = _card("finished_video", {"gates": gates, "ready": True, "overrides": []}, wo)
    assert client.get(f"/api/team/inbox/{vid}").json()["ready_effective"] is True
    _card("licence_question", {"models": ["zimage"]}, wo)
    v = client.get(f"/api/team/inbox/{vid}").json()
    assert v["ready_effective"] is False and "licence" in v["blockers"][0]


def test_override_route(client):
    gates = [{"gate_id": "loudness", "status": "fail"}]
    vid = _card("finished_video", {"gates": gates, "ready": False, "overrides": []}, "w")
    r = client.post(f"/api/team/inbox/{vid}/override", json={"gate_ids": ["loudness"], "reason": "owner accepts -15.9 LUFS", "client": "desktop"})
    assert r.status_code == 200 and r.json()["payload"]["ready"] is True
    assert client.post(f"/api/team/inbox/{vid}/override", json={"gate_ids": ["nope"], "reason": "owner accepts that", "client": "desktop"}).status_code == 422


def test_agents_budget_channels(client):
    agents = client.get("/api/team/agents").json()
    assert len(agents) == 9 and agents[0]["brain"]["backend"] == "ollama"
    budget = client.get("/api/team/budget").json()
    assert budget["baseline"]["status"] == "estimated" and "frontier_share" in budget["summary"]
    ch = client.get("/api/team/channels").json()
    assert ch[0]["id"] == "c1" and ch[0]["profile"]["default_privacy"] == "private"
    assert client.put("/api/team/channels/c1/profile", json={"look": "flat", "default_privacy": "public"}).status_code == 422
    assert client.put("/api/team/channels/c1/profile", json={"look": "flat"}).json()["look"] == "flat"
    assert client.get("/api/team/channels/zzz/profile").status_code == 404


def test_no_response_contains_a_key(client):
    client.services.secrets.set("sdk:gemini", KEY)  # a key exists in the store
    client.services.providers.put(
        team.ProviderEntry(provider_id="gw", kind="openai_compatible", endpoint="https://gw.example.test/v1", models=["m"]), api_key=KEY)
    cid = _card("stuck_stage")
    seen = []
    for path in ("/api/team/briefs", "/api/team/inbox?state=all", f"/api/team/inbox/{cid}", "/api/team/agents", "/api/team/budget",
                 "/api/team/channels", "/api/team/channels/c1/profile"):
        seen.append(client.get(path).text)
    seen.append(client.post(f"/api/team/inbox/{cid}/decide", json={"decision": "rejected", "client": "desktop"}).text)
    assert not any(KEY in t for t in seen)


def test_engine_tool_marks_agent_header(monkeypatch):
    import asyncio

    from engine.mcp import client_bridge
    from engine.studio_team.tools import ToolContext, engine_tool

    seen = {}

    async def fake_get(self, endpoint, timeout_s=60.0):
        seen["headers"] = self.get_headers()
        return {"ok": True}

    monkeypatch.setattr(client_bridge.EngineBridge, "get", fake_get)
    spec = engine_tool(name="peek", description="d", params={"type": "object", "properties": {}}, method="GET", path="/api/jobs/x")
    ctx = ToolContext(agent_id="editor", channel_id="c1")
    asyncio.run(spec.func(ctx))
    assert seen["headers"][AGENT_HEADER] == "editor"


def test_agent_engine_tools_cannot_reach_manager_writes():
    from engine.studio_team.tools import ForbiddenTool, engine_tool

    for method, path in (("POST", "/api/team/briefs"), ("POST", "/api/team/briefs/x/upload-private"), ("POST", "/api/team/briefs/x/redo"),
                         ("GET", "/api/team/briefs"), ("PUT", "/api/team/channels/c/profile"), ("POST", "/api/team/providers/x")):
        with pytest.raises((ForbiddenTool, ValueError)):
            engine_tool(name="peek", description="d", params={"type": "object", "properties": {}}, method=method, path=path)
    for name in ("upload_video", "publish_it", "redo_stage", "submit_brief_now"):
        from engine.studio_team.tools import ToolRegistry, ToolSpec
        with pytest.raises(ForbiddenTool):
            ToolRegistry().register(ToolSpec(name, "d", {"type": "object", "properties": {}}, lambda ctx: {}))


def test_engine_tool_path_cannot_climb_out_of_its_prefix():
    from engine.studio_team.tools import engine_tool

    with pytest.raises(ValueError):
        engine_tool(name="peek", description="d", params={"type": "object", "properties": {}}, method="POST", path="/api/x/../team/providers")
