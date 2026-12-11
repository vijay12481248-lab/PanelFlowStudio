"""Real hooks for the escalation ladder of the Shorts crew. Every offer, whoever made it (a recipe table, a peer agent, the Producer,
the frontier consult), is filtered through the stage's allow-list, so no model text becomes a function argument unchecked."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..agents import AGENTS
from ..ladder import EscalationLadder, Failure, Hook, Offer, Rung, make_t3_consult
from ..workorders import StageContext
from .settings import CLIP_MODES, IMG_WORKFLOWS, filter_settings

# (stage, error pattern, settings, why). Recipes only name settings that the allow-list accepts.
FIX_RECIPES: List[Tuple[str, str, dict, str]] = [
    ("pictures", r"stray text|lettering|speech bubble|text in the picture", {"img_wf": "zimage_turbo"}, "Z-Image drew no stray text in the owner's measurements"),
    ("pictures", r"anatomy|extra (arm|hand|limb)|distort|defect", {"seed_bump": 3}, "a new seed redraws the defective picture"),
    ("animation", r"preflight|not ready|timed? ?out", {"clip_mode": "turbo4"}, "the turbo LoRA path needs no H3 preflight and is the faster one"),
    ("animation", r"stall|frozen|distort|defect", {"seed_bump": 3}, "a new seed gives a different clip"),
    ("music", r"fail|empty|silent|short", {"seed_bump": 3}, "a new seed gives a different take"),
]


def _differs(stage: str, offered: dict, current: dict) -> dict:
    clean = filter_settings(stage, offered)
    return clean if clean and any(current.get(k) != v for k, v in clean.items()) else {}


def _atlas_note(atlas_ask: Optional[Callable], failure: Failure) -> str:
    if atlas_ask is None:
        return ""
    try:
        found = atlas_ask(f"fix {failure.stage_key} {failure.error}", failure.role, 1)
        top = (found.get("results") or [{}])[0]
        return f" (Atlas: {top.get('title')})" if top.get("title") else ""
    except Exception:  # noqa: BLE001 - the citation is a nicety, the recipe stands without it
        return ""


def fix_recipe_hook(atlas_ask: Optional[Callable] = None) -> Hook:
    async def hook(failure: Failure, ctx: StageContext) -> Optional[Offer]:
        for stage, pattern, settings, why in FIX_RECIPES:
            if stage == failure.stage_key and re.search(pattern, failure.error, re.IGNORECASE):
                chosen = _differs(stage, settings, failure.settings)
                if chosen:
                    note = await asyncio.to_thread(_atlas_note, atlas_ask, failure)
                    return Offer(chosen, f"fix recipe: {why}{note}")
        return None
    return hook


def _default_wf() -> str:
    from .reel_api import reel_module  # noqa: PLC0415
    return reel_module().IMG_WF


def alt_recipe_hook() -> Hook:
    def hook(failure: Failure, ctx: StageContext) -> Optional[Offer]:
        s, cur = failure.stage_key, failure.settings
        if s == "pictures":
            now = cur.get("img_wf") or _default_wf()
            other = next((w for w in IMG_WORKFLOWS if w != now), None)
            if other:
                return Offer(filter_settings(s, {"img_wf": other}), f"alternative recipe: draw with {other} instead of {now}")
            bump = int(cur.get("seed_bump", 0)) + 5
            return Offer(filter_settings(s, {"seed_bump": bump}),
                         f"alternative recipe: another picture seed ({now} is the only text-to-image model)")
        if s == "animation":
            now = cur.get("clip_mode") or os.environ.get("REEL_CLIP_MODE", "turbo4")
            other = next(m for m in CLIP_MODES if m != now)
            return Offer(filter_settings(s, {"clip_mode": other}), f"alternative recipe: {other} clips instead of {now}")
        if s == "music":
            return Offer(filter_settings(s, {"seed_bump": int(cur.get("seed_bump", 0)) + 5}), "alternative recipe: another music take")
        return None
    return hook


def parse_settings(text: Any) -> dict:
    """The settings object from an agent's final answer (a JSON object, possibly with words around it)."""
    if isinstance(text, dict):
        data = text
    else:
        m = re.search(r"\{.*\}", str(text or ""), re.DOTALL)
        try:
            data = json.loads(m.group(0)) if m else {}
        except ValueError:
            data = {}
    s = data.get("settings") if isinstance(data, dict) else None
    return s if isinstance(s, dict) else {}


def _agent_hook(runtime: Any, who: Callable[[Failure], Optional[str]], why: str) -> Hook:
    async def hook(failure: Failure, ctx: StageContext) -> Optional[Offer]:
        agent = who(failure)
        if not agent:
            return None
        task = (f"Stage {failure.stage_key} of a Short failed: {failure.error[:300]}. Latest settings: {json.dumps(failure.settings)[:300]}. "
                "Ask the Atlas if useful. Answer with a final JSON object {\"settings\": {...changed settings...}} using only "
                "img_wf (zimage_turbo), clip_mode (turbo4|fast8) or seed_bump (0-50), or {} if you have no concrete change.")
        run = await runtime.run(agent, task, channel_id=failure.channel_id, work_order_id=failure.work_order_id, stage_key=failure.stage_key,
                                brief_id=ctx.brief_id, contains_rights_gated=ctx.rights_gated, max_steps=4, max_tokens=2048)
        if run.status != "final":
            return None
        chosen = _differs(failure.stage_key, parse_settings(run.result), failure.settings)
        return Offer(chosen, f"{why}: {agent} suggests {chosen}") if chosen else None
    return hook


def peer_hook(runtime: Any) -> Hook:
    return _agent_hook(runtime, lambda f: AGENTS[f.role].ask_when_stuck if f.role in AGENTS else None, "peer ask")


def replan_hook(runtime: Any) -> Hook:
    return _agent_hook(runtime, lambda f: "producer", "producer re-plan")


def _filtered(hook: Hook) -> Hook:
    async def inner(failure: Failure, ctx: StageContext) -> Optional[Offer]:
        offer = hook(failure, ctx)
        if asyncio.iscoroutine(offer):
            offer = await offer
        if offer is None:
            return None
        chosen = _differs(failure.stage_key, offer.settings, failure.settings)
        return Offer(chosen, offer.reason) if chosen else None
    return inner


def make_hooks(*, runtime: Any, router: Any, atlas_ask: Optional[Callable] = None) -> Dict[Rung, Hook]:
    return {
        Rung.RETRY_FIX: fix_recipe_hook(atlas_ask),
        Rung.ALT_RECIPE: _filtered(alt_recipe_hook()),
        Rung.ASK_PEER: peer_hook(runtime),
        Rung.REPLAN: replan_hook(runtime),
        Rung.T3_CONSULT: _filtered(make_t3_consult(router, "producer", atlas_ask)),
    }


def default_ladder(bus: Any, approvals: Any, store: Any = None) -> EscalationLadder:
    """The ladder the real job uses. If the brain layer cannot be built, the recipe rungs still work and the rest are skipped."""
    hooks: Dict[Rung, Hook] = {Rung.RETRY_FIX: fix_recipe_hook(), Rung.ALT_RECIPE: _filtered(alt_recipe_hook())}
    try:
        from engine.api.routers.team import get_services  # noqa: PLC0415

        from ..runtime import AgentRuntime  # noqa: PLC0415
        from ..tools import build_default_registry  # noqa: PLC0415

        router = get_services().router
        runtime = AgentRuntime(router, build_default_registry(bus), bus=bus)
        try:
            from ..atlas.service import ask as atlas_ask  # noqa: PLC0415
        except Exception:  # noqa: BLE001
            atlas_ask = None
        hooks = make_hooks(runtime=runtime, router=router, atlas_ask=atlas_ask)
    except Exception as exc:  # noqa: BLE001 - class name only
        logging.getLogger("panelflow.studio_team.shorts").warning("brain layer unavailable for the ladder (%s): recipe rungs only", type(exc).__name__)
    return EscalationLadder(hooks, bus, approvals, store)
