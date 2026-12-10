"""
kenforma.cam.surface_finishing
==============================
3-axis ball-endmill surface finishing, exact scallop-height stepover
math, gouge-free drop-cutter raster passes, and rest-machining detection.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
import pint

from kenforma.cam.toolpath import (
    CuttingParams,
    EndMillTool,
    ToolpathMove,
    ToolpathOperation,
    _require_length_mm,
    compute_cycle_time_s,
    emit_gcode,
)
from kenforma.units import mm


def compute_scallop_height(
    ball_radius: pint.Quantity,
    stepover: pint.Quantity,
) -> pint.Quantity:
    """Exact ball-endmill cusp height ``h = R - sqrt(R^2 - (s/2)^2)``."""
    r = _require_length_mm(ball_radius, 'ball_radius', allow_zero=False)
    s = _require_length_mm(stepover, 'stepover', allow_zero=False)
    if s > 2.0 * r + 1e-12:
        raise ValueError(
            f'stepover ({s:g} mm) cannot exceed ball diameter ({2.0 * r:g} mm).'
        )
    half_s = min(0.5 * s, r)
    h = r - math.sqrt(max(0.0, r * r - half_s * half_s))
    return h * mm


def compute_scallop_stepover(
    ball_radius: pint.Quantity,
    target_scallop_height: pint.Quantity,
) -> pint.Quantity:
    """Exact ball-endmill stepover ``s = 2 * sqrt(2*R*h - h^2)`` for target cusp ``h``."""
    r = _require_length_mm(ball_radius, 'ball_radius', allow_zero=False)
    h = _require_length_mm(target_scallop_height, 'target_scallop_height', allow_zero=False)
    if h > r + 1e-12:
        raise ValueError(
            f'target_scallop_height ({h:g} mm) cannot exceed ball_radius ({r:g} mm).'
        )
    h_clamped = min(h, r)
    s = 2.0 * math.sqrt(max(0.0, 2.0 * r * h_clamped - h_clamped * h_clamped))
    return s * mm


def _drop_cutter_tip_z(
    x: float,
    y: float,
    xs: np.ndarray,
    ys: np.ndarray,
    z_grid: np.ndarray,
    ball_r: float,
    stock_to_leave: float = 0.0,
) -> float:
    """Gouge-free ball-tip Z at ``(x, y)`` via exact spherical drop-cutter contact."""
    r_eff = ball_r + stock_to_leave
    # Bilinear baseline at (x, y) so flat/sparse grids never under-sample
    ix = int(np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2))
    iy = int(np.clip(np.searchsorted(ys, y) - 1, 0, len(ys) - 2))
    tx = float(np.clip((x - xs[ix]) / max(xs[ix + 1] - xs[ix], 1e-12), 0.0, 1.0))
    ty = float(np.clip((y - ys[iy]) / max(ys[iy + 1] - ys[iy], 1e-12), 0.0, 1.0))
    z_interp = (
        (1.0 - tx) * (1.0 - ty) * z_grid[iy, ix]
        + tx * (1.0 - ty) * z_grid[iy, ix + 1]
        + (1.0 - tx) * ty * z_grid[iy + 1, ix]
        + tx * ty * z_grid[iy + 1, ix + 1]
    )
    z_center_max = float(z_interp) + r_eff

    # Check all grid samples within horizontal footprint r_eff
    x_mask = np.abs(xs - x) <= r_eff + 1e-12
    y_mask = np.abs(ys - y) <= r_eff + 1e-12
    if np.any(x_mask) and np.any(y_mask):
        sub_x = xs[x_mask]
        sub_y = ys[y_mask]
        sub_z = z_grid[np.ix_(y_mask, x_mask)]
        dx2 = (sub_x[None, :] - x) ** 2
        dy2 = (sub_y[:, None] - y) ** 2
        r2 = dx2 + dy2
        inside = r2 <= r_eff * r_eff + 1e-12
        if np.any(inside):
            dz_sphere = np.sqrt(np.maximum(0.0, r_eff * r_eff - r2[inside]))
            z_center_max = max(z_center_max, float(np.max(sub_z[inside] + dz_sphere)))

    return z_center_max - ball_r


def _validate_grid(
    z_grid: Sequence[Sequence[float]] | np.ndarray,
    x_coords_mm: Sequence[float] | np.ndarray,
    y_coords_mm: Sequence[float] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    zg = np.asarray(z_grid, dtype=float)
    xs = np.asarray(x_coords_mm, dtype=float)
    ys = np.asarray(y_coords_mm, dtype=float)
    if zg.ndim != 2 or xs.ndim != 1 or ys.ndim != 1:
        raise ValueError('z_grid must be 2D and x_coords_mm/y_coords_mm must be 1D.')
    if len(xs) < 2 or len(ys) < 2 or zg.shape != (len(ys), len(xs)):
        raise ValueError(
            f'z_grid shape {zg.shape} must match (len(y), len(x)) = ({len(ys)}, {len(xs)}).'
        )
    if not (np.all(np.isfinite(zg)) and np.all(np.isfinite(xs)) and np.all(np.isfinite(ys))):
        raise ValueError('Heightfield and coordinates must be finite.')
    if np.any(np.diff(xs) <= 0.0) or np.any(np.diff(ys) <= 0.0):
        raise ValueError('x_coords_mm and y_coords_mm must be strictly increasing.')
    return zg, xs, ys


@dataclass(frozen=True)
class SurfaceFinishingResult:
    """3-axis ball-endmill raster surface finishing result."""

    operation: ToolpathOperation
    stepover_mm: float
    max_scallop_mm: float
    pass_count: int
    cycle_time_s: float
    gcode: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            'operation_name': self.operation.name,
            'pass_count': self.pass_count,
            'move_count': len(self.operation.moves),
            'stepover_mm': self.stepover_mm,
            'max_scallop_mm': self.max_scallop_mm,
            'cycle_time_s': self.cycle_time_s,
            'has_gcode': self.gcode is not None,
        }


def generate_3axis_raster_finishing(
    z_grid: Sequence[Sequence[float]] | np.ndarray,
    x_coords_mm: Sequence[float] | np.ndarray,
    y_coords_mm: Sequence[float] | np.ndarray,
    ball_tool: EndMillTool,
    params: CuttingParams,
    target_scallop_height: pint.Quantity,
    *,
    raster_axis: str = 'x',
    emit_gcode_str: bool = True,
    name: str = 'SurfaceFinish1',
) -> SurfaceFinishingResult:
    """Generate gouge-free 3-axis ball-endmill zigzag raster finishing passes."""
    if not isinstance(ball_tool, EndMillTool) or ball_tool.tool_type != 'ball':
        raise ValueError("generate_3axis_raster_finishing requires an EndMillTool with tool_type='ball'.")
    ax = str(raster_axis).lower()
    if ax not in ('x', 'y'):
        raise ValueError(f"raster_axis must be 'x' or 'y', got {raster_axis!r}.")

    zg, xs, ys = _validate_grid(z_grid, x_coords_mm, y_coords_mm)
    ball_r = ball_tool.radius_mm
    stl = params.stock_to_leave_mm
    z_clr = params.clearance_z_mm
    if z_clr <= float(np.max(zg)) + stl:
        raise ValueError('params.clearance_z must be above the highest surface point + stock_to_leave.')

    stepover_qty = compute_scallop_stepover(ball_r * mm, target_scallop_height)
    stepover_mm = float(stepover_qty.to(mm).magnitude)

    if ax == 'x':
        cross_coords = list(np.arange(ys[0], ys[-1] + 1e-9, stepover_mm))
        if abs(cross_coords[-1] - ys[-1]) > 1e-6:
            cross_coords.append(float(ys[-1]))
        along_coords = list(xs)
    else:
        cross_coords = list(np.arange(xs[0], xs[-1] + 1e-9, stepover_mm))
        if abs(cross_coords[-1] - xs[-1]) > 1e-6:
            cross_coords.append(float(xs[-1]))
        along_coords = list(ys)

    moves: list[ToolpathMove] = []
    min_tip_z = math.inf

    for p_idx, c_val in enumerate(cross_coords):
        seq = along_coords if (p_idx % 2 == 0) else list(reversed(along_coords))
        for s_idx, a_val in enumerate(seq):
            px, py = (float(a_val), float(c_val)) if ax == 'x' else (float(c_val), float(a_val))
            pz = _drop_cutter_tip_z(px, py, xs, ys, zg, ball_r, stl)
            min_tip_z = min(min_tip_z, pz)
            if p_idx == 0 and s_idx == 0:
                moves.append(ToolpathMove('rapid', px, py, z_clr))
                moves.append(ToolpathMove('plunge', px, py, pz, params.plunge_rate_mm_min))
            else:
                moves.append(ToolpathMove('linear', px, py, pz, params.feed_rate_mm_min))

    last = moves[-1]
    moves.append(ToolpathMove('retract', last.x_mm, last.y_mm, z_clr))

    actual_step = max(
        (abs(cross_coords[i + 1] - cross_coords[i]) for i in range(len(cross_coords) - 1)),
        default=stepover_mm,
    )
    max_scallop_mm = float(compute_scallop_height(ball_r * mm, actual_step * mm).to(mm).magnitude)
    op = ToolpathOperation(name, 'surface_finishing', ball_tool, params, tuple(moves), min_tip_z, min_tip_z)
    cycle_s = compute_cycle_time_s(op)
    gcode_str = emit_gcode(op) if emit_gcode_str else None

    return SurfaceFinishingResult(
        operation=op,
        stepover_mm=stepover_mm,
        max_scallop_mm=max_scallop_mm,
        pass_count=len(cross_coords),
        cycle_time_s=cycle_s,
        gcode=gcode_str,
    )


@dataclass(frozen=True)
class RestMachiningResult:
    """Rest-machining detection summary comparing rough vs finish ball cutters."""

    rest_mask: np.ndarray
    rest_cell_count: int
    total_cells: int
    rest_area_mm2: float
    max_rest_stock_mm: float
    mean_rest_stock_mm: float
    rough_diameter_mm: float
    finish_diameter_mm: float

    def to_dict(self) -> dict:
        return {
            'rest_cell_count': self.rest_cell_count,
            'total_cells': self.total_cells,
            'rest_area_mm2': self.rest_area_mm2,
            'max_rest_stock_mm': self.max_rest_stock_mm,
            'mean_rest_stock_mm': self.mean_rest_stock_mm,
            'rough_diameter_mm': self.rough_diameter_mm,
            'finish_diameter_mm': self.finish_diameter_mm,
        }


def detect_rest_machining_regions(
    z_grid: Sequence[Sequence[float]] | np.ndarray,
    dx_mm: float,
    dy_mm: float,
    rough_tool_diameter: pint.Quantity,
    finish_tool_diameter: pint.Quantity,
    *,
    stock_threshold_mm: float = 0.05,
) -> RestMachiningResult:
    """Flag heightfield cells where the roughing cutter leaves uncut stock."""
    zg = np.asarray(z_grid, dtype=float)
    if zg.ndim != 2 or zg.shape[0] < 3 or zg.shape[1] < 3 or not np.all(np.isfinite(zg)):
        raise ValueError('z_grid must be a finite 2D array with shape >= (3, 3).')
    dx, dy = float(dx_mm), float(dy_mm)
    if dx <= 0.0 or dy <= 0.0 or not (math.isfinite(dx) and math.isfinite(dy)):
        raise ValueError('dx_mm and dy_mm must be finite and > 0.')
    d_rough = _require_length_mm(rough_tool_diameter, 'rough_tool_diameter', allow_zero=False)
    d_finish = _require_length_mm(finish_tool_diameter, 'finish_tool_diameter', allow_zero=False)
    if d_rough <= d_finish:
        raise ValueError(
            f'rough_tool_diameter ({d_rough:g} mm) must exceed finish_tool_diameter ({d_finish:g} mm).'
        )
    thresh = float(stock_threshold_mm)
    if not math.isfinite(thresh) or thresh < 0.0:
        raise ValueError('stock_threshold_mm must be finite and >= 0.')

    ny, nx = zg.shape
    xs = np.arange(nx, dtype=float) * dx
    ys = np.arange(ny, dtype=float) * dy
    r_rough, r_fin = 0.5 * d_rough, 0.5 * d_finish

    rest_stock = np.zeros_like(zg)
    for iy in range(ny):
        y = float(ys[iy])
        for ix in range(nx):
            x = float(xs[ix])
            z_r = _drop_cutter_tip_z(x, y, xs, ys, zg, r_rough, 0.0)
            z_f = _drop_cutter_tip_z(x, y, xs, ys, zg, r_fin, 0.0)
            rest_stock[iy, ix] = max(0.0, z_r - z_f)

    mask = rest_stock > thresh
    cnt = int(np.sum(mask))
    max_s = float(np.max(rest_stock))
    mean_s = float(np.mean(rest_stock[mask])) if cnt > 0 else 0.0

    return RestMachiningResult(
        rest_mask=mask,
        rest_cell_count=cnt,
        total_cells=int(ny * nx),
        rest_area_mm2=float(cnt) * dx * dy,
        max_rest_stock_mm=max_s,
        mean_rest_stock_mm=mean_s,
        rough_diameter_mm=d_rough,
        finish_diameter_mm=d_finish,
    )
