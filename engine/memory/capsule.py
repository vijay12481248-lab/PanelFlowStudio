"""Tier-2 Working Memory Capsule compiler, delta formatter, and state-patch extractor."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from engine.memory.store import (
    _normalize_tab_url,
    get_capsule,
    get_provider_cursor,
    get_thread,
    list_decisions,
    list_turns,
    record_decision,
    search_turns_fts,
    upsert_capsule,
)

_DELTA_TAG_RE = re.compile(r"<pf_state_delta>\s*(\{.*?\})\s*</pf_state_delta>", re.DOTALL | re.IGNORECASE)
_MAX_TURN_CHARS = 1800
_RECENT_WINDOW_TURNS = 4


@dataclass
class CompiledPrompt:
    mode: str  # direct | delta | full_capsule
    target_provider: str
    compiled_text: str
    sync_from_seq: int
    sync_to_seq: int
    used_fts_turn_ids: List[str] = field(default_factory=list)


def extract_state_delta(text: str) -> Tuple[str, Dict[str, Any]]:
    """Strip optional `<pf_state_delta>{...}</pf_state_delta>` footer and parse structured state updates."""
    if not text:
        return "", {}
    match = _DELTA_TAG_RE.search(text)
    if not match:
        return text, {}
    raw_json = match.group(1)
    clean_text = (text[: match.start()] + text[match.end() :]).strip()
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return clean_text, parsed
    except (ValueError, TypeError):
        pass
    return clean_text, {}


def _merge_unique(existing: List[str], additions: Any) -> List[str]:
    if not isinstance(additions, list):
        return list(existing)
    out = list(existing)
    seen = {x.strip().lower() for x in out if isinstance(x, str)}
    for item in additions:
        s = str(item).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def apply_state_delta(
    db: Session,
    thread_id: str,
    delta: Dict[str, Any],
    *,
    last_turn_seq: Optional[int] = None,
    provider_id: str = "",
) -> Dict[str, Any]:
    """Merge extracted model state delta into the thread Capsule and project decisions."""
    thread = get_thread(db, thread_id)
    if thread is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")
    current = get_capsule(db, thread_id) or {
        "objective": "",
        "summary_md": "",
        "decisions": [],
        "constraints": [],
        "open_questions": [],
        "last_turn_seq": 0,
    }

    old_decisions = list(current["decisions"])
    old_constraints = list(current["constraints"])
    new_decisions = _merge_unique(old_decisions, delta.get("decisions"))
    new_constraints = _merge_unique(old_constraints, delta.get("constraints"))
    new_questions = (
        [str(q).strip() for q in delta["open_questions"] if str(q).strip()]
        if isinstance(delta.get("open_questions"), list)
        else list(current["open_questions"])
    )

    objective = str(delta["objective"]).strip() if delta.get("objective") else current["objective"]
    summary_md = str(delta["summary"]).strip() if delta.get("summary") else current["summary_md"]

    updated = upsert_capsule(
        db,
        thread_id=thread_id,
        objective=objective,
        summary_md=summary_md,
        decisions=new_decisions,
        constraints=new_constraints,
        open_questions=new_questions,
        last_turn_seq=last_turn_seq if last_turn_seq is not None else current["last_turn_seq"],
    )

    # Promote newly locked thread decisions/constraints into project-wide memory
    existing_dec_lower = {x.lower() for x in old_decisions}
    for d in new_decisions:
        if d.lower() not in existing_dec_lower:
            record_decision(
                db,
                project_id=thread["project_id"],
                source_thread_id=thread_id,
                provider_id=provider_id,
                kind="decision",
                title=d[:250],
            )
    existing_con_lower = {x.lower() for x in old_constraints}
    for c in new_constraints:
        if c.lower() not in existing_con_lower:
            record_decision(
                db,
                project_id=thread["project_id"],
                source_thread_id=thread_id,
                provider_id=provider_id,
                kind="constraint",
                title=c[:250],
            )
    return updated


def _truncate_turn(content: str, limit: int = _MAX_TURN_CHARS) -> str:
    txt = (content or "").strip()
    if len(txt) <= limit:
        return txt
    return txt[:limit].rstrip() + "\n...[truncated for capsule budget]"


def _format_turn_line(t: Dict[str, Any]) -> str:
    speaker = "USER" if t["role"] == "user" else (t["provider_id"] or t["role"]).upper()
    return f"[Turn #{t['seq']} | {speaker}]\n{_truncate_turn(t['content'])}"


def compile_prompt_for_provider(
    db: Session,
    *,
    thread_id: str,
    target_provider: str,
    user_message: str,
    current_tab_url: str = "",
    exclude_turn_id: Optional[str] = None,
    prior_turns_limit: int = 200,
    max_fts_hits: int = 4,
    include_delta_hint: bool = False,
) -> CompiledPrompt:
    """Compile either a direct turn, incremental delta, or full Handoff Capsule for `target_provider`.

    - `direct`: provider's active tab cursor already covers every earlier canonical turn.
    - `delta`: provider is in-session on the same tab URL, behind by turns from other providers or pins.
    - `full_capsule`: cold start, failover switch, or tab URL changed (fresh chat thread).
    """
    thread = get_thread(db, thread_id)
    if thread is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")

    all_turns = list_turns(db, thread_id, after_seq=0, limit=prior_turns_limit)
    healthy_turns = [
        t for t in all_turns
        if t.get("status") == "ok" and (not exclude_turn_id or t.get("id") != exclude_turn_id)
    ]
    latest_seq = healthy_turns[-1]["seq"] if healthy_turns else 0

    cursor = get_provider_cursor(db, thread_id, target_provider)
    norm_current_url = _normalize_tab_url(current_tab_url)
    synced_seq = 0
    if cursor:
        cursor_url = _normalize_tab_url(cursor.get("tab_url"))
        if not norm_current_url or not cursor_url or norm_current_url == cursor_url:
            synced_seq = int(cursor.get("last_synced_seq") or 0)

    delta_suffix = (
        "\n\n(Optional: if you established new locked decisions or open questions, you may end with a compact "
        '`<pf_state_delta>{"decisions":[],"constraints":[],"open_questions":[],"summary":""}</pf_state_delta>` block.)'
        if include_delta_hint
        else ""
    )

    # 1. Direct pass-through: this provider already saw everything up to latest_seq (or first turn in an empty thread)
    if latest_seq == 0 or synced_seq >= latest_seq:
        return CompiledPrompt(
            mode="direct",
            target_provider=target_provider,
            compiled_text=f"{user_message.strip()}{delta_suffix}",
            sync_from_seq=synced_seq,
            sync_to_seq=latest_seq,
        )

    # 2. Incremental Delta Sync: provider has an active thread URL and already holds turns <= synced_seq
    if synced_seq > 0:
        missed = [t for t in healthy_turns if t["seq"] > synced_seq]
        delta_blocks = [_format_turn_line(t) for t in missed[-8:]]
        compiled = (
            "[PANELFLOW CONTEXT SYNC — INCREMENTAL DELTA]\n"
            "While you were away, the following canonical turns/opinions occurred in this session:\n\n"
            + "\n\n---\n\n".join(delta_blocks)
            + "\n\n[CURRENT REQUEST]\n"
            + user_message.strip()
            + delta_suffix
        )
        return CompiledPrompt(
            mode="delta",
            target_provider=target_provider,
            compiled_text=compiled,
            sync_from_seq=synced_seq,
            sync_to_seq=latest_seq,
        )

    # 3. Full Handoff Capsule: cold start, provider switch, rate-limit failover, or fresh browser chat
    capsule = get_capsule(db, thread_id) or {}
    project_decisions = list_decisions(db, project_id=thread["project_id"], active_only=True)

    sections: List[str] = [
        "[PANELFLOW CONTEXT HANDOFF CAPSULE]",
        f"Project: {thread['project_id']} | Thread: {thread['title']}",
        "You are continuing an active working session. Treat all Locked Decisions and Constraints below as verified ground truth; do not re-debate settled choices unless asked.",
    ]

    objective = (capsule.get("objective") or "").strip()
    if objective:
        sections.append(f"\n## Objective\n{objective}")

    summary_md = (capsule.get("summary_md") or "").strip()
    if summary_md:
        sections.append(f"\n## Working Summary\n{summary_md}")

    # Merge capsule + project-level locked decisions without duplicating strings
    all_dec = _merge_unique(
        [f"[{d['kind'].upper()}] {d['title']}" + (f": {d['detail']}" if d.get("detail") else "") for d in project_decisions if d["kind"] == "decision"],
        capsule.get("decisions") or [],
    )
    all_con = _merge_unique(
        [f"[{d['kind'].upper()}] {d['title']}" + (f": {d['detail']}" if d.get("detail") else "") for d in project_decisions if d["kind"] != "decision"],
        capsule.get("constraints") or [],
    )
    if all_dec:
        sections.append("\n## Locked Decisions\n" + "\n".join(f"- {item}" for item in all_dec[:12]))
    if all_con:
        sections.append("\n## Constraints & Rejected Paths\n" + "\n".join(f"- {item}" for item in all_con[:12]))

    open_qs = capsule.get("open_questions") or []
    if open_qs:
        sections.append("\n## Open Questions\n" + "\n".join(f"- {q}" for q in open_qs[:8]))

    recent_turns = healthy_turns[-_RECENT_WINDOW_TURNS:]
    recent_ids = {t["id"] for t in recent_turns}

    fts_hits = search_turns_fts(db, user_message, project_id=thread["project_id"], limit=max_fts_hits + len(recent_ids))
    relevant_hits = [h for h in fts_hits if h["id"] not in recent_ids][:max_fts_hits]
    used_fts_ids = [h["id"] for h in relevant_hits]

    if relevant_hits:
        sections.append(
            "\n## Relevant Past Turns (Archival Recall)\n"
            + "\n\n".join(_format_turn_line(h) for h in relevant_hits)
        )

    if recent_turns:
        sections.append(
            "\n## Recent Conversation Window\n"
            + "\n\n".join(_format_turn_line(t) for t in recent_turns)
        )

    sections.append("\n## Current Request\n" + user_message.strip() + delta_suffix)

    return CompiledPrompt(
        mode="full_capsule",
        target_provider=target_provider,
        compiled_text="\n".join(sections),
        sync_from_seq=0,
        sync_to_seq=latest_seq,
        used_fts_turn_ids=used_fts_ids,
    )
