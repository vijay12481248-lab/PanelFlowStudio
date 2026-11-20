"""The only settings a stage accepts. The ladder, an Atlas recipe or a model answer may offer settings; anything not listed
here, and any value outside its allowed set, is dropped, so model text can never reach a function argument unchecked."""
from __future__ import annotations

from typing import Any, Dict

IMG_WORKFLOWS = ("zimage_turbo", "hidream_i1_fast")
CLIP_MODES = ("turbo4", "fast8")

# name -> ("enum", allowed values) | ("int", lo, hi) | ("float", lo, hi) | ("bool",)
ALLOWED_SETTINGS: Dict[str, Dict[str, tuple]] = {
    "concept": {},
    "narration": {},
    "pictures": {"img_wf": ("enum", IMG_WORKFLOWS), "seed_bump": ("int", 0, 50)},
    "music": {"seed_bump": ("int", 0, 50)},
    "animation": {"clip_mode": ("enum", CLIP_MODES), "seed_bump": ("int", 0, 50)},
    "assembly": {"force": ("bool",)},
    "review": {},  # gate thresholds are the owner's: planned in the work order params, never offered by the ladder or a model
    "packaging": {},
}


def _ok(rule: tuple, value: Any) -> bool:
    kind = rule[0]
    if kind == "enum":
        return isinstance(value, str) and value in rule[1]
    if kind == "bool":
        return isinstance(value, bool)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if kind == "int":
        return isinstance(value, int) and rule[1] <= value <= rule[2]
    return rule[1] <= float(value) <= rule[2]  # NaN fails both comparisons


def filter_settings(stage: str, raw: Any) -> dict:
    """Keep only allowed keys with allowed values."""
    rules = ALLOWED_SETTINGS.get(stage, {})
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if k in rules and _ok(rules[k], v)}
