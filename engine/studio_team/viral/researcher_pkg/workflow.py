"""Deterministic 4-phase Researcher Agent state machine backed by Antigravity SDK, Browser Bridge & Shared Memory."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import uuid
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from engine.database.session import SessionLocal
from engine.memory.orchestrator import ChatOrchestrator
from engine.memory.store import append_turn
from engine.studio_team.bus import MessageBus

from ..models import TrendingAngle, TrendingConcept
from .agent_runner import AgentFactory, run_antigravity_research_step
from .consensus import (
    build_angle_gate_prompt,
    build_script_gate_prompt,
    build_trend_discovery_prompt,
    evaluate_consensus,
    parse_provider_vote,
    parse_trend_candidates_from_text,
)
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
    ProviderVote,
    ResearchHandoffPacket,
    ResearchRunRequest,
    SceneBeat,
    ScriptDraft,
    TrendCandidate,
)

log = logging.getLogger("panelflow.studio_team.viral.researcher_workflow")

_SYNTHESIS_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["ranked_candidates"],
    "properties": {
        "ranked_candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["topic", "hook", "angle", "why_trending"],
                "properties": {
                    "topic": {"type": "string"},
                    "hook": {"type": "string"},
                    "angle": {"type": "string"},
                    "why_trending": {"type": "string"},
                    "presentation_format": {"type": "string"},
                    "target_audience": {"type": "string"},
                },
            },
        }
    },
}

_SCRIPT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": ["title", "hook_line", "angle_thesis", "scenes", "cta_line"],
    "properties": {
        "title": {"type": "string"},
        "hook_line": {"type": "string"},
        "angle_thesis": {"type": "string"},
        "scenes": {
            "type": "array",
            "minItems": 4,
            "maxItems": 7,
            "items": {
                "type": "object",
                "required": ["scene_id", "duration_sec", "narration", "visual_intent"],
                "properties": {
                    "scene_id": {"type": "integer"},
                    "duration_sec": {"type": "number"},
                    "narration": {"type": "string"},
                    "on_screen_text": {"type": "string"},
                    "visual_intent": {"type": "string"},
                    "pattern_interrupt": {"type": "string"},
                    "sfx_or_music_cue": {"type": "string"},
                },
            },
        },
        "cta_line": {"type": "string"},
    },
}

_AGENT_SYSTEM = (
    "You are Agent #1 (Lead Viral Researcher & Script Architect) built with Antigravity SDK inside PanelFlow Studio. "
    "You synthesize live frontier market discoveries from ChatGPT, Meta AI, and Gemini, respect past rejected topics "
    "in shared memory, craft sharp retention-first angles and scripts, and output strict JSON matching schema. "
    "You never self-approve gates—only the deterministic Consensus Engine approves 3/3 agreement."
)


def _fallback_script(cand: TrendCandidate, req: ResearchRunRequest, critiques: Sequence[str] = ()) -> ScriptDraft:
    """Deterministic structured script builder when local LLM synthesis is offline."""
    critique_note = f" (Refined for: {critiques[0][:60]})" if critiques else ""
    scenes = [
        SceneBeat(
            scene_id=1,
            duration_sec=3.5,
            narration=f"Nobody expected {cand.topic} to blow up like this today.",
            on_screen_text=cand.hook.upper()[:36],
            visual_intent=f"Dramatic close-up reaction shot introducing {cand.topic} in {req.visual_style} style{critique_note}",
            pattern_interrupt="Fast punch-in zoom + bold headline sting",
            sfx_or_music_cue="Sub-bass hit + whoosh",
        ),
        SceneBeat(
            scene_id=2,
            duration_sec=5.5,
            narration=f"Here is why everyone is talking about {cand.angle[:120]}.",
            on_screen_text="THE REAL REASON",
            visual_intent=f"Split comparison scene illustrating {cand.why_trending[:90]} in crisp {req.visual_style} motion",
            pattern_interrupt="Whip pan to proof card",
            sfx_or_music_cue="Rising synth pulse",
        ),
        SceneBeat(
            scene_id=3,
            duration_sec=6.0,
            narration="Most people miss the hidden catch that flips the whole story upside down.",
            on_screen_text="WATCH CLOSELY",
            visual_intent=f"Hero discovers unexpected contradiction behind {cand.topic} with expressive reaction",
            pattern_interrupt="Sudden beat drop + highlight glow",
            sfx_or_music_cue="Tension riser + chime",
        ),
        SceneBeat(
            scene_id=4,
            duration_sec=5.5,
            narration="And that single twist explains why views and debates exploded overnight.",
            on_screen_text="THE TWIST",
            visual_intent=f"Payoff reveal frame showing consequence of {cand.topic} in bold contrast",
            pattern_interrupt="Freeze-frame spotlight",
            sfx_or_music_cue="Clean impact chord",
        ),
        SceneBeat(
            scene_id=5,
            duration_sec=4.5,
            narration="Do you agree with this take, or did everyone overreact? Drop your take below.",
            on_screen_text="COMMENT BELOW",
            visual_intent="Loopable final pose pointing back toward opening hook prop",
            pattern_interrupt="Loop snap cut",
            sfx_or_music_cue="Clean fade",
        ),
    ]
    return ScriptDraft(
        title=cand.topic[:110],
        hook_line=cand.hook[:80],
        chosen_topic=cand.topic,
        angle_thesis=cand.angle,
        presentation_format=cand.presentation_format,
        visual_style=req.visual_style,
        target_duration_sec=req.target_duration_sec,
        scenes=scenes,
        cta_line="Comment your take below and follow for part two.",
    )


class FrontierResearcherWorkflow:
    """Runs the 4-phase Antigravity + 3-Frontier Consensus Researcher pipeline with full Shared Memory traceability."""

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

    def _make_python_tools(
        self,
        *,
        db: Session,
        project_id: str,
        thread_id: str,
    ) -> List[Callable[..., Any]]:
        """Typed PythonTool callables bound to this Researcher run's Shared Memory & DB session."""

        def search_studio_memory(query: str, limit: int = 6) -> Dict[str, Any]:
            """Search shared project memory for previously approved or rejected topics and decisions."""
            return fetch_prior_research_context(db, project_id=project_id, query=query, limit=limit)

        def record_research_note(kind: str, title: str, detail_json: str) -> Dict[str, Any]:
            """Record a structured research decision or rejection note into persistent shared memory."""
            did = log_research_decision(
                db,
                project_id=project_id,
                thread_id=thread_id,
                kind=kind,
                title=title,
                detail_obj=detail_json,
            )
            return {"recorded": True, "decision_id": did}

        return [search_studio_memory, record_research_note]

    async def _broadcast_panel(
        self,
        db: Session,
        *,
        thread_id: str,
        prompt: str,
        providers: Sequence[str],
    ) -> Dict[str, Dict[str, Any]]:
        """Query ChatGPT, Meta AI, and Gemini identically via ChatOrchestrator.broadcast_compare."""
        res = await self._orchestrator.broadcast_compare(
            db,
            thread_id=thread_id,
            user_message=prompt,
            providers=list(providers),
        )
        out: Dict[str, Dict[str, Any]] = {}
        for item in res.get("responses") or []:
            pid = str(item.get("provider_id") or "")
            if not pid:
                continue
            turn = item.get("turn") or {}
            out[pid] = {
                "success": bool(item.get("success")),
                "text": str(turn.get("content") or ""),
                "turn_id": turn.get("id"),
                "error": str(item.get("error") or ""),
            }
        return out

    async def _synthesize_candidates(
        self,
        *,
        raw_by_provider: Dict[str, str],
        req: ResearchRunRequest,
        prior_ctx: Dict[str, Any],
        python_tools: Sequence[Callable[..., Any]],
    ) -> Tuple[List[TrendCandidate], str]:
        parsed_cands = parse_trend_candidates_from_text(raw_by_provider, fallback_niche=req.niche_hint)
        runtime_used = "deterministic:parser"
        if req.prefer_antigravity_sdk and raw_by_provider:
            synth_prompt = (
                f"Synthesize and rank the top {req.max_candidates} trending video ideas for a {req.target_duration_sec}s {req.format_type} "
                f"channel (niche={req.niche_hint}). Avoid already tried topics: {prior_ctx.get('avoided_topics', [])}.\n\n"
                f"RAW DISCOVERIES:\n{json.dumps(raw_by_provider, ensure_ascii=False)[:6000]}\n\n"
                "Return JSON with key ranked_candidates=[{topic, hook, angle, why_trending, presentation_format, target_audience}]."
            )
            sdk_data, rt_label, _ = await run_antigravity_research_step(
                prompt=synth_prompt,
                system_instructions=_AGENT_SYSTEM,
                python_tools=python_tools,
                response_schema=_SYNTHESIS_SCHEMA,
                agent_factory=self._agent_factory,
            )
            if rt_label.startswith("antigravity:") and sdk_data and isinstance(sdk_data.get("ranked_candidates"), list):
                runtime_used = rt_label
                refined: List[TrendCandidate] = []
                for idx, item in enumerate(sdk_data["ranked_candidates"][: req.max_candidates], start=1):
                    if not isinstance(item, dict) or not item.get("topic"):
                        continue
                    refined.append(
                        TrendCandidate(
                            candidate_id=f"cand_{idx}",
                            topic=str(item["topic"])[:180],
                            hook=str(item.get("hook") or item["topic"])[:80],
                            angle=str(item.get("angle") or item["topic"])[:400],
                            why_trending=str(item.get("why_trending") or "Cross-frontier synthesis")[:400],
                            proposed_by=list(raw_by_provider.keys()),
                            overlap_count=len(raw_by_provider),
                            presentation_format=str(item.get("presentation_format") or "relatable_comedy"),
                            target_audience=str(item.get("target_audience") or f"{req.niche_hint} viewers"),
                        )
                    )
                if refined:
                    parsed_cands = refined
            elif rt_label.startswith("antigravity:"):
                runtime_used = rt_label

        if not parsed_cands:
            parsed_cands = [
                TrendCandidate(
                    candidate_id="cand_1",
                    topic=req.niche_hint[:140],
                    hook="WAIT FOR THE TWIST",
                    angle=f"High-curiosity breakdown of {req.niche_hint}",
                    why_trending="Owner topic focus fallback",
                    proposed_by=list(req.providers),
                    overlap_count=1,
                )
            ]
        return parsed_cands[: req.max_candidates], runtime_used

    async def _revise_angle(
        self,
        *,
        cand: TrendCandidate,
        critiques: Sequence[str],
        req: ResearchRunRequest,
        python_tools: Sequence[Callable[..., Any]],
    ) -> TrendCandidate:
        updated = cand.model_copy()
        if req.prefer_antigravity_sdk:
            prompt = (
                f"Revise this video topic angle to fix all frontier critic objections.\n"
                f"TOPIC: {cand.topic}\nHOOK: {cand.hook}\nANGLE: {cand.angle}\n"
                f"CRITIQUES TO FIX:\n- " + "\n- ".join(critiques[:6]) + "\n\n"
                'Return JSON: {"ranked_candidates":[{"topic":...,"hook":...,"angle":...,"why_trending":...}]}'
            )
            sdk_data, rt, _ = await run_antigravity_research_step(
                prompt=prompt,
                system_instructions=_AGENT_SYSTEM,
                python_tools=python_tools,
                response_schema=_SYNTHESIS_SCHEMA,
                agent_factory=self._agent_factory,
            )
            if rt.startswith("antigravity:") and sdk_data and isinstance(sdk_data.get("ranked_candidates"), list) and sdk_data["ranked_candidates"]:
                first = sdk_data["ranked_candidates"][0]
                if isinstance(first, dict) and first.get("angle"):
                    updated.hook = str(first.get("hook") or updated.hook)[:80]
                    updated.angle = str(first.get("angle") or updated.angle)[:400]
                    return updated
        if critiques:
            updated.angle = f"{cand.angle[:240]} |Sharpened hook & payoff addressing: {critiques[0][:120]}"
            updated.hook = f"{cand.hook[:48]} (NO CLICKBAIT)" if len(cand.hook) < 40 else cand.hook
        return updated

    async def _draft_or_revise_script(
        self,
        *,
        cand: TrendCandidate,
        req: ResearchRunRequest,
        critiques: Sequence[str],
        python_tools: Sequence[Callable[..., Any]],
    ) -> Tuple[ScriptDraft, str]:
        runtime_used = "deterministic:script"
        if req.prefer_antigravity_sdk:
            critique_block = "\nCRITIQUES TO ADDRESS:\n- " + "\n- ".join(critiques[:6]) if critiques else ""
            prompt = (
                f"Write a {req.target_duration_sec}s {req.format_type} script in {req.visual_style} style.\n"
                f"TOPIC: {cand.topic}\nHOOK: {cand.hook}\nANGLE: {cand.angle}\n"
                f"TREND CONTEXT: {cand.why_trending}{critique_block}\n\n"
                "Create 4-6 crisp visual scenes with narration, on_screen_text, pattern_interrupt, and CTA."
            )
            sdk_data, rt, _ = await run_antigravity_research_step(
                prompt=prompt,
                system_instructions=_AGENT_SYSTEM,
                python_tools=python_tools,
                response_schema=_SCRIPT_SCHEMA,
                agent_factory=self._agent_factory,
            )
            if rt.startswith("antigravity:") and sdk_data and isinstance(sdk_data.get("scenes"), list):
                runtime_used = rt
                scenes = [
                    SceneBeat(
                        scene_id=int(s.get("scene_id") or idx),
                        duration_sec=float(s.get("duration_sec") or 5.0),
                        narration=str(s.get("narration") or ""),
                        on_screen_text=str(s.get("on_screen_text") or ""),
                        visual_intent=str(s.get("visual_intent") or ""),
                        pattern_interrupt=str(s.get("pattern_interrupt") or ""),
                        sfx_or_music_cue=str(s.get("sfx_or_music_cue") or ""),
                    )
                    for idx, s in enumerate(sdk_data["scenes"][:7], start=1)
                    if isinstance(s, dict) and s.get("narration")
                ]
                if scenes:
                    return (
                        ScriptDraft(
                            title=str(sdk_data.get("title") or cand.topic)[:120],
                            hook_line=str(sdk_data.get("hook_line") or cand.hook)[:90],
                            chosen_topic=cand.topic,
                            angle_thesis=str(sdk_data.get("angle_thesis") or cand.angle),
                            presentation_format=cand.presentation_format,
                            visual_style=req.visual_style,
                            target_duration_sec=req.target_duration_sec,
                            scenes=scenes,
                            cta_line=str(sdk_data.get("cta_line") or "Comment your thoughts below."),
                        ),
                        runtime_used,
                    )
        return _fallback_script(cand, req, critiques), runtime_used

    async def run(self, req: ResearchRunRequest, db: Optional[Session] = None) -> ResearchHandoffPacket:
        """Execute full 4-phase Research -> 3/3 Views Gate -> 3/3 Script Sign-Off -> Handoff."""
        if db is None:
            with SessionLocal() as own_db:
                return await self.run(req, db=own_db)

        wo_id = req.work_order_id or f"wo_{uuid.uuid4().hex[:10]}"
        providers = list(req.providers or FRONTIER_PANEL_PROVIDERS)
        thread = ensure_research_thread(db, project_id=req.project_id, work_order_id=wo_id, niche_hint=req.niche_hint)
        tid = thread["id"]
        prior_ctx = fetch_prior_research_context(db, project_id=req.project_id, query=req.niche_hint)
        python_tools = self._make_python_tools(db=db, project_id=req.project_id, thread_id=tid)
        decision_ids: List[str] = []

        # Phase 1: DISCOVER ("What are the trending topics today?")
        date_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        q1_prompt = build_trend_discovery_prompt(
            niche_hint=req.niche_hint,
            date_iso=date_iso,
            avoided_topics=prior_ctx.get("avoided_topics") or [],
            format_type=req.format_type,
        )
        q1_res = await self._broadcast_panel(db, thread_id=tid, prompt=q1_prompt, providers=providers)
        raw_by_pid = {pid: r["text"] for pid, r in q1_res.items() if r["success"] and r["text"]}
        candidates, synth_rt = await self._synthesize_candidates(
            raw_by_provider=raw_by_pid, req=req, prior_ctx=prior_ctx, python_tools=python_tools
        )
        decision_ids.append(
            log_research_decision(
                db,
                project_id=req.project_id,
                thread_id=tid,
                kind="trend_shortlist",
                title=f"Shortlisted {len(candidates)} trending candidate(s) on {date_iso}",
                detail_obj=[c.model_dump(mode="json") for c in candidates],
            )
        )
        update_research_capsule(
            db,
            thread_id=tid,
            summary_md=f"Phase 1 DISCOVER collected {len(candidates)} candidates from {list(raw_by_pid.keys())}.",
            decisions=[f"Trending shortlist ({date_iso}): {', '.join(c.topic[:50] for c in candidates)}"],
        )

        # Phase 2: ANGLE_GATE (strict 3/3 unanimous consensus on projected views & retention)
        chosen_cand: Optional[TrendCandidate] = None
        angle_result: Optional[ConsensusResult] = None
        rejected_candidates: List[Dict[str, str]] = []

        for cand in candidates:
            cur_cand = cand
            cand_passed = False
            last_res: Optional[ConsensusResult] = None
            for rev in range(req.max_revisions + 1):
                q2_prompt = build_angle_gate_prompt(
                    candidate=cur_cand,
                    format_type=req.format_type,
                    target_duration_sec=req.target_duration_sec,
                    revision_num=rev,
                )
                q2_res = await self._broadcast_panel(db, thread_id=tid, prompt=q2_prompt, providers=providers)
                votes = [
                    parse_provider_vote(
                        provider=pid,
                        raw_text=(q2_res.get(pid) or {}).get("text", ""),
                        gate_kind="angle",
                        success=bool((q2_res.get(pid) or {}).get("success")),
                        error=(q2_res.get(pid) or {}).get("error", ""),
                        raw_turn_id=(q2_res.get(pid) or {}).get("turn_id"),
                    )
                    for pid in providers
                ]
                last_res = evaluate_consensus(
                    gate_kind="angle",
                    candidate_id=cur_cand.candidate_id,
                    revision_num=rev,
                    votes=votes,
                    expected_providers=providers,
                )
                decision_ids.append(
                    log_research_decision(
                        db,
                        project_id=req.project_id,
                        thread_id=tid,
                        kind="angle_vote",
                        title=f"Angle vote ({cur_cand.topic[:60]}) rev {rev}: {last_res.status} ({last_res.approve_count}/{len(providers)})",
                        detail_obj=last_res.model_dump(mode="json"),
                    )
                )
                if last_res.status == "APPROVED":
                    chosen_cand = cur_cand
                    angle_result = last_res
                    cand_passed = True
                    decision_ids.append(
                        log_research_decision(
                            db,
                            project_id=req.project_id,
                            thread_id=tid,
                            kind="angle_approved",
                            title=cur_cand.topic,
                            detail_obj={"candidate": cur_cand.model_dump(mode="json"), "consensus": last_res.model_dump(mode="json")},
                        )
                    )
                    break
                if last_res.status in ("HARD_VETO", "DEGRADED_QUORUM") or rev >= req.max_revisions:
                    break
                cur_cand = await self._revise_angle(
                    cand=cur_cand, critiques=last_res.merged_critiques, req=req, python_tools=python_tools
                )

            if cand_passed:
                break
            reason = "; ".join((last_res.blocking_reasons if last_res else ["No consensus"])[:3])
            rejected_candidates.append({"topic": cur_cand.topic, "reason": reason})
            decision_ids.append(
                log_research_decision(
                    db,
                    project_id=req.project_id,
                    thread_id=tid,
                    kind="angle_rejected",
                    title=cur_cand.topic,
                    detail_obj={"reason": reason, "consensus": last_res.model_dump(mode="json") if last_res else {}},
                )
            )
            if chosen_cand is None and angle_result is None:
                # Keep best evaluated candidate in case all candidates stall at tie-break/degraded quorum
                chosen_cand = cur_cand
                angle_result = last_res
            elif last_res and angle_result and last_res.mean_weighted_score > angle_result.mean_weighted_score:
                chosen_cand = cur_cand
                angle_result = last_res

        assert chosen_cand is not None and angle_result is not None
        if angle_result.status != "APPROVED" and angle_result.status == "REVISE":
            angle_result.status = "HUMAN_TIEBREAK"

        update_research_capsule(
            db,
            thread_id=tid,
            decisions=[f"Selected topic ({angle_result.status}): {chosen_cand.topic}"],
            constraints=[f"Rejected: {r['topic'][:40]} ({r['reason'][:60]})" for r in rejected_candidates],
        )

        # Phase 3: SCRIPT_GATE (build video script & verify 3/3 frontier agreement)
        script_draft: Optional[ScriptDraft] = None
        script_result: Optional[ConsensusResult] = None
        script_rt = synth_rt
        critiques = list(angle_result.merged_critiques)

        for rev in range(req.max_revisions + 1):
            script_draft, script_rt = await self._draft_or_revise_script(
                cand=chosen_cand, req=req, critiques=critiques, python_tools=python_tools
            )
            q3_prompt = build_script_gate_prompt(script=script_draft)
            q3_res = await self._broadcast_panel(db, thread_id=tid, prompt=q3_prompt, providers=providers)
            votes = [
                parse_provider_vote(
                    provider=pid,
                    raw_text=(q3_res.get(pid) or {}).get("text", ""),
                    gate_kind="script",
                    success=bool((q3_res.get(pid) or {}).get("success")),
                    error=(q3_res.get(pid) or {}).get("error", ""),
                    raw_turn_id=(q3_res.get(pid) or {}).get("turn_id"),
                )
                for pid in providers
            ]
            script_result = evaluate_consensus(
                gate_kind="script",
                candidate_id=chosen_cand.candidate_id,
                revision_num=rev,
                votes=votes,
                expected_providers=providers,
            )
            decision_ids.append(
                log_research_decision(
                    db,
                    project_id=req.project_id,
                    thread_id=tid,
                    kind="script_vote",
                    title=f"Script vote ({script_draft.title[:50]}) rev {rev}: {script_result.status} ({script_result.approve_count}/{len(providers)})",
                    detail_obj=script_result.model_dump(mode="json"),
                )
            )
            if script_result.status == "APPROVED":
                decision_ids.append(
                    log_research_decision(
                        db,
                        project_id=req.project_id,
                        thread_id=tid,
                        kind="script_approved",
                        title=script_draft.title,
                        detail_obj=script_draft.model_dump(mode="json"),
                    )
                )
                break
            critiques = list(script_result.merged_critiques)
            if script_result.status in ("HARD_VETO", "DEGRADED_QUORUM") or rev >= req.max_revisions:
                if script_result.status == "REVISE":
                    script_result.status = "HUMAN_TIEBREAK"
                break

        assert script_draft is not None and script_result is not None
        if angle_result.status == "APPROVED" and script_result.status == "APPROVED":
            final_status = "APPROVED_3_OF_3"
        elif angle_result.status == "DEGRADED_QUORUM" or script_result.status == "DEGRADED_QUORUM":
            final_status = "DEGRADED_QUORUM"
        else:
            final_status = "HUMAN_TIEBREAK_REQUIRED"

        watchout_risks = list(dict.fromkeys([*angle_result.merged_critiques, *script_result.merged_critiques]))[:10]
        compliance_watchouts = sorted({
            flag
            for res in (angle_result, script_result)
            for v in res.votes
            for flag in v.hard_veto_flags
        })

        handoff = ResearchHandoffPacket(
            project_id=req.project_id,
            work_order_id=wo_id,
            thread_id=tid,
            format_type=req.format_type,
            target_duration_sec=req.target_duration_sec,
            title=script_draft.title,
            hook_line=script_draft.hook_line,
            chosen_topic=script_draft.chosen_topic,
            angle_thesis=script_draft.angle_thesis,
            presentation_format=script_draft.presentation_format,
            visual_style=script_draft.visual_style,
            scenes=script_draft.scenes,
            cta_line=script_draft.cta_line,
            consensus_status=final_status,
            angle_consensus=angle_result.model_dump(mode="json"),
            script_consensus=script_result.model_dump(mode="json"),
            human_tiebreak_required=(final_status != "APPROVED_3_OF_3"),
            rejected_candidates=rejected_candidates,
            watchout_retention_risks=watchout_risks,
            compliance_watchouts=compliance_watchouts,
            canonical_thread_ids=[tid],
            decision_ids=decision_ids,
            agent_runtime_used=script_rt if script_rt.startswith("antigravity:") else synth_rt,
        )

        # Phase 4: HANDOFF persistence (Canonical Turn + Final Capsule + MessageBus)
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="researcher_agent",
            content=(
                f"Research Handoff ({handoff.consensus_status}): {handoff.title}\n"
                f"Hook: {handoff.hook_line}\nScenes: {len(handoff.scenes)} | Angle: {handoff.angle_thesis}"
            ),
            metadata={"handoff": handoff.model_dump(mode="json")},
        )
        update_research_capsule(
            db,
            thread_id=tid,
            summary_md=f"Research finalized ({final_status}): '{handoff.title}' ({len(handoff.scenes)} scenes). Runtime={handoff.agent_runtime_used}.",
            decisions=[f"Handoff {final_status}: {handoff.title}"],
        )
        if not req.require_final_approval:
            publish_handoff_to_bus(self._bus, handoff=handoff, channel_id=req.channel_id)
        return handoff


async def run_frontier_researcher(
    req: ResearchRunRequest,
    *,
    db: Optional[Session] = None,
    orchestrator: Optional[ChatOrchestrator] = None,
    bus: Optional[MessageBus] = None,
    agent_factory: Optional[AgentFactory] = None,
) -> Tuple[ResearchHandoffPacket, TrendingConcept]:
    """Run Agent #1 (Antigravity + 3-Frontier Consensus Researcher) and return `(ResearchHandoffPacket, TrendingConcept)`."""
    wf = FrontierResearcherWorkflow(orchestrator=orchestrator, bus=bus, agent_factory=agent_factory)
    handoff = await wf.run(req, db=db)
    fmt = handoff.presentation_format if handoff.presentation_format in (
        "relatable_comedy", "pov", "explainer", "listicle", "mini_story", "emotional_warm", "transformation"
    ) else "relatable_comedy"
    concept = TrendingConcept(
        raw_prompt=req.niche_hint,
        refined_topic=handoff.chosen_topic,
        target_audience="YouTube viewers",
        trending_angles=[
            TrendingAngle(
                angle=handoff.angle_thesis,
                viral_trigger="curiosity_gap",
                why_trending=f"3-frontier consensus status={handoff.consensus_status}",
            )
        ],
        chosen_angle=handoff.angle_thesis,
        presentation_format=fmt,  # type: ignore[arg-type]
        visual_style=handoff.visual_style,
        hook_candidates=[handoff.hook_line],
        chosen_hook=handoff.hook_line,
        enjoyable_factors=[s.pattern_interrupt or s.visual_intent[:80] for s in handoff.scenes[:3]],
        pacing_strategy=f"{len(handoff.scenes)} beats · {handoff.consensus_status}",
        brain_used=handoff.agent_runtime_used or "antigravity:frontier_council",
        fallback_from=None,
    )
    return handoff, concept
