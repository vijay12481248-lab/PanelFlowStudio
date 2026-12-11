"""PanelFlow Comic Intelligence Engine (CIE).

Specialised panel detection, polygon/rectangle extraction, reading order and QA
for manhwa/webtoon and page-based comics. The engine is independent of the UI and
of the existing job manager; the pipeline reuses project panels so every existing
stage keeps working.
"""
from .extraction import (
    ExtractionResult,
    ExtractionSpec,
    extract_canvas,
    extract_polygon,
    extract_rect,
    recommended_mode,
    verify_pixel_mapping,
)
from .ingest import IngestError, PageImage, load_page, open_original
from .pipeline import (
    ENGINE_VERSION,
    StripPageInput,
    analyze_page,
    analyze_rgb,
    analyze_strip,
    detect_project,
    extract_candidate,
    persist_page,
)
from .reading_order import OrderResult, order_panels
from .tiling import TilingPlan, merge_tiled_panels, plan_tiles
from .types import (
    ApprovalState,
    CropMode,
    CieSettings,
    PageAnalysis,
    PageQAReport,
    PanelCandidate,
    PanelKind,
    PanelQA,
    ReadingMode,
    ReviewState,
)
from .validation import summarise, validate_page

__all__ = [
    "ENGINE_VERSION", "ApprovalState", "CieSettings", "CropMode", "ExtractionResult",
    "ExtractionSpec", "IngestError", "OrderResult", "PageAnalysis", "PageImage",
    "PageQAReport", "PanelCandidate", "PanelKind", "PanelQA", "ReadingMode",
    "ReviewState", "StripPageInput", "TilingPlan", "analyze_page", "analyze_rgb",
    "analyze_strip", "detect_project", "extract_candidate", "extract_canvas",
    "extract_polygon", "extract_rect", "load_page", "merge_tiled_panels",
    "open_original", "order_panels", "persist_page", "plan_tiles",
    "recommended_mode", "summarise", "validate_page", "verify_pixel_mapping",
]
