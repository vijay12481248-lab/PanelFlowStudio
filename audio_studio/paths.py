"""Repo-relative path handling: tools accept repo-relative or absolute paths, return repo-relative."""
from __future__ import annotations

from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent
REPO_ROOT = STUDIO_ROOT.parent
WORKSPACE = STUDIO_ROOT / "workspace"
RAW_DIR = WORKSPACE / "raw"
STEMS_DIR = WORKSPACE / "stems"
MASTERED_DIR = WORKSPACE / "mastered"
MANIFEST_PATH = WORKSPACE / "audio_manifest.json"
CONFIG_DIR = STUDIO_ROOT / "config"
SCHEMA_DIR = STUDIO_ROOT / "schemas"


def ensure_workspace() -> None:
    for d in (RAW_DIR, STEMS_DIR, MASTERED_DIR):
        d.mkdir(parents=True, exist_ok=True)
    if not MANIFEST_PATH.exists():
        MANIFEST_PATH.write_text('{"schema_version":"1.0.0","project":"PanelFlow Studio","assets":[]}\n', encoding="utf-8")


def resolve(path: str | Path) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = REPO_ROOT / p
    return p.resolve()


def rel(path: str | Path) -> str:
    p = resolve(path)
    try:
        return p.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(p)
