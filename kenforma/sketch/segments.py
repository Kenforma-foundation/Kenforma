"""Sketch Segments tool: divide lines, arcs & circles into N equal segments or points."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.sketch._entities import SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.units import degree, mm


@dataclass(frozen=True)
class SegmentResult:
    """Result of dividing a sketch curve into equal-length segments or equidistant points."""

    source_kind: str
    source_name: str
    mode: str  # "segments" or "points"
    count: int
    points: tuple[SketchPoint, ...]
    segments: tuple[Any, ...]
    equal_constraints_added: int
    segment_length_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_kind": self.source_kind,
            "source_name": self.source_name,
            "mode": self.mode,
            "count": int(self.count),
            "point_names": [p.name for p in self.points],
            "segment_names": [s.name for s in self.segments],
            "equal_constraints_added": int(self.equal_constraints_added),
            "segment_length_mm": float(self.segment_length_mm),
        }


def _len_mm(val: Any) -> float:
    if hasattr(val, "to"):
        return float(val.to(mm).magnitude)
    return float(val) * 1000.0


def _ang_deg(val: Any) -> float:
    if hasattr(val, "to"):
        return float(val.to(degree).magnitude)
    return math.degrees(float(val))


def _pt_mm(pt: SketchPoint) -> tuple[float, float]:
    return (_len_mm(pt.x), _len_mm(pt.y))


def divide_line_segments(
    sketch: Any,
    line: SketchLine,
    count: int,
    *,
    mode: str = "segments",
    add_equal_constraints: bool = True,
) -> SegmentResult:
    """Divide a SketchLine into N equal-length lines or N-1 equidistant points."""
    if count < 2:
        raise ValueError("count must be >= 2")
    if mode not in ("segments", "points"):
        raise ValueError("mode must be 'segments' or 'points'")

    x0, y0 = _pt_mm(line.start)
    x1, y1 = _pt_mm(line.end)
    total_len = math.hypot(x1 - x0, y1 - y0)
    if total_len <= 1e-9:
        raise ValueError("Cannot divide a zero-length line")

    interior_pts: list[SketchPoint] = []
    for i in range(1, count):
        t = float(i) / float(count)
        px = x0 + t * (x1 - x0)
        py = y0 + t * (y1 - y0)
        interior_pts.append(sketch.point(px * mm, py * mm))

    created_segs: list[SketchLine] = []
    eq_added = 0
    if mode == "segments":
        chain = [line.start, *interior_pts, line.end]
        for i in range(count):
            created_segs.append(sketch.line(chain[i], chain[i + 1]))
        if add_equal_constraints and len(created_segs) >= 2:
            ref = created_segs[0]
            for seg in created_segs[1:]:
                sketch.constrain(sketch.equal(ref, seg))
                eq_added += 1

    return SegmentResult(
        source_kind="line",
        source_name=line.name,
        mode=mode,
        count=count,
        points=tuple(interior_pts),
        segments=tuple(created_segs),
        equal_constraints_added=eq_added,
        segment_length_mm=float(total_len / count),
    )


def divide_arc_segments(
    sketch: Any,
    arc: SketchArc,
    count: int,
    *,
    mode: str = "segments",
    add_equal_constraints: bool = True,
) -> SegmentResult:
    """Divide a SketchArc into N equal-sweep sub-arcs or N-1 equidistant points."""
    if count < 2:
        raise ValueError("count must be >= 2")
    if mode not in ("segments", "points"):
        raise ValueError("mode must be 'segments' or 'points'")

    cx, cy = _pt_mm(arc.center)
    r_mm = _len_mm(arc.radius)
    a0_deg = _ang_deg(arc.start_angle)
    sweep_deg = _ang_deg(arc.sweep_angle)
    if r_mm <= 1e-9 or abs(sweep_deg) <= 1e-9:
        raise ValueError("Cannot divide a degenerate arc")

    step_deg = sweep_deg / float(count)
    interior_pts: list[SketchPoint] = []
    for i in range(1, count):
        ang_rad = math.radians(a0_deg + i * step_deg)
        px = cx + r_mm * math.cos(ang_rad)
        py = cy + r_mm * math.sin(ang_rad)
        interior_pts.append(sketch.point(px * mm, py * mm))

    created_arcs: list[SketchArc] = []
    eq_added = 0
    if mode == "segments":
        for i in range(count):
            seg_arc = sketch.arc(
                arc.center,
                r_mm * mm,
                (a0_deg + i * step_deg) * degree,
                step_deg * degree,
            )
            created_arcs.append(seg_arc)
        if add_equal_constraints and len(created_arcs) >= 2:
            ref = created_arcs[0]
            for seg in created_arcs[1:]:
                sketch.constrain(sketch.equal(ref, seg))
                eq_added += 1

    seg_len_mm = abs(math.radians(step_deg)) * r_mm
    return SegmentResult(
        source_kind="arc",
        source_name=arc.name,
        mode=mode,
        count=count,
        points=tuple(interior_pts),
        segments=tuple(created_arcs),
        equal_constraints_added=eq_added,
        segment_length_mm=float(seg_len_mm),
    )


def divide_circle_segments(
    sketch: Any,
    circle: SketchCircle,
    count: int,
    *,
    mode: str = "segments",
    start_angle_deg: float = 0.0,
    add_equal_constraints: bool = True,
) -> SegmentResult:
    """Divide a SketchCircle into N equal arcs or N equidistant points around 360 deg."""
    if count < 2:
        raise ValueError("count must be >= 2")
    if mode not in ("segments", "points"):
        raise ValueError("mode must be 'segments' or 'points'")

    cx, cy = _pt_mm(circle.center)
    r_mm = _len_mm(circle.radius)
    if r_mm <= 1e-9:
        raise ValueError("Cannot divide a zero-radius circle")

    step_deg = 360.0 / float(count)
    div_pts: list[SketchPoint] = []
    for i in range(count):
        ang_rad = math.radians(start_angle_deg + i * step_deg)
        px = cx + r_mm * math.cos(ang_rad)
        py = cy + r_mm * math.sin(ang_rad)
        div_pts.append(sketch.point(px * mm, py * mm))

    created_arcs: list[SketchArc] = []
    eq_added = 0
    if mode == "segments":
        for i in range(count):
            seg_arc = sketch.arc(
                circle.center,
                r_mm * mm,
                (start_angle_deg + i * step_deg) * degree,
                step_deg * degree,
            )
            created_arcs.append(seg_arc)
        if add_equal_constraints and len(created_arcs) >= 2:
            ref = created_arcs[0]
            for seg in created_arcs[1:]:
                sketch.constrain(sketch.equal(ref, seg))
                eq_added += 1

    seg_len_mm = abs(math.radians(step_deg)) * r_mm
    return SegmentResult(
        source_kind="circle",
        source_name=circle.name,
        mode=mode,
        count=count,
        points=tuple(div_pts),
        segments=tuple(created_arcs),
        equal_constraints_added=eq_added,
        segment_length_mm=float(seg_len_mm),
    )


def sketch_segment(
    sketch: Any,
    entity: SketchLine | SketchArc | SketchCircle,
    count: int,
    *,
    mode: str = "segments",
    add_equal_constraints: bool = True,
) -> SegmentResult:
    """Unified dispatcher for dividing a SketchLine, SketchArc, or SketchCircle."""
    if isinstance(entity, SketchLine):
        return divide_line_segments(
            sketch, entity, count, mode=mode, add_equal_constraints=add_equal_constraints
        )
    if isinstance(entity, SketchArc):
        return divide_arc_segments(
            sketch, entity, count, mode=mode, add_equal_constraints=add_equal_constraints
        )
    if isinstance(entity, SketchCircle):
        return divide_circle_segments(
            sketch, entity, count, mode=mode, add_equal_constraints=add_equal_constraints
        )
    raise TypeError(f"Unsupported entity type for sketch_segment: {type(entity).__name__}")
