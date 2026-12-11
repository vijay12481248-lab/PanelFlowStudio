"""Optional segmentation refinement (SAM 2.1 / SAM 3) behind one adapter.

Design rule: the detector finds the layout region; segmentation may only refine
that region when its mask agrees with the detection. A mask that covers less
than the approved layout box is *rejected* rather than applied, because a comic
panel is a layout region and a semantic mask would cut out artwork.

The adapter is lazy and optional. Nothing in the default detection path requires
SAM; when no checkpoint is configured the engine records that it was skipped.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from .geometry import mask_to_polygon, polygon_area
from .types import BBox, PanelCandidate, Point


class SegmentationUnavailable(RuntimeError):
    pass


class SegmenterAdapter(Protocol):
    name: str
    version: str

    def available(self) -> bool: ...

    def mask(self, rgb: np.ndarray, box: BBox, points: list[Point] | None = None) -> np.ndarray: ...


@dataclass
class SamSegmenter:
    """SAM 2.1 through the official package (Apache-2.0 code and weights).

    Checkpoint is never bundled: point ``PANELFLOW_CIE_SAM_CHECKPOINT`` at a
    locally installed ``sam2.1_hiera_*.pt`` and install ``sam2``. Windows users
    should follow Meta's WSL recommendation; the CPU path works but is slow, so
    the pipeline only calls it for low-confidence boundaries.
    """

    name = "sam2.1"
    version = "sam2.1"
    checkpoint: Path | None = None
    device: str | None = None

    def _checkpoint(self) -> Path | None:
        if self.checkpoint:
            return Path(self.checkpoint)
        raw = os.environ.get("PANELFLOW_CIE_SAM_CHECKPOINT", "")
        return Path(raw) if raw else None

    def available(self) -> bool:
        checkpoint = self._checkpoint()
        if checkpoint is None or not checkpoint.is_file():
            return False
        try:
            import sam2  # noqa: F401
            import torch  # noqa: F401
        except Exception:
            return False
        return True

    def mask(self, rgb: np.ndarray, box: BBox, points: list[Point] | None = None) -> np.ndarray:
        checkpoint = self._checkpoint()
        if checkpoint is None or not checkpoint.is_file():
            raise SegmentationUnavailable("SAM checkpoint is not configured (PANELFLOW_CIE_SAM_CHECKPOINT)")
        try:
            import torch
            from sam2.build_sam import build_sam2
            from sam2.sam2_image_predictor import SAM2ImagePredictor
        except Exception as error:  # pragma: no cover - optional dependency
            raise SegmentationUnavailable(f"sam2 package unavailable: {error}") from error
        device = self.device or ("cuda" if torch.cuda.is_available() else "cpu")
        config = os.environ.get("PANELFLOW_CIE_SAM_CONFIG", "configs/sam2.1/sam2.1_hiera_t.yaml")
        predictor = SAM2ImagePredictor(build_sam2(config, str(checkpoint), device=device))
        x, y, w, h = box
        with torch.inference_mode():
            predictor.set_image(rgb)
            box_prompt = np.array([[x, y, x + w, y + h]], dtype=np.float32)
            masks, scores, _ = predictor.predict(box=box_prompt, multimask_output=True)
        best = masks[int(np.argmax(scores))]
        local = best[y:y + h, x:x + w].astype(np.uint8)
        return local * 255


def refine_with_mask(
    panel: PanelCandidate,
    mask_local: np.ndarray,
    *,
    min_fidelity: float = 0.85,
    epsilon_ratio: float = 0.012,
) -> tuple[PanelCandidate, str]:
    """Apply a segmenter mask only when it keeps the approved layout region.

    Returns the panel unchanged and a reason when the mask is refused.
    """
    x, y, w, h = panel.box
    if mask_local.shape[:2] != (h, w):
        return panel, "mask size does not match the panel box"
    filled = float((mask_local > 127).mean())
    if filled < min_fidelity:
        return panel, f"mask covers {filled:.1%} of the layout box (< {min_fidelity:.0%}); artwork would be cut"
    polygon = mask_to_polygon(mask_local, epsilon_ratio=epsilon_ratio)
    if len(polygon) < 3:
        return panel, "mask did not produce a usable polygon"
    absolute = [(px + x, py + y) for px, py in polygon]
    fidelity = polygon_area(absolute) / float(max(1, w * h))
    if fidelity < min_fidelity:
        return panel, f"polygon keeps only {fidelity:.1%} of the layout box"
    # Never let a mask expand the approved boundary either.
    for px, py in absolute:
        if not (x - 2 <= px <= x + w + 2 and y - 2 <= py <= y + h + 2):
            return panel, "mask extends outside the approved boundary"
    panel.polygon = absolute
    panel.evidence["segmentation"] = {"refined": True, "fidelity": round(fidelity, 4)}
    return panel, ""


def refine_low_confidence(
    panels: list[PanelCandidate],
    rgb: np.ndarray,
    segmenter: SegmenterAdapter | None,
    *,
    max_confidence: float = 0.7,
) -> list[str]:
    """Call the segmenter only for uncertain boundaries. Returns notes."""
    notes: list[str] = []
    if segmenter is None:
        return notes
    if not segmenter.available():
        notes.append(f"{getattr(segmenter, 'name', 'segmenter')} is not installed; geometry refinement only")
        return notes
    for panel in panels:
        if panel.boundary_confidence >= max_confidence:
            continue
        try:
            mask = segmenter.mask(rgb, panel.box, panel.polygon)
        except SegmentationUnavailable as error:
            notes.append(str(error))
            break
        except Exception as error:  # a failed segmenter must not lose the panel
            notes.append(f"segmentation failed for one panel: {error}")
            continue
        _, reason = refine_with_mask(panel, mask)
        if reason:
            panel.evidence.setdefault("segmentation_rejected", []).append(reason)
    return notes
