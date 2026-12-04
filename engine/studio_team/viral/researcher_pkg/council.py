"""Extensible N-Member Council Registry & DelegateRouter with full message provenance."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from engine.memory.orchestrator import ChatOrchestrator, ProviderCallResult
from engine.memory.store import append_turn, get_capsule
from engine.studio_team.json_extract import extract_json

from .schemas import (
    COUNCIL_DEFAULT_ROLES,
    FRONTIER_PANEL_PROVIDERS,
    SUPPORTED_COUNCIL_PROVIDERS,
    CouncilAnswer,
    CouncilDirectedQuestion,
    CouncilMemberSpec,
    CouncilTurnEnvelope,
    ProvenanceEntry,
)


def resolve_council_roster(
    *,
    providers: Optional[Sequence[str]] = None,
    council_members: Optional[Sequence[CouncilMemberSpec]] = None,
) -> List[CouncilMemberSpec]:
    """Normalize extensible council members + assign default specialty roles cleanly."""
    if council_members:
        roster: List[CouncilMemberSpec] = []
        seen = set()
        for m in council_members:
            pid = (m.provider_id or "").strip().lower()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            roster.append(
                CouncilMemberSpec(
                    provider_id=pid,
                    role=m.role.strip() or COUNCIL_DEFAULT_ROLES.get(pid, f"Council Advisor ({pid})"),
                    required=bool(m.required),
                )
            )
        if roster:
            return roster

    chosen = [str(p).strip().lower() for p in (providers or FRONTIER_PANEL_PROVIDERS) if str(p).strip()]
    if not chosen:
        chosen = list(FRONTIER_PANEL_PROVIDERS)
    seen_p = set()
    out: List[CouncilMemberSpec] = []
    for pid in chosen:
        if pid in seen_p:
            continue
        seen_p.add(pid)
        out.append(
            CouncilMemberSpec(
                provider_id=pid,
                role=COUNCIL_DEFAULT_ROLES.get(pid, f"Council Advisor ({pid})"),
                required=True,
            )
        )
    return out


def build_council_kickoff_prompt(
    *,
    spec: CouncilMemberSpec,
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
    roster: Sequence[CouncilMemberSpec],
    capsule_summary: str,
    date_iso: str,
    avoided_topics: Sequence[str],
) -> str:
    """Prompt assigning a Council member its specialty role & allowing directed questions to peer members."""
    plat = ", ".join(target_platforms) if target_platforms else "cross-platform"
    peers = ", ".join(f"{m.provider_id} ({m.role})" for m in roster if m.provider_id != spec.provider_id) or "none"
    avoid = f"\nAvoid rejected directions: {', '.join(avoided_topics[:6])}." if avoided_topics else ""
    ctx = f"\nShared Memory Context: {capsule_summary[:800]}" if capsule_summary else ""
    return (
        f"Today is {date_iso}. You are a Council Member on the PanelFlow AI Architecture & Research Council.\n"
        f"YOUR MEMBER ID: {spec.provider_id} | YOUR ROLE: {spec.role}\n"
        f"OTHER COUNCIL MEMBERS YOU CAN QUESTION: {peers} (plus 'all' or 'owner')\n"
        f"DOMAIN: {domain_type} | PLATFORMS: {plat}\n"
        f"PROJECT CONCEPT: {concept}{avoid}{ctx}\n\n"
        "CONSTRAINT: Communicate ONLY concisely in prompts/JSON format (NO long essays). "
        "Your goal is to help produce one crisp, token-lean COPY-PASTE EXECUTION PROMPT for Antigravity/Claude Code.\n"
        "If another specialist on the Council should verify a risky assumption or detail before coding, put a directed question in `questions_for` naming their `to_member` ID.\n\n"
        "Return ONLY valid JSON:\n"
        '{"summary":"1-2 concise sentences","tech_stack":["..."],"project_structure":["dir/ - purpose"],'
        '"best_practices":["..."],"locked_recommendations":["..."],'
        '"questions_for":[{"to_member":"<member_id|all|owner>","question":"specific concise question","reason":"why needed"}],'
        '"vote":"APPROVE|REVISE|REJECT","hard_veto_flags":[],"swipe_away_risks":["risk1","risk2"],'
        '"copy_paste_prompt":"compact ready-to-paste execution prompt"}'
    )


def build_directed_delegation_prompt(
    *,
    spec: CouncilMemberSpec,
    incoming_questions: Sequence[CouncilDirectedQuestion],
    roster: Sequence[CouncilMemberSpec],
    capsule_summary: str,
    hop_num: int,
) -> str:
    """Batch all directed questions addressed to one Council member with sender provenance."""
    peers = ", ".join(f"{m.provider_id} ({m.role})" for m in roster if m.provider_id != spec.provider_id) or "none"
    q_lines = "\n".join(
        f"- [{q.msg_id}] FROM {q.from_member}: {q.question}" + (f" (Why: {q.reason})" if q.reason else "")
        for q in incoming_questions
    )
    return (
        f"COUNCIL DELEGATION HOP #{hop_num} | TO: {spec.provider_id} ({spec.role})\n"
        f"PEERS: {peers}\n"
        f"CURRENT CAPSULE SUMMARY: {capsule_summary[:900]}\n\n"
        f"DIRECTED QUESTIONS FOR YOU:\n{q_lines}\n\n"
        "Answer each question referencing its `in_reply_to` msg_id, update recommendations, "
        "raise new `questions_for` ONLY if critical ambiguity remains, and refine `copy_paste_prompt` concisely.\n"
        "Return ONLY valid JSON:\n"
        '{"summary":"1-2 sentences","answers":[{"in_reply_to":"<msg_id>","answer":"..."}],'
        '"locked_recommendations":["..."],"questions_for":[{"to_member":"<member_id|owner>","question":"...","reason":"..."}],'
        '"vote":"APPROVE|REVISE|REJECT","hard_veto_flags":[],"swipe_away_risks":["risk1"],'
        '"copy_paste_prompt":"updated concise execution prompt"}'
    )


def _normalize_target_member(raw_target: str, known_ids: Sequence[str]) -> str:
    low = (raw_target or "all").strip().lower().replace(" ", "_")
    if low in known_ids or low in ("all", "owner"):
        return low
    aliases = {
        "gpt": "chatgpt",
        "openai": "chatgpt",
        "meta": "meta_ai",
        "llama": "meta_ai",
        "google": "gemini",
        "user": "owner",
        "human": "owner",
        "antigravity": "owner",
    }
    mapped = aliases.get(low, low)
    if mapped in known_ids or mapped in ("all", "owner"):
        return mapped
    return "all"


def parse_council_envelope(
    *,
    provider_id: str,
    role: str,
    raw_text: str,
    known_member_ids: Sequence[str],
    round_num: int,
    success: bool = True,
    error: str = "",
    raw_turn_id: Optional[str] = None,
) -> CouncilTurnEnvelope:
    """Extract a strict `CouncilTurnEnvelope` from a Council member's response."""
    if not success or not (raw_text or "").strip():
        return CouncilTurnEnvelope(
            provider_id=provider_id,
            role=role,
            status="unavailable",
            summary=error or f"{provider_id} unavailable",
            vote="REVISE",
            raw_turn_id=raw_turn_id,
        )

    parsed = extract_json(raw_text)
    if not isinstance(parsed, dict):
        return CouncilTurnEnvelope(
            provider_id=provider_id,
            role=role,
            status="parse_error",
            summary=raw_text[:280].strip(),
            vote="REVISE",
            copy_paste_prompt=raw_text[:1200].strip(),
            raw_turn_id=raw_turn_id,
        )

    answers: List[CouncilAnswer] = []
    for a in parsed.get("answers") or []:
        if isinstance(a, dict) and a.get("answer"):
            answers.append(
                CouncilAnswer(
                    in_reply_to=str(a.get("in_reply_to") or ""),
                    from_member=provider_id,
                    answer=str(a["answer"]).strip()[:800],
                )
            )

    questions_for: List[CouncilDirectedQuestion] = []
    for q in (parsed.get("questions_for") or [])[:4]:
        if isinstance(q, dict) and q.get("question"):
            target = _normalize_target_member(str(q.get("to_member") or "all"), known_member_ids)
            if target == provider_id:
                continue  # ignore self-addressed loops
            questions_for.append(
                CouncilDirectedQuestion(
                    msg_id=f"m_{uuid.uuid4().hex[:8]}",
                    from_member=provider_id,
                    to_member=target,
                    question=str(q["question"]).strip()[:500],
                    reason=str(q.get("reason") or "").strip()[:240],
                    round_num=round_num,
                )
            )
    # Also promote legacy `open_questions` into `owner` questions so owner sees unresolved items
    for oq in (parsed.get("open_questions") or [])[:3]:
        q_txt = str(oq).strip()
        if q_txt and not any(x.question.lower() == q_txt.lower() for x in questions_for):
            questions_for.append(
                CouncilDirectedQuestion(
                    msg_id=f"m_{uuid.uuid4().hex[:8]}",
                    from_member=provider_id,
                    to_member="owner",
                    question=q_txt[:500],
                    reason="Clarification requested for owner",
                    round_num=round_num,
                )
            )

    raw_vote = str(parsed.get("vote") or "APPROVE").upper().strip()
    vote = raw_vote if raw_vote in ("APPROVE", "REVISE", "REJECT") else "REVISE"

    def _str_list(key: str, cap: int = 8) -> List[str]:
        return [str(x).strip() for x in (parsed.get(key) or []) if str(x).strip()][:cap]

    return CouncilTurnEnvelope(
        provider_id=provider_id,
        role=role,
        status="ok",
        summary=str(parsed.get("summary") or parsed.get("recommended_direction") or "").strip()[:600],
        answers=answers,
        questions_for=questions_for,
        locked_recommendations=_str_list("locked_recommendations", 8),
        tech_stack=_str_list("tech_stack", 10),
        project_structure=_str_list("project_structure", 12),
        best_practices=_str_list("best_practices", 10),
        vote=vote,  # type: ignore[arg-type]
        hard_veto_flags=_str_list("hard_veto_flags", 5),
        swipe_away_risks=_str_list("swipe_away_risks", 5),
        copy_paste_prompt=str(parsed.get("copy_paste_prompt") or "").strip()[:2500],
        raw_turn_id=raw_turn_id,
    )


class DelegateRouter:
    """Dispatches kickoff + directed batched peer-to-peer hops across an N-member Council with provenance tracking."""

    def __init__(
        self,
        orchestrator: ChatOrchestrator,
        *,
        max_concurrent_tabs: int = 3,
        delegate_name: str = "researcher_delegate",
    ) -> None:
        self._orch = orchestrator
        self._max_concurrent_tabs = max(1, min(int(max_concurrent_tabs or 3), 6))
        self._delegate_name = (delegate_name or "researcher_delegate").strip()

    async def _send_directed(
        self,
        db: Session,
        *,
        thread_id: str,
        project_id: str,
        spec: CouncilMemberSpec,
        prompt_text: str,
        sem: asyncio.Semaphore,
        provenance_meta: Dict[str, Any],
    ) -> Tuple[CouncilMemberSpec, ProviderCallResult, Optional[str]]:
        """Dispatch one isolated prompt to a single named Council member and log raw response to SQLite."""
        async with sem:
            res = await self._orch._dispatch(
                spec.provider_id,
                prompt_text,
                project_id,
                False,
                self._orch._timeout_seconds,
            )
        turn_id: Optional[str] = None
        if res.success and res.text:
            turn = append_turn(
                db,
                thread_id=thread_id,
                role="assistant",
                provider_id=spec.provider_id,
                model_label=res.model_label,
                external_session_url=res.tab_url,
                status="ok",
                latency_ms=res.latency_ms,
                content=res.text,
                metadata=provenance_meta,
            )
            turn_id = turn["id"]
        return spec, res, turn_id

    async def run_kickoff(
        self,
        db: Session,
        *,
        thread_id: str,
        project_id: str,
        roster: Sequence[CouncilMemberSpec],
        concept: str,
        domain_type: str,
        target_platforms: Sequence[str],
        avoided_topics: Sequence[str],
        prompt_builder: Optional[Any] = None,
    ) -> Tuple[List[CouncilTurnEnvelope], List[ProvenanceEntry]]:
        """Hop 0: Query every Council member concurrently with its specialty role + peer awareness."""
        date_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cap = get_capsule(db, thread_id) or {}
        cap_sum = str(cap.get("summary_md") or "")
        sem = asyncio.Semaphore(self._max_concurrent_tabs)
        known_ids = [m.provider_id for m in roster]
        builder = prompt_builder or build_council_kickoff_prompt

        async def _call(spec: CouncilMemberSpec):
            prompt = builder(
                spec=spec,
                concept=concept,
                domain_type=domain_type,
                target_platforms=target_platforms,
                roster=roster,
                capsule_summary=cap_sum,
                date_iso=date_iso,
                avoided_topics=avoided_topics,
            )
            msg_id = f"k_{spec.provider_id}_{uuid.uuid4().hex[:6]}"
            return await self._send_directed(
                db,
                thread_id=thread_id,
                project_id=project_id,
                spec=spec,
                prompt_text=prompt,
                sem=sem,
                provenance_meta={
                    "msg_id": msg_id,
                    "round_num": 0,
                    "from_member": self._delegate_name,
                    "to_member": spec.provider_id,
                    "role": spec.role,
                    "kind": "kickoff",
                },
            )

        results = await asyncio.gather(*(_call(m) for m in roster))
        envelopes: List[CouncilTurnEnvelope] = []
        trace: List[ProvenanceEntry] = []
        now_iso = datetime.now(timezone.utc).isoformat()
        for spec, res, tid in results:
            env = parse_council_envelope(
                provider_id=spec.provider_id,
                role=spec.role,
                raw_text=res.text or "",
                known_member_ids=known_ids,
                round_num=0,
                success=res.success,
                error=res.error or "",
                raw_turn_id=tid,
            )
            envelopes.append(env)
            trace.append(
                ProvenanceEntry(
                    msg_id=f"kickoff_{spec.provider_id}",
                    round_num=0,
                    from_member=spec.provider_id,
                    to_member=self._delegate_name,
                    kind="kickoff",
                    summary=env.summary or (res.error or "empty"),
                    timestamp=now_iso,
                    turn_id=tid,
                )
            )
            for q in env.questions_for:
                trace.append(
                    ProvenanceEntry(
                        msg_id=q.msg_id,
                        round_num=0,
                        from_member=q.from_member,
                        to_member=q.to_member,
                        kind="delegated_question",
                        summary=q.question,
                        timestamp=now_iso,
                        turn_id=tid,
                    )
                )
        return envelopes, trace

    async def route_peer_questions(
        self,
        db: Session,
        *,
        thread_id: str,
        project_id: str,
        roster: Sequence[CouncilMemberSpec],
        questions: Sequence[CouncilDirectedQuestion],
        hop_num: int,
    ) -> Tuple[List[CouncilTurnEnvelope], List[ProvenanceEntry]]:
        """Batch incoming questions per target member and dispatch concurrently with full reply provenance."""
        roster_map = {m.provider_id: m for m in roster}
        known_ids = list(roster_map.keys())
        batched: Dict[str, List[CouncilDirectedQuestion]] = {}

        for q in questions:
            if q.to_member == "owner":
                continue
            targets = [pid for pid in known_ids if pid != q.from_member] if q.to_member == "all" else [q.to_member]
            for tgt in targets:
                if tgt in roster_map:
                    batched.setdefault(tgt, []).append(q)

        if not batched:
            return [], []

        cap = get_capsule(db, thread_id) or {}
        cap_sum = str(cap.get("summary_md") or "")
        sem = asyncio.Semaphore(self._max_concurrent_tabs)

        async def _dispatch_member(tgt_pid: str, q_list: List[CouncilDirectedQuestion]):
            spec = roster_map[tgt_pid]
            prompt = build_directed_delegation_prompt(
                spec=spec,
                incoming_questions=q_list,
                roster=roster,
                capsule_summary=cap_sum,
                hop_num=hop_num,
            )
            return await self._send_directed(
                db,
                thread_id=thread_id,
                project_id=project_id,
                spec=spec,
                prompt_text=prompt,
                sem=sem,
                provenance_meta={
                    "msg_id": f"hop{hop_num}_{tgt_pid}",
                    "round_num": hop_num,
                    "from_member": self._delegate_name,
                    "to_member": tgt_pid,
                    "in_reply_to": [q.msg_id for q in q_list],
                    "kind": "delegated_answer",
                },
            )

        results = await asyncio.gather(*(_dispatch_member(pid, qs) for pid, qs in batched.items()))
        envelopes: List[CouncilTurnEnvelope] = []
        trace: List[ProvenanceEntry] = []
        now_iso = datetime.now(timezone.utc).isoformat()
        for spec, res, tid in results:
            in_qs = batched[spec.provider_id]
            env = parse_council_envelope(
                provider_id=spec.provider_id,
                role=spec.role,
                raw_text=res.text or "",
                known_member_ids=known_ids,
                round_num=hop_num,
                success=res.success,
                error=res.error or "",
                raw_turn_id=tid,
            )
            envelopes.append(env)
            reply_ids = [a.in_reply_to for a in env.answers if a.in_reply_to] or [q.msg_id for q in in_qs]
            trace.append(
                ProvenanceEntry(
                    msg_id=f"ans_{hop_num}_{spec.provider_id}",
                    round_num=hop_num,
                    from_member=spec.provider_id,
                    to_member=in_qs[0].from_member if len(in_qs) == 1 else "council",
                    in_reply_to=",".join(reply_ids[:4]),
                    kind="delegated_answer",
                    summary=env.summary or (env.answers[0].answer[:180] if env.answers else (res.error or "responded")),
                    timestamp=now_iso,
                    turn_id=tid,
                )
            )
            for q in env.questions_for:
                trace.append(
                    ProvenanceEntry(
                        msg_id=q.msg_id,
                        round_num=hop_num,
                        from_member=q.from_member,
                        to_member=q.to_member,
                        kind="delegated_question",
                        summary=q.question,
                        timestamp=now_iso,
                        turn_id=tid,
                    )
                )
        return envelopes, trace
