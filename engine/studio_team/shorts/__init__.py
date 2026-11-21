"""Plan F: the Shorts crew. Real stage handlers, role tools, ladder hooks and the review stage that runs the Plan E gates."""
from __future__ import annotations

from ..workorders import TEMPLATES, parameterise, register_stage_handler
from .reel_api import load_reel

HANDLER_PREFIX = "shorts."


def parameterise_real(*, channel_id: str, length_s: int, style: str, budget_usd: float, spec_slug: str,
                      freeze_limit_s: float | None = None, brief: dict | None = None) -> dict:
    """`parameterise("short_stickman", ...)` with every stage pointing at its real handler and the reel named in the params."""
    if brief is None:
        load_reel(spec_slug)  # refuses an unknown reel now, not at stage 1
    # With a brief ({"topic", "text"}) the concept stage's Director writes the spec under this slug.
    plan = parameterise("short_stickman", channel_id=channel_id, length_s=length_s, style=style, budget_usd=budget_usd)
    plan["params"] = {**plan["params"], "spec_slug": spec_slug}
    if brief is not None:
        plan["params"]["brief"] = {"topic": str(brief["topic"]), "text": str(brief.get("text", ""))}
    if freeze_limit_s is not None:  # owner/manager setting for stills-heavy videos; the ladder and models cannot change it
        if isinstance(freeze_limit_s, bool) or not isinstance(freeze_limit_s, (int, float)) or not 0.5 <= freeze_limit_s <= 30:
            raise ValueError("freeze_limit_s must be a number from 0.5 to 30")
        plan["params"]["freeze_limit_s"] = float(freeze_limit_s)
    for stage in plan["stages"]:
        stage["handler"] = HANDLER_PREFIX + stage["key"]
    return plan


def register_shorts_handlers() -> None:
    from .stages import handlers  # noqa: PLC0415
    for name, fn in handlers().items():
        register_stage_handler(name, fn)


def rereview(*, slug: str, channel_id: str, work_order_id: str, params: dict | None = None) -> dict:
    """Run the review stage again alone (after the owner answered the made-for-kids card or ticked licences): files a fresh pending card."""
    from ..workorders import StageContext  # noqa: PLC0415
    from .review import review  # noqa: PLC0415

    ctx = StageContext(work_order_id, channel_id, "review", "quality_reviewer", {**(params or {}), "spec_slug": slug}, {}, {}, brief_id=work_order_id)
    return review(ctx)


def template_handler_names() -> list:
    return [HANDLER_PREFIX + s.key for s in TEMPLATES["short_stickman"].stages]
