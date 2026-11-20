"""Plan F: the Shorts crew. Real stage handlers, role tools, ladder hooks and the review stage that runs the Plan E gates."""
from __future__ import annotations

from ..workorders import TEMPLATES, parameterise, register_stage_handler
from .reel_api import load_reel

HANDLER_PREFIX = "shorts."


def parameterise_real(*, channel_id: str, length_s: int, style: str, budget_usd: float, spec_slug: str) -> dict:
    """`parameterise("short_stickman", ...)` with every stage pointing at its real handler and the reel named in the params."""
    load_reel(spec_slug)  # refuses an unknown reel now, not at stage 1
    plan = parameterise("short_stickman", channel_id=channel_id, length_s=length_s, style=style, budget_usd=budget_usd)
    plan["params"] = {**plan["params"], "spec_slug": spec_slug}
    for stage in plan["stages"]:
        stage["handler"] = HANDLER_PREFIX + stage["key"]
    return plan


def register_shorts_handlers() -> None:
    from .stages import handlers  # noqa: PLC0415
    for name, fn in handlers().items():
        register_stage_handler(name, fn)


def template_handler_names() -> list:
    return [HANDLER_PREFIX + s.key for s in TEMPLATES["short_stickman"].stages]
