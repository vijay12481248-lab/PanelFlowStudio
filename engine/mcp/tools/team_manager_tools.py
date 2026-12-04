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
    "panelflow_researcher_start", "panelflow_researcher_reply", "panelflow_researcher_status",
    "panelflow_researcher_trace", "panelflow_researcher_approve",
    "panelflow_architect_start", "panelflow_architect_reply", "panelflow_architect_status",
    "panelflow_architect_trace", "panelflow_architect_approve",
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
    "8. Research Agent (#1): panelflow_researcher_start(concept, domain_type='video|game|android_app|web_app|software') "
    "-> panelflow_researcher_reply -> panelflow_researcher_approve.\n"
    "9. Architect Agent (#2): panelflow_architect_start(research_session_id) consumes Researcher's approved prompt & Memory Capsule, "
    "decomposes modules & ordered milestones via Council + local AI -> panelflow_architect_reply -> panelflow_architect_approve.\n"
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


def _compact_research_view(s: dict) -> dict:
    return {
        "session_id": s.get("session_id"),
        "status": s.get("status"),
        "domain_type": s.get("domain_type"),
        "round_num": s.get("round_num"),
        "hop_count": s.get("hop_count", 0),
        "consensus_status": s.get("consensus_status"),
        "council_roster": s.get("council_roster") or [],
        "decisions_summary": s.get("decisions_summary") or [],
        "open_questions": s.get("open_questions") or [],
        "copy_paste_prompt": s.get("copy_paste_prompt") or "",
        "trace_count": len(s.get("provenance_trace") or []),
        "thread_id": s.get("thread_id"),
    }


@registry.tool(
    name="panelflow_researcher_start",
    description=(
        "Start a token-lean Researcher Delegate session with an extensible AI Council "
        "(chatgpt, meta_ai, gemini, deepseek, qwen, claude, perplexity, grok). "
        "Members cross-question each other via Researcher and return open_questions + a compact copy_paste_prompt."
    ),
    input_schema={
        "type": "object",
        "required": ["concept"],
        "properties": {
            "concept": {"type": "string", "description": "Short project or video concept from the owner"},
            "domain_type": {"type": "string", "enum": ["video", "game", "android_app", "web_app", "software", "general"]},
            "target_platforms": {"type": "array", "items": {"type": "string"}},
            "providers": {"type": "array", "items": {"type": "string"}, "description": "Extensible list of council member IDs (e.g. chatgpt, meta_ai, gemini, deepseek, qwen)"},
            "max_hops": {"type": "integer", "minimum": 0, "maximum": 5, "default": 2},
            "project_id": {"type": "string"},
        },
    },
    domain="manager",
)
async def panelflow_researcher_start(
    concept: str,
    domain_type: str = "general",
    target_platforms: list[str] | None = None,
    providers: list[str] | None = None,
    max_hops: int = 2,
    project_id: str = "viral_researcher",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "concept": concept,
        "domain_type": domain_type,
        "target_platforms": target_platforms or [],
        "max_hops": max_hops,
        "project_id": project_id,
    }
    if providers:
        body["providers"] = providers
    out = await bridge.post("/api/team/autonomous/research/sessions", body)
    return _compact_research_view(out)


@registry.tool(
    name="panelflow_researcher_reply",
    description=(
        "Reply to Researcher Agent with owner answers or follow-up questions. "
        "Set ask_frontier=false for simple local updates, or true to route to targeted/all Council members."
    ),
    input_schema={
        "type": "object",
        "required": ["session_id", "message"],
        "properties": {
            "session_id": {"type": "string"},
            "message": {"type": "string"},
            "ask_frontier": {"type": "boolean", "default": True},
            "target_members": {"type": "array", "items": {"type": "string"}},
        },
    },
    domain="manager",
)
async def panelflow_researcher_reply(
    session_id: str,
    message: str,
    ask_frontier: bool = True,
    target_members: list[str] | None = None,
) -> dict[str, Any]:
    out = await bridge.post(
        f"/api/team/autonomous/research/sessions/{quote(str(session_id), safe='')}/reply",
        {"message": message, "ask_frontier": ask_frontier, "target_members": target_members},
    )
    return _compact_research_view(out)


@registry.tool(
    name="panelflow_researcher_status",
    description="Get compact current open_questions, decisions_summary, and copy_paste_prompt for a Researcher session.",
    input_schema={"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}}},
    domain="manager",
)
async def panelflow_researcher_status(session_id: str) -> dict[str, Any]:
    out = await bridge.get(f"/api/team/autonomous/research/sessions/{quote(str(session_id), safe='')}")
    return _compact_research_view(out)


@registry.tool(
    name="panelflow_researcher_trace",
    description="Inspect full Council delegation provenance (which member asked which member, msg_id, in_reply_to, timestamp).",
    input_schema={"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}}},
    domain="manager",
)
async def panelflow_researcher_trace(session_id: str) -> dict[str, Any]:
    return await bridge.get(f"/api/team/autonomous/research/sessions/{quote(str(session_id), safe='')}/trace")


@registry.tool(
    name="panelflow_researcher_approve",
    description="Give explicit final approval to lock the Researcher blueprint & copy_paste_prompt into Shared Memory and advance to next phase.",
    input_schema={
        "type": "object",
        "required": ["session_id"],
        "properties": {
            "session_id": {"type": "string"},
            "approved": {"type": "boolean", "default": True},
            "note": {"type": "string"},
            "override_reason": {"type": "string"},
        },
    },
    domain="manager",
)
async def panelflow_researcher_approve(
    session_id: str,
    approved: bool = True,
    note: str = "",
    override_reason: str = "",
) -> dict[str, Any]:
    out = await bridge.post(
        f"/api/team/autonomous/research/sessions/{quote(str(session_id), safe='')}/approve",
        {"approved": approved, "note": note, "override_reason": override_reason},
    )
    return _compact_research_view(out)


def _compact_architect_view(s: dict) -> dict:
    return {
        "session_id": s.get("session_id"),
        "research_session_id": s.get("research_session_id"),
        "status": s.get("status"),
        "domain_type": s.get("domain_type"),
        "round_num": s.get("round_num"),
        "hop_count": s.get("hop_count", 0),
        "consensus_status": s.get("consensus_status"),
        "council_roster": s.get("council_roster") or [],
        "inherited_decisions": s.get("inherited_decisions") or [],
        "modules": [
            {"module_id": m.get("module_id"), "name": m.get("name"), "path": m.get("path")}
            for m in (s.get("modules") or [])
        ],
        "milestones": [
            {
                "milestone_id": m.get("milestone_id"),
                "order": m.get("order"),
                "title": m.get("title"),
                "copy_paste_prompt": m.get("copy_paste_prompt"),
            }
            for m in (s.get("milestones") or [])
        ],
        "risk_register": s.get("risk_register") or [],
        "open_questions": s.get("open_questions") or [],
        "copy_paste_prompt": s.get("copy_paste_prompt") or "",
        "trace_count": len(s.get("provenance_trace") or []),
        "thread_id": s.get("thread_id"),
    }


@registry.tool(
    name="panelflow_architect_start",
    description=(
        "Start Agent #2 (Architect / Planner) consuming an approved Researcher session & Memory Capsule "
        "(or standalone approved_prompt). Produces modular architecture, ordered milestones & copy-paste prompts."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "research_session_id": {"type": "string", "description": "Session ID returned by panelflow_researcher_start/approve"},
            "approved_prompt": {"type": "string", "description": "Optional explicit prompt override or standalone prompt"},
            "providers": {"type": "array", "items": {"type": "string"}},
            "max_hops": {"type": "integer", "minimum": 0, "maximum": 5, "default": 2},
            "require_approved_research": {"type": "boolean", "default": True},
        },
    },
    domain="manager",
)
async def panelflow_architect_start(
    research_session_id: str | None = None,
    approved_prompt: str = "",
    providers: list[str] | None = None,
    max_hops: int = 2,
    require_approved_research: bool = True,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "research_session_id": research_session_id,
        "approved_prompt": approved_prompt,
        "max_hops": max_hops,
        "require_approved_research": require_approved_research,
    }
    if providers:
        body["providers"] = providers
    out = await bridge.post("/api/team/autonomous/architect/sessions", body)
    return _compact_architect_view(out)


@registry.tool(
    name="panelflow_architect_reply",
    description=(
        "Refine Architect milestones locally at $0 cost (ask_frontier=false) or route clarification/revisions "
        "back to targeted Council members (ask_frontier=true)."
    ),
    input_schema={
        "type": "object",
        "required": ["session_id", "message"],
        "properties": {
            "session_id": {"type": "string"},
            "message": {"type": "string"},
            "ask_frontier": {"type": "boolean", "default": True},
            "target_members": {"type": "array", "items": {"type": "string"}},
        },
    },
    domain="manager",
)
async def panelflow_architect_reply(
    session_id: str,
    message: str,
    ask_frontier: bool = True,
    target_members: list[str] | None = None,
) -> dict[str, Any]:
    out = await bridge.post(
        f"/api/team/autonomous/architect/sessions/{quote(str(session_id), safe='')}/reply",
        {"message": message, "ask_frontier": ask_frontier, "target_members": target_members},
    )
    return _compact_architect_view(out)


@registry.tool(
    name="panelflow_architect_status",
    description="Get compact modules, ordered milestones, open_questions & copy_paste_prompt for an Architect session.",
    input_schema={"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}}},
    domain="manager",
)
async def panelflow_architect_status(session_id: str) -> dict[str, Any]:
    out = await bridge.get(f"/api/team/autonomous/architect/sessions/{quote(str(session_id), safe='')}")
    return _compact_architect_view(out)


@registry.tool(
    name="panelflow_architect_trace",
    description="Inspect full Architect Council provenance trace (sender, recipient, msg_id, in_reply_to, timestamp).",
    input_schema={"type": "object", "required": ["session_id"], "properties": {"session_id": {"type": "string"}}},
    domain="manager",
)
async def panelflow_architect_trace(session_id: str) -> dict[str, Any]:
    return await bridge.get(f"/api/team/autonomous/architect/sessions/{quote(str(session_id), safe='')}/trace")


@registry.tool(
    name="panelflow_architect_approve",
    description="Give explicit final approval locking Architect modules & milestones into Shared Memory for execution.",
    input_schema={
        "type": "object",
        "required": ["session_id"],
        "properties": {
            "session_id": {"type": "string"},
            "approved": {"type": "boolean", "default": True},
            "note": {"type": "string"},
            "override_reason": {"type": "string"},
        },
    },
    domain="manager",
)
async def panelflow_architect_approve(
    session_id: str,
    approved: bool = True,
    note: str = "",
    override_reason: str = "",
) -> dict[str, Any]:
    out = await bridge.post(
        f"/api/team/autonomous/architect/sessions/{quote(str(session_id), safe='')}/approve",
        {"approved": approved, "note": note, "override_reason": override_reason},
    )
    return _compact_architect_view(out)
