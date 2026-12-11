"""Game Studio project workspace management, path-jail safety, and toolkit bootstrapping."""
from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Column, Float, String, Text, select

from engine.database import session as db_session
from engine.database.models import Base

DEFAULT_TOOLKIT_DIR = Path(r"E:\GameDevelopment\godot-2d-toolkit")
_PROTECTED_PREFIXES = ("addons/", "licenses/", ".git/")
_COPY_IGNORE_DIRS = {".git", ".godot", "builds", "__pycache__", ".pytest_cache"}


class WorkspacePathError(ValueError):
    """Raised when an agent or caller attempts to access outside the jailed game workspace or protected dirs."""


class GameProjectRecord(Base):
    __tablename__ = "game_studio_projects"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = Column(String(200), nullable=False)
    slug = Column(String(128), unique=True, nullable=False, index=True)
    root_dir = Column(String(1024), nullable=False)
    genre = Column(String(64), default="platformer", nullable=False)
    theme = Column(String(256), default="", nullable=False)
    style_preset = Column(String(64), default="fantasy_handpainted", nullable=False)
    platforms_json = Column(JSON, default=lambda: ["windows", "web"], nullable=False)
    monetization = Column(String(64), default="premium_demo", nullable=False)
    toolkit_source = Column(String(1024), default=str(DEFAULT_TOOLKIT_DIR), nullable=False)
    seed_brief = Column(Text, default="", nullable=False)
    latest_work_order_id = Column(String(64), nullable=True)
    status = Column(String(32), default="initialized", nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)
    updated_at = Column(Float, default=time.time, nullable=False)


def ensure_game_project_tables(db_engine=None) -> None:
    target = db_engine or db_session.engine
    Base.metadata.create_all(bind=target, tables=[GameProjectRecord.__table__])


def slugify_title(title: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", (title or "game").lower()).strip("-")
    return clean[:80] or "game-project"


def resolve_game_path(project_root: Path | str, rel_path: str, *, for_write: bool = False) -> Path:
    """Resolve ``rel_path`` strictly inside ``project_root`` and forbid writing into protected dirs."""
    root = Path(project_root).resolve()
    raw = (rel_path or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise WorkspacePathError("path must be relative to the game project root")
    if ".." in raw.split("/"):
        raise WorkspacePathError("path traversal ('..') is not allowed")
    candidate = (root / raw).resolve()
    try:
        rel_norm = candidate.relative_to(root).as_posix()
    except ValueError as exc:
        raise WorkspacePathError("path escapes the game project workspace") from exc
    if for_write and any(rel_norm == p.rstrip("/") or rel_norm.startswith(p) for p in _PROTECTED_PREFIXES):
        raise WorkspacePathError(f"writing inside protected directory ({rel_norm}) is forbidden")
    return candidate


def list_workspace_files(
    project_root: Path | str,
    subdir: str = "",
    limit: int = 200,
    include_addons: bool = False,
) -> List[str]:
    root = Path(project_root).resolve()
    base = resolve_game_path(root, subdir, for_write=False) if subdir.strip() else root
    if not base.exists():
        return []
    out: List[str] = []
    candidates = []
    for p in base.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith((".git/", ".godot/")):
            continue
        if not include_addons and not subdir.strip().startswith("addons") and rel.startswith("addons/"):
            continue
        candidates.append((rel.count("/"), rel))
    for _, rel in sorted(candidates):
        out.append(rel)
        if len(out) >= limit:
            break
    return out


def read_workspace_file(project_root: Path | str, rel_path: str, max_chars: int = 12000) -> str:
    target = resolve_game_path(project_root, rel_path, for_write=False)
    if not target.is_file():
        raise FileNotFoundError(f"{rel_path} does not exist")
    text = target.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        return text[:max_chars] + f"\n...[truncated {len(text) - max_chars} chars]"
    return text


def write_workspace_file(project_root: Path | str, rel_path: str, content: str) -> Dict[str, Any]:
    target = resolve_game_path(project_root, rel_path, for_write=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"path": target.relative_to(Path(project_root).resolve()).as_posix(), "bytes": len(content.encode("utf-8"))}


def batch_write_workspace_files(project_root: Path | str, files: List[Dict[str, str]]) -> Dict[str, Any]:
    """Create folders and write up to 10 workspace files atomically in one call (saves LLM steps)."""
    root = Path(project_root).resolve()
    if not isinstance(files, list) or not files:
        raise ValueError("files must be a non-empty list")
    if len(files) > 10:
        raise ValueError("batch_write supports at most 10 files per call")
    targets: List[tuple[Path, str]] = []
    # Validate every path before writing any file so partial escapes never land on disk.
    for entry in files:
        if not isinstance(entry, dict) or "rel_path" not in entry or "content" not in entry:
            raise ValueError("each batch entry must include rel_path and content")
        targets.append((resolve_game_path(root, str(entry["rel_path"]), for_write=True), str(entry["content"])))
    written: List[Dict[str, Any]] = []
    for target, content in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append({"path": target.relative_to(root).as_posix(), "bytes": len(content.encode("utf-8"))})
    return {"count": len(written), "written": written}


def patch_workspace_file(project_root: Path | str, rel_path: str, target_text: str, replacement_text: str) -> Dict[str, Any]:
    target = resolve_game_path(project_root, rel_path, for_write=True)
    if not target.is_file():
        raise FileNotFoundError(f"{rel_path} does not exist")
    original = target.read_text(encoding="utf-8")
    count = original.count(target_text)
    if count == 0:
        raise ValueError(f"target snippet not found in {rel_path}")
    if count > 1:
        raise ValueError(f"target snippet matched {count} times in {rel_path}; provide more context")
    updated = original.replace(target_text, replacement_text, 1)
    target.write_text(updated, encoding="utf-8")
    return {"path": target.relative_to(Path(project_root).resolve()).as_posix(), "replaced": 1}


def mkdir_workspace(project_root: Path | str, rel_path: str) -> Dict[str, Any]:
    """Create a directory (and missing parents) strictly inside the workspace root."""
    root = Path(project_root).resolve()
    target = resolve_game_path(root, rel_path, for_write=True)
    if target.exists() and not target.is_dir():
        raise FileExistsError(f"{rel_path} exists and is a file")
    target.mkdir(parents=True, exist_ok=True)
    return {"path": target.relative_to(root).as_posix(), "created": True}


def move_workspace_path(project_root: Path | str, src_rel: str, dst_rel: str) -> Dict[str, Any]:
    """Safely move or rename a file or directory inside the workspace root."""
    root = Path(project_root).resolve()
    src = resolve_game_path(root, src_rel, for_write=True)
    dst = resolve_game_path(root, dst_rel, for_write=True)
    if not src.exists():
        raise FileNotFoundError(f"{src_rel} does not exist")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return {
        "from": src.relative_to(root).as_posix(),
        "to": dst.relative_to(root).as_posix(),
        "moved": True,
    }


def delete_workspace_path(project_root: Path | str, rel_path: str, *, recursive: bool = False) -> Dict[str, Any]:
    """Safely delete a file or directory inside the workspace root."""
    root = Path(project_root).resolve()
    target = resolve_game_path(root, rel_path, for_write=True)
    if target == root:
        raise WorkspacePathError("cannot delete workspace root")
    if not target.exists():
        return {"path": rel_path, "deleted": False, "note": "not found"}
    if target.is_dir():
        if recursive:
            shutil.rmtree(target)
        else:
            target.rmdir()
    else:
        target.unlink()
    return {"path": target.relative_to(root).as_posix(), "deleted": True}


_GREP_SKIP_DIRS = {".git", ".godot", "builds", "node_modules", "__pycache__", ".pytest_cache", ".venv"}


def grep_workspace(
    project_root: Path | str,
    pattern: str,
    *,
    subdir: str = "",
    glob_ext: str = "",
    max_matches: int = 80,
) -> Dict[str, Any]:
    """Search text files inside the workspace for a regex or literal pattern."""
    root = Path(project_root).resolve()
    base = resolve_game_path(root, subdir, for_write=False) if subdir.strip() else root
    if not base.exists():
        return {"count": 0, "matches": []}
    try:
        rx = re.compile(pattern, re.IGNORECASE)
    except re.error:
        rx = re.compile(re.escape(pattern), re.IGNORECASE)
    ext_filter = glob_ext.strip().lower().lstrip(".")
    matches: List[Dict[str, Any]] = []
    cap = max(1, min(int(max_matches), 200))
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in _GREP_SKIP_DIRS for part in rel.split("/")):
            continue
        if ext_filter and path.suffix.lower().lstrip(".") != ext_filter:
            continue
        if path.stat().st_size > 1024 * 1024:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for idx, line in enumerate(text.splitlines(), start=1):
            if rx.search(line):
                matches.append({"file": rel, "line": idx, "text": line.strip()[:240]})
                if len(matches) >= cap:
                    return {"count": len(matches), "truncated": True, "matches": matches}
    return {"count": len(matches), "truncated": False, "matches": matches}


_ALLOWED_SHELL_BINS = {
    "python",
    "python3",
    "pytest",
    "git",
    "godot",
    "godot_v4.7.2-stable_win64_console.exe",
    "godot_v4.7.2-stable_win64.exe",
    "npm",
    "npx",
    "node",
    "uv",
    "ruff",
    "ffmpeg",
    "ffprobe",
    "rg",
}


def run_workspace_command(
    project_root: Path | str,
    command: str,
    *,
    timeout_s: int = 60,
) -> Dict[str, Any]:
    """Run an allowlisted non-shell CLI command safely inside ``project_root``."""
    root = Path(project_root).resolve()
    raw = (command or "").strip()
    if not raw:
        raise ValueError("command must not be empty")
    for forbidden in ("&&", "||", ";", "|", ">", "<", "`", "$("):
        if forbidden in raw:
            raise WorkspacePathError(f"shell metacharacter {forbidden!r} is not allowed; pass a single executable command")
    argv = shlex.split(raw, posix=False)
    if not argv:
        raise ValueError("command parsed to empty argument list")
    exe_name = Path(argv[0].strip('"\'')).name.lower()
    if exe_name not in _ALLOWED_SHELL_BINS and not exe_name.rstrip(".exe") in _ALLOWED_SHELL_BINS:
        raise WorkspacePathError(
            f"executable {exe_name!r} is not allowlisted; allowed: {', '.join(sorted(_ALLOWED_SHELL_BINS))}"
        )
    argv = [a.strip('"\'') for a in argv]
    started = time.monotonic()
    done = subprocess.run(
        argv,
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        timeout=max(1, min(int(timeout_s), 180)),
    )
    return {
        "ok": done.returncode == 0,
        "returncode": done.returncode,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "stdout": (done.stdout or "")[-5000:],
        "stderr": (done.stderr or "")[-3000:],
    }


def git_checkpoint(project_root: Path | str, message: str) -> Dict[str, Any]:
    root = Path(project_root).resolve()
    if not (root / ".git").exists():
        subprocess.run(["git", "init"], cwd=str(root), capture_output=True, text=True, check=False)
    subprocess.run(["git", "add", "-A"], cwd=str(root), capture_output=True, text=True, check=False)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=str(root), capture_output=True, text=True, check=False)
    if not status.stdout.strip():
        return {"committed": False, "note": "working tree clean"}
    res = subprocess.run(
        ["git", "commit", "-m", message[:200]],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=False,
    )
    return {"committed": res.returncode == 0, "returncode": res.returncode, "output": (res.stdout or res.stderr)[:500]}


def _patch_project_godot_name(project_dir: Path, title: str) -> None:
    pg = project_dir / "project.godot"
    if not pg.is_file():
        return
    text = pg.read_text(encoding="utf-8", errors="replace")
    safe_title = title.replace('"', "'").strip() or "PanelFlow 2D Game"
    if re.search(r'^config/name=".*"', text, flags=re.MULTILINE):
        text = re.sub(r'^config/name=".*"', f'config/name="{safe_title}"', text, count=1, flags=re.MULTILINE)
    else:
        text += f'\nconfig/name="{safe_title}"\n'
    pg.write_text(text, encoding="utf-8")


def bootstrap_game_project(
    *,
    title: str,
    target_dir: Path | str,
    genre: str = "platformer",
    theme: str = "",
    style_preset: str = "fantasy_handpainted",
    platforms: Optional[List[str]] = None,
    monetization: str = "premium_demo",
    seed_brief: str = "",
    template_dir: Optional[Path | str] = None,
    init_git: bool = True,
) -> Dict[str, Any]:
    """Copy the verified Godot 2D toolkit template into ``target_dir`` (if empty) and register in DB."""
    dest = Path(target_dir).resolve()
    src = Path(template_dir) if template_dir else DEFAULT_TOOLKIT_DIR
    copied = False
    if not (dest / "project.godot").exists():
        if src.exists():
            def _ignore(_dir: str, names: List[str]) -> set[str]:
                return {n for n in names if n in _COPY_IGNORE_DIRS}

            shutil.copytree(src, dest, dirs_exist_ok=True, ignore=_ignore)
            _patch_project_godot_name(dest, title)
            copied = True
        else:
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "project.godot").write_text(f'config_version=5\n\n[application]\nconfig/name="{title}"\n', encoding="utf-8")

    (dest / ".panelflow" / "screenshots").mkdir(parents=True, exist_ok=True)
    if init_git and not (dest / ".git").exists():
        git_checkpoint(dest, f"chore: bootstrap {title} from godot-2d-toolkit")

    with db_session.SessionLocal() as db:
        ensure_game_project_tables(db.get_bind())
        base_slug = slugify_title(title)
        slug = base_slug
        suffix = 2
        while db.execute(select(GameProjectRecord).where(GameProjectRecord.slug == slug)).scalar_one_or_none():
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        rec = GameProjectRecord(
            id=str(uuid.uuid4()),
            title=title.strip() or "Untitled 2D Game",
            slug=slug,
            root_dir=str(dest),
            genre=genre or "platformer",
            theme=theme or "",
            style_preset=style_preset or "fantasy_handpainted",
            platforms_json=list(platforms or ["windows", "web"]),
            monetization=monetization or "premium_demo",
            toolkit_source=str(src) if src.exists() else "",
            seed_brief=seed_brief or "",
            status="bootstrapped" if copied else "linked",
            created_at=time.time(),
            updated_at=time.time(),
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return project_to_dict(rec)


def project_to_dict(rec: GameProjectRecord) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "title": rec.title,
        "slug": rec.slug,
        "root_dir": rec.root_dir,
        "genre": rec.genre,
        "theme": rec.theme,
        "style_preset": rec.style_preset,
        "platforms": rec.platforms_json or [],
        "monetization": rec.monetization,
        "toolkit_source": rec.toolkit_source,
        "seed_brief": rec.seed_brief,
        "latest_work_order_id": rec.latest_work_order_id,
        "status": rec.status,
        "created_at": rec.created_at,
        "updated_at": rec.updated_at,
    }


def list_game_projects(limit: int = 50) -> List[Dict[str, Any]]:
    with db_session.SessionLocal() as db:
        ensure_game_project_tables(db.get_bind())
        rows = db.execute(
            select(GameProjectRecord).order_by(GameProjectRecord.updated_at.desc()).limit(max(1, min(limit, 200)))
        ).scalars().all()
        return [project_to_dict(r) for r in rows]


def get_game_project(project_id_or_slug: str) -> Optional[Dict[str, Any]]:
    with db_session.SessionLocal() as db:
        ensure_game_project_tables(db.get_bind())
        rec = db.execute(
            select(GameProjectRecord).where(
                (GameProjectRecord.id == project_id_or_slug) | (GameProjectRecord.slug == project_id_or_slug)
            )
        ).scalar_one_or_none()
        return project_to_dict(rec) if rec else None
