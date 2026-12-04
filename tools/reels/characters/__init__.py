"""Reusable character entries for the reels pipeline.

A character lives in tools/reels/characters/<name>/ with `character.json` (the compact description the prompt composer repeats in every picture
and clip, the look, the thumbnail look), the owner's reference pictures and the verbatim master prompt. A spec takes it with `reel_fields("gamer_boy")`
and adds only palette, scenes and copy; nobody hand-writes the character into each panel prompt.

The art models (Z-Image, HiDream) are text-to-image only: the reference pictures are for people and for the consistency check, not model input.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str) -> dict:
    path = HERE / name / "character.json"
    if not path.exists():
        raise FileNotFoundError(f"no character entry {name!r} (expected {path})")
    return json.loads(path.read_text(encoding="utf-8"))


def reel_fields(name: str) -> dict:
    """The spec keys a character fixes: chars, style, clip_style, who (how a clip prompt names the drawn speaker)."""
    c = load(name)
    return {"chars": c["chars"], "style": c["style"], "clip_style": c["clip_style"], "who": c.get("who", "the character")}


def refs(name: str) -> list[Path]:
    c = load(name)
    return [HERE / name / r for r in c.get("refs", [])]
