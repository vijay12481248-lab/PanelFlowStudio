"""Reading order as a layout graph, not a Y sort.

Rows are built from *vertical overlap*, so staggered and side-by-side panels in
one band are ordered horizontally instead of being interleaved by their top
edge. Panels that contain another panel come before it (an inset belongs to its
parent's beat). Vertical manhwa mode stays top-to-bottom with a left-to-right
tiebreak. Confidence is measured from genuine comparator ambiguities.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .types import PanelCandidate, ReadingMode
from .transforms import box_intersection


@dataclass
class OrderResult:
    order: list[str]
    confidence: float
    per_panel: dict[str, float] = field(default_factory=dict)
    groups: list[list[str]] = field(default_factory=list)
    reason: str = "layout-graph"


def _vertical_overlap(a, b) -> float:
    inter = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return inter / float(max(1, min(a[3], b[3])))


def _horizontal_overlap(a, b) -> float:
    inter = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    return inter / float(max(1, min(a[2], b[2])))


def _containment(inner, outer) -> float:
    inter = box_intersection(inner, outer)
    return inter / float(max(1, inner[2] * inner[3]))


def order_panels(
    panels: list[PanelCandidate],
    mode: ReadingMode | str = ReadingMode.VERTICAL,
    *,
    page_height: int,
    page_width: int,
    manual_order: list[str] | None = None,
) -> OrderResult:
    if not panels:
        return OrderResult(order=[], confidence=1.0, reason="empty")
    mode = ReadingMode(mode) if not isinstance(mode, ReadingMode) else mode
    by_id = {panel.id: panel for panel in panels}
    if mode is ReadingMode.CUSTOM:
        order = [pid for pid in (manual_order or []) if pid in by_id]
        order += [pid for pid in by_id if pid not in order]
        return OrderResult(order=order, confidence=1.0,
                           per_panel={pid: 1.0 for pid in order}, reason="manual")

    parents: dict[str, str] = {}
    for panel in panels:
        best, best_ratio = None, 0.0
        for other in panels:
            if other.id == panel.id:
                continue
            ratio = _containment(panel.box, other.box)
            if ratio > 0.85 and other.area > panel.area and ratio > best_ratio:
                best, best_ratio = other.id, ratio
        if best:
            parents[panel.id] = best

    roots = [p for p in panels if p.id not in parents]
    if not roots:
        roots = list(panels)

    groups = _row_groups(roots, page_height)
    reverse = mode is ReadingMode.RTL
    for group in groups:
        # A shared band reads left-to-right (right-to-left for manga); a tiny
        # difference in top edge must not reorder two side-by-side panels.
        group.sort(key=lambda pid: by_id[pid].box[0], reverse=reverse)

    ordered: list[str] = []
    for group in groups:
        for pid in group:
            ordered.append(pid)
            children = [p.id for p in panels if parents.get(p.id) == pid]
            children.sort(key=lambda cid: (by_id[cid].box[1], by_id[cid].box[0]))
            ordered.extend(children)

    seen = set(ordered)
    ordered += [p.id for p in sorted(panels, key=lambda p: (p.box[1], p.box[0])) if p.id not in seen]

    confidence, per_panel = _order_confidence(ordered, by_id, page_height, page_width, mode)
    return OrderResult(order=ordered, confidence=confidence, per_panel=per_panel,
                       groups=[[pid for pid in group] for group in groups])


def _row_groups(panels: list[PanelCandidate], page_height: int) -> list[list[str]]:
    """Group panels whose vertical ranges overlap heavily; a row is one beat."""
    ordered = sorted(panels, key=lambda p: (p.box[1], p.box[0]))
    groups: list[list[str]] = []
    reference: PanelCandidate | None = None
    for panel in ordered:
        if reference is not None and _vertical_overlap(reference.box, panel.box) >= 0.45:
            groups[-1].append(panel.id)
            # keep the reference as the tallest (most representative) panel
            if panel.box[3] > reference.box[3]:
                reference = panel
        else:
            groups.append([panel.id])
            reference = panel
    return groups


def _order_confidence(order: list[str], by_id: dict[str, PanelCandidate],
                      page_height: int, page_width: int, mode: ReadingMode) -> tuple[float, dict[str, float]]:
    if len(order) <= 1:
        return 1.0, {pid: 1.0 for pid in order}
    per_panel = {pid: 1.0 for pid in order}
    total, pairs = 0.0, 0
    gap_y = max(1.0, page_height * 0.02)
    gap_x = max(1.0, page_width * 0.02)
    for i, a_id in enumerate(order):
        for b_id in order[i + 1:]:
            a, b = by_id[a_id], by_id[b_id]
            pairs += 1
            if mode is ReadingMode.VERTICAL:
                clear = a.box[1] + a.box[3] <= b.box[1] + 2
                score = 1.0 if clear else (0.75 if a.box[1] <= b.box[1] else 0.2)
            else:
                voy = _vertical_overlap(a.box, b.box)
                same_row = voy >= 0.55
                if same_row:
                    score = 1.0 if abs(a.box[0] - b.box[0]) >= gap_x or a.box[2] != b.box[2] else 0.6
                elif a.box[1] + a.box[3] <= b.box[1] + gap_y:
                    score = 1.0
                elif a.box[1] >= b.box[1] + b.box[3] - gap_y:
                    score = 0.35
                else:
                    score = 0.6 if a.box[1] <= b.box[1] else 0.3
            total += score
            per_panel[a_id] = min(per_panel[a_id], score)
            per_panel[b_id] = min(per_panel[b_id], score)
    confidence = round(total / max(1, pairs), 4)
    return confidence, per_panel
