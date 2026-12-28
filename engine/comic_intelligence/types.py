"""Typed records for the Comic Intelligence Engine (CIE).

Every coordinate in this module is an integer pixel position in the *original*
page image, unless the field name says otherwise. Anything the engine computes
on a downscaled preview records its ``Transform`` so the mapping back is exact
(see :mod:`engine.comic_intelligence.transforms`).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

Point = tuple[int, int]
BBox = tuple[int, int, int, int]  # x, y, width, height


class PanelKind(str, Enum):
    STANDARD = "STANDARD"
    BORDERLESS = "BORDERLESS"
    FULL_WIDTH = "FULL_WIDTH"
    SPLASH = "SPLASH"
    INSET = "INSET"
    OVERLAPPING = "OVERLAPPING"
    UNKNOWN = "UNKNOWN"


class CropMode(str, Enum):
    RECT = "rect"
    POLYGON = "polygon"
    CANVAS = "canvas"


class ReviewState(str, Enum):
    AUTO_APPROVE = "AUTO_APPROVE"
    REVIEW = "REVIEW"
    FAILED = "FAILED"


class ApprovalState(str, Enum):
    DETECTED = "DETECTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ReadingMode(str, Enum):
    VERTICAL = "vertical"  # manhwa / webtoon default
    LTR = "ltr"
    RTL = "rtl"
    CUSTOM = "custom"


@dataclass
class Transform:
    """Map between an analysis raster and the original page pixels."""

    scale_x: float = 1.0
    scale_y: float = 1.0
    offset_x: int = 0
    offset_y: int = 0
    source_width: int = 0
    source_height: int = 0

    def to_original(self, x: float, y: float) -> tuple[float, float]:
        return (x / self.scale_x + self.offset_x, y / self.scale_y + self.offset_y)

    def to_analysis(self, x: float, y: float) -> tuple[float, float]:
        return ((x - self.offset_x) * self.scale_x, (y - self.offset_y) * self.scale_y)

    def scale_box(self, box: BBox) -> BBox:
        x, y, w, h = box
        x0, y0 = self.to_original(x, y)
        x1, y1 = self.to_original(x + w, y + h)
        return (round(x0), round(y0), max(1, round(x1) - round(x0)), max(1, round(y1) - round(y0)))

    def as_dict(self) -> dict[str, Any]:
        return {
            "scale_x": self.scale_x, "scale_y": self.scale_y,
            "offset_x": self.offset_x, "offset_y": self.offset_y,
            "source_width": self.source_width, "source_height": self.source_height,
        }


@dataclass
class Bubble:
    """A speech/thought bubble or caption box found independently of panels."""

    box: BBox
    confidence: float = 0.5
    kind: str = "bubble"  # bubble | caption
    source: str = "classical"

    def as_dict(self) -> dict[str, Any]:
        return {"box": list(self.box), "confidence": round(self.confidence, 4), "kind": self.kind, "source": self.source}


@dataclass
class PanelCandidate:
    """One detected layout region, before any human approval."""

    id: str
    box: BBox
    polygon: list[Point] | None = None
    detection_confidence: float = 0.0
    boundary_confidence: float = 0.0
    panel_kind: PanelKind = PanelKind.STANDARD
    source_tile: str = "page"
    detection_method: str = "classical"
    evidence: dict[str, Any] = field(default_factory=dict)
    crop_mode: CropMode = CropMode.RECT

    @property
    def area(self) -> int:
        return max(0, self.box[2]) * max(0, self.box[3])

    def polygon_or_box(self) -> list[Point]:
        if self.polygon and len(self.polygon) >= 3:
            return self.polygon
        x, y, w, h = self.box
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "box": list(self.box),
            "polygon": [list(p) for p in self.polygon] if self.polygon else None,
            "detection_confidence": round(self.detection_confidence, 4),
            "boundary_confidence": round(self.boundary_confidence, 4),
            "panel_kind": self.panel_kind.value, "crop_mode": self.crop_mode.value,
            "source_tile": self.source_tile, "detection_method": self.detection_method,
            "evidence": self.evidence,
        }

    def polygon_json(self) -> str | None:
        return json.dumps([list(p) for p in self.polygon]) if self.polygon else None


@dataclass
class PanelQA:
    panel_id: str
    state: ReviewState
    detection_confidence: float
    boundary_quality: float
    completeness: float
    neighbor_contamination: float
    bubble_integrity: float
    duplicate: bool
    order_confidence: float
    tile_continuity: float
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "panel_id": self.panel_id, "state": self.state.value,
            "detection_confidence": round(self.detection_confidence, 4),
            "boundary_quality": round(self.boundary_quality, 4),
            "completeness": round(self.completeness, 4),
            "neighbor_contamination": round(self.neighbor_contamination, 4),
            "bubble_integrity": round(self.bubble_integrity, 4),
            "duplicate": self.duplicate,
            "order_confidence": round(self.order_confidence, 4),
            "tile_continuity": round(self.tile_continuity, 4),
            "reasons": list(self.reasons),
        }


@dataclass
class PageQAReport:
    page_id: str
    state: ReviewState
    panels: list[PanelQA] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id, "state": self.state.value,
            "panels": [p.as_dict() for p in self.panels],
            "duplicates": [list(d) for d in self.duplicates],
            "metrics": self.metrics, "notes": list(self.notes),
        }


@dataclass
class PageAnalysis:
    page_id: str
    page_path: str
    width: int
    height: int
    panels: list[PanelCandidate]
    bubbles: list[Bubble]
    order: list[str]
    order_confidence: float
    qa: PageQAReport
    detector: str = "classical"
    transform: Transform | None = None
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id, "page_path": self.page_path,
            "width": self.width, "height": self.height,
            "panels": [p.as_dict() for p in self.panels],
            "bubbles": [b.as_dict() for b in self.bubbles],
            "order": list(self.order), "order_confidence": round(self.order_confidence, 4),
            "qa": self.qa.as_dict(), "detector": self.detector,
            "transform": self.transform.as_dict() if self.transform else None,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class CieSettings:
    """Configurable engine limits. Overridable per call and from the environment."""

    max_analysis_side: int = 4096
    gutter_tolerance: int = 10
    gutter_uniformity: float = 0.985
    min_gutter_px: int = 10
    min_panel_side_px: int = 40
    min_panel_area_ratio: float = 0.0035
    duplicate_iou: float = 0.60
    containment_iou: float = 0.70
    inset_area_ratio: float = 0.45
    rect_padding: int = 2
    polygon_simplify_ratio: float = 0.012
    auto_approve_min: float = 0.72
    auto_approve_min_completeness: float = 0.80
    review_min: float = 0.42
    canvas_width: int = 1920
    canvas_height: int = 1080
    max_tile_side: int = 2560
    tile_overlap: int = 384
    expand_for_bubbles: bool = False
    trim_white_margins: bool = True
    filter_non_story: bool = True

    @classmethod
    def from_env(cls, **overrides: Any) -> "CieSettings":
        import os
        values = {}
        mapping = {
            "max_analysis_side": int, "gutter_tolerance": int, "min_gutter_px": int,
            "min_panel_side_px": int, "rect_padding": int, "canvas_width": int,
            "canvas_height": int, "max_tile_side": int, "tile_overlap": int,
            "gutter_uniformity": float, "auto_approve_min": float, "review_min": float,
        }
        for name, cast in mapping.items():
            raw = os.environ.get(f"PANELFLOW_CIE_{name.upper()}")
            if raw not in (None, ""):
                try:
                    values[name] = cast(raw)
                except ValueError:
                    pass
        values.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**values)
