"""Comic Intelligence Engine API.

Page-level detection/QA/extraction and timeline-ready approved assets. All heavy
work runs through the existing JobManager (see ``project_service``) and every
panel stays an ordinary ``PanelRecord`` so the rest of PanelFlow is untouched.
"""
from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from engine.database.models import PageRecord, PanelRecord, ProjectRecord, utc_now
from engine.database.session import get_db
from engine.projects.service import project_service
from engine.security.paths import project_path, read_contained_bytes, resolve_contained_path

logger = logging.getLogger("panelflow.api.comic_intelligence")
router = APIRouter(prefix="/api/comic-intelligence/{project_id}", tags=["comic-intelligence"])

CROP_MODES = ("rect", "polygon", "canvas")


class DetectPageRequest(BaseModel):
    detector: str = Field(default="auto", pattern="^(auto|classical|rtdetr)$")
    reading_mode: str = Field(default="vertical", pattern="^(vertical|ltr|rtl)$")
    replace: bool = True


class ExtractRequest(BaseModel):
    panel_ids: list[str] | None = None
    padding: int = Field(default=0, ge=-16, le=64)
    include_canvas: bool = False
    canvas_width: int = Field(default=1920, ge=64, le=7680)
    canvas_height: int = Field(default=1080, ge=64, le=7680)


class ApprovalRequest(BaseModel):
    state: str = Field(default="APPROVED", pattern="^(APPROVED|REJECTED|NEEDS_REVIEW|DETECTED)$")


class RegionRequest(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    detector: str = Field(default="classical", pattern="^(auto|classical|rtdetr)$")
    create: bool = False


def _project(db: Session, project_id: str) -> ProjectRecord:
    project = db.get(ProjectRecord, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _page(db: Session, project_id: str, page_id: str) -> PageRecord:
    page = db.query(PageRecord).filter(PageRecord.id == page_id, PageRecord.project_id == project_id).first()
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return page


def _page_image_path(project: ProjectRecord, page: PageRecord) -> Path:
    workspace = Path(project.workspace_path)
    path = project_path(workspace, "normalized", f"page_{page.sequence:04d}.jpg")
    if not path.is_file():
        path = project_path(workspace, "source", page.filename)
    return path


def _panel_brief(panel: PanelRecord, qa_by_id: dict) -> dict:
    qa = qa_by_id.get(panel.id)
    return {
        "id": panel.id, "page_id": panel.page_id, "sequence": panel.sequence,
        "page_sequence": panel.page_sequence,
        "bbox": [panel.x, panel.y, panel.width, panel.height],
        "polygon": json.loads(panel.polygon_json) if panel.polygon_json else None,
        "crop_mode": "polygon" if panel.polygon_json else "rect",
        "crop_filename": panel.crop_filename,
        "panel_type": panel.panel_type, "status": panel.status,
        "detection_method": panel.detection_method, "confidence": panel.confidence,
        "manually_modified": panel.manually_modified,
        "qa": qa,
        "image_url": f"/api/projects/{panel.project_id}/panels/{panel.id}/file",
    }


@router.get("/health")
def health(project_id: str, db: Session = Depends(get_db)):
    _project(db, project_id)
    from engine.comic_intelligence.detection import available_adapters, load_default_adapters
    from engine.comic_intelligence.pipeline import ENGINE_VERSION
    from engine.comic_intelligence.types import CieSettings
    load_default_adapters()
    detectors = []
    for adapter in available_adapters():
        entry = {"name": adapter.name, "version": adapter.version, "available": True}
        path = getattr(adapter, "model_path", None)
        if callable(path):
            try:
                entry["model_path"] = str(path())
            except Exception:
                entry["model_path"] = None
        detectors.append(entry)
    return {"engine": ENGINE_VERSION, "detectors": detectors,
            "settings": CieSettings.from_env().as_dict() if hasattr(CieSettings, "as_dict") else
            {k: getattr(CieSettings.from_env(), k) for k in CieSettings.__dataclass_fields__}}


@router.post("/pages/{page_id}/detect", status_code=status.HTTP_202_ACCEPTED)
def detect_page(project_id: str, page_id: str, req: DetectPageRequest | None = None,
                db: Session = Depends(get_db)):
    _project(db, project_id)
    page = _page(db, project_id, page_id)
    req = req or DetectPageRequest()
    try:
        job_id = project_service.detect_panels_project(
            db, project_id, reading_direction=req.reading_mode, profile="AUTO",
            page_ids=[page.id], engine="cie", cie_detector=req.detector, replace=req.replace,
        )
        return {"job_id": job_id, "page_id": page.id, "engine": "cie", "detector": req.detector}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/pages/{page_id}")
def page_analysis(project_id: str, page_id: str, db: Session = Depends(get_db)):
    project = _project(db, project_id)
    page = _page(db, project_id, page_id)
    from engine.comic_intelligence import storage
    record = storage.read_page_record(project.workspace_path, page.id)
    panels = db.query(PanelRecord).filter(PanelRecord.page_id == page.id).order_by(PanelRecord.sequence).all()
    qa_by_id = {row["panel_id"]: row for row in (record.get("qa", {}) or {}).get("panels", [])}
    return {
        "page": {"id": page.id, "sequence": page.sequence, "width": page.width, "height": page.height,
                 "filename": page.filename},
        "engine": record.get("engine_version"),
        "detector": record.get("detector"),
        "order": record.get("order", [p.id for p in panels]),
        "qa": record.get("qa"),
        "warnings": record.get("warnings", []),
        "panels": [_panel_brief(panel, qa_by_id) for panel in panels],
        "annotations": len(record.get("panel_ids", [])),
    }


@router.get("/pages/{page_id}/qa")
def page_qa(project_id: str, page_id: str, db: Session = Depends(get_db)):
    project = _project(db, project_id)
    page = _page(db, project_id, page_id)
    from engine.comic_intelligence import storage
    record = storage.read_page_record(project.workspace_path, page.id)
    return record.get("qa") or {"page_id": page.id, "state": "UNKNOWN", "panels": [],
                                "notes": ["This page has not been analysed by the Comic Intelligence Engine yet."]}


@router.post("/pages/{page_id}/validate")
def validate(project_id: str, page_id: str, detector: str = Query(default="classical"),
             db: Session = Depends(get_db)):
    project = _project(db, project_id)
    page = _page(db, project_id, page_id)
    from engine.comic_intelligence.pipeline import analyze_page
    from engine.comic_intelligence import storage
    try:
        analysis = analyze_page(_page_image_path(project, page), page.id, root=project.workspace_path,
                                detector=detector)
    except Exception as error:
        raise HTTPException(status_code=400, detail=f"Validation failed: {error}")
    record = storage.read_page_record(project.workspace_path, page.id)
    record["qa"] = analysis.qa.as_dict()
    record["validated_at"] = utc_now().isoformat()
    storage.write_page_record(project.workspace_path, page.id, record)
    return analysis.qa.as_dict()


@router.post("/pages/{page_id}/extract")
def extract(project_id: str, page_id: str, req: ExtractRequest | None = None,
            db: Session = Depends(get_db)):
    project = _project(db, project_id)
    page = _page(db, project_id, page_id)
    req = req or ExtractRequest()
    from engine.comic_intelligence import storage
    from engine.comic_intelligence.extraction import verify_pixel_mapping
    from engine.comic_intelligence.ingest import load_page
    from engine.comic_intelligence.pipeline import extract_candidate
    from engine.comic_intelligence.types import CropMode, PanelCandidate

    panels = db.query(PanelRecord).filter(PanelRecord.page_id == page.id).order_by(PanelRecord.sequence).all()
    if req.panel_ids:
        wanted = set(req.panel_ids)
        panels = [panel for panel in panels if panel.id in wanted]
    if not panels:
        raise HTTPException(status_code=400, detail="No panels to extract on this page")
    try:
        page_image = load_page(_page_image_path(project, page), root=project.workspace_path)
    except Exception as error:
        raise HTTPException(status_code=400, detail=f"Page image cannot be read: {error}")

    record = storage.read_page_record(project.workspace_path, page.id)
    extraction_boxes = record.get("extraction_boxes") or {}
    extracts = record.get("extracts") or {}
    results = []
    for panel in panels:
        polygon = [(int(px), int(py)) for px, py in json.loads(panel.polygon_json)] if panel.polygon_json else None
        box = extraction_boxes.get(panel.id) or (panel.x, panel.y, panel.width, panel.height)
        candidate = PanelCandidate(id=panel.id, box=tuple(int(v) for v in box),
                                   polygon=polygon)
        modes = [CropMode.RECT]
        if polygon:
            modes.append(CropMode.POLYGON)
        if req.include_canvas:
            modes.append(CropMode.CANVAS)
        per_panel = {}
        for mode in modes:
            relative = Path("cie") / "extracts" / page.id / f"{panel.id}.{mode.value}.png"
            target = project.workspace_path / relative
            try:
                image, result = extract_candidate(
                    page_image, candidate, target, mode=mode, padding=req.padding,
                    canvas=(req.canvas_width, req.canvas_height),
                )
            except Exception as error:
                logger.warning("extraction failed for %s %s: %s", panel.id, mode, error)
                per_panel[mode.value] = {"error": str(error)}
                continue
            proof = verify_pixel_mapping(page_image, image, result.approved_box, polygon)
            per_panel[mode.value] = {
                **result.as_dict(), "relative_path": str(relative).replace("\\", "/"),
                "pixel_mapping": proof,
                "url": f"/api/comic-intelligence/{project_id}/pages/{page.id}/extracts/{panel.id}/{mode.value}",
            }
        extracts[panel.id] = per_panel
        results.append({"panel_id": panel.id, "extracts": per_panel})
    record["extracts"] = extracts
    record["extracted_at"] = utc_now().isoformat()
    storage.write_page_record(project.workspace_path, page.id, record)
    return {"page_id": page.id, "panels": results}


@router.get("/pages/{page_id}/extracts/{panel_id}/{mode}")
def extract_file(project_id: str, page_id: str, panel_id: str, mode: str,
                 db: Session = Depends(get_db)):
    project = _project(db, project_id)
    _page(db, project_id, page_id)
    if mode not in CROP_MODES:
        raise HTTPException(status_code=404, detail="Unknown crop mode")
    relative = Path("cie") / "extracts" / page_id / f"{panel_id}.{mode}.png"
    try:
        path = resolve_contained_path(project.workspace_path, relative, must_be_file=True)
    except (FileNotFoundError, ValueError, OSError):
        raise HTTPException(status_code=404, detail="Extract not found; run extraction first")
    return FileResponse(path, media_type="image/png")


@router.post("/panels/{panel_id}/approval")
def approve(project_id: str, panel_id: str, req: ApprovalRequest,
            db: Session = Depends(get_db)):
    project = _project(db, project_id)
    panel = db.query(PanelRecord).filter(PanelRecord.id == panel_id, PanelRecord.project_id == project_id).first()
    if panel is None:
        raise HTTPException(status_code=404, detail="Panel not found")
    panel.status = req.state
    panel.updated_at = utc_now()
    from engine.comic_intelligence.annotations import log_event
    log_event(project.workspace_path, panel.page_id,
              "approve" if req.state == "APPROVED" else "reject" if req.state == "REJECTED" else "update_boundary",
              panel_id=panel.id, after={"status": req.state}, verified=req.state == "APPROVED")
    db.add(panel)
    db.commit()
    return {"panel_id": panel.id, "status": panel.status}


@router.get("/pages/{page_id}/annotations")
def annotations(project_id: str, page_id: str, db: Session = Depends(get_db)):
    project = _project(db, project_id)
    _page(db, project_id, page_id)
    from engine.comic_intelligence.annotations import corrections_for
    return {"page_id": page_id, "events": corrections_for(project.workspace_path, page_id)}


@router.post("/annotations/export")
def export_annotations(project_id: str, db: Session = Depends(get_db)):
    project = _project(db, project_id)
    from engine.comic_intelligence import storage
    from engine.comic_intelligence.annotations import export_training_records
    from engine.comic_intelligence.types import PageAnalysis, PageQAReport, PanelCandidate, PanelKind, ReviewState

    approved = []
    pages = db.query(PageRecord).filter(PageRecord.project_id == project_id).order_by(PageRecord.sequence).all()
    for page in pages:
        record = storage.read_page_record(project.workspace_path, page.id)
        if not record.get("qa"):
            continue
        qa = record["qa"]
        if qa.get("state") == "FAILED":
            continue
        panel_rows = db.query(PanelRecord).filter(PanelRecord.page_id == page.id).order_by(PanelRecord.sequence).all()
        panels = []
        for row in panel_rows:
            panels.append(PanelCandidate(
                id=row.id, box=(row.x, row.y, row.width, row.height),
                polygon=[(int(px), int(py)) for px, py in json.loads(row.polygon_json)] if row.polygon_json else None,
                detection_confidence=row.confidence, panel_kind=PanelKind(row.panel_type)
                if row.panel_type in {kind.value for kind in PanelKind} else PanelKind.STANDARD,
            ))
        analysis = PageAnalysis(
            page_id=page.id, page_path=str(_page_image_path(project, page)),
            width=page.width, height=page.height, panels=panels, bubbles=[],
            order=record.get("order", []), order_confidence=qa.get("metrics", {}).get("order_confidence", 0.0),
            qa=PageQAReport(page_id=page.id, state=ReviewState(qa.get("state", "REVIEW")), metrics=qa.get("metrics", {})),
            detector=record.get("detector", "unknown"),
        )
        approved.extend(export_training_records(project.workspace_path, page.id, analysis))
    return {"project_id": project_id, "records": approved, "count": len(approved)}


@router.post("/pages/{page_id}/detect-region")
def detect_region(project_id: str, page_id: str, req: RegionRequest,
                  db: Session = Depends(get_db)):
    project = _project(db, project_id)
    page = _page(db, project_id, page_id)
    if req.x + req.width > page.width or req.y + req.height > page.height:
        raise HTTPException(status_code=400, detail="Region must stay inside the page")
    from engine.comic_intelligence.ingest import load_page, open_original
    from engine.comic_intelligence.pipeline import analyze_rgb
    from engine.comic_intelligence.types import CieSettings
    import numpy as np

    page_image = load_page(_page_image_path(project, page), root=project.workspace_path)
    with open_original(page_image) as image:
        region = image.crop((req.x, req.y, req.x + req.width, req.y + req.height)).convert("RGB")
        rgb = np.asarray(region, dtype=np.uint8)
    analysis = analyze_rgb(rgb, f"{page.id}:region", settings=CieSettings.from_env(),
                           reading_mode="ltr", detector=req.detector)
    candidates = []
    for panel in analysis.panels:
        x, y, w, h = panel.box
        candidates.append({"box": [x + req.x, y + req.y, w, h],
                           "polygon": [[px + req.x, py + req.y] for px, py in panel.polygon] if panel.polygon else None,
                           "confidence": panel.detection_confidence,
                           "panel_type": panel.panel_kind.value})
    if not req.create:
        return {"page_id": page.id, "region": [req.x, req.y, req.width, req.height], "candidates": candidates}

    from engine.comic_intelligence.pipeline import extract_candidate
    from engine.comic_intelligence.types import PanelCandidate
    from engine.comic_intelligence import storage
    next_sequence = (db.query(PanelRecord).filter(PanelRecord.project_id == project_id)
                     .order_by(PanelRecord.sequence.desc()).first())
    sequence = (next_sequence.sequence + 1) if next_sequence else 1
    created = []
    panels_dir = Path(project.workspace_path) / "panels"
    panels_dir.mkdir(parents=True, exist_ok=True)
    for candidate in candidates:
        panel_id = str(uuid.uuid4())
        crop_filename = f"cie_{panel_id}.png"
        x, y, w, h = candidate["box"]
        candidate_obj = PanelCandidate(id=panel_id, box=(x, y, w, h),
                                       polygon=[(int(px), int(py)) for px, py in candidate["polygon"]] if candidate["polygon"] else None)
        extract_candidate(page_image, candidate_obj, panels_dir / crop_filename)
        db.add(PanelRecord(
            id=panel_id, project_id=project_id, page_id=page.id, sequence=sequence, page_sequence=sequence,
            x=x, y=y, width=w, height=h,
            normalized_x=round(x / float(page.width or 1), 4), normalized_y=round(y / float(page.height or 1), 4),
            normalized_width=round(w / float(page.width or 1), 4), normalized_height=round(h / float(page.height or 1), 4),
            polygon_json=candidate_obj.polygon_json(), crop_filename=crop_filename,
            reading_direction="vertical", detection_method="CIE_REGION", confidence=candidate["confidence"],
            panel_type=candidate["panel_type"], status="MANUAL", manually_modified=True,
            created_at=utc_now(), updated_at=utc_now(),
        ))
        created.append(panel_id)
        sequence += 1
    db.commit()
    from engine.comic_intelligence.annotations import log_event
    log_event(project.workspace_path, page.id, "add",
              after={"region": [req.x, req.y, req.width, req.height], "panel_ids": created})
    return {"page_id": page.id, "created": created, "candidates": candidates}


@router.get("/assets")
def timeline_assets(project_id: str, approved_only: bool = Query(default=True),
                    db: Session = Depends(get_db)):
    """Approved panels as timeline-ready assets (the video stage never re-crops)."""
    project = _project(db, project_id)
    query = db.query(PanelRecord).filter(PanelRecord.project_id == project_id)
    if approved_only:
        query = query.filter(PanelRecord.status.in_(["APPROVED", "CONFIRMED"]))
    panels = query.order_by(PanelRecord.sequence).all()
    assets = []
    for panel in panels:
        polygon = json.loads(panel.polygon_json) if panel.polygon_json else None
        assets.append({
            "panel_id": panel.id, "page_id": panel.page_id,
            "reading_order": panel.sequence, "page_sequence": panel.page_sequence,
            "crop_path": str(Path(project.workspace_path) / "panels" / panel.crop_filename),
            "image_url": f"/api/comic-intelligence/{project_id}/panels/{panel.id}/asset",
            "crop_mode": "polygon" if polygon else "rect",
            "alpha": bool(polygon and panel.crop_filename.lower().endswith(".png")),
            "width": panel.width, "height": panel.height, "polygon": polygon,
            "bbox": [panel.x, panel.y, panel.width, panel.height],
            "page_reference": {"page_id": panel.page_id, "width": None, "height": None},
            "duration_sec": 4.0,
            "camera": {"preset": "slow_zoom_in", "intensity": 0.12},
            "voiceover_id": None,
            "transition": {"type": "fade", "duration_sec": 0.3},
            "status": panel.status,
        })
    for asset in assets:
        page = db.get(PageRecord, asset["page_id"])
        if page is not None:
            asset["page_reference"]["width"] = page.width
            asset["page_reference"]["height"] = page.height
    return {"project_id": project_id, "approved_only": approved_only, "assets": assets,
            "count": len(assets)}


@router.get("/panels/{panel_id}/asset")
def panel_asset(project_id: str, panel_id: str, db: Session = Depends(get_db)):
    project = _project(db, project_id)
    panel = db.query(PanelRecord).filter(PanelRecord.id == panel_id, PanelRecord.project_id == project_id).first()
    if panel is None:
        raise HTTPException(status_code=404, detail="Panel not found")
    if panel.status not in ("APPROVED", "CONFIRMED"):
        raise HTTPException(status_code=409, detail="Panel is not approved for the video timeline")
    try:
        path = resolve_contained_path(project.workspace_path, Path("panels") / panel.crop_filename, must_be_file=True)
    except (FileNotFoundError, ValueError, OSError):
        raise HTTPException(status_code=404, detail="Approved crop is missing on disk")
    media = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(path, media_type=media)
