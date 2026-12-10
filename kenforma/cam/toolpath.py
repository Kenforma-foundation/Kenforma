"""
kenforma.cam.toolpath
=====================
Pure-Python + NumPy 2.5D / 3-axis CAM toolpath generators, gouge verifier,
cycle-time estimator, and Fanuc/GRBL ISO G-code emitter.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
import pint

from kenforma.units import mm

_VALID_TOOL_TYPES = frozenset({'flat', 'ball', 'bullnose'})
_VALID_MOVE_KINDS = frozenset({'rapid', 'linear', 'plunge', 'retract'})
_VALID_CONTOUR_SIDES = frozenset({'outside', 'inside', 'on'})


def _require_length_mm(
    val, name: str, *, allow_zero: bool = True, allow_negative: bool = False,
) -> float:
    """Strictly require a finite Pint length Quantity and return millimetres."""
    if not isinstance(val, pint.Quantity):
        raise TypeError(f'{name} requires a Pint length Quantity (e.g. 6.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to(mm).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_negative and mag < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    if not allow_zero and mag <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return mag


def _require_pos_float(val, name: str) -> float:
    f = float(val)
    if not math.isfinite(f) or f <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return f


def _xy_mm(pt, name: str) -> tuple[float, float]:
    if isinstance(pt, (str, bytes)) or not hasattr(pt, '__iter__'):
        raise TypeError(f'{name} must be an (x, y) tuple of Pint length Quantities.')
    coords = list(pt)
    if len(coords) != 2:
        raise ValueError(f'{name} must have 2 coordinates, got {len(coords)}.')
    return (
        _require_length_mm(coords[0], f'{name}.x', allow_negative=True),
        _require_length_mm(coords[1], f'{name}.y', allow_negative=True),
    )


@dataclass(frozen=True)
class EndMillTool:
    """3-axis milling cutter specification with strict Pint length dimensions."""

    tool_type: str
    diameter: pint.Quantity
    flute_length: pint.Quantity
    flutes: int = 2
    corner_radius: Optional[pint.Quantity] = None
    tool_number: int = 1

    def __post_init__(self) -> None:
        if self.tool_type not in _VALID_TOOL_TYPES:
            raise ValueError(
                f'EndMillTool.tool_type must be one of {sorted(_VALID_TOOL_TYPES)}, '
                f'got {self.tool_type!r}.'
            )
        d_mm = _require_length_mm(self.diameter, 'EndMillTool.diameter', allow_zero=False)
        _require_length_mm(self.flute_length, 'EndMillTool.flute_length', allow_zero=False)
        if not isinstance(self.flutes, int) or isinstance(self.flutes, bool) or self.flutes < 1:
            raise ValueError(f'EndMillTool.flutes must be an integer >= 1, got {self.flutes!r}.')
        if not isinstance(self.tool_number, int) or isinstance(self.tool_number, bool) or self.tool_number < 1:
            raise ValueError(f'EndMillTool.tool_number must be >= 1, got {self.tool_number!r}.')
        if self.corner_radius is not None:
            cr = _require_length_mm(self.corner_radius, 'EndMillTool.corner_radius', allow_zero=False)
            if cr >= 0.5 * d_mm:
                raise ValueError('EndMillTool.corner_radius must be < diameter / 2.')

    @property
    def diameter_mm(self) -> float:
        return float(self.diameter.to(mm).magnitude)

    @property
    def radius_mm(self) -> float:
        return 0.5 * self.diameter_mm

    @property
    def flute_length_mm(self) -> float:
        return float(self.flute_length.to(mm).magnitude)


@dataclass(frozen=True)
class CuttingParams:
    """Feeds, speeds, stepdown/stepover, and clearance parameters."""

    spindle_rpm: float
    feed_rate_mm_min: float
    plunge_rate_mm_min: float
    stepdown: pint.Quantity
    stepover_ratio: float
    clearance_z: pint.Quantity
    stock_to_leave: pint.Quantity = 0.0 * mm
    rapid_rate_mm_min: float = 5000.0

    def __post_init__(self) -> None:
        _require_pos_float(self.spindle_rpm, 'CuttingParams.spindle_rpm')
        _require_pos_float(self.feed_rate_mm_min, 'CuttingParams.feed_rate_mm_min')
        _require_pos_float(self.plunge_rate_mm_min, 'CuttingParams.plunge_rate_mm_min')
        _require_pos_float(self.rapid_rate_mm_min, 'CuttingParams.rapid_rate_mm_min')
        _require_length_mm(self.stepdown, 'CuttingParams.stepdown', allow_zero=False)
        sr = float(self.stepover_ratio)
        if not math.isfinite(sr) or sr <= 0.0 or sr > 1.0:
            raise ValueError(
                f'CuttingParams.stepover_ratio must be in (0, 1], got {self.stepover_ratio!r}.'
            )
        _require_length_mm(self.clearance_z, 'CuttingParams.clearance_z', allow_negative=True)
        _require_length_mm(self.stock_to_leave, 'CuttingParams.stock_to_leave', allow_zero=True)

    @property
    def stepdown_mm(self) -> float:
        return float(self.stepdown.to(mm).magnitude)

    @property
    def clearance_z_mm(self) -> float:
        return float(self.clearance_z.to(mm).magnitude)

    @property
    def stock_to_leave_mm(self) -> float:
        return float(self.stock_to_leave.to(mm).magnitude)


@dataclass(frozen=True)
class ToolpathMove:
    """Single 3-axis toolpath motion command in millimetres."""

    kind: str
    x_mm: float
    y_mm: float
    z_mm: float
    feed_mm_min: Optional[float] = None

    def __post_init__(self) -> None:
        if self.kind not in _VALID_MOVE_KINDS:
            raise ValueError(f'Invalid ToolpathMove.kind: {self.kind!r}.')


@dataclass(frozen=True)
class ToolpathOperation:
    """Generated 2.5D / 3-axis machining operation."""

    name: str
    kind: str
    tool: EndMillTool
    params: CuttingParams
    moves: tuple[ToolpathMove, ...]
    target_z_mm: float
    floor_z_mm: float


def _z_levels(top_z_mm: float, floor_z_mm: float, stepdown_mm: float, clearance_z_mm: float) -> list[float]:
    if clearance_z_mm <= top_z_mm:
        raise ValueError(
            f'clearance_z ({clearance_z_mm:g} mm) must be above top_z ({top_z_mm:g} mm).'
        )
    if top_z_mm <= floor_z_mm + 1e-9:
        raise ValueError(
            f'top_z ({top_z_mm:g} mm) must be above effective floor_z ({floor_z_mm:g} mm).'
        )
    depth = top_z_mm - floor_z_mm
    n_passes = max(1, int(math.ceil(depth / stepdown_mm - 1e-9)))
    dz = depth / n_passes
    return [top_z_mm - dz * (i + 1) for i in range(n_passes)]


def generate_facing_toolpath(
    stock_x: pint.Quantity,
    stock_y: pint.Quantity,
    top_z: pint.Quantity,
    target_z: pint.Quantity,
    tool: EndMillTool,
    params: CuttingParams,
    *,
    name: str = 'Facing1',
) -> ToolpathOperation:
    """Generate bidirectional zigzag face-milling passes across ``[0, stock_x] x [0, stock_y]``."""
    sx = _require_length_mm(stock_x, 'stock_x', allow_zero=False)
    sy = _require_length_mm(stock_y, 'stock_y', allow_zero=False)
    z_top = _require_length_mm(top_z, 'top_z', allow_negative=True)
    z_tgt = _require_length_mm(target_z, 'target_z', allow_negative=True)
    z_floor = z_tgt + params.stock_to_leave_mm
    z_clr = params.clearance_z_mm
    levels = _z_levels(z_top, z_floor, params.stepdown_mm, z_clr)

    stepover = tool.diameter_mm * params.stepover_ratio
    overhang = tool.radius_mm
    x0, x1 = -overhang, sx + overhang
    y_vals = list(np.arange(0.0, sy + 1e-9, stepover))
    if not y_vals or abs(y_vals[-1] - sy) > 1e-6:
        y_vals.append(sy)

    moves: list[ToolpathMove] = []
    for z in levels:
        moves.append(ToolpathMove('rapid', x0, float(y_vals[0]), z_clr))
        moves.append(ToolpathMove('plunge', x0, float(y_vals[0]), z, params.plunge_rate_mm_min))
        for idx, y in enumerate(y_vals):
            yf = float(y)
            if idx % 2 == 0:
                if idx > 0:
                    moves.append(ToolpathMove('linear', x0, yf, z, params.feed_rate_mm_min))
                moves.append(ToolpathMove('linear', x1, yf, z, params.feed_rate_mm_min))
            else:
                moves.append(ToolpathMove('linear', x1, yf, z, params.feed_rate_mm_min))
                moves.append(ToolpathMove('linear', x0, yf, z, params.feed_rate_mm_min))
        last = moves[-1]
        moves.append(ToolpathMove('retract', last.x_mm, last.y_mm, z_clr))

    return ToolpathOperation(name, 'facing', tool, params, tuple(moves), z_tgt, z_floor)


def _offset_polygon_2d(pts: list[tuple[float, float]], offset_mm: float) -> list[tuple[float, float]]:
    """Miter-offset a simple closed 2D polygon by ``offset_mm`` (+ outward, - inward)."""
    if abs(offset_mm) <= 1e-12:
        return list(pts)
    n = len(pts)
    arr = np.asarray(pts, dtype=float)
    # Signed area (> 0 for CCW)
    x, y = arr[:, 0], arr[:, 1]
    area2 = float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    if abs(area2) <= 1e-12:
        raise ValueError('generate_contour_toolpath: polygon has zero area.')
    ccw = area2 > 0.0

    # Outward edge normals
    normals = []
    for i in range(n):
        p0, p1 = arr[i], arr[(i + 1) % n]
        e = p1 - p0
        el = float(np.linalg.norm(e))
        if el <= 1e-12:
            raise ValueError('generate_contour_toolpath: polygon contains degenerate edge.')
        t = e / el
        normals.append(np.array([t[1], -t[0]]) if ccw else np.array([-t[1], t[0]]))

    out: list[tuple[float, float]] = []
    for i in range(n):
        n_prev = normals[(i - 1) % n]
        n_curr = normals[i]
        bis = n_prev + n_curr
        denom = float(np.dot(bis, n_curr))
        if abs(denom) < 1e-6:
            shift = offset_mm * n_curr
        else:
            miter = bis / denom
            miter_len = float(np.linalg.norm(miter))
            if miter_len > 4.0:
                miter = miter * (4.0 / miter_len)
            shift = offset_mm * miter
        p = arr[i] + shift
        out.append((float(p[0]), float(p[1])))
    return out


def generate_contour_toolpath(
    polygon_xy: Sequence[tuple[pint.Quantity, pint.Quantity]],
    top_z: pint.Quantity,
    target_z: pint.Quantity,
    tool: EndMillTool,
    params: CuttingParams,
    *,
    side: str = 'outside',
    name: str = 'Contour1',
) -> ToolpathOperation:
    """Generate multi-depth perimeter contouring passes around ``polygon_xy``."""
    if side not in _VALID_CONTOUR_SIDES:
        raise ValueError(
            f'side must be one of {sorted(_VALID_CONTOUR_SIDES)}, got {side!r}.'
        )
    if len(polygon_xy) < 3:
        raise ValueError('generate_contour_toolpath requires at least 3 polygon vertices.')
    pts = [_xy_mm(pt, f'polygon_xy[{i}]') for i, pt in enumerate(polygon_xy)]

    z_top = _require_length_mm(top_z, 'top_z', allow_negative=True)
    z_tgt = _require_length_mm(target_z, 'target_z', allow_negative=True)
    z_floor = z_tgt + params.stock_to_leave_mm
    z_clr = params.clearance_z_mm
    levels = _z_levels(z_top, z_floor, params.stepdown_mm, z_clr)

    eff_offset = tool.radius_mm + params.stock_to_leave_mm
    signed_off = eff_offset if side == 'outside' else (-eff_offset if side == 'inside' else 0.0)
    loop = _offset_polygon_2d(pts, signed_off)

    moves: list[ToolpathMove] = []
    sx, sy = loop[0]
    for z in levels:
        moves.append(ToolpathMove('rapid', sx, sy, z_clr))
        moves.append(ToolpathMove('plunge', sx, sy, z, params.plunge_rate_mm_min))
        for vx, vy in loop[1:]:
            moves.append(ToolpathMove('linear', vx, vy, z, params.feed_rate_mm_min))
        moves.append(ToolpathMove('linear', sx, sy, z, params.feed_rate_mm_min))
        moves.append(ToolpathMove('retract', sx, sy, z_clr))

    return ToolpathOperation(name, 'contour', tool, params, tuple(moves), z_tgt, z_floor)


def generate_pocket_toolpath(
    rect_min_xy: tuple[pint.Quantity, pint.Quantity],
    rect_max_xy: tuple[pint.Quantity, pint.Quantity],
    top_z: pint.Quantity,
    target_z: pint.Quantity,
    tool: EndMillTool,
    params: CuttingParams,
    *,
    name: str = 'Pocket1',
) -> ToolpathOperation:
    """Generate stepdown + stepover rectangular pocket clearing with perimeter pass."""
    x_min, y_min = _xy_mm(rect_min_xy, 'rect_min_xy')
    x_max, y_max = _xy_mm(rect_max_xy, 'rect_max_xy')
    if x_max <= x_min or y_max <= y_min:
        raise ValueError('generate_pocket_toolpath: rect_max_xy must be > rect_min_xy.')

    inset = tool.radius_mm + params.stock_to_leave_mm
    ix0, ix1 = x_min + inset, x_max - inset
    iy0, iy1 = y_min + inset, y_max - inset
    if ix1 < ix0 - 1e-9 or iy1 < iy0 - 1e-9:
        raise ValueError(
            'generate_pocket_toolpath: tool diameter + stock_to_leave exceeds pocket bounds.'
        )

    z_top = _require_length_mm(top_z, 'top_z', allow_negative=True)
    z_tgt = _require_length_mm(target_z, 'target_z', allow_negative=True)
    z_floor = z_tgt + params.stock_to_leave_mm
    z_clr = params.clearance_z_mm
    levels = _z_levels(z_top, z_floor, params.stepdown_mm, z_clr)

    stepover = tool.diameter_mm * params.stepover_ratio
    y_rows = list(np.arange(iy0, iy1 + 1e-9, stepover))
    if not y_rows or abs(y_rows[-1] - iy1) > 1e-6:
        y_rows.append(iy1)

    moves: list[ToolpathMove] = []
    for z in levels:
        moves.append(ToolpathMove('rapid', ix0, float(y_rows[0]), z_clr))
        moves.append(ToolpathMove('plunge', ix0, float(y_rows[0]), z, params.plunge_rate_mm_min))
        for idx, y in enumerate(y_rows):
            yf = float(y)
            if idx % 2 == 0:
                if idx > 0:
                    moves.append(ToolpathMove('linear', ix0, yf, z, params.feed_rate_mm_min))
                moves.append(ToolpathMove('linear', ix1, yf, z, params.feed_rate_mm_min))
            else:
                moves.append(ToolpathMove('linear', ix1, yf, z, params.feed_rate_mm_min))
                moves.append(ToolpathMove('linear', ix0, yf, z, params.feed_rate_mm_min))
        # Clean perimeter finish pass
        for px, py in ((ix0, iy0), (ix1, iy0), (ix1, iy1), (ix0, iy1), (ix0, iy0)):
            moves.append(ToolpathMove('linear', px, py, z, params.feed_rate_mm_min))
        moves.append(ToolpathMove('retract', ix0, iy0, z_clr))

    return ToolpathOperation(name, 'pocket', tool, params, tuple(moves), z_tgt, z_floor)


def compute_cycle_time_s(op: ToolpathOperation) -> float:
    """Estimate total machining cycle time in seconds (rapid + plunge + cut)."""
    if len(op.moves) < 2:
        return 0.0
    total_min = 0.0
    for prev, curr in zip(op.moves, op.moves[1:]):
        dist_mm = math.dist(
            (prev.x_mm, prev.y_mm, prev.z_mm),
            (curr.x_mm, curr.y_mm, curr.z_mm),
        )
        if dist_mm <= 1e-12:
            continue
        if curr.kind in ('rapid', 'retract'):
            rate = op.params.rapid_rate_mm_min
        elif curr.kind == 'plunge':
            rate = curr.feed_mm_min or op.params.plunge_rate_mm_min
        else:
            rate = curr.feed_mm_min or op.params.feed_rate_mm_min
        total_min += dist_mm / rate
    return total_min * 60.0


def verify_gouge_free(
    op: ToolpathOperation,
    floor_z: pint.Quantity,
    *,
    tol_mm: float = 1e-4,
) -> bool:
    """Return ``True`` iff no cutting/plunge move penetrates below ``floor_z - tol_mm``."""
    floor_mm = _require_length_mm(floor_z, 'floor_z', allow_negative=True)
    for mv in op.moves:
        if mv.kind in ('linear', 'plunge') and mv.z_mm < floor_mm - tol_mm:
            return False
    return True


def emit_gcode(
    operations: ToolpathOperation | Sequence[ToolpathOperation],
    *,
    program_number: int = 1001,
    units: str = 'mm',
) -> str:
    """Emit deterministic Fanuc/GRBL ISO G-code for one or more operations."""
    if units not in ('mm', 'inch'):
        raise ValueError(f"emit_gcode: units must be 'mm' or 'inch', got {units!r}.")
    ops = [operations] if isinstance(operations, ToolpathOperation) else list(operations)
    if not ops:
        raise ValueError('emit_gcode requires at least one ToolpathOperation.')

    scale = 1.0 if units == 'mm' else (1.0 / 25.4)
    unit_code = 'G21' if units == 'mm' else 'G20'
    lines = [
        '%',
        f'O{int(program_number):04d}',
        f'{unit_code} G90 G17 G40 G49 G80',
    ]
    for op in ops:
        lines.append(f'(OP: {op.name} [{op.kind}])')
        lines.append(f'T{op.tool.tool_number} M06')
        lines.append(f'M03 S{int(round(op.params.spindle_rpm))}')
        for mv in op.moves:
            x = mv.x_mm * scale
            y = mv.y_mm * scale
            z = mv.z_mm * scale
            if mv.kind in ('rapid', 'retract'):
                lines.append(f'G00 X{x:.4f} Y{y:.4f} Z{z:.4f}')
            else:
                f_val = (mv.feed_mm_min or op.params.feed_rate_mm_min) * scale
                lines.append(f'G01 X{x:.4f} Y{y:.4f} Z{z:.4f} F{f_val:.2f}')
    lines.extend(['M05', 'M30', '%'])
    return '\n'.join(lines) + '\n'
