"""Generic Model Context Protocol (MCP) Client Manager for PanelFlow Studio Agents.

Connects PanelFlow's ToolRegistry to any user-configured stdio MCP server
(e.g. ``@modelcontextprotocol/server-filesystem``, ``@modelcontextprotocol/server-git``,
``godot-ai``, ``chromasprite``, ``hermes``, etc.) using the ``mcp`` Python SDK.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from engine.config.settings import settings

BUILTIN_MCP_PRESETS: Dict[str, Dict[str, Any]] = {
    "filesystem": {
        "id": "filesystem",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", "{workspace_dir}"],
        "description": "Official MCP filesystem server scoped to the workspace directory.",
        "enabled": False,
    },
    "git": {
        "id": "git",
        "command": "uvx",
        "args": ["mcp-server-git", "--repository", "{workspace_dir}"],
        "description": "Official MCP Git server for repo inspection, diffs, and history.",
        "enabled": False,
    },
    "windows_mcp": {
        "id": "windows_mcp",
        "command": "uvx",
        "args": ["windows-mcp"],
        "description": "CursorTouch/Windows-MCP (MIT): native Windows UI Automation tree & desktop control.",
        "enabled": False,
    },
    "playwright": {
        "id": "playwright",
        "command": "npx",
        "args": ["-y", "@playwright/mcp@latest"],
        "description": "Microsoft Playwright MCP (Apache-2.0): accessibility-tree browser/Tauri UI automation.",
        "enabled": False,
    },
}


class McpServerStore:
    """Persists configured external MCP servers under app_data_dir/config/mcp_servers.json."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self._path = config_path or (Path(settings.app_data_dir) / "config" / "mcp_servers.json")

    def _read(self) -> Dict[str, Dict[str, Any]]:
        if not self._path.is_file():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: Dict[str, Dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def list(self) -> List[Dict[str, Any]]:
        data = self._read()
        out = [{"id": k, **v} for k, v in data.items()]
        out.sort(key=lambda x: x["id"])
        return out

    def get(self, server_id: str) -> Optional[Dict[str, Any]]:
        row = self._read().get(server_id)
        return {"id": server_id, **row} if row else None

    def upsert(
        self,
        server_id: str,
        *,
        command: str,
        args: Optional[List[str]] = None,
        env: Optional[Dict[str, str]] = None,
        description: str = "",
        enabled: bool = True,
    ) -> Dict[str, Any]:
        sid = (server_id or "").strip()
        if not sid:
            raise ValueError("server_id must not be empty")
        cmd = (command or "").strip()
        if not cmd:
            raise ValueError("command must not be empty")
        data = self._read()
        entry = {
            "command": cmd,
            "args": list(args or []),
            "env": dict(env or {}),
            "description": description.strip(),
            "enabled": bool(enabled),
        }
        data[sid] = entry
        self._write(data)
        return {"id": sid, **entry}

    def delete(self, server_id: str) -> bool:
        data = self._read()
        if server_id not in data:
            return False
        del data[server_id]
        self._write(data)
        return True


class McpClientManager:
    """Stateless stdio MCP caller (plus test caller injection hook)."""

    def __init__(
        self,
        store: Optional[McpServerStore] = None,
        caller: Optional[Callable[[str, str, Dict[str, Any], Optional[Path]], Any]] = None,
    ) -> None:
        self._store = store or McpServerStore()
        self._caller = caller

    def _resolve_server(self, server_id: str, workspace_dir: Optional[Path | str] = None) -> Dict[str, Any]:
        cfg = self._store.get(server_id)
        if cfg is None:
            preset = BUILTIN_MCP_PRESETS.get(server_id)
            if preset is None:
                raise KeyError(f"MCP server {server_id!r} is not configured")
            cfg = dict(preset)
        if cfg.get("enabled") is False and server_id not in self._store._read():
            raise ValueError(f"MCP preset {server_id!r} is disabled; enable it via /api/ai-studio/mcp-servers")
        ws = str(Path(workspace_dir).resolve()) if workspace_dir else str(Path.cwd())
        resolved_args = [str(a).replace("{workspace_dir}", ws) for a in (cfg.get("args") or [])]
        cfg["args"] = resolved_args
        return cfg

    async def list_tools(
        self,
        server_id: str,
        *,
        workspace_dir: Optional[Path | str] = None,
    ) -> List[Dict[str, Any]]:
        if self._caller is not None:
            ws = Path(workspace_dir).resolve() if workspace_dir else None
            raw = self._caller(server_id, "__list_tools__", {}, ws)
            return list(raw) if isinstance(raw, list) else []

        cfg = self._resolve_server(server_id, workspace_dir)
        from mcp import ClientSession, StdioServerParameters  # noqa: PLC0415
        from mcp.client.stdio import stdio_client  # noqa: PLC0415

        env = dict(os.environ)
        env.update({str(k): str(v) for k, v in (cfg.get("env") or {}).items()})
        params = StdioServerParameters(
            command=cfg["command"],
            args=cfg["args"],
            cwd=str(Path(workspace_dir).resolve()) if workspace_dir else None,
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                resp = await session.list_tools()
                return [
                    {
                        "name": t.name,
                        "description": getattr(t, "description", "") or "",
                    }
                    for t in (getattr(resp, "tools", []) or [])
                ]

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        workspace_dir: Optional[Path | str] = None,
    ) -> Dict[str, Any]:
        ws = Path(workspace_dir).resolve() if workspace_dir else None
        payload = dict(arguments or {})
        if self._caller is not None:
            raw = self._caller(server_id, tool_name, payload, ws)
            return raw if isinstance(raw, dict) else {"result": raw}

        cfg = self._resolve_server(server_id, ws)
        from mcp import ClientSession, StdioServerParameters  # noqa: PLC0415
        from mcp.client.stdio import stdio_client  # noqa: PLC0415

        env = dict(os.environ)
        env.update({str(k): str(v) for k, v in (cfg.get("env") or {}).items()})
        params = StdioServerParameters(
            command=cfg["command"],
            args=cfg["args"],
            cwd=str(ws) if ws else None,
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, payload)
                texts: List[str] = []
                for item in getattr(result, "content", []) or []:
                    if getattr(item, "type", "") == "text":
                        texts.append(getattr(item, "text", ""))
                joined = "\n".join(texts).strip()
                parsed: Any = None
                if joined:
                    try:
                        parsed = json.loads(joined)
                    except ValueError:
                        parsed = None
                return {
                    "server": server_id,
                    "tool": tool_name,
                    "is_error": bool(getattr(result, "isError", False)),
                    "data": parsed if parsed is not None else joined,
                }
