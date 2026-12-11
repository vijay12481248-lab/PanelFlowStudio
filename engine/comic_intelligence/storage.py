"""CIE storage: page sidecars live beside the project, never inside the source."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CIE_DIR = "cie"


def cie_dir(workspace: Path | str) -> Path:
    return Path(workspace) / CIE_DIR


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_json(workspace: Path, relative: str, value: Any) -> None:
    target = Path(workspace) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2, ensure_ascii=False)
    try:
        from engine.security.paths import write_contained_bytes
        write_contained_bytes(workspace, relative, text.encode("utf-8"))
    except Exception:
        target.write_text(text, encoding="utf-8")


def read_page_record(workspace: Path | str, page_id: str) -> dict:
    return _read_json(cie_dir(workspace) / "pages" / f"{page_id}.json")


def write_page_record(workspace: Path | str, page_id: str, record: dict) -> None:
    _write_json(Path(workspace), str(Path(CIE_DIR) / "pages" / f"{page_id}.json"), record)


def read_annotations(workspace: Path | str, page_id: str) -> dict:
    return _read_json(cie_dir(workspace) / "annotations" / f"{page_id}.json")


def write_annotations(workspace: Path | str, page_id: str, record: dict) -> None:
    _write_json(Path(workspace), str(Path(CIE_DIR) / "annotations" / f"{page_id}.json"), record)


def list_page_records(workspace: Path | str) -> list[dict]:
    directory = cie_dir(workspace) / "pages"
    if not directory.is_dir():
        return []
    return [_read_json(path) for path in sorted(directory.glob("*.json"))]
