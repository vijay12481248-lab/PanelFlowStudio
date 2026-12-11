"""Godot 4.7+ Control Framework: headless CLI runner + live godot-ai MCP client bridge."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


def find_godot_binary(*, console: bool = True) -> Optional[str]:
    """Find installed Godot 4.7+ binary on PATH (preferring console executable for headless runs)."""
    candidates = (
        ["Godot_v4.7.2-stable_win64_console.exe", "godot.cmd", "godot", "Godot_v4.7.2-stable_win64.exe"]
        if console
        else ["Godot_v4.7.2-stable_win64.exe", "godot.cmd", "godot", "Godot_v4.7.2-stable_win64_console.exe"]
    )
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    return None


class GodotHeadlessRunner:
    """Runs official Godot headless parse/cache checks, GUT test suites, toolkit checks, and exports."""

    def __init__(self, binary: Optional[str] = None):
        self._binary = binary

    def _exe(self, *, console: bool = True) -> str:
        exe = self._binary or find_godot_binary(console=console)
        if not exe:
            raise FileNotFoundError("Godot 4 executable not found on PATH")
        return exe

    def _run(self, cmd: List[str], cwd: Path, timeout_s: int) -> Dict[str, Any]:
        started = time.monotonic()
        done = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            timeout=timeout_s,
        )
        return {
            "ok": done.returncode == 0,
            "returncode": done.returncode,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "stdout": (done.stdout or "")[-6000:],
            "stderr": (done.stderr or "")[-4000:],
        }

    def warm_and_parse(self, project_dir: Path | str, timeout_s: int = 90) -> Dict[str, Any]:
        root = Path(project_dir).resolve()
        exe = self._exe(console=True)
        return self._run([exe, "--headless", "--editor", "--quit", "--path", str(root)], root, timeout_s)

    def run_gut_tests(self, project_dir: Path | str, timeout_s: int = 180) -> Dict[str, Any]:
        root = Path(project_dir).resolve()
        if not (root / "addons" / "gut" / "gut_cmdln.gd").exists():
            return {"ok": False, "returncode": 1, "duration_ms": 0, "stdout": "", "stderr": "addons/gut/gut_cmdln.gd missing"}
        exe = self._exe(console=True)
        return self._run(
            [exe, "--headless", "-s", "addons/gut/gut_cmdln.gd", "-gdir=res://tests", "-ginclude_subdirs", "-gexit"],
            root,
            timeout_s,
        )

    def run_validate_toolkit(self, project_dir: Path | str, timeout_s: int = 60) -> Dict[str, Any]:
        root = Path(project_dir).resolve()
        script = root / "tools" / "validate_toolkit.py"
        if not script.exists():
            return {"ok": True, "returncode": 0, "duration_ms": 0, "stdout": "no tools/validate_toolkit.py", "stderr": ""}
        return self._run([sys.executable, str(script)], root, timeout_s)

    def export_build(self, project_dir: Path | str, preset_name: str, out_path: Path | str, timeout_s: int = 300) -> Dict[str, Any]:
        root = Path(project_dir).resolve()
        exe = self._exe(console=True)
        out = Path(out_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        return self._run([exe, "--headless", "--export-release", preset_name, str(out), "--path", str(root)], root, timeout_s)

    def launch_editor(self, project_dir: Path | str) -> Dict[str, Any]:
        root = Path(project_dir).resolve()
        exe = self._exe(console=False)
        proc = subprocess.Popen(
            [exe, "--editor", "--path", str(root)],
            cwd=str(root),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"launched": True, "pid": proc.pid, "project_dir": str(root)}


# Safe subset of godot-ai MCP tools exposed to agents.
SAFE_GODOT_MCP_TOOLS = (
    "editor_state",
    "scene_get_hierarchy",
    "scene_open",
    "scene_save",
    "scene_manage",
    "node_get_properties",
    "node_create",
    "node_set_property",
    "node_find",
    "node_manage",
    "script_create",
    "script_patch",
    "script_attach",
    "script_manage",
    "resource_manage",
    "batch_execute",
    "animation_create",
    "animation_manage",
    "tilemap_manage",
    "tileset_manage",
    "ui_manage",
    "theme_manage",
    "camera_manage",
    "audio_manage",
    "input_map_manage",
    "autoload_manage",
    "signal_manage",
    "project_run",
    "game_manage",
    "editor_screenshot",
    "logs_read",
    "test_run",
)


class GodotMcpBridge:
    """Connects PanelFlow's Python engine directly to the live Godot Editor via ``godot-ai`` MCP."""

    def __init__(
        self,
        command: str = "uv",
        args: Optional[List[str]] = None,
        caller: Optional[Callable[[str, Dict[str, Any], Optional[Path]], Any]] = None,
    ):
        self._command = command
        self._args = list(args) if args is not None else [
            "tool", "run", "--from", "godot-ai==4.5.3", "godot-ai", "attach", "--disable-telemetry"
        ]
        self._caller = caller

    async def call_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        project_dir: Optional[Path | str] = None,
    ) -> Dict[str, Any]:
        if tool_name not in SAFE_GODOT_MCP_TOOLS:
            raise ValueError(f"godot MCP tool {tool_name!r} is not in SAFE_GODOT_MCP_TOOLS")
        proj = Path(project_dir).resolve() if project_dir else None
        payload_args = dict(arguments or {})
        if self._caller is not None:
            raw = self._caller(tool_name, payload_args, proj)
            return raw if isinstance(raw, dict) else {"result": raw}

        from mcp import ClientSession, StdioServerParameters  # noqa: PLC0415
        from mcp.client.stdio import stdio_client  # noqa: PLC0415

        params = StdioServerParameters(
            command=self._command,
            args=self._args,
            cwd=str(proj) if proj else None,
            env=dict(os.environ),
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, payload_args)
                return self._normalize_mcp_result(tool_name, result, proj)

    def _normalize_mcp_result(
        self, tool_name: str, result: Any, project_dir: Optional[Path]
    ) -> Dict[str, Any]:
        texts: List[str] = []
        saved_images: List[str] = []
        for item in getattr(result, "content", []) or []:
            kind = getattr(item, "type", "")
            if kind == "text":
                texts.append(getattr(item, "text", ""))
            elif kind == "image" and project_dir is not None:
                data_b64 = getattr(item, "data", "")
                if data_b64:
                    shot_dir = project_dir / ".panelflow" / "screenshots"
                    shot_dir.mkdir(parents=True, exist_ok=True)
                    shot_path = shot_dir / f"{tool_name}_{int(time.time() * 1000)}.png"
                    shot_path.write_bytes(base64.b64decode(data_b64))
                    saved_images.append(shot_path.relative_to(project_dir).as_posix())
        parsed_json: Any = None
        joined = "\n".join(texts).strip()
        if joined:
            try:
                parsed_json = json.loads(joined)
            except ValueError:
                parsed_json = None
        return {
            "is_error": bool(getattr(result, "isError", False)),
            "data": parsed_json if parsed_json is not None else joined,
            "screenshots": saved_images,
        }
