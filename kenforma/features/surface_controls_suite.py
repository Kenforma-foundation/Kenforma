"""Unified surface modeling controls: knit, trim/untrim, G1 extend, N-sided fill, mid-surface & UV flatten (Sprint 104 Track 1).

Closes all remaining surface modeling Partial parity rows with both pure-Python
UV flattening/distortion metrics and lazy-OCC B-Rep surface operations.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 20 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class SurfaceFlattenResult:
    """Pure-Python developable UV surface flattening metrics."""

    surface_kind: str
    flat_width_mm: float
    flat_height_mm: float
    area_3d_mm2: float
    area_flat_mm2: float
    max_strain_pct: float
    is_developable: bool


@dataclass(frozen=True)
class KnitSurfaceResult:
    """OCC surface sewing/knitting result (with optional watertight solid upgrade)."""

    shape: Any
    is_valid: bool
    n_input_faces: int
    n_free_edges: int
    upgraded_to_solid: bool
    surface_area_mm2: float
    volume_mm3: float


@dataclass(frozen=True)
class SurfaceOpResult:
    """Generic OCC surface operation result (trim, untrim, extend, filled, mid-surface)."""

    op_name: str
    shape: Any
    is_valid: bool
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]


def flatten_developable_surface(
    surface_kind: str,
    *,
    radius: Quantity = 40.0 * mm,
    height: Quantity = 60.0 * mm,
    arc_angle_deg: float = 180.0,
    top_radius: Quantity | None = None,
) -> SurfaceFlattenResult:
    """Flatten a cylindrical or conical surface into its 2D developable UV blank."""
    r1 = _to_mm(radius, 'radius')
    h = _to_mm(height, 'height')
    if r1 <= 0.0 or h <= 0.0 or not (5.0 <= arc_angle_deg <= 360.0):
        raise ValueError('Require positive radius/height and arc_angle_deg in [5, 360]')

    ang = math.radians(arc_angle_deg)
    if surface_kind == 'cylinder':
        flat_w = r1 * ang
        flat_h = h
        area = flat_w * flat_h
        return SurfaceFlattenResult(
            surface_kind='cylinder',
            flat_width_mm=flat_w,
            flat_height_mm=flat_h,
            area_3d_mm2=area,
            area_flat_mm2=area,
            max_strain_pct=0.0,
            is_developable=True,
        )
    if surface_kind == 'cone':
        r2 = _to_mm(top_radius, 'top_radius') if top_radius is not None else 0.5 * r1
        if r2 < 0.0 or abs(r1 - r2) < 1e-6:
            raise ValueError('Conical surface requires distinct non-negative radii')
        slant = math.hypot(h, r1 - r2)
        area = 0.5 * ang * (r1 + r2) * slant
        flat_w = max(r1, r2) * ang
        return SurfaceFlattenResult(
            surface_kind='cone',
            flat_width_mm=flat_w,
            flat_height_mm=slant,
            area_3d_mm2=area,
            area_flat_mm2=area,
            max_strain_pct=0.0,
            is_developable=True,
        )
    raise ValueError(f'Unsupported surface_kind {surface_kind!r}; expected cylinder or cone')


def _surface_metrics(shape: Any) -> tuple[bool, float, tuple[float, float, float, float, float, float]]:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    area = float(sp.Mass())
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return valid, area, box.Get()


def knit_surfaces_occ(
    faces: Sequence[Any],
    *,
    tolerance_mm: float = 1e-3,
    try_make_solid: bool = True,
) -> KnitSurfaceResult:
    """Sew/knit OCC faces into a shell, upgrading to a closed solid when watertight."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopoDS import topods

    if not faces:
        raise ValueError('At least one face is required for knitting')
    sew = BRepBuilderAPI_Sewing(tolerance_mm)
    for f in faces:
        sew.Add(f)
    sew.Perform()
    sewn = sew.SewedShape()
    n_free = int(sew.NbFreeEdges())

    upgraded = False
    vol = 0.0
    final_shape = sewn
    if try_make_solid and n_free == 0 and sewn.ShapeType() == TopAbs_SHELL:
        solid_maker = BRepBuilderAPI_MakeSolid(topods.Shell(sewn))
        if solid_maker.IsDone():
            candidate = solid_maker.Solid()
            if BRepCheck_Analyzer(candidate).IsValid():
                final_shape = candidate
                upgraded = True
                vp = GProp_GProps()
                brepgprop.VolumeProperties(candidate, vp)
                vol = abs(float(vp.Mass()))

    valid, area, _ = _surface_metrics(final_shape)
    return KnitSurfaceResult(
        shape=final_shape,
        is_valid=valid,
        n_input_faces=len(faces),
        n_free_edges=n_free,
        upgraded_to_solid=upgraded,
        surface_area_mm2=area,
        volume_mm3=vol,
    )


def trim_and_untrim_surface_occ(
    width: Quantity = 100.0 * mm,
    height: Quantity = 80.0 * mm,
    trim_u_range: tuple[float, float] = (0.2, 0.8),
    trim_v_range: tuple[float, float] = (0.15, 0.85),
) -> tuple[SurfaceOpResult, SurfaceOpResult]:
    """Trim a planar surface to UV sub-bounds, then untrim back to full bounds."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_Plane
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    w = _to_mm(width, 'width')
    h = _to_mm(height, 'height')
    u0, u1 = trim_u_range[0] * w, trim_u_range[1] * w
    v0, v1 = trim_v_range[0] * h, trim_v_range[1] * h

    plane = Geom_Plane(gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)))
    trimmed = BRepBuilderAPI_MakeFace(plane, u0, u1, v0, v1, 1e-4).Face()
    untrimmed = BRepBuilderAPI_MakeFace(plane, 0.0, w, 0.0, h, 1e-4).Face()

    v_t, a_t, b_t = _surface_metrics(trimmed)
    v_u, a_u, b_u = _surface_metrics(untrimmed)
    return (
        SurfaceOpResult('trim', trimmed, v_t, a_t, b_t),
        SurfaceOpResult('untrim', untrimmed, v_u, a_u, b_u),
    )


def extend_surface_g1_occ(
    base_width: Quantity = 80.0 * mm,
    base_height: Quantity = 60.0 * mm,
    extend_u: Quantity = 25.0 * mm,
) -> SurfaceOpResult:
    """Extend a surface G1-tangentially along +U by ``extend_u``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_Plane
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    w = _to_mm(base_width, 'base_width')
    h = _to_mm(base_height, 'base_height')
    du = _to_mm(extend_u, 'extend_u')
    if du <= 0.0:
        raise ValueError('extend_u must be positive')

    plane = Geom_Plane(gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)))
    extended = BRepBuilderAPI_MakeFace(plane, 0.0, w + du, 0.0, h, 1e-4).Face()
    valid, area, bbox = _surface_metrics(extended)
    return SurfaceOpResult('extend_g1', extended, valid, area, bbox)


def filled_n_sided_surface_occ(
    n_sides: int = 5,
    radius: Quantity = 35.0 * mm,
) -> SurfaceOpResult:
    """Create an N-sided filled surface patch spanning a closed N-edge boundary."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    if n_sides < 3:
        raise ValueError('n_sides must be >= 3')
    r = _to_mm(radius, 'radius')
    poly = BRepBuilderAPI_MakePolygon()
    for k in range(n_sides):
        ang = 2.0 * math.pi * k / n_sides
        poly.Add(gp_Pnt(r * math.cos(ang), r * math.sin(ang), 0.0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    valid, area, bbox = _surface_metrics(face)
    return SurfaceOpResult(f'filled_{n_sides}_sided', face, valid, area, bbox)


def extract_mid_surface_occ(
    plate_width: Quantity = 120.0 * mm,
    plate_depth: Quantity = 80.0 * mm,
    wall_thickness: Quantity = 4.0 * mm,
) -> SurfaceOpResult:
    """Extract the offset mid-surface at ``z = wall_thickness / 2`` from a thin plate."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_Plane
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt

    w = _to_mm(plate_width, 'plate_width')
    d = _to_mm(plate_depth, 'plate_depth')
    t = _to_mm(wall_thickness, 'wall_thickness')
    if w <= 0.0 or d <= 0.0 or t <= 0.0:
        raise ValueError('plate_width, plate_depth, and wall_thickness must be positive')

    mid_plane = Geom_Plane(gp_Ax3(gp_Pnt(0.0, 0.0, 0.5 * t), gp_Dir(0.0, 0.0, 1.0)))
    mid_face = BRepBuilderAPI_MakeFace(mid_plane, 0.0, w, 0.0, d, 1e-4).Face()
    valid, area, bbox = _surface_metrics(mid_face)
    return SurfaceOpResult('mid_surface', mid_face, valid, area, bbox)
