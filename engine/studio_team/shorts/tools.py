"""Read-only role tools for the Shorts crew. None of them changes a file or a decision; the registry refuses approval-like names."""
from __future__ import annotations

import json

from ..tools import ToolContext, ToolError, ToolRegistry, ToolSpec
from .reel_api import load_reel, out_dir, reel_module

_SLUG = {"type": "object", "required": ["slug"], "properties": {"slug": {"type": "string", "minLength": 3, "maxLength": 80}}}


def _reel(slug: str) -> dict:
    try:
        return load_reel(slug)
    except Exception:  # noqa: BLE001 - the script's own message is fine
        raise ToolError(f"no reel named {slug!r}") from None


def reel_status(ctx: ToolContext, slug: str) -> dict:
    return reel_module().reel_status(_reel(slug), out_dir())


def reel_spec_check(ctx: ToolContext, slug: str) -> dict:
    problems = reel_module().check_spec(_reel(slug))
    return {"slug": slug, "ok": not problems, "problems": problems[:10]}


def reel_gate_report(ctx: ToolContext, slug: str) -> dict:
    """The saved gate report of a reel, shortened: verdict, which gates are open and who must redo what."""
    path = out_dir() / _reel(slug)["slug"] / "gate_report.json"
    if not path.is_file():
        return {"slug": slug, "report": "none yet: the review stage has not run"}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"slug": slug, "verdict": data.get("verdict"), "ready": data.get("ready"),
            "gates": [{"gate": g.get("gate_id"), "status": g.get("status"), "summary": str(g.get("summary", ""))[:200],
                       "redo": g.get("redo", [])[:3]} for g in data.get("gates", [])]}


def register_shorts_tools(registry: ToolRegistry) -> None:
    registry.register(ToolSpec("reel_status", "How far a reel is: voice, music, pictures, clips and whether the final video exists.",
                               _SLUG, reel_status))
    registry.register(ToolSpec("reel_spec_check", "Check a reel's spec (hook, scenes, lines) for problems before any stage runs.",
                               _SLUG, reel_spec_check))
    registry.register(ToolSpec("reel_gate_report", "Read the saved quality gate report of a reel (verdict and who must redo what).",
                               _SLUG, reel_gate_report))
