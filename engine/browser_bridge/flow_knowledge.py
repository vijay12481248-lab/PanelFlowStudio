"""Persistent, versioned Google Flow operational knowledge base.

Reuses PanelFlow Studio's `%LOCALAPPDATA%/PanelFlow Studio/` storage convention
(matching `selector_store.py`). Stores strictly non-sensitive operational data:
never stores passwords, cookies, or authentication tokens.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOCK = threading.Lock()
_SCHEMA_VERSION = 1

_VALID_STATUSES = ("documented", "verified_live", "assumed", "deprecated")
_VALID_CATEGORIES = (
    "product_documentation",
    "feature_registry",
    "ui_navigation_map",
    "interaction_recipe",
    "image_workflow",
    "image_editing_workflow",
    "video_workflow",
    "prompt_template",
    "model_capability",
    "account_availability",
    "known_limitation",
    "error_pattern",
    "recovery_procedure",
    "generation_example_pass",
    "generation_example_fail",
    "ui_change_history",
    "regression_test",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _base_dir() -> Path:
    app_data = os.environ.get("PANELFLOW_APP_DATA")
    if app_data:
        base = Path(app_data)
    else:
        local = os.environ.get("LOCALAPPDATA") or str(Path.home())
        base = Path(local) / "PanelFlow Studio"
    base.mkdir(parents=True, exist_ok=True)
    return base


def knowledge_store_path() -> Path:
    return _base_dir() / "flow_knowledge_base.json"


def snapshots_dir() -> Path:
    d = _base_dir() / "flow_snapshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _seed_store() -> Dict[str, Any]:
    now = _utc_now()
    return {
        "schema_version": _SCHEMA_VERSION,
        "updated_at": now,
        "observations": [
            {
                "id": "obs_seed_omni_flash_12",
                "category": "model_capability",
                "feature_name": "Gemini Omni Flash 1.2 (Video)",
                "source": "Google Flow Help Center / public pricing docs (2026)",
                "discovery_date": now,
                "account_context": "all_tiers",
                "workflow": "video_generation",
                "verification_status": "documented",
                "confidence": 0.9,
                "summary": (
                    "360p = 1 credit/sec (11-15s extra sec = 2 cr/s); "
                    "720p = 3 credits/sec (11-15s extra sec = 6 cr/s). "
                    "Free cap 10s; Plus/Pro/Ultra cap 15s."
                ),
                "ui_evidence": {},
                "limitations": "Peak-hour throttling may restrict free-tier video generation.",
            },
            {
                "id": "obs_seed_veo_31_lite",
                "category": "model_capability",
                "feature_name": "Veo 3.1 Lite (Video)",
                "source": "Google Flow Help Center / public docs (2026)",
                "discovery_date": now,
                "account_context": "all_tiers",
                "workflow": "video_generation",
                "verification_status": "documented",
                "confidence": 0.9,
                "summary": "720p clips (4s, 6s, or 8s) billed flat at 10 credits/clip (5 credits on Ultra).",
                "ui_evidence": {},
                "limitations": "Confirm exact availability inside each account's model picker.",
            },
            {
                "id": "obs_seed_upscaling",
                "category": "feature_registry",
                "feature_name": "Flow Video Upscaling (720p/1080p/4K)",
                "source": "Google Flow Help Center (2026)",
                "discovery_date": now,
                "account_context": "plus_pro_ultra",
                "workflow": "post_generation",
                "verification_status": "documented",
                "confidence": 0.9,
                "summary": (
                    "720p/1080p upscale = 0 credits for 1-10s (+1 cr/extra sec for 11-15s) on Plus/Pro/Ultra. "
                    "4K upscale = Ultra only (50 cr <=10s, +5 cr/extra sec)."
                ),
                "ui_evidence": {},
                "limitations": "Not available on Free tier.",
            },
            {
                "id": "obs_seed_omni_extend",
                "category": "video_workflow",
                "feature_name": "Omni Extend (Clip Extension)",
                "source": "Google Flow Help Center (2026)",
                "discovery_date": now,
                "account_context": "plus_pro_ultra",
                "workflow": "video_extension",
                "verification_status": "documented",
                "confidence": 0.85,
                "summary": "Extends web clips by 3-10s (360p: 1 cr/s, 720p: 3 cr/s).",
                "ui_evidence": {},
                "limitations": "Extended clips cannot simultaneously use standard local insert/remove/camera edits.",
            },
            {
                "id": "obs_seed_ingredients_frames",
                "category": "feature_registry",
                "feature_name": "Ingredients & Frames to Video",
                "source": "Google Blog / Flow Help Center (2026)",
                "discovery_date": now,
                "account_context": "all_tiers_check_live",
                "workflow": "video_generation",
                "verification_status": "documented",
                "confidence": 0.9,
                "summary": (
                    "Ingredients supports up to 3 reference images for character/object/style consistency. "
                    "Frames to Video anchors explicit start and/or end frames (web-optimized)."
                ),
                "ui_evidence": {},
                "limitations": "Verify exact tab labels and input slots via live INSPECT_PAGE_STATE.",
            },
            {
                "id": "obs_seed_nano_banana",
                "category": "image_editing_workflow",
                "feature_name": "Nano Banana Image Generation & Editing",
                "source": "Google Blog / Flow Help Center (2026)",
                "discovery_date": now,
                "account_context": "all_tiers_check_live",
                "workflow": "image_editing",
                "verification_status": "documented",
                "confidence": 0.85,
                "summary": "Reasoning-based image creation and natural-language edits (object swap, lighting, doodle/brush/lasso tools).",
                "ui_evidence": {},
                "limitations": "Daily cap applies on Free tier; confirm exact model picker label live.",
            },
            {
                "id": "obs_seed_credits",
                "category": "account_availability",
                "feature_name": "Flow Credit Allowances",
                "source": "Google Flow Help Center (2026)",
                "discovery_date": now,
                "account_context": "all_tiers",
                "workflow": "quota_planning",
                "verification_status": "documented",
                "confidence": 0.9,
                "summary": "50 daily free credits (no rollover). Plus +200/mo, Pro +1,000/mo, Ultra +10,000 to +25,000/mo.",
                "ui_evidence": {},
                "limitations": "Jio promo bundle entitlement must be verified individually per Google account.",
            },
            {
                "id": "obs_seed_synthid",
                "category": "known_limitation",
                "feature_name": "SynthID & C2PA Provenance",
                "source": "Google DeepMind / SynthID docs (2026)",
                "discovery_date": now,
                "account_context": "all_tiers",
                "workflow": "compliance",
                "verification_status": "documented",
                "confidence": 0.95,
                "summary": "All Flow outputs carry invisible SynthID provenance markers. Never attempt to strip or bypass them.",
                "ui_evidence": {},
                "limitations": "Use official plan settings for visible corner stamps; add separate brand logo overlays in safe zones.",
            },
        ],
        "recipes": {
            "flow_create_short_t2v": {
                "id": "flow_create_short_t2v",
                "version": 1,
                "updated_at": now,
                "verification_status": "documented",
                "preconditions": ["authenticated", "flow_collection_open"],
                "steps": [
                    "INSPECT_PAGE_STATE to verify page_state and UI fingerprint",
                    "Ensure inside /project/{id}/collection/{id} (open existing or create project/collection)",
                    "Select mode: Text to Video (semantic match inside composer)",
                    "Select aspect ratio: 9:16",
                    "Verify model & credit budget before submit",
                    "Enter structured 9:16 prompt into composer textbox",
                    "Click Generate/Submit inside composer container only",
                    "Wait with progress monitoring and hard stop on rate limit/CAPTCHA",
                    "Verify new <video> appeared, import MP4, and inspect quality",
                ],
                "postconditions": ["new_video_candidate_present", "mp4_saved_to_disk"],
                "fallback": "If any selector fails, re-run INSPECT_PAGE_STATE, relocate via role/aria-label/text, update recipe version.",
                "history": [],
            }
        },
        "ui_snapshots": [],
        "ui_change_history": [],
        "accounts": {},
        "regression_tests": [],
    }


def _atomic_write(path: Path, data: Dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_store() -> Dict[str, Any]:
    path = knowledge_store_path()
    with _LOCK:
        if not path.exists():
            seeded = _seed_store()
            _atomic_write(path, seeded)
            return seeded
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "observations" in raw:
                return raw
        except Exception:
            pass
        seeded = _seed_store()
        _atomic_write(path, seeded)
        return seeded


def _save_store(data: Dict[str, Any]) -> None:
    data["updated_at"] = _utc_now()
    _atomic_write(knowledge_store_path(), data)


def record_observation(
    *,
    category: str,
    feature_name: str,
    summary: str,
    source: str,
    verification_status: str = "verified_live",
    confidence: float = 0.85,
    account_context: str = "",
    workflow: str = "",
    ui_evidence: Optional[Dict[str, Any]] = None,
    limitations: str = "",
) -> Dict[str, Any]:
    if category not in _VALID_CATEGORIES:
        raise ValueError(f"Invalid category '{category}'. Valid: {_VALID_CATEGORIES}")
    if verification_status not in _VALID_STATUSES:
        raise ValueError(f"Invalid verification_status '{verification_status}'.")
    clamped_conf = max(0.0, min(1.0, float(confidence)))

    obs = {
        "id": f"obs_{uuid.uuid4().hex[:10]}",
        "category": category,
        "feature_name": feature_name.strip(),
        "source": source.strip(),
        "discovery_date": _utc_now(),
        "account_context": account_context.strip(),
        "workflow": workflow.strip(),
        "verification_status": verification_status,
        "confidence": clamped_conf,
        "summary": summary.strip(),
        "ui_evidence": ui_evidence or {},
        "limitations": limitations.strip(),
    }
    with _LOCK:
        store = _load_unlocked()
        store.setdefault("observations", []).append(obs)
        _save_store(store)
    return obs


def _load_unlocked() -> Dict[str, Any]:
    path = knowledge_store_path()
    if not path.exists():
        seeded = _seed_store()
        _atomic_write(path, seeded)
        return seeded
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "observations" in raw:
            return raw
    except Exception:
        pass
    seeded = _seed_store()
    _atomic_write(path, seeded)
    return seeded


def record_ui_snapshot(
    *,
    provider_id: str,
    page_state: str,
    url: str,
    fingerprint: str,
    profile_id: Optional[str] = None,
    screenshot_path: Optional[str] = None,
    element_count: int = 0,
    auth_state: str = "unknown",
    alerts: Optional[List[str]] = None,
    controls_summary: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Store a UI snapshot and automatically log drift when fingerprint changes."""
    now = _utc_now()
    fp = (fingerprint or "").strip() or hashlib.sha256(f"{provider_id}:{page_state}:{url}".encode()).hexdigest()[:16]
    snap = {
        "id": f"snap_{uuid.uuid4().hex[:10]}",
        "timestamp": now,
        "provider_id": provider_id,
        "profile_id": profile_id,
        "page_state": page_state,
        "url": url,
        "fingerprint": fp,
        "screenshot_path": screenshot_path,
        "element_count": element_count,
        "auth_state": auth_state,
        "alerts": alerts or [],
        "controls_sample": (controls_summary or [])[:60],
    }

    drift_event: Optional[Dict[str, Any]] = None
    with _LOCK:
        store = _load_unlocked()
        snaps: List[Dict[str, Any]] = store.setdefault("ui_snapshots", [])
        prev = next(
            (s for s in reversed(snaps) if s.get("provider_id") == provider_id and s.get("page_state") == page_state),
            None,
        )
        if prev and prev.get("fingerprint") != fp:
            drift_event = {
                "id": f"chg_{uuid.uuid4().hex[:10]}",
                "timestamp": now,
                "provider_id": provider_id,
                "page_state": page_state,
                "profile_id": profile_id,
                "previous_fingerprint": prev.get("fingerprint"),
                "new_fingerprint": fp,
                "previous_snapshot_id": prev.get("id"),
                "new_snapshot_id": snap["id"],
                "note": "Structural UI fingerprint changed — verify affected interaction recipes before retrying clicks.",
            }
            store.setdefault("ui_change_history", []).append(drift_event)
        snaps.append(snap)
        # Keep latest 100 snapshots to bound file size
        if len(snaps) > 100:
            store["ui_snapshots"] = snaps[-100:]
        _save_store(store)
    return {"snapshot": snap, "drift_detected": drift_event is not None, "drift_event": drift_event}


def upsert_recipe(
    *,
    recipe_id: str,
    steps: List[str],
    preconditions: Optional[List[str]] = None,
    postconditions: Optional[List[str]] = None,
    fallback: str = "",
    verification_status: str = "verified_live",
) -> Dict[str, Any]:
    if verification_status not in _VALID_STATUSES:
        raise ValueError(f"Invalid verification_status '{verification_status}'.")
    now = _utc_now()
    with _LOCK:
        store = _load_unlocked()
        recipes: Dict[str, Any] = store.setdefault("recipes", {})
        existing = recipes.get(recipe_id)
        if existing:
            prev_ver = {
                "version": existing.get("version", 1),
                "updated_at": existing.get("updated_at"),
                "steps": existing.get("steps", []),
                "verification_status": existing.get("verification_status"),
            }
            history = list(existing.get("history") or [])
            history.append(prev_ver)
            new_version = int(existing.get("version", 1)) + 1
        else:
            history = []
            new_version = 1

        record = {
            "id": recipe_id,
            "version": new_version,
            "updated_at": now,
            "verification_status": verification_status,
            "preconditions": preconditions or [],
            "steps": steps,
            "postconditions": postconditions or [],
            "fallback": fallback,
            "history": history[-20:],
        }
        recipes[recipe_id] = record
        _save_store(store)
    return record


def update_account_capability(profile_id: str, capabilities: Dict[str, Any]) -> Dict[str, Any]:
    """Update non-sensitive account capability matrix entry (strips any secret-like keys)."""
    forbidden_tokens = ("password", "cookie", "token", "secret", "auth_header", "session_key")
    clean = {
        k: v
        for k, v in capabilities.items()
        if not any(tok in k.lower() for tok in forbidden_tokens)
    }
    pid = profile_id.strip().lower()
    if not pid:
        raise ValueError("profile_id is required")
    with _LOCK:
        store = _load_unlocked()
        accounts: Dict[str, Any] = store.setdefault("accounts", {})
        entry = dict(accounts.get(pid) or {"profile_id": pid})
        entry.update(clean)
        entry["profile_id"] = pid
        entry["updated_at"] = _utc_now()
        accounts[pid] = entry
        _save_store(store)
    return entry


def search_knowledge(
    query: str = "",
    *,
    category: Optional[str] = None,
    verification_status: Optional[str] = None,
    limit: int = 25,
) -> Dict[str, Any]:
    store = load_store()
    q = (query or "").strip().lower()
    obs_matches: List[Dict[str, Any]] = []
    for item in store.get("observations", []):
        if category and item.get("category") != category:
            continue
        if verification_status and item.get("verification_status") != verification_status:
            continue
        if q:
            hay = " ".join([
                str(item.get("feature_name", "")),
                str(item.get("summary", "")),
                str(item.get("category", "")),
                str(item.get("workflow", "")),
                str(item.get("limitations", "")),
            ]).lower()
            if q not in hay:
                continue
        obs_matches.append(item)

    recipe_matches = [
        r for r in (store.get("recipes") or {}).values()
        if not q or q in json.dumps(r).lower()
    ]
    return {
        "schema_version": store.get("schema_version", _SCHEMA_VERSION),
        "store_path": str(knowledge_store_path()),
        "observations": obs_matches[:limit],
        "recipes": recipe_matches[:limit],
        "ui_change_history_count": len(store.get("ui_change_history") or []),
        "recent_ui_changes": (store.get("ui_change_history") or [])[-10:],
        "accounts": store.get("accounts") or {},
    }


def get_account_matrix() -> Dict[str, Any]:
    store = load_store()
    return {
        "store_path": str(knowledge_store_path()),
        "accounts": store.get("accounts") or {},
    }
