"""Real OCC B-Rep Turned-Shaft Revolve Solid -> 2-Axis CNC Lathe G-Code Pipeline.

All OpenCASCADE (``OCC.Core.*``) imports are strictly lazy inside build and
tessellation functions so importing this module pulls ZERO OCC, PyQt6, or OpenGL.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.cam.turning_lathe import (
    LatheCuttingParams,
    LatheOperationResult,
    LatheTool,
    generate_od_turning_toolpath,
)
from kenforma.units import mm

__all__ = [
    'OCCLathePipelineResult',
    'TurnedShaftBRepResult',
    'build_turned_shaft_occ_solid',
    'extract_axisymmetric_envelope_xz',
    'generate_lathe_gcode_from_occ_shaft',
]


def _validate_profile(profile_xz_mm: Sequence[tuple[float, float]] | np.ndarray) -> np.ndarray:
    prof = np.asarray(profile_xz_mm, dtype=float)
    if prof.ndim != 2 or prof.shape[1] != 2 or prof.shape[0] < 2:
        raise ValueError('profile_xz_mm must be a sequence of >= 2 (x_dia_mm, z_mm) pairs.')
    if not np.all(np.isfinite(prof)):
        raise ValueError('profile_xz_mm contains non-finite coordinates.')
    if np.any(prof[:, 0] <= 0.0):
        raise ValueError('All profile X diameters must be > 0 mm.')
    if np.any(np.diff(prof[:, 1]) > 1e-9):
        raise ValueError('Profile Z coordinates must be non-increasing from front toward chuck (-Z).')
    if float(prof[0, 1] - prof[-1, 1]) <= 0.0:
        raise ValueError('Profile must span a positive axial length along -Z.')
    return prof


@dataclass(frozen=True)
class TurnedShaftBRepResult:
    """Result of revolving an axisymmetric shaft profile into an OCC B-Rep solid."""

    shape: Any
    valid: bool
    volume_mm3: float
    length_mm: float
    max_diameter_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'volume_mm3': round(self.volume_mm3, 4),
            'length_mm': round(self.length_mm, 4),
            'max_diameter_mm': round(self.max_diameter_mm, 4),
        }


def build_turned_shaft_occ_solid(
    profile_xz_mm: Sequence[tuple[float, float]] | np.ndarray,
) -> TurnedShaftBRepResult:
    """Revolve a closed axisymmetric ``(x_dia_mm, z_mm)`` profile 360° about Z."""
    prof = _validate_profile(profile_xz_mm)
    z_front = float(prof[0, 1])
    z_back = float(prof[-1, 1])
    length_mm = z_front - z_back
    max_dia_mm = float(np.max(prof[:, 0]))

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    poly = BRepBuilderAPI_MakePolygon()
    pts_xz: list[tuple[float, float]] = [(0.0, z_front)]
    for x_dia, z_val in prof:
        r = 0.5 * float(x_dia)
        if not pts_xz or math.hypot(r - pts_xz[-1][0], float(z_val) - pts_xz[-1][1]) > 1e-9:
            pts_xz.append((r, float(z_val)))
    if math.hypot(pts_xz[-1][0], z_back - pts_xz[-1][1]) > 1e-9:
        pts_xz.append((0.0, z_back))

    for r_val, z_val in pts_xz:
        poly.Add(gp_Pnt(r_val, 0.0, z_val))
    poly.Close()
    if not poly.IsDone():
        raise RuntimeError('Failed to build closed shaft half-section wire.')

    face_builder = BRepBuilderAPI_MakeFace(poly.Wire(), True)
    if not face_builder.IsDone():
        raise RuntimeError('Failed to build planar shaft half-section face.')

    ax_z = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    revol = BRepPrimAPI_MakeRevol(face_builder.Face(), ax_z, 2.0 * math.pi)
    if not revol.IsDone():
        raise RuntimeError('BRepPrimAPI_MakeRevol failed for turned shaft.')
    solid = revol.Shape()

    valid = bool(BRepCheck_Analyzer(solid).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)

    return TurnedShaftBRepResult(
        shape=solid,
        valid=valid,
        volume_mm3=float(props.Mass()),
        length_mm=length_mm,
        max_diameter_mm=max_dia_mm,
    )


def extract_axisymmetric_envelope_xz(
    vertices_mm: np.ndarray,
    triangles: np.ndarray,
    z_samples: int = 21,
) -> tuple[tuple[float, float], ...]:
    """Extract outer radial envelope ``(x_dia_mm, z_mm)`` from a triangle mesh."""
    if isinstance(z_samples, bool) or not isinstance(z_samples, int) or z_samples < 2:
        raise ValueError(f'z_samples must be an integer >= 2, got {z_samples!r}.')
    verts = np.asarray(vertices_mm, dtype=float)
    tris = np.asarray(triangles, dtype=np.int64)
    if verts.ndim != 2 or verts.shape[1] != 3 or len(verts) < 3:
        raise ValueError('vertices_mm must have shape (V, 3) with V >= 3.')
    if tris.ndim != 2 or tris.shape[1] != 3 or len(tris) < 1:
        raise ValueError('triangles must have shape (T, 3) with T >= 1.')

    z_min = float(np.min(verts[:, 2]))
    z_max = float(np.max(verts[:, 2]))
    if z_max <= z_min + 1e-9:
        raise ValueError('Mesh has degenerate axial Z extent.')

    # Sample from front (z_max) toward chuck (z_min)
    z_stations = np.linspace(z_max, z_min, z_samples, dtype=float)
    r_max = np.zeros(z_samples, dtype=float)

    # Intersect every triangle edge with every station plane z_k in its Z span
    edges = np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    p0 = verts[edges[:, 0]]
    p1 = verts[edges[:, 1]]
    z0 = p0[:, 2]
    z1 = p1[:, 2]
    e_lo = np.minimum(z0, z1)
    e_hi = np.maximum(z0, z1)
    dz = z1 - z0
    eps = 1e-7

    for k, zk in enumerate(z_stations):
        mask = (e_lo - eps <= zk) & (zk <= e_hi + eps)
        if not np.any(mask):
            continue
        p0_m = p0[mask]
        p1_m = p1[mask]
        dz_m = dz[mask]
        z0_m = z0[mask]
        flat = np.abs(dz_m) < 1e-12
        t = np.where(flat, 0.0, np.clip((zk - z0_m) / np.where(flat, 1.0, dz_m), 0.0, 1.0))
        xy = p0_m[:, :2] + t[:, None] * (p1_m[:, :2] - p0_m[:, :2])
        r_candidates = np.hypot(xy[:, 0], xy[:, 1])
        r1_flat = np.hypot(p1_m[flat, 0], p1_m[flat, 1])
        best = float(np.max(r_candidates))
        if len(r1_flat):
            best = max(best, float(np.max(r1_flat)))
        r_max[k] = max(r_max[k], best)

    if float(np.max(r_max)) <= 0.0:
        raise ValueError('Extracted radial envelope is zero.')
    return tuple((float(2.0 * r_max[k]), float(z_stations[k])) for k in range(z_samples))


@dataclass(frozen=True)
class OCCLathePipelineResult:
    """End-to-end OCC turned shaft -> radial envelope -> 2-axis lathe ISO G-code."""

    extracted_profile_xz_mm: tuple[tuple[float, float], ...]
    stock_diameter_mm: float
    max_extracted_diameter_mm: float
    triangle_count: int
    lathe_result: LatheOperationResult
    cycle_time_s: float
    move_count: int
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_profile_points': len(self.extracted_profile_xz_mm),
            'stock_diameter_mm': round(self.stock_diameter_mm, 4),
            'max_extracted_diameter_mm': round(self.max_extracted_diameter_mm, 4),
            'triangle_count': self.triangle_count,
            'cycle_time_s': round(self.cycle_time_s, 4),
            'move_count': self.move_count,
            'has_gcode': bool(self.gcode),
            'lathe': self.lathe_result.to_dict(),
        }


def generate_lathe_gcode_from_occ_shaft(
    shape: Any,
    tool: LatheTool,
    params: LatheCuttingParams,
    z_samples: int = 21,
    stock_diameter: Any = None,
    linear_deflection_mm: float = 0.1,
    program_number: int = 6101,
) -> OCCLathePipelineResult:
    """Tessellate an OCC shaft solid, extract its OD envelope, and emit lathe G-code."""
    if shape is None:
        raise ValueError('shape must not be None.')
    if isinstance(z_samples, bool) or not isinstance(z_samples, int) or z_samples < 2:
        raise ValueError(f'z_samples must be an integer >= 2, got {z_samples!r}.')
    if (
        isinstance(linear_deflection_mm, bool)
        or not isinstance(linear_deflection_mm, (int, float))
        or not math.isfinite(float(linear_deflection_mm))
        or float(linear_deflection_mm) <= 0.0
    ):
        raise ValueError(
            f'linear_deflection_mm must be finite and > 0, got {linear_deflection_mm!r}.'
        )

    from kenforma.additive.export_3mf_stl import tessellate_occ_shape

    verts_mm, tris = tessellate_occ_shape(
        shape, linear_deflection_mm=float(linear_deflection_mm)
    )
    profile = extract_axisymmetric_envelope_xz(verts_mm, tris, z_samples=z_samples)
    max_dia_mm = max(p[0] for p in profile)

    if stock_diameter is None:
        stock_qty = (max_dia_mm + 4.0) * mm
        stock_mm = max_dia_mm + 4.0
    else:
        stock_qty = stock_diameter
        stock_mm = float(stock_diameter.to('mm').magnitude) if hasattr(stock_diameter, 'to') else 0.0

    lathe_res = generate_od_turning_toolpath(
        profile_xz_mm=profile,
        stock_diameter=stock_qty,
        tool=tool,
        params=params,
        program_number=program_number,
    )
    return OCCLathePipelineResult(
        extracted_profile_xz_mm=profile,
        stock_diameter_mm=stock_mm,
        max_extracted_diameter_mm=max_dia_mm,
        triangle_count=int(len(tris)),
        lathe_result=lathe_res,
        cycle_time_s=lathe_res.cycle_time_s,
        move_count=len(lathe_res.moves),
        gcode=lathe_res.gcode,
    )
