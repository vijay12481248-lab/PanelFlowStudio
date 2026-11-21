"""Studio Team `manager` MCP profile: eight small tools for an outside client (Claude Code, Antigravity) acting for the owner.

Thin wrappers over the manager HTTP API through the shared bridge. Descriptions and results are kept small on purpose: the point of
the profile is to spend few frontier tokens. Approving is allowed (owner decision 2026-11-20) and every decision records
``mcp:<client name>`` as its source; keep this client's own permission prompt ON for `panelflow_team_approve` / `_reject`.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote, urlencode

from engine.mcp import client_context
from engine.mcp.client_bridge import bridge
from engine.mcp.registry import registry

MANAGER_TOOLS = (
    "panelflow_team_submit_brief", "panelflow_team_status", "panelflow_team_inbox", "panelflow_team_approve",
    "panelflow_team_reject", "panelflow_team_ask_atlas", "panelflow_team_providers", "panelflow_team_guide",
)
MAX_TEXT = 240

GUIDE = (
    "Studio Team manual (short). You act for the owner; the crew makes the video.\n"
    "1. panelflow_team_submit_brief(channel_id, topic, brief?, budget_usd?) queues one Short. Get channel ids from panelflow_team_status.\n"
    "2. panelflow_team_status() lists briefs and how many inbox cards wait; with brief_id it shows the stage board.\n"
    "3. panelflow_team_inbox() lists pending cards; with card_id it shows one card's gate evidence and blockers.\n"
    "4. panelflow_team_approve / _reject decide a card. READ the card first. Risky kinds (requires_human_prompt) must stay on your "
    "permission prompt: model_download, spend_over_budget, code_fix, public_publish, made_for_kids, licence_question. Those last three "
    "need owner_statement = the OWNER's own words, never yours; ask the owner in chat and pass what they said.\n"
    "5. A finished_video card cannot be approved while a gate is open or a licence_question is pending. Only the owner overrides a gate (desktop).\n"
    "6. panelflow_team_ask_atlas(question) answers 'which model/workflow/tool' from the catalog; ask it instead of reading docs.\n"
    "7. panelflow_team_providers() shows brains and keys (has_key only). Keys are set in the desktop app, never through you.\n"
    "Never upload or publish: private upload is a separate owner action. Do not approve cards you have not read."
)


def _short(value: Any, n: int = MAX_TEXT) -> Any:
    if isinstance(value, str) and len(value) > n:
        return value[: n - 1] + "…"
    return value


def _card_line(c: dict) -> dict:
    keep = {k: c.get(k) for k in ("id", "kind", "title", "state", "work_order_id", "requires_human_prompt", "ready_effective", "blockers")}
    keep["title"] = _short(keep["title"], 120)
    return {k: v for k, v in keep.items() if v not in (None, [], False) or k in ("id", "kind", "state")}


@registry.tool(
    name="panelflow_team_submit_brief",
    description="Queue one Short for a channel. The crew writes the script, draws, voices, edits and reviews it; nothing is published.",
    input_schema={"type": "object", "properties": {
        "channel_id": {"type": "string"}, "topic": {"type": "string", "description": "3-200 characters"},
        "brief": {"type": "string", "description": "optional extra direction"}, "budget_usd": {"type": "number"}},
        "required": ["channel_id", "topic"]},
    domain="manager",
)
async def panelflow_team_submit_brief(channel_id: str, topic: str, brief: str = "", budget_usd: float = 0.0) -> dict[str, Any]:
    out = await bridge.post("/api/team/briefs", {"channel_id": channel_id, "format": "short_stickman", "topic": topic, "brief": brief,
                                                 "budget_usd": budget_usd})
    return {"brief_id": out.get("id"), "status": out.get("status"), "job_id": out.get("job_id")}


@registry.tool(
    name="panelflow_team_status",
    description="Without brief_id: channels, recent briefs and the number of pending inbox cards. With brief_id: that brief's stage board.",
    input_schema={"type": "object", "properties": {"brief_id": {"type": "string"}}},
    domain="manager",
)
async def panelflow_team_status(brief_id: str | None = None) -> dict[str, Any]:
    if brief_id:
        b = await bridge.get(f"/api/team/briefs/{quote(str(brief_id), safe='')}")
        return {"id": b["id"], "status": b["status"], "progress": b["progress"], "topic": b.get("topic"), "error": _short(b.get("error")),
                "stages": [f"{s['key']}:{s['status']}" + (f" ({_short(s['error'], 80)})" if s.get("error") else "") for s in b["stages"]],
                "cards": [f"#{c['id']} {c['kind']} {c['state']}" for c in b["cards"]]}
    briefs = await bridge.get("/api/team/briefs?limit=8")
    channels = await bridge.get("/api/team/channels")
    inbox = await bridge.get("/api/team/inbox")
    return {"channels": [{"id": c["id"], "name": c["name"]} for c in channels], "pending_cards": len(inbox),
            "briefs": [f"{b['id']} {b['status']} {b['progress']} {_short(b.get('topic') or '', 60)}" for b in briefs]}


@registry.tool(
    name="panelflow_team_inbox",
    description="Pending approval cards (id, kind, title, blockers). With card_id: that card's evidence (gate results, redo advice).",
    input_schema={"type": "object", "properties": {"card_id": {"type": "integer"}}},
    domain="manager",
)
async def panelflow_team_inbox(card_id: int | None = None) -> dict[str, Any]:
    if card_id is None:
        return {"cards": [_card_line(c) for c in await bridge.get("/api/team/inbox")]}
    c = await bridge.get(f"/api/team/inbox/{int(card_id)}")
    payload = c.get("payload") or {}
    out = _card_line(c)
    out["requested_by"] = c.get("requested_by")
    if "gates" in payload:
        out["gates"] = [f"{g['gate_id']}: {g['status']} - {_short(g.get('summary', ''), 160)}" for g in payload["gates"]]
        out["overrides"] = [o.get("gate_id") for o in payload.get("overrides", [])]
    else:
        out["details"] = _short(json.dumps(payload, ensure_ascii=False), 700)
    return out


async def _decide(card_id: int, decision: str, owner_statement: str | None, note: str | None) -> dict[str, Any]:
    body: dict[str, Any] = {"decision": decision, "client": client_context.source()}
    if owner_statement:
        body["owner_statement"] = owner_statement
    if note:
        body["note"] = note
    c = await bridge.post(f"/api/team/inbox/{int(card_id)}/decide", body)
    return {"id": c["id"], "kind": c["kind"], "state": c["state"], "decision_source": c.get("decision_source")}


_DECIDE_PROPS = {"card_id": {"type": "integer"}, "owner_statement": {"type": "string", "description": "the OWNER's own words; needed for public_publish, made_for_kids, licence_question"},
                 "note": {"type": "string"}}


@registry.tool(
    name="panelflow_team_approve",
    description=("Approve one inbox card. RISKY kinds (requires_human_prompt) need the owner's say-so: keep your permission prompt on and pass "
                 "owner_statement with what the owner told you."),
    input_schema={"type": "object", "properties": _DECIDE_PROPS, "required": ["card_id"]},
    domain="manager",
)
async def panelflow_team_approve(card_id: int, owner_statement: str | None = None, note: str | None = None) -> dict[str, Any]:
    return await _decide(card_id, "approved", owner_statement, note)


@registry.tool(
    name="panelflow_team_reject",
    description="Reject one inbox card (for made_for_kids a rejection is the declaration 'not made for kids' and needs owner_statement).",
    input_schema={"type": "object", "properties": _DECIDE_PROPS, "required": ["card_id"]},
    domain="manager",
)
async def panelflow_team_reject(card_id: int, owner_statement: str | None = None, note: str | None = None) -> dict[str, Any]:
    return await _decide(card_id, "rejected", owner_statement, note)


@registry.tool(
    name="panelflow_team_providers",
    description="Brain providers (endpoint, models, has_key yes/no) and which brain each crew role uses. Never returns a key.",
    input_schema={"type": "object", "properties": {}},
    domain="manager",
)
async def panelflow_team_providers() -> dict[str, Any]:
    providers = await bridge.get("/api/team/providers")
    agents = await bridge.get("/api/team/agents")
    return {"providers": [{k: p.get(k) for k in ("provider_id", "kind", "models", "local", "has_key")} for p in providers],
            "roles": {a["role"]: (f"{a['brain']['backend']}:{a['brain']['model']}" if a.get("brain") else None) for a in agents}}


@registry.tool(
    name="panelflow_team_guide",
    description="A short operating manual for acting as the Studio Team's manager. Read it once.",
    input_schema={"type": "object", "properties": {}},
    domain="manager",
)
async def panelflow_team_guide() -> str:
    return GUIDE
