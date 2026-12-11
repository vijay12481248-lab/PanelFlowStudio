"""Independent QA: pixels decide, a detector score never approves a panel alone."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .detection.bubbles import bubble_integrity
from .geometry import box_area, containment, iou
from .reading_order import OrderResult
from .tiling import TilingPlan
from .transforms import box_intersection
from .types import (
    Bubble,
    CieSettings,
    PageQAReport,
    PanelCandidate,
    PanelKind,
    PanelQA,
    ReviewState,
)


@dataclass
class PanelEvidence:
    content_coverage: float
    edge_continuity: float
    cut_risk: float
    neighbor_overlap: float
    bubble_score: float
    duplicate: bool
    tile_continuity: float
    mean_luma: float = 128.0
    edge_density: float = 0.1
    bubble_coverage: float = 0.0
    art_share: float = 0.0


def _content_mask(gray: np.ndarray, tolerance: int = 12) -> np.ndarray:
    """Pixels that carry artwork/text relative to a smooth page background."""
    # A local background estimate from a heavily blurred copy follows gradients
    # (fades, coloured gutters) without treating them as artwork.
    background = cv2.medianBlur(gray, 31)
    deviation = np.abs(gray.astype(np.int16) - background.astype(np.int16))
    mask = (deviation > tolerance).astype(np.uint8)
    return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))


def validate_page(
    *,
    rgb: np.ndarray,
    panels: list[PanelCandidate],
    bubbles: list[Bubble],
    order: OrderResult,
    settings: CieSettings,
    tiling: TilingPlan | None = None,
    gutter_rows: list[tuple[int, int]] | None = None,
) -> PageQAReport:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    height, width = gray.shape
    content = _content_mask(gray)
    gutter_rows = gutter_rows or []

    duplicates = []
    for i, a in enumerate(panels):
        for b in panels[i + 1:]:
            if iou(a.box, b.box) >= settings.duplicate_iou:
                duplicates.append((a.id, b.id))

    reports: list[PanelQA] = []
    for panel in panels:
        evidence = _panel_evidence(panel, panels, bubbles, content, gray, height, width, settings, tiling)
        detection = panel.detection_confidence
        boundary = max(panel.boundary_confidence, evidence.edge_continuity)
        completeness = float(np.clip(1.0 - evidence.cut_risk, 0.0, 1.0))
        contamination = float(np.clip(evidence.neighbor_overlap, 0.0, 1.0))
        bubble_score = evidence.bubble_score
        order_score = order.per_panel.get(panel.id, order.confidence)
        duplicate = any(panel.id in pair for pair in duplicates)

        score = (
            0.18 * detection
            + 0.20 * boundary
            + 0.26 * completeness
            + 0.12 * (1.0 - contamination)
            + 0.10 * bubble_score
            + 0.09 * order_score
            + 0.05 * evidence.tile_continuity
        )
        reasons: list[str] = []
        state = ReviewState.AUTO_APPROVE
        flat_crop = evidence.mean_luma < 80 and evidence.edge_density < 0.02
        empty_crop = evidence.content_coverage < 0.02
        bubble_region = ((evidence.bubble_coverage >= 0.55 and evidence.art_share < 0.03)
                         or (evidence.mean_luma > 210 and evidence.bubble_coverage > 0.20
                             and evidence.art_share < 0.08))
        if detection < settings.review_min or completeness < 0.35 or panel.area < 4 or flat_crop or empty_crop or bubble_region:
            state = ReviewState.FAILED
            reasons.append("detection too weak, or the crop is a fade/gap/speech balloon, not a panel")
        else:
            if score < settings.auto_approve_min:
                state = ReviewState.REVIEW
                reasons.append("combined confidence below the auto-approval threshold")
            if completeness < settings.auto_approve_min_completeness:
                state = ReviewState.REVIEW
                reasons.append("artwork may continue past the boundary")
            if contamination > 0.18:
                state = ReviewState.REVIEW
                reasons.append("neighbouring panel artwork overlaps this crop")
            if bubble_score < 0.98:
                state = ReviewState.REVIEW
                reasons.append("a speech bubble crosses the boundary")
            if order_score < 0.6:
                state = ReviewState.REVIEW
                reasons.append("reading position is ambiguous")
            if duplicate:
                state = ReviewState.REVIEW
                reasons.append("duplicate detection")
            if evidence.cut_risk > 0.45:
                reasons.append("content continues across an unsupported edge")
            if state is ReviewState.AUTO_APPROVE:
                reasons.append("pixel checks passed")

        reports.append(PanelQA(
            panel_id=panel.id, state=state,
            detection_confidence=detection, boundary_quality=boundary,
            completeness=completeness, neighbor_contamination=contamination,
            bubble_integrity=bubble_score, duplicate=duplicate,
            order_confidence=order_score, tile_continuity=evidence.tile_continuity,
            reasons=reasons,
        ))

    uncovered = _uncovered_content(content, panels, gutter_rows)
    covered_area = sum(box_area(p.box) for p in panels)
    page_state = ReviewState.AUTO_APPROVE
    failed = sum(1 for r in reports if r.state is ReviewState.FAILED)
    if not panels or failed >= max(2, int(0.3 * len(reports))):
        page_state = ReviewState.FAILED
    elif failed or any(r.state is ReviewState.REVIEW for r in reports) or uncovered > 0.02:
        page_state = ReviewState.REVIEW

    metrics = {
        "panel_count": len(panels),
        "auto_approve": sum(1 for r in reports if r.state is ReviewState.AUTO_APPROVE),
        "review": sum(1 for r in reports if r.state is ReviewState.REVIEW),
        "failed": sum(1 for r in reports if r.state is ReviewState.FAILED),
        "duplicates": len(duplicates),
        "order_confidence": order.confidence,
        "uncovered_content": round(uncovered, 4),
        "gutter_rows": [list(run) for run in gutter_rows],
        "coverage_ratio": round(min(1.0, covered_area / float(max(1, width * height))), 4),
        "mean_completeness": round(float(np.mean([r.completeness for r in reports])) if reports else 0.0, 4),
    }
    notes = []
    if uncovered > 0.02:
        notes.append(f"{uncovered:.1%} of artwork is not inside any detected panel: add the missing panel")
    if duplicates:
        notes.append("duplicate detections were found; merge them before approving")
    return PageQAReport(page_id="", state=page_state, panels=reports,
                        duplicates=duplicates, metrics=metrics, notes=notes)


def _panel_evidence(
    panel: PanelCandidate,
    panels: list[PanelCandidate],
    bubbles: list[Bubble],
    content: np.ndarray,
    gray: np.ndarray,
    height: int,
    width: int,
    settings: CieSettings,
    tiling: TilingPlan | None,
) -> PanelEvidence:
    x, y, w, h = panel.box
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(width, x + w), min(height, y + h)
    panel_content = content[y0:y1, x0:x1]
    coverage = float(panel_content.mean()) if panel_content.size else 0.0
    panel_gray = gray[y0:y1, x0:x1]
    mean_luma = float(panel_gray.mean()) if panel_gray.size else 0.0
    edge_density = (float(np.abs(cv2.Sobel(panel_gray, cv2.CV_32F, 1, 0, ksize=3)).mean()) / 255.0
                    if panel_gray.size else 0.0)

    margin = max(2, int(min(width, height) * 0.006))
    risks = []
    supports = panel.evidence.get("side_support") or []
    for index, (strip, support) in enumerate((
        (content[y0:y1, max(0, x0 - margin):x0], supports[0] if len(supports) == 4 else 1.0),
        (content[y0:y1, x1:min(width, x1 + margin)], supports[1] if len(supports) == 4 else 1.0),
        (content[max(0, y0 - margin):y0, x0:x1], supports[2] if len(supports) == 4 else 1.0),
        (content[y1:min(height, y1 + margin), x0:x1], supports[3] if len(supports) == 4 else 1.0),
    )):
        if strip.size == 0:
            risks.append(0.0)
            continue
        density = float(strip.mean())
        # Content that continues outside a boundary with no gutter support is a
        # potential cut. Strong support (gutter / frame / page edge) is trusted.
        risks.append(max(0.0, density * (1.0 - float(support))))
    cut_risk = float(np.clip(max(risks) if risks else 0.0, 0.0, 1.0))
    edge_continuity = float(np.clip(1.0 - float(np.mean(risks) if risks else 0.0), 0.0, 1.0))

    neighbor_overlap = 0.0
    for other in panels:
        if other.id == panel.id:
            continue
        if other.panel_kind is PanelKind.INSET and containment(other.box, panel.box) > 0.9:
            continue
        inter = box_intersection(panel.box, other.box)
        if inter:
            neighbor_overlap += inter / float(max(1, panel.area))
    neighbor_overlap = min(1.0, neighbor_overlap)

    bubble_score = 1.0
    bubble_area = 0
    bubble_box = panel.evidence.get("extraction_box", panel.box)
    bubble_mask_local = np.zeros((max(1, y1 - y0), max(1, x1 - x0)), np.uint8)
    for bubble in bubbles:
        score = bubble_integrity(bubble, tuple(bubble_box))
        if score < bubble_score:
            bubble_score = score
        inter = box_intersection(panel.box, bubble.box)
        bubble_area += inter
        bx, by, bw, bh = bubble.box
        lx0, ly0 = max(0, bx - x0), max(0, by - y0)
        lx1, ly1 = min(bubble_mask_local.shape[1], bx + bw - x0), min(bubble_mask_local.shape[0], by + bh - y0)
        if lx1 > lx0 and ly1 > ly0:
            bubble_mask_local[ly0:ly1, lx0:lx1] = 255
    bubble_coverage = min(1.0, bubble_area / float(max(1, panel.area)))
    art_share = float((panel_content.astype(bool) & (bubble_mask_local == 0)).mean()) if panel_content.size else 0.0

    tile_continuity = 1.0
    if tiling is not None:
        seams_x = set(tiling.seams_x)
        seams_y = set(tiling.seams_y)
        crosses = any(x < sx < x + w for sx in seams_x) or any(y < sy < y + h for sy in seams_y)
        if crosses:
            tile_continuity = 1.0 if panel.evidence.get("joined") else 0.5

    return PanelEvidence(
        content_coverage=round(coverage, 4), edge_continuity=edge_continuity,
        cut_risk=cut_risk, neighbor_overlap=neighbor_overlap,
        bubble_score=bubble_score, duplicate=False, tile_continuity=tile_continuity,
        mean_luma=round(mean_luma, 2), edge_density=round(edge_density, 4),
        bubble_coverage=round(bubble_coverage, 4), art_share=round(art_share, 4),
    )


def _uncovered_content(content: np.ndarray, panels: list[PanelCandidate],
                       gutter_rows: list[tuple[int, int]]) -> float:
    covered = np.zeros_like(content)
    for panel in panels:
        x, y, w, h = panel.box
        covered[max(0, y):y + h, max(0, x):x + w] = 1
    for start, end in gutter_rows:
        covered[start:end, :] = 1
    height, width = content.shape
    # A couple of pixels of frame outside a predicted box is not missing artwork.
    margin = max(3, int(round(min(height, width) * 0.004)))
    covered = cv2.dilate(covered, np.ones((2 * margin + 1, 2 * margin + 1), np.uint8))
    uncovered_mask = (content & (1 - covered)).astype(np.uint8)
    total = float(content.sum())
    if total <= 0:
        return 0.0
    # Ignore thin border lines and specks; only real uncovered regions count.
    count, labels, stats, _ = cv2.connectedComponentsWithStats(uncovered_mask, connectivity=8)
    page_area = float(height * width)
    meaningful = 0
    for index in range(1, count):
        area = int(stats[index, cv2.CC_STAT_AREA])
        if area < max(24, 0.0004 * page_area):
            continue
        meaningful += area
    return meaningful / total


def summarise(report: PageQAReport) -> str:
    metrics = report.metrics
    return (f"{report.state.value}: {metrics.get('panel_count', 0)} panels, "
            f"{metrics.get('auto_approve', 0)} auto-approved, "
            f"{metrics.get('review', 0)} for review, "
            f"{metrics.get('failed', 0)} failed, "
            f"uncovered artwork {metrics.get('uncovered_content', 0):.1%}")
