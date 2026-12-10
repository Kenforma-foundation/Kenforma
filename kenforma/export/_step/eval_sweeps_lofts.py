"""Modular OCC primary-feature evaluator helpers: extrude, revolve, sweep, loft & rib."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class PrimaryOpResult:
    """Result of an OCC primary solid-generation feature."""

    op_kind: str
    shape: Any
    is_valid: bool
    volume_mm3: float
    surface_area_mm2: float
    n_faces: int
    n_edges: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_kind": self.op_kind,
            "is_valid": bool(self.is_valid),
            "volume_mm3": float(self.volume_mm3),
            "surface_area_mm2": float(self.surface_area_mm2),
            "n_faces": int(self.n_faces),
            "n_edges": int(self.n_edges),
        }


def _measure_solid(op_kind: str, shape: Any) -> PrimaryOpResult:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)

    n_faces = 0
    exp_f = TopExp_Explorer(shape, TopAbs_FACE)
    while exp_f.More():
        n_faces += 1
        exp_f.Next()

    n_edges = 0
    exp_e = TopExp_Explorer(shape, TopAbs_EDGE)
    while exp_e.More():
        n_edges += 1
        exp_e.Next()

    return PrimaryOpResult(
        op_kind=op_kind,
        shape=shape,
        is_valid=is_valid,
        volume_mm3=float(vp.Mass()),
        surface_area_mm2=float(sp.Mass()),
        n_faces=n_faces,
        n_edges=n_edges,
    )


def _wire_from_3d_points(pts_3d: Sequence[tuple[float, float, float]], *, closed: bool) -> Any:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for x, y, z in pts_3d:
        poly.Add(gp_Pnt(float(x), float(y), float(z)))
    if closed:
        poly.Close()
    return poly.Wire()


def eval_extrude_polygon(
    pts_2d_mm: Sequence[tuple[float, float]],
    depth_mm: float,
    *,
    z0_mm: float = 0.0,
    symmetric: bool = False,
) -> PrimaryOpResult:
    """Extrude a closed 2D polygon along +Z (or symmetric +/-Z/2) into an OCC solid."""
    if len(pts_2d_mm) < 3:
        raise ValueError("extrude requires at least 3 polygon points")
    if depth_mm <= 0.0:
        raise ValueError("depth_mm must be > 0")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    z_start = z0_mm - 0.5 * depth_mm if symmetric else z0_mm
    wire = _wire_from_3d_points([(x, y, z_start) for x, y in pts_2d_mm], closed=True)
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    solid = BRepPrimAPI_MakePrism(face, gp_Vec(0.0, 0.0, float(depth_mm))).Shape()
    return _measure_solid("extrude", solid)


def eval_revolve_polygon(
    pts_rz_mm: Sequence[tuple[float, float]],
    angle_deg: float = 360.0,
) -> PrimaryOpResult:
    """Revolve a closed (r, z) polygon profile around the +Z axis."""
    if len(pts_rz_mm) < 3:
        raise ValueError("revolve requires at least 3 (r, z) profile points")
    if not (0.0 < angle_deg <= 360.0):
        raise ValueError("angle_deg must be in (0, 360]")
    if any(r < 0.0 for r, _ in pts_rz_mm):
        raise ValueError("Revolve radial coordinates must be >= 0")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    wire = _wire_from_3d_points([(r, 0.0, z) for r, z in pts_rz_mm], closed=True)
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    solid = BRepPrimAPI_MakeRevol(face, axis, math.radians(angle_deg)).Shape()
    return _measure_solid("revolve", solid)


def eval_pipe_sweep(
    radius_mm: float,
    spine_pts_3d_mm: Sequence[tuple[float, float, float]],
) -> PrimaryOpResult:
    """Sweep a circular cross-section along a 3D polyline spine."""
    if radius_mm <= 0.0:
        raise ValueError("radius_mm must be > 0")
    if len(spine_pts_3d_mm) < 2:
        raise ValueError("spine_pts_3d_mm requires at least 2 points")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipe
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    p0 = spine_pts_3d_mm[0]
    p1 = spine_pts_3d_mm[1]
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    norm = math.sqrt(dx * dx + dy * dy + dz * dz)
    if norm <= 1e-9:
        raise ValueError("First spine segment has zero length")

    spine_wire = _wire_from_3d_points(spine_pts_3d_mm, closed=False)
    circ = gp_Circ(gp_Ax2(gp_Pnt(p0[0], p0[1], p0[2]), gp_Dir(dx / norm, dy / norm, dz / norm)), float(radius_mm))
    prof_wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circ).Edge()).Wire()
    prof_face = BRepBuilderAPI_MakeFace(prof_wire, True).Face()
    solid = BRepOffsetAPI_MakePipe(spine_wire, prof_face).Shape()
    return _measure_solid("sweep", solid)


def eval_multi_section_loft(
    section_polygons_3d_mm: Sequence[Sequence[tuple[float, float, float]]],
    *,
    ruled: bool = True,
    solid: bool = True,
) -> PrimaryOpResult:
    """Loft a solid (or shell) through 2+ closed 3D polygon sections."""
    if len(section_polygons_3d_mm) < 2:
        raise ValueError("loft requires at least 2 sections")

    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections

    loft = BRepOffsetAPI_ThruSections(bool(solid), bool(ruled))
    for sec in section_polygons_3d_mm:
        if len(sec) < 3:
            raise ValueError("Each loft section requires at least 3 points")
        loft.AddWire(_wire_from_3d_points(sec, closed=True))
    loft.Build()
    if not loft.IsDone():
        raise RuntimeError("BRepOffsetAPI_ThruSections failed to build")
    return _measure_solid("loft", loft.Shape())


def eval_rib_extrude(
    path_2d_mm: Sequence[tuple[float, float]],
    thickness_mm: float,
    height_mm: float,
    *,
    z0_mm: float = 0.0,
) -> PrimaryOpResult:
    """Build a stiffener rib solid of given thickness and height along an open 2D path."""
    if len(path_2d_mm) < 2:
        raise ValueError("rib path requires at least 2 points")
    if thickness_mm <= 0.0 or height_mm <= 0.0:
        raise ValueError("thickness_mm and height_mm must be > 0")

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    half_t = 0.5 * thickness_mm
    body: Any = None
    for i in range(len(path_2d_mm) - 1):
        x0, y0 = path_2d_mm[i]
        x1, y1 = path_2d_mm[i + 1]
        dx, dy = x1 - x0, y1 - y0
        seg_len = math.hypot(dx, dy)
        if seg_len <= 1e-9:
            continue
        nx, ny = -dy / seg_len * half_t, dx / seg_len * half_t
        quad = [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]
        seg_solid = eval_extrude_polygon(quad, height_mm, z0_mm=z0_mm).shape
        body = seg_solid if body is None else BRepAlgoAPI_Fuse(body, seg_solid).Shape()

    if body is None:
        raise ValueError("rib path has zero total length")
    return _measure_solid("rib", body)
