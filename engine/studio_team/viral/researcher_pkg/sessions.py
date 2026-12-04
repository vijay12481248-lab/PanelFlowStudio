"""Stateful interactive Antigravity <-> Researcher Delegate <-> N-Member AI Council sessions.

Architecture:
- Antigravity / Claude Code communicates ONLY with the Researcher Agent via compact JSON/prompt tools.
- Local Ollama (`qwen3.5:9b`) handles simple edits, deduplication, routing, & final prompt compression ($0).
- The configurable N-member AI Council (ChatGPT, Meta AI, Gemini, DeepSeek, Qwen, Claude, Perplexity, Grok)
  reasons deeply, asks & answers directed peer questions (`DelegateRouter`), and signs off with provenance.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import uuid
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from engine.database.session import SessionLocal
from engine.memory.orchestrator import ChatOrchestrator
from engine.memory.store import append_turn, ensure_memory_tables, get_thread, list_turns
from engine.studio_team.bus import MessageBus
from engine.studio_team.json_extract import extract_json

from .agent_runner import AgentFactory, run_antigravity_research_step
from .consensus import (
    build_domain_gate_prompt,
    build_followup_prompt,
    evaluate_consensus,
    parse_provider_vote,
)
from .council import DelegateRouter, resolve_council_roster
from .memory_adapter import (
    ensure_research_thread,
    fetch_prior_research_context,
    log_research_decision,
    publish_handoff_to_bus,
    update_research_capsule,
)
from .schemas import (
    FRONTIER_PANEL_PROVIDERS,
    ConsensusResult,
    CouncilDirectedQuestion,
    CouncilMemberSpec,
    CouncilTurnEnvelope,
    ProvenanceEntry,
    ResearchHandoffPacket,
    ResearchRunRequest,
    ResearchSessionApproveRequest,
    ResearchSessionCreateRequest,
    ResearchSessionReplyRequest,
    ResearchSessionState,
)
from .workflow import FrontierResearcherWorkflow

_SYNTH_DOMAIN_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["recommended_direction", "tech_stack", "project_structure", "best_practices", "copy_paste_prompt"],
    "properties": {
        "recommended_direction": {"type": "string"},
        "tech_stack": {"type": "array", "items": {"type": "string"}},
        "project_structure": {"type": "array", "items": {"type": "string"}},
        "best_practices": {"type": "array", "items": {"type": "string"}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
        "copy_paste_prompt": {"type": "string"},
    },
}

_LOCAL_COMPRESS_SYSTEM = (
    "You are the local AI delegate & synthesizer inside PanelFlow Researcher Agent. "
    "Distill all Council member outputs, resolved peer answers, tech stack, and best practices into one concise JSON plan "
    "and one crisp COPY-PASTE EXECUTION PROMPT for Antigravity / Claude Code so coding agents use minimal tokens."
)


def _save_session_snapshot(db: Session, state: ResearchSessionState) -> None:
    append_turn(
        db,
        thread_id=state.thread_id,
        role="assistant",
        provider_id="researcher_session",
        content=(
            f"[Round {state.round_num} | Hops {state.hop_count} | {state.status} | {state.consensus_status}] "
            f"{state.copy_paste_prompt[:240]}"
        ),
        metadata={"research_session": state.model_dump(mode="json")},
    )


def _load_session_snapshot(db: Session, session_id: str) -> Optional[ResearchSessionState]:
    ensure_memory_tables(db.get_bind())
    if get_thread(db, session_id) is None:
        return None
    turns = list_turns(db, session_id)
    for t in reversed(turns):
        meta = t.get("metadata") or {}
        if isinstance(meta.get("research_session"), dict):
            return ResearchSessionState.model_validate(meta["research_session"])
    return None


def _merge_envelopes(
    *,
    envelopes: Sequence[CouncilTurnEnvelope],
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
) -> Dict[str, Any]:
    """Deterministically merge structured recommendations, resolved answers, & prompts from N Council members."""
    direction = ""
    tech_stack: List[str] = []
    project_structure: List[str] = []
    best_practices: List[str] = []
    resolved_answers: List[str] = []
    owner_questions: List[str] = []
    prompts: List[str] = []

    for env in envelopes:
        if env.status != "ok":
            continue
        if not direction and env.summary:
            direction = env.summary
        for key_list, bucket in (
            (env.tech_stack, tech_stack),
            (env.project_structure, project_structure),
            (env.best_practices, best_practices),
            (env.locked_recommendations, best_practices),
        ):
            for item in key_list:
                if item and item not in bucket:
                    bucket.append(item)
        for ans in env.answers:
            note = f"[{env.provider_id} -> {ans.in_reply_to}]: {ans.answer}"
            if note not in resolved_answers:
                resolved_answers.append(note)
        for q in env.questions_for:
            if q.to_member == "owner" and q.question not in owner_questions:
                owner_questions.append(q.question)
        if env.copy_paste_prompt:
            prompts.append(env.copy_paste_prompt)

    plat = ", ".join(target_platforms) if target_platforms else "cross-platform"
    merged_prompt = prompts[-1] if prompts else (
        f"Build {domain_type} ({plat}): {concept}. Direction: {direction or 'Best-practice modular architecture'}. "
        f"Stack: {', '.join(tech_stack[:5]) or 'TBD'}. Structure: {'; '.join(project_structure[:5]) or 'modular src/ + tests/'}."
    )
    if resolved_answers and prompts:
        merged_prompt = f"{merged_prompt}\n\nCouncil Peer Resolutions:\n- " + "\n- ".join(resolved_answers[-4:])

    return {
        "recommended_direction": direction or f"Modular {domain_type} architecture for {plat}: {concept}",
        "tech_stack": tech_stack[:10],
        "project_structure": project_structure[:12],
        "best_practices": best_practices[:10],
        "resolved_peer_answers": resolved_answers[-8:],
        "open_questions": owner_questions[:5],
        "copy_paste_prompt": merged_prompt[:2500],
    }


def _video_handoff_to_copy_paste(handoff: ResearchHandoffPacket) -> str:
    beats = "\n".join(
        f"- Scene {s.scene_id} ({s.duration_sec}s): {s.visual_intent} | Voice: {s.narration}"
        for s in handoff.scenes
    )
    return (
        f"PRODUCTION EXECUTION PROMPT ({handoff.consensus_status}):\n"
        f"Title: {handoff.title} | Hook: {handoff.hook_line}\n"
        f"Topic & Angle: {handoff.chosen_topic} — {handoff.angle_thesis}\n"
        f"Format: {handoff.format_type} ({handoff.target_duration_sec}s, style={handoff.visual_style})\n"
        f"Scenes:\n{beats}\n"
        f"CTA: {handoff.cta_line}\n"
        f"Guardrails: {'; '.join(handoff.watchout_retention_risks[:4]) or 'Keep high pacing'}"
    )


class ResearchSessionManager:
    """Manages extensible N-member Delegate-Router Council sessions with full Shared Memory traceability."""

    def __init__(
        self,
        *,
        orchestrator: Optional[ChatOrchestrator] = None,
        bus: Optional[MessageBus] = None,
        agent_factory: Optional[AgentFactory] = None,
    ) -> None:
        self._orchestrator = orchestrator or ChatOrchestrator()
        self._bus = bus
        self._agent_factory = agent_factory

    async def start_session(self, req: ResearchSessionCreateRequest, *, db: Optional[Session] = None) -> ResearchSessionState:
        if db is None:
            with SessionLocal() as own_db:
                return await self.start_session(req, db=own_db)

        ensure_memory_tables(db.get_bind())
        wo_id = f"wo_{uuid.uuid4().hex[:10]}"
        roster: List[CouncilMemberSpec] = resolve_council_roster(
            providers=req.providers,
            council_members=req.council_members,
        )
        roster_ids = [m.provider_id for m in roster]
        roster_view = [{"provider_id": m.provider_id, "role": m.role} for m in roster]

        # Video domain reuses the 4-phase viral discovery + script consensus workflow without premature handoff
        if req.domain_type == "video":
            wf = FrontierResearcherWorkflow(
                orchestrator=self._orchestrator, bus=self._bus, agent_factory=self._agent_factory
            )
            handoff = await wf.run(
                ResearchRunRequest(
                    niche_hint=req.concept,
                    domain_type="video",
                    target_platforms=req.target_platforms,
                    channel_id=req.channel_id,
                    project_id=req.project_id,
                    work_order_id=wo_id,
                    providers=roster_ids,
                    max_candidates=req.max_candidates,
                    max_revisions=req.max_revisions,
                    require_final_approval=True,
                ),
                db=db,
            )
            cp_prompt = _video_handoff_to_copy_paste(handoff)
            handoff.copy_paste_prompt = cp_prompt
            status = "NEEDS_CLARIFICATION" if handoff.consensus_status != "APPROVED_3_OF_3" else "AWAITING_FINAL_APPROVAL"
            state = ResearchSessionState(
                session_id=handoff.thread_id,
                thread_id=handoff.thread_id,
                project_id=req.project_id,
                domain_type=req.domain_type,
                concept=req.concept,
                status=status,
                round_num=1,
                hop_count=0,
                consensus_status=handoff.consensus_status,
                council_roster=roster_view,
                decisions_summary=[
                    f"Topic: {handoff.chosen_topic}",
                    f"Hook: {handoff.hook_line}",
                    f"Consensus: {handoff.consensus_status}",
                ],
                open_questions=handoff.watchout_retention_risks[:3] if status == "NEEDS_CLARIFICATION" else [],
                copy_paste_prompt=cp_prompt,
                architecture_blueprint={"scenes": [s.model_dump(mode="json") for s in handoff.scenes]},
                handoff=handoff,
            )
            _save_session_snapshot(db, state)
            return state

        # Extensible N-Member Delegate-Router Council Flow (Game / Android / Software / Web / General)
        thread = ensure_research_thread(db, project_id=req.project_id, work_order_id=wo_id, niche_hint=req.concept)
        tid = thread["id"]
        prior_ctx = fetch_prior_research_context(db, project_id=req.project_id, query=req.concept)
        router = DelegateRouter(self._orchestrator, max_concurrent_tabs=req.max_concurrent_tabs)

        # Hop 0: Parallel Kickoff across all Council members (each knows its role & peer roster)
        all_envelopes, trace = await router.run_kickoff(
            db,
            thread_id=tid,
            project_id=req.project_id,
            roster=roster,
            concept=req.concept,
            domain_type=req.domain_type,
            target_platforms=req.target_platforms,
            avoided_topics=prior_ctx.get("avoided_topics") or [],
        )

        merged_so_far = _merge_envelopes(
            envelopes=all_envelopes,
            concept=req.concept,
            domain_type=req.domain_type,
            target_platforms=req.target_platforms,
        )
        update_research_capsule(
            db,
            thread_id=tid,
            summary_md=merged_so_far["recommended_direction"],
            decisions=[f"Kickoff across {len(roster)} council members ({', '.join(roster_ids)})"],
        )

        # Hops 1..max_hops: Delegate peer-to-peer questions cleanly with full msg_id / from -> to provenance
        hop_count = 0
        pending_peer_qs: List[CouncilDirectedQuestion] = [
            q for env in all_envelopes for q in env.questions_for if q.to_member != "owner"
        ]
        seen_q_texts = {q.question.strip().lower() for q in pending_peer_qs}

        for hop in range(1, req.max_hops + 1):
            if not pending_peer_qs:
                break
            hop_count = hop
            hop_envs, hop_trace = await router.route_peer_questions(
                db,
                thread_id=tid,
                project_id=req.project_id,
                roster=roster,
                questions=pending_peer_qs,
                hop_num=hop,
            )
            all_envelopes.extend(hop_envs)
            trace.extend(hop_trace)
            merged_so_far = _merge_envelopes(
                envelopes=all_envelopes,
                concept=req.concept,
                domain_type=req.domain_type,
                target_platforms=req.target_platforms,
            )
            update_research_capsule(
                db,
                thread_id=tid,
                summary_md=merged_so_far["recommended_direction"],
                decisions=merged_so_far["resolved_peer_answers"][-4:],
            )
            next_qs: List[CouncilDirectedQuestion] = []
            for env in hop_envs:
                for q in env.questions_for:
                    key = q.question.strip().lower()
                    if q.to_member != "owner" and key not in seen_q_texts:
                        seen_q_texts.add(key)
                        next_qs.append(q)
            pending_peer_qs = next_qs

        # Local AI (Ollama via Antigravity SDK) compresses all N envelopes + resolved Q&A into one compact blueprint
        digest_payload = [
            {
                "member": e.provider_id,
                "role": e.role,
                "summary": e.summary,
                "answers": [a.model_dump() for a in e.answers],
                "recommendations": e.locked_recommendations,
                "stack": e.tech_stack,
                "prompt": e.copy_paste_prompt,
            }
            for e in all_envelopes
            if e.status == "ok"
        ]
        if digest_payload:
            comp_prompt = (
                f"Compress these {len(digest_payload)} council turns ({req.domain_type}) into one unified JSON plan + tight copy_paste_prompt.\n"
                f"CONCEPT: {req.concept}\nTURNS:\n{json.dumps(digest_payload, ensure_ascii=False)[:6000]}"
            )
            sdk_bp, _rt, _ = await run_antigravity_research_step(
                prompt=comp_prompt,
                system_instructions=_LOCAL_COMPRESS_SYSTEM,
                response_schema=_SYNTH_DOMAIN_SCHEMA,
                agent_factory=self._agent_factory,
            )
            if isinstance(sdk_bp, dict) and sdk_bp.get("copy_paste_prompt"):
                merged_so_far["recommended_direction"] = str(sdk_bp.get("recommended_direction") or merged_so_far["recommended_direction"])
                merged_so_far["tech_stack"] = list(sdk_bp.get("tech_stack") or merged_so_far["tech_stack"])
                merged_so_far["project_structure"] = list(sdk_bp.get("project_structure") or merged_so_far["project_structure"])
                merged_so_far["best_practices"] = list(sdk_bp.get("best_practices") or merged_so_far["best_practices"])
                merged_so_far["copy_paste_prompt"] = str(sdk_bp["copy_paste_prompt"])[:2500]

        # Final Blind Consensus Gate across the full N-member roster
        q_gate_prompt = build_domain_gate_prompt(
            concept=req.concept,
            domain_type=req.domain_type,
            target_platforms=req.target_platforms,
            blueprint_json=json.dumps(merged_so_far, ensure_ascii=False),
            revision_num=hop_count,
        )
        bc_gate = await self._orchestrator.broadcast_compare(db, thread_id=tid, user_message=q_gate_prompt, providers=roster_ids)
        votes = []
        owner_questions: List[str] = list(merged_so_far.get("open_questions") or [])
        now_iso = datetime.now(timezone.utc).isoformat()
        for r in bc_gate.get("responses") or []:
            pid = str(r.get("provider_id") or "")
            turn = r.get("turn") or {}
            raw_txt = str(turn.get("content") or "")
            parsed = extract_json(raw_txt) if raw_txt else None
            if isinstance(parsed, dict):
                for oq in parsed.get("open_questions") or []:
                    s = str(oq).strip()
                    if s and s not in owner_questions:
                        owner_questions.append(s)
            v = parse_provider_vote(
                provider=pid,
                raw_text=raw_txt,
                gate_kind="architecture",
                success=bool(r.get("success")),
                error=str(r.get("error") or ""),
                raw_turn_id=turn.get("id"),
            )
            votes.append(v)
            trace.append(
                ProvenanceEntry(
                    msg_id=f"vote_{pid}",
                    round_num=hop_count + 1,
                    from_member=pid,
                    to_member="consensus_engine",
                    kind="council_vote",
                    summary=f"{v.verdict} ({v.weighted_score}/10)",
                    timestamp=now_iso,
                    turn_id=turn.get("id"),
                )
            )

        cons: ConsensusResult = evaluate_consensus(
            gate_kind="architecture",
            candidate_id=wo_id,
            revision_num=hop_count,
            votes=votes,
            expected_providers=roster_ids,
        )
        n_total = len(roster_ids)
        consensus_label = (
            f"APPROVED_{n_total}_OF_{n_total}"
            if cons.unanimous_3_of_3
            else ("DEGRADED_QUORUM" if cons.unavailable_providers else "HUMAN_TIEBREAK_REQUIRED")
        )
        log_research_decision(
            db,
            project_id=req.project_id,
            thread_id=tid,
            kind="architecture_proposal",
            title=f"{req.domain_type}: {req.concept[:70]} ({consensus_label}, hops={hop_count})",
            detail_obj={
                "roster": roster_view,
                "blueprint": merged_so_far,
                "consensus": cons.model_dump(mode="json"),
                "provenance_count": len(trace),
            },
        )
        update_research_capsule(
            db,
            thread_id=tid,
            summary_md=merged_so_far["recommended_direction"],
            decisions=[f"{req.domain_type} ({len(roster_ids)} members, {hop_count} hops): {merged_so_far['recommended_direction'][:100]}"],
            open_questions=owner_questions[:6],
        )

        status = "AWAITING_FINAL_APPROVAL" if (cons.unanimous_3_of_3 and not owner_questions) else "NEEDS_CLARIFICATION"
        if not owner_questions and not cons.unanimous_3_of_3:
            owner_questions = cons.blocking_reasons[:3] or cons.merged_critiques[:3]

        state = ResearchSessionState(
            session_id=tid,
            thread_id=tid,
            project_id=req.project_id,
            domain_type=req.domain_type,
            concept=req.concept,
            status=status,
            round_num=1,
            hop_count=hop_count,
            consensus_status=consensus_label,
            council_roster=roster_view,
            decisions_summary=[
                merged_so_far["recommended_direction"],
                f"Council: {', '.join(roster_ids)} ({hop_count} peer hop(s))",
                f"Stack: {', '.join(merged_so_far['tech_stack'][:5]) or 'agreed in prompt'}",
                f"Consensus: {consensus_label} ({cons.approve_count}/{n_total})",
            ],
            open_questions=owner_questions[:5],
            copy_paste_prompt=merged_so_far["copy_paste_prompt"],
            architecture_blueprint=merged_so_far,
            provenance_trace=[t.model_dump(mode="json") for t in trace],
        )
        _save_session_snapshot(db, state)
        return state

    def get_session(self, session_id: str, *, db: Optional[Session] = None) -> Optional[ResearchSessionState]:
        if db is None:
            with SessionLocal() as own_db:
                return _load_session_snapshot(own_db, session_id)
        return _load_session_snapshot(db, session_id)

    async def reply_session(
        self,
        session_id: str,
        reply_req: ResearchSessionReplyRequest,
        *,
        db: Optional[Session] = None,
    ) -> ResearchSessionState:
        """Route owner/Antigravity reply locally (`ask_frontier=False`) or to targeted/full Council members."""
        if db is None:
            with SessionLocal() as own_db:
                return await self.reply_session(session_id, reply_req, db=own_db)

        state = _load_session_snapshot(db, session_id)
        if state is None:
            raise KeyError(f"Unknown research session: {session_id}")

        reply_msg_id = f"owner_r{state.round_num + 1}_{uuid.uuid4().hex[:5]}"
        append_turn(
            db,
            thread_id=state.thread_id,
            role="user",
            provider_id="owner",
            content=reply_req.message.strip(),
            metadata={
                "msg_id": reply_msg_id,
                "round_num": state.round_num + 1,
                "from_member": "owner",
                "to_member": reply_req.target_members or "council",
                "ask_frontier": reply_req.ask_frontier,
            },
        )
        state.round_num += 1
        now_iso = datetime.now(timezone.utc).isoformat()
        state.provenance_trace.append(
            ProvenanceEntry(
                msg_id=reply_msg_id,
                round_num=state.round_num,
                from_member="owner",
                to_member=",".join(reply_req.target_members) if reply_req.target_members else "council",
                kind="owner_reply",
                summary=reply_req.message.strip()[:220],
                timestamp=now_iso,
            ).model_dump(mode="json")
        )

        # Tier-1 local AI fast path for simple prompt updates ($0 frontier cost)
        if not reply_req.ask_frontier:
            local_prompt = (
                f"Update this execution copy-paste prompt cleanly with the owner's clarification.\n"
                f"CURRENT PROMPT:\n{state.copy_paste_prompt}\n\n"
                f"CLARIFICATION:\n{reply_req.message.strip()}"
            )
            sdk_out, _rt, _ = await run_antigravity_research_step(
                prompt=local_prompt,
                system_instructions=_LOCAL_COMPRESS_SYSTEM,
                response_schema=_SYNTH_DOMAIN_SCHEMA,
                agent_factory=self._agent_factory,
            )
            if isinstance(sdk_out, dict) and sdk_out.get("copy_paste_prompt"):
                state.copy_paste_prompt = str(sdk_out["copy_paste_prompt"])[:2500]
                state.open_questions = list(sdk_out.get("open_questions") or [])
            else:
                state.copy_paste_prompt = f"{state.copy_paste_prompt}\n\nOwner Clarification: {reply_req.message.strip()}"
                state.open_questions = []
            state.status = "AWAITING_FINAL_APPROVAL" if not state.open_questions else "NEEDS_CLARIFICATION"
            log_research_decision(
                db,
                project_id=state.project_id,
                thread_id=state.thread_id,
                kind="local_clarification",
                title=f"Local clarification applied (round {state.round_num})",
                detail_obj={"message": reply_req.message.strip(), "copy_paste_prompt": state.copy_paste_prompt},
            )
            _save_session_snapshot(db, state)
            return state

        roster_ids = list(
            reply_req.target_members
            or [m.get("provider_id") for m in state.council_roster if m.get("provider_id")]
            or FRONTIER_PANEL_PROVIDERS
        )
        q_follow = build_followup_prompt(
            concept=state.concept,
            domain_type=state.domain_type,
            prior_summary="; ".join(state.decisions_summary[:4]),
            user_or_agent_message=reply_req.message.strip(),
        )
        bc = await self._orchestrator.broadcast_compare(db, thread_id=state.thread_id, user_message=q_follow, providers=roster_ids)
        votes = []
        updated_prompts: List[str] = []
        new_questions: List[str] = []
        new_decs: List[str] = []
        for r in bc.get("responses") or []:
            pid = str(r.get("provider_id") or "")
            turn = r.get("turn") or {}
            raw_txt = str(turn.get("content") or "")
            parsed = extract_json(raw_txt) if raw_txt else None
            if isinstance(parsed, dict):
                cp = str(parsed.get("copy_paste_prompt") or "").strip()
                if cp:
                    updated_prompts.append(cp)
                for oq in parsed.get("open_questions") or []:
                    s = str(oq).strip()
                    if s and s not in new_questions:
                        new_questions.append(s)
                for ud in parsed.get("updated_decisions") or []:
                    s = str(ud).strip()
                    if s and s not in new_decs:
                        new_decs.append(s)
            v = parse_provider_vote(
                provider=pid,
                raw_text=raw_txt,
                gate_kind="architecture",
                success=bool(r.get("success")),
                error=str(r.get("error") or ""),
                raw_turn_id=turn.get("id"),
            )
            votes.append(v)
            state.provenance_trace.append(
                ProvenanceEntry(
                    msg_id=f"r{state.round_num}_{pid}",
                    round_num=state.round_num,
                    from_member=pid,
                    to_member="owner",
                    in_reply_to=reply_msg_id,
                    kind="council_vote",
                    summary=f"{v.verdict} ({v.weighted_score}/10): {v.rationale[:120]}",
                    timestamp=now_iso,
                    turn_id=turn.get("id"),
                ).model_dump(mode="json")
            )

        cons = evaluate_consensus(
            gate_kind="architecture",
            candidate_id=state.session_id,
            revision_num=state.round_num,
            votes=votes,
            expected_providers=roster_ids,
        )
        n_tot = len(roster_ids)
        if updated_prompts:
            state.copy_paste_prompt = updated_prompts[0][:2500]
        if new_decs:
            state.decisions_summary = new_decs[:5]
        state.open_questions = new_questions[:5]
        state.consensus_status = (
            f"APPROVED_{n_tot}_OF_{n_tot}"
            if cons.unanimous_3_of_3
            else ("DEGRADED_QUORUM" if cons.unavailable_providers else "HUMAN_TIEBREAK_REQUIRED")
        )
        state.status = "AWAITING_FINAL_APPROVAL" if (cons.unanimous_3_of_3 and not state.open_questions) else "NEEDS_CLARIFICATION"

        log_research_decision(
            db,
            project_id=state.project_id,
            thread_id=state.thread_id,
            kind="followup_consensus",
            title=f"Follow-up round {state.round_num}: {state.consensus_status}",
            detail_obj={"message": reply_req.message.strip(), "consensus": cons.model_dump(mode="json")},
        )
        update_research_capsule(
            db,
            thread_id=state.thread_id,
            decisions=state.decisions_summary,
            open_questions=state.open_questions,
        )
        _save_session_snapshot(db, state)
        return state

    def approve_session(
        self,
        session_id: str,
        approve_req: ResearchSessionApproveRequest,
        *,
        db: Optional[Session] = None,
    ) -> ResearchSessionState:
        """Final explicit approval gate before locking decisions and handing off to the next phase."""
        if db is None:
            with SessionLocal() as own_db:
                return self.approve_session(session_id, approve_req, db=own_db)

        state = _load_session_snapshot(db, session_id)
        if state is None:
            raise KeyError(f"Unknown research session: {session_id}")

        if not approve_req.approved:
            state.status = "NEEDS_CLARIFICATION"
            if approve_req.note:
                state.open_questions = [approve_req.note]
            log_research_decision(
                db,
                project_id=state.project_id,
                thread_id=state.thread_id,
                kind="approval_deferred",
                title=f"Final approval deferred: {state.concept[:80]}",
                detail_obj=approve_req.note or "Owner requested further iteration",
            )
            _save_session_snapshot(db, state)
            return state

        log_research_decision(
            db,
            project_id=state.project_id,
            thread_id=state.thread_id,
            kind="final_approved_plan",
            title=f"Approved ({state.domain_type}): {state.concept[:100]}",
            detail_obj={
                "copy_paste_prompt": state.copy_paste_prompt,
                "decisions_summary": state.decisions_summary,
                "council_roster": state.council_roster,
                "provenance_count": len(state.provenance_trace),
                "override_reason": approve_req.override_reason,
                "note": approve_req.note,
            },
        )
        update_research_capsule(
            db,
            thread_id=state.thread_id,
            summary_md=f"APPROVED COPY-PASTE PLAN ({state.domain_type}): {state.concept}",
            decisions=state.decisions_summary + [f"Final approved copy-paste prompt ready ({len(state.copy_paste_prompt)} chars)"],
            open_questions=[],
        )
        state.provenance_trace.append(
            ProvenanceEntry(
                msg_id=f"app_{uuid.uuid4().hex[:6]}",
                round_num=state.round_num,
                from_member="owner",
                to_member="next_phase_executor",
                kind="final_approval",
                summary=approve_req.note or "Approved for execution",
                timestamp=datetime.now(timezone.utc).isoformat(),
            ).model_dump(mode="json")
        )
        state.open_questions = []
        state.status = "APPROVED_AND_HANDED_OFF"
        if state.handoff is not None:
            publish_handoff_to_bus(
                self._bus or MessageBus(),
                handoff=state.handoff,
                channel_id="default",
            )
        _save_session_snapshot(db, state)
        return state
