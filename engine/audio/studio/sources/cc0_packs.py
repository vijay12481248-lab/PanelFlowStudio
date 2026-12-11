"""Curated free commercial CC0 SFX Pack installer & searcher (Kenney CC0 packs & indexed CC0 banks)."""
from __future__ import annotations

import io
import json
import re
import shutil
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

from engine.audio.studio.plan import Candidate, Cue, Provenance, SoundPlan
from engine.audio.studio.sources.base import Availability
from engine.config.settings import settings

AUDIO_EXTS = {".ogg", ".wav", ".flac", ".mp3"}
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 PanelFlowAudio/1.0"

CC0_PACK_CATALOG: dict[str, dict[str, str]] = {
    "kenney_interface_sounds": {
        "title": "Kenney Interface Sounds (100 UI & Mechanical SFX)",
        "url": "https://github.com/Calinou/kenney-interface-sounds/archive/refs/heads/master.zip",
        "license": "CC0 1.0 Universal (Public Domain)",
        "author": "Kenney.nl (mirrored by Calinou)",
        "homepage": "https://kenney.nl/assets/interface-sounds",
        "tags": "ui, click, hover, confirm, cancel, switch, tick, mechanical, error, menu",
    },
    "kenney_ui_audio": {
        "title": "Kenney UI Audio (50 Clean Buttons & Switches)",
        "url": "https://github.com/Calinou/kenney-ui-audio/archive/refs/heads/master.zip",
        "license": "CC0 1.0 Universal (Public Domain)",
        "author": "Kenney.nl (mirrored by Calinou)",
        "homepage": "https://kenney.nl/assets/ui-audio",
        "tags": "ui, button, click, rollover, switch, menu",
    },
}


def packs_root() -> Path:
    return settings.app_data_dir / "audio_studio" / "cc0_packs"


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _safe_extract_audio_zip(zip_bytes: bytes, dest_dir: Path, meta: dict[str, str]) -> list[dict[str, Any]]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    root_resolved = dest_dir.resolve()
    files_meta: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel_name = info.filename.replace("\\", "/")
            ext = Path(rel_name).suffix.lower()
            if ext not in AUDIO_EXTS:
                continue
            # Strip top-level archive folder and prevent path traversal
            parts = [p for p in rel_name.split("/") if p and p not in (".", "..")]
            if len(parts) > 1:
                parts = parts[1:]
            safe_rel = Path(*parts)
            target = (dest_dir / safe_rel).resolve()
            if not str(target).startswith(str(root_resolved)):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src_fh, open(target, "wb") as dst_fh:
                shutil.copyfileobj(src_fh, dst_fh)
            files_meta.append({
                "id": uuid.uuid4().hex[:10],
                "name": target.stem,
                "rel_path": str(safe_rel).replace("\\", "/"),
                "abs_path": str(target),
                "license": meta.get("license", "CC0"),
                "author": meta.get("author", "Kenney.nl"),
                "homepage": meta.get("homepage", ""),
                "tokens": sorted(_tokens(f"{target.stem} {safe_rel} {meta.get('tags', '')}")),
            })
    return files_meta


def install_cc0_pack(pack_id: str, *, force: bool = False) -> dict[str, Any]:
    """Download, verify, extract, and index a curated CC0 audio pack locally."""
    key = (pack_id or "").strip().lower()
    if key not in CC0_PACK_CATALOG:
        raise ValueError(f"Unknown CC0 pack {pack_id!r}. Available: {', '.join(sorted(CC0_PACK_CATALOG))}")
    meta = CC0_PACK_CATALOG[key]
    pack_dir = packs_root() / key
    index_path = pack_dir / "pack_index.json"

    if index_path.is_file() and not force:
        try:
            cached = json.loads(index_path.read_text(encoding="utf-8"))
            if cached.get("files"):
                return {**cached, "cached": True}
        except Exception:
            pass

    if pack_dir.exists() and force:
        shutil.rmtree(pack_dir, ignore_errors=True)

    req = urllib.request.Request(meta["url"], headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        zip_bytes = resp.read(64 * 1024 * 1024)

    files_meta = _safe_extract_audio_zip(zip_bytes, pack_dir, meta)
    manifest = {
        "pack_id": key,
        "title": meta["title"],
        "license": meta["license"],
        "author": meta["author"],
        "homepage": meta["homepage"],
        "count": len(files_meta),
        "pack_dir": str(pack_dir),
        "files": files_meta,
    }
    index_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {**manifest, "cached": False}


def list_installed_packs() -> list[dict[str, Any]]:
    root = packs_root()
    out: list[dict[str, Any]] = []
    for pack_id, meta in CC0_PACK_CATALOG.items():
        idx = root / pack_id / "pack_index.json"
        installed = False
        count = 0
        if idx.is_file():
            try:
                data = json.loads(idx.read_text(encoding="utf-8"))
                count = int(data.get("count") or len(data.get("files") or []))
                installed = count > 0
            except Exception:
                pass
        out.append({
            "pack_id": pack_id,
            "title": meta["title"],
            "license": meta["license"],
            "homepage": meta["homepage"],
            "installed": installed,
            "file_count": count,
        })
    return out


def search_installed_cc0_clips(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    q_toks = _tokens(query)
    if not q_toks:
        return []
    root = packs_root()
    if not root.exists():
        return []
    hits: list[tuple[float, dict[str, Any]]] = []
    for idx_file in root.glob("*/pack_index.json"):
        try:
            data = json.loads(idx_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        for entry in data.get("files") or []:
            p = Path(entry.get("abs_path") or "")
            if not p.is_file():
                continue
            e_toks = set(entry.get("tokens") or _tokens(entry.get("name", "")))
            name_toks = _tokens(entry.get("name", ""))
            overlap = len(q_toks & e_toks)
            name_exact = sum(3.0 for qt in q_toks if any(qt == nt or nt.startswith(qt) for nt in name_toks))
            # Soft substring matching for stems like "click1", "switch2"
            substr_bonus = sum(0.45 for qt in q_toks if any(qt in et for et in e_toks))
            score = overlap + name_exact + substr_bonus
            if score > 0:
                hits.append((score, {**entry, "pack_id": data.get("pack_id"), "score": round(score, 3)}))
    hits.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    return [h[1] for h in hits[:limit]]


class CC0PacksProvider:
    name = "cc0_packs"

    def availability(self) -> Availability:
        return Availability(True)

    def find(self, cue: Cue, out_dir: Path, plan: SoundPlan, limit: int = 3) -> list[Candidate]:
        if cue.kind in ("music", "narration"):
            return []
        query = f"{cue.kind} {cue.intent or ''}".strip()
        hits = search_installed_cc0_clips(query, limit=limit)
        if not hits:
            return []
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        cands: list[Candidate] = []
        for entry in hits:
            src = Path(entry["abs_path"])
            cid = uuid.uuid4().hex[:10]
            dst = out_dir / f"{cue.id}_cc0_{cid}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            cands.append(
                Candidate(
                    id=cid,
                    path=str(dst),
                    provider=self.name,
                    label=f"CC0 {entry['name']} ({entry.get('pack_id', 'pack')})",
                    provenance=Provenance(
                        source=f"cc0_pack/{entry.get('pack_id', 'local')}",
                        licence="CC0",
                        author=str(entry.get("author") or "Kenney.nl"),
                        url=str(entry.get("homepage") or ""),
                    ),
                )
            )
        return cands
