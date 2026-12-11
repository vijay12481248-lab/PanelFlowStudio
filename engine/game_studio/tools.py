"""Game Studio Agent Tools: jailed Godot workspace, godot-ai MCP bridge, headless QA, assets, and Prompt Vault."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, Optional

from engine.database import session as db_session
from engine.studio_team.bus import MessageBus
from engine.studio_team.tools import ToolContext, ToolRegistry, ToolSpec, build_default_registry

from .godot_bridge import SAFE_GODOT_MCP_TOOLS, GodotHeadlessRunner, GodotMcpBridge
from .prompts import record_asset_lineage, register_prompt_tools
from .workspace import (
    batch_write_workspace_files,
    delete_workspace_path,
    get_game_project,
    git_checkpoint,
    grep_workspace,
    list_workspace_files,
    mkdir_workspace,
    move_workspace_path,
    patch_workspace_file,
    read_workspace_file,
    resolve_game_path,
    run_workspace_command,
    write_workspace_file,
)


def _resolve_project_root(ctx: ToolContext, project_id_or_dir: Optional[str] = None) -> tuple[str, Path]:
    """Resolve the active game project ID and root path from explicit arg or ``ctx.channel_id``."""
    candidate = (project_id_or_dir or ctx.channel_id or "").strip()
    if candidate:
        proj = get_game_project(candidate)
        if proj is not None:
            return proj["id"], Path(proj["root_dir"]).resolve()
        p = Path(candidate)
        if p.is_dir() and (p / "project.godot").exists():
            return candidate, p.resolve()
    raise ValueError("no active game project found for this agent run")


def register_game_studio_tools(
    registry: ToolRegistry,
    *,
    headless: Optional[GodotHeadlessRunner] = None,
    mcp_bridge: Optional[GodotMcpBridge] = None,
) -> None:
    """Register all path-jailed Godot, MCP, asset, audio, and Prompt Vault tools."""
    register_prompt_tools(registry)
    runner = headless or GodotHeadlessRunner()
    mcp = mcp_bridge or GodotMcpBridge()

    # ----- Jailed Workspace File Tools -----

    def game_list_files(ctx: ToolContext, subdir: str = "", limit: int = 150) -> dict:
        _, root = _resolve_project_root(ctx)
        files = list_workspace_files(root, subdir=subdir, limit=limit)
        return {"count": len(files), "files": files}

    registry.register(
        ToolSpec(
            name="game_list_files",
            description="List files inside the active Godot game project directory.",
            params={
                "type": "object",
                "properties": {
                    "subdir": {"type": "string", "maxLength": 200},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 300},
                },
            },
            func=game_list_files,
            max_result_chars=3500,
        )
    )

    def game_read_file(ctx: ToolContext, rel_path: str, start_line: int = 1, end_line: int = 0) -> dict:
        _, root = _resolve_project_root(ctx)
        content = read_workspace_file(root, rel_path, max_chars=24000)
        if start_line > 1 or end_line > 0:
            lines = content.splitlines()
            s = max(1, int(start_line))
            e = len(lines) if int(end_line) <= 0 else min(len(lines), int(end_line))
            sliced = "\n".join(lines[s - 1 : e])
            return {"path": rel_path, "start_line": s, "end_line": e, "content": sliced}
        return {"path": rel_path, "content": content}

    registry.register(
        ToolSpec(
            name="game_read_file",
            description="Read a text file (.gd, .tscn, .json, .md, project.godot, etc.) inside the workspace.",
            params={
                "type": "object",
                "required": ["rel_path"],
                "properties": {
                    "rel_path": {"type": "string", "minLength": 1, "maxLength": 300},
                    "start_line": {"type": "integer", "minimum": 1},
                    "end_line": {"type": "integer", "minimum": 0},
                },
            },
            func=game_read_file,
            max_result_chars=8000,
        )
    )

    def game_write_file(ctx: ToolContext, rel_path: str, content: str) -> dict:
        _, root = _resolve_project_root(ctx)
        return write_workspace_file(root, rel_path, content)

    registry.register(
        ToolSpec(
            name="game_write_file",
            description="Create folders automatically and write/overwrite a file inside the workspace (up to 64KB).",
            params={
                "type": "object",
                "required": ["rel_path", "content"],
                "properties": {
                    "rel_path": {"type": "string", "minLength": 1, "maxLength": 300},
                    "content": {"type": "string", "maxLength": 64000},
                },
            },
            func=game_write_file,
        )
    )

    def game_batch_write(ctx: ToolContext, files: list) -> dict:
        _, root = _resolve_project_root(ctx)
        return batch_write_workspace_files(root, files)

    registry.register(
        ToolSpec(
            name="game_batch_write",
            description="Write up to 10 workspace files (with auto-mkdir) in ONE step to save tokens.",
            params={
                "type": "object",
                "required": ["files"],
                "properties": {
                    "files": {
                        "type": "array",
                        "maxItems": 10,
                        "items": {
                            "type": "object",
                            "required": ["rel_path", "content"],
                            "properties": {
                                "rel_path": {"type": "string", "minLength": 1, "maxLength": 300},
                                "content": {"type": "string", "maxLength": 64000},
                            },
                        },
                    },
                },
            },
            func=game_batch_write,
        )
    )

    def game_craft_audit(ctx: ToolContext, min_pass_score: float = 7.0) -> dict:
        from .craft_audit import audit_game_craft  # noqa: PLC0415

        _, root = _resolve_project_root(ctx)
        return audit_game_craft(root, min_pass_score=min_pass_score)

    registry.register(
        ToolSpec(
            name="game_craft_audit",
            description="Run zero-token 2D game feel, combat juice, TileMapLayer, audio LUFS, and static-typing audit.",
            params={
                "type": "object",
                "properties": {"min_pass_score": {"type": "number", "minimum": 1.0, "maximum": 10.0}},
            },
            func=game_craft_audit,
        )
    )

    def game_patch_file(ctx: ToolContext, rel_path: str, target: str, replacement: str) -> dict:
        _, root = _resolve_project_root(ctx)
        return patch_workspace_file(root, rel_path, target, replacement)

    registry.register(
        ToolSpec(
            name="game_patch_file",
            description="Replace a unique snippet inside an existing workspace file.",
            params={
                "type": "object",
                "required": ["rel_path", "target", "replacement"],
                "properties": {
                    "rel_path": {"type": "string", "minLength": 1, "maxLength": 300},
                    "target": {"type": "string", "minLength": 1, "maxLength": 16000},
                    "replacement": {"type": "string", "maxLength": 16000},
                },
            },
            func=game_patch_file,
        )
    )

    def game_mkdir(ctx: ToolContext, rel_path: str) -> dict:
        _, root = _resolve_project_root(ctx)
        return mkdir_workspace(root, rel_path)

    registry.register(
        ToolSpec(
            name="game_mkdir",
            description="Create a directory (including nested parent folders) inside the workspace.",
            params={
                "type": "object",
                "required": ["rel_path"],
                "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}},
            },
            func=game_mkdir,
        )
    )

    def game_move(ctx: ToolContext, src_path: str, dst_path: str) -> dict:
        _, root = _resolve_project_root(ctx)
        return move_workspace_path(root, src_path, dst_path)

    registry.register(
        ToolSpec(
            name="game_move",
            description="Move or rename a file or folder inside the workspace.",
            params={
                "type": "object",
                "required": ["src_path", "dst_path"],
                "properties": {
                    "src_path": {"type": "string", "minLength": 1, "maxLength": 300},
                    "dst_path": {"type": "string", "minLength": 1, "maxLength": 300},
                },
            },
            func=game_move,
        )
    )

    def game_delete(ctx: ToolContext, rel_path: str, recursive: bool = False) -> dict:
        _, root = _resolve_project_root(ctx)
        return delete_workspace_path(root, rel_path, recursive=recursive)

    registry.register(
        ToolSpec(
            name="game_delete",
            description="Delete a file or directory inside the workspace (protected dirs are blocked).",
            params={
                "type": "object",
                "required": ["rel_path"],
                "properties": {
                    "rel_path": {"type": "string", "minLength": 1, "maxLength": 300},
                    "recursive": {"type": "boolean"},
                },
            },
            func=game_delete,
        )
    )

    def game_grep(ctx: ToolContext, pattern: str, subdir: str = "", glob_ext: str = "", max_matches: int = 60) -> dict:
        _, root = _resolve_project_root(ctx)
        return grep_workspace(root, pattern, subdir=subdir, glob_ext=glob_ext, max_matches=max_matches)

    registry.register(
        ToolSpec(
            name="game_grep",
            description="Search workspace files for a regex or literal text pattern.",
            params={
                "type": "object",
                "required": ["pattern"],
                "properties": {
                    "pattern": {"type": "string", "minLength": 1, "maxLength": 300},
                    "subdir": {"type": "string", "maxLength": 200},
                    "glob_ext": {"type": "string", "maxLength": 20},
                    "max_matches": {"type": "integer", "minimum": 1, "maximum": 200},
                },
            },
            func=game_grep,
            max_result_chars=4000,
        )
    )

    def game_run_command(ctx: ToolContext, command: str, timeout_s: int = 60) -> dict:
        _, root = _resolve_project_root(ctx)
        return run_workspace_command(root, command, timeout_s=timeout_s)

    registry.register(
        ToolSpec(
            name="game_run_command",
            description="Run an allowlisted CLI command (python, pytest, git, godot, npm, node, uv, ffmpeg) inside the workspace.",
            params={
                "type": "object",
                "required": ["command"],
                "properties": {
                    "command": {"type": "string", "minLength": 2, "maxLength": 600},
                    "timeout_s": {"type": "integer", "minimum": 1, "maximum": 180},
                },
            },
            func=game_run_command,
            max_result_chars=4000,
        )
    )

    def game_git_checkpoint(ctx: ToolContext, message: str) -> dict:
        _, root = _resolve_project_root(ctx)
        return git_checkpoint(root, f"[{ctx.agent_id}] {message}")

    registry.register(
        ToolSpec(
            name="game_git_checkpoint",
            description="Create a Git checkpoint commit in the game project before structural edits.",
            params={
                "type": "object",
                "required": ["message"],
                "properties": {"message": {"type": "string", "minLength": 2, "maxLength": 180}},
            },
            func=game_git_checkpoint,
        )
    )

    # ----- Godot Headless Verification Tools -----

    def godot_parse_check(ctx: ToolContext) -> dict:
        _, root = _resolve_project_root(ctx)
        return runner.warm_and_parse(root)

    registry.register(
        ToolSpec(
            name="godot_parse_check",
            description="Run `godot --headless --editor --quit` to warm class cache and catch script/scene parse errors.",
            params={"type": "object", "properties": {}},
            func=godot_parse_check,
            max_result_chars=3500,
        )
    )

    def godot_gut_tests(ctx: ToolContext) -> dict:
        _, root = _resolve_project_root(ctx)
        return runner.run_gut_tests(root)

    registry.register(
        ToolSpec(
            name="godot_gut_tests",
            description="Run the headless GUT unit & integration QA suite (`addons/gut/gut_cmdln.gd`).",
            params={"type": "object", "properties": {}},
            func=godot_gut_tests,
            max_result_chars=3500,
        )
    )

    def godot_validate_toolkit(ctx: ToolContext) -> dict:
        _, root = _resolve_project_root(ctx)
        return runner.run_validate_toolkit(root)

    registry.register(
        ToolSpec(
            name="godot_validate_toolkit",
            description="Run `tools/validate_toolkit.py` to check plugin manifest, TileMapLayer usage, and export rules.",
            params={"type": "object", "properties": {}},
            func=godot_validate_toolkit,
            max_result_chars=3000,
        )
    )

    # ----- Live Godot Editor MCP Tools (godot-ai) -----

    async def godot_mcp_call(ctx: ToolContext, tool_name: str, arguments: Optional[dict] = None) -> dict:
        _, root = _resolve_project_root(ctx)
        return await mcp.call_tool(tool_name, arguments or {}, project_dir=root)

    registry.register(
        ToolSpec(
            name="godot_mcp_call",
            description="Call a live Godot Editor MCP tool (`batch_execute`, `scene_get_hierarchy`, `node_create`, `tilemap_manage`, `project_run`, `test_run`, etc.).",
            params={
                "type": "object",
                "required": ["tool_name"],
                "properties": {
                    "tool_name": {"type": "string", "enum": list(SAFE_GODOT_MCP_TOOLS)},
                    "arguments": {"type": "object", "additionalProperties": True},
                },
            },
            func=godot_mcp_call,
            max_result_chars=3500,
        )
    )

    # ----- Generic External MCP Server Tools (filesystem, git, chromasprite, hermes, etc.) -----

    def mcp_list_servers(_ctx: ToolContext) -> dict:
        from engine.studio_team.mcp_client import BUILTIN_MCP_PRESETS, McpServerStore  # noqa: PLC0415

        store = McpServerStore()
        configured = store.list()
        presets = [{"id": k, **v} for k, v in BUILTIN_MCP_PRESETS.items() if k not in {c["id"] for c in configured}]
        return {"configured": configured, "builtin_presets": presets}

    registry.register(
        ToolSpec(
            name="mcp_list_servers",
            description="List configured external MCP servers (e.g. filesystem, git, chromasprite, hermes).",
            params={"type": "object", "properties": {}},
            func=mcp_list_servers,
            max_result_chars=3000,
        )
    )

    async def mcp_list_tools(ctx: ToolContext, server_id: str) -> dict:
        from engine.studio_team.mcp_client import McpClientManager  # noqa: PLC0415

        _, root = _resolve_project_root(ctx)
        tools = await McpClientManager().list_tools(server_id, workspace_dir=root)
        return {"server_id": server_id, "tools": tools}

    registry.register(
        ToolSpec(
            name="mcp_list_tools",
            description="Discover available tools on a configured MCP server.",
            params={
                "type": "object",
                "required": ["server_id"],
                "properties": {"server_id": {"type": "string", "minLength": 1, "maxLength": 64}},
            },
            func=mcp_list_tools,
            max_result_chars=3500,
        )
    )

    async def mcp_call(ctx: ToolContext, server_id: str, tool_name: str, arguments: Optional[dict] = None) -> dict:
        from engine.studio_team.mcp_client import McpClientManager  # noqa: PLC0415

        _, root = _resolve_project_root(ctx)
        return await McpClientManager().call_tool(server_id, tool_name, arguments or {}, workspace_dir=root)

    registry.register(
        ToolSpec(
            name="mcp_call",
            description="Invoke a tool on any configured external MCP server (filesystem, git, chromasprite, etc.).",
            params={
                "type": "object",
                "required": ["server_id", "tool_name"],
                "properties": {
                    "server_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "tool_name": {"type": "string", "minLength": 1, "maxLength": 128},
                    "arguments": {"type": "object", "additionalProperties": True},
                },
            },
            func=mcp_call,
            max_result_chars=4000,
        )
    )

    async def godot_capture_screenshot(ctx: ToolContext, source: str = "viewport_2d", view_target: str = "") -> dict:
        _, root = _resolve_project_root(ctx)
        args: Dict[str, Any] = {"source": source, "include_image": True}
        if view_target:
            args["view_target"] = view_target
        return await mcp.call_tool("editor_screenshot", args, project_dir=root)

    registry.register(
        ToolSpec(
            name="godot_capture_screenshot",
            description="Capture a screenshot from the Godot 2D editor viewport or running game and save it for review.",
            params={
                "type": "object",
                "properties": {
                    "source": {"type": "string", "enum": ["viewport_2d", "game", "viewport", "cinematic"]},
                    "view_target": {"type": "string", "maxLength": 200},
                },
            },
            func=godot_capture_screenshot,
        )
    )

    async def godot_read_logs(ctx: ToolContext, source: str = "editor") -> dict:
        _, root = _resolve_project_root(ctx)
        return await mcp.call_tool("logs_read", {"source": source}, project_dir=root)

    registry.register(
        ToolSpec(
            name="godot_read_logs",
            description="Read recent Godot editor or running game console logs via godot-ai MCP.",
            params={
                "type": "object",
                "properties": {"source": {"type": "string", "enum": ["editor", "game"]}},
            },
            func=godot_read_logs,
            max_result_chars=3500,
        )
    )

    # ----- Game Asset & Audio Production Tools (with Prompt Lineage) -----

    def game_generate_sprite(
        ctx: ToolContext,
        subject: str,
        rel_out_path: str,
        asset_type: str = "character_sprite",
        style: str = "fantasy_handpainted",
        seed: int = 101,
        width: int = 768,
        height: int = 768,
        template_id: str = "",
    ) -> dict:
        from engine.game_assets.pipeline import generate_game_still  # noqa: PLC0415

        pid, root = _resolve_project_root(ctx)
        dst = resolve_game_path(root, rel_out_path, for_write=True)
        res = generate_game_still(
            subject,
            dst,
            asset_type=asset_type,
            style=style,
            seed=seed,
            width=width,
            height=height,
        )
        with db_session.SessionLocal() as db:
            record_asset_lineage(
                db,
                project_id=pid,
                asset_path=dst.relative_to(root).as_posix(),
                asset_kind="sprite",
                rendered_prompt=res.get("prompt", subject),
                role_id=ctx.agent_id,
                work_order_id=ctx.work_order_id,
                stage_key=ctx.stage_key,
                template_id=template_id or None,
                backend="comfyui",
                model=res.get("workflow", "zimage_turbo"),
                seed=res.get("seed", seed),
                params={"width": width, "height": height, "style": style, "asset_type": asset_type},
            )
        return {"path": dst.relative_to(root).as_posix(), "seed": res.get("seed"), "workflow": res.get("workflow")}

    registry.register(
        ToolSpec(
            name="game_generate_sprite",
            description="Generate a 2D game sprite on chroma green via PanelFlow ArtEngine and log Prompt Lineage.",
            params={
                "type": "object",
                "required": ["subject", "rel_out_path"],
                "properties": {
                    "subject": {"type": "string", "minLength": 3, "maxLength": 1000},
                    "rel_out_path": {"type": "string", "minLength": 3, "maxLength": 300},
                    "asset_type": {"type": "string", "enum": ["character_sprite", "enemy_sprite", "npc_sprite", "boss_sprite", "prop"]},
                    "style": {"type": "string", "maxLength": 64},
                    "seed": {"type": "integer"},
                    "width": {"type": "integer", "minimum": 256, "maximum": 1536},
                    "height": {"type": "integer", "minimum": 256, "maximum": 1536},
                    "template_id": {"type": "string", "maxLength": 36},
                },
            },
            func=game_generate_sprite,
        )
    )

    def game_generate_tileset(
        ctx: ToolContext,
        subject: str,
        rel_out_path: str,
        style: str = "fantasy_handpainted",
        seed: int = 202,
        make_seamless: bool = True,
        template_id: str = "",
    ) -> dict:
        from engine.game_assets.pipeline import generate_game_still  # noqa: PLC0415

        pid, root = _resolve_project_root(ctx)
        dst = resolve_game_path(root, rel_out_path, for_write=True)
        res = generate_game_still(
            subject,
            dst,
            asset_type="platform_tileset",
            style=style,
            seed=seed,
            make_seamless=make_seamless,
        )
        with db_session.SessionLocal() as db:
            record_asset_lineage(
                db,
                project_id=pid,
                asset_path=dst.relative_to(root).as_posix(),
                asset_kind="tileset",
                rendered_prompt=res.get("prompt", subject),
                role_id=ctx.agent_id,
                work_order_id=ctx.work_order_id,
                stage_key=ctx.stage_key,
                template_id=template_id or None,
                backend="comfyui",
                model=res.get("workflow", "zimage_turbo"),
                seed=res.get("seed", seed),
                params={"style": style, "make_seamless": make_seamless},
            )
        return {"path": dst.relative_to(root).as_posix(), "seed": res.get("seed"), "workflow": res.get("workflow")}

    registry.register(
        ToolSpec(
            name="game_generate_tileset",
            description="Generate a seamless 2D TileSet texture via PanelFlow ArtEngine and log Prompt Lineage.",
            params={
                "type": "object",
                "required": ["subject", "rel_out_path"],
                "properties": {
                    "subject": {"type": "string", "minLength": 3, "maxLength": 1000},
                    "rel_out_path": {"type": "string", "minLength": 3, "maxLength": 300},
                    "style": {"type": "string", "maxLength": 64},
                    "seed": {"type": "integer"},
                    "make_seamless": {"type": "boolean"},
                    "template_id": {"type": "string", "maxLength": 36},
                },
            },
            func=game_generate_tileset,
        )
    )

    def game_generate_bgm(
        ctx: ToolContext,
        cue_id: str,
        rel_out_ogg: str,
        prompt: str,
        duration_sec: float = 48.0,
        bpm: int = 96,
        key_scale: str = "D Minor",
        seed: int = 777,
    ) -> dict:
        from engine.game_assets.pipeline import generate_game_music, master_game_audio  # noqa: PLC0415

        pid, root = _resolve_project_root(ctx)
        dst_ogg = resolve_game_path(root, rel_out_ogg, for_write=True)
        raw_wav = dst_ogg.with_suffix(".raw.wav")
        gen = generate_game_music(
            cue_id,
            raw_wav,
            prompt,
            duration_sec=duration_sec,
            bpm=bpm,
            key_scale=key_scale,
            seed=seed,
            make_loopable=True,
        )
        mastered = master_game_audio(raw_wav, dst_ogg, is_loop=True)
        if raw_wav.exists():
            raw_wav.unlink(missing_ok=True)
        with db_session.SessionLocal() as db:
            record_asset_lineage(
                db,
                project_id=pid,
                asset_path=dst_ogg.relative_to(root).as_posix(),
                asset_kind="bgm",
                rendered_prompt=prompt,
                role_id=ctx.agent_id,
                work_order_id=ctx.work_order_id,
                stage_key=ctx.stage_key,
                backend="ace_step",
                model=gen.get("model", "acestep-v15-sft"),
                seed=gen.get("seed", seed),
                params={"bpm": bpm, "key_scale": key_scale, "duration_sec": duration_sec},
            )
        return {"path": dst_ogg.relative_to(root).as_posix(), "master": mastered}

    registry.register(
        ToolSpec(
            name="game_generate_bgm",
            description="Generate and master a -14 LUFS seamless .ogg BGM loop via ACE-Step 1.5 SFT and log lineage.",
            params={
                "type": "object",
                "required": ["cue_id", "rel_out_ogg", "prompt"],
                "properties": {
                    "cue_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "rel_out_ogg": {"type": "string", "minLength": 3, "maxLength": 300},
                    "prompt": {"type": "string", "minLength": 5, "maxLength": 1000},
                    "duration_sec": {"type": "number", "minimum": 5.0, "maximum": 240.0},
                    "bpm": {"type": "integer", "minimum": 40, "maximum": 220},
                    "key_scale": {"type": "string", "maxLength": 32},
                    "seed": {"type": "integer"},
                },
            },
            func=game_generate_bgm,
        )
    )

    # ----- Company Org-Chart Consultation & Non-Copying Inspiration Research -----

    async def consult_agent(ctx: ToolContext, to_role: str, question: str, context: str = "") -> dict:
        from .hierarchy import consult_colleague  # noqa: PLC0415

        return await consult_colleague(
            sender_role=ctx.agent_id,
            to_role=to_role,
            question=question,
            context=context,
            channel_id=ctx.channel_id,
            work_order_id=ctx.work_order_id,
            stage_key=ctx.stage_key,
        )

    registry.register(
        ToolSpec(
            name="consult_agent",
            description="Ask a colleague, Senior Lead, Producer PM, or Game Director (CEO) a question synchronously and get their reply.",
            params={
                "type": "object",
                "required": ["to_role", "question"],
                "properties": {
                    "to_role": {"type": "string", "minLength": 2, "maxLength": 64},
                    "question": {"type": "string", "minLength": 4, "maxLength": 1500},
                    "context": {"type": "string", "maxLength": 2500},
                },
            },
            func=consult_agent,
            max_result_chars=4000,
        )
    )

    async def research_reference(
        ctx: ToolContext,
        topic: str,
        focus: str = "core loop, mechanics, pacing, boss encounters",
        save_rel_path: str = "docs/RESEARCH_NOTES.md",
    ) -> dict:
        from .hierarchy import research_game_inspiration  # noqa: PLC0415

        _, root = _resolve_project_root(ctx)
        return await research_game_inspiration(
            topic,
            focus=focus,
            project_root=root,
            save_rel_path=save_rel_path or None,
        )

    registry.register(
        ToolSpec(
            name="research_reference",
            description="Research public mechanics/pacing of an inspiration game (never copying IP/art/code) and save notes.",
            params={
                "type": "object",
                "required": ["topic"],
                "properties": {
                    "topic": {"type": "string", "minLength": 2, "maxLength": 300},
                    "focus": {"type": "string", "maxLength": 300},
                    "save_rel_path": {"type": "string", "maxLength": 300},
                },
            },
            func=research_reference,
            max_result_chars=4000,
        )
    )
    register_computer_use_tools(registry)


def register_computer_use_tools(registry: ToolRegistry) -> tuple[str, ...]:
    """Register token-efficient Windows UIA, Set-of-Mark, Win32 action, and PanelFlow direct control tools."""
    from engine.computer_use.desktop import (  # noqa: PLC0415
        capture_som_snapshot,
        execute_desktop_action,
        inspect_window_ui,
        list_windows,
    )
    from engine.computer_use.panelflow_bridge import PANELFLOW_ACTIONS, execute_panelflow_control  # noqa: PLC0415

    def _cu_windows(_ctx: ToolContext, filter_text: str = "", limit: int = 30) -> dict:
        wins = list_windows(filter_text=filter_text, limit=limit)
        return {"count": len(wins), "windows": wins}

    def _cu_inspect(_ctx: ToolContext, window_title: str = "", hwnd: int = 0, include_ocr: bool = False, max_elements: int = 50) -> dict:
        return inspect_window_ui(
            window_title=window_title,
            hwnd=(hwnd if hwnd > 0 else None),
            include_ocr=include_ocr,
            max_elements=max_elements,
        )

    def _cu_som(_ctx: ToolContext, window_title: str = "", hwnd: int = 0, max_dim: int = 1024, skip_if_unchanged: bool = True) -> dict:
        return capture_som_snapshot(
            window_title=window_title,
            hwnd=(hwnd if hwnd > 0 else None),
            max_dim=max_dim,
            skip_if_unchanged=skip_if_unchanged,
        )

    def _cu_act(
        _ctx: ToolContext,
        action: str,
        ref: str = "",
        window_title: str = "",
        hwnd: int = 0,
        x: int = -1,
        y: int = -1,
        text: str = "",
        keys: Optional[list] = None,
        delta: int = -240,
    ) -> dict:
        return execute_desktop_action(
            action=action,
            ref=ref,
            window_title=window_title,
            hwnd=(hwnd if hwnd > 0 else None),
            x=(x if x >= 0 else None),
            y=(y if y >= 0 else None),
            text=text,
            keys=keys,
            delta=delta,
        )

    def _pf_ctrl(_ctx: ToolContext, action: str, params: Optional[dict] = None) -> dict:
        return execute_panelflow_control(action, params)

    specs = (
        ToolSpec(
            "cu_list_windows",
            "List visible Windows desktop windows (0 vision tokens).",
            {"type": "object", "properties": {"filter_text": {"type": "string", "maxLength": 120}, "limit": {"type": "integer", "minimum": 1, "maximum": 80}}},
            _cu_windows,
            max_result_chars=3500,
        ),
        ToolSpec(
            "cu_inspect_ui",
            "Inspect window UI Automation tree as compact @e1/@e2 refs + optional WinRT OCR (saves ~85% vision tokens).",
            {"type": "object", "properties": {"window_title": {"type": "string", "maxLength": 200}, "hwnd": {"type": "integer", "minimum": 0}, "include_ocr": {"type": "boolean"}, "max_elements": {"type": "integer", "minimum": 1, "maximum": 100}}},
            _cu_inspect,
            max_result_chars=4000,
        ),
        ToolSpec(
            "cu_som_snapshot",
            "Capture downscaled Set-of-Mark [1][2] window image (auto-skips unchanged frames).",
            {"type": "object", "properties": {"window_title": {"type": "string", "maxLength": 200}, "hwnd": {"type": "integer", "minimum": 0}, "max_dim": {"type": "integer", "minimum": 384, "maximum": 1440}, "skip_if_unchanged": {"type": "boolean"}}},
            _cu_som,
            max_result_chars=3500,
        ),
        ToolSpec(
            "cu_act",
            "Execute desktop mouse/keyboard/window action by @e1/[1] ref or coordinates.",
            {
                "type": "object",
                "required": ["action"],
                "properties": {
                    "action": {"type": "string", "enum": ["focus_window", "click", "double_click", "right_click", "type_text", "hotkey", "scroll"]},
                    "ref": {"type": "string", "maxLength": 24},
                    "window_title": {"type": "string", "maxLength": 200},
                    "hwnd": {"type": "integer", "minimum": 0},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "text": {"type": "string", "maxLength": 1000},
                    "keys": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 20}},
                    "delta": {"type": "integer"},
                },
            },
            _cu_act,
        ),
        ToolSpec(
            "panelflow_control",
            "Directly control PanelFlow Studio subsystems (audio QA/mastering, prompts, projects, profiles) at 0 vision tokens.",
            {
                "type": "object",
                "required": ["action"],
                "properties": {
                    "action": {"type": "string", "enum": list(PANELFLOW_ACTIONS)},
                    "params": {"type": "object", "additionalProperties": True},
                },
            },
            _pf_ctrl,
            max_result_chars=4000,
        ),
    )
    for spec in specs:
        if registry.get(spec.name) is None:
            registry.register(spec)
    return tuple(s.name for s in specs)


def build_game_studio_registry(
    bus: MessageBus,
    *,
    bridge: Any = None,
    atlas_ask: Any = None,
    headless: Optional[GodotHeadlessRunner] = None,
    mcp_bridge: Optional[GodotMcpBridge] = None,
) -> ToolRegistry:
    """Build a complete ToolRegistry for the ``game_studio`` crew."""
    reg = build_default_registry(bus, bridge=bridge, atlas_ask=atlas_ask, crew_id="game_studio")
    register_game_studio_tools(reg, headless=headless, mcp_bridge=mcp_bridge)
    return reg


def build_ai_studio_agent_registry(
    bus: MessageBus,
    workspace_root: Path | str,
    *,
    bridge: Any = None,
    atlas_ask: Any = None,
    headless: Optional[GodotHeadlessRunner] = None,
    mcp_bridge: Optional[GodotMcpBridge] = None,
) -> tuple[ToolRegistry, tuple[str, ...]]:
    """Build a ToolRegistry scoped to ANY AI Studio workspace folder (Godot or general)."""
    root = Path(workspace_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    reg = build_default_registry(bus, bridge=bridge, atlas_ask=atlas_ask, crew_id=None)
    runner = headless or GodotHeadlessRunner()
    mcp = mcp_bridge or GodotMcpBridge()

    def _ws_list(_ctx: ToolContext, subdir: str = "", limit: int = 150) -> dict:
        files = list_workspace_files(root, subdir=subdir, limit=limit)
        return {"workspace": str(root), "count": len(files), "files": files}

    def _ws_read(_ctx: ToolContext, rel_path: str, start_line: int = 1, end_line: int = 0) -> dict:
        content = read_workspace_file(root, rel_path, max_chars=24000)
        if start_line > 1 or end_line > 0:
            lines = content.splitlines()
            s = max(1, int(start_line))
            e = len(lines) if int(end_line) <= 0 else min(len(lines), int(end_line))
            return {"path": rel_path, "start_line": s, "end_line": e, "content": "\n".join(lines[s - 1 : e])}
        return {"path": rel_path, "content": content}

    def _ws_write(_ctx: ToolContext, rel_path: str, content: str) -> dict:
        return write_workspace_file(root, rel_path, content)

    def _ws_batch_write(_ctx: ToolContext, files: list) -> dict:
        return batch_write_workspace_files(root, files)

    def _ws_patch(_ctx: ToolContext, rel_path: str, target: str, replacement: str) -> dict:
        return patch_workspace_file(root, rel_path, target, replacement)

    def _ws_mkdir(_ctx: ToolContext, rel_path: str) -> dict:
        return mkdir_workspace(root, rel_path)

    def _ws_move(_ctx: ToolContext, src_path: str, dst_path: str) -> dict:
        return move_workspace_path(root, src_path, dst_path)

    def _ws_delete(_ctx: ToolContext, rel_path: str, recursive: bool = False) -> dict:
        return delete_workspace_path(root, rel_path, recursive=recursive)

    def _ws_grep(_ctx: ToolContext, pattern: str, subdir: str = "", glob_ext: str = "", max_matches: int = 60) -> dict:
        return grep_workspace(root, pattern, subdir=subdir, glob_ext=glob_ext, max_matches=max_matches)

    def _ws_run(_ctx: ToolContext, command: str, timeout_s: int = 60) -> dict:
        return run_workspace_command(root, command, timeout_s=timeout_s)

    def _ws_git(ctx: ToolContext, message: str) -> dict:
        return git_checkpoint(root, f"[{ctx.agent_id}] {message}")

    def _mcp_servers(_ctx: ToolContext) -> dict:
        from engine.studio_team.mcp_client import BUILTIN_MCP_PRESETS, McpServerStore  # noqa: PLC0415

        store = McpServerStore()
        configured = store.list()
        presets = [{"id": k, **v} for k, v in BUILTIN_MCP_PRESETS.items() if k not in {c["id"] for c in configured}]
        return {"configured": configured, "builtin_presets": presets}

    async def _mcp_tools(_ctx: ToolContext, server_id: str) -> dict:
        from engine.studio_team.mcp_client import McpClientManager  # noqa: PLC0415

        return {"server_id": server_id, "tools": await McpClientManager().list_tools(server_id, workspace_dir=root)}

    async def _mcp_call(_ctx: ToolContext, server_id: str, tool_name: str, arguments: Optional[dict] = None) -> dict:
        from engine.studio_team.mcp_client import McpClientManager  # noqa: PLC0415

        return await McpClientManager().call_tool(server_id, tool_name, arguments or {}, workspace_dir=root)

    reg.register(ToolSpec("fs_list", "List files inside the workspace folder.", {"type": "object", "properties": {"subdir": {"type": "string", "maxLength": 200}, "limit": {"type": "integer", "minimum": 1, "maximum": 300}}}, _ws_list, max_result_chars=3500))
    reg.register(ToolSpec("fs_read", "Read a file inside the workspace folder.", {"type": "object", "required": ["rel_path"], "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}, "start_line": {"type": "integer", "minimum": 1}, "end_line": {"type": "integer", "minimum": 0}}}, _ws_read, max_result_chars=8000))
    reg.register(ToolSpec("fs_write", "Create parent folders and write/overwrite a file in the workspace (up to 64KB).", {"type": "object", "required": ["rel_path", "content"], "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}, "content": {"type": "string", "maxLength": 64000}}}, _ws_write))
    reg.register(ToolSpec("fs_batch_write", "Write up to 10 workspace files in ONE step to save tokens.", {"type": "object", "required": ["files"], "properties": {"files": {"type": "array", "maxItems": 10, "items": {"type": "object", "required": ["rel_path", "content"], "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}, "content": {"type": "string", "maxLength": 64000}}}}}}, _ws_batch_write))
    reg.register(ToolSpec("fs_patch", "Patch a unique snippet inside an existing workspace file.", {"type": "object", "required": ["rel_path", "target", "replacement"], "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}, "target": {"type": "string", "minLength": 1, "maxLength": 16000}, "replacement": {"type": "string", "maxLength": 16000}}}, _ws_patch))
    reg.register(ToolSpec("fs_mkdir", "Create a folder (and parents) inside the workspace.", {"type": "object", "required": ["rel_path"], "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}}}, _ws_mkdir))
    reg.register(ToolSpec("fs_move", "Move or rename a file or folder inside the workspace.", {"type": "object", "required": ["src_path", "dst_path"], "properties": {"src_path": {"type": "string", "minLength": 1, "maxLength": 300}, "dst_path": {"type": "string", "minLength": 1, "maxLength": 300}}}, _ws_move))
    reg.register(ToolSpec("fs_delete", "Delete a file or folder inside the workspace.", {"type": "object", "required": ["rel_path"], "properties": {"rel_path": {"type": "string", "minLength": 1, "maxLength": 300}, "recursive": {"type": "boolean"}}}, _ws_delete))
    reg.register(ToolSpec("fs_grep", "Search files inside the workspace for a regex or literal text.", {"type": "object", "required": ["pattern"], "properties": {"pattern": {"type": "string", "minLength": 1, "maxLength": 300}, "subdir": {"type": "string", "maxLength": 200}, "glob_ext": {"type": "string", "maxLength": 20}, "max_matches": {"type": "integer", "minimum": 1, "maximum": 200}}}, _ws_grep, max_result_chars=4000))
    reg.register(ToolSpec("run_shell", "Run an allowlisted command (python, pytest, git, godot, npm, node, uv, ffmpeg) inside the workspace.", {"type": "object", "required": ["command"], "properties": {"command": {"type": "string", "minLength": 2, "maxLength": 600}, "timeout_s": {"type": "integer", "minimum": 1, "maximum": 180}}}, _ws_run, max_result_chars=4000))
    reg.register(ToolSpec("git_checkpoint", "Stage and commit current workspace changes to Git.", {"type": "object", "required": ["message"], "properties": {"message": {"type": "string", "minLength": 2, "maxLength": 180}}}, _ws_git))
    reg.register(ToolSpec("mcp_list_servers", "List configured external MCP servers (filesystem, git, chromasprite, etc.).", {"type": "object", "properties": {}}, _mcp_servers, max_result_chars=3000))
    reg.register(ToolSpec("mcp_list_tools", "List tools exposed by an external MCP server.", {"type": "object", "required": ["server_id"], "properties": {"server_id": {"type": "string", "minLength": 1, "maxLength": 64}}}, _mcp_tools, max_result_chars=3500))
    reg.register(ToolSpec("mcp_call", "Call a tool on an external MCP server.", {"type": "object", "required": ["server_id", "tool_name"], "properties": {"server_id": {"type": "string", "minLength": 1, "maxLength": 64}, "tool_name": {"type": "string", "minLength": 1, "maxLength": 128}, "arguments": {"type": "object", "additionalProperties": True}}}, _mcp_call, max_result_chars=4000))

    async def _research_ws(_ctx: ToolContext, topic: str, focus: str = "mechanics, architecture, pacing", save_rel_path: str = "docs/RESEARCH_NOTES.md") -> dict:
        from .hierarchy import research_game_inspiration  # noqa: PLC0415

        return await research_game_inspiration(topic, focus=focus, project_root=root, save_rel_path=save_rel_path or None)

    reg.register(ToolSpec("research_reference", "Research public mechanics/design inspiration (strictly non-copying) and save notes.", {"type": "object", "required": ["topic"], "properties": {"topic": {"type": "string", "minLength": 2, "maxLength": 300}, "focus": {"type": "string", "maxLength": 300}, "save_rel_path": {"type": "string", "maxLength": 300}}}, _research_ws, max_result_chars=4000))

    cu_names = register_computer_use_tools(reg)

    tool_names: list[str] = [
        "fs_list", "fs_read", "fs_write", "fs_batch_write", "fs_patch", "fs_mkdir", "fs_move", "fs_delete", "fs_grep",
        "run_shell", "git_checkpoint", "mcp_list_servers", "mcp_list_tools", "mcp_call", "research_reference",
        "memory_search", "memory_get_capsule", *cu_names,
    ]
    if (root / "project.godot").exists():
        reg.register(ToolSpec("godot_parse_check", "Warm Godot class cache and check script parse errors.", {"type": "object", "properties": {}}, lambda _ctx: runner.warm_and_parse(root), max_result_chars=3500))
        reg.register(ToolSpec("godot_gut_tests", "Run headless Godot GUT tests.", {"type": "object", "properties": {}}, lambda _ctx: runner.run_gut_tests(root), max_result_chars=3500))
        reg.register(ToolSpec("godot_mcp_call", "Call a live godot-ai MCP tool on this Godot workspace.", {"type": "object", "required": ["tool_name"], "properties": {"tool_name": {"type": "string", "enum": list(SAFE_GODOT_MCP_TOOLS)}, "arguments": {"type": "object", "additionalProperties": True}}}, lambda _ctx, tool_name, arguments=None: mcp.call_tool(tool_name, arguments or {}, project_dir=root), max_result_chars=3500))
        tool_names.extend(["godot_parse_check", "godot_gut_tests", "godot_mcp_call"])

    return reg, tuple(tool_names)
