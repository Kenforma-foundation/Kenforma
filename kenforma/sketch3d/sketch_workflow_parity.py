"""Rapid-sketch line<->tangent-arc, Make Path / Jog Line & 3D Sketch triad/relations (Sprint 108 Track 1).

Closes the remaining 2D/3D sketch workflow Partial parity rows:
1. ``RapidSketchSession``: deterministic line <-> tangent-arc state machine
   maintaining exact G1 tangency at every line-to-arc and arc-to-line junction.
2. ``build_sketch_path`` & ``insert_jog_line``: continuous parametric path
   chain builder and perpendicular jog-line splitter.
3. ``TriadHandle3D`` & ``evaluate_3d_relations``: 3D sketch triad plane/axis
   handle navigation plus residuals for ``on_plane``, ``on_cylinder``,
   ``along_axis``, ``equal_length``, and ``symmetric_plane``.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class SketchPathSegment:
    """Line or tangent-arc segment inside a rapid-sketch chain or Make Path."""

    kind: str
    start_xy_mm: tuple[float, float]
    end_xy_mm: tuple[float, float]
    length_mm: float
    end_tangent: tuple[float, float]
    center_xy_mm: tuple[float, float] | None = None
    radius_mm: float | None = None
    sweep_deg: float = 0.0


@dataclass(frozen=True)
class SketchPathSummary:
    """Continuous parametric path built by ``make_path``."""

    n_segments: int
    total_length_mm: float
    is_closed: bool
    is_g1_continuous: bool
    max_tangent_jump_deg: float
    segments: tuple[SketchPathSegment, ...]


class RapidSketchSession:
    """Interactive line <-> tangent-arc state machine (SolidWorks Rapid Sketch)."""

    def __init__(self, start_xy_mm: tuple[float, float] = (0.0, 0.0)) -> None:
        self._cursor = (float(start_xy_mm[0]), float(start_xy_mm[1]))
        self._tangent: tuple[float, float] | None = None
        self._mode = 'line'
        self._segments: list[SketchPathSegment] = []

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def cursor(self) -> tuple[float, float]:
        return self._cursor

    @property
    def segments(self) -> tuple[SketchPathSegment, ...]:
        return tuple(self._segments)

    def toggle_tangent_arc(self) -> str:
        """Switch between line mode and tangent-arc mode (requires existing tangent)."""
        if self._mode == 'line':
            if self._tangent is None:
                raise ValueError('Cannot enter tangent_arc mode before drawing at least one segment')
            self._mode = 'tangent_arc'
        else:
            self._mode = 'line'
        return self._mode

    def add_line_to(self, end_xy_mm: tuple[float, float]) -> SketchPathSegment:
        """Append a straight line segment from current cursor to ``end_xy_mm``."""
        x0, y0 = self._cursor
        x1, y1 = float(end_xy_mm[0]), float(end_xy_mm[1])
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-9:
            raise ValueError('Zero-length line segment')
        tx, ty = (x1 - x0) / length, (y1 - y0) / length
        seg = SketchPathSegment(
            kind='line',
            start_xy_mm=(x0, y0),
            end_xy_mm=(x1, y1),
            length_mm=length,
            end_tangent=(tx, ty),
        )
        self._segments.append(seg)
        self._cursor = (x1, y1)
        self._tangent = (tx, ty)
        self._mode = 'line'
        return seg

    def add_tangent_arc(self, radius_mm: float, sweep_deg: float) -> SketchPathSegment:
        """Append a G1-tangent circular arc (+sweep = CCW left turn, -sweep = CW right turn)."""
        if self._tangent is None:
            raise ValueError('Tangent arc requires a preceding segment tangent')
        if radius_mm <= 0.0 or abs(sweep_deg) < 1e-6 or abs(sweep_deg) >= 360.0:
            raise ValueError('Require radius_mm > 0 and 0 < |sweep_deg| < 360')

        x0, y0 = self._cursor
        tx, ty = self._tangent
        sign = 1.0 if sweep_deg > 0.0 else -1.0
        # Normal pointing toward arc center: left (+1) = (-ty, tx), right (-1) = (ty, -tx)
        nx, ny = -sign * ty, sign * tx
        cx, cy = x0 + radius_mm * nx, y0 + radius_mm * ny

        ang0 = math.atan2(y0 - cy, x0 - cx)
        sweep_rad = math.radians(sweep_deg)
        ang1 = ang0 + sweep_rad
        x1 = cx + radius_mm * math.cos(ang1)
        y1 = cy + radius_mm * math.sin(ang1)

        # End tangent is rotated by sweep_rad from start tangent
        cs, sn = math.cos(sweep_rad), math.sin(sweep_rad)
        etx = tx * cs - ty * sn
        ety = tx * sn + ty * cs
        arc_len = radius_mm * abs(sweep_rad)

        seg = SketchPathSegment(
            kind='tangent_arc',
            start_xy_mm=(x0, y0),
            end_xy_mm=(x1, y1),
            length_mm=arc_len,
            end_tangent=(etx, ety),
            center_xy_mm=(cx, cy),
            radius_mm=radius_mm,
            sweep_deg=sweep_deg,
        )
        self._segments.append(seg)
        self._cursor = (x1, y1)
        self._tangent = (etx, ety)
        # SolidWorks auto-returns to line mode after placing a tangent arc
        self._mode = 'line'
        return seg


def build_sketch_path(segments: Sequence[SketchPathSegment], *, tol_mm: float = 1e-4) -> SketchPathSummary:
    """Validate and summarize a continuous parametric ``make_path`` chain."""
    if not segments:
        raise ValueError('segments must be non-empty')
    max_jump = 0.0
    for i in range(len(segments) - 1):
        a, b = segments[i], segments[i + 1]
        gap = math.hypot(a.end_xy_mm[0] - b.start_xy_mm[0], a.end_xy_mm[1] - b.start_xy_mm[1])
        if gap > tol_mm:
            raise ValueError(f'Disconnected path between segments {i} and {i + 1}: gap={gap:.4f} mm')
        # Compute start tangent of segment b
        if b.kind == 'line':
            b_t0 = b.end_tangent
        else:
            sw = math.radians(b.sweep_deg)
            cs, sn = math.cos(-sw), math.sin(-sw)
            b_t0 = (b.end_tangent[0] * cs - b.end_tangent[1] * sn, b.end_tangent[0] * sn + b.end_tangent[1] * cs)
        dot = max(-1.0, min(1.0, a.end_tangent[0] * b_t0[0] + a.end_tangent[1] * b_t0[1]))
        jump = math.degrees(math.acos(dot))
        max_jump = max(max_jump, jump)

    close_gap = math.hypot(
        segments[-1].end_xy_mm[0] - segments[0].start_xy_mm[0],
        segments[-1].end_xy_mm[1] - segments[0].start_xy_mm[1],
    )
    return SketchPathSummary(
        n_segments=len(segments),
        total_length_mm=sum(s.length_mm for s in segments),
        is_closed=(close_gap <= tol_mm),
        is_g1_continuous=(max_jump < 1e-3),
        max_tangent_jump_deg=max_jump,
        segments=tuple(segments),
    )


def insert_jog_line(
    p0: tuple[float, float],
    p1: tuple[float, float],
    *,
    jog_start_frac: float = 0.35,
    jog_width_frac: float = 0.30,
    jog_offset_mm: float = 12.0,
) -> tuple[tuple[float, float], ...]:
    """Split straight line ``p0 -> p1`` with a perpendicular step/jog detour."""
    if not (0.05 < jog_start_frac < 0.90) or jog_width_frac <= 0.0 or jog_start_frac + jog_width_frac >= 0.98:
        raise ValueError('Invalid jog_start_frac / jog_width_frac inside (0, 1)')
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    seg_len = math.hypot(dx, dy)
    if seg_len < 1e-6:
        raise ValueError('Zero-length base line for jog_line')
    nx, ny = -dy / seg_len, dx / seg_len
    f0 = jog_start_frac
    f1 = jog_start_frac + jog_width_frac
    a = (p0[0] + f0 * dx, p0[1] + f0 * dy)
    b = (a[0] + jog_offset_mm * nx, a[1] + jog_offset_mm * ny)
    c = (p0[0] + f1 * dx + jog_offset_mm * nx, p0[1] + f1 * dy + jog_offset_mm * ny)
    d = (p0[0] + f1 * dx, p0[1] + f1 * dy)
    return (p0, a, b, c, d, p1)


class TriadHandle3D:
    """3D Sketch triad space-handle controller (Tab plane switching & constrained deltas)."""

    _PLANES = ('XY', 'YZ', 'XZ')

    def __init__(self, origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0), active_plane: str = 'XY') -> None:
        if active_plane not in self._PLANES:
            raise ValueError(f'active_plane must be one of {self._PLANES}')
        self._pos = list(float(c) for c in origin_mm)
        self._plane_idx = self._PLANES.index(active_plane)

    @property
    def position_mm(self) -> tuple[float, float, float]:
        return (self._pos[0], self._pos[1], self._pos[2])

    @property
    def active_plane(self) -> str:
        return self._PLANES[self._plane_idx]

    def cycle_plane(self) -> str:
        """Tab-cycle active 3D sketch triad plane: XY -> YZ -> XZ -> XY."""
        self._plane_idx = (self._plane_idx + 1) % len(self._PLANES)
        return self.active_plane

    def drag_in_plane(self, du_mm: float, dv_mm: float) -> tuple[float, float, float]:
        """Translate the 3D sketch cursor strictly within the active triad plane."""
        pl = self.active_plane
        if pl == 'XY':
            self._pos[0] += du_mm
            self._pos[1] += dv_mm
        elif pl == 'YZ':
            self._pos[1] += du_mm
            self._pos[2] += dv_mm
        else:  # XZ
            self._pos[0] += du_mm
            self._pos[2] += dv_mm
        return self.position_mm


@dataclass(frozen=True)
class Relation3DResidual:
    """Evaluated residual for a 3D sketch geometric relation."""

    relation_kind: str
    residual_mm: float
    satisfied: bool


def evaluate_3d_relation(
    kind: str,
    points: Sequence[tuple[float, float, float]],
    *,
    plane_origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    plane_normal: tuple[float, float, float] = (0.0, 0.0, 1.0),
    cylinder_radius_mm: float = 25.0,
    axis_dir: tuple[float, float, float] = (1.0, 0.0, 0.0),
    tol_mm: float = 1e-4,
) -> Relation3DResidual:
    """Evaluate 3D sketch relation residual (on_plane, on_cylinder, along_axis, equal_length, symmetric_plane)."""
    if kind == 'on_plane':
        p = points[0]
        n_len = math.sqrt(sum(c * c for c in plane_normal))
        res = abs(sum((p[i] - plane_origin[i]) * plane_normal[i] for i in range(3))) / max(n_len, 1e-12)
    elif kind == 'on_cylinder':
        p = points[0]
        r_act = math.hypot(p[0] - plane_origin[0], p[1] - plane_origin[1])
        res = abs(r_act - cylinder_radius_mm)
    elif kind == 'along_axis':
        p0, p1 = points[0], points[1]
        v = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        v_len = math.sqrt(sum(c * c for c in v))
        a_len = math.sqrt(sum(c * c for c in axis_dir))
        cross = (
            v[1] * axis_dir[2] - v[2] * axis_dir[1],
            v[2] * axis_dir[0] - v[0] * axis_dir[2],
            v[0] * axis_dir[1] - v[1] * axis_dir[0],
        )
        res = math.sqrt(sum(c * c for c in cross)) / max(a_len * max(v_len, 1e-12), 1e-12)
    elif kind == 'equal_length':
        p0, p1, p2, p3 = points[0], points[1], points[2], points[3]
        l1 = math.sqrt(sum((p1[i] - p0[i]) ** 2 for i in range(3)))
        l2 = math.sqrt(sum((p3[i] - p2[i]) ** 2 for i in range(3)))
        res = abs(l1 - l2)
    elif kind == 'symmetric_plane':
        p0, p1 = points[0], points[1]
        n_len = math.sqrt(sum(c * c for c in plane_normal))
        n = tuple(c / max(n_len, 1e-12) for c in plane_normal)
        d0 = sum((p0[i] - plane_origin[i]) * n[i] for i in range(3))
        reflected = tuple(p0[i] - 2.0 * d0 * n[i] for i in range(3))
        res = math.sqrt(sum((p1[i] - reflected[i]) ** 2 for i in range(3)))
    else:
        raise ValueError(f'Unsupported 3D relation kind {kind!r}')

    return Relation3DResidual(relation_kind=kind, residual_mm=res, satisfied=(res <= tol_mm))
