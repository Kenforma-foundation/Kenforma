"""Modular 2D/3D sketch-to-Wire/Face builder with loop closure & nested holes.

Pure-Python 2D polygon orientation, closure healing, and outer/hole containment
classification run without OpenCASCADE. OCC wire/face construction lazy-imports
``pythonocc-core`` only when building live ``TopoDS_Wire`` / ``TopoDS_Face``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]


@dataclass(frozen=True)
class SketchPlaneFrame:
    """Right-handed orthonormal sketch plane frame in millimeters."""

    origin_mm: Point3D = (0.0, 0.0, 0.0)
    x_axis: Point3D = (1.0, 0.0, 0.0)
    y_axis: Point3D = (0.0, 1.0, 0.0)
    z_axis: Point3D = (0.0, 0.0, 1.0)

    def to_3d(self, u_mm: float, v_mm: float) -> Point3D:
        ox, oy, oz = self.origin_mm
        xx, xy, xz = self.x_axis
        yx, yy, yz = self.y_axis
        return (
            ox + u_mm * xx + v_mm * yx,
            oy + u_mm * xy + v_mm * yy,
            oz + u_mm * xz + v_mm * yz,
        )

    @classmethod
    def xy(cls, z_offset_mm: float = 0.0) -> SketchPlaneFrame:
        return cls(origin_mm=(0.0, 0.0, float(z_offset_mm)))

    @classmethod
    def xz(cls, y_offset_mm: float = 0.0) -> SketchPlaneFrame:
        return cls(
            origin_mm=(0.0, float(y_offset_mm), 0.0),
            x_axis=(1.0, 0.0, 0.0),
            y_axis=(0.0, 0.0, 1.0),
            z_axis=(0.0, -1.0, 0.0),
        )


def _dist2d(a: Point2D, b: Point2D) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


@dataclass(frozen=True)
class SketchLoop2D:
    """2D polygonal sketch loop with orientation and containment helpers."""

    loop_id: str
    points_mm: tuple[Point2D, ...]
    closed: bool = True

    def clean_vertices(self, tol_mm: float = 1e-6) -> tuple[Point2D, ...]:
        """Deduplicate consecutive vertices and drop trailing duplicate of start."""
        pts: list[Point2D] = []
        for p in self.points_mm:
            if not pts or _dist2d(pts[-1], p) > tol_mm:
                pts.append((float(p[0]), float(p[1])))
        if len(pts) >= 2 and _dist2d(pts[0], pts[-1]) <= tol_mm:
            pts.pop()
        return tuple(pts)

    def signed_area_mm2(self) -> float:
        verts = self.clean_vertices()
        n = len(verts)
        if n < 3:
            return 0.0
        acc = 0.0
        for i in range(n):
            x0, y0 = verts[i]
            x1, y1 = verts[(i + 1) % n]
            acc += x0 * y1 - x1 * y0
        return 0.5 * acc

    def is_ccw(self) -> bool:
        return self.signed_area_mm2() > 0.0

    def oriented(self, *, ccw: bool) -> SketchLoop2D:
        verts = self.clean_vertices()
        if len(verts) < 3:
            return SketchLoop2D(self.loop_id, verts, closed=True)
        currently_ccw = self.signed_area_mm2() > 0.0
        if currently_ccw != ccw:
            verts = tuple(reversed(verts))
        return SketchLoop2D(self.loop_id, verts, closed=True)

    def contains_point(self, pt: Point2D) -> bool:
        """Even-odd ray casting test for strict interior containment."""
        verts = self.clean_vertices()
        n = len(verts)
        if n < 3:
            return False
        px, py = pt
        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = verts[i]
            xj, yj = verts[j]
            if (yi > py) != (yj > py):
                x_int = (xj - xi) * (py - yi) / (yj - yi) + xi
                if px < x_int:
                    inside = not inside
            j = i
        return inside


@dataclass(frozen=True)
class LoopHierarchy:
    """One outer CCW profile paired with zero or more CW inner island holes."""

    outer: SketchLoop2D
    holes: tuple[SketchLoop2D, ...] = ()

    @property
    def net_area_mm2(self) -> float:
        outer_a = abs(self.outer.signed_area_mm2())
        hole_a = sum(abs(h.signed_area_mm2()) for h in self.holes)
        return max(0.0, outer_a - hole_a)


def classify_nested_loops(
    loops: Sequence[SketchLoop2D],
    *,
    close_tol_mm: float = 1e-6,
) -> tuple[tuple[LoopHierarchy, ...], tuple[str, ...]]:
    """Close, orient, and nest 2D sketch loops into outer/hole hierarchies.

    Supports arbitrary nesting depth:
    - Depth 0, 2, 4... -> outer solid faces (oriented CCW)
    - Depth 1, 3, 5... -> inner holes of their immediate enclosing outer (CW)
    """
    warnings: list[str] = []
    valid_loops: list[SketchLoop2D] = []

    for lp in loops:
        verts = lp.clean_vertices(tol_mm=close_tol_mm)
        if len(verts) < 3:
            warnings.append(f"Loop {lp.loop_id!r} has fewer than 3 vertices; skipped.")
            continue
        if not lp.closed:
            warnings.append(f"Loop {lp.loop_id!r} was open; auto-closed for face build.")
        cleaned = SketchLoop2D(lp.loop_id, verts, closed=True)
        if abs(cleaned.signed_area_mm2()) <= close_tol_mm * close_tol_mm:
            warnings.append(f"Loop {lp.loop_id!r} has near-zero area; skipped.")
            continue
        valid_loops.append(cleaned)

    # Sort descending by absolute area so parents always precede children
    valid_loops.sort(key=lambda item: abs(item.signed_area_mm2()), reverse=True)

    parent_idx: list[int | None] = [None] * len(valid_loops)
    depths: list[int] = [0] * len(valid_loops)
    for idx, child in enumerate(valid_loops):
        probe = child.points_mm[0]
        # Smallest enclosing loop (last match before idx since sorted descending)
        best_parent: int | None = None
        for cand_idx in range(idx):
            if valid_loops[cand_idx].contains_point(probe):
                best_parent = cand_idx
        parent_idx[idx] = best_parent
        depths[idx] = 0 if best_parent is None else depths[best_parent] + 1

    holes_by_outer: dict[int, list[SketchLoop2D]] = {}
    outer_indices: list[int] = []
    for idx, lp in enumerate(valid_loops):
        if depths[idx] % 2 == 0:
            outer_indices.append(idx)
            holes_by_outer.setdefault(idx, [])
        else:
            p = parent_idx[idx]
            if p is not None:
                holes_by_outer.setdefault(p, []).append(lp.oriented(ccw=False))

    hierarchies = tuple(
        LoopHierarchy(
            outer=valid_loops[oi].oriented(ccw=True),
            holes=tuple(holes_by_outer.get(oi, ())),
        )
        for oi in outer_indices
    )
    return hierarchies, tuple(warnings)


@dataclass(frozen=True)
class WireBuildResult:
    """Result of building OCC wires/faces from 2D sketch loops."""

    valid: bool
    n_outer_faces: int
    n_holes: int
    total_area_mm2: float
    shape: Any
    warnings: tuple[str, ...] = ()


def build_occ_wire_2d(
    loop: SketchLoop2D,
    plane: SketchPlaneFrame | None = None,
) -> Any:
    """Build a closed OCC TopoDS_Wire from a 2D polygonal loop on a plane."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    frame = plane or SketchPlaneFrame.xy()
    verts = loop.clean_vertices()
    if len(verts) < 3:
        raise ValueError(f"Loop {loop.loop_id!r} needs at least 3 vertices")
    poly = BRepBuilderAPI_MakePolygon()
    for u, v in verts:
        x, y, z = frame.to_3d(u, v)
        poly.Add(gp_Pnt(x, y, z))
    poly.Close()
    if not poly.IsDone():
        raise RuntimeError(f"Failed to build OCC wire for loop {loop.loop_id!r}")
    return poly.Wire()


def build_occ_wire_3d(
    points_3d: Sequence[Point3D],
    *,
    closed: bool = False,
) -> Any:
    """Build an open or closed 3D OCC TopoDS_Wire through 3D points (mm)."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    if len(points_3d) < 2:
        raise ValueError("3D wire requires at least 2 points")
    poly = BRepBuilderAPI_MakePolygon()
    for x, y, z in points_3d:
        poly.Add(gp_Pnt(float(x), float(y), float(z)))
    if closed:
        poly.Close()
    if not poly.IsDone():
        raise RuntimeError("Failed to build 3D OCC wire")
    return poly.Wire()


def build_occ_faces_from_loops(
    loops: Sequence[SketchLoop2D],
    plane: SketchPlaneFrame | None = None,
    *,
    close_tol_mm: float = 1e-6,
) -> WireBuildResult:
    """Build BRepCheck-valid planar OCC faces (with nested holes) from 2D loops."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound

    frame = plane or SketchPlaneFrame.xy()
    hierarchies, warnings = classify_nested_loops(loops, close_tol_mm=close_tol_mm)
    if not hierarchies:
        return WireBuildResult(
            valid=False,
            n_outer_faces=0,
            n_holes=0,
            total_area_mm2=0.0,
            shape=None,
            warnings=warnings,
        )

    faces: list[Any] = []
    total_holes = 0
    for hier in hierarchies:
        outer_wire = build_occ_wire_2d(hier.outer, frame)
        face_maker = BRepBuilderAPI_MakeFace(outer_wire, True)
        for hole in hier.holes:
            hole_wire = build_occ_wire_2d(hole, frame)
            face_maker.Add(hole_wire)
            total_holes += 1
        face_maker.Build()
        if not face_maker.IsDone():
            raise RuntimeError(f"MakeFace failed for outer loop {hier.outer.loop_id!r}")
        faces.append(face_maker.Face())

    if len(faces) == 1:
        result_shape = faces[0]
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        for f in faces:
            builder.Add(comp, f)
        result_shape = comp

    props = GProp_GProps()
    brepgprop.SurfaceProperties(result_shape, props)
    area_mm2 = float(props.Mass())
    valid = bool(BRepCheck_Analyzer(result_shape).IsValid())
    return WireBuildResult(
        valid=valid,
        n_outer_faces=len(faces),
        n_holes=total_holes,
        total_area_mm2=area_mm2,
        shape=result_shape,
        warnings=warnings,
    )


__all__ = [
    "LoopHierarchy",
    "Point2D",
    "Point3D",
    "SketchLoop2D",
    "SketchPlaneFrame",
    "WireBuildResult",
    "build_occ_faces_from_loops",
    "build_occ_wire_2d",
    "build_occ_wire_3d",
    "classify_nested_loops",
]
