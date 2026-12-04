"""Autonomous Viral Content Crew: template registration, single-sentence launcher, and dialogue transcript view."""
from __future__ import annotations

import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..bus import MessageBus
from ..shorts import parameterise_real, register_shorts_handlers
from ..shorts.director import slug_for
from ..workorders import StageSpec, Template, WorkOrderStore, parameterise, register_stage_handler, register_template
from .models import ViralProductionRequest

_BASE_SCHEMA = {
    "type": "object",
    "required": ["channel_id", "length_s", "style", "budget_usd"],
    "properties": {
        "channel_id": {"type": "string", "minLength": 1, "maxLength": 128},
        "length_s": {"type": "integer", "minimum": 15, "maximum": 300},
        "style": {"type": "string", "minLength": 1, "maxLength": 64},
        "budget_usd": {"type": "number", "minimum": 0, "maximum": 1000},
    },
}

VIRAL_SHORT = Template(
    name="viral_short",
    rights_status="USER_OWNED",
    params_schema=_BASE_SCHEMA,
    stages=(
        StageSpec("trend_research", "producer", (), "viral.trend_research"),
        StageSpec("concept", "director", ("trend_research",), "viral.concept"),
        StageSpec("narration", "voice_audio", ("concept",), "viral.narration"),
        StageSpec("pictures", "image_artist", ("concept",), "viral.pictures"),
        StageSpec("music", "voice_audio", ("concept",), "viral.music"),
        StageSpec("animation", "animator", ("pictures", "narration"), "viral.animation"),
        StageSpec("assembly", "editor", ("narration", "animation", "music"), "shorts.assembly"),
        StageSpec("review", "quality_reviewer", ("assembly",), "viral.review"),
        StageSpec("packaging", "compliance_publisher", ("review",), "viral.packaging"),
    ),
)

VIRAL_FULL = Template(
    name="viral_full",
    rights_status="USER_OWNED",
    params_schema=_BASE_SCHEMA,
    stages=(
        StageSpec("trend_research", "producer", (), "viral.trend_research"),
        StageSpec("full_concept", "director", ("trend_research",), "viral.full_concept"),
        StageSpec("full_media", "editor", ("full_concept",), "viral.full_media"),
        StageSpec("full_review", "quality_reviewer", ("full_media",), "viral.full_review"),
    ),
)

VIRAL_BOTH = Template(
    name="viral_both",
    rights_status="USER_OWNED",
    params_schema=_BASE_SCHEMA,
    stages=(
        StageSpec("trend_research", "producer", (), "viral.trend_research"),
        StageSpec("concept", "director", ("trend_research",), "viral.concept"),
        StageSpec("narration", "voice_audio", ("concept",), "viral.narration"),
        StageSpec("pictures", "image_artist", ("concept",), "viral.pictures"),
        StageSpec("music", "voice_audio", ("concept",), "viral.music"),
        StageSpec("animation", "animator", ("pictures", "narration"), "viral.animation"),
        StageSpec("assembly", "editor", ("narration", "animation", "music"), "shorts.assembly"),
        StageSpec("review", "quality_reviewer", ("assembly",), "viral.review"),
        StageSpec("packaging", "compliance_publisher", ("review",), "viral.packaging"),
        StageSpec("full_concept", "director", ("trend_research",), "viral.full_concept"),
        StageSpec("full_media", "editor", ("full_concept",), "viral.full_media"),
        StageSpec("full_review", "quality_reviewer", ("full_media",), "viral.full_review"),
    ),
)

for _tpl in (VIRAL_SHORT, VIRAL_FULL, VIRAL_BOTH):
    register_template(_tpl)


def register_viral_handlers() -> None:
    register_shorts_handlers()
    from .stages import handlers  # noqa: PLC0415

    for name, fn in handlers().items():
        register_stage_handler(name, fn)


def _resolve_channel_id(requested: str, channels: Any = None) -> str:
    cid = (requested or "").strip()
    if cid and cid.lower() != "auto":
        return cid
    if channels is not None:
        try:
            listed = channels.list()
            if listed:
                return str(listed[0]["id"])
        except Exception:  # noqa: BLE001
            pass
    return "local_studio"


def _template_for_mode(mode: str) -> str:
    if mode == "full":
        return "viral_full"
    if mode == "both":
        return "viral_both"
    return "viral_short"


def parameterise_viral(req: ViralProductionRequest, *, channel_id: str, spec_slug: str) -> dict:
    style = req.visual_style if req.visual_style and req.visual_style != "auto" else "stickman"
    tpl_name = _template_for_mode(req.format_mode)
    plan = parameterise(
        tpl_name,
        channel_id=channel_id,
        length_s=req.length_s,
        style=style,
        budget_usd=req.budget_usd,
    )
    use_frontier_media = bool(req.use_frontier_media or req.avoid_local_gpu)
    plan["params"] = {
        **plan["params"],
        "spec_slug": spec_slug,
        "full_slug": f"{spec_slug}_full",
        "format_mode": req.format_mode,
        "brief": {"topic": req.prompt.strip(), "text": ""},
        "prompt": req.prompt.strip(),
        "visual_style": req.visual_style,
        "prefer_frontier": req.prefer_frontier,
        "preferred_web_provider": req.preferred_web_provider,
        "image_workflow": req.image_workflow,
        "video_workflow": req.video_workflow,
        "use_frontier_images": bool(req.use_frontier_images),
        "use_frontier_media": use_frontier_media,
        "avoid_local_gpu": req.avoid_local_gpu,
    }
    return plan


Enqueue = Callable[[str], Tuple[str, str]]


def launch_viral_production(
    req: ViralProductionRequest,
    *,
    channels: Any = None,
    enqueue: Optional[Enqueue] = None,
    store: Optional[WorkOrderStore] = None,
    bus: Optional[MessageBus] = None,
) -> dict:
    """Turn a single sentence/abstract topic into an autonomous multi-agent work order and queue it."""
    register_viral_handlers()
    store = store or WorkOrderStore()
    bus = bus or MessageBus()
    channel_id = _resolve_channel_id(req.channel_id, channels)
    slug = slug_for(uuid.uuid4().hex, req.prompt)
    plan = parameterise_viral(req, channel_id=channel_id, spec_slug=slug)
    wo_id = store.create(plan)

    bus.send(
        kind="task",
        sender="manager",
        recipient="producer",
        channel_id=channel_id,
        work_order_id=wo_id,
        stage_key="trend_research",
        subject="Autonomous viral video production launched",
        body={
            "prompt": req.prompt[:400],
            "prefer_frontier": req.prefer_frontier,
            "preferred_web_provider": req.preferred_web_provider,
            "use_frontier_media": req.use_frontier_media,
            "spec_slug": slug,
        },
    )

    job_id = None
    if enqueue is not None:
        _, job_id = enqueue(wo_id)

    return {
        "id": wo_id,
        "channel_id": channel_id,
        "spec_slug": slug,
        "full_slug": f"{slug}_full",
        "job_id": job_id,
        "template": _template_for_mode(req.format_mode),
        "format_mode": req.format_mode,
        "prefer_frontier": req.prefer_frontier,
        "avoid_local_gpu": req.avoid_local_gpu,
        "status": store.get(wo_id)["status"],
    }


def get_viral_dialogue(
    work_order_id: str,
    *,
    store: Optional[WorkOrderStore] = None,
    bus: Optional[MessageBus] = None,
    limit: int = 200,
) -> dict:
    """Return full agent-to-agent conversation, stage progress, trending concept, and viral scores."""
    store = store or WorkOrderStore()
    bus = bus or MessageBus()
    order = store.get(work_order_id)
    stages = store.stages(work_order_id)
    messages = bus.read_all("manager", work_order_id=work_order_id, limit=limit)

    by_key = {s["key"]: s for s in stages}
    trend_res = (by_key.get("trend_research") or {}).get("result")
    concept_res = (by_key.get("concept") or {}).get("result")
    review_res = (by_key.get("review") or {}).get("result")
    pkg_res = (by_key.get("packaging") or {}).get("result")

    return {
        "work_order_id": work_order_id,
        "channel_id": order["channel_id"],
        "template": order["template"],
        "status": order["status"],
        "error": order["error"],
        "prompt": (order.get("params") or {}).get("prompt"),
        "spec_slug": (order.get("params") or {}).get("spec_slug"),
        "full_slug": (order.get("params") or {}).get("full_slug"),
        "prefer_frontier": bool((order.get("params") or {}).get("prefer_frontier", True)),
        "avoid_local_gpu": bool((order.get("params") or {}).get("avoid_local_gpu", False)),
        "stages": [
            {
                "key": s["key"],
                "role": s["role"],
                "status": s["status"],
                "attempts": s["attempts"],
                "error": s["error"],
                "result": s["result"],
            }
            for s in stages
        ],
        "messages": messages,
        "trending_concept": trend_res,
        "concept_summary": concept_res,
        "review_summary": review_res,
        "packaging_summary": pkg_res,
        "full_concept_summary": (by_key.get("full_concept") or {}).get("result"),
        "full_media_summary": (by_key.get("full_media") or {}).get("result"),
        "full_review_summary": (by_key.get("full_review") or {}).get("result"),
    }
