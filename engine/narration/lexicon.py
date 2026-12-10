"""The words that turn a recap into a caption track.

Two lists live here so the writer and the critic use one source of truth: a writer that is
warned about a phrase, and a rule that blocks the same phrase. When they disagree, the model
is never told what the gate will reject, which is how "She waves to the viewer" shipped.
"""
from __future__ import annotations

import re

# Unambiguous: these talk about the picture or the medium, never about the story.
# Blocking.
DEFAULT_BANNED: tuple[str, ...] = (
    "in this panel", "the image shows", "in the image", "we see", "this scene shows", "the panel shows",
    "the viewer", "to the viewer", "camera", "close-up", "close up", "wide shot", "the frame",
    "off-screen", "the artwork", "the drawing", "the background", "zooms in", "panel",
    # narration about the narration, seen in real runs ("...no action or dialogue occurring")
    "no action", "no dialogue", "nothing happens", "the narrative", "the story continues",
)

# Appearance, not story. Warn: "the red-robed elder" can be a character the owner named, and
# "his eyes widen" can carry a turn ("his eyes widen as he realises"), so this never blocks.
APPEARANCE: tuple[str, ...] = (
    "hair", "hairstyle", "wearing", "dressed in", "clad in", "outfit",
    "eyes widen", "eyes narrow", "eyes glow", "stares", "staring", "gazes",
)

_APPEARANCE_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in APPEARANCE) + r")\b", re.I)

# "A man with red hair", "a man in a formal blue suit", "the woman in the blue dress": the writer
# has a bible with names and roles, and this is how a named character turns back into a costume.
# Not every one is wrong (a genuinely anonymous extra), but the bible rule is a role, never a look.
_ANON = r"(?:a|an|the|another|one)"
_NOUN = r"(?:man|woman|girl|boy|person|figure|stranger|lady|guy)"
_LINK = r"(?:with|in|wearing|dressed|clad)"
APPEARANCE_IDENTITY = re.compile(
    rf"\b{_ANON}\s+(?:(?:young|old|tall|short|masked|hooded|red-haired|pink-haired|blonde|blue-eyed)\s+)?"
    rf"{_NOUN}\s+(?:{_LINK})\b", re.I)


def appearance_identity(text: str) -> list[str]:
    """Phrases that identify a person by how they look instead of who they are."""
    return [m.group(0) for m in APPEARANCE_IDENTITY.finditer(text)]


def appearance_hits(text: str) -> list[str]:
    """The appearance words in a line, if any: a hint for the reviewer, never a block."""
    return list(dict.fromkeys(m.group(0).lower() for m in _APPEARANCE_RE.finditer(text)))


# A line that is only the frame, never the story. These are the exact shapes the audited chapter
# produced for decoration panels: they are dropped (the panel is held on screen with no narration)
# rather than rewritten, because there is nothing in them to tell.
ORNAMENT_LINE = re.compile(
    r"\b(decorative border|ornamental border|text overlay|title card|sound effect|special effect|"
    r"glass effect|motifs? (?:float|drift|decorate)|white background|frames? the (?:space|scene|pause)|"
    r"series advisory|content warning)\b",
    re.I,
)


def is_ornament_line(text: str) -> bool:
    """True when a line describes the panel or the medium and carries no story."""
    return bool(ORNAMENT_LINE.search(text or ""))
