"""Read-only role tools for the Shorts crew. None of them changes a file or a decision; the registry refuses approval-like names."""
from __future__ import annotations

import json

from ..tools import ToolContext, ToolError, ToolRegistry, ToolSpec
from . import director_craft as craft
from .reel_api import load_reel, out_dir, reel_module

_SLUG = {"type": "object", "required": ["slug"], "properties": {"slug": {"type": "string", "minLength": 3, "maxLength": 80}}}
_PLAN = {"type": "object", "required": ["topic"], "properties": {
    "topic": {"type": "string", "minLength": 2, "maxLength": 200},
    "brief": {"type": "string", "maxLength": 2000},
    "length_s": {"type": "integer", "minimum": 8, "maximum": 90},
    "scenes": {"type": "integer", "minimum": 3, "maximum": 8},
}}


def _reel(slug: str) -> dict:
    try:
        return load_reel(slug)
    except Exception:  # noqa: BLE001 - the script's own message is fine
        raise ToolError(f"no reel named {slug!r}") from None


def reel_status(ctx: ToolContext, slug: str) -> dict:
    return reel_module().reel_status(_reel(slug), out_dir())


def reel_spec_check(ctx: ToolContext, slug: str) -> dict:
    reel = _reel(slug)
    problems = reel_module().check_spec(reel)
    notes = (reel.get("director") or {}).get("notes") or []
    return {"slug": slug, "ok": not problems, "problems": problems[:10], "directing_notes": list(notes)[:12]}


def director_plan(ctx: ToolContext, topic: str, brief: str = "", length_s: int = 25, scenes: int = craft.DEFAULT_SCENES) -> dict:
    """The directing plan before any script is written: the dramatic question, the beat order and what
    each beat must do, the picture-safe framing, light, colour, performance, sound, continuity and the
    review checklist. Deterministic and read-only."""
    plan = craft.build_plan(topic, brief, length_s, scenes)
    return craft.plan_summary(plan)


def reel_gate_report(ctx: ToolContext, slug: str) -> dict:
    """The saved gate report of a reel, shortened: verdict, which gates are open, who must redo what,
    and the Director's plan and notes so the reviewer can judge the cut against the intent."""
    reel = _reel(slug)
    path = out_dir() / reel["slug"] / "gate_report.json"
    if not path.is_file():
        return {"slug": slug, "report": "none yet: the review stage has not run"}
    data = json.loads(path.read_text(encoding="utf-8"))
    director_plan = reel.get("director") or {}
    return {"slug": slug, "verdict": data.get("verdict"), "ready": data.get("ready"),
            "gates": [{"gate": g.get("gate_id"), "status": g.get("status"), "summary": str(g.get("summary", ""))[:200],
                       "redo": g.get("redo", [])[:3]} for g in data.get("gates", [])],
            "director_intent": {k: director_plan.get(k) for k in ("format", "dramatic_question", "structure") if director_plan.get(k)},
            "directing_notes": list(director_plan.get("notes") or [])[:12]}


def register_shorts_tools(registry: ToolRegistry) -> None:
    registry.register(ToolSpec("reel_status", "How far a reel is: voice, music, pictures, clips and whether the final video exists.",
                               _SLUG, reel_status))
    registry.register(ToolSpec("reel_spec_check", "Check a reel's spec (hook, scenes, lines) for problems before any stage runs.",
                               _SLUG, reel_spec_check))
    registry.register(ToolSpec("reel_gate_report", "Read the saved quality gate report of a reel (verdict and who must redo what).",
                               _SLUG, reel_gate_report))
    registry.register(ToolSpec(
        "director_plan",
        "Plan a Short like a film director: dramatic question, beat order, picture-safe framing, light, colour, "
        "performance, sound, continuity and the review checklist. Read-only and deterministic.",
        _PLAN, director_plan, max_result_chars=4500,
    ))
