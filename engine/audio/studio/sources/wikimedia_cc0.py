"""Wikimedia Commons CC0 / Public Domain audio search provider (zero API key, commercial-safe)."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

from engine.audio.studio.licence import licence_allowed
from engine.audio.studio.plan import Candidate, Cue, Provenance, SoundPlan
from engine.audio.studio.sources.base import Availability

API = "https://commons.wikimedia.org/w/api.php"
MAX_BYTES = 8 * 1024 * 1024
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 PanelFlowAudio/1.0"
_ALLOWED_EXT = {".ogg", ".oga", ".wav", ".flac", ".mp3"}


def _default_get(url: str) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(MAX_BYTES + 1), r.headers.get("Content-Type", "")


def _normalize_license(raw_short: str, raw_usage: str) -> str:
    text = f"{raw_short} {raw_usage}".lower()
    if "cc0" in text or "cc-zero" in text:
        return "CC0"
    if "public domain" in text or text in {"pd", "pdm"} or "pd-" in text:
        return "PDM"
    return raw_short.strip() or "UNKNOWN"


class WikimediaCC0Provider:
    name = "wikimedia_cc0"

    def __init__(self, http_get: Callable[[str], tuple[bytes, str]] | None = None):
        self._get = http_get or _default_get
        self._error: str | None = None

    def availability(self) -> Availability:
        return Availability(self._error is None, self._error)

    def search_records(self, query: str, limit: int = 5, allow_cc_by: bool = False) -> list[dict[str, Any]]:
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"{query} filetype:audio",
            "gsrnamespace": "6",
            "gsrlimit": str(max(6, limit * 3)),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata|mediatype",
            "format": "json",
        }
        try:
            body, _ = self._get(f"{API}?{urllib.parse.urlencode(params)}")
            data = json.loads(body)
        except (OSError, ValueError) as exc:
            self._error = f"Wikimedia Commons unreachable: {exc}"
            return []
        self._error = None

        pages = (data.get("query") or {}).get("pages") or {}
        out: list[dict[str, Any]] = []
        for page in pages.values():
            info_list = page.get("imageinfo") or []
            if not info_list:
                continue
            info = info_list[0]
            if int(info.get("size") or 0) > MAX_BYTES:
                continue
            url = str(info.get("url") or "")
            ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
            if ext not in _ALLOWED_EXT:
                continue
            meta = info.get("extmetadata") or {}
            short_lic = html.unescape(re.sub(r"<[^>]+>", "", str((meta.get("LicenseShortName") or {}).get("value", ""))))
            usage = html.unescape(re.sub(r"<[^>]+>", "", str((meta.get("UsageTerms") or {}).get("value", ""))))
            lic = _normalize_license(short_lic, usage)
            if not licence_allowed(lic, allow_cc_by):
                continue
            artist = html.unescape(re.sub(r"<[^>]+>", "", str((meta.get("Artist") or {}).get("value", "")))).strip()
            out.append({
                "id": str(page.get("pageid") or uuid.uuid4().hex[:10]),
                "title": str(page.get("title") or "").removeprefix("File:"),
                "url": url,
                "landing_url": info.get("descriptionurl") or url,
                "license": lic.upper(),
                "author": artist or "Wikimedia Commons Contributor",
                "ext": ".ogg" if ext == ".oga" else ext,
            })
            if len(out) >= limit:
                break
        return out

    def find(self, cue: Cue, out_dir: Path, plan: SoundPlan, limit: int = 3) -> list[Candidate]:
        if cue.kind in ("music", "narration"):
            return []
        query = (cue.intent or cue.kind).strip()
        if not query:
            return []
        records = self.search_records(query, limit=limit, allow_cc_by=plan.allow_cc_by)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        cands: list[Candidate] = []
        for rec in records:
            try:
                data, _ = self._get(rec["url"])
            except OSError as exc:
                self._error = f"Wikimedia download failed: {exc}"
                continue
            if len(data) > MAX_BYTES or len(data) < 64:
                continue
            rid = re.sub(r"[^A-Za-z0-9_-]", "", str(rec["id"]))[:12] or uuid.uuid4().hex[:10]
            path = out_dir / f"{cue.id}_wm_{rid}{rec['ext']}"
            path.write_bytes(data)
            cands.append(
                Candidate(
                    id=rid,
                    path=str(path),
                    provider=self.name,
                    label=rec["title"],
                    provenance=Provenance(
                        source="wikimedia_commons",
                        licence=rec["license"],
                        url=rec["landing_url"],
                        author=rec["author"],
                    ),
                )
            )
        return cands
