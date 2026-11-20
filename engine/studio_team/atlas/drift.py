"""Freshness check: does the built Atlas still match the registry, the MCP tool list, the routers and the sources?

Only CONTENT differences count as drift (file hashes with CRLF folded to LF, ids, descriptions). A moved git HEAD is
reported but is not drift on its own, so an unrelated commit never raises a false alarm.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from . import generate as gen
from .sources import Sources


def git_head(root: Path) -> Optional[str]:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    head = out.stdout.strip()
    return head if out.returncode == 0 and len(head) == 40 else None


def _source_files(root: Path, sources: Sources) -> List[str]:
    files = [rel for rel, _, _ in gen.doc_files(root, sources)]
    files += sorted(sources.routers)
    base = Path(root).resolve()
    gdir = gen.resolve_in_root(root, sources.guides_dir)
    if gdir.is_dir():
        files += [p.relative_to(base).as_posix() for p in sorted(gdir.glob("*.md"))]
    for notes in sources.workflow_notes.values():  # files only cited by a note
        files += [n[2] for n in notes]
    if gdir.is_dir():  # files only cited by a guide claim
        for p in sorted(gdir.glob("*.md")):
            files += [m[0] for m in gen._SRC.findall(p.read_text(encoding="utf-8", errors="replace"))]
    return sorted(set(files))


def current_manifest(root: Path, sources: Sources, *, registry_file: Optional[Path] = None) -> dict:
    """What the sources look like right now. ``registry_file`` is a test hook: read the registry from that copy."""
    if registry_file is not None:
        text = Path(registry_file).read_text(encoding="utf-8")
        reg_sha = hashlib.sha256(text.encode("utf-8").replace(b"\r\n", b"\n")).hexdigest()
        rows = json.loads(text)
    else:
        reg_sha = gen.file_sha(root, sources.registry)
        rows = gen.load_registry(root, sources.registry)
    tools: Dict[str, str] = {}
    if sources.tools:
        tools = {
            r["name"]: hashlib.sha256(
                (r["name"] + "\0" + r["description"] + "\0" + json.dumps(r["schema"], sort_keys=True, default=str)).encode("utf-8")
            ).hexdigest()[:16]
            for r in gen.tool_rows()
        }
    routes = [e.id for e in gen.route_entries(root, sources)]
    return {
        "git_head": git_head(root),
        "registry": {"path": sources.registry, "sha256": reg_sha, "ids": sorted(r["id"] for r in rows)},
        "tools": tools,
        "routes": routes,
        "sources": {rel: gen.file_sha(root, rel) for rel in _source_files(root, sources)},
    }


def compare(saved: dict, now: dict) -> dict:
    items: List[str] = []
    s_ids, n_ids = set(saved["registry"]["ids"]), set(now["registry"]["ids"])
    items += [f"workflow added to the registry: {i}" for i in sorted(n_ids - s_ids)]
    items += [f"workflow removed from the registry: {i}" for i in sorted(s_ids - n_ids)]
    if s_ids == n_ids and saved["registry"]["sha256"] != now["registry"]["sha256"]:
        items.append("workflow registry content changed (same workflow ids)")
    st, nt = saved.get("tools", {}), now.get("tools", {})
    items += [f"MCP tool added: {n}" for n in sorted(set(nt) - set(st))]
    items += [f"MCP tool removed: {n}" for n in sorted(set(st) - set(nt))]
    items += [f"MCP tool description or inputs changed: {n}" for n in sorted(n for n in set(st) & set(nt) if st[n] != nt[n])]
    sr, nr = set(saved.get("routes", [])), set(now.get("routes", []))
    items += [f"API route added: {r}" for r in sorted(nr - sr)]
    items += [f"API route removed: {r}" for r in sorted(sr - nr)]
    ss, ns = saved.get("sources", {}), now.get("sources", {})
    for rel in sorted(set(ss) | set(ns)):
        if rel not in ns:
            items.append(f"source no longer listed: {rel}")
        elif ns[rel] is None:
            items.append(f"source file missing: {rel}")
        elif rel not in ss:
            items.append(f"new source not in the Atlas: {rel}")
        elif ss[rel] != ns[rel]:
            items.append(f"source file changed since the build: {rel}")
    built, cur = saved.get("git_head"), now.get("git_head")
    return {
        "drift": bool(items),
        "items": items,
        "head_moved": bool(built and cur and built != cur),
        "built_head": built,
        "current_head": cur,
    }


def check(root: Path, sources: Sources, saved: dict, *, registry_file: Optional[Path] = None) -> dict:
    try:
        now = current_manifest(root, sources, registry_file=registry_file)
    except gen.AtlasBuildError as exc:
        return {"drift": True, "items": [f"cannot read the sources: {exc}"], "head_moved": False, "built_head": saved.get("git_head"), "current_head": None}
    return compare(saved, now)
