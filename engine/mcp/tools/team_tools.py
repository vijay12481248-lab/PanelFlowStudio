"""Studio Team MCP tools: ask the Atlas (the capability catalog) instead of carrying the manual in a prompt."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from engine.mcp.client_bridge import bridge
from engine.mcp.registry import registry
from engine.studio_team.defaults import ROLE_IDS


@registry.tool(
    name="panelflow_team_ask_atlas",
    description=(
        "Ask the Studio Team Atlas which PanelFlow capability to use and how: image and video models and workflows, audio, "
        "watermark removal, inspectors, YouTube upload. Returns only the few relevant entries (decision guides first) with "
        "measured numbers, licence status, the exact API/MCP calls and the source file of every claim. Read-only."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "The question in plain words, e.g. 'how do I remove a watermark'"},
            "role": {"type": "string", "enum": list(ROLE_IDS), "description": "Optional agent role; entries that role owns rank higher"},
            "k": {"type": "integer", "description": "How many entries to return (1-10, default 4)"},
        },
        "required": ["question"],
    },
    domain="team",
)
async def panelflow_team_ask_atlas(question: str, role: str | None = None, k: int = 4) -> dict[str, Any]:
    params = {"q": question, "k": int(k)}
    if role:
        params["role"] = role
    return await bridge.get("/api/team/atlas/ask?" + urlencode(params))
