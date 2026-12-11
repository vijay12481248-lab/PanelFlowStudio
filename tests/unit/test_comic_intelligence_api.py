"""Comic Intelligence Engine API integration (FastAPI + real SQLite + real pixels)."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from engine.database.models import Base, PageRecord, PanelRecord, ProjectRecord
from engine.database.session import get_db


def _page_image() -> np.ndarray:
    img = np.full((900, 600, 3), 250, np.uint8)
    for index, (x, y, w, h) in enumerate([(30, 30, 240, 380), (320, 30, 240, 380),
                                          (30, 470, 530, 400)]):
        cv2.rectangle(img, (x, y), (x + w, y + h), (210, 200, 190), -1)
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 0), 4)
        cv2.putText(img, f"ART {index}", (x + 20, y + 70), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (120, 30, 30), 3)
        cv2.circle(img, (x + w // 2, y + h // 2), 30, (40, 110, 190), -1)
    return img


@pytest.fixture()
def client(tmp_path: Path):
    from engine.api.routers import comic_intelligence, history, panels, projects
    workspace = tmp_path / "ws"
    (workspace / "source").mkdir(parents=True)
    (workspace / "panels").mkdir(parents=True)
    (workspace / "normalized").mkdir(parents=True)
    source = workspace / "source" / "page_0001.png"
    Image.fromarray(_page_image()).save(source)
    crop = workspace / "panels" / "p1.png"
    Image.fromarray(_page_image()[30:410, 30:270]).save(crop)

    engine = create_engine(f"sqlite:///{tmp_path / 'cie.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(ProjectRecord(id="p1", title="CIE API", source_type="LOCAL_FOLDER",
                             workspace_path=str(workspace), settings={}))
        db.add(PageRecord(id="pg1", project_id="p1", sequence=1, filename="page_0001.png",
                          content_type="image/png", width=600, height=900, byte_size=source.stat().st_size))
        db.add(PanelRecord(id="p1-panel", project_id="p1", page_id="pg1", sequence=1, page_sequence=1,
                           x=30, y=30, width=240, height=380, crop_filename="p1.png",
                           reading_direction="vertical", status="DETECTED"))
        db.commit()

    app = FastAPI()
    app.include_router(comic_intelligence.router)
    app.include_router(history.router)
    app.include_router(projects.router)
    app.include_router(panels.router)

    def database():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = database
    with TestClient(app) as test_client:
        yield test_client
    engine.dispose()


def _operation(revision: int) -> dict:
    return {"operation_id": str(uuid.uuid4()), "expected_revision": revision}


def test_health_lists_detectors(client):
    response = client.get("/api/comic-intelligence/p1/health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["engine"].startswith("cie")
    assert any(item["name"] == "classical" for item in body["detectors"])


def test_page_analysis_and_qa_before_detection(client):
    page = client.get("/api/comic-intelligence/p1/pages/pg1").json()
    assert page["page"]["width"] == 600
    assert page["panels"][0]["id"] == "p1-panel"
    qa = client.get("/api/comic-intelligence/p1/pages/pg1/qa").json()
    assert qa["state"] in ("UNKNOWN", "REVIEW", "AUTO_APPROVE", "FAILED")


def test_extract_writes_lossless_rect_and_polygon_with_pixel_proof(client):
    polygon = [[50, 50], [250, 55], [245, 390], [45, 385]]
    command = {
        "type": "panel.shape", "version": 1, "label": "Add polygon",
        "input": {"panel_id": "p1-panel", "x": 30, "y": 30, "width": 240, "height": 380,
                  "polygon_json": json.dumps(polygon)},
        **_operation(0),
    }
    shaped = client.post("/api/projects/p1/history/commands", json=command)
    assert shaped.status_code == 200, shaped.text

    response = client.post("/api/comic-intelligence/p1/pages/pg1/extract",
                           json={"panel_ids": ["p1-panel"], "include_canvas": True})
    assert response.status_code == 200, response.text
    body = response.json()
    extracts = body["panels"][0]["extracts"]
    assert set(extracts) == {"rect", "polygon", "canvas"}
    assert extracts["rect"]["pixel_mapping"]["verified"] is True
    assert extracts["polygon"]["pixel_mapping"]["verified"] is True
    png = client.get(extracts["polygon"]["url"])
    assert png.status_code == 200
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_approval_assets_and_training_export_are_gated(client):
    rejected = client.post("/api/comic-intelligence/p1/panels/p1-panel/approval",
                           json={"state": "APPROVED"})
    assert rejected.status_code == 200
    assets = client.get("/api/comic-intelligence/p1/assets").json()
    assert assets["count"] == 1
    asset = assets["assets"][0]
    assert asset["reading_order"] == 1 and asset["crop_mode"] == "rect"
    served = client.get(f"/api/comic-intelligence/p1/panels/p1-panel/asset")
    assert served.status_code == 200

    exported = client.post("/api/comic-intelligence/p1/annotations/export").json()
    assert exported["count"] == 0, "a page with no QA record is never used for training"

    events = client.get("/api/comic-intelligence/p1/pages/pg1/annotations").json()
    assert any(event["action"] == "approve" for event in events["events"])
    client.post("/api/comic-intelligence/p1/panels/p1-panel/approval", json={"state": "REJECTED"})
    assert client.get("/api/comic-intelligence/p1/assets").json()["count"] == 0


def test_detect_region_returns_global_candidates(client):
    response = client.post("/api/comic-intelligence/p1/pages/pg1/detect-region",
                           json={"x": 20, "y": 460, "width": 550, "height": 420, "create": False})
    assert response.status_code == 200, response.text
    candidates = response.json()["candidates"]
    assert candidates
    box = candidates[0]["box"]
    assert box[0] >= 20 and box[1] >= 460


def test_panel_shape_is_reversible(client):
    polygon = json.dumps([[40, 40], [200, 45], [200, 300], [40, 300]])
    command = {
        "type": "panel.shape", "version": 1, "label": "Edit boundary",
        "input": {"panel_id": "p1-panel", "x": 35, "y": 35, "width": 240, "height": 380,
                  "polygon_json": polygon},
        **_operation(0),
    }
    assert client.post("/api/projects/p1/history/commands", json=command).status_code == 200
    panels = client.get("/api/projects/p1/panels").json()
    edited = next(panel for panel in panels if panel["id"] == "p1-panel")
    assert edited["x"] == 35 and edited["polygon_json"] == polygon
    assert edited["crop_filename"].endswith(".png")

    undo = client.post("/api/projects/p1/history/undo", json=_operation(1))
    assert undo.status_code == 200, undo.text
    restored = next(panel for panel in client.get("/api/projects/p1/panels").json() if panel["id"] == "p1-panel")
    assert restored["x"] == 30 and restored["polygon_json"] is None
    assert restored["crop_filename"] == "p1.png"


def test_splitting_a_polygon_panel_clears_the_shape_and_undo_restores_it(client):
    polygon = json.dumps([[40, 40], [240, 45], [240, 380], [40, 380]])
    shape = {
        "type": "panel.shape", "version": 1, "label": "Set polygon",
        "input": {"panel_id": "p1-panel", "x": 30, "y": 30, "width": 240, "height": 380,
                  "polygon_json": polygon},
        **_operation(0),
    }
    assert client.post("/api/projects/p1/history/commands", json=shape).status_code == 200
    split = {
        "type": "panel.split", "version": 1, "label": "Split panel",
        "input": {"panel_id": "p1-panel", "split_type": "vertical", "ratio": 0.5},
        **_operation(1),
    }
    response = client.post("/api/projects/p1/history/commands", json=split)
    assert response.status_code == 200, response.text
    panels = [panel for panel in client.get("/api/projects/p1/panels").json()]
    assert len(panels) == 2
    assert all(panel["polygon_json"] is None for panel in panels), "split parts are rectangles until re-shaped"
    undo = client.post("/api/projects/p1/history/undo", json=_operation(2))
    assert undo.status_code == 200, undo.text
    restored = [panel for panel in client.get("/api/projects/p1/panels").json() if panel["id"] == "p1-panel"]
    assert len(restored) == 1 and restored[0]["polygon_json"] == polygon
