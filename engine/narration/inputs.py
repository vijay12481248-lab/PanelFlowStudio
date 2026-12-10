"""Load a chapter's panels and OCR text from the project DB as narration-compiler inputs."""
from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from engine.database.models import OCRRecord, PanelRecord, ProjectRecord, TextRegionRecord
from engine.narration.bible.store import series_key_for
from engine.security.paths import resolve_contained_path


@dataclass(frozen=True)
class OcrRegionInput:
    region_id: str
    text: str
    region_type: str
    # An attribution the project already holds (the owner's, or balloon geometry). The vision
    # model's guess is a hypothesis; this is evidence, so it wins when it names a known character.
    speaker_id: str = ""
    speaker_method: str = ""  # MANUAL, BALLOON_GEOMETRY, LLM_INFERRED, RULE_BASED


@dataclass(frozen=True)
class PanelInput:
    panel_id: str
    order: int
    image_path: Path
    ocr: list[OcrRegionInput]
    sfx: list[str] = field(default_factory=list)  # SFX regions: never dialogue


@dataclass(frozen=True)
class ChapterInputs:
    project_id: str
    series_key: str
    panels: list[PanelInput]


def _panel_ocr_result(db: Session, panel_id: str) -> tuple[list[OcrRegionInput], list[str]]:
    """Dialogue from the panel-level OCR stage, for panels that never went through text-region review.

    Autopilot's OCR stage fills ocr_results only; without this the writer narrates from pictures alone.
    """
    from engine.imaging.content_cleanup import is_promo_text, load_rules
    rec = db.query(OCRRecord).filter(OCRRecord.panel_id == panel_id).first()
    if rec is None:
        return [], []
    edited = [(b.get("id"), b.get("text"), b.get("classification")) for b in rec.adapted_blocks or []]
    blocks = edited or [(b.get("id"), b.get("detected_text"), None) for b in rec.raw_blocks or []]
    labels = load_rules().labels
    ocr, sfx = [], []
    for i, (bid, text, kind) in enumerate(blocks):
        text = " ".join((text or "").split())
        if not text or is_promo_text(text, labels):
            continue
        if (kind or "").lower() == "sfx":
            sfx.append(text)
        else:
            ocr.append(OcrRegionInput(bid or f"{panel_id}-ocr{i}", text, "SPEECH"))
    return ocr, sfx


def load_chapter_inputs(db: Session, project_id: str) -> ChapterInputs:
    project = db.get(ProjectRecord, project_id)
    if project is None:
        raise KeyError(project_id)
    rows = (
        db.query(PanelRecord)
        .filter(PanelRecord.project_id == project_id, PanelRecord.status != "IGNORED")
        .order_by(PanelRecord.sequence)
        .all()
    )
    if not rows:
        raise ValueError(f"project {project_id} has no usable panels")
    panels_dir = Path(project.workspace_path) / "panels"
    panels = []
    for order, row in enumerate(rows, start=1):
        regions = (
            db.query(TextRegionRecord)
            .filter(TextRegionRecord.panel_id == row.id, TextRegionRecord.status.notin_(("IGNORED", "BLURRED")),
                    TextRegionRecord.region_type != "REDACTED")
            .order_by(TextRegionRecord.sequence_global)
            .all()
        )
        ocr, sfx = [], []
        for r in regions:
            text = (r.corrected_text or "").strip() or (r.raw_text or "").strip()
            if not text:
                continue
            if r.region_type == "SFX":
                sfx.append(text)
            else:
                ocr.append(OcrRegionInput(r.id, text, r.region_type,
                                          speaker_id=(r.speaker_character_id or "").strip(),
                                          speaker_method=(r.speaker_assignment_method or "").strip()))
        if not ocr and not sfx:
            ocr, sfx = _panel_ocr_result(db, row.id)
        image = resolve_contained_path(panels_dir, row.crop_filename, must_be_file=True)
        panels.append(PanelInput(row.id, order, image, ocr, sfx))
    key = series_key_for(project.title, project.source_metadata)
    if not key:  # BibleStore rejects empty keys
        key = "project-" + "".join(c for c in project_id.lower() if c.isalnum())[:8]
    return ChapterInputs(project_id, key, panels)


def dump_chapter_inputs(inputs: ChapterInputs, dest: Path) -> None:
    """Write inputs.json plus panels/*.png under dest; image paths are stored relative to dest/panels."""
    panels_dir = Path(dest) / "panels"
    panels_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in inputs.panels:
        name = f"{p.order:04d}{p.image_path.suffix}"
        shutil.copyfile(p.image_path, panels_dir / name)
        rows.append({"panel_id": p.panel_id, "order": p.order, "image": name, "sfx": p.sfx,
                     "ocr": [asdict(r) for r in p.ocr]})
    (Path(dest) / "inputs.json").write_text(json.dumps(
        {"project_id": inputs.project_id, "series_key": inputs.series_key, "panels": rows},
        ensure_ascii=False, indent=1), encoding="utf-8")


def load_chapter_inputs_from_dir(src: Path) -> ChapterInputs:
    src = Path(src)
    data = json.loads((src / "inputs.json").read_text(encoding="utf-8"))
    panels = [PanelInput(r["panel_id"], r["order"], src / "panels" / r["image"],
                         [OcrRegionInput(**o) for o in r["ocr"]], r.get("sfx", [])) for r in data["panels"]]
    return ChapterInputs(data["project_id"], data["series_key"], panels)
