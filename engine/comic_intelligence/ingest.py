"""Image ingestion: original bytes are never modified, previews are separate.

Supported: PNG, JPG/JPEG, WebP. Extremely tall webtoon strips are normalized
through a downscaled analysis raster whose mapping back to the original is exact
(`Transform`); the analysis raster is only a preview and is never used as a crop
source.
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .transforms import fit_transform
from .types import Transform


SUPPORTED_FORMATS = {"PNG", "JPEG", "WEBP"}


class IngestError(ValueError):
    pass


@dataclass
class PageImage:
    path: Path
    original_bytes: bytes
    digest: str
    container_format: str
    original_width: int
    original_height: int
    width: int                     # after EXIF orientation
    height: int                    # after EXIF orientation
    orientation_applied: int
    analysis: np.ndarray           # RGB uint8 preview used for detection
    transform: Transform

    @property
    def shape(self) -> tuple[int, int]:
        return (self.height, self.width)


def read_page_bytes(path: Path | str, root: Path | str | None = None) -> bytes:
    """Read the page file without altering it. ``root`` enables the containment check."""
    page_path = Path(path)
    if root is not None:
        try:
            from engine.security.paths import read_contained_bytes
            return read_contained_bytes(Path(root), page_path)
        except ImportError:  # pragma: no cover - engine security is always present in the app
            pass
    if not page_path.is_file():
        raise IngestError(f"page image not found: {page_path}")
    return page_path.read_bytes()


def load_page(path: Path | str, *, root: Path | str | None = None, max_analysis_side: int = 4096) -> PageImage:
    page_path = Path(path)
    original = read_page_bytes(page_path, root)
    if not original:
        raise IngestError(f"empty page image: {page_path}")
    try:
        with Image.open(io.BytesIO(original)) as probe:
            fmt = (probe.format or "").upper()
            if fmt not in SUPPORTED_FORMATS:
                raise IngestError(f"unsupported image format {fmt or 'unknown'} for {page_path.name}")
            original_width, original_height = probe.size
            probe.load()
    except IngestError:
        raise
    except Exception as error:
        raise IngestError(f"cannot decode page image {page_path.name}: {error}") from error

    if original_width <= 0 or original_height <= 0:
        raise IngestError(f"page image has no pixels: {page_path.name}")

    with Image.open(io.BytesIO(original)) as image:
        oriented = ImageOps.exif_transpose(image)
        orientation_applied = 1
        try:
            orientation_applied = int(image.getexif().get(0x0112, 1) or 1)
        except Exception:
            orientation_applied = 1
        if oriented.mode not in ("RGB", "RGBA", "L"):
            oriented = oriented.convert("RGB")
        width, height = oriented.size
        transform, out_w, out_h = fit_transform(width, height, max(1, int(max_analysis_side)))
        if (out_w, out_h) != (width, height):
            preview = oriented.convert("RGB").resize((out_w, out_h), Image.Resampling.BOX)
        elif oriented.mode == "L":
            preview = oriented.convert("RGB")
        else:
            preview = oriented.convert("RGB")
        analysis = np.asarray(preview, dtype=np.uint8).copy()

    return PageImage(
        path=page_path,
        original_bytes=original,
        digest=hashlib.sha256(original).hexdigest(),
        container_format=fmt,
        original_width=original_width,
        original_height=original_height,
        width=width,
        height=height,
        orientation_applied=orientation_applied,
        analysis=analysis,
        transform=transform,
    )


def open_original(image: PageImage) -> Image.Image:
    """Open the untouched original pixels (EXIF oriented, as the browser shows them)."""
    with Image.open(io.BytesIO(image.original_bytes)) as handle:
        oriented = ImageOps.exif_transpose(handle)
        oriented.load()
        return oriented.copy()


def preview_png(image: PageImage) -> bytes:
    """A small PNG preview kept separate from the original (JobManager/reviewer use)."""
    buffer = io.BytesIO()
    Image.fromarray(image.analysis, mode="RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
