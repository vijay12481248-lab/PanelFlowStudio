"""Adaptive overlapping tiling with global coordinate mapping.

The tiler never emits a panel boundary of its own: pieces of the same panel seen
by two overlapping tiles are joined back together, and a detection edge that
falls on a tile seam without gutter evidence is extended across the seam.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .geometry import iou
from .types import BBox, PanelCandidate
from .transforms import box_intersection, box_union


@dataclass(frozen=True)
class Tile:
    id: str
    x: int
    y: int
    width: int
    height: int

    @property
    def box(self) -> BBox:
        return (self.x, self.y, self.width, self.height)


@dataclass
class TilingPlan:
    width: int
    height: int
    tile_width: int
    tile_height: int
    overlap: int
    tiles: list[Tile] = field(default_factory=list)

    @property
    def seams_x(self) -> list[int]:
        return sorted({t.x for t in self.tiles if t.x > 0})

    @property
    def seams_y(self) -> list[int]:
        return sorted({t.y for t in self.tiles if t.y > 0})


def plan_tiles(width: int, height: int, max_tile: int, overlap: int) -> TilingPlan:
    """Cover ``width x height`` with overlapping tiles that fit a model window."""
    if width <= 0 or height <= 0:
        raise ValueError("tiling needs positive dimensions")
    max_tile = max(64, int(max_tile))
    overlap = max(0, min(int(overlap), max_tile // 2))
    tile_w = min(width, max_tile)
    tile_h = min(height, max_tile)

    def axis(length: int, size: int) -> list[int]:
        if size >= length:
            return [0]
        step = max(1, size - overlap)
        starts = list(range(0, max(1, length - size) + 1, step))
        if starts[-1] + size < length:
            starts.append(length - size)
        return starts

    tiles: list[Tile] = []
    for yi, y in enumerate(axis(height, tile_h)):
        for xi, x in enumerate(axis(width, tile_w)):
            tiles.append(Tile(f"t{yi}_{xi}", x, y, min(tile_w, width - x), min(tile_h, height - y)))
    return TilingPlan(width=width, height=height, tile_width=tile_w, tile_height=tile_h, overlap=overlap, tiles=tiles)


def tile_of_point(plan: TilingPlan, x: float, y: float) -> Tile:
    for tile in plan.tiles:
        if tile.x <= x <= tile.x + tile.width and tile.y <= y <= tile.y + tile.height:
            return tile
    return plan.tiles[-1]


def _on_seam_without_gutter(box: BBox, seam: int, tolerance: int = 2) -> bool:
    x, y, w, h = box
    return abs(x - seam) <= tolerance or abs(x + w - seam) <= tolerance


def merge_tiled_panels(
    panels: list[PanelCandidate],
    plan: TilingPlan,
    *,
    gutter_rows: set[int] | None = None,
    gutter_cols: set[int] | None = None,
    iou_threshold: float = 0.45,
) -> list[PanelCandidate]:
    """Fuse detections from overlapping tiles into global panels.

    Rules:
    * identical detections seen twice (IoU >= threshold) collapse to one;
    * a panel cut by a seam is joined with its neighbour when both pieces touch
      the same seam with a large shared span and there is no gutter there;
    * a panel edge that lands exactly on a seam without a gutter is extended to
      the neighbouring piece (never left as an artificial boundary).
    """
    gutter_rows = gutter_rows or set()
    gutter_cols = gutter_cols or set()
    panels = sorted(panels, key=lambda p: p.area, reverse=True)
    keep: list[PanelCandidate] = []

    def same_panel(a: PanelCandidate, b: PanelCandidate) -> bool:
        inter = box_intersection(a.box, b.box)
        if inter <= 0:
            return False
        union = a.area + b.area - inter
        return union > 0 and inter / union >= iou_threshold

    for candidate in panels:
        merged_into = None
        for existing in keep:
            if same_panel(candidate, existing):
                merged_into = existing
                break
        if merged_into is not None:
            merged_into.box = box_union(merged_into.box, candidate.box)
            merged_into.detection_confidence = max(merged_into.detection_confidence, candidate.detection_confidence)
            merged_into.evidence.setdefault("tiles", [])
            if candidate.source_tile not in merged_into.evidence["tiles"]:
                merged_into.evidence["tiles"].append(candidate.source_tile)
            continue
        keep.append(candidate)

    # Join pieces that share a seam; a seam with a gutter is a real boundary.
    changed = True
    while changed:
        changed = False
        for i in range(len(keep)):
            for j in range(i + 1, len(keep)):
                a, b = keep[i], keep[j]
                seam = _shared_vertical_seam(a.box, b.box, plan)
                if seam is not None and not _has_gutter(gutter_cols, seam):
                    keep[i] = _join(a, b, vertical=True)
                    keep.pop(j)
                    changed = True
                    break
                seam = _shared_horizontal_seam(a.box, b.box, plan)
                if seam is not None and not _has_gutter(gutter_rows, seam):
                    keep[i] = _join(a, b, vertical=False)
                    keep.pop(j)
                    changed = True
                    break
            if changed:
                break
    return resolve_conflicts(keep)


def resolve_conflicts(panels: list[PanelCandidate]) -> list[PanelCandidate]:
    """Drop fragments and over-merged boxes after tiled fusion.

    Two failure shapes are common when windows overlap: the same panel appears
    again as a fragment (a slice of the full box) and two neighbouring panels
    are reported once as one tall box plus their own boxes. Both are resolved
    without inventing pixels: a fragment is dropped because the full box keeps
    the artwork, and an over-merged box is dropped because its children cover
    the same artwork separately.
    """
    def contained(inner, outer) -> float:
        inter = box_intersection(inner, outer)
        area = max(1, inner[2] * inner[3])
        return inter / float(area)

    changed = True
    while changed:
        changed = False
        # 1. Identical duplicates (defensive: fusion normally removed them).
        for i in range(len(panels)):
            for j in range(i + 1, len(panels)):
                a, b = panels[i], panels[j]
                if iou(a.box, b.box) >= 0.55:
                    keep, drop = (a, j) if a.detection_confidence >= b.detection_confidence else (b, i)
                    panels.pop(drop)
                    changed = True
                    break
            if changed:
                break
        if changed:
            continue

        # 2. An over-merged box containing >=2 clearly separate panels.
        for i, big in enumerate(panels):
            children = []
            for j, other in enumerate(panels):
                if i == j:
                    continue
                if contained(other.box, big.box) >= 0.85 and other.area < big.area:
                    children.append(other)
            if len(children) >= 2:
                disjoint = all(
                    iou(a.box, b.box) < 0.15
                    for k, a in enumerate(children) for b in children[k + 1:]
                )
                combined = sum(child.area for child in children)
                if disjoint and combined >= 0.5 * big.area:
                    panels.pop(i)
                    changed = True
                    break
        if changed:
            continue

        # 3. A fragment that is a slice of a larger detection (not a small inset).
        for i, small in enumerate(panels):
            for j, big in enumerate(panels):
                if i == j or small.area >= big.area:
                    continue
                ratio = small.area / float(max(1, big.area))
                if contained(small.box, big.box) >= 0.92 and 0.22 <= ratio <= 0.60:
                    panels.pop(i)
                    changed = True
                    break
            if changed:
                break
    return panels


def split_at_gutters(panels: list[PanelCandidate], gutter_runs: list[tuple[int, int]],
                     page_width: int, min_piece: int = 320, min_ratio: float = 0.18) -> list[PanelCandidate]:
    """Split a merged detection at a strong full-width gutter.

    The model sometimes reports two stacked panels as one tall box. A gutter the
    classical profile is sure about (plain page background, full width) is a
    real boundary; both pieces keep their own pixels and the gutter is excluded.
    """
    out: list[PanelCandidate] = []
    for panel in panels:
        x, y, w, h = panel.box
        if w < 0.8 * page_width:
            out.append(panel)
            continue
        cuts = []
        for start, end in gutter_runs:
            if start <= y + 16 or end >= y + h - 16:
                continue
            if (start - y) < min_piece or (y + h - end) < min_piece:
                continue
            cuts.append((start, end))
        if not cuts:
            out.append(panel)
            continue
        cuts.sort()
        edges = []
        cursor = y
        for start, end in cuts:
            if start - cursor >= min_piece:
                edges.append((cursor, start))
            cursor = end
        if y + h - cursor >= min_piece:
            edges.append((cursor, y + h))
        if len(edges) < 2 or any((b - a) < min_ratio * h for a, b in edges):
            out.append(panel)
            continue
        for index, (top, bottom) in enumerate(edges):
            out.append(PanelCandidate(
                id=f"{panel.id}-s{index}", box=(x, top, w, bottom - top),
                detection_confidence=panel.detection_confidence,
                boundary_confidence=panel.boundary_confidence,
                panel_kind=panel.panel_kind, source_tile=panel.source_tile,
                detection_method=f"{panel.detection_method}+gutter-split",
                evidence={**panel.evidence, "split_from": panel.id}, crop_mode=panel.crop_mode,
            ))
    return out


def _has_gutter(gutters: set[int], seam: int) -> bool:
    return any(abs(seam - g) <= 3 for g in gutters)


def _shared_vertical_seam(a: BBox, b: BBox, plan: TilingPlan) -> int | None:
    for seam in plan.seams_x:
        a_left, a_right = a[0], a[0] + a[2]
        b_left, b_right = b[0], b[0] + b[2]
        if not ((abs(a_right - seam) <= 2 and abs(b_left - seam) <= 2)
                or (abs(b_right - seam) <= 2 and abs(a_left - seam) <= 2)):
            continue
        y_overlap = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
        if y_overlap >= 0.5 * min(a[3], b[3]):
            return seam
    return None


def _shared_horizontal_seam(a: BBox, b: BBox, plan: TilingPlan) -> int | None:
    for seam in plan.seams_y:
        a_bottom, b_bottom = a[1] + a[3], b[1] + b[3]
        if not ((abs(a_bottom - seam) <= 2 and abs(b[1] - seam) <= 2)
                or (abs(b_bottom - seam) <= 2 and abs(a[1] - seam) <= 2)):
            continue
        x_overlap = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
        if x_overlap >= 0.5 * min(a[2], b[2]):
            return seam
    return None


def _join(a: PanelCandidate, b: PanelCandidate, *, vertical: bool) -> PanelCandidate:
    joined = PanelCandidate(
        id=a.id,
        box=box_union(a.box, b.box),
        detection_confidence=max(a.detection_confidence, b.detection_confidence),
        boundary_confidence=min(a.boundary_confidence, b.boundary_confidence),
        panel_kind=a.panel_kind,
        source_tile=a.source_tile,
        detection_method=a.detection_method,
        evidence={**a.evidence, "joined_tiles": [a.source_tile, b.source_tile],
                  "joined": "vertical" if vertical else "horizontal"},
        crop_mode=a.crop_mode,
    )
    if a.polygon and b.polygon:
        joined.polygon = None
    return joined
