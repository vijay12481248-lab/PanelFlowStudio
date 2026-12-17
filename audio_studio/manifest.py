"""Non-destructive asset manifest store: versions, variations, recipes, QA, license provenance (spec §5)."""
from __future__ import annotations

import json
import threading
from copy import deepcopy
from pathlib import Path

from .errors import AudioStudioError
from .licensing import assert_license_allowed
from .paths import MANIFEST_PATH, SCHEMA_DIR, ensure_workspace, rel

_LOCK = threading.Lock()
_SCHEMA = None


def _schema() -> dict:
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads((SCHEMA_DIR / "audio_manifest.schema.json").read_text(encoding="utf-8"))
    return _SCHEMA


def load_manifest() -> dict:
    ensure_workspace()
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def save_manifest(manifest: dict) -> None:
    validate(manifest)
    ensure_workspace()
    tmp = MANIFEST_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tmp.replace(MANIFEST_PATH)


def validate(manifest: dict) -> None:
    try:
        import jsonschema
        jsonschema.validate(manifest, _schema())
    except ImportError:
        pass
    except Exception as exc:
        raise AudioStudioError("INVALID_SCHEMA", f"Manifest validation failed: {exc}", True, "Fix the manifest fields to match schemas/audio_manifest.schema.json.")


def inspect_assets(filter_bus: str | None = None, filter_tag: str | None = None, asset_id: str | None = None) -> dict:
    manifest = load_manifest()
    assets = manifest.get("assets", [])
    if asset_id:
        assets = [a for a in assets if a.get("asset_id") == asset_id]
    if filter_bus:
        assets = [a for a in assets if a.get("bus") == filter_bus]
    if filter_tag:
        assets = [a for a in assets if filter_tag in (a.get("tags") or [])]
    approved = sum(1 for a in manifest.get("assets", []) if a.get("status") == "approved")
    return {
        "assets": assets,
        "total_count": len(manifest.get("assets", [])),
        "approved_count": approved,
        "pending_count": len(manifest.get("assets", [])) - approved,
        "manifest_path": rel(MANIFEST_PATH),
    }


def update_asset(asset_id: str, mastered_files: list[str], recipe_path: str | None, qc_report: dict,
                 status: str, *, bus: str = "sfx", description: str = "", must_loop: bool = False,
                 tags: list[str] | None = None, sources: list[dict] | None = None) -> dict:
    """Create a new version/variation without destroying prior ones. License-audits every source."""
    for src in (sources or []):
        assert_license_allowed(src.get("engine", "unknown"), src.get("license"))
    with _LOCK:
        manifest = load_manifest()
        assets = manifest.setdefault("assets", [])
        asset = next((a for a in assets if a.get("asset_id") == asset_id), None)
        if asset is None:
            asset = {
                "asset_id": asset_id, "bus": bus, "description": description or asset_id,
                "status": "draft", "active_version": 0, "must_loop": must_loop,
                "tags": tags or [], "variations": [],
            }
            assets.append(asset)
        version = int(asset.get("active_version", 0)) + 1
        files = {}
        for f in mastered_files:
            files[Path(f).suffix.lstrip(".").lower() or "wav"] = rel(f)
        qc = {
            "passed": bool(qc_report.get("passed", False)),
            "integrated_lufs": qc_report.get("integrated_lufs") or (qc_report.get("metrics") or {}).get("lufs"),
            "true_peak_dbtp": qc_report.get("true_peak_dbtp") or (qc_report.get("metrics") or {}).get("true_peak_dbtp"),
            "lead_silence_ms": qc_report.get("lead_silence_ms") or (qc_report.get("metrics") or {}).get("lead_silence_ms"),
            "lra_lu": qc_report.get("lra_lu") or (qc_report.get("metrics") or {}).get("lra_lu"),
            "clap_score": qc_report.get("clap_score") or (qc_report.get("metrics") or {}).get("clap_score"),
            "loop_seam_db": qc_report.get("loop_seam_db") or (qc_report.get("metrics") or {}).get("loop_seam_db"),
        }
        variation = {
            "variation_id": f"v{version}_final",
            "files": files,
            "recipe": rel(recipe_path) if recipe_path else None,
            "sources": deepcopy(sources or []),
            "qc": qc,
        }
        asset["variations"].append(variation)
        asset["active_version"] = version
        asset["status"] = status
        if tags:
            asset["tags"] = sorted(set(asset.get("tags") or []) | set(tags))
        save_manifest(manifest)
    return {"asset_id": asset_id, "version": version, "status": status, "manifest_path": rel(MANIFEST_PATH),
            "variation_id": variation["variation_id"], "preserved_versions": version - 1}
