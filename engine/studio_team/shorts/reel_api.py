"""Lazy door to tools/reels/make_reel.py (a script folder, not a package). Everything the crew does to a reel goes through here."""
from __future__ import annotations

import importlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
_TOOLS = ROOT / "tools" / "reels"
_cache: dict = {}


def reel_module() -> Any:
    """Import make_reel once (it pulls numpy and soundfile, so not at package import)."""
    mod = _cache.get("m")
    if mod is None:
        for p in (str(ROOT), str(_TOOLS)):
            if p not in sys.path:
                sys.path.insert(0, p)
        mod = _cache["m"] = importlib.import_module("make_reel")
    return mod


def out_dir() -> Path:
    """Where reels are built: PANELFLOW_SHORTS_OUT, else the script's own folder (output/reels)."""
    env = os.environ.get("PANELFLOW_SHORTS_OUT")
    return Path(env) if env else Path(reel_module().OUT)


def custom_spec_path(slug: str) -> Path:
    """Specs written by the Director live in the app data folder, never in the owner's tools/reels/specs.py."""
    if not re.fullmatch(r"[a-z0-9_]{1,40}", slug):
        raise ValueError("a spec slug is 1-40 lowercase letters, digits or underscores")
    from engine.config.settings import settings  # noqa: PLC0415

    return Path(settings.app_data_dir) / "shorts_specs" / f"{slug}.json"


def register_spec(reel: dict) -> None:
    """Make a saved spec known to make_reel (its seed index and lookups use the module's REELS list)."""
    reels = reel_module().REELS
    if not any(r["slug"] == reel["slug"] for r in reels):
        reels.append(reel)


def has_spec(slug: str) -> bool:
    if any(r["slug"] == slug for r in reel_module().REELS):
        return True
    try:
        return custom_spec_path(slug).is_file()
    except ValueError:
        return False


def load_reel(slug: str) -> dict:
    mod = reel_module()
    if not any(r["slug"] == slug for r in mod.REELS):
        try:
            path = custom_spec_path(slug)
        except ValueError:
            path = None
        if path is not None and path.is_file():
            register_spec(json.loads(path.read_text(encoding="utf-8")))
    return mod.load_reel(slug)
