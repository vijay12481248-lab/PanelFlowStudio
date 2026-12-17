"""MCP QA/manifest tools: evaluate_audio_qc, inspect_project_audio, update_audio_asset (spec §4)."""
from __future__ import annotations

from ..manifest import inspect_assets, update_asset
from ..paths import rel, resolve
from .helpers import err, evaluate_qc


def inspect_project_audio(filter_bus: str | None = None, filter_tag: str | None = None, asset_id: str | None = None) -> dict:
    try:
        return inspect_assets(filter_bus=filter_bus, filter_tag=filter_tag, asset_id=asset_id)
    except Exception as exc:
        return err(exc)


def evaluate_audio_qc_tool(audio_file: str, intended_prompt: str = "", bus: str = "sfx", must_loop: bool = False) -> dict:
    try:
        result = evaluate_qc(audio_file, intended_prompt=intended_prompt, bus=bus, must_loop=must_loop)
        # Spec payload shape: {passed, metrics, failures, suggested_fixes}
        return {"passed": result["passed"], "metrics": result["metrics"],
                "failures": result["failures"], "suggested_fixes": result["suggested_fixes"],
                "audio_file": rel(audio_file), "bus": bus, "must_loop": must_loop}
    except Exception as exc:
        return err(exc)


def update_audio_asset(asset_id: str, mastered_files: list[str], recipe_path: str | None,
                       qc_report: dict, status: str, bus: str = "sfx", description: str = "",
                       must_loop: bool = False, tags: list[str] | None = None,
                       sources: list[dict] | None = None) -> dict:
    try:
        if status not in ("draft", "approved", "needs_human_review"):
            return {"error_code": "INVALID_INPUT", "message": f"Invalid status '{status}'.", "recoverable": True,
                    "suggested_action": "Use draft, approved, or needs_human_review."}
        # Resolve paths early so a bad path fails before any mutation.
        for f in mastered_files:
            if not resolve(f).exists():
                return {"error_code": "FILE_NOT_FOUND", "message": f"Mastered file not found: {f}", "recoverable": True,
                        "suggested_action": "Master/export the file first (master_and_export), then update the asset."}
        return update_asset(asset_id, mastered_files, recipe_path, qc_report, status,
                            bus=bus, description=description, must_loop=must_loop, tags=tags, sources=sources)
    except Exception as exc:
        return err(exc)
