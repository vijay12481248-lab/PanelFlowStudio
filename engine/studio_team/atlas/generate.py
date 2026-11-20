"""Generators: real source files -> ``AtlasEntry`` lists. No network, no model, no randomness."""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import re
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from engine.studio_team.defaults import ROLE_IDS

from .models import AtlasBuildError, AtlasEntry
from .sources import (
    DEFAULT_TOOL_ROLES,
    IMAGE_PURPOSES,
    ROLE_BY_DOMAIN,
    ROLE_BY_PREFIX,
    VIDEO_PURPOSES,
    Sources,
)

DOC_PART_CHARS = 1600
_SPACE = re.compile(r"\s+")


# -- safe file access ---------------------------------------------------------------------------
def resolve_in_root(root: Path, rel: str) -> Path:
    """``root / rel`` and refuse anything that resolves outside ``root``."""
    root = Path(root).resolve()
    path = (root / rel).resolve()
    if root != path and root not in path.parents:
        raise AtlasBuildError(f"source path escapes the repository: {rel}")
    return path


def read_text(root: Path, rel: str) -> str:
    path = resolve_in_root(root, rel)
    if not path.is_file():
        raise AtlasBuildError(f"source file is missing: {rel}")
    return path.read_text(encoding="utf-8", errors="replace")


def norm(text: str) -> str:
    """Whitespace-insensitive form used to match needles (line wraps and CRLF do not matter)."""
    return _SPACE.sub(" ", text).strip()


def needle_in(root: Path, rel: str, needle: str) -> bool:
    return norm(needle) in norm(read_text(root, rel))


def file_sha(root: Path, rel: str) -> Optional[str]:
    """sha256 of the file with CRLF folded to LF (a checkout setting must not look like drift)."""
    path = resolve_in_root(root, rel)
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _today() -> str:
    return date.today().isoformat()


# -- workflows ----------------------------------------------------------------------------------
def load_registry(root: Path, rel: str) -> List[dict]:
    try:
        data = json.loads(read_text(root, rel))
    except json.JSONDecodeError as exc:
        raise AtlasBuildError(f"workflow registry is not valid JSON: {rel} ({exc.msg})") from exc
    if not isinstance(data, list):
        raise AtlasBuildError(f"workflow registry has an unexpected layout: {rel}")
    return data


def workflow_roles(purpose: str) -> List[str]:
    if purpose in VIDEO_PURPOSES:
        return ["animator"]
    if purpose in IMAGE_PURPOSES or purpose.startswith("retired_"):
        return ["image_artist"]
    return ["engineer"]


def workflow_entries(root: Path, sources: Sources) -> List[AtlasEntry]:
    rows = load_registry(root, sources.registry)
    verified = _today()
    out: List[AtlasEntry] = []
    for row in rows:
        wid = row["id"]
        purpose = row.get("purpose", "")
        vram = row.get("gpu_vram_mb")
        models = row.get("model_files") or []
        slots = sorted((row.get("patch_slots") or {}).keys())
        notes = sources.workflow_notes.get(wid, [])
        retired = purpose.startswith("retired_") or any(n[0] == "status" and n[1].startswith("Retired") for n in notes)
        lines = [
            f"Workflow `{wid}` (purpose: {purpose}). GPU memory declared in the registry: {vram} MB. Model files: {', '.join(models) or 'none listed'}.",
            f"Inputs you can patch: {', '.join(slots) or 'none listed'}. Dimension policy: {json.dumps(row.get('dimension_policy'))}.",
        ]
        refs = [sources.registry]
        licence: Optional[str] = None
        have = {"when": [], "licence": [], "measured": [], "failure": [], "status": []}
        for label, text, src, needle in notes:
            if not needle_in(root, src, needle):
                raise AtlasBuildError(f"note for {wid} cannot be traced: {src} no longer contains {needle!r}")
            have[label].append(f"{text} [src: {src}]")
            if src not in refs:
                refs.append(src)
        for label, title in (("status", "Status"), ("when", "When to choose"), ("measured", "Measured"), ("failure", "Known failure"), ("licence", "Licence")):
            if have[label]:
                lines.append(f"{title}: " + " ".join(have[label]))
        if not have["measured"]:
            lines.append("Measured: not measured (no result for this workflow in the repo docs).")
        if not have["licence"]:
            lines.append("Licence: not recorded in the repo; treat as unchecked for monetised use.")
        licence = " ".join(have["licence"]) or "not recorded (unchecked)"
        calls = [f"workflow id '{wid}' from the registry, patched and submitted by ArtEngine.run(workflow)  [engine/comfyui/art.py]"] if purpose in IMAGE_PURPOSES else [
            f"workflow id '{wid}' from the registry (film.make_clips / animate.animate_beats submit it through ArtEngine.run)"
        ]
        out.append(
            AtlasEntry(
                id=f"workflow:{wid}",
                kind="workflow",
                title=f"{wid} ({purpose})",
                summary=f"{purpose}; {vram} MB GPU; " + ("RETIRED, do not choose." if retired else "registered workflow."),
                text="\n".join(lines),
                tags=["workflow", purpose, wid.replace("_", " ")] + (["retired"] if retired else []),
                roles=workflow_roles(purpose),
                source=sources.registry,
                refs=refs[1:],
                calls=calls,
                cost=f"{vram} MB GPU memory" if vram else None,
                licence=licence,
                verified=verified,
            )
        )
    return out


# -- MCP tools ----------------------------------------------------------------------------------
_BRIDGE_CALL = re.compile(r"bridge\.(get|post|put|delete|patch)\(\s*f?[\"']([^\"']+)[\"']")


def tool_roles(name: str, domain: str) -> List[str]:
    for prefix, roles in ROLE_BY_PREFIX:
        if name.startswith(prefix):
            return list(roles)
    return list(ROLE_BY_DOMAIN.get(domain, DEFAULT_TOOL_ROLES))


def _relative(root: Path, file: Optional[str]) -> Optional[str]:
    if not file:
        return None
    try:
        return Path(file).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def _load_tool_registry():
    import engine.mcp.tools  # noqa: F401  (importing registers every tool)
    from engine.mcp.registry import registry

    return registry


def tool_rows() -> List[dict]:
    """The live MCP tool list as plain dicts (name, description, domain, schema)."""
    registry = _load_tool_registry()
    return [
        {"name": t.name, "description": t.description, "domain": t.domain, "schema": t.input_schema, "handler": t.handler}
        for t in sorted(registry._tools.values(), key=lambda x: x.name)
    ]


def tool_entries(root: Path) -> List[AtlasEntry]:
    verified = _today()
    out: List[AtlasEntry] = []
    for row in tool_rows():
        handler = row["handler"]
        try:
            src_lines, first = inspect.getsourcelines(handler)
            body = "".join(src_lines)
            file = _relative(root, inspect.getsourcefile(handler))
        except (OSError, TypeError):
            body, first, file = "", 0, None
        api = [f"API {m.upper()} {p}" for m, p in _BRIDGE_CALL.findall(body)]
        props = (row["schema"] or {}).get("properties", {}) or {}
        params = [
            f"{k} ({v.get('type', 'any')}){': ' + v['description'] if v.get('description') else ''}"
            for k, v in props.items()
            if isinstance(v, dict)
        ]
        text = row["description"] + ("\nParameters: " + "; ".join(params) if params else "\nParameters: none")
        out.append(
            AtlasEntry(
                id=f"tool:{row['name']}",
                kind="tool",
                title=row["name"],
                summary=row["description"][:200],
                text=text,
                tags=["mcp", "tool", row["domain"], row["name"].replace("_", " ")],
                roles=tool_roles(row["name"], row["domain"]),
                source=f"{file}:{first}" if file else f"engine.mcp.tools ({row['name']})",
                calls=[f"MCP tool {row['name']}"] + api,
                verified=verified,
            )
        )
    return out


# -- API routes (allow-listed routers, read with ast so nothing is imported) -----------------------
_HTTP = {"get", "post", "put", "delete", "patch"}


def _router_prefix(tree: ast.AST) -> str:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "APIRouter":
            for kw in node.keywords:
                if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                    return str(kw.value.value)
    return ""


def route_rows(root: Path, rel: str) -> List[dict]:
    try:
        tree = ast.parse(read_text(root, rel))
    except SyntaxError as exc:
        raise AtlasBuildError(f"router file does not parse: {rel} (line {exc.lineno})") from exc
    prefix = _router_prefix(tree)
    rows = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Attribute)
                and dec.func.attr in _HTTP
                and dec.args
                and isinstance(dec.args[0], ast.Constant)
            ):
                rows.append(
                    {
                        "method": dec.func.attr.upper(),
                        "path": prefix + str(dec.args[0].value),
                        "doc": ast.get_docstring(node) or "",
                        "name": node.name,
                        "args": [a.arg for a in node.args.args if a.arg not in {"self", "db", "request"}],
                        "line": node.lineno,
                    }
                )
    return sorted(rows, key=lambda r: (r["path"], r["method"]))


def route_entries(root: Path, sources: Sources) -> List[AtlasEntry]:
    verified = _today()
    out: List[AtlasEntry] = []
    for rel, (roles, tags) in sorted(sources.routers.items()):
        for r in route_rows(root, rel):
            out.append(
                AtlasEntry(
                    id=f"route:{r['method']} {r['path']}",
                    kind="route",
                    title=f"{r['method']} {r['path']}",
                    summary=(r["doc"] or r["name"].replace("_", " "))[:200],
                    text=(r["doc"] or r["name"].replace("_", " ")) + (f"\nHandler arguments: {', '.join(r['args'])}" if r["args"] else ""),
                    tags=["api", "route", *tags.split(), r["name"].replace("_", " ")],
                    roles=list(roles),
                    source=f"{rel}:{r['line']}",
                    calls=[f"API {r['method']} {r['path']}"],
                    verified=verified,
                )
            )
    return out


# -- docs and skills ----------------------------------------------------------------------------
_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")


def _strip_front_matter(lines: List[str]) -> Tuple[List[str], int, str]:
    """(lines without front matter, line offset, description from the front matter)."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                desc = ""
                for ln in lines[1:i]:
                    if ln.startswith("description:"):
                        desc = ln.split(":", 1)[1].strip()
                return lines[i + 1 :], i + 1, desc
    return lines, 0, ""


def chunk_markdown(text: str) -> List[Tuple[int, str, str]]:
    """(first line number, heading path, body). Verbatim body text; split into parts of about 1.6k characters."""
    lines, offset, description = _strip_front_matter(text.splitlines())
    sections: List[Tuple[int, str, List[str]]] = []
    stack: List[Tuple[int, str]] = []
    cur_line, cur_path, cur_body = offset + 1, "intro", []
    in_fence = False
    for i, line in enumerate(lines):
        n = offset + i + 1
        if _FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else _HEADING.match(line)
        if m:
            sections.append((cur_line, cur_path, cur_body))
            level = len(m.group(1))
            stack = [(lv, t) for lv, t in stack if lv < level] + [(level, m.group(2))]
            cur_line, cur_path, cur_body = n, " > ".join(t for _, t in stack), []
        else:
            cur_body.append(line)
    sections.append((cur_line, cur_path, cur_body))
    if description:
        sections.insert(0, (1, "overview", [description]))
    out: List[Tuple[int, str, str]] = []
    for line_no, path, body in sections:
        part, start = [], line_no
        for k, ln in enumerate(body):
            part.append(ln)
            size = sum(len(x) + 1 for x in part)
            if (size > DOC_PART_CHARS * 0.75 and not ln.strip()) or size > DOC_PART_CHARS * 1.25:
                out.append((start, path, "\n".join(part).strip()))
                part, start = [], line_no + k + 1
        if part:
            out.append((start, path, "\n".join(part).strip()))
    return [(a, b, c) for a, b, c in out if len(c) >= 80]


def doc_files(root: Path, sources: Sources) -> List[Tuple[str, Tuple[str, ...], str]]:
    """Expand the allow-list (globs included) to (relative path, roles, tags). A pattern with no match is an error."""
    found: List[Tuple[str, Tuple[str, ...], str]] = []
    base = Path(root).resolve()
    for pattern, (roles, tags) in sources.docs.items():
        matches = sorted(p for p in base.glob(pattern) if p.is_file())
        if not matches:
            raise AtlasBuildError(f"source file is missing: {pattern}")
        for p in matches:
            found.append((resolve_in_root(root, p.relative_to(base).as_posix()).relative_to(base).as_posix(), roles, tags))
    return found


def doc_entries(root: Path, sources: Sources) -> List[AtlasEntry]:
    verified = _today()
    out: List[AtlasEntry] = []
    for rel, roles, tags in doc_files(root, sources):
        stem = Path(rel).stem
        for line_no, heading, body in chunk_markdown(read_text(root, rel)):
            out.append(
                AtlasEntry(
                    id=f"doc:{rel}#{line_no}",
                    kind="doc",
                    title=f"{stem}: {heading}",
                    summary=_SPACE.sub(" ", body)[:160],
                    text=body,
                    tags=["doc", *tags.split(), *heading.lower().split()],
                    roles=list(roles),
                    source=f"{rel}:{line_no}",
                    verified=verified,
                )
            )
    return out


# -- guides (hand-written, every claim carries its own source) -------------------------------------
_SRC = re.compile(r"\[src:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]")
MIN_NEEDLE_CHARS = 12
_CLEARED = re.compile(r"\b(licen[cs]e[- ]cleared|cleared for|(?:is|are|was|were) cleared)\b", re.IGNORECASE)


def parse_guide(root: Path, rel: str) -> AtlasEntry:
    raw = read_text(root, rel)
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        raise AtlasBuildError(f"guide has no front matter: {rel}")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise AtlasBuildError(f"guide front matter is not closed: {rel}") from None
    meta: Dict[str, str] = {}
    for ln in lines[1:end]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            meta[k.strip()] = v.strip()
    for key in ("id", "title", "roles", "verified"):
        if not meta.get(key):
            raise AtlasBuildError(f"guide {rel} is missing front matter key {key!r}")
    roles = [r.strip() for r in meta["roles"].split(",") if r.strip()]
    bad = [r for r in roles if r not in ROLE_IDS]
    if bad:
        raise AtlasBuildError(f"guide {rel} names unknown roles {bad}")
    problems: List[str] = []
    refs: List[str] = []
    body_lines: List[str] = []
    for i, ln in enumerate(lines[end + 1 :], start=end + 2):
        if ln.strip() and not (ln.startswith("- ") or ln.startswith("Decision:")):
            problems.append(f"{rel}:{i} body lines must be a '- ' bullet or the 'Decision:' line (no continuation lines)")
        if _CLEARED.search(ln) and not re.search(r"\bnot\b", ln, re.IGNORECASE):
            problems.append(f"{rel}:{i} claims a licence is cleared without saying it is not checked")
        if ln.startswith("- "):
            srcs = _SRC.findall(ln)
            if not srcs and not ln.startswith("- Not measured"):
                problems.append(f"{rel}:{i} bullet has no [src: path | needle] and does not start with 'Not measured'")
            for path, needle in srcs:
                if len(norm(needle)) < MIN_NEEDLE_CHARS:
                    problems.append(f"{rel}:{i} needle is too short to prove anything ({needle!r}, need {MIN_NEEDLE_CHARS}+ characters)")
                try:
                    if not needle_in(root, path, needle):
                        problems.append(f"{rel}:{i} needle not found in {path}: {needle!r}")
                except AtlasBuildError as exc:
                    problems.append(f"{rel}:{i} {exc}")
                if path not in refs:
                    refs.append(path)
            ln = _SRC.sub(lambda m: f"[src: {m.group(1)}]", ln)
        body_lines.append(ln)
    if problems:
        raise AtlasBuildError("guide claims cannot be traced:\n" + "\n".join(problems))
    body = "\n".join(body_lines).strip()
    return AtlasEntry(
        id=meta["id"],
        kind="guide",
        title=meta["title"],
        summary=_SPACE.sub(" ", body)[:160],
        text=body,
        tags=["guide", "decision", *meta.get("tags", "").replace(",", " ").split()],
        roles=roles,
        source=rel,
        refs=refs,
        calls=[c.strip() for c in meta.get("calls", "").split(";") if c.strip()],
        verified=meta["verified"],
    )


def guide_entries(root: Path, sources: Sources) -> List[AtlasEntry]:
    gdir = resolve_in_root(root, sources.guides_dir)
    if not gdir.is_dir():
        raise AtlasBuildError(f"guides folder is missing: {sources.guides_dir}")
    base = Path(root).resolve()
    return [parse_guide(root, p.relative_to(base).as_posix()) for p in sorted(gdir.glob("*.md"))]


def all_entries(root: Path, sources: Sources) -> List[AtlasEntry]:
    entries = workflow_entries(root, sources)
    if sources.tools:
        entries += tool_entries(root)
    entries += route_entries(root, sources)
    entries += doc_entries(root, sources)
    entries += guide_entries(root, sources)
    ids = [e.id for e in entries]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise AtlasBuildError(f"duplicate entry ids: {sorted(dup)[:5]}")
    return entries
