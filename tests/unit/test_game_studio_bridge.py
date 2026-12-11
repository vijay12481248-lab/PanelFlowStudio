"""Phase 3 unit tests: jailed workspace, toolkit bootstrap, Godot headless runner, and godot-ai MCP bridge."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from engine.game_studio.godot_bridge import GodotHeadlessRunner, GodotMcpBridge
from engine.game_studio.tools import register_game_studio_tools
from engine.game_studio.workspace import (
    WorkspacePathError,
    bootstrap_game_project,
    get_game_project,
    list_game_projects,
    patch_workspace_file,
    read_workspace_file,
    resolve_game_path,
    write_workspace_file,
)
from engine.studio_team.tools import ToolContext, ToolRegistry


def test_path_jail_blocks_traversal_and_protected_dirs(tmp_path):
    root = tmp_path / "my_game"
    root.mkdir()
    (root / "addons" / "gut").mkdir(parents=True)
    (root / "licenses").mkdir()

    with pytest.raises(WorkspacePathError):
        resolve_game_path(root, "../outside.txt", for_write=False)
    with pytest.raises(WorkspacePathError):
        resolve_game_path(root, str(tmp_path / "abs.txt"), for_write=False)
    with pytest.raises(WorkspacePathError):
        resolve_game_path(root, "addons/gut/hack.gd", for_write=True)
    with pytest.raises(WorkspacePathError):
        resolve_game_path(root, "licenses/MIT.txt", for_write=True)

    # Reading inside addons is permitted so agents can inspect Toolkit/addon APIs
    p = resolve_game_path(root, "addons/gut/gut.gd", for_write=False)
    assert p == (root / "addons" / "gut" / "gut.gd").resolve()


def test_bootstrap_project_copies_template_and_patches_name(tmp_path):
    tpl = tmp_path / "toolkit_tpl"
    tpl.mkdir()
    (tpl / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="Template"\n', encoding="utf-8")
    (tpl / "addons" / "godot_ai").mkdir(parents=True)
    (tpl / "addons" / "godot_ai" / "plugin.cfg").write_text("[plugin]\nname=\"Godot AI\"\n", encoding="utf-8")
    (tpl / ".git").mkdir()
    (tpl / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    dest = tmp_path / "shadow_hollow"
    proj = bootstrap_game_project(
        title="Shadow Hollow",
        target_dir=dest,
        genre="metroidvania",
        theme="mossy ruins",
        template_dir=tpl,
        init_git=False,
    )
    assert proj["slug"] == "shadow-hollow"
    assert proj["status"] == "bootstrapped"
    assert not (dest / ".git").exists()
    assert 'config/name="Shadow Hollow"' in (dest / "project.godot").read_text(encoding="utf-8")
    assert get_game_project("shadow-hollow")["id"] == proj["id"]
    assert any(p["id"] == proj["id"] for p in list_game_projects())


def test_game_studio_tools_and_mock_godot_mcp(tmp_path):
    dest = tmp_path / "game_one"
    dest.mkdir()
    (dest / "project.godot").write_text('config_version=5\nconfig/name="Game One"\n', encoding="utf-8")
    proj = bootstrap_game_project(title="Game One", target_dir=dest, init_git=False)

    mcp_calls = []

    def fake_caller(tool_name, args, project_dir):
        mcp_calls.append((tool_name, args, project_dir))
        return {"is_error": False, "data": {"ok": True, "tool": tool_name}, "screenshots": []}

    class FakeHeadless(GodotHeadlessRunner):
        def warm_and_parse(self, project_dir, timeout_s=90):
            return {"ok": True, "returncode": 0, "duration_ms": 12, "stdout": "parsed", "stderr": ""}

        def run_gut_tests(self, project_dir, timeout_s=180):
            return {"ok": True, "returncode": 0, "duration_ms": 20, "stdout": "5/5 passed", "stderr": ""}

    reg = ToolRegistry()
    register_game_studio_tools(reg, headless=FakeHeadless(), mcp_bridge=GodotMcpBridge(caller=fake_caller))

    ctx = ToolContext("godot_gameplay_dev", channel_id=proj["id"])
    write_res = reg.get("game_write_file").func(ctx, rel_path="src/player.gd", content="extends CharacterBody2D\nvar hp: int = 3\n")
    assert write_res["path"] == "src/player.gd"
    reg.get("game_patch_file").func(ctx, rel_path="src/player.gd", target="var hp: int = 3", replacement="var hp: int = 5")
    assert "var hp: int = 5" in reg.get("game_read_file").func(ctx, rel_path="src/player.gd")["content"]

    assert reg.get("godot_parse_check").func(ctx)["ok"] is True
    assert reg.get("godot_gut_tests").func(ctx)["stdout"] == "5/5 passed"

    mcp_out = asyncio.run(
        reg.get("godot_mcp_call").func(ctx, tool_name="batch_execute", arguments={"commands": [{"command": "create_node", "params": {"type": "Node2D"}}]})
    )
    assert mcp_out["data"]["ok"] is True
    assert mcp_calls[0][0] == "batch_execute"

    with pytest.raises(ValueError, match="SAFE_GODOT_MCP_TOOLS"):
        asyncio.run(reg.get("godot_mcp_call").func(ctx, tool_name="dangerous_unknown_tool", arguments={}))
