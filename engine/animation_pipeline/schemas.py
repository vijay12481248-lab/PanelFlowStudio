"""Unified Animation Package schemas for PanelFlow Studio's hybrid animation pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class BoneSpec:
    name: str
    parent: str | None = None
    length_px: float = 12.0
    rest_x: float = 0.0
    rest_y: float = 0.0
    rest_rotation_deg: float = 0.0
    part_role: str = "limb"


@dataclass
class AnimationEventMarker:
    frame: int
    name: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class QAIssue:
    check_name: str
    severity: str  # "P0", "P1", "P2"
    clip_name: str
    message: str
    frame_index: int | None = None


@dataclass
class ClipQAMetrics:
    clip_name: str
    passed: bool
    frame_count: int
    identity_similarity_min: float
    proportion_cv: float
    max_centroid_jump_px: float
    loop_iou: float | None
    ground_contact_ratio: float
    foot_slide_px: float
    duplicate_pairs: int
    issues: list[QAIssue] = field(default_factory=list)


@dataclass
class QAReport:
    passed: bool
    total_clips: int
    passed_clips: int
    checks_run: list[str]
    clip_metrics: list[ClipQAMetrics] = field(default_factory=list)
    issues: list[QAIssue] = field(default_factory=list)


@dataclass
class AnimationClipSpec:
    name: str
    fps: float
    frame_width: int
    frame_height: int
    frame_count: int
    pivot: list[int]  # [x, y]
    loop: bool
    grounded: bool = True
    events: list[AnimationEventMarker] = field(default_factory=list)
    sheet_path: str = ""
    frames_dir: str = ""


@dataclass
class AnimationPackage:
    schema_version: int
    character_id: str
    character_name: str
    role: str  # "player" or "enemy"
    rig_type: str
    source_backend: str
    body_parts_detected: list[str]
    skeleton: list[BoneSpec]
    animations: list[AnimationClipSpec]
    exported_assets: dict[str, Any] = field(default_factory=dict)
    qa_report: QAReport | None = None
    benchmarks: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
