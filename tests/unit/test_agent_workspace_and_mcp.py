"""Tests for workspace filesystem ops (mkdir/write>4KB/move/delete/grep/shell), MCP client, and AI Studio Agent Mode."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.database.session import SessionLocal, init_db
from engine.game_studio.crew import GAME_STUDIO_AGENTS, register_game_studio_crew
from engine.game_studio.profiles import activate_studio_profile
from engine.game_studio.tools import build_ai_studio_agent_registry, build_game_studio_registry
from engine.game_studio.workspace import (
    WorkspacePathError,
    delete_workspace_path,
    grep_workspace,
    mkdir_workspace,
    move_workspace_path,
    run_workspace_command,
    write_workspace_file,
)
from engine.memory.orchestrator import ChatOrchestrator, ProviderCallResult
from engine.studio_team.agents import validate_registry
from engine.studio_team.bus import MessageBus
from engine.studio_team.mcp_client import McpClientManager, McpServerStore
from engine.studio_team.tools import ToolContext


def test_workspace_mkdir_move_delete_grep_shell_and_large_write(tmp_path: Path):
    ws = tmp_path / "ws"
    ws.mkdir()

    mk = mkdir_workspace(ws, "scripts/entities")
    assert mk["created"] is True
    assert (ws / "scripts" / "entities").is_dir()

    big_text = "extends Node2D\n" + ("# line_marker_abc\n" * 400)  # > 7 KB (> old 4KB cap)
    wr = write_workspace_file(ws, "scripts/entities/hero.gd", big_text)
    assert wr["bytes"] > 6000
    assert (ws / "scripts" / "entities" / "hero.gd").is_file()

    gp = grep_workspace(ws, "line_marker_abc", glob_ext="gd", max_matches=5)
    assert gp["count"] == 5
    assert gp["matches"][0]["file"] == "scripts/entities/hero.gd"

    mv = move_workspace_path(ws, "scripts/entities/hero.gd", "scripts/player.gd")
    assert mv["moved"] is True
    assert not (ws / "scripts" / "entities" / "hero.gd").exists()
    assert (ws / "scripts" / "player.gd").is_file()

    cmd = run_workspace_command(ws, 'python -c "print(21 * 2)"')
    assert cmd["ok"] is True
    assert cmd["stdout"].strip() == "42"

    # Security boundaries: path escape and shell chaining rejected
    with pytest.raises(WorkspacePathError):
        mkdir_workspace(ws, "../escape")
    with pytest.raises(WorkspacePathError):
        run_workspace_command(ws, "python -c 'print(1)' && calc.exe")
    with pytest.raises(WorkspacePathError):
        run_workspace_command(ws, "powershell -Command Get-Process")

    dl = delete_workspace_path(ws, "scripts/player.gd")
    assert dl["deleted"] is True
    assert not (ws / "scripts" / "player.gd").exists()


def test_game_studio_12_agents_validate_with_upgraded_registry():
    register_game_studio_crew()
    reg = build_game_studio_registry(MessageBus())
    validate_registry(
        reg,
        agents=GAME_STUDIO_AGENTS,
        expected_roles=tuple(GAME_STUDIO_AGENTS.keys()),
        max_prompt_chars=2000,
    )
    assert {"game_mkdir", "game_move", "game_delete", "game_grep", "game_run_command", "mcp_list_servers", "mcp_call"} <= set(reg.names())


@pytest.mark.asyncio
async def test_mcp_client_store_and_api_routes(tmp_path: Path):
    store = McpServerStore(tmp_path / "mcp_servers.json")
    srv = store.upsert(
        "hermes_fs",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-filesystem", "{workspace_dir}"],
        description="Local FS MCP",
    )
    assert srv["id"] == "hermes_fs"
    assert len(store.list()) == 1

    mgr = McpClientManager(
        store=store,
        caller=lambda sid, tool, args, cwd: {"server": sid, "tool": tool, "cwd": str(cwd), "args": args},
    )
    res = await mgr.call_tool("hermes_fs", "write_file", {"path": "a.txt", "content": "hi"}, workspace_dir=tmp_path)
    assert res["server"] == "hermes_fs"
    assert res["args"]["path"] == "a.txt"

    app = create_app(allow_insecure=True)
    client = TestClient(app)
    put_r = client.put(
        "/api/ai-studio/mcp-servers/custom_fs",
        json={"command": "npx", "args": ["-y", "srv", "{workspace_dir}"], "description": "Custom"},
    )
    assert put_r.status_code == 200
    assert any(s["id"] == "custom_fs" for s in client.get("/api/ai-studio/mcp-servers").json()["servers"])
    assert client.delete("/api/ai-studio/mcp-servers/custom_fs").json()["deleted"] is True


@pytest.mark.asyncio
async def test_ai_studio_agent_mode_creates_folders_and_files(tmp_path: Path):
    init_db()
    activate_studio_profile("game_studio")
    ws = tmp_path / "agent_ws"
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    tid = client.post(
        "/api/chat/threads",
        json={"title": "Agent Folder Test", "project_id": "profile:game_studio", "active_provider": "gemini"},
    ).json()["thread"]["id"]

    big_payload = "extends Node\n" + ("# agent_written_line\n" * 350)  # > 5 KB (> old 4KB limit)
    scripted_replies = iter([
        json.dumps({"action": "tool", "name": "fs_mkdir", "args": {"rel_path": "src/gameplay"}}),
        json.dumps({"action": "tool", "name": "fs_write", "args": {"rel_path": "src/gameplay/mover.gd", "content": big_payload}}),
        json.dumps({"action": "tool", "name": "fs_grep", "args": {"pattern": "agent_written_line"}}),
        json.dumps({"action": "final", "result": "Created src/gameplay/mover.gd and verified content."}),
    ])

    async def fake_dispatcher(provider_id, compiled_prompt, project_id, reset_session, timeout_seconds):
        return ProviderCallResult(success=True, provider_id=provider_id, text=next(scripted_replies), latency_ms=25)

    events = []

    async def on_event(evt):
        events.append(evt)

    with SessionLocal() as db:
        res = await ChatOrchestrator(dispatcher=fake_dispatcher).send_message(
            db,
            thread_id=tid,
            user_message="Create src/gameplay/mover.gd and verify it",
            provider_id="gemini",
            agent_mode=True,
            workspace_dir=str(ws),
            on_event=on_event,
        )

    assert res["success"] is True
    assert res["compile_mode"] == "agent_tools"
    target_file = ws / "src" / "gameplay" / "mover.gd"
    assert target_file.is_file()
    assert len(target_file.read_text(encoding="utf-8")) > 5000

    step_events = [e for e in events if e.get("event") == "agent_step"]
    assert [e.get("tool") for e in step_events[:3]] == ["fs_mkdir", "fs_write", "fs_grep"]
    assert "ucWorkspaceBtn" in client.get("/chronoflow/ui").text
    assert "ucPickWorkspaceDir" in client.get("/chronoflow/static/unified_chat.js").text


@pytest.mark.asyncio
async def test_ai_studio_registry_supports_godot_tools_when_project_present(tmp_path: Path):
    ws = tmp_path / "godot_proj"
    ws.mkdir()
    (ws / "project.godot").write_text('config_version=5\nconfig/name="Demo"\n', encoding="utf-8")
    reg, names = build_ai_studio_agent_registry(MessageBus(), ws)
    assert "godot_parse_check" in names
    assert "godot_mcp_call" in names
    res = reg.get("fs_mkdir").func(ToolContext("test", "c"), "scenes/levels")
    assert res["created"] is True
    assert (ws / "scenes" / "levels").is_dir()
