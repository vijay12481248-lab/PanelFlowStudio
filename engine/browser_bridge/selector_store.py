"""Persistent per-provider custom CSS selector store for Universal Web AI Bridge."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict, Optional

_LOCK = threading.Lock()
_SELECTOR_KEYS = ("input", "submit", "image", "video", "responseContainer")


def _store_path() -> Path:
    app_data = os.environ.get("PANELFLOW_APP_DATA")
    if app_data:
        base = Path(app_data)
    else:
        local = os.environ.get("LOCALAPPDATA") or str(Path.home())
        base = Path(local) / "PanelFlow Studio"
    base.mkdir(parents=True, exist_ok=True)
    return base / "browser_bridge_selectors.json"


def _clean_selectors(raw: Optional[Dict[str, str]]) -> Dict[str, str]:
    if not raw:
        return {}
    cleaned: Dict[str, str] = {}
    for k in _SELECTOR_KEYS:
        val = raw.get(k)
        if isinstance(val, str) and val.strip():
            cleaned[k] = val.strip()
    return cleaned


def load_all_selectors() -> Dict[str, Dict[str, str]]:
    """Return all saved custom selector maps keyed by provider_id."""
    path = _store_path()
    with _LOCK:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    str(pid): _clean_selectors(smap)
                    for pid, smap in data.items()
                    if isinstance(smap, dict)
                }
        except Exception:
            return {}
    return {}


def get_selectors(provider_id: str) -> Dict[str, str]:
    """Get saved selectors for a provider ID."""
    return load_all_selectors().get(provider_id, {})


def save_selectors(provider_id: str, selectors: Dict[str, str]) -> Dict[str, str]:
    """Persist custom selectors for a provider ID and return the saved map."""
    cleaned = _clean_selectors(selectors)
    path = _store_path()
    with _LOCK:
        current: Dict[str, Dict[str, str]] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    current = raw
            except Exception:
                current = {}
        if cleaned:
            current[provider_id] = cleaned
        else:
            current.pop(provider_id, None)
        path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return cleaned


def delete_selectors(provider_id: str) -> bool:
    """Remove saved selectors for a provider ID."""
    path = _store_path()
    with _LOCK:
        if not path.exists():
            return False
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or provider_id not in raw:
                return False
            del raw[provider_id]
            path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
            return True
        except Exception:
            return False


def merge_selectors(provider_id: str, inline: Optional[Dict[str, str]]) -> Optional[Dict[str, str]]:
    """Merge saved selectors with request-inline overrides (inline wins per key)."""
    saved = get_selectors(provider_id)
    inline_clean = _clean_selectors(inline)
    merged = {**saved, **inline_clean}
    return merged or None
