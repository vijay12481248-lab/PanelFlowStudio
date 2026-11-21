"""Plan G task 4: the MCP `manager` profile, with a fake bridge (no engine)."""
from __future__ import annotations

import asyncio
import json

import pytest

from engine.mcp import client_context
from engine.mcp.server import MCPServer
from engine.mcp.tools import team_manager_tools as tools


class FakeBridge:
    def __init__(self, replies=None):
        self.calls = []
        self.replies = replies or {}

    async def get(self, endpoint, timeout_s=60.0):
        self.calls.append(("GET", endpoint))
        return self.replies[endpoint]

    async def post(self, endpoint, json_data=None, timeout_s=600.0):
        self.calls.append(("POST", endpoint, json_data))
        return self.replies[endpoint]


@pytest.fixture()
def fake(monkeypatch):
    b = FakeBridge()
    monkeypatch.setattr(tools, "bridge", b)
    client_context.set_client_name("Claude-Code")
    yield b
    client_context.set_client_name(None)


def call(server, name, args=None, req_id=1):
    out = asyncio.run(server.handle_request({"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": name, "arguments": args or {}}}))
    return out


def test_manager_profile_lists_only_manager_tools():
    server = MCPServer(profile="manager")
    names = {t["name"] for t in server.exposed_tools()}
    assert names == set(tools.MANAGER_TOOLS) and len(names) == 8
    # descriptions stay small: the profile exists to save frontier tokens
    assert sum(len(json.dumps(t)) for t in server.exposed_tools()) < 5000


def test_other_tool_not_callable():
    server = MCPServer(profile="manager")
    out = asyncio.run(server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "panelflow_get_llm_status", "arguments": {}}}))
    assert out["error"]["code"] == -32601


def test_all_profile_still_has_everything():
    assert len(MCPServer(profile="all").exposed_tools()) > 90


def test_approve_sends_mcp_source_and_statement(fake):
    fake.replies["/api/team/inbox/7/decide"] = {"id": 7, "kind": "made_for_kids", "state": "approved", "decision_source": "mcp:claude-code", "payload": {"big": "x" * 5000}}
    server = MCPServer(profile="manager")
    out = call(server, "panelflow_team_approve", {"card_id": 7, "owner_statement": "The owner said: not for kids"})
    body = fake.calls[-1][2]
    assert fake.calls[-1][1] == "/api/team/inbox/7/decide" and body["client"] == "mcp:claude-code"
    assert body["decision"] == "approved" and body["owner_statement"].startswith("The owner said")
    text = out["result"]["content"][0]["text"]
    assert "x" * 100 not in text and out["result"]["isError"] is False
    call(server, "panelflow_team_reject", {"card_id": 7})
    assert fake.calls[-1][2]["decision"] == "rejected" and "owner_statement" not in fake.calls[-1][2]


def test_initialize_sets_client_name(fake):
    server = MCPServer(profile="manager")
    asyncio.run(server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "My Client!"}}}))
    assert client_context.source() == "mcp:my-client"
    client_context.set_client_name("crew-agent-7")
    assert client_context.source() == "mcp:external"  # a name the approval store refuses never goes out


def test_status_result_is_small(fake):
    fake.replies["/api/team/briefs?limit=8"] = [{"id": f"id{i}", "status": "done", "progress": "8/8", "topic": "t" * 500} for i in range(8)]
    fake.replies["/api/team/channels"] = [{"id": "c1", "name": "One", "profile": {"look": "stickman"}, "connected": True}]
    fake.replies["/api/team/inbox"] = [{"id": 1}, {"id": 2}]
    out = call(MCPServer(profile="manager"), "panelflow_team_status")["result"]["content"][0]["text"]
    assert len(out) < 1500 and '"pending_cards": 2' in out
    fake.replies["/api/team/briefs/b1"] = {"id": "b1", "status": "waiting_manager", "progress": "5/8", "topic": "t", "error": None,
                                           "stages": [{"key": "concept", "status": "done", "error": None}, {"key": "pictures", "status": "failed", "error": "x" * 400}],
                                           "cards": [{"id": 4, "kind": "stuck_stage", "state": "pending"}]}
    board = call(MCPServer(profile="manager"), "panelflow_team_status", {"brief_id": "b1"})["result"]["content"][0]["text"]
    assert "pictures:failed" in board and len(board) < 700


def test_inbox_list_and_card(fake):
    fake.replies["/api/team/inbox"] = [{"id": 5, "kind": "finished_video", "title": "T" * 400, "state": "pending", "work_order_id": "w", "requires_human_prompt": False,
                                        "ready_effective": False, "blockers": ["licence question #6 is still open"]}]
    out = call(MCPServer(profile="manager"), "panelflow_team_inbox")["result"]["content"][0]["text"]
    assert "licence question" in out and "T" * 200 not in out
    fake.replies["/api/team/inbox/5"] = {"id": 5, "kind": "finished_video", "title": "t", "state": "pending", "requested_by": "quality_reviewer", "blockers": [],
                                         "ready_effective": True, "payload": {"gates": [{"gate_id": "loudness", "status": "pass", "summary": "ok"}], "overrides": []}}
    card = call(MCPServer(profile="manager"), "panelflow_team_inbox", {"card_id": 5})["result"]["content"][0]["text"]
    assert "loudness: pass" in card


def test_guide_is_short():
    text = asyncio.run(tools.panelflow_team_guide())
    assert len(text) < 2600 and "owner_statement" in text and "Never upload" in text


def test_no_secret_in_providers_tool(fake):
    fake.replies["/api/team/providers"] = [{"provider_id": "gw", "kind": "openai_compatible", "models": ["m"], "local": False, "has_key": True,
                                            "api_key": "sk-SHOULD-NEVER-APPEAR", "credential_ref": "ref"}]
    fake.replies["/api/team/agents"] = [{"role": "director", "brain": {"backend": "ollama", "model": "qwen3.5:9b"}}]
    out = call(MCPServer(profile="manager"), "panelflow_team_providers")["result"]["content"][0]["text"]
    assert "sk-SHOULD" not in out and "credential_ref" not in out and "ollama:qwen3.5:9b" in out


def test_submit_brief_wrapper(fake):
    fake.replies["/api/team/briefs"] = {"id": "w1", "status": "planned", "job_id": "j1", "spec_slug": "x"}
    out = json.loads(call(MCPServer(profile="manager"), "panelflow_team_submit_brief", {"channel_id": "c1", "topic": "Lost socks"})["result"]["content"][0]["text"])
    assert out == {"brief_id": "w1", "status": "planned", "job_id": "j1"}
    assert fake.calls[-1][2]["format"] == "short_stickman"
