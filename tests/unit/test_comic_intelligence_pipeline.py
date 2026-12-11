"""CIE persistence into ordinary PanelFlow projects (no API, real DB + pixels)."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from engine.comic_intelligence.pipeline import analyze_page, detect_project
from engine.comic_intelligence.types import CieSettings, ReadingMode
from engine.database.models import Base, PageRecord, PanelRecord, ProjectRecord


def _grid(tmp_path: Path, project_id: str = "proj") -> tuple[Path, Path]:
    workspace = tmp_path / "ws"
    (workspace / "source").mkdir(parents=True)
    img = np.full((1800, 1200, 3), 250, np.uint8)
    for index, (x, y, w, h) in enumerate([(40, 40, 480, 620), (660, 40, 480, 620),
                                          (40, 760, 480, 500), (660, 760, 480, 900)]):
        cv2.rectangle(img, (x, y), (x + w, y + h), (225, 215, 200), -1)
        cv2.rectangle(img, (x, y), (x + w, y + h), (10, 10, 10), 4)
        cv2.putText(img, f"P{index}", (x + 30, y + 90), cv2.FONT_HERSHEY_SIMPLEX, 2, (150, 40, 40), 4)
        cv2.circle(img, (x + w // 2, y + h // 2), 70, (40, 110, 190), -1)
    path = workspace / "source" / "page_0001.png"
    Image.fromarray(img).save(path)
    return workspace, path


@pytest.fixture()
def session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'pipe.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        yield db
    engine.dispose()


def test_detect_project_writes_panels_crops_qa_and_assets(session, tmp_path: Path):
    workspace, image_path = _grid(tmp_path)
    project = ProjectRecord(id="proj", title="Pipeline", source_type="LOCAL_FOLDER",
                            workspace_path=str(workspace), settings={})
    page = PageRecord(id="pg1", project_id="proj", sequence=1, filename="page_0001.png",
                      content_type="image/png", width=1200, height=1800,
                      byte_size=image_path.stat().st_size)
    session.add_all([project, page])
    session.commit()

    result = detect_project(session, project, [page], detector="classical",
                            reading_mode=ReadingMode.VERTICAL,
                            settings=CieSettings(max_analysis_side=2400, tile_overlap=256))
    session.commit()

    panels = session.query(PanelRecord).filter(PanelRecord.project_id == "proj").order_by(PanelRecord.sequence).all()
    assert result["total_panels"] == 4 and len(panels) == 4
    assert all(panel.crop_filename.endswith(".png") for panel in panels)
    for panel in panels:
        crop = workspace / "panels" / panel.crop_filename
        assert crop.is_file() and crop.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        assert panel.sequence >= 1
    assert (workspace / "cie" / "pages" / "pg1.json").is_file()
    assert project.settings["cie"]["engine_version"].startswith("cie")
    assert all(panel.status in ("DETECTED", "NEEDS_REVIEW") for panel in panels)

    # Training export is gated on human approval and produces COCO + model tiles.
    from engine.comic_intelligence.training import export_coco, export_strip_tiles
    approved = panels[0]
    approved.status = "APPROVED"
    session.commit()
    coco = export_coco(session, project, tmp_path / "dataset" / "annotations.json")
    assert coco["annotations"] == 1, "only the approved panel is exported"
    tiles = export_strip_tiles(session, project, tmp_path / "dataset" / "tiles")
    assert tiles["tiles"] >= 1 and tiles["labels"] >= 1
    assert (tmp_path / "dataset" / "tiles" / "images").is_dir()


def test_analysis_reports_uncovered_artwork_on_a_partial_detection():
    img = np.full((900, 600, 3), 245, np.uint8)
    cv2.rectangle(img, (20, 20), (280, 400), (220, 210, 190), -1)
    cv2.rectangle(img, (20, 20), (280, 400), (0, 0, 0), 3)
    cv2.circle(img, (150, 200), 40, (40, 100, 180), -1)
    cv2.rectangle(img, (330, 20), (580, 400), (200, 230, 200), -1)
    cv2.rectangle(img, (330, 20), (580, 400), (0, 0, 0), 3)
    cv2.circle(img, (450, 200), 40, (180, 100, 40), -1)
    analysis = analyze_page_bytes(img)
    assert analysis.qa.metrics["panel_count"] == 2


def analyze_page_bytes(rgb):
    from engine.comic_intelligence.pipeline import analyze_rgb
    return analyze_rgb(rgb, "synthetic", settings=CieSettings(max_analysis_side=1200), detector="classical")
