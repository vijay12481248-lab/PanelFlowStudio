"""Adversarial blind prompts, strict response parsing, and pure-Python 3/3 consensus scoring."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Literal, Sequence, Tuple

from engine.studio_team.json_extract import extract_json

from .schemas import ConsensusResult, ProviderVote, ScriptDraft, TrendCandidate

GATE_CONFIGS: Dict[str, Dict[str, Any]] = {
    "angle": {
        "weights": {
            "trend_velocity": 0.30,
            "curiosity_gap": 0.30,
            "broad_audience_appeal": 0.20,
            "visual_adaptability": 0.20,
        },
        "pass_threshold": 7.5,
        "min_axis_floor": 6,
    },
    "script": {
        "weights": {
            "hook_stopping_power": 0.30,
            "pacing_and_retention": 0.25,
            "visual_script_sync": 0.25,
            "payoff_and_cta": 0.20,
        },
        "pass_threshold": 8.0,
        "min_axis_floor": 6,
        "required_axes": {"hook_stopping_power": 8},
    },
    "architecture": {
        "weights": {
            "feasibility": 0.30,
            "architecture_quality": 0.30,
            "market_appeal": 0.20,
            "execution_clarity": 0.20,
        },
        "pass_threshold": 7.5,
        "min_axis_floor": 6,
    },
}

VALID_HARD_VETOES = {
    "youtube_policy_risk",
    "stale_or_unverified_trend",
    "factual_hallucination",
    "saturated_cliche",
    "unfilmable_visuals",
}


def build_trend_discovery_prompt(
    *,
    niche_hint: str,
    date_iso: str,
    avoided_topics: Sequence[str],
    format_type: str = "shorts",
) -> str:
    """Q1 prompt sent identically to ChatGPT, Meta AI, and Gemini."""
    avoid_line = (
        f"\nDO NOT suggest already tried/rejected topics: {', '.join(avoided_topics[:8])}.\n"
        if avoided_topics
        else ""
    )
    fmt_label = "YouTube Shorts (9:16, 20-35s)" if format_type == "shorts" else "YouTube long-form video"
    return (
        f"Today is {date_iso}. Answer independently based on what is actually gaining traction right now.\n"
        f"Question: What are the top trending topics today for a high-retention {fmt_label} channel "
        f"(niche/theme focus: {niche_hint})?\n"
        f"{avoid_line}"
        "Propose 3 distinct trending video ideas. Do not give generic evergreen filler.\n"
        "Return ONLY valid JSON matching:\n"
        '{"topics":[{"topic":"...","hook":"2-6 word opening hook","angle":"why viewers care right now",'
        '"why_trending":"recent spike or cultural moment","evidence_recency":"why fresh today",'
        '"presentation_format":"relatable_comedy|pov|explainer|mini_story|listicle|transformation",'
        '"target_audience":"..."}]}'
    )


def build_angle_gate_prompt(
    *,
    candidate: TrendCandidate,
    format_type: str = "shorts",
    target_duration_sec: int = 25,
    revision_num: int = 0,
) -> str:
    """Q2 blind adversarial retention critic prompt for evaluating projected views & retention."""
    fmt_label = f"{target_duration_sec}s YouTube Short" if format_type == "shorts" else f"{target_duration_sec}s YouTube video"
    return (
        "BLIND AUDIENCE RETENTION REVIEW (do not rubber-stamp; act as a strict viral growth critic).\n"
        "You have zero context on who pitched this idea.\n\n"
        f"TARGET FORMAT: {fmt_label}\n"
        f"TOPIC: {candidate.topic}\n"
        f"OPENING HOOK: {candidate.hook}\n"
        f"ANGLE: {candidate.angle}\n"
        f"TREND RATIONALE: {candidate.why_trending}\n\n"
        f"Revision round: {revision_num}\n"
        "Evaluate ruthlessly: If this video is published today, will it earn strong views and high retention?\n"
        "Force yourself to identify at least 2 concrete reasons viewers might swipe away.\n"
        "Score each axis from 1 to 10: trend_velocity, curiosity_gap, broad_audience_appeal, visual_adaptability.\n"
        "Flag hard_veto_flags ONLY from: youtube_policy_risk, stale_or_unverified_trend, factual_hallucination, saturated_cliche, unfilmable_visuals.\n"
        "Return ONLY one JSON object:\n"
        '{"scores":{"trend_velocity":8,"curiosity_gap":8,"broad_audience_appeal":8,"visual_adaptability":8},'
        '"verdict":"APPROVE|REVISE|REJECT","hard_veto_flags":[],"swipe_away_risks":["risk1","risk2"],'
        '"required_fixes":["fix1"],"rationale":"short verdict explanation"}'
    )


def build_script_gate_prompt(*, script: ScriptDraft) -> str:
    """Q3 blind adversarial production critic prompt for final script sign-off."""
    scene_lines = "\n".join(
        f"- Scene {s.scene_id} ({s.duration_sec}s): [Visual: {s.visual_intent}] | Narration: {s.narration} | On-screen: {s.on_screen_text}"
        for s in script.scenes
    )
    return (
        "BLIND PRODUCTION SCRIPT SIGN-OFF GATE (strict retention & visual-sync reviewer).\n"
        "Evaluate whether this completed video script is genuinely engaging, easy to animate cleanly, and worthy of publication.\n\n"
        f"TITLE: {script.title}\n"
        f"HOOK LINE (first 2s): {script.hook_line}\n"
        f"TOPIC / ANGLE: {script.chosen_topic} — {script.angle_thesis}\n"
        f"VISUAL STYLE: {script.visual_style}\n"
        f"SCENES:\n{scene_lines}\n"
        f"CTA: {script.cta_line}\n\n"
        "Identify at least 2 concrete viewer drop-off risks.\n"
        "Score 1 to 10 on: hook_stopping_power, pacing_and_retention, visual_script_sync, payoff_and_cta.\n"
        "Flag hard_veto_flags ONLY from: youtube_policy_risk, stale_or_unverified_trend, factual_hallucination, saturated_cliche, unfilmable_visuals.\n"
        "Return ONLY one JSON object:\n"
        '{"scores":{"hook_stopping_power":8,"pacing_and_retention":8,"visual_script_sync":8,"payoff_and_cta":8},'
        '"verdict":"APPROVE|REVISE|REJECT","hard_veto_flags":[],"swipe_away_risks":["risk1","risk2"],'
        '"required_fixes":["fix1"],"rationale":"short explanation"}'
    )


def build_domain_council_prompt(
    *,
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
    date_iso: str,
    avoided_topics: Sequence[str],
) -> str:
    """Domain-agnostic Reasoning Council prompt (Game / Android App / Software / Video) returning Copy-Paste Prompts."""
    plat = ", ".join(target_platforms) if target_platforms else "cross-platform"
    avoid_line = f"\nDO NOT repeat previously rejected approaches: {', '.join(avoided_topics[:6])}\n" if avoided_topics else ""
    return (
        f"Today is {date_iso}. Act as a Principal Architect + Product Strategist on an AI Council.\n"
        f"PROJECT CONCEPT: {concept}\n"
        f"DOMAIN: {domain_type} | TARGET PLATFORMS: {plat}\n"
        f"{avoid_line}"
        "THINK DEEPLY AND CONCISELY — NO CHATTY ESSAYS OR FLUFF.\n"
        "The user does NOT want huge paragraphs. A downstream coding agent (Antigravity / Claude Code) will build from a compact COPY-PASTE PROMPT.\n\n"
        "Provide:\n"
        "1. Recommended tech stack, design principles, best practices, folder/project structure, and org/module workflow.\n"
        "2. Top 2 risks or open clarifying questions needed from the owner before coding.\n"
        "3. `copy_paste_prompt`: a tight, crystal-clear, ready-to-execute copy-paste prompt that guides the coding agent step-by-step using minimal tokens.\n\n"
        "Return ONLY valid JSON:\n"
        '{"recommended_direction":"1-2 sentences","tech_stack":["..."],"project_structure":["dir/ - purpose"],'
        '"best_practices":["..."],"open_questions":["concise question if unclear"],'
        '"copy_paste_prompt":"compact self-contained execution prompt for Antigravity/Claude Code"}'
    )


def build_domain_gate_prompt(
    *,
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
    blueprint_json: str,
    revision_num: int = 0,
) -> str:
    """Blind 3/3 Architecture & Copy-Paste Prompt review gate across ChatGPT, Meta AI, and Gemini."""
    plat = ", ".join(target_platforms) if target_platforms else "default"
    return (
        "BLIND ARCHITECTURE & EXECUTION PROMPT REVIEW (strict principal engineer critic).\n"
        f"DOMAIN: {domain_type} | PLATFORMS: {plat} | REVISION: {revision_num}\n"
        f"USER CONCEPT: {concept}\n"
        f"PROPOSED BLUEPRINT & COPY-PASTE PROMPT:\n{blueprint_json[:3500]}\n\n"
        "Check strictly: Will this plan produce a high-quality viral/production product with clean best practices?\n"
        "Score 1 to 10 on: feasibility, architecture_quality, market_appeal, execution_clarity.\n"
        "Identify at least 2 concrete risks/flaws in swipe_away_risks, plus any unresolved questions.\n"
        "Return ONLY JSON:\n"
        '{"scores":{"feasibility":8,"architecture_quality":8,"market_appeal":8,"execution_clarity":8},'
        '"verdict":"APPROVE|REVISE|REJECT","hard_veto_flags":[],"swipe_away_risks":["risk1","risk2"],'
        '"required_fixes":["fix1"],"open_questions":["..."],"improved_copy_paste_prompt":"optional tighter prompt if REVISE"}'
    )


def build_followup_prompt(
    *,
    concept: str,
    domain_type: str,
    prior_summary: str,
    user_or_agent_message: str,
) -> str:
    """Follow-up clarification round prompt for iterative Council Q&A."""
    return (
        f"FOLLOW-UP CLARIFICATION ROUND | DOMAIN: {domain_type} | CONCEPT: {concept}\n"
        f"CURRENT PLAN SUMMARY: {prior_summary}\n"
        f"NEW OWNER/AGENT ANSWER OR QUESTION: {user_or_agent_message}\n\n"
        "Update the decisions cleanly and return an updated, compact COPY-PASTE PROMPT (no walls of text).\n"
        "Return ONLY JSON:\n"
        '{"updated_decisions":["..."],"open_questions":[],"copy_paste_prompt":"updated ready-to-paste execution prompt",'
        '"scores":{"feasibility":8,"architecture_quality":8,"market_appeal":8,"execution_clarity":8},'
        '"verdict":"APPROVE|REVISE|REJECT","hard_veto_flags":[],"swipe_away_risks":["risk1","risk2"],"required_fixes":[]}'
    )


def _clamp_score(val: Any, default: int = 5) -> int:
    try:
        return max(1, min(10, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def parse_trend_candidates_from_text(
    raw_by_provider: Dict[str, str],
    *,
    fallback_niche: str,
) -> List[TrendCandidate]:
    """Extract and merge candidate trending ideas across provider responses cleanly."""
    candidates: List[TrendCandidate] = []
    seen_norm: Dict[str, TrendCandidate] = {}

    for pid, raw_text in raw_by_provider.items():
        if not raw_text or not raw_text.strip():
            continue
        parsed = extract_json(raw_text)
        items: List[dict] = []
        if isinstance(parsed, dict):
            for key in ("topics", "candidates", "trending_topics", "ideas"):
                if isinstance(parsed.get(key), list):
                    items = [x for x in parsed[key] if isinstance(x, dict)]
                    break
            if not items and parsed.get("topic"):
                items = [parsed]
        elif isinstance(parsed, list):
            items = [x for x in parsed if isinstance(x, dict)]

        if not items:
            # Deterministic line fallback when web UI answered in markdown bullets
            bullets = re.findall(r"(?:^|\n)\s*(?:\d+\.|-|\*)\s+\*{0,2}([^\n:]{8,120})", raw_text)
            for b in bullets[:3]:
                items.append({
                    "topic": b.strip(" .*"),
                    "hook": b.strip(" .*")[:42].upper(),
                    "angle": raw_text[:240].strip(),
                    "why_trending": f"Surfaced by {pid}",
                })

        for idx, it in enumerate(items[:4]):
            topic = str(it.get("topic") or it.get("title") or "").strip()
            if len(topic) < 4:
                continue
            norm = re.sub(r"[^a-z0-9]+", " ", topic.lower()).strip()
            if norm in seen_norm:
                existing = seen_norm[norm]
                if pid not in existing.proposed_by:
                    existing.proposed_by.append(pid)
                    existing.overlap_count = len(existing.proposed_by)
                continue
            cid = f"cand_{len(candidates) + 1}"
            cand = TrendCandidate(
                candidate_id=cid,
                topic=topic[:180],
                hook=str(it.get("hook") or topic[:42]).strip()[:80],
                angle=str(it.get("angle") or topic).strip()[:400],
                why_trending=str(it.get("why_trending") or f"Recommended by {pid}").strip()[:400],
                evidence_recency=str(it.get("evidence_recency") or "").strip()[:240],
                proposed_by=[pid],
                overlap_count=1,
                presentation_format=str(it.get("presentation_format") or "relatable_comedy").strip(),
                target_audience=str(it.get("target_audience") or f"{fallback_niche} viewers").strip()[:160],
            )
            seen_norm[norm] = cand
            candidates.append(cand)

    candidates.sort(key=lambda c: (-c.overlap_count, c.candidate_id))
    return candidates


def parse_provider_vote(
    *,
    provider: str,
    raw_text: str,
    gate_kind: Literal["angle", "script", "architecture"],
    success: bool = True,
    error: str = "",
    raw_turn_id: Optional[str] = None,
) -> ProviderVote:
    """Parse one frontier model vote and recompute weighted_score purely in Python."""
    if not success or not (raw_text or "").strip():
        return ProviderVote(
            provider=provider,
            status="unavailable",
            verdict="REVISE",
            rationale=error or f"{provider} unavailable",
            raw_turn_id=raw_turn_id,
        )

    cfg = GATE_CONFIGS[gate_kind]
    weights: Dict[str, float] = cfg["weights"]
    parsed = extract_json(raw_text)
    if not isinstance(parsed, dict):
        return ProviderVote(
            provider=provider,
            status="parse_error",
            verdict="REVISE",
            swipe_away_risks=["Unstructured response returned without JSON rubric"],
            required_fixes=["Return JSON scorecard matching rubric"],
            rationale=raw_text[:280].strip(),
            raw_turn_id=raw_turn_id,
        )

    raw_scores = parsed.get("scores") if isinstance(parsed.get("scores"), dict) else parsed
    scores = {axis: _clamp_score(raw_scores.get(axis), default=6) for axis in weights}
    weighted = round(sum(scores[axis] * w for axis, w in weights.items()), 2)

    verdict_raw = str(parsed.get("verdict") or "REVISE").upper().strip()
    verdict: Literal["APPROVE", "REVISE", "REJECT"] = (
        verdict_raw if verdict_raw in ("APPROVE", "REVISE", "REJECT") else "REVISE"
    )
    vetoes = [
        str(v).strip()
        for v in (parsed.get("hard_veto_flags") or [])
        if str(v).strip() in VALID_HARD_VETOES
    ]
    risks = [str(r).strip() for r in (parsed.get("swipe_away_risks") or []) if str(r).strip()][:5]
    fixes = [str(f).strip() for f in (parsed.get("required_fixes") or []) if str(f).strip()][:5]
    rationale = str(parsed.get("rationale") or "").strip()[:500]

    # Consistency guard: if model said APPROVE despite scoring below threshold or vetoing, normalize verdict
    if vetoes or weighted < cfg["pass_threshold"]:
        if verdict == "APPROVE":
            verdict = "REVISE" if not vetoes else "REJECT"

    return ProviderVote(
        provider=provider,
        status="ok",
        scores=scores,
        weighted_score=weighted,
        verdict=verdict,
        hard_veto_flags=vetoes,
        swipe_away_risks=risks,
        required_fixes=fixes,
        rationale=rationale,
        raw_turn_id=raw_turn_id,
    )


def evaluate_consensus(
    *,
    gate_kind: Literal["angle", "script", "architecture"],
    candidate_id: str,
    revision_num: int,
    votes: Sequence[ProviderVote],
    expected_providers: Sequence[str],
) -> ConsensusResult:
    """Pure-Python 3/3 unanimous consensus authority (never delegates gate pass/fail to LLM)."""
    cfg = GATE_CONFIGS[gate_kind]
    threshold = float(cfg["pass_threshold"])
    min_floor = int(cfg["min_axis_floor"])
    required_axes: Dict[str, int] = cfg.get("required_axes") or {}

    vote_map = {v.provider: v for v in votes}
    unavailable = [
        p for p in expected_providers if (p not in vote_map or vote_map[p].status != "ok")
    ]
    ok_votes = [v for v in votes if v.status == "ok"]

    merged_critiques: List[str] = []
    blocking: List[str] = []
    approve_count = 0
    has_hard_veto = False

    for v in votes:
        if v.status != "ok":
            blocking.append(f"{v.provider}: {v.status} ({v.rationale})")
            continue
        if v.hard_veto_flags:
            has_hard_veto = True
            blocking.append(f"{v.provider} hard veto: {', '.join(v.hard_veto_flags)}")
        if v.verdict == "REJECT":
            has_hard_veto = True
            blocking.append(f"{v.provider} REJECT: {v.rationale or 'rejected'}")
        min_axis = min(v.scores.values()) if v.scores else 0
        axis_shortfall = [
            f"{ax}={v.scores.get(ax, 0)}<{req_min}"
            for ax, req_min in required_axes.items()
            if v.scores.get(ax, 0) < req_min
        ]
        passes_math = (
            v.verdict == "APPROVE"
            and not v.hard_veto_flags
            and v.weighted_score >= threshold
            and min_axis >= min_floor
            and not axis_shortfall
        )
        if passes_math:
            approve_count += 1
        else:
            msg = f"{v.provider} scored {v.weighted_score}/10 ({v.verdict})"
            if axis_shortfall:
                msg += f" [{', '.join(axis_shortfall)}]"
            if min_axis < min_floor:
                msg += f" [axis below {min_floor}]"
            blocking.append(msg)
        for item in (*v.swipe_away_risks, *v.required_fixes):
            if item and item not in merged_critiques:
                merged_critiques.append(item)

    mean_score = (
        round(sum(v.weighted_score for v in ok_votes) / len(ok_votes), 2) if ok_votes else 0.0
    )
    required_count = max(1, len(expected_providers))
    unanimous = (
        len(unavailable) == 0
        and not has_hard_veto
        and approve_count == required_count
        and len(ok_votes) == required_count
    )

    if has_hard_veto:
        status: Literal["APPROVED", "REVISE", "HARD_VETO", "HUMAN_TIEBREAK", "DEGRADED_QUORUM"] = "HARD_VETO"
    elif unavailable:
        status = "DEGRADED_QUORUM"
    elif unanimous:
        status = "APPROVED"
    else:
        status = "REVISE"

    return ConsensusResult(
        gate_kind=gate_kind,
        candidate_id=candidate_id,
        revision_num=revision_num,
        status=status,
        unanimous_3_of_3=unanimous,
        approve_count=approve_count,
        total_responded=len(ok_votes),
        mean_weighted_score=mean_score,
        votes=list(votes),
        merged_critiques=merged_critiques[:12],
        blocking_reasons=blocking,
        unavailable_providers=unavailable,
    )
