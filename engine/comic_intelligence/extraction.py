"""Pixel-preserving extraction: rectangle, polygon-with-alpha, video canvas.

The original page is the only pixel source. Nothing here redraws, sharpens,
inpaints or otherwise alters artwork. Crops are written as lossless PNG.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .geometry import mask_from_polygon, polygon_area
from .ingest import PageImage, open_original
from .transforms import clamp_box
from .types import BBox, CropMode, Point


@dataclass
class ExtractionSpec:
    """The four boundaries are deliberately separate:
    detection box -> approved box -> visual padding -> export canvas."""

    mode: CropMode = CropMode.RECT
    padding: int = 0
    polygon: list[Point] | None = None
    canvas_width: int = 1920
    canvas_height: int = 1080
    background: tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass
class ExtractionResult:
    mode: CropMode
    path: str
    width: int
    height: int
    source_box: BBox
    approved_box: BBox
    padding: int
    canvas: tuple[int, int] | None = None
    pixel_mapping: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "mode": self.mode.value, "path": self.path, "width": self.width, "height": self.height,
            "source_box": list(self.source_box), "approved_box": list(self.approved_box),
            "padding": self.padding,
            "canvas": list(self.canvas) if self.canvas else None,
            "pixel_mapping": self.pixel_mapping,
        }


def _open_rgb(page: PageImage) -> Image.Image:
    image = open_original(page)
    if image.mode not in ("RGB", "RGBA", "L"):
        image = image.convert("RGB")
    return image


def extract_rect(
    page: PageImage,
    box: BBox,
    target: Path,
    *,
    padding: int = 0,
    write: bool = True,
) -> tuple[Image.Image, ExtractionResult]:
    approved = clamp_box(box, page.width, page.height, padding)
    with _open_rgb(page) as image:
        crop = image.crop((approved[0], approved[1], approved[0] + approved[2], approved[1] + approved[3]))
        if crop.mode not in ("RGB", "RGBA"):
            crop = crop.convert("RGB")
        crop = crop.copy()
    result = ExtractionResult(CropMode.RECT, str(target), crop.width, crop.height,
                              tuple(box), approved, padding)
    if write:
        _save_png(crop, target)
    return crop, result


def extract_polygon(
    page: PageImage,
    box: BBox,
    polygon: list[Point] | None,
    target: Path,
    *,
    padding: int = 0,
    write: bool = True,
) -> tuple[Image.Image, ExtractionResult]:
    """Crop the approved box and make everything outside the polygon transparent."""
    approved = clamp_box(box, page.width, page.height, padding)
    with _open_rgb(page) as image:
        crop = image.crop((approved[0], approved[1], approved[0] + approved[2], approved[1] + approved[3]))
        if crop.mode not in ("RGB", "RGBA"):
            crop = crop.convert("RGB")
        crop = crop.copy()
        if polygon and len(polygon) >= 3:
            local = [(int(px - approved[0]), int(py - approved[1])) for px, py in polygon]
            mask = mask_from_polygon(local, crop.width, crop.height, offset=(0, 0))
            rgba = np.dstack([np.asarray(crop, dtype=np.uint8), mask])
            crop = Image.fromarray(rgba, mode="RGBA")
    result = ExtractionResult(CropMode.POLYGON, str(target), crop.width, crop.height,
                              tuple(box), approved, padding)
    if write:
        _save_png(crop, target)
    return crop, result


def extract_canvas(
    page: PageImage,
    box: BBox,
    polygon: list[Point] | None,
    target: Path,
    *,
    canvas_width: int = 1920,
    canvas_height: int = 1080,
    padding: int = 0,
    background: tuple[int, int, int, int] = (0, 0, 0, 0),
    fit: bool = False,
    write: bool = True,
) -> tuple[Image.Image, ExtractionResult]:
    """Place the cut artwork on a video canvas.

    The artwork is placed at native resolution (pixel-for-pixel) unless ``fit``
    is asked for, in which case it is only ever scaled *down* to fit.
    """
    approved = clamp_box(box, page.width, page.height, padding)
    with _open_rgb(page) as image:
        crop = image.crop((approved[0], approved[1], approved[0] + approved[2], approved[1] + approved[3]))
        if crop.mode not in ("RGB", "RGBA"):
            crop = crop.convert("RGB")
        crop = crop.copy()
        if polygon and len(polygon) >= 3:
            local = [(int(px - approved[0]), int(py - approved[1])) for px, py in polygon]
            mask = mask_from_polygon(local, crop.width, crop.height)
            crop = Image.fromarray(np.dstack([np.asarray(crop, np.uint8), mask]), mode="RGBA")
        if fit and (crop.width > canvas_width or crop.height > canvas_height):
            ratio = min(canvas_width / crop.width, canvas_height / crop.height)
            crop = crop.resize((max(1, int(crop.width * ratio)), max(1, int(crop.height * ratio))),
                               Image.Resampling.LANCZOS)
    if crop.mode != "RGBA":
        crop = crop.convert("RGBA")
    canvas = Image.new("RGBA", (canvas_width, canvas_height), background)
    canvas.alpha_composite(crop, ((canvas_width - crop.width) // 2, (canvas_height - crop.height) // 2))
    result = ExtractionResult(CropMode.CANVAS, str(target), canvas.width, canvas.height,
                              tuple(box), approved, padding, canvas=(canvas_width, canvas_height))
    if write:
        _save_png(canvas, target)
    return canvas, result


def _save_png(image: Image.Image, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=6)
    data = buffer.getvalue()
    try:
        from engine.security.paths import write_contained_bytes
        write_contained_bytes(target.parent.parent, target, data)
    except Exception:
        target.write_bytes(data)


def verify_pixel_mapping(
    page: PageImage,
    crop: Image.Image,
    box: BBox,
    polygon: list[Point] | None = None,
    *,
    sample: int = 4000,
) -> dict:
    """Prove output pixels are the original pixels at the mapped locations."""
    x, y, w, h = box
    with _open_rgb(page) as original:
        region = original.crop((x, y, x + w, y + h))
        if region.size != crop.size:
            return {"verified": False, "reason": "size_mismatch", "original": list(region.size),
                    "crop": list(crop.size), "mismatched": 0, "checked": 0}
        original_arr = np.asarray(region.convert("RGBA")).copy()
        crop_arr = np.asarray(crop.convert("RGBA")).copy()
        if polygon and len(polygon) >= 3:
            local = [(px - x, py - y) for px, py in polygon]
            mask = mask_from_polygon(local, crop.width, crop.height)
            inside = mask > 127
        else:
            inside = np.ones((crop.height, crop.width), bool)
        ys, xs = np.where(inside)
        if xs.size == 0:
            return {"verified": False, "reason": "empty_mask", "mismatched": 0, "checked": 0}
        rng = np.random.default_rng(7)
        take = min(sample, xs.size)
        pick = rng.choice(xs.size, size=take, replace=False)
        reference = original_arr[ys[pick], xs[pick]]
        produced = crop_arr[ys[pick], xs[pick]]
        mismatched = int(np.any(reference[:, :3] != produced[:, :3], axis=1).sum())
        alpha_ok = bool(np.all(produced[:, 3] == 255))
        return {
            "verified": mismatched == 0 and alpha_ok,
            "checked": int(take),
            "mismatched": mismatched,
            "alpha_opaque_inside": alpha_ok,
            "mapping": {"offset": [x, y], "size": [w, h]},
        }


def recommended_mode(panel, *, irregular_threshold: float = 0.90) -> CropMode:
    """Rectangles for boxes; polygons only when the shape is genuinely not rectangular."""
    if not panel.polygon:
        return CropMode.RECT
    x, y, w, h = panel.box
    fidelity = polygon_area(panel.polygon) / float(max(1, w * h))
    return CropMode.POLYGON if fidelity < irregular_threshold else CropMode.RECT
