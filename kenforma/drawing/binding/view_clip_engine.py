"""Exact 2D drawing view crop, broken-view folding & detail-circle clipping.

Clips projected 2D drawing line segments against rectangular view crops,
broken-view gap folds, and circular detail views while strictly preserving
TNP ``entity_id`` provenance on every surviving or split segment.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

Vec2 = tuple[float, float]


@dataclass(frozen=True)
class ProjectedSegment2D:
    """2D projected drawing edge segment carrying its TNP entity provenance."""

    entity_id: str
    start_mm: Vec2
    end_mm: Vec2
    style: str = "visible"  # "visible" | "hidden" | "centerline"

    @property
    def length_mm(self) -> float:
        return math.hypot(self.end_mm[0] - self.start_mm[0], self.end_mm[1] - self.start_mm[1])


@dataclass(frozen=True)
class ViewClipResult:
    """Result of clipping or folding a projected 2D drawing view."""

    mode: str  # "rect_crop" | "detail_circle" | "broken_view"
    input_count: int
    output_count: int
    preserved_entity_ids: tuple[str, ...]
    segments: tuple[ProjectedSegment2D, ...]


def _clip_segment_liang_barsky(
    p0: Vec2,
    p1: Vec2,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> tuple[Vec2, Vec2] | None:
    """Exact Liang-Barsky parametric line-rectangle clipper."""
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    t0, t1 = 0.0, 1.0
    checks = (
        (-dx, p0[0] - xmin),
        (dx, xmax - p0[0]),
        (-dy, p0[1] - ymin),
        (dy, ymax - p0[1]),
    )
    for p, q in checks:
        if abs(p) <= 1e-12:
            if q < 0.0:
                return None
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return None
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return None
                if r < t1:
                    t1 = r
    if t1 < t0:
        return None
    a = (p0[0] + t0 * dx, p0[1] + t0 * dy)
    b = (p0[0] + t1 * dx, p0[1] + t1 * dy)
    return a, b


def clip_view_to_rect(
    segments: Sequence[ProjectedSegment2D],
    *,
    xmin_mm: float,
    ymin_mm: float,
    xmax_mm: float,
    ymax_mm: float,
    min_seg_len_mm: float = 1e-6,
) -> ViewClipResult:
    """Crop 2D projected view segments to a rectangular window, preserving TNP IDs."""
    out: list[ProjectedSegment2D] = []
    for seg in segments:
        clipped = _clip_segment_liang_barsky(
            seg.start_mm, seg.end_mm, xmin_mm, ymin_mm, xmax_mm, ymax_mm
        )
        if clipped is None:
            continue
        cand = ProjectedSegment2D(seg.entity_id, clipped[0], clipped[1], seg.style)
        if cand.length_mm >= min_seg_len_mm:
            out.append(cand)
    preserved = tuple(sorted({s.entity_id for s in out}))
    return ViewClipResult("rect_crop", len(segments), len(out), preserved, tuple(out))


def clip_view_to_detail_circle(
    segments: Sequence[ProjectedSegment2D],
    *,
    center_mm: Vec2,
    radius_mm: float,
    min_seg_len_mm: float = 1e-6,
) -> ViewClipResult:
    """Clip 2D projected segments to a circular detail view, preserving TNP IDs."""
    if radius_mm <= 0.0:
        raise ValueError(f"Detail circle radius must be positive, got {radius_mm}")
    cx, cy = center_mm
    r2 = float(radius_mm) * float(radius_mm)
    out: list[ProjectedSegment2D] = []

    for seg in segments:
        x0, y0 = seg.start_mm[0] - cx, seg.start_mm[1] - cy
        dx = seg.end_mm[0] - seg.start_mm[0]
        dy = seg.end_mm[1] - seg.start_mm[1]
        a = dx * dx + dy * dy
        if a <= 1e-18:
            continue
        b = 2.0 * (x0 * dx + y0 * dy)
        c = x0 * x0 + y0 * y0 - r2
        disc = b * b - 4.0 * a * c
        if disc < 0.0:
            continue
        sqrt_d = math.sqrt(max(0.0, disc))
        t_lo = max(0.0, (-b - sqrt_d) / (2.0 * a))
        t_hi = min(1.0, (-b + sqrt_d) / (2.0 * a))
        if t_hi <= t_lo:
            continue
        p_a = (seg.start_mm[0] + t_lo * dx, seg.start_mm[1] + t_lo * dy)
        p_b = (seg.start_mm[0] + t_hi * dx, seg.start_mm[1] + t_hi * dy)
        cand = ProjectedSegment2D(seg.entity_id, p_a, p_b, seg.style)
        if cand.length_mm >= min_seg_len_mm:
            out.append(cand)

    preserved = tuple(sorted({s.entity_id for s in out}))
    return ViewClipResult("detail_circle", len(segments), len(out), preserved, tuple(out))


def apply_broken_view_fold_x(
    segments: Sequence[ProjectedSegment2D],
    *,
    cut_xmin_mm: float,
    cut_xmax_mm: float,
    residual_gap_mm: float = 5.0,
    min_seg_len_mm: float = 1e-6,
) -> ViewClipResult:
    """Fold out a vertical strip [cut_xmin_mm, cut_xmax_mm] and shift right side left."""
    if cut_xmax_mm <= cut_xmin_mm:
        raise ValueError("cut_xmax_mm must exceed cut_xmin_mm")
    shift = (cut_xmax_mm - cut_xmin_mm) - float(residual_gap_mm)
    big = 1e9
    out: list[ProjectedSegment2D] = []

    for seg in segments:
        left = _clip_segment_liang_barsky(
            seg.start_mm, seg.end_mm, -big, -big, cut_xmin_mm, big
        )
        if left is not None:
            s_left = ProjectedSegment2D(seg.entity_id, left[0], left[1], seg.style)
            if s_left.length_mm >= min_seg_len_mm:
                out.append(s_left)

        right = _clip_segment_liang_barsky(
            seg.start_mm, seg.end_mm, cut_xmax_mm, -big, big, big
        )
        if right is not None:
            shifted_a = (right[0][0] - shift, right[0][1])
            shifted_b = (right[1][0] - shift, right[1][1])
            s_right = ProjectedSegment2D(seg.entity_id, shifted_a, shifted_b, seg.style)
            if s_right.length_mm >= min_seg_len_mm:
                out.append(s_right)

    preserved = tuple(sorted({s.entity_id for s in out}))
    return ViewClipResult("broken_view", len(segments), len(out), preserved, tuple(out))


__all__ = [
    "ProjectedSegment2D",
    "Vec2",
    "ViewClipResult",
    "apply_broken_view_fold_x",
    "clip_view_to_detail_circle",
    "clip_view_to_rect",
]
