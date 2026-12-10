"""Sheet metal swept flange along open/closed bend paths (Sprint 91 Track 1).

Computes K-factor bend allowance, bend deduction, mitre corner reliefs, and
unfolded flat-pattern blank dimensions for a sheet-metal flange swept along a
2D open or closed polygonal path, plus an OCC B-Rep solid builder.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class SweptFlangeSpec:
    """Parametric specification for a sheet-metal swept flange."""

    path_points_mm: tuple[tuple[float, float], ...] = (
        (0.0, 0.0),
        (120.0, 0.0),
        (120.0, 80.0),
        (0.0, 80.0),
    )
    closed_loop: bool = False
    base_width: Quantity = 25.0 * mm
    flange_height: Quantity = 20.0 * mm
    thickness: Quantity = 2.0 * mm
    bend_radius: Quantity = 3.0 * mm
    bend_angle_deg: float = 90.0
    k_factor: float = 0.44
    density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class SweptFlangeSegmentFlat:
    """Flat-pattern summary for one straight segment of the swept path."""

    segment_index: int
    path_length_mm: float
    flat_profile_width_mm: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    mitre_cut_angle_deg: float


@dataclass(frozen=True)
class SweptFlangeFlatPattern:
    """Unfolded K-factor flat-pattern metrics for a swept flange."""

    n_segments: int
    closed_loop: bool
    total_path_length_mm: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    flat_profile_width_mm: float
    flat_blank_area_mm2: float
    estimated_mass_kg: float
    segments: tuple[SweptFlangeSegmentFlat, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SweptFlangeBRepResult:
    """OCC B-Rep solid build result for a swept sheet-metal flange."""

    shape: Any
    is_valid: bool
    n_solids: int
    volume_mm3: float
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]
    mass_kg: float
    flat_pattern: SweptFlangeFlatPattern


def compute_swept_flange_flat_pattern(spec: SweptFlangeSpec) -> SweptFlangeFlatPattern:
    """Compute K-factor flat pattern, bend allowance/deduction, and mitre angles."""
    base_w = _to_mm(spec.base_width, 'base_width')
    flange_h = _to_mm(spec.flange_height, 'flange_height')
    t = _to_mm(spec.thickness, 'thickness')
    r_b = _to_mm(spec.bend_radius, 'bend_radius')

    if len(spec.path_points_mm) < 2:
        raise ValueError('path_points_mm must contain at least 2 points')
    if spec.closed_loop and len(spec.path_points_mm) < 3:
        raise ValueError('closed_loop requires at least 3 path points')
    if t <= 0.0 or r_b <= 0.0 or base_w <= r_b + t or flange_h <= r_b + t:
        raise ValueError('Require positive thickness/bend_radius and base/flange > bend_radius + thickness')
    if not (5.0 <= spec.bend_angle_deg <= 175.0):
        raise ValueError(f'bend_angle_deg must be in [5, 175], got {spec.bend_angle_deg}')
    if not (0.1 <= spec.k_factor <= 0.9):
        raise ValueError(f'k_factor must be in [0.1, 0.9], got {spec.k_factor}')

    ang_rad = math.radians(spec.bend_angle_deg)
    ba = ang_rad * (r_b + spec.k_factor * t)
    ossb = (r_b + t) * math.tan(0.5 * ang_rad)
    bd = 2.0 * ossb - ba
    # Flat developed profile width = base_w + flange_h - BD
    flat_prof_w = base_w + flange_h - bd

    pts = list(spec.path_points_mm)
    n_pts = len(pts)
    n_segs = n_pts if spec.closed_loop else n_pts - 1
    seg_vecs: list[tuple[float, float, float]] = []
    for i in range(n_segs):
        p0 = pts[i]
        p1 = pts[(i + 1) % n_pts]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        seg_len = math.hypot(dx, dy)
        if seg_len < 1e-6:
            raise ValueError(f'Zero-length path segment at index {i}')
        seg_vecs.append((dx / seg_len, dy / seg_len, seg_len))

    segments: list[SweptFlangeSegmentFlat] = []
    total_len = 0.0
    for i, (ux, uy, seg_len) in enumerate(seg_vecs):
        total_len += seg_len
        mitre_deg = 0.0
        if i + 1 < n_segs or spec.closed_loop:
            nx, ny, _ = seg_vecs[(i + 1) % n_segs]
            dot = max(-1.0, min(1.0, ux * nx + uy * ny))
            turn_deg = math.degrees(math.acos(dot))
            mitre_deg = 0.5 * turn_deg
        segments.append(
            SweptFlangeSegmentFlat(
                segment_index=i,
                path_length_mm=seg_len,
                flat_profile_width_mm=flat_prof_w,
                bend_allowance_mm=ba,
                bend_deduction_mm=bd,
                mitre_cut_angle_deg=mitre_deg,
            )
        )

    blank_area = total_len * flat_prof_w
    mass_kg = (blank_area * t) * 1e-9 * spec.density_kg_m3

    warnings: list[str] = []
    if r_b < t:
        warnings.append(f'Tight inside bend radius R={r_b:.2f} mm < thickness t={t:.2f} mm')

    return SweptFlangeFlatPattern(
        n_segments=n_segs,
        closed_loop=spec.closed_loop,
        total_path_length_mm=total_len,
        bend_allowance_mm=ba,
        bend_deduction_mm=bd,
        flat_profile_width_mm=flat_prof_w,
        flat_blank_area_mm2=blank_area,
        estimated_mass_kg=mass_kg,
        segments=tuple(segments),
        warnings=tuple(warnings),
    )


def build_swept_flange_brep(spec: SweptFlangeSpec) -> SweptFlangeBRepResult:
    """Build a valid OCC B-Rep solid for a swept sheet-metal flange."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_RightCorner,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    flat = compute_swept_flange_flat_pattern(spec)
    base_w = _to_mm(spec.base_width, 'base_width')
    flange_h = _to_mm(spec.flange_height, 'flange_height')
    t = _to_mm(spec.thickness, 'thickness')
    ang_rad = math.radians(spec.bend_angle_deg)

    # 1. Spine wire in XY plane (Z = 0)
    spine_poly = BRepBuilderAPI_MakePolygon()
    for px, py in spec.path_points_mm:
        spine_poly.Add(gp_Pnt(px, py, 0.0))
    if spec.closed_loop:
        spine_poly.Close()
    spine_wire = spine_poly.Wire()

    # 2. L-profile cross-section placed perpendicular to the first spine segment at p0
    p0 = spec.path_points_mm[0]
    p1 = spec.path_points_mm[1]
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    seg_len = math.hypot(dx, dy)
    tx, ty = dx / seg_len, dy / seg_len
    # Inward normal in XY plane (left of tangent)
    nx, ny = -ty, tx

    # Profile in local (u along normal, v along +Z): base leg + upturned flange leg
    # Outer bend corner at (u=0, v=0); base extends to u=base_w; flange extends along bent dir
    fx_u = -math.cos(ang_rad)
    fz_v = math.sin(ang_rad)
    # Normal to flange leg pointing inward
    fn_u = math.sin(ang_rad)
    fn_v = math.cos(ang_rad)

    # Clean orthogonal / angled L-profile polygon (6 vertices, guaranteed non-self-intersecting)
    tip_out_u = flange_h * fx_u
    tip_out_v = flange_h * fz_v
    tip_in_u = tip_out_u + t * fn_u
    tip_in_v = tip_out_v + t * fn_v
    # Inner bend corner intersection
    c_in_u = t * (1.0 - math.cos(ang_rad)) / max(math.sin(ang_rad), 1e-4)
    profile_uv = [
        (0.0, 0.0),
        (base_w, 0.0),
        (base_w, t),
        (c_in_u + t, t),
        (tip_in_u, tip_in_v),
        (tip_out_u, tip_out_v),
    ]

    prof_poly = BRepBuilderAPI_MakePolygon()
    for u_val, v_val in profile_uv:
        wx = p0[0] + u_val * nx
        wy = p0[1] + u_val * ny
        wz = v_val
        prof_poly.Add(gp_Pnt(wx, wy, wz))
    prof_poly.Close()
    prof_wire = prof_poly.Wire()

    pipe = BRepOffsetAPI_MakePipeShell(spine_wire)
    pipe.SetTransitionMode(BRepBuilderAPI_RightCorner)
    pipe.Add(prof_wire, False, False)
    pipe.Build()
    pipe.MakeSolid()
    shape = pipe.Shape()

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol_mm3 = float(vp.Mass())

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    area_mm2 = float(sp.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return SweptFlangeBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        mass_kg=vol_mm3 * 1e-9 * spec.density_kg_m3,
        flat_pattern=flat,
    )


def export_swept_flange_step(result: SweptFlangeBRepResult, out_path: str | Path) -> Path:
    """Export swept flange B-Rep solid to AP214 STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(dest))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}')
    return dest
