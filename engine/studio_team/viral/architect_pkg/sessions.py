"""Agent #2 (Architect / Planner Agent): consumes Researcher's approved prompt & Memory Capsule,
runs N-member Council peer design/review via DelegateRouter, compresses milestones locally with Ollama,
and hands off an approved, milestone-ordered execution blueprint with full provenance.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from engine.database.session import SessionLocal
from engine.memory.orchestrator import ChatOrchestrator
from engine.memory.store import (
    append_turn,
    create_thread,
    ensure_memory_tables,
    get_capsule,
    get_thread,
    list_turns,
    upsert_capsule,
)
from engine.studio_team.bus import MessageBus
from engine.studio_team.json_extract import extract_json
from engine.studio_team.viral.researcher_pkg.agent_runner import AgentFactory, run_antigravity_research_step
from engine.studio_team.viral.researcher_pkg.consensus import evaluate_consensus, parse_provider_vote
from engine.studio_team.viral.researcher_pkg.council import DelegateRouter, resolve_council_roster
from engine.studio_team.viral.researcher_pkg.memory_adapter import (
    fetch_prior_research_context,
    log_research_decision,
    update_research_capsule,
)
from engine.studio_team.viral.researcher_pkg.schemas import (
    FRONTIER_PANEL_PROVIDERS,
    ConsensusResult,
    CouncilDirectedQuestion,
    CouncilMemberSpec,
    CouncilTurnEnvelope,
    ProvenanceEntry,
)
from engine.studio_team.viral.researcher_pkg.sessions import _load_session_snapshot

from .prompts import (
    build_architect_consensus_prompt,
    build_architect_followup_prompt,
    build_architect_kickoff_prompt,
)
from .schemas import (
    ArchitectPlanPacket,
    ArchitectSessionApproveRequest,
    ArchitectSessionCreateRequest,
    ArchitectSessionReplyRequest,
    ArchitectSessionState,
    ArchitectureModule,
    ExecutionMilestone,
)

_ARCHITECT_SYNTH_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["architecture_overview", "modules", "milestones", "copy_paste_prompt"],
    "properties": {
        "architecture_overview": {"type": "string"},
        "tech_stack": {"type": "array", "items": {"type": "string"}},
        "folder_structure": {"type": "array", "items": {"type": "string"}},
        "modules": {"type": "array", "items": {"type": "object"}},
        "milestones": {"type": "array", "items": {"type": "object"}},
        "risk_register": {"type": "array", "items": {"type": "string"}},
        "copy_paste_prompt": {"type": "string"},
    },
}

_LOCAL_ARCHITECT_SYSTEM = (
    "You are the local AI Architect synthesizer inside PanelFlow Agent #2. "
    "Consolidate Council module designs, resolved peer Q&A, dependencies, and risk checks into clean JSON "
    "with ordered milestones and concise copy-paste prompts so downstream coding agents spend minimal tokens."
)


def _save_architect_snapshot(db: Session, state: ArchitectSessionState) -> None:
    append_turn(
        db,
        thread_id=state.thread_id,
        role="assistant",
        provider_id="architect_session",
        content=(
            f"[Architect R{state.round_num} | Hops {state.hop_count} | {state.status} | "
            f"{len(state.modules)} modules, {len(state.milestones)} milestones] {state.copy_paste_prompt[:200]}"
        ),
        metadata={"architect_session": state.model_dump(mode="json")},
    )


def _load_architect_snapshot(db: Session, session_id: str) -> Optional[ArchitectSessionState]:
    ensure_memory_tables(db.get_bind())
    if get_thread(db, session_id) is None:
        return None
    turns = list_turns(db, session_id)
    for t in reversed(turns):
        meta = t.get("metadata") or {}
        if isinstance(meta.get("architect_session"), dict):
            return ArchitectSessionState.model_validate(meta["architect_session"])
    return None


def _coerce_modules(raw_list: Any) -> List[ArchitectureModule]:
    modules: List[ArchitectureModule] = []
    seen = set()
    if not isinstance(raw_list, list):
        return modules
    for idx, item in enumerate(raw_list, start=1):
        if isinstance(item, ArchitectureModule):
            key = item.name.strip().lower()
            if key and key not in seen:
                seen.add(key)
                modules.append(item)
            continue
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("module") or f"Module {idx}").strip()
            key = name.lower()
            if not name or key in seen:
                continue
            seen.add(key)
            modules.append(
                ArchitectureModule(
                    module_id=str(item.get("module_id") or f"M{idx}"),
                    name=name[:100],
                    path=str(item.get("path") or "").strip()[:160],
                    responsibility=str(item.get("responsibility") or item.get("summary") or "Core module").strip()[:300],
                    interfaces=[str(x).strip() for x in (item.get("interfaces") or []) if str(x).strip()][:8],
                )
            )
    return modules[:12]


def _coerce_milestones(raw_list: Any) -> List[ExecutionMilestone]:
    milestones: List[ExecutionMilestone] = []
    seen = set()
    if not isinstance(raw_list, list):
        return milestones
    for idx, item in enumerate(raw_list, start=1):
        if isinstance(item, ExecutionMilestone):
            key = item.title.strip().lower()
            if key and key not in seen:
                seen.add(key)
                milestones.append(item)
            continue
        if isinstance(item, dict):
            title = str(item.get("title") or item.get("name") or f"Milestone {idx}").strip()
            key = title.lower()
            if not title or key in seen:
                continue
            seen.add(key)
            mid = str(item.get("milestone_id") or f"MS{idx}")
            deliv = [str(x).strip() for x in (item.get("deliverables") or []) if str(x).strip()][:8]
            checks = [str(x).strip() for x in (item.get("acceptance_checks") or []) if str(x).strip()][:6]
            cp = str(item.get("copy_paste_prompt") or "").strip()[:1200]
            if not cp:
                cp = f"Implement {mid} ({title}): deliverables={'; '.join(deliv) or title}. Verify: {'; '.join(checks) or 'tests pass'}."
            milestones.append(
                ExecutionMilestone(
                    milestone_id=mid,
                    order=int(item.get("order") or len(milestones) + 1),
                    title=title[:140],
                    depends_on=[str(x).strip() for x in (item.get("depends_on") or []) if str(x).strip()][:6],
                    deliverables=deliv,
                    acceptance_checks=checks,
                    copy_paste_prompt=cp,
                )
            )
    return milestones[:10]


def _synthesize_architect_plan(
    *,
    db: Session,
    thread_id: str,
    envelopes: Sequence[CouncilTurnEnvelope],
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
    approved_prompt: str,
    inherited_blueprint: Dict[str, Any],
) -> Dict[str, Any]:
    """Deterministically merge structured Council modules, milestones, peer resolutions & risks."""
    turns_by_id = {str(t.get("id")): t for t in list_turns(db, thread_id) if t.get("id")}

    overview = ""
    tech_stack: List[str] = list(inherited_blueprint.get("tech_stack") or [])
    folder_structure: List[str] = list(inherited_blueprint.get("project_structure") or [])
    raw_modules: List[Any] = []
    raw_milestones: List[Any] = []
    risk_register: List[str] = []
    resolved_answers: List[str] = []
    owner_questions: List[str] = []
    prompts: List[str] = []

    for env in envelopes:
        if env.status != "ok":
            continue
        if not overview and env.summary:
            overview = env.summary
        for item in env.tech_stack:
            if item and item not in tech_stack:
                tech_stack.append(item)
        for item in env.project_structure:
            if item and item not in folder_structure:
                folder_structure.append(item)
        for r in env.swipe_away_risks:
            if r and r not in risk_register:
                risk_register.append(r)
        for ans in env.answers:
            note = f"[{env.provider_id} -> {ans.in_reply_to}]: {ans.answer}"
            if note not in resolved_answers:
                resolved_answers.append(note)
        for q in env.questions_for:
            if q.to_member == "owner" and q.question not in owner_questions:
                owner_questions.append(q.question)
        if env.copy_paste_prompt:
            prompts.append(env.copy_paste_prompt)

        turn = turns_by_id.get(str(env.raw_turn_id or ""))
        if turn and turn.get("content"):
            parsed = extract_json(str(turn["content"]))
            if isinstance(parsed, dict):
                raw_modules.extend(parsed.get("modules") or [])
                raw_milestones.extend(parsed.get("milestones") or [])
                for rk in parsed.get("risk_register") or []:
                    s = str(rk).strip()
                    if s and s not in risk_register:
                        risk_register.append(s)

    modules = _coerce_modules(raw_modules)
    if not modules:
        modules = [
            ArchitectureModule(
                module_id="M1",
                name="Core Domain & State",
                path="src/core/",
                responsibility=f"Core logic for {concept[:80]}",
                interfaces=["execute()", "validate()"],
            ),
            ArchitectureModule(
                module_id="M2",
                name="Verification & Tests",
                path="tests/",
                responsibility="Automated unit & integration verification",
                interfaces=["run_suite()"],
            ),
        ]

    milestones = _coerce_milestones(raw_milestones)
    if not milestones:
        milestones = [
            ExecutionMilestone(
                milestone_id="MS1",
                order=1,
                title="Scaffold & Core Contracts",
                depends_on=[],
                deliverables=[m.path or m.name for m in modules[:3]],
                acceptance_checks=["Core schemas & smoke tests pass"],
                copy_paste_prompt=f"MS1: Scaffold {', '.join(m.name for m in modules[:3])} for {concept[:120]} ({domain_type}).",
            ),
            ExecutionMilestone(
                milestone_id="MS2",
                order=2,
                title="Feature Implementation & Verification",
                depends_on=["MS1"],
                deliverables=["End-to-end feature flow", "Unit + integration suite"],
                acceptance_checks=["All tests green with zero regressions"],
                copy_paste_prompt=f"MS2: Implement {approved_prompt[:300] or concept[:200]} and verify all tests pass.",
            ),
        ]

    plat = ", ".join(target_platforms) if target_platforms else "cross-platform"
    ms_summary = "\n".join(f"{m.order}. [{m.milestone_id}] {m.title}: {m.copy_paste_prompt[:220]}" for m in milestones)
    master_prompt = prompts[-1] if prompts else (
        f"ARCHITECT EXECUTION PLAN ({domain_type}, {plat}) for: {concept}\n"
        f"Stack: {', '.join(tech_stack[:6]) or 'TBD'}\nMilestones:\n{ms_summary}"
    )
    if resolved_answers and prompts and "Peer Resolutions:" not in master_prompt:
        master_prompt = f"{master_prompt}\n\nPeer Resolutions:\n- " + "\n- ".join(resolved_answers[-4:])

    return {
        "architecture_overview": overview or f"Modular {domain_type} architecture ({len(modules)} modules, {len(milestones)} milestones) for {concept}",
        "tech_stack": tech_stack[:10],
        "folder_structure": folder_structure[:12],
        "modules": [m.model_dump(mode="json") for m in modules],
        "milestones": [m.model_dump(mode="json") for m in milestones],
        "risk_register": risk_register[:8],
        "resolved_peer_answers": resolved_answers[-8:],
        "open_questions": owner_questions[:5],
        "copy_paste_prompt": master_prompt[:2500],
    }


class ArchitectSessionManager:
    """Agent #2: transforms Researcher's approved prompt & Memory Capsule into milestone execution blueprints."""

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

    def _resolve_research_context(
        self,
        db: Session,
        req: ArchitectSessionCreateRequest,
    ) -> Tuple[Optional[str], Optional[str], str, str, List[str], str, List[str], List[str], Dict[str, Any], List[str]]:
        """Load approved Researcher session + Memory Capsule + prior decisions if `research_session_id` is given."""
        if not req.research_session_id:
            project_id = req.project_id or "viral_researcher"
            domain_type = req.domain_type or "general"
            prompt_txt = req.approved_prompt.strip()
            roster_ids = list(req.providers or FRONTIER_PANEL_PROVIDERS)
            return (
                None,
                None,
                domain_type,
                prompt_txt[:240],
                prompt_txt,
                roster_ids,
                project_id,
                list(req.target_platforms),
                [],
                {},
                list(req.target_platforms),
            )

        res_state = _load_session_snapshot(db, req.research_session_id)
        if res_state is None:
            raise KeyError(f"Unknown research session: {req.research_session_id}")
        if req.require_approved_research and res_state.status != "APPROVED_AND_HANDED_OFF":
            raise ValueError(
                f"Research session {req.research_session_id} is '{res_state.status}', not 'APPROVED_AND_HANDED_OFF'. "
                "Approve the Researcher session first (or pass require_approved_research=False)."
            )

        cap = get_capsule(db, res_state.thread_id) or {}
        inherited_decisions: List[str] = []
        for item in [*(res_state.decisions_summary or []), *(cap.get("decisions") or [])]:
            s = str(item).strip()
            if s and s not in inherited_decisions:
                inherited_decisions.append(s)
        inherited_constraints = [str(x).strip() for x in (cap.get("constraints") or []) if str(x).strip()]

        approved_prompt = (req.approved_prompt or res_state.copy_paste_prompt or res_state.concept).strip()
        project_id = req.project_id or res_state.project_id
        domain_type = req.domain_type or res_state.domain_type
        platforms = list(req.target_platforms or (res_state.handoff.target_platforms if res_state.handoff else []))
        roster_ids = list(
            req.providers
            or [m.get("provider_id") for m in res_state.council_roster if m.get("provider_id")]
            or FRONTIER_PANEL_PROVIDERS
        )
        return (
            res_state.session_id,
            res_state.thread_id,
            domain_type,
            res_state.concept,
            approved_prompt,
            roster_ids,
            project_id,
            inherited_constraints,
            inherited_decisions,
            dict(res_state.architecture_blueprint or {}),
            platforms,
        )

    async def start_session(
        self,
        req: ArchitectSessionCreateRequest,
        *,
        db: Optional[Session] = None,
    ) -> ArchitectSessionState:
        if db is None:
            with SessionLocal() as own_db:
                return await self.start_session(req, db=own_db)

        ensure_memory_tables(db.get_bind())
        (
            res_sid,
            res_tid,
            domain_type,
            concept,
            approved_prompt,
            default_roster_ids,
            project_id,
            inherited_constraints,
            inherited_decisions,
            inherited_blueprint,
            platforms,
        ) = self._resolve_research_context(db, req)

        wo_id = f"arch_{uuid.uuid4().hex[:10]}"
        roster: List[CouncilMemberSpec] = resolve_council_roster(
            providers=default_roster_ids,
            council_members=req.council_members,
        )
        roster_ids = [m.provider_id for m in roster]
        roster_view = [{"provider_id": m.provider_id, "role": m.role} for m in roster]

        thread = create_thread(
            db,
            title=f"Architect [{wo_id[:9]}]: {concept[:60]}",
            project_id=project_id,
            active_provider=roster_ids[0] if roster_ids else "chatgpt",
            fallback_chain=[*roster_ids, "ollama"],
            auto_failover=True,
            objective=f"Agent #2 Architect & Milestone Plan for {concept[:120]} (research={res_sid or 'standalone'})",
        )
        tid = thread["id"]
        upsert_capsule(
            db,
            thread_id=tid,
            objective=f"Architect modular plan & milestones for {concept[:120]}",
            summary_md=approved_prompt[:800],
            decisions=[f"Inherited from Researcher ({res_sid or 'direct'}): {d}" for d in inherited_decisions[:8]],
            constraints=inherited_constraints[:10],
            open_questions=[],
        )

        prior_ctx = fetch_prior_research_context(db, project_id=project_id, query=concept)
        router = DelegateRouter(
            self._orchestrator,
            max_concurrent_tabs=req.max_concurrent_tabs,
            delegate_name="architect_delegate",
        )

        def _kickoff_prompt(**kw: Any) -> str:
            return build_architect_kickoff_prompt(
                approved_research_prompt=approved_prompt,
                inherited_decisions=inherited_decisions,
                inherited_constraints=inherited_constraints,
                **kw,
            )

        all_envelopes, trace = await router.run_kickoff(
            db,
            thread_id=tid,
            project_id=project_id,
            roster=roster,
            concept=concept,
            domain_type=domain_type,
            target_platforms=platforms,
            avoided_topics=prior_ctx.get("avoided_topics") or [],
            prompt_builder=_kickoff_prompt,
        )

        hop_count = 0
        pending_peer_qs: List[CouncilDirectedQuestion] = [
            q for env in all_envelopes for q in env.questions_for if q.to_member != "owner"
        ]
        seen_qs = {q.question.strip().lower() for q in pending_peer_qs}

        for hop in range(1, req.max_hops + 1):
            if not pending_peer_qs:
                break
            hop_count = hop
            hop_envs, hop_trace = await router.route_peer_questions(
                db,
                thread_id=tid,
                project_id=project_id,
                roster=roster,
                questions=pending_peer_qs,
                hop_num=hop,
            )
            all_envelopes.extend(hop_envs)
            trace.extend(hop_trace)
            next_qs: List[CouncilDirectedQuestion] = []
            for env in hop_envs:
                for q in env.questions_for:
                    key = q.question.strip().lower()
                    if q.to_member != "owner" and key not in seen_qs:
                        seen_qs.add(key)
                        next_qs.append(q)
            pending_peer_qs = next_qs

        synth = _synthesize_architect_plan(
            db=db,
            thread_id=tid,
            envelopes=all_envelopes,
            concept=concept,
            domain_type=domain_type,
            target_platforms=platforms,
            approved_prompt=approved_prompt,
            inherited_blueprint=inherited_blueprint,
        )

        # Local AI (Ollama qwen3.5:9b via Antigravity SDK) compresses modules & milestones at $0 frontier cost
        digest = [
            {
                "member": e.provider_id,
                "role": e.role,
                "summary": e.summary,
                "answers": [a.model_dump() for a in e.answers],
                "prompt": e.copy_paste_prompt,
            }
            for e in all_envelopes
            if e.status == "ok"
        ]
        if digest:
            comp_prompt = (
                f"Synthesize {len(digest)} Architect Council turns ({domain_type}) + modules/milestones into one tight JSON plan.\n"
                f"CONCEPT: {concept}\nSEED MODULES: {json.dumps(synth['modules'], ensure_ascii=False)[:1500]}\n"
                f"SEED MILESTONES: {json.dumps(synth['milestones'], ensure_ascii=False)[:1800]}\n"
                f"TURNS: {json.dumps(digest, ensure_ascii=False)[:2500]}"
            )
            sdk_plan, _rt, _ = await run_antigravity_research_step(
                prompt=comp_prompt,
                system_instructions=_LOCAL_ARCHITECT_SYSTEM,
                response_schema=_ARCHITECT_SYNTH_SCHEMA,
                agent_factory=self._agent_factory,
            )
            if isinstance(sdk_plan, dict) and sdk_plan.get("copy_paste_prompt"):
                synth["architecture_overview"] = str(sdk_plan.get("architecture_overview") or synth["architecture_overview"])
                synth["tech_stack"] = list(sdk_plan.get("tech_stack") or synth["tech_stack"])
                synth["folder_structure"] = list(sdk_plan.get("folder_structure") or synth["folder_structure"])
                coerced_m = _coerce_modules(sdk_plan.get("modules"))
                if coerced_m:
                    synth["modules"] = [m.model_dump(mode="json") for m in coerced_m]
                coerced_ms = _coerce_milestones(sdk_plan.get("milestones"))
                if coerced_ms:
                    synth["milestones"] = [m.model_dump(mode="json") for m in coerced_ms]
                synth["risk_register"] = list(sdk_plan.get("risk_register") or synth["risk_register"])
                synth["copy_paste_prompt"] = str(sdk_plan["copy_paste_prompt"])[:2500]

        # Blind N-member consensus sign-off on the synthesized architecture & milestones
        gate_prompt = build_architect_consensus_prompt(
            concept=concept,
            domain_type=domain_type,
            target_platforms=platforms,
            blueprint_json=json.dumps(synth, ensure_ascii=False),
            revision_num=hop_count,
        )
        bc_gate = await self._orchestrator.broadcast_compare(db, thread_id=tid, user_message=gate_prompt, providers=roster_ids)
        votes = []
        owner_questions: List[str] = list(synth.get("open_questions") or [])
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
                    msg_id=f"arch_vote_{pid}",
                    round_num=hop_count + 1,
                    from_member=pid,
                    to_member="architect_consensus",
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
        n_tot = len(roster_ids)
        consensus_label = (
            f"APPROVED_{n_tot}_OF_{n_tot}"
            if cons.unanimous_3_of_3
            else ("DEGRADED_QUORUM" if cons.unavailable_providers else "HUMAN_TIEBREAK_REQUIRED")
        )
        if not owner_questions and not cons.unanimous_3_of_3:
            owner_questions = cons.blocking_reasons[:3] or cons.merged_critiques[:3]

        status = "AWAITING_FINAL_APPROVAL" if (cons.unanimous_3_of_3 and not owner_questions) else "NEEDS_CLARIFICATION"

        log_research_decision(
            db,
            project_id=project_id,
            thread_id=tid,
            kind="architect_proposal",
            title=f"Architect ({domain_type}): {concept[:65]} ({consensus_label}, {len(synth['milestones'])} milestones)",
            detail_obj={
                "research_session_id": res_sid,
                "modules": synth["modules"],
                "milestones": synth["milestones"],
                "consensus": cons.model_dump(mode="json"),
            },
            provider_id="agent:architect",
        )
        update_research_capsule(
            db,
            thread_id=tid,
            summary_md=synth["architecture_overview"],
            decisions=[
                f"Architect Plan ({len(synth['modules'])} modules, {len(synth['milestones'])} milestones): {synth['architecture_overview'][:100]}"
            ],
            open_questions=owner_questions[:6],
        )

        modules = _coerce_modules(synth["modules"])
        milestones = _coerce_milestones(synth["milestones"])
        handoff = ArchitectPlanPacket(
            session_id=tid,
            thread_id=tid,
            research_session_id=res_sid,
            research_thread_id=res_tid,
            project_id=project_id,
            work_order_id=wo_id,
            domain_type=domain_type,  # type: ignore[arg-type]
            target_platforms=platforms,
            architecture_overview=synth["architecture_overview"],
            tech_stack=synth["tech_stack"],
            folder_structure=synth["folder_structure"],
            modules=modules,
            milestones=milestones,
            risk_register=synth["risk_register"],
            consensus_status=consensus_label,
            master_copy_paste_prompt=synth["copy_paste_prompt"],
        )

        state = ArchitectSessionState(
            session_id=tid,
            thread_id=tid,
            research_session_id=res_sid,
            research_thread_id=res_tid,
            project_id=project_id,
            domain_type=domain_type,  # type: ignore[arg-type]
            concept=concept,
            status=status,  # type: ignore[arg-type]
            round_num=1,
            hop_count=hop_count,
            consensus_status=consensus_label,
            council_roster=roster_view,
            inherited_decisions=inherited_decisions[:8],
            decisions_summary=[
                synth["architecture_overview"],
                *[f"{m.milestone_id}: {m.title}" for m in milestones[:4]],
            ],
            modules=modules,
            milestones=milestones,
            risk_register=synth["risk_register"],
            open_questions=owner_questions[:6],
            copy_paste_prompt=synth["copy_paste_prompt"],
            provenance_trace=[p.model_dump(mode="json") for p in trace],
            handoff=handoff,
        )
        _save_architect_snapshot(db, state)
        return state

    def get_session(self, session_id: str, *, db: Optional[Session] = None) -> Optional[ArchitectSessionState]:
        if db is None:
            with SessionLocal() as own_db:
                return self.get_session(session_id, db=own_db)
        return _load_architect_snapshot(db, session_id)

    async def reply_session(
        self,
        session_id: str,
        reply_req: ArchitectSessionReplyRequest,
        *,
        db: Optional[Session] = None,
    ) -> ArchitectSessionState:
        if db is None:
            with SessionLocal() as own_db:
                return await self.reply_session(session_id, reply_req, db=own_db)

        state = _load_architect_snapshot(db, session_id)
        if state is None:
            raise KeyError(f"Unknown architect session: {session_id}")

        state.round_num += 1
        now_iso = datetime.now(timezone.utc).isoformat()
        reply_msg_id = f"arch_rep_r{state.round_num}_{uuid.uuid4().hex[:6]}"
        append_turn(
            db,
            thread_id=state.thread_id,
            role="user",
            provider_id="owner",
            content=reply_req.message.strip(),
            metadata={"architect_round": state.round_num, "ask_frontier": reply_req.ask_frontier, "msg_id": reply_msg_id},
        )
        state.provenance_trace.append(
            ProvenanceEntry(
                msg_id=reply_msg_id,
                round_num=state.round_num,
                from_member="owner",
                to_member=",".join(reply_req.target_members) if reply_req.target_members else "architect_delegate",
                kind="owner_reply",
                summary=reply_req.message.strip()[:180],
                timestamp=now_iso,
            ).model_dump(mode="json")
        )

        # $0 token path: Local AI (qwen3.5:9b) adjusts milestones / prompt cleanly
        if not reply_req.ask_frontier:
            local_prompt = (
                f"Apply this local architectural/milestone adjustment without altering approved goals.\n"
                f"CURRENT PROMPT: {state.copy_paste_prompt}\n"
                f"ADJUSTMENT: {reply_req.message.strip()}\nReturn compact JSON with architecture_overview, milestones, copy_paste_prompt."
            )
            sdk_out, _rt, _ = await run_antigravity_research_step(
                prompt=local_prompt,
                system_instructions=_LOCAL_ARCHITECT_SYSTEM,
                agent_factory=self._agent_factory,
            )
            if isinstance(sdk_out, dict):
                if sdk_out.get("copy_paste_prompt"):
                    state.copy_paste_prompt = str(sdk_out["copy_paste_prompt"])[:2500]
                coerced_ms = _coerce_milestones(sdk_out.get("milestones"))
                if coerced_ms:
                    state.milestones = coerced_ms
            else:
                state.copy_paste_prompt = f"{state.copy_paste_prompt}\n\n[Architect Constraint]: {reply_req.message.strip()}"[:2500]

            state.decisions_summary.append(f"Local refinement: {reply_req.message.strip()[:110]}")
            state.open_questions = []
            state.status = "AWAITING_FINAL_APPROVAL"
            update_research_capsule(
                db,
                thread_id=state.thread_id,
                decisions=[f"Local R{state.round_num}: {reply_req.message.strip()[:100]}"],
                open_questions=[],
            )
            _save_architect_snapshot(db, state)
            return state

        roster_ids = list(
            reply_req.target_members
            or [m.get("provider_id") for m in state.council_roster if m.get("provider_id")]
            or FRONTIER_PANEL_PROVIDERS
        )
        follow = build_architect_followup_prompt(
            concept=state.concept,
            domain_type=state.domain_type,
            prior_overview=state.decisions_summary[0] if state.decisions_summary else state.concept,
            milestone_titles=[f"{m.milestone_id}:{m.title}" for m in state.milestones],
            user_or_agent_message=reply_req.message.strip(),
        )
        bc = await self._orchestrator.broadcast_compare(db, thread_id=state.thread_id, user_message=follow, providers=roster_ids)
        votes = []
        new_questions: List[str] = []
        new_decs: List[str] = []
        updated_prompts: List[str] = []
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
                    msg_id=f"arch_r{state.round_num}_{pid}",
                    round_num=state.round_num,
                    from_member=pid,
                    to_member="owner",
                    in_reply_to=reply_msg_id,
                    kind="council_vote",
                    summary=f"{v.verdict} ({v.weighted_score}/10)",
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
            kind="architect_followup",
            title=f"Architect R{state.round_num}: {state.consensus_status}",
            detail_obj={"message": reply_req.message.strip(), "consensus": cons.model_dump(mode="json")},
            provider_id="agent:architect",
        )
        update_research_capsule(
            db,
            thread_id=state.thread_id,
            decisions=state.decisions_summary,
            open_questions=state.open_questions,
        )
        _save_architect_snapshot(db, state)
        return state

    def approve_session(
        self,
        session_id: str,
        approve_req: ArchitectSessionApproveRequest,
        *,
        db: Optional[Session] = None,
    ) -> ArchitectSessionState:
        """Explicit final approval gate locking modules, milestones & copy-paste prompt into Shared Memory."""
        if db is None:
            with SessionLocal() as own_db:
                return self.approve_session(session_id, approve_req, db=own_db)

        state = _load_architect_snapshot(db, session_id)
        if state is None:
            raise KeyError(f"Unknown architect session: {session_id}")

        if not approve_req.approved:
            state.status = "NEEDS_CLARIFICATION"
            if approve_req.note:
                state.open_questions = [approve_req.note]
            log_research_decision(
                db,
                project_id=state.project_id,
                thread_id=state.thread_id,
                kind="architect_approval_deferred",
                title=f"Architect approval deferred: {state.concept[:80]}",
                detail_obj=approve_req.note or "Owner requested further iteration",
                provider_id="agent:architect",
            )
            _save_architect_snapshot(db, state)
            return state

        if state.handoff is not None:
            state.handoff.modules = state.modules
            state.handoff.milestones = state.milestones
            state.handoff.master_copy_paste_prompt = state.copy_paste_prompt
            state.handoff.consensus_status = state.consensus_status

        log_research_decision(
            db,
            project_id=state.project_id,
            thread_id=state.thread_id,
            kind="final_approved_architecture",
            title=f"Approved Architect Plan ({state.domain_type}): {state.concept[:90]}",
            detail_obj={
                "research_session_id": state.research_session_id,
                "modules": [m.model_dump(mode="json") for m in state.modules],
                "milestones": [m.model_dump(mode="json") for m in state.milestones],
                "copy_paste_prompt": state.copy_paste_prompt,
                "override_reason": approve_req.override_reason,
                "note": approve_req.note,
            },
            provider_id="agent:architect",
        )
        update_research_capsule(
            db,
            thread_id=state.thread_id,
            summary_md=f"APPROVED ARCHITECT PLAN ({state.domain_type}): {state.concept}",
            decisions=[
                *state.decisions_summary,
                f"Locked {len(state.modules)} modules & {len(state.milestones)} milestones for execution",
            ],
            open_questions=[],
        )
        state.provenance_trace.append(
            ProvenanceEntry(
                msg_id=f"arch_app_{uuid.uuid4().hex[:6]}",
                round_num=state.round_num,
                from_member="owner",
                to_member="executor_agent",
                kind="final_approval",
                summary=approve_req.note or "Approved Architect milestones for execution",
                timestamp=datetime.now(timezone.utc).isoformat(),
            ).model_dump(mode="json")
        )
        state.open_questions = []
        state.status = "APPROVED_AND_HANDED_OFF"

        if self._bus is not None and state.handoff is not None:
            try:
                self._bus.send(
                    kind="handoff",
                    sender="director",
                    recipient="engineer",
                    channel_id="default",
                    work_order_id=state.handoff.work_order_id,
                    stage_key="architecture",
                    subject=f"Architect Plan Approved ({len(state.milestones)} milestones): {state.concept[:90]}",
                    body=state.handoff.model_dump(mode="json"),
                )
            except Exception as exc:  # noqa: BLE001
                import logging  # noqa: PLC0415

                logging.getLogger("panelflow.studio_team.viral.architect").warning("MessageBus handoff skipped (%s)", exc)

        _save_architect_snapshot(db, state)
        return state
