"""Company Org Chart, Synchronous Agent Consultation, Originality-First Research, and Morning Reports."""
from __future__ import annotations

import contextvars
import html
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from engine.studio_team.bus import MessageBus

log = logging.getLogger("panelflow.game_studio.hierarchy")

# Org hierarchy: Junior/Specialist (L1) -> Senior Lead (L2) -> Manager (L3) -> CEO (L4)
ORG_CHART: Dict[str, Dict[str, Any]] = {
    "game_director": {"level": 4, "rank": "CEO / Creative Director", "reports_to": None},
    "producer_pm": {"level": 3, "rank": "Manager / Producer PM", "reports_to": "game_director"},
    "godot_architect": {"level": 2, "rank": "Senior Engineering Lead", "reports_to": "producer_pm"},
    "level_designer": {"level": 2, "rank": "Senior Game & Level Lead", "reports_to": "producer_pm"},
    "art_vfx_director": {"level": 2, "rank": "Senior Art & VFX Lead", "reports_to": "producer_pm"},
    "audio_designer": {"level": 2, "rank": "Audio Lead", "reports_to": "producer_pm"},
    "narrative_writer": {"level": 1, "rank": "Narrative & Dialogue Specialist", "reports_to": "level_designer"},
    "godot_gameplay_dev": {"level": 1, "rank": "Junior/Mid Gameplay Dev", "reports_to": "godot_architect"},
    "godot_world_ai_dev": {"level": 1, "rank": "Junior/Mid World & AI Dev", "reports_to": "godot_architect"},
    "godot_build_dev": {"level": 1, "rank": "Build & Performance Dev", "reports_to": "godot_architect"},
    "qa_verifier": {"level": 1, "rank": "QA & Compliance Verifier", "reports_to": "producer_pm"},
    "release_manager": {"level": 1, "rank": "Release & Monetization Lead", "reports_to": "producer_pm"},
}

MAX_CONSULT_DEPTH = 4
_ACTIVE_CONSULT_CHAIN: contextvars.ContextVar[Tuple[str, ...]] = contextvars.ContextVar(
    "panelflow_consult_chain", default=()
)
_ACTIVE_RUNTIME_CONTEXT: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar(
    "panelflow_active_rt_ctx", default=None
)


def set_active_runtime_context(ctx_dict: Optional[Dict[str, Any]]) -> contextvars.Token:
    return _ACTIVE_RUNTIME_CONTEXT.set(ctx_dict)


def reset_active_runtime_context(token: contextvars.Token) -> None:
    _ACTIVE_RUNTIME_CONTEXT.reset(token)


def escalation_chain(role: str) -> List[str]:
    """Return the upward management chain for ``role`` (e.g. dev -> architect -> producer_pm -> game_director)."""
    chain: List[str] = []
    seen = {role}
    cur = ORG_CHART.get(role, {}).get("reports_to")
    while cur and cur not in seen:
        chain.append(cur)
        seen.add(cur)
        cur = ORG_CHART.get(cur, {}).get("reports_to")
    return chain


async def consult_colleague(
    *,
    sender_role: str,
    to_role: str,
    question: str,
    context: str = "",
    channel_id: str,
    work_order_id: Optional[str] = None,
    stage_key: Optional[str] = None,
    bus: Optional[MessageBus] = None,
    router: Any = None,
    registry: Any = None,
    agents: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Synchronously ask a Senior/Manager/CEO/peer agent mid-task and get their reply back.

    Records both the question and answer on ``MessageBus`` so the full Junior -> Senior -> Manager -> CEO
    thread is observable in the studio comms log. Guards against cycles and deep recursion.
    """
    if to_role == sender_role:
        raise ValueError("cannot consult yourself")
    chain = _ACTIVE_CONSULT_CHAIN.get()
    if len(chain) >= MAX_CONSULT_DEPTH:
        return {
            "answered": False,
            "error": f"consult recursion limit ({MAX_CONSULT_DEPTH}) reached; summarize your best technical judgement",
        }
    if to_role in chain:
        return {
            "answered": False,
            "error": f"circular consultation detected ({' -> '.join(chain)} -> {to_role})",
        }

    rt_bundle = _ACTIVE_RUNTIME_CONTEXT.get() or {}
    eff_bus = bus or rt_bundle.get("bus") or MessageBus()
    eff_router = router or rt_bundle.get("router")
    eff_registry = registry or rt_bundle.get("registry")
    eff_agents = agents or rt_bundle.get("agents")

    q_id = eff_bus.send(
        kind="question",
        sender=sender_role,
        recipient=to_role,
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key=stage_key,
        subject=f"Consult from {sender_role}: {question[:110]}",
        body={"question": question[:1500], "context": context[:2500]},
    )

    if eff_router is None or eff_registry is None or eff_agents is None:
        return {
            "answered": False,
            "message_id": q_id,
            "note": f"Question logged to {to_role} on MessageBus (no live runtime bound).",
        }

    from engine.studio_team.runtime import AgentRuntime  # noqa: PLC0415

    target_info = ORG_CHART.get(to_role, {})
    sup = target_info.get("reports_to")
    sup_hint = f" If you still need executive sign-off, you may consult `{sup}`." if sup else " You are at the top of the studio org chart."
    consult_task = (
        f"INTERNAL STUDIO CONSULTATION from `{sender_role}` ({ORG_CHART.get(sender_role, {}).get('rank', sender_role)}).\n"
        f"Your role: {to_role} ({target_info.get('rank', to_role)}).{sup_hint}\n"
        f"Question: {question}\n"
        f"Context:\n{context[:2500]}\n\n"
        "Inspect workspace files if helpful (read-only/lookup), give concrete actionable engineering/design guidance, "
        "and answer concisely."
    )

    next_chain = (*chain, sender_role, to_role)
    tok = _ACTIVE_CONSULT_CHAIN.set(next_chain)
    rt_tok = set_active_runtime_context(
        {"bus": eff_bus, "router": eff_router, "registry": eff_registry, "agents": eff_agents}
    )
    try:
        sub_rt = AgentRuntime(eff_router, eff_registry, agents=eff_agents, bus=eff_bus, default_max_steps=4)
        consult_tools = ("game_list_files", "game_read_file", "game_grep", "consult_agent", "send_message")
        res = await sub_rt.run(
            to_role,
            consult_task,
            channel_id=channel_id,
            work_order_id=work_order_id,
            stage_key=stage_key,
            brief_id=work_order_id,
            max_steps=4,
            max_tokens=900,
            tools_override=consult_tools,
            compact_tools=True,
            keep_full_steps=2,
        )
    finally:
        reset_active_runtime_context(rt_tok)
        _ACTIVE_CONSULT_CHAIN.reset(tok)

    answer_text = str(res.result or res.error or f"({to_role} ended with status={res.status})").strip()
    r_id = eff_bus.send(
        kind="result",
        sender=to_role,
        recipient=sender_role,
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key=stage_key,
        subject=f"Reply to {sender_role}",
        body={"reply": answer_text[:3000], "status": res.status},
        in_reply_to=q_id,
    )
    return {
        "answered": res.status == "final",
        "from_role": to_role,
        "from_rank": target_info.get("rank", to_role),
        "question_msg_id": q_id,
        "reply_msg_id": r_id,
        "reply": answer_text[:3500],
    }


def _strip_tags(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    clean = html.unescape(clean)
    return re.sub(r"\s+", " ", clean).strip()


async def research_game_inspiration(
    topic: str,
    *,
    focus: str = "core loop, mechanics, pacing, boss encounters",
    project_root: Optional[Path] = None,
    save_rel_path: Optional[str] = None,
    fetcher: Optional[Any] = None,
) -> Dict[str, Any]:
    """Research public game mechanics/patterns via web instant answers + search, enforcing strict original-IP non-copying rules."""
    clean_topic = (topic or "").strip()
    if not clean_topic:
        raise ValueError("topic is required")

    snippets: List[Dict[str, str]] = []
    web_used = False

    if fetcher is not None:
        raw_hits = fetcher(clean_topic)
        if isinstance(raw_hits, list):
            for h in raw_hits[:6]:
                snippets.append({"title": str(h.get("title", "")), "snippet": str(h.get("snippet", ""))[:500]})
            web_used = True
    else:
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True, headers={"User-Agent": "PanelFlowStudio/1.0"}) as client:
                r = await client.get(
                    "https://api.duckduckgo.com/",
                    params={"q": f"{clean_topic} game mechanics gameplay", "format": "json", "no_html": "1", "skip_disambig": "1"},
                )
                if r.status_code == 200:
                    data = r.json()
                    if data.get("AbstractText"):
                        snippets.append({"title": str(data.get("Heading") or clean_topic), "snippet": str(data["AbstractText"])[:600]})
                        web_used = True
                    for item in (data.get("RelatedTopics") or [])[:5]:
                        if isinstance(item, dict) and item.get("Text"):
                            snippets.append({"title": "Related", "snippet": _strip_tags(item["Text"])[:350]})
                            web_used = True
        except Exception as exc:
            log.debug("research_game_inspiration offline/fallback (%s)", type(exc).__name__)

    guidelines = [
        "INSPIRATION ONLY: Analyze mechanics (movement cadence, risk-reward loops, item pacing, mount/powerup dynamics), NEVER copy trademarked names, characters, art, music, or scripts.",
        "INVENT ORIGINAL IP: Create a brand-new world, protagonist, lore, visual palette, and stage taxonomy.",
        f"FOCUS AREAS: {focus}",
    ]

    note_lines = [
        f"# Research & Originality Notes: {clean_topic}",
        "",
        "## Originality & IP Firewall",
        *[f"- {g}" for g in guidelines],
        "",
        f"## Focus: {focus}",
        f"- Web search retrieved: {'yes' if web_used else 'offline / local synthesis only'}",
        "",
        "## Reference Observations",
    ]
    if snippets:
        for s in snippets:
            note_lines.append(f"- **{s['title']}**: {s['snippet']}")
    else:
        note_lines.append("- No external web snippets fetched; derive structural design principles cleanly from first-principles platformer/genre craft.")

    written_path: Optional[str] = None
    if project_root is not None and save_rel_path:
        from engine.game_studio.workspace import write_workspace_file  # noqa: PLC0415

        w_res = write_workspace_file(project_root, save_rel_path, "\n".join(note_lines) + "\n")
        written_path = w_res.get("path")

    return {
        "topic": clean_topic,
        "web_used": web_used,
        "snippets": snippets,
        "guidelines": guidelines,
        "saved_path": written_path,
        "summary": "\n".join(note_lines)[:3500],
    }


def list_workorder_comms(channel_id: str, work_order_id: Optional[str] = None, limit: int = 120) -> List[Dict[str, Any]]:
    """Return chronological company communication thread (Junior -> Senior -> Manager -> CEO) for a project or work order."""
    from sqlalchemy import select  # noqa: PLC0415
    from engine.studio_team.collab_db import StudioMessageRecord, ensure_collab_tables, run_in_session  # noqa: PLC0415

    ensure_collab_tables()

    def read(session) -> List[Dict[str, Any]]:
        stmt = select(StudioMessageRecord).where(StudioMessageRecord.channel_id == channel_id)
        if work_order_id:
            stmt = stmt.where(StudioMessageRecord.work_order_id == work_order_id)
        stmt = stmt.order_by(StudioMessageRecord.id.desc()).limit(max(1, min(int(limit), 300)))
        rows = list(session.execute(stmt).scalars())
        rows.reverse()
        return [
            {
                "id": r.id,
                "ts": r.ts,
                "channel_id": r.channel_id,
                "work_order_id": r.work_order_id,
                "stage_key": r.stage_key,
                "kind": r.kind,
                "sender": r.sender,
                "sender_rank": ORG_CHART.get(r.sender, {}).get("rank", r.sender),
                "recipient": r.recipient,
                "recipient_rank": ORG_CHART.get(r.recipient, {}).get("rank", r.recipient),
                "subject": r.subject,
                "body": r.body,
                "in_reply_to": r.in_reply_to,
            }
            for r in rows
        ]

    return run_in_session(read)


def generate_morning_report(
    *,
    project: Dict[str, Any],
    work_order_id: str,
    stages: List[Dict[str, Any]],
    comms: List[Dict[str, Any]],
    approvals: List[Dict[str, Any]],
    rework_history: Optional[List[Dict[str, Any]]] = None,
    craft_audit: Optional[Dict[str, Any]] = None,
    token_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Write ``docs/DELIVERY_REPORT.md`` and ``docs/MORNING_REPORT.md`` summarizing an autonomous company build."""
    root = Path(project["root_dir"]).resolve()
    done_stages = [s for s in stages if s.get("status") == "done"]
    failed_stages = [s for s in stages if s.get("status") == "failed"]
    shots_dir = root / ".panelflow" / "screenshots"
    screenshots = sorted(p.name for p in shots_dir.glob("*.png")) if shots_dir.is_dir() else []

    from engine.game_studio.workspace import list_workspace_files, write_workspace_file  # noqa: PLC0415

    files = list_workspace_files(root, limit=120)
    lines = [
        f"# Studio Delivery Report — {project['title']}",
        "",
        f"- **Project ID:** `{project['id']}` (`{project['slug']}`)",
        f"- **Work Order:** `{work_order_id}`",
        f"- **Workspace:** `{root}`",
        f"- **Seed Brief:** {project.get('seed_brief') or 'N/A'}",
        f"- **Stages Completed:** {len(done_stages)} / {len(stages)}",
        f"- **Failed Stages:** {len(failed_stages)}",
        f"- **Dependency Consultations Logged:** {len(comms)} internal messages across L1→L4 hierarchy",
        f"- **Auto-Rework Cycles:** {len(rework_history or [])}",
        f"- **Pending Owner Approvals:** {len(approvals)}",
        f"- **Screenshots Captured:** {len(screenshots)}",
    ]
    if craft_audit:
        lines.append(
            f"- **2D Craft Benchmark Score:** {craft_audit.get('score_out_of_10', 0)}/10 "
            f"(passed={craft_audit.get('passed_bar')})"
        )
    if token_summary:
        lines.append(
            f"- **Token Economy:** {token_summary.get('tokens_in', 0)} in / {token_summary.get('tokens_out', 0)} out "
            f"| Local Share: {token_summary.get('local_call_pct', 0)}% | Cost: ${token_summary.get('cost_usd', '0.000000')}"
        )
    lines.extend(["", "## Dependency & Management Comms Highlights"])
    questions_and_replies = [m for m in comms if m.get("kind") in ("question", "result", "escalation")][-12:]
    if questions_and_replies:
        for m in questions_and_replies:
            lines.append(f"- **[{m['kind'].upper()}]** `{m['sender']}` → `{m['recipient']}` ({m.get('stage_key') or '-'}): {m.get('subject')}")
    else:
        lines.append("- Employees worked independently via zero-token Stage Contracts with zero blockers.")

    if craft_audit and craft_audit.get("pillars"):
        lines.extend(["", "## Ori / Hollow Knight 2D Craft Pillar Scores"])
        for pname, pval in craft_audit["pillars"].items():
            lines.append(f"- `{pname}`: {pval} / 2.0")

    if rework_history:
        lines.extend(["", "## Automated QA & Craft Self-Rework Log"])
        for rw in rework_history:
            lines.append(f"- Gate `{rw.get('stage_key')}` attempt #{rw.get('attempt')}: fix_role=`{rw.get('fix_role')}` -> resolved={rw.get('resolved')}")

    lines.extend(["", "## Project Artifacts (sample)"])
    for f in files[:40]:
        lines.append(f"- `{f}`")

    lines.extend([
        "",
        "## Next Steps for Owner",
        "1. Review pending gate cards in the **Team / Approvals Inbox** (only you can approve release gates).",
        "2. Open in Godot 4.7+ (`Open Godot Editor`) or inspect generated sprites & screenshots in **2D Game Studio**.",
    ])

    report_md = "\n".join(lines) + "\n"
    write_workspace_file(root, "docs/DELIVERY_REPORT.md", report_md)
    write_workspace_file(root, "docs/MORNING_REPORT.md", report_md)
    return {
        "report_path": "docs/DELIVERY_REPORT.md",
        "legacy_report_path": "docs/MORNING_REPORT.md",
        "stages_done": len(done_stages),
        "stages_total": len(stages),
        "comms_count": len(comms),
        "screenshots": screenshots,
        "craft_audit": craft_audit,
        "token_summary": token_summary,
        "summary_md": report_md,
    }
