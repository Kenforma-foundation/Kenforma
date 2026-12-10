"""CAM v4: Real OCC B-Rep -> 3-Axis Heightfield Sampler & Solid-to-G-Code Pipeline.

All OpenCASCADE (``OCC.Core.*``) imports are strictly lazy inside tessellation
helpers so importing this module pulls ZERO OCC, PyQt6, or OpenGL modules.

Provides:
1. :class:`HeightfieldSample` & :func:`sample_occ_shape_heightfield` —
   tessellates an OCC ``TopoDS_Shape`` via ``BRepMesh_IncrementalMesh`` and
   computes the exact upper-envelope ``Z_max(x, y)`` heightfield via vectorized
   barycentric triangle-ray intersection.
2. :class:`OCCCamPipelineResult` & :func:`generate_gcode_from_occ_shape` —
   bridges an OCC B-Rep solid directly into 3-axis ball-endmill raster
   finishing (:func:`kenforma.cam.surface_finishing.generate_3axis_raster_finishing`)
   and ISO G-code emission.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from kenforma.cam.surface_finishing import (
    SurfaceFinishingResult,
    generate_3axis_raster_finishing,
)
from kenforma.cam.toolpath import CuttingParams, EndMillTool

__all__ = [
    'HeightfieldSample',
    'OCCCamPipelineResult',
    'generate_gcode_from_occ_shape',
    'sample_occ_shape_heightfield',
]


@dataclass(frozen=True)
class HeightfieldSample:
    """Regular XY heightfield sampled from the upper envelope of an OCC solid."""

    x_coords_mm: np.ndarray
    y_coords_mm: np.ndarray
    z_grid: np.ndarray
    z_min_mm: float
    z_max_mm: float
    triangle_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'nx': int(len(self.x_coords_mm)),
            'ny': int(len(self.y_coords_mm)),
            'x_min_mm': round(float(self.x_coords_mm[0]), 4),
            'x_max_mm': round(float(self.x_coords_mm[-1]), 4),
            'y_min_mm': round(float(self.y_coords_mm[0]), 4),
            'y_max_mm': round(float(self.y_coords_mm[-1]), 4),
            'z_min_mm': round(self.z_min_mm, 4),
            'z_max_mm': round(self.z_max_mm, 4),
            'triangle_count': self.triangle_count,
        }


@dataclass(frozen=True)
class OCCCamPipelineResult:
    """End-to-end OCC B-Rep solid -> heightfield -> 3-axis finishing -> G-code."""

    heightfield: HeightfieldSample
    finishing_result: SurfaceFinishingResult
    cycle_time_s: float
    move_count: int
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'heightfield': self.heightfield.to_dict(),
            'finishing': self.finishing_result.to_dict(),
            'cycle_time_s': round(self.cycle_time_s, 4),
            'move_count': self.move_count,
            'has_gcode': bool(self.gcode),
        }


def _validate_sampling_args(
    shape: Any,
    nx: int,
    ny: int,
    linear_deflection_mm: float,
) -> None:
    if shape is None:
        raise ValueError('shape must not be None.')
    if isinstance(nx, bool) or not isinstance(nx, int) or nx < 2:
        raise ValueError(f'nx must be an integer >= 2, got {nx!r}.')
    if isinstance(ny, bool) or not isinstance(ny, int) or ny < 2:
        raise ValueError(f'ny must be an integer >= 2, got {ny!r}.')
    if (
        isinstance(linear_deflection_mm, bool)
        or not isinstance(linear_deflection_mm, (int, float))
        or not math.isfinite(float(linear_deflection_mm))
        or float(linear_deflection_mm) <= 0.0
    ):
        raise ValueError(
            f'linear_deflection_mm must be finite and > 0, got {linear_deflection_mm!r}.'
        )


def _rasterize_triangles_heightfield(
    triangles: np.ndarray,
    x_coords_mm: np.ndarray,
    y_coords_mm: np.ndarray,
    z_floor_mm: float,
) -> np.ndarray:
    """Compute exact upper-envelope Z heightfield ``(ny, nx)`` via barycentric rays."""
    ny, nx = len(y_coords_mm), len(x_coords_mm)
    z_grid = np.full((ny, nx), -np.inf, dtype=float)
    eps = 1e-9

    for tri in triangles:
        x0, y0, z0 = float(tri[0, 0]), float(tri[0, 1]), float(tri[0, 2])
        x1, y1, z1 = float(tri[1, 0]), float(tri[1, 1]), float(tri[1, 2])
        x2, y2, z2 = float(tri[2, 0]), float(tri[2, 1]), float(tri[2, 2])

        det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(det) < 1e-12:
            continue

        tx_min = min(x0, x1, x2) - eps
        tx_max = max(x0, x1, x2) + eps
        ty_min = min(y0, y1, y2) - eps
        ty_max = max(y0, y1, y2) + eps

        ix0 = int(np.searchsorted(x_coords_mm, tx_min, side='left'))
        ix1 = int(np.searchsorted(x_coords_mm, tx_max, side='right'))
        iy0 = int(np.searchsorted(y_coords_mm, ty_min, side='left'))
        iy1 = int(np.searchsorted(y_coords_mm, ty_max, side='right'))
        if ix0 >= ix1 or iy0 >= iy1:
            continue

        px = x_coords_mm[ix0:ix1][None, :]
        py = y_coords_mm[iy0:iy1][:, None]

        inv_det = 1.0 / det
        u = ((px - x0) * (y2 - y0) - (py - y0) * (x2 - x0)) * inv_det
        v = ((x1 - x0) * (py - y0) - (y1 - y0) * (px - x0)) * inv_det
        w = 1.0 - u - v

        inside = (u >= -eps) & (v >= -eps) & (w >= -eps)
        if not np.any(inside):
            continue

        z_hit = w * z0 + u * z1 + v * z2
        sub = z_grid[iy0:iy1, ix0:ix1]
        z_grid[iy0:iy1, ix0:ix1] = np.where(inside & (z_hit > sub), z_hit, sub)

    return np.where(np.isfinite(z_grid), z_grid, float(z_floor_mm))


def _tessellate_occ_shape(shape: Any, linear_deflection_mm: float) -> np.ndarray:
    """Tessellate an OCC ``TopoDS_Shape`` into an ``(N, 3, 3)`` triangle array (mm)."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.TopoDS import topods

    if hasattr(shape, 'IsNull') and shape.IsNull():
        raise ValueError('OCC shape is null and cannot be sampled.')

    mesh = BRepMesh_IncrementalMesh(shape, float(linear_deflection_mm), False, 0.5, True)
    mesh.Perform()

    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        loc = TopLoc_Location()
        triangulation = BRep_Tool.Triangulation(face, loc)
        if triangulation is not None and not (
            hasattr(triangulation, 'IsNull') and triangulation.IsNull()
        ):
            trsf = loc.Transformation()
            is_id = bool(trsf.IsIdentity()) if hasattr(trsf, 'IsIdentity') else False
            n_nodes = int(triangulation.NbNodes())
            nodes: list[tuple[float, float, float]] = []
            for idx in range(1, n_nodes + 1):
                pt = triangulation.Node(idx)
                if not is_id:
                    pt = pt.Transformed(trsf)
                nodes.append((float(pt.X()), float(pt.Y()), float(pt.Z())))

            n_tris = int(triangulation.NbTriangles())
            for tidx in range(1, n_tris + 1):
                i1, i2, i3 = triangulation.Triangle(tidx).Get()
                tris.append((nodes[i1 - 1], nodes[i2 - 1], nodes[i3 - 1]))
        exp.Next()

    if not tris:
        raise ValueError('Tessellation produced zero triangles for the given OCC shape.')
    return np.asarray(tris, dtype=float)


def sample_occ_shape_heightfield(
    shape: Any,
    nx: int = 21,
    ny: int = 21,
    linear_deflection_mm: float = 0.2,
) -> HeightfieldSample:
    """Tessellate an OCC solid and sample its upper-envelope Z heightfield in mm."""
    _validate_sampling_args(shape, nx, ny, linear_deflection_mm)
    triangles = _tessellate_occ_shape(shape, float(linear_deflection_mm))

    verts = triangles.reshape(-1, 3)
    xmin, ymin, zmin = (float(v) for v in np.min(verts, axis=0))
    xmax, ymax, zmax = (float(v) for v in np.max(verts, axis=0))
    if xmax <= xmin or ymax <= ymin:
        raise ValueError(
            f'OCC shape has degenerate XY footprint: x=[{xmin}, {xmax}], y=[{ymin}, {ymax}].'
        )

    x_coords = np.linspace(xmin, xmax, nx, dtype=float)
    y_coords = np.linspace(ymin, ymax, ny, dtype=float)
    z_grid = _rasterize_triangles_heightfield(triangles, x_coords, y_coords, z_floor_mm=zmin)

    return HeightfieldSample(
        x_coords_mm=x_coords,
        y_coords_mm=y_coords,
        z_grid=z_grid,
        z_min_mm=float(np.min(z_grid)),
        z_max_mm=float(np.max(z_grid)),
        triangle_count=int(len(triangles)),
    )


def generate_gcode_from_occ_shape(
    shape: Any,
    ball_tool: EndMillTool,
    params: CuttingParams,
    target_scallop_height: Any,
    nx: int = 21,
    ny: int = 21,
    raster_axis: str = 'x',
    *,
    linear_deflection_mm: float = 0.2,
    name: str = 'OCCSurfaceFinish1',
) -> OCCCamPipelineResult:
    """Sample an OCC B-Rep solid and emit gouge-free 3-axis ball-endmill G-code."""
    heightfield = sample_occ_shape_heightfield(
        shape,
        nx=nx,
        ny=ny,
        linear_deflection_mm=linear_deflection_mm,
    )
    finishing = generate_3axis_raster_finishing(
        z_grid=heightfield.z_grid,
        x_coords_mm=heightfield.x_coords_mm,
        y_coords_mm=heightfield.y_coords_mm,
        ball_tool=ball_tool,
        params=params,
        target_scallop_height=target_scallop_height,
        raster_axis=raster_axis,
        emit_gcode_str=True,
        name=name,
    )
    gcode = finishing.gcode or ''
    return OCCCamPipelineResult(
        heightfield=heightfield,
        finishing_result=finishing,
        cycle_time_s=float(finishing.cycle_time_s),
        move_count=len(finishing.operation.moves),
        gcode=gcode,
    )
