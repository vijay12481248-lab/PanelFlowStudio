"""Human corrections as an append-only annotation log.

Nothing here is used for training automatically. ``export_training_records``
only returns panels a human approved, and refuses pages whose QA failed, so
unverified edits can never leak into a dataset.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import storage
from .types import PageAnalysis

SCHEMA = 1
ACTIONS = {
    "detect", "update_boundary", "update_polygon", "add", "delete", "split",
    "merge", "reorder", "crop_mode", "approve", "reject", "reopen", "undo",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record(workspace: Path | str, page_id: str) -> dict:
    record = storage.read_annotations(workspace, page_id)
    if not record or record.get("schema") != SCHEMA:
        record = {"schema": SCHEMA, "page_id": page_id, "events": [], "approvals": {}}
    return record


def log_event(
    workspace: Path | str,
    page_id: str,
    action: str,
    *,
    panel_id: str | None = None,
    before: Any = None,
    after: Any = None,
    verified: bool = False,
    note: str = "",
) -> dict:
    if action not in ACTIONS:
        raise ValueError(f"unknown annotation action {action!r}")
    record = _record(workspace, page_id)
    event = {
        "seq": len(record["events"]) + 1,
        "at": _now(),
        "action": action,
        "panel_id": panel_id,
        "before": before,
        "after": after,
        "verified": bool(verified),
        "note": note,
    }
    record["events"].append(event)
    if action in ("approve", "reject") and panel_id:
        record["approvals"][panel_id] = "APPROVED" if action == "approve" else "REJECTED"
    elif action in ("delete", "reopen") and panel_id:
        record["approvals"].pop(panel_id, None)
    storage.write_annotations(workspace, page_id, record)
    return event


def corrections_for(workspace: Path | str, page_id: str) -> list[dict]:
    return list(_record(workspace, page_id)["events"])


def approval_state(workspace: Path | str, page_id: str, panel_id: str) -> str | None:
    return _record(workspace, page_id)["approvals"].get(panel_id)


def record_detection(workspace: Path | str, analysis: PageAnalysis) -> None:
    log_event(
        workspace, analysis.page_id, "detect",
        after={"panels": [p.as_dict() for p in analysis.panels],
               "order": analysis.order, "qa": analysis.qa.as_dict()},
        note=f"detector={analysis.detector}",
    )


def export_training_records(workspace: Path | str, page_id: str, analysis: PageAnalysis) -> list[dict]:
    """Approved panels only. Returns annotation records in this engine's format."""
    if analysis.qa.state.value == "FAILED":
        return []
    record = _record(workspace, page_id)
    approvals = record.get("approvals", {})
    by_id = {panel.id: panel for panel in analysis.panels}
    out = []
    for panel_id, state in approvals.items():
        if state != "APPROVED" or panel_id not in by_id:
            continue
        panel = by_id[panel_id]
        out.append({
            "page_id": page_id,
            "panel_id": panel_id,
            "bbox": list(panel.box),
            "polygon": [list(p) for p in panel.polygon] if panel.polygon else None,
            "reading_order": analysis.order.index(panel_id) + 1 if panel_id in analysis.order else None,
            "panel_kind": panel.panel_kind.value,
            "borderless": panel.panel_kind.value in {"BORDERLESS", "FULL_WIDTH", "SPLASH"},
            "overlapping": panel.panel_kind.value in {"INSET", "OVERLAPPING"},
            "ambiguous": panel.boundary_confidence < 0.7,
            "crop_mode": panel.crop_mode.value,
            "approved": True,
            "verified_at": _now(),
        })
    return out
