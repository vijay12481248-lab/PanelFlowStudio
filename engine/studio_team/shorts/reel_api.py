"""Lazy door to tools/reels/make_reel.py (a script folder, not a package). Everything the crew does to a reel goes through here."""
from __future__ import annotations

import importlib
import os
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


def load_reel(slug: str) -> dict:
    return reel_module().load_reel(slug)
