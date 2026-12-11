"""Native OS File/Folder Dialog Pickers & Direct Local Directory Browser for PanelFlow AI Studio.

Allows users to browse their real local drives (C:, D:, E:, etc.), create project folders,
and attach local audio, image, video, script, or project directories directly via native
Windows Explorer dialogs (isolated `-STA` PowerShell Form) or built-in directory listing.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import string
import subprocess
from typing import Any, Callable, Dict, List, Optional


_AUDIO_EXTS = {".ogg", ".wav", ".mp3", ".flac", ".m4a", ".aac"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}

_FILE_FILTERS: Dict[str, str] = {
    "all": (
        "All Supported Media & Project Files|"
        "*.png;*.jpg;*.jpeg;*.webp;*.ogg;*.wav;*.mp3;*.flac;*.mp4;*.mov;*.webm;"
        "*.gd;*.tscn;*.tres;*.gdshader;*.json;*.md;*.txt;*.csv;*.py;*.ts;*.js;*.godot|"
        "Audio Files (*.ogg;*.wav;*.mp3;*.flac)|*.ogg;*.wav;*.mp3;*.flac;*.m4a|"
        "Images (*.png;*.jpg;*.webp)|*.png;*.jpg;*.jpeg;*.webp;*.svg|"
        "Videos (*.mp4;*.mov;*.webm)|*.mp4;*.mov;*.webm;*.mkv|"
        "All Files (*.*)|*.*"
    ),
    "audio": "Audio Files (*.ogg;*.wav;*.mp3;*.flac;*.m4a)|*.ogg;*.wav;*.mp3;*.flac;*.m4a;*.aac|All Files (*.*)|*.*",
    "image": "Images (*.png;*.jpg;*.jpeg;*.webp;*.svg)|*.png;*.jpg;*.jpeg;*.webp;*.gif;*.svg|All Files (*.*)|*.*",
    "video": "Videos (*.mp4;*.mov;*.webm;*.mkv)|*.mp4;*.mov;*.webm;*.mkv;*.avi|All Files (*.*)|*.*",
    "project": "Project & Code Files (*.godot;*.gd;*.tscn;*.json;*.md;*.py;*.ts)|*.godot;*.gd;*.tscn;*.tres;*.json;*.md;*.py;*.ts;*.js|All Files (*.*)|*.*",
}

_FOLDER_DIALOG_PS = r"""
param([string]$InitialDir, [string]$Description)
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.StartPosition = 'Manual'
$owner.Location = New-Object System.Drawing.Point(-32000, -32000)
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.ShowInTaskbar = $false
$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = if ($Description) { $Description } else { 'Select project or workspace folder' }
$dlg.ShowNewFolderButton = $true
if ($InitialDir -and (Test-Path -LiteralPath $InitialDir)) {
    $dlg.SelectedPath = $InitialDir
}
$owner.Show() | Out-Null
$owner.Activate() | Out-Null
$res = $dlg.ShowDialog($owner)
$owner.Close()
$owner.Dispose()
if ($res -eq [System.Windows.Forms.DialogResult]::OK -and $dlg.SelectedPath) {
    [pscustomobject]@{ cancelled = $false; path = [string]$dlg.SelectedPath } | ConvertTo-Json -Compress
} else {
    [pscustomobject]@{ cancelled = $true; path = '' } | ConvertTo-Json -Compress
}
"""

_FILES_DIALOG_PS = r"""
param([string]$InitialDir, [string]$Filter, [string]$MultiselectFlag, [string]$Title)
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.StartPosition = 'Manual'
$owner.Location = New-Object System.Drawing.Point(-32000, -32000)
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.ShowInTaskbar = $false
$dlg = New-Object System.Windows.Forms.OpenFileDialog
$dlg.Title = if ($Title) { $Title } else { 'Select Files for AI Studio Context' }
$dlg.Filter = $Filter
$dlg.Multiselect = ($MultiselectFlag -eq '1')
if ($InitialDir -and (Test-Path -LiteralPath $InitialDir)) {
    $dlg.InitialDirectory = $InitialDir
}
$owner.Show() | Out-Null
$owner.Activate() | Out-Null
$res = $dlg.ShowDialog($owner)
$owner.Close()
$owner.Dispose()
if ($res -eq [System.Windows.Forms.DialogResult]::OK -and $dlg.FileNames.Count -gt 0) {
    [pscustomobject]@{ cancelled = $false; paths = @($dlg.FileNames) } | ConvertTo-Json -Compress -Depth 3
} else {
    [pscustomobject]@{ cancelled = $true; paths = @() } | ConvertTo-Json -Compress -Depth 3
}
"""


def classify_file_kind(path: Path | str) -> str:
    ext = Path(path).suffix.lower()
    if ext in _AUDIO_EXTS:
        return "audio"
    if ext in _IMAGE_EXTS:
        return "image"
    if ext in _VIDEO_EXTS:
        return "video"
    return "file"


def _file_info(p: Path) -> Dict[str, Any]:
    try:
        st = p.stat()
        size = int(st.st_size)
    except OSError:
        size = 0
    return {
        "path": str(p),
        "name": p.name,
        "ext": p.suffix.lower(),
        "kind": classify_file_kind(p),
        "size_bytes": size,
    }


def pick_local_folder(
    *,
    initial_dir: str = "",
    title: str = "Select Existing or New Project Folder",
    dialog_runner: Optional[Callable[[List[str]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Open native Windows Explorer FolderBrowserDialog in an isolated -STA process."""
    init = (initial_dir or "").strip()
    if dialog_runner is not None:
        raw = dialog_runner(["folder", init, title])
        return {"cancelled": bool(raw.get("cancelled", False)), "path": str(raw.get("path") or "")}

    cmd = ["powershell", "-NoProfile", "-STA", "-Command", _FOLDER_DIALOG_PS, init, title]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", shell=False, timeout=180)
    out = (done.stdout or "").strip()
    if not out:
        return {"cancelled": True, "path": "", "error": (done.stderr or "dialog closed").strip()[:300]}
    parsed = json.loads(out.splitlines()[-1])
    return {"cancelled": bool(parsed.get("cancelled", True)), "path": str(parsed.get("path") or "")}


def pick_local_files(
    *,
    initial_dir: str = "",
    filter_kind: str = "all",
    multiselect: bool = True,
    title: str = "Select Audio, Images, Video, or Project Files",
    dialog_runner: Optional[Callable[[List[str]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Open native Windows Explorer OpenFileDialog and return full local file paths + metadata."""
    init = (initial_dir or "").strip()
    flt = _FILE_FILTERS.get((filter_kind or "all").lower(), _FILE_FILTERS["all"])
    if dialog_runner is not None:
        raw = dialog_runner(["files", init, filter_kind])
        paths = [Path(p) for p in (raw.get("paths") or []) if p]
        return {"cancelled": bool(raw.get("cancelled", False)), "files": [_file_info(p) for p in paths]}

    cmd = [
        "powershell",
        "-NoProfile",
        "-STA",
        "-Command",
        _FILES_DIALOG_PS,
        init,
        flt,
        "1" if multiselect else "0",
        title,
    ]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", shell=False, timeout=180)
    out = (done.stdout or "").strip()
    if not out:
        return {"cancelled": True, "files": [], "error": (done.stderr or "dialog closed").strip()[:300]}
    parsed = json.loads(out.splitlines()[-1])
    raw_paths = parsed.get("paths") or []
    if isinstance(raw_paths, str):
        raw_paths = [raw_paths]
    files = [_file_info(Path(p)) for p in raw_paths if p]
    return {"cancelled": bool(parsed.get("cancelled", True)), "files": files}


def _list_windows_drives() -> List[Dict[str, Any]]:
    drives: List[Dict[str, Any]] = []
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:\\")
        if root.exists():
            drives.append({"name": f"{letter}:\\", "path": f"{letter}:\\", "is_dir": True, "is_drive": True})
    return drives


def browse_local_directory(path: str = "", *, include_files: bool = True, limit: int = 200) -> Dict[str, Any]:
    """Browse local drives and folders safely inside PanelFlow UI."""
    raw = (path or "").strip()
    if not raw:
        drives = _list_windows_drives() if os.name == "nt" else [{"name": "/", "path": "/", "is_dir": True, "is_drive": True}]
        home = str(Path.home())
        return {"path": "", "parent": "", "home": home, "entries": drives, "has_project_godot": False}

    target = Path(raw).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        raise FileNotFoundError(f"directory does not exist: {raw}")

    parent = str(target.parent) if target.parent != target else ""
    dirs: List[Dict[str, Any]] = []
    files: List[Dict[str, Any]] = []
    try:
        items = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except PermissionError as exc:
        raise PermissionError(f"permission denied: {target}") from exc

    for item in items:
        if item.name.startswith(".") and item.name not in (".panelflow", ".gitignore"):
            continue
        if item.is_dir():
            is_godot = (item / "project.godot").is_file()
            dirs.append({"name": item.name, "path": str(item), "is_dir": True, "is_godot_project": is_godot})
        elif include_files:
            files.append({**_file_info(item), "is_dir": False})
        if len(dirs) + len(files) >= limit:
            break

    return {
        "path": str(target),
        "parent": parent,
        "home": str(Path.home()),
        "has_project_godot": (target / "project.godot").is_file(),
        "entries": dirs + files,
    }


def create_local_directory(parent_path: str, folder_name: str) -> Dict[str, Any]:
    """Create a new folder cleanly under ``parent_path``."""
    parent = Path((parent_path or "").strip()).expanduser().resolve()
    if not parent.is_dir():
        raise FileNotFoundError(f"parent folder does not exist: {parent_path}")
    clean_name = (folder_name or "").strip()
    if not clean_name or any(ch in clean_name for ch in ('/', '\\', ':', '*', '?', '"', '<', '>', '|')) or clean_name in (".", ".."):
        raise ValueError("invalid folder name")
    new_dir = (parent / clean_name).resolve()
    new_dir.mkdir(parents=True, exist_ok=True)
    return {"created": True, "path": str(new_dir), "name": clean_name}
