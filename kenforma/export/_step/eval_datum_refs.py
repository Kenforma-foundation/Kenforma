"""Modular reference plane/axis/point, CSys & projected/split-line curve evaluator.

Pure-Python datum plane, axis, point, coordinate-system, and planar projection /
polyline split operations run without OpenCASCADE. Live OCC datum builders and
surface curve projection lazy-import ``pythonocc-core`` only when called.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

Vec3 = tuple[float, float, float]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Vec3) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Vec3) -> Vec3:
    n = _norm(a)
    if n <= 1e-12:
        raise ValueError(f"Zero-length vector cannot be normalized: {a}")
    return (a[0] / n, a[1] / n, a[2] / n)


@dataclass(frozen=True)
class DatumPointSpec:
    name: str
    position_mm: Vec3


@dataclass(frozen=True)
class DatumAxisSpec:
    name: str
    origin_mm: Vec3
    direction: Vec3

    def unit_direction(self) -> Vec3:
        return _unit(self.direction)


@dataclass(frozen=True)
class DatumPlaneSpec:
    name: str
    origin_mm: Vec3
    normal: Vec3
    x_hint: Vec3 = (1.0, 0.0, 0.0)

    def unit_normal(self) -> Vec3:
        return _unit(self.normal)

    def signed_distance_mm(self, point_mm: Vec3) -> float:
        return _dot(_sub(point_mm, self.origin_mm), self.unit_normal())


@dataclass(frozen=True)
class CoordinateSystemSpec:
    """Right-handed orthonormal 3D coordinate system in millimeters."""

    name: str
    origin_mm: Vec3
    x_axis: Vec3
    y_axis: Vec3
    z_axis: Vec3

    def local_to_world(self, p_local_mm: Vec3) -> Vec3:
        lx, ly, lz = p_local_mm
        return _add(
            self.origin_mm,
            _add(
                _add(_scale(self.x_axis, lx), _scale(self.y_axis, ly)),
                _scale(self.z_axis, lz),
            ),
        )

    def world_to_local(self, p_world_mm: Vec3) -> Vec3:
        d = _sub(p_world_mm, self.origin_mm)
        return (_dot(d, self.x_axis), _dot(d, self.y_axis), _dot(d, self.z_axis))


def build_coordinate_system(
    name: str,
    origin_mm: Vec3,
    x_dir: Vec3,
    y_hint: Vec3,
) -> CoordinateSystemSpec:
    """Gram-Schmidt orthonormalize (x_dir, y_hint) into a right-handed CSys."""
    xu = _unit(x_dir)
    z_raw = _cross(xu, y_hint)
    zu = _unit(z_raw)
    yu = _unit(_cross(zu, xu))
    return CoordinateSystemSpec(name=name, origin_mm=origin_mm, x_axis=xu, y_axis=yu, z_axis=zu)


def offset_datum_plane(base: DatumPlaneSpec, name: str, offset_mm: float) -> DatumPlaneSpec:
    n = base.unit_normal()
    new_origin = _add(base.origin_mm, _scale(n, float(offset_mm)))
    return DatumPlaneSpec(name=name, origin_mm=new_origin, normal=n, x_hint=base.x_hint)


def plane_from_three_points(name: str, p0: Vec3, p1: Vec3, p2: Vec3) -> DatumPlaneSpec:
    u = _sub(p1, p0)
    v = _sub(p2, p0)
    n = _unit(_cross(u, v))
    return DatumPlaneSpec(name=name, origin_mm=p0, normal=n, x_hint=_unit(u))


def axis_from_two_points(name: str, p0: Vec3, p1: Vec3) -> DatumAxisSpec:
    return DatumAxisSpec(name=name, origin_mm=p0, direction=_unit(_sub(p1, p0)))


def intersect_plane_with_axis(plane: DatumPlaneSpec, axis: DatumAxisSpec) -> Vec3 | None:
    """Intersect a datum plane and a datum axis; returns None if parallel."""
    n = plane.unit_normal()
    d = axis.unit_direction()
    denom = _dot(n, d)
    if abs(denom) <= 1e-12:
        return None
    t = _dot(_sub(plane.origin_mm, axis.origin_mm), n) / denom
    return _add(axis.origin_mm, _scale(d, t))


def project_points_onto_plane(
    points_mm: Sequence[Vec3],
    plane: DatumPlaneSpec,
    *,
    direction: Vec3 | None = None,
) -> tuple[Vec3, ...]:
    """Project 3D polyline points orthogonally or obliquely onto a datum plane."""
    n = plane.unit_normal()
    proj_dir = n if direction is None else _unit(direction)
    denom = _dot(n, proj_dir)
    if abs(denom) <= 1e-12:
        raise ValueError("Projection direction is parallel to target plane")
    out: list[Vec3] = []
    for p in points_mm:
        t = _dot(_sub(plane.origin_mm, p), n) / denom
        out.append(_add(p, _scale(proj_dir, t)))
    return tuple(out)


def split_polyline_by_plane(
    points_mm: Sequence[Vec3],
    plane: DatumPlaneSpec,
) -> tuple[tuple[Vec3, ...], tuple[Vec3, ...]]:
    """Split an open 3D polyline at its plane crossings into positive/negative chains."""
    pos_pts: list[Vec3] = []
    neg_pts: list[Vec3] = []
    if not points_mm:
        return (), ()
    for i, p in enumerate(points_mm):
        dp = plane.signed_distance_mm(p)
        if dp >= 0.0:
            pos_pts.append(p)
        else:
            neg_pts.append(p)
        if i + 1 < len(points_mm):
            q = points_mm[i + 1]
            dq = plane.signed_distance_mm(q)
            if (dp > 0.0 and dq < 0.0) or (dp < 0.0 and dq > 0.0):
                t = dp / (dp - dq)
                cross = _add(p, _scale(_sub(q, p), t))
                pos_pts.append(cross)
                neg_pts.append(cross)
    return tuple(pos_pts), tuple(neg_pts)


@dataclass(frozen=True)
class OccDatumResult:
    """Result of building a live OCC datum face, axis edge, or projected wire."""

    kind: str
    valid: bool
    length_or_area: float
    shape: Any


def build_occ_datum_plane_face(plane: DatumPlaneSpec, *, half_size_mm: float = 50.0) -> OccDatumResult:
    """Construct a bounded planar OCC TopoDS_Face representing a datum plane."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    n = plane.unit_normal()
    pln = gp_Pln(gp_Pnt(*plane.origin_mm), gp_Dir(*n))
    s = float(half_size_mm)
    face = BRepBuilderAPI_MakeFace(pln, -s, s, -s, s).Face()
    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    return OccDatumResult(
        kind="datum_plane",
        valid=bool(BRepCheck_Analyzer(face).IsValid()),
        length_or_area=float(props.Mass()),
        shape=face,
    )


def build_occ_projected_wire_on_plane(
    points_3d_mm: Sequence[Vec3],
    plane: DatumPlaneSpec,
    *,
    direction: Vec3 | None = None,
) -> OccDatumResult:
    """Project a 3D polyline onto a datum plane and return a BRepCheck-valid OCC Wire."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt

    projected = project_points_onto_plane(points_3d_mm, plane, direction=direction)
    poly = BRepBuilderAPI_MakePolygon()
    for pt in projected:
        poly.Add(gp_Pnt(*pt))
    wire = poly.Wire()
    props = GProp_GProps()
    brepgprop.LinearProperties(wire, props)
    return OccDatumResult(
        kind="projected_curve",
        valid=bool(BRepCheck_Analyzer(wire).IsValid()),
        length_or_area=float(props.Mass()),
        shape=wire,
    )


__all__ = [
    "CoordinateSystemSpec",
    "DatumAxisSpec",
    "DatumPlaneSpec",
    "DatumPointSpec",
    "OccDatumResult",
    "Vec3",
    "axis_from_two_points",
    "build_coordinate_system",
    "build_occ_datum_plane_face",
    "build_occ_projected_wire_on_plane",
    "intersect_plane_with_axis",
    "offset_datum_plane",
    "plane_from_three_points",
    "project_points_onto_plane",
    "split_polyline_by_plane",
]
