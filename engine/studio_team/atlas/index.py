"""Pure-Python BM25 retrieval over Atlas entries (no dependency, no network, no model)."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from engine.studio_team.defaults import ROLE_IDS

from .models import AtlasEntry

K1, B = 1.5, 0.75
OWNER_BOOST, ROLE_BOOST, GUIDE_BOOST, RETIRED_PENALTY = 1.6, 1.25, 1.5, 0.5
SNIPPET_CHARS, GUIDE_SNIPPET_CHARS, MIN_RELATIVE_SCORE = 600, 1500, 0.2
_PINNED = ("Decision:", "- Licence", "- Retired", "- Not measured")

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    "a an the and or of to in on for with by from at is are was be it its this that these those how do does i we you can "
    "what which when where why who should would could use using want need make get my our your any all as if not no into than then "
    "there their about over under up out one".split()
)
# Query-side helpers only: a question word that the docs spell another way. They never add claims to an entry.
SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "stickman": ("stick", "figure", "doodle"),
    "animate": ("video", "i2va", "clip", "h3"),
    "animation": ("video", "i2va", "clip", "h3"),
    "upload": ("youtube", "publish"),
    "uploads": ("youtube", "publish"),
    "background": ("music", "bed"),
    "ducking": ("duck", "ducked"),
    "watermark": ("logo", "watermark"),
    "remove": ("removal", "inpaint"),
    "picture": ("image",),
    "still": ("i2va", "image", "picture"),
}


def _stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 5 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 4 and tok.endswith("ed"):
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def tokenize(text: str, *, expand: bool = False) -> List[str]:
    out: List[str] = []
    for raw in _TOKEN.findall(text.lower()):
        if raw in _STOP:
            continue
        out.append(_stem(raw))
        if expand:
            out.extend(_stem(s) for s in SYNONYMS.get(raw, ()))
    return out


def _doc_tokens(e: AtlasEntry) -> List[str]:
    heading = tokenize(" ".join([e.title, *e.tags]))
    return heading * 3 + tokenize(e.summary) + tokenize(e.text)


class Bm25Index:
    def __init__(self, entries: Sequence[AtlasEntry]):
        self.entries = list(entries)
        self._tf: List[Counter] = [Counter(_doc_tokens(e)) for e in self.entries]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(self._len) / len(self._len)) if self._len else 0.0
        df: Counter = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(self.entries)
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def scores(self, query_tokens: Sequence[str]) -> List[float]:
        out = []
        for tf, dl in zip(self._tf, self._len):
            s = 0.0
            for t in set(query_tokens):
                f = tf.get(t)
                if f:
                    s += self._idf[t] * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / (self._avg or 1)))
            out.append(s)
        return out


def _snippet(e: AtlasEntry, qtokens: set, cap: int) -> str:
    """The lines of the entry that mention the question's words (original order, verbatim), up to ``cap`` characters."""
    lines = [ln.strip() for ln in e.text.splitlines() if ln.strip()]
    if sum(len(x) + 1 for x in lines) <= cap:
        return "\n".join(lines)
    ranked = sorted(range(len(lines)), key=lambda i: (-len(qtokens & set(tokenize(lines[i]))), i))
    if e.kind == "guide":  # a guide always leads with its decision and never drops its licence / not-measured caveats
        pinned = [i for i, ln in enumerate(lines) if ln.startswith(_PINNED)]
        ranked = pinned + [i for i in ranked if i not in pinned]
    chosen, used = [], 0
    for i in ranked:
        piece = lines[i] if len(lines[i]) <= cap else lines[i][: cap - 1].rsplit(" ", 1)[0] + " ..."
        if used + len(piece) + 1 > cap:
            continue
        chosen.append((i, piece))
        used += len(piece) + 1
    if not chosen and lines:
        chosen = [(0, lines[0][: cap - 4] + " ...")]
    return "\n".join(p for _, p in sorted(chosen))


def search(index: Bm25Index, question: str, role: Optional[str] = None, k: int = 4) -> List[dict]:
    """Top ``k`` entries for ``question``; entries owned by ``role`` rank higher but are not the only ones returned."""
    if role is not None and role not in ROLE_IDS:
        raise ValueError(f"unknown role {role!r}; expected one of {', '.join(ROLE_IDS)}")
    if not question or not question.strip() or k < 1:
        return []
    qt = tokenize(question, expand=True)
    if not qt:
        return []
    raw = index.scores(qt)
    scored: List[Tuple[float, AtlasEntry]] = []
    for s, e in zip(raw, index.entries):
        if s <= 0:
            continue
        if role is not None and e.roles:
            s *= OWNER_BOOST if e.roles[0] == role else ROLE_BOOST if role in e.roles else 1.0
        if e.kind == "guide":
            s *= GUIDE_BOOST
        if "retired" in e.tags:
            s *= RETIRED_PENALTY
        scored.append((s, e))
    scored.sort(key=lambda p: (-p[0], p[1].id))
    if not scored:
        return []
    top = scored[0][0]
    qset = set(qt)
    results = []
    for s, e in scored[:k]:
        if s < top * MIN_RELATIVE_SCORE:
            break
        results.append(
            {
                "id": e.id,
                "kind": e.kind,
                "title": e.title,
                "owner": e.owner,
                "score": round(s, 3),
                "source": e.source,
                "snippet": _snippet(e, qset, GUIDE_SNIPPET_CHARS if e.kind == "guide" else SNIPPET_CHARS),
                "calls": e.calls[:6],
                "cost": e.cost,
                "licence": e.licence,
                "verified": e.verified,
            }
        )
    return results
