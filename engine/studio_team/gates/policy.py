"""YouTube policy checklist, FETCHED LIVE from current YouTube Help pages and cited (never recalled from memory).

Each item names a policy page. The gate fetches it (cache: snippets only, 24 h), finds the item's phrase on the page and cites url + fetch date +
a verbatim snippet of at most 12 words. The gate does not judge policy: it checks that the pipeline's DECLARED facts about the video (original
content added, synthetic media and its disclosure, audio sources recorded, the owner's made-for-kids declaration) exist and are consistent with
the cited page. No fetch, no phrase on the page, or no declaration = `not_verified`. A declaration that says "no" = `fail`.
"""
from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from .schema import GateResult, Redo, derive_status

MAX_SNIPPET_WORDS = 12
CACHE_TTL_S = 24 * 3600
USER_AGENT = "PanelFlowStudio-policy-check/1.0"


@dataclass(frozen=True)
class PolicyItem:
    id: str
    title: str
    url: str
    needle: str  # regex that must still be on the live page for the item to count as cited


CHECKLIST = (
    PolicyItem("inauthentic_content", "Reused or mass-produced content", "https://support.google.com/youtube/answer/1311392?hl=en", r"mass-produced"),
    PolicyItem("synthetic_disclosure", "Disclosure of realistic synthetic media", "https://support.google.com/youtube/answer/14328491?hl=en",
               r"disclose AI-generated or altered content"),
    PolicyItem("music_rights", "Music and audio rights", "https://support.google.com/youtube/answer/2797466?hl=en", r"Creative Commons license"),
    PolicyItem("made_for_kids", "Made for kids setting", "https://support.google.com/youtube/answer/9527654?hl=en", r"legally required to comply with the Children"),
)


def http_fetcher(url: str) -> str:
    """Live page text (scripts/styles/tags removed, entities decoded). Sends only a generic client name."""
    import httpx

    r = httpx.get(url, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=20)
    r.raise_for_status()
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", r.text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(html.unescape(text).replace("\xa0", " ").split())


def _snippet(text: str, needle: str) -> Optional[str]:
    text = " ".join(text.split())
    m = re.search(needle, text, re.I)
    if m is None:
        return None
    words = text.split()
    pos = len(text[: m.start()].split())
    span = max(1, len(m.group(0).split()))
    if span >= MAX_SNIPPET_WORDS:
        return " ".join(words[pos: pos + MAX_SNIPPET_WORDS])
    room = MAX_SNIPPET_WORDS - span
    before = min(room // 2, pos)
    start = pos - before
    return " ".join(words[start: start + MAX_SNIPPET_WORDS])


def _load(cache_path: Path) -> dict:
    try:
        data = json.loads(Path(cache_path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _date(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def fetch_policy(items: Sequence[PolicyItem], *, fetcher: Callable[[str], str] = http_fetcher, cache_path: Path,
                 now: Optional[float] = None, ttl: float = CACHE_TTL_S) -> Dict[str, dict]:
    now = time.time() if now is None else now
    cache = _load(cache_path)
    out: Dict[str, dict] = {}
    dirty = False
    for item in items:
        hit = cache.get(item.id)
        snip = hit.get("snippet") if isinstance(hit, dict) else None
        if (isinstance(hit, dict) and hit.get("url") == item.url and hit.get("needle") == item.needle
                and isinstance(hit.get("fetched_ts"), (int, float)) and 0 <= now - hit["fetched_ts"] < ttl
                and isinstance(snip, str) and 0 < len(snip.split()) <= MAX_SNIPPET_WORDS and re.search(item.needle, snip, re.I)):
            out[item.id] = {"status": "cited", "url": item.url, "fetched_at": _date(hit["fetched_ts"]), "snippet": hit["snippet"], "from_cache": True}
            continue
        try:
            snippet = _snippet(fetcher(item.url), item.needle)
        except Exception as exc:
            out[item.id] = {"status": "not_verified", "url": item.url, "reason": f"live fetch failed ({type(exc).__name__})"}
            continue
        if snippet is None:
            out[item.id] = {"status": "not_verified", "url": item.url, "reason": "the policy phrase is no longer found on the live page (the page changed: re-read it)"}
            continue
        cache[item.id] = {"url": item.url, "needle": item.needle, "fetched_ts": now, "snippet": snippet}
        dirty = True
        out[item.id] = {"status": "cited", "url": item.url, "fetched_at": _date(now), "snippet": snippet, "from_cache": False}
    if dirty:
        try:
            p = Path(cache_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(cache), encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass  # a cache that cannot be written only costs a refetch
    return out


def _judge(item_id: str, d: dict) -> tuple:
    """(status, declared value or note, redo or None) from the pipeline's declaration."""
    if item_id == "inauthentic_content":
        v = d.get("original_content_added")
        if not isinstance(v, bool):
            return "not_verified", None, "original-content declaration (original narration/art added, not a re-upload) missing"
        return ("pass", v, None) if v else ("fail", v, Redo("producer", "the video must add original narration/art, not reuse others' content"))
    if item_id == "synthetic_disclosure":
        real, disc = d.get("realistic_synthetic_media"), d.get("synthetic_disclosure_set")
        if not isinstance(real, bool):
            return "not_verified", None, "declaration whether the video shows realistic synthetic people/events is missing"
        if not real:
            return "pass", False, None
        if not isinstance(disc, bool):
            return "not_verified", True, "realistic synthetic media is declared but nobody recorded whether the disclosure was set"
        return ("pass", True, None) if disc else ("fail", True, Redo("compliance_publisher", "set the altered/synthetic content disclosure before upload"))
    if item_id == "music_rights":
        v = d.get("audio_sources_recorded")
        if not isinstance(v, bool):
            return "not_verified", None, "declaration that every track and effect has a recorded source and licence is missing"
        return ("pass", v, None) if v else ("fail", v, Redo("voice_audio", "record source and licence for every track and effect (or replace it)"))
    if item_id == "made_for_kids":
        v = d.get("made_for_kids_declared")
        if not isinstance(v, bool):
            return "not_verified", None, "the owner's made-for-kids declaration is missing (it has no default)"
        return "pass", bool(v), None
    return "not_verified", None, f"unknown checklist item {item_id}"


def run_policy_gate(declarations: dict, *, fetcher: Callable[[str], str] = http_fetcher, cache_path: Path, now: Optional[float] = None,
                    items: Sequence[PolicyItem] = CHECKLIST) -> GateResult:
    cited = fetch_policy(items, fetcher=fetcher, cache_path=cache_path, now=now)
    checks: List[str] = []
    redo: List[Redo] = []
    unverified: List[str] = []
    notes: List[str] = []
    ev: Dict[str, dict] = {}
    for item in items:
        c = cited[item.id]
        status, value, extra = _judge(item.id, declarations)
        entry = dict(c, title=item.title, declared=value)
        if status == "fail":
            checks.append("fail")
            redo.append(extra)
            notes.append(f"{item.title}: declared not compliant")
        else:
            reasons = []
            if c["status"] != "cited":
                reasons.append(c["reason"])
            if status == "not_verified":
                reasons.append(extra)
            if reasons:
                checks.append("not_verified")
                unverified.append(f"{item.title}: " + "; ".join(reasons))
                entry["status"] = "not_verified"
            else:
                checks.append("pass")
                entry["status"] = "pass"
        ev[item.id] = entry
    status = derive_status(checks)
    summary = "; ".join(notes) if notes else ("every item cited from the live policy page and declared" if status == "pass" else f"{len(unverified)} item(s) not verified")
    return GateResult("youtube_policy", status, summary,
                      {"items": ev, "note": "pages fetched live; the gate cites them and checks declared facts, it does not judge policy. Declarations are what the pipeline SAYS, not measured."},
                      redo if status == "fail" else [], unverified)
