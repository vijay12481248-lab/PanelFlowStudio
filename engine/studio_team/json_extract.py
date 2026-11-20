"""Pull a JSON object out of free-form model output."""
from __future__ import annotations

import json
import re
from typing import Optional

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_THINK_OPEN = re.compile(r"<think>.*", re.DOTALL | re.IGNORECASE)
_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)


def _balanced_object(text: str, start: int) -> Optional[str]:
    """Return the balanced {...} slice starting at text[start], string-aware."""
    depth = 0
    in_str = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _first_object(text: str) -> Optional[dict]:
    pos = text.find("{")
    while pos != -1:
        chunk = _balanced_object(text, pos)
        if chunk is not None:
            try:
                value = json.loads(chunk)
            except ValueError:
                value = None
            if isinstance(value, dict):
                return value
        pos = text.find("{", pos + 1)
    return None


def extract_json(text: str) -> Optional[dict]:
    """Strip <think> blocks, then code fences, then take the outermost balanced {...}."""
    if not text:
        return None
    cleaned = _THINK.sub("", text)
    # An unclosed <think> means a truncated generation: its content is reasoning, not the answer.
    cleaned = _THINK_OPEN.sub("", cleaned)
    fence = _FENCE.search(cleaned)
    if fence:
        body = fence.group(1)
        if body.lstrip().startswith("["):
            return None
        found = _first_object(body)
        if found is not None:
            return found
    if cleaned.lstrip().startswith("["):
        return None
    return _first_object(cleaned)


def strip_think(text: str) -> str:
    """Remove closed and unclosed <think> blocks and surrounding whitespace.

    An unclosed block means a truncated generation: its content is reasoning, not the answer.
    """
    if not text:
        return ""
    cleaned = _THINK.sub("", text)
    cleaned = _THINK_OPEN.sub("", cleaned)
    return cleaned.strip()
