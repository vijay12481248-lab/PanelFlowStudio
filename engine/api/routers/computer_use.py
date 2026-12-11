"""FastAPI router for PanelFlow Computer-Use, UIA Inspection, SoM Snapshots, and Direct App Control."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from engine.computer_use.desktop import (
    capture_som_snapshot,
    execute_desktop_action,
    get_computer_use_stats,
    inspect_window_ui,
    list_windows,
)
from engine.computer_use.fs_picker import (
    browse_local_directory,
    create_local_directory,
    pick_local_files,
    pick_local_folder,
)
from engine.computer_use.oss_catalog import list_oss_computer_use_projects
from engine.computer_use.panelflow_bridge import execute_panelflow_control

router = APIRouter(prefix="/api/computer-use", tags=["computer-use"])


class InspectUiBody(BaseModel):
    window_title: str = ""
    hwnd: Optional[int] = None
    include_ocr: bool = False
    max_elements: int = Field(default=60, ge=1, le=120)


class SomCaptureBody(BaseModel):
    window_title: str = ""
    hwnd: Optional[int] = None
    max_dim: int = Field(default=1024, ge=384, le=1440)
    skip_if_unchanged: bool = True


class DesktopActionBody(BaseModel):
    action: str
    ref: str = ""
    window_title: str = ""
    hwnd: Optional[int] = None
    x: Optional[int] = None
    y: Optional[int] = None
    text: str = ""
    keys: List[str] = Field(default_factory=list)
    delta: int = -240


class PanelFlowControlBody(BaseModel):
    action: str
    params: Dict[str, Any] = Field(default_factory=dict)


class PickFolderBody(BaseModel):
    initial_dir: str = ""
    title: str = "Select Existing or New Project Folder"


class PickFilesBody(BaseModel):
    initial_dir: str = ""
    filter_kind: str = "all"
    multiselect: bool = True
    title: str = "Select Audio, Images, Video, or Project Files"


class MkdirBody(BaseModel):
    parent_path: str = Field(..., min_length=1)
    folder_name: str = Field(..., min_length=1, max_length=120)


@router.get("/windows")
def api_cu_list_windows(filter_text: str = Query(default=""), limit: int = Query(default=40, ge=1, le=100)) -> dict:
    wins = list_windows(filter_text=filter_text, limit=limit)
    return {"count": len(wins), "windows": wins}


@router.post("/inspect")
def api_cu_inspect_ui(body: InspectUiBody) -> dict:
    return inspect_window_ui(
        window_title=body.window_title,
        hwnd=body.hwnd,
        include_ocr=body.include_ocr,
        max_elements=body.max_elements,
    )


@router.post("/som-capture")
def api_cu_som_capture(body: SomCaptureBody) -> dict:
    return capture_som_snapshot(
        window_title=body.window_title,
        hwnd=body.hwnd,
        max_dim=body.max_dim,
        skip_if_unchanged=body.skip_if_unchanged,
    )


@router.post("/act")
def api_cu_act(body: DesktopActionBody) -> dict:
    try:
        return execute_desktop_action(
            action=body.action,
            ref=body.ref,
            window_title=body.window_title,
            hwnd=body.hwnd,
            x=body.x,
            y=body.y,
            text=body.text,
            keys=body.keys,
            delta=body.delta,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/panelflow-control")
def api_panelflow_control(body: PanelFlowControlBody) -> dict:
    try:
        return execute_panelflow_control(body.action, body.params)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/oss-catalog")
def api_cu_oss_catalog() -> dict:
    items = list_oss_computer_use_projects()
    return {"count": len(items), "projects": items}


@router.get("/stats")
def api_cu_stats() -> dict:
    return get_computer_use_stats()


@router.post("/fs/pick-folder")
async def api_fs_pick_folder(body: PickFolderBody) -> dict:
    return await run_in_threadpool(pick_local_folder, initial_dir=body.initial_dir, title=body.title)


@router.post("/fs/pick-files")
async def api_fs_pick_files(body: PickFilesBody) -> dict:
    return await run_in_threadpool(
        pick_local_files,
        initial_dir=body.initial_dir,
        filter_kind=body.filter_kind,
        multiselect=body.multiselect,
        title=body.title,
    )


@router.get("/fs/browse")
def api_fs_browse(path: str = Query(default=""), include_files: bool = Query(default=True)) -> dict:
    try:
        return browse_local_directory(path, include_files=include_files)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None


@router.post("/fs/mkdir")
def api_fs_mkdir(body: MkdirBody) -> dict:
    try:
        return create_local_directory(body.parent_path, body.folder_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
