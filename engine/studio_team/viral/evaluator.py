"""Viral & Enjoyable Factor Evaluator: Quality Reviewer critiques scripts and finished videos."""
from __future__ import annotations

import logging
from typing import Any, List, Optional

from ..bus import MessageBus
from ..shorts import director_craft as craft
from ..shorts.reel_api import reel_module
from .brain import ask_structured, brain_label
from .models import TrendingConcept, ViralEvaluation

log = logging.getLogger("panelflow.studio_team.viral.evaluator")

EVAL_SCHEMA = {
    "type": "object",
    "required": [
        "hook_score",
        "enjoyable_score",
        "pacing_score",
        "watchability_score",
        "clarity_score",
        "is_fun_and_watchable",
        "strengths",
        "weaknesses",
        "revision_directives",
        "verdict",
    ],
    "properties": {
        "hook_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "enjoyable_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "pacing_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "watchability_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "clarity_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "is_fun_and_watchable": {"type": "boolean"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "weaknesses": {"type": "array", "items": {"type": "string"}},
        "revision_directives": {"type": "array", "items": {"type": "string"}},
        "verdict": {"type": "string", "enum": ["approved", "revise"]},
    },
}

_SYSTEM = (
    "You are the Quality Reviewer & Audience Retention Critic for a viral YouTube channel. "
    "Be strict and honest—never rubber-stamp weak hooks or boring scenes. "
    "Evaluate hook stopping power, fun/enjoyable factor, clarity, pacing, and whether a real viewer "
    "would watch to the end and share/comment."
)


def _clamp(v: Any, lo: int = 1, hi: int = 10, default: int = 7) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _bus_send(bus: Optional[MessageBus], **kw: Any) -> None:
    if bus is None:
        return
    try:
        bus.send(**kw)
    except Exception as exc:  # noqa: BLE001
        log.warning("bus message failed (%s)", type(exc).__name__)


async def evaluate_script_virality(
    spec: dict,
    concept: TrendingConcept,
    plan: craft.DirectorPlan,
    *,
    router: Any,
    bus: Optional[MessageBus] = None,
    work_order_id: Optional[str] = None,
    channel_id: str = "default",
    round_num: int = 1,
) -> ViralEvaluation:
    """Critique a draft reel spec for hook strength, fun/enjoyable factor, watchability, and craft safety."""
    spec_problems = reel_module().check_spec(spec)
    craft_problems = [p.as_text() for p in craft.check_reel(spec, plan)]

    scenes_text = "\n".join(
        f"Scene {i}: HOOK/IMG={s.get('img', '')} | ACT={s.get('act', '')} | LINE={s.get('line', '')}"
        for i, s in enumerate(spec.get("scenes") or [], 1)
    )
    prompt = (
        f"EVALUATE THIS DRAFT VIRAL SHORT (Review Round {round_num}):\n"
        f"Topic: {concept.refined_topic}\n"
        f"Angle: {concept.chosen_angle}\n"
        f"Title: {spec.get('title')}\n"
        f"On-screen Hook (first 2s): {spec.get('hook')}\n"
        f"Enjoyable Factors Intended: {', '.join(concept.enjoyable_factors)}\n"
        f"Scenes:\n{scenes_text}\n\n"
        f"Deterministic Spec Checks: {spec_problems or 'clean'}\n"
        f"Director Craft Notes: {craft_problems or 'none'}\n\n"
        "Evaluate carefully using these channel craft standards:\n"
        "- Scene 1 line addresses the viewer ('You', 'POV', 'Every', 'When', 'Why') and hooks in < 2s.\n"
        "- Scene 5 line pays off the story AND invites a comment ('Tag', 'Which', 'Would you', etc.).\n"
        "- Spoken lines are 6-14 words, natural, and match what is seen in their picture.\n"
        "Score 1-10 on:\n"
        "- hook_score (does Scene 1 + Hook immediately stop scrolling?)\n"
        "- enjoyable_score (is it genuinely fun, entertaining, or emotionally rewarding?)\n"
        "- pacing_score (tight rhythm, escalation, twist/payoff, <=14 words per line?)\n"
        "- watchability_score (will a viewer finish it and leave a comment?)\n"
        "- clarity_score (clear visual storytelling, positive visual prompts, no confusion?)\n"
        "Set verdict='revise' ONLY if a score < 7, the hook is dull, or spec/craft problems break enjoyment.\n"
        "Give concrete revision_directives aligned with the channel craft standards above."
    )

    data, res = await ask_structured(
        router,
        agent_id="quality_reviewer",
        prompt=prompt,
        system=_SYSTEM,
        output_schema=EVAL_SCHEMA,
        brief_id=work_order_id,
        channel_id=channel_id,
        temperature=0.2,
        max_tokens=8192,
    )

    hook_s = _clamp(data.get("hook_score"))
    fun_s = _clamp(data.get("enjoyable_score"))
    pace_s = _clamp(data.get("pacing_score"))
    watch_s = _clamp(data.get("watchability_score"))
    clarity_s = _clamp(data.get("clarity_score"))

    # Deterministic safety floor: hard spec errors or heavy craft problems force revision
    if spec_problems:
        clarity_s = min(clarity_s, 4)
    if len(craft_problems) >= 3:
        clarity_s = min(clarity_s, 6)

    overall = round((hook_s + fun_s + pace_s + watch_s + clarity_s) / 5.0, 2)
    directives: List[str] = [str(d).strip() for d in (data.get("revision_directives") or []) if str(d).strip()]
    for p in spec_problems[:3]:
        directives.append(f"Fix spec error: {p}")
    for p in craft_problems[:3]:
        directives.append(f"Craft fix: {p}")

    needs_revise = (
        bool(spec_problems)
        or overall < 7.2
        or min(hook_s, fun_s, watch_s) < 6
        or data.get("verdict") == "revise"
    )
    verdict = "revise" if needs_revise else "approved"
    is_fun = bool(data.get("is_fun_and_watchable", overall >= 7.0)) and not spec_problems

    ev = ViralEvaluation(
        hook_score=hook_s,
        enjoyable_score=fun_s,
        pacing_score=pace_s,
        watchability_score=watch_s,
        clarity_score=clarity_s,
        overall_score=overall,
        is_fun_and_watchable=is_fun,
        strengths=[str(x) for x in (data.get("strengths") or [])[:5]],
        weaknesses=[str(x) for x in (data.get("weaknesses") or [])[:5]] + craft_problems[:3],
        revision_directives=directives[:6],
        verdict=verdict,
        evaluator_brain=brain_label(res),
        fallback_from=res.fallback_from,
    )

    _bus_send(
        bus,
        kind="question" if verdict == "revise" else "result",
        sender="quality_reviewer",
        recipient="director",
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key="concept",
        subject=f"Script viral review round {round_num}: {verdict} ({overall}/10)",
        body={
            "verdict": verdict,
            "overall_score": overall,
            "hook_score": hook_s,
            "enjoyable_score": fun_s,
            "watchability_score": watch_s,
            "revision_directives": ev.revision_directives,
            "brain_used": ev.evaluator_brain,
            "fallback_from": ev.fallback_from,
        },
    )
    return ev


async def evaluate_finished_video(
    spec: dict,
    gate_report_summary: dict,
    *,
    router: Any,
    bus: Optional[MessageBus] = None,
    work_order_id: Optional[str] = None,
    channel_id: str = "default",
) -> ViralEvaluation:
    """Post-production watchability & viral readiness evaluation combining gate metrics and script/cut review."""
    scenes_text = "\n".join(
        f"Scene {i}: {s.get('line', '')} [Visual: {s.get('img', '')[:90]}]"
        for i, s in enumerate(spec.get("scenes") or [], 1)
    )
    prompt = (
        "POST-PRODUCTION FINAL VIDEO WATCHABILITY AUDIT:\n"
        f"Title: {spec.get('title')}\nHook: {spec.get('hook')}\n"
        f"Scenes:\n{scenes_text}\n\n"
        f"Technical Quality Gate Verdict: {gate_report_summary.get('verdict')}\n"
        f"Blocking Gates: {gate_report_summary.get('blocking')}\n\n"
        "Evaluate the finished video for viewer enjoyment, hook power, pacing, watchability, and technical polish. "
        "Note any weaknesses honestly if gates are blocking or pacing is flat."
    )

    data, res = await ask_structured(
        router,
        agent_id="quality_reviewer",
        prompt=prompt,
        system=_SYSTEM,
        output_schema=EVAL_SCHEMA,
        brief_id=work_order_id,
        channel_id=channel_id,
        temperature=0.2,
        max_tokens=8192,
    )

    hook_s = _clamp(data.get("hook_score"))
    fun_s = _clamp(data.get("enjoyable_score"))
    pace_s = _clamp(data.get("pacing_score"))
    watch_s = _clamp(data.get("watchability_score"))
    clarity_s = _clamp(data.get("clarity_score"))

    gate_verdict = gate_report_summary.get("verdict")
    if gate_verdict == "failed":
        clarity_s = min(clarity_s, 5)
    overall = round((hook_s + fun_s + pace_s + watch_s + clarity_s) / 5.0, 2)
    is_fun = bool(data.get("is_fun_and_watchable", overall >= 7.0)) and gate_verdict != "failed"

    ev = ViralEvaluation(
        hook_score=hook_s,
        enjoyable_score=fun_s,
        pacing_score=pace_s,
        watchability_score=watch_s,
        clarity_score=clarity_s,
        overall_score=overall,
        is_fun_and_watchable=is_fun,
        strengths=[str(x) for x in (data.get("strengths") or [])[:5]],
        weaknesses=[str(x) for x in (data.get("weaknesses") or [])[:5]],
        revision_directives=[str(x) for x in (data.get("revision_directives") or [])[:5]],
        verdict="approved" if is_fun and overall >= 7.0 else "revise",
        evaluator_brain=brain_label(res),
        fallback_from=res.fallback_from,
    )

    _bus_send(
        bus,
        kind="result",
        sender="quality_reviewer",
        recipient="producer",
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key="review",
        subject=f"Final video watchability audit: {overall}/10 ({ev.verdict})",
        body={
            "overall_score": overall,
            "is_fun_and_watchable": ev.is_fun_and_watchable,
            "gate_verdict": gate_verdict,
            "brain_used": ev.evaluator_brain,
            "fallback_from": ev.fallback_from,
        },
    )
    return ev
