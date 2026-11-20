"""Build, load, ask and status for the Atlas. Output goes under ``<app data>/atlas`` (never into the repo)."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from . import drift, generate
from .index import Bm25Index, search
from .models import AtlasBuildError, AtlasEntry, AtlasNotBuilt
from .sources import Sources

REPO_ROOT = Path(__file__).resolve().parents[3]
ATLAS_FILE = "atlas.json"
FORMAT_VERSION = 1


def default_out_dir() -> Path:
    from engine.config.settings import settings

    return Path(settings.app_data_dir) / "atlas"


def build(root: Optional[Path] = None, out_dir: Optional[Path] = None, sources: Optional[Sources] = None) -> dict:
    """Generate every entry from the real sources and write ``atlas.json`` atomically. Returns a small summary."""
    root = Path(root or REPO_ROOT)
    out_dir = Path(out_dir or default_out_dir())
    sources = sources or Sources()
    entries = generate.all_entries(root, sources)
    manifest = drift.current_manifest(root, sources)
    built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {
        "format": FORMAT_VERSION,
        "built_at": built_at,
        "manifest": manifest,
        "entries": [e.model_dump() for e in entries],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out_dir, prefix=".atlas-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp, out_dir / ATLAS_FILE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {"path": str(out_dir / ATLAS_FILE), "built_at": built_at, "git_head": manifest["git_head"], **_counts(entries)}


def _counts(entries: List[AtlasEntry]) -> dict:
    return {
        "entries": len(entries),
        "by_kind": dict(Counter(e.kind for e in entries)),
        "by_owner_role": dict(sorted(Counter(e.owner for e in entries).items(), key=lambda kv: str(kv[0]))),
    }


@dataclass
class Loaded:
    entries: List[AtlasEntry]
    manifest: dict
    built_at: str
    index: Bm25Index


_CACHE: dict = {}
_LOCK = threading.Lock()


def load(out_dir: Optional[Path] = None) -> Loaded:
    path = Path(out_dir or default_out_dir()) / ATLAS_FILE
    if not path.is_file():
        raise AtlasNotBuilt("The Atlas has not been built yet: run `.venv\\Scripts\\python.exe tools/studio_team/atlas.py build`.")
    key = (str(path), path.stat().st_mtime_ns)
    with _LOCK:
        cached = _CACHE.get(str(path))
        if cached and cached[0] == key:
            return cached[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = [AtlasEntry(**e) for e in data["entries"]]
        m = data["manifest"]
        if not (isinstance(m.get("registry"), dict) and "ids" in m["registry"] and "sha256" in m["registry"] and "sources" in m):
            raise KeyError("manifest")
        loaded = Loaded(entries, m, data.get("built_at", ""), Bm25Index(entries))
    except (ValueError, KeyError, TypeError) as exc:
        raise AtlasBuildError(f"The built Atlas file is damaged ({type(exc).__name__}); rebuild it.") from exc
    with _LOCK:
        _CACHE[str(path)] = (key, loaded)
    return loaded


def ask(question: str, role: Optional[str] = None, k: int = 4, out_dir: Optional[Path] = None) -> dict:
    """Only the entries relevant to ``question`` (best first, role-owned ones boosted), each with a small snippet."""
    atlas = load(out_dir)
    results = search(atlas.index, question, role, k=max(1, min(int(k), 10)))
    return {
        "question": question,
        "role": role,
        "count": len(results),
        "chars": sum(len(r["snippet"]) for r in results),
        "atlas_built_at": atlas.built_at,
        "results": results,
    }


def status(out_dir: Optional[Path] = None, root: Optional[Path] = None, sources: Optional[Sources] = None) -> dict:
    root = Path(root or REPO_ROOT)
    sources = sources or Sources()
    try:
        atlas = load(out_dir)
    except AtlasNotBuilt as exc:
        return {"built": False, "detail": str(exc)}
    report = drift.check(root, sources, atlas.manifest)
    return {"built": True, "built_at": atlas.built_at, **_counts(atlas.entries), "drift": report}
