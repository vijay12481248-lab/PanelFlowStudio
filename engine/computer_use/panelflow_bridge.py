"""Zero-Vision-Token Direct Control Bridge for PanelFlow Studio Features.

Allows agents to inspect and control PanelFlow Studio subsystems (Audio Studio, Prompt Vault,
Game Studio, AI Studio Profiles, Browser Bridge, and MCP Servers) directly via structured Python
calls instead of wasting GUI screenshot tokens clicking through PanelFlow's own UI.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from engine.config.settings import settings

PANELFLOW_ACTIONS = (
    "studio_status",
    "list_studio_profiles",
    "activate_studio_profile",
    "list_audio_capabilities",
    "audio_qa_file",
    "audio_master_file",
    "list_game_projects",
    "search_prompt_vault",
    "browser_bridge_tabs",
    "list_mcp_servers",
)


def _safe_audio_path(raw_path: str) -> Path:
    p = Path((raw_path or "").strip()).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"audio file not found: {raw_path}")
    return p


def execute_panelflow_control(action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Dispatch a structured PanelFlow Studio control command without screenshot/vision overhead."""
    act = (action or "").strip()
    args = params or {}
    if act not in PANELFLOW_ACTIONS:
        raise ValueError(f"unknown panelflow_control action {act!r}; expected one of {', '.join(PANELFLOW_ACTIONS)}")

    if act == "studio_status":
        from engine.game_studio.profiles import get_active_studio_profile, list_studio_profiles  # noqa: PLC0415
        from engine.game_studio.workspace import list_game_projects  # noqa: PLC0415
        from engine.studio_team.mcp_client import McpServerStore  # noqa: PLC0415

        bridge_tabs: list = []
        try:
            from engine.browser_bridge.registry import bridge_registry  # noqa: PLC0415

            bridge_tabs = bridge_registry.list_tabs()
        except Exception:
            pass
        return {
            "ok": True,
            "app_data_dir": str(settings.app_data_dir),
            "active_profile": get_active_studio_profile(),
            "profile_count": len(list_studio_profiles()),
            "game_projects_count": len(list_game_projects(limit=100)),
            "browser_bridge_tabs": len(bridge_tabs),
            "mcp_servers_configured": len(McpServerStore().list()),
        }

    if act == "list_studio_profiles":
        from engine.game_studio.profiles import get_active_studio_profile, list_studio_profiles  # noqa: PLC0415

        return {"ok": True, "active": get_active_studio_profile()["id"], "profiles": list_studio_profiles()}

    if act == "activate_studio_profile":
        from engine.game_studio.profiles import activate_studio_profile  # noqa: PLC0415

        pid = str(args.get("profile_id") or "").strip()
        if not pid:
            raise ValueError("params.profile_id is required")
        return {"ok": True, "profile": activate_studio_profile(pid)}

    if act == "list_audio_capabilities":
        return {
            "ok": True,
            "music_default": {
                "model": "acestep-v15-sft",
                "inference_steps": 50,
                "target_lufs": -14.0,
                "true_peak_max_db": -1.0,
                "loop_zero_cross_delta_max": 0.05,
                "sample_rate_hz": 44100,
            },
            "providers": [
                "MusicProvider (ACE-Step 1.5 SFT)",
                "FoleySynthProvider",
                "AmbientSynthProvider",
                "SfxrSynthProvider",
                "NarrationProvider (Qwen3-TTS / Kokoro / Edge-TTS)",
                "LocalBankProvider",
                "CC0PacksProvider",
            ],
        }

    if act == "audio_qa_file":
        from engine.audio.studio.loop import analyze_audio_quality  # noqa: PLC0415

        src = _safe_audio_path(str(args.get("file_path") or ""))
        return {"ok": True, "file": str(src), "qa": analyze_audio_quality(src)}

    if act == "audio_master_file":
        from engine.game_assets.pipeline import master_game_audio  # noqa: PLC0415

        src = _safe_audio_path(str(args.get("file_path") or ""))
        out_raw = str(args.get("out_path") or "").strip()
        out_p = Path(out_raw).expanduser().resolve() if out_raw else src.with_name(f"{src.stem}_mastered.ogg")
        res = master_game_audio(src, out_p, target_lufs=float(args.get("target_lufs", -14.0)))
        return {"ok": True, "out_path": str(out_p), "master": res}

    if act == "list_game_projects":
        from engine.game_studio.workspace import list_game_projects  # noqa: PLC0415

        return {"ok": True, "projects": list_game_projects(limit=int(args.get("limit", 30)))}

    if act == "search_prompt_vault":
        from engine.database import session as db_session  # noqa: PLC0415
        from engine.game_studio.prompts import ensure_starter_prompts, search_prompt_templates  # noqa: PLC0415

        q = str(args.get("query") or "").strip()
        with db_session.SessionLocal() as db:
            ensure_starter_prompts(db)
            hits = search_prompt_templates(db, q, limit=int(args.get("limit", 15)))
        return {"ok": True, "query": q, "templates": hits}

    if act == "browser_bridge_tabs":
        try:
            from engine.browser_bridge.registry import bridge_registry  # noqa: PLC0415

            tabs = bridge_registry.list_tabs()
            return {"ok": True, "count": len(tabs), "tabs": tabs}
        except Exception as exc:
            return {"ok": False, "error": type(exc).__name__, "tabs": []}

    if act == "list_mcp_servers":
        from engine.studio_team.mcp_client import BUILTIN_MCP_PRESETS, McpServerStore  # noqa: PLC0415

        return {"ok": True, "configured": McpServerStore().list(), "presets": BUILTIN_MCP_PRESETS}

    raise ValueError(f"unhandled action {act!r}")
