"""Trend & Viral Concept Researcher: turns an abstract sentence into a high-retention viral concept."""
from __future__ import annotations

import logging
from typing import Any, Optional

from ..bus import MessageBus
from .brain import ask_structured, brain_label
from .models import TrendingAngle, TrendingConcept

log = logging.getLogger("panelflow.studio_team.viral.researcher")

VALID_FORMATS = (
    "relatable_comedy",
    "pov",
    "explainer",
    "listicle",
    "mini_story",
    "emotional_warm",
    "transformation",
)

TREND_SCHEMA = {
    "type": "object",
    "required": [
        "refined_topic",
        "target_audience",
        "trending_angles",
        "chosen_angle",
        "presentation_format",
        "hook_candidates",
        "chosen_hook",
        "enjoyable_factors",
        "pacing_strategy",
    ],
    "properties": {
        "refined_topic": {"type": "string"},
        "target_audience": {"type": "string"},
        "trending_angles": {
            "type": "array",
            "minItems": 1,
            "maxItems": 4,
            "items": {
                "type": "object",
                "required": ["angle", "viral_trigger", "why_trending"],
                "properties": {
                    "angle": {"type": "string"},
                    "viral_trigger": {"type": "string"},
                    "why_trending": {"type": "string"},
                },
            },
        },
        "chosen_angle": {"type": "string"},
        "presentation_format": {"type": "string", "enum": list(VALID_FORMATS)},
        "visual_style": {"type": "string"},
        "hook_candidates": {"type": "array", "items": {"type": "string"}},
        "chosen_hook": {"type": "string"},
        "enjoyable_factors": {"type": "array", "items": {"type": "string"}},
        "pacing_strategy": {"type": "string"},
    },
}

_SYSTEM = (
    "You are the Viral Trend Researcher & Creative Strategist of an autonomous YouTube production studio. "
    "Given an abstract topic or sentence, synthesize high-retention viral angles, scroll-stopping hooks, "
    "presentation style, and concrete enjoyable/fun factors that make viewers watch to the end and comment."
)


def _bus_send(bus: Optional[MessageBus], **kw: Any) -> None:
    if bus is None:
        return
    try:
        bus.send(**kw)
    except Exception as exc:  # noqa: BLE001
        log.warning("bus message failed (%s)", type(exc).__name__)


async def research_trending_concept(
    raw_prompt: str,
    *,
    router: Any,
    bus: Optional[MessageBus] = None,
    work_order_id: Optional[str] = None,
    channel_id: str = "default",
    visual_style: str = "auto",
    length_s: int = 25,
) -> TrendingConcept:
    """Producer asks Director/Strategist to research viral angles, hooks, and enjoyable factors."""
    _bus_send(
        bus,
        kind="task",
        sender="producer",
        recipient="director",
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key="trend_research",
        subject="Research trending angles, hooks & enjoyable presentation",
        body={"prompt": raw_prompt[:500], "length_s": length_s, "visual_style": visual_style},
    )

    prompt = (
        f"USER REQUEST / ABSTRACT TOPIC:\n\"{raw_prompt.strip()}\"\n\n"
        f"TARGET VIDEO: ~{length_s}s YouTube Short (9:16 vertical).\n"
        f"Requested visual style: {visual_style}.\n\n"
        "Analyze why this topic can go viral right now and design the strongest presentation:\n"
        "1. refined_topic: crisp, concrete viral topic (10-160 chars).\n"
        "2. target_audience: who stops scrolling for this.\n"
        "3. trending_angles: 3 distinct angles, each naming its viral_trigger (curiosity_gap, relatability, surprise_twist, controversy, transformation) and why_trending.\n"
        "4. chosen_angle: the single strongest angle and why it wins.\n"
        f"5. presentation_format: pick one of {', '.join(VALID_FORMATS)}.\n"
        "6. visual_style: 'stickman' (clean punchy doodle comedy/explainer) or requested style.\n"
        "7. hook_candidates: 3 punchy on-screen hooks (2-6 CAPITALIZED words each, never generic).\n"
        "8. chosen_hook: the sharpest 2-6 word hook for the first 2 seconds.\n"
        "9. enjoyable_factors: 3 specific reasons a viewer will find this fun, entertaining, and satisfying to finish.\n"
        "10. pacing_strategy: how the 5 beats escalate into a twist/payoff + comment bait.\n"
        "Return ONLY valid JSON matching the schema."
    )

    data, res = await ask_structured(
        router,
        agent_id="director",
        prompt=prompt,
        system=_SYSTEM,
        output_schema=TREND_SCHEMA,
        brief_id=work_order_id,
        channel_id=channel_id,
        temperature=0.6,
        max_tokens=12000,
    )

    raw_angles = data.get("trending_angles") or []
    angles = []
    for a in raw_angles[:4]:
        if isinstance(a, dict) and a.get("angle"):
            angles.append(
                TrendingAngle(
                    angle=str(a.get("angle", "")),
                    viral_trigger=str(a.get("viral_trigger", "curiosity_gap")),
                    why_trending=str(a.get("why_trending", "")),
                )
            )
    if not angles:
        angles.append(
            TrendingAngle(
                angle=str(data.get("chosen_angle") or raw_prompt[:120]),
                viral_trigger="relatability",
                why_trending="Direct curiosity and everyday recognition",
            )
        )

    fmt = data.get("presentation_format")
    if fmt not in VALID_FORMATS:
        fmt = "relatable_comedy"

    style = visual_style if visual_style not in ("", "auto") else str(data.get("visual_style") or "stickman")
    if "stick" in style.lower() or style == "auto":
        style = "stickman"

    hooks = [str(h).strip() for h in (data.get("hook_candidates") or []) if str(h).strip()][:4]
    chosen_hook = str(data.get("chosen_hook") or (hooks[0] if hooks else "WAIT FOR THE END")).strip()[:50]
    enjoyable = [str(x).strip() for x in (data.get("enjoyable_factors") or []) if str(x).strip()][:5]

    concept = TrendingConcept(
        raw_prompt=raw_prompt,
        refined_topic=str(data.get("refined_topic") or raw_prompt[:140]).strip(),
        target_audience=str(data.get("target_audience") or "general YouTube Shorts viewers").strip(),
        trending_angles=angles,
        chosen_angle=str(data.get("chosen_angle") or angles[0].angle).strip(),
        presentation_format=fmt,  # type: ignore[arg-type]
        visual_style=style,
        hook_candidates=hooks or [chosen_hook],
        chosen_hook=chosen_hook,
        enjoyable_factors=enjoyable or ["Fast relatable hook", "Escalating curiosity", "Unexpected payoff"],
        pacing_strategy=str(data.get("pacing_strategy") or "Hook -> Escalate -> Twist -> Payoff + CTA").strip(),
        brain_used=brain_label(res),
        fallback_from=res.fallback_from,
    )

    _bus_send(
        bus,
        kind="result",
        sender="director",
        recipient="producer",
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key="trend_research",
        subject=f"Trending concept ready via {concept.brain_used}",
        body={
            "refined_topic": concept.refined_topic,
            "chosen_angle": concept.chosen_angle,
            "chosen_hook": concept.chosen_hook,
            "presentation_format": concept.presentation_format,
            "enjoyable_factors": concept.enjoyable_factors,
            "brain_used": concept.brain_used,
            "fallback_from": concept.fallback_from,
        },
    )
    return concept


from .researcher_pkg import (  # noqa: E402,F401
    COUNCIL_DEFAULT_ROLES,
    FRONTIER_PANEL_PROVIDERS,
    SUPPORTED_COUNCIL_PROVIDERS,
    ConsensusResult,
    CouncilAnswer,
    CouncilDirectedQuestion,
    CouncilMemberSpec,
    CouncilTurnEnvelope,
    DelegateRouter,
    DomainType,
    FrontierResearcherWorkflow,
    ProvenanceEntry,
    ProviderVote,
    ResearchHandoffPacket,
    ResearchRunRequest,
    ResearchSessionApproveRequest,
    ResearchSessionCreateRequest,
    ResearchSessionManager,
    ResearchSessionReplyRequest,
    ResearchSessionState,
    SceneBeat,
    ScriptDraft,
    TrendCandidate,
    resolve_council_roster,
    run_frontier_researcher,
)
