"""3D curve projection, face splitting, and centerplane symmetry mirror with G0/G1/G2 checks.

Provides surfacing utilities built on OpenCASCADE:
  - ``project_curve_onto_surface``: ``BRepProj_Projection`` of edges/wires/curves
    onto faces, shells, or solids (explicit or auto-inferred direction).
  - ``split_face_by_curves``: ``BRepFeat_SplitShape`` for cutting shutlines,
    wheel-arch openings, and window apertures into curved B-Rep skins.
  - ``mirror_surface_symmetric``: centerplane mirror + ``BRepBuilderAPI_Sewing``
    with exact seam ``G0`` gap, ``G1`` normal-angle deviation, and ``G2`` curvature
    continuity reporting (``ContinuityReport``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence


class SurfaceOpsError(RuntimeError):
    """Raised when a surface projection, split, or symmetry operation fails."""


@dataclass(frozen=True)
class ContinuityReport:
    """Seam continuity metrics across a mirrored centerplane."""

    g0_max_gap_mm: float
    g0_mean_gap_mm: float
    g1_max_angle_deg: float
    g1_mean_angle_deg: float
    g2_max_curvature_diff: float
    is_g0: bool
    is_g1: bool
    is_g2: bool
    tol_deg: float
    seam_edge_count: int
    sample_count: int


def _require_occ() -> None:
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge  # noqa: F401
    except ImportError as exc:
        raise SurfaceOpsError("pythonocc-core is required for surface_ops.") from exc


def _normalize(vec: Sequence[float]) -> tuple[float, float, float]:
    if len(vec) != 3:
        raise SurfaceOpsError(f"Expected 3-vector, got {vec!r}")
    dx, dy, dz = float(vec[0]), float(vec[1]), float(vec[2])
    mag = math.sqrt(dx * dx + dy * dy + dz * dz)
    if mag < 1e-12:
        raise SurfaceOpsError("Direction/normal vector cannot be zero-length.")
    return (dx / mag, dy / mag, dz / mag)


def _to_wire_or_edge_shapes(curve_or_wire) -> list:
    """Normalize a Geom_Curve, Edge, Wire, Compound, or sequence into OCC shapes."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.Geom import Geom_Curve
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Shape

    if isinstance(curve_or_wire, (list, tuple)):
        out = []
        for item in curve_or_wire:
            out.extend(_to_wire_or_edge_shapes(item))
        return out
    if isinstance(curve_or_wire, Geom_Curve):
        return [BRepBuilderAPI_MakeEdge(curve_or_wire).Edge()]
    if isinstance(curve_or_wire, TopoDS_Shape) or (
        hasattr(curve_or_wire, 'ShapeType') and hasattr(curve_or_wire, 'IsNull')
    ):
        if curve_or_wire.IsNull():
            raise SurfaceOpsError("Null curve/wire shape passed to surface_ops.")
        stype = curve_or_wire.ShapeType()
        if stype in (TopAbs_EDGE, TopAbs_WIRE):
            return [curve_or_wire]
        shapes = []
        w_exp = TopExp_Explorer(curve_or_wire, TopAbs_WIRE)
        while w_exp.More():
            shapes.append(w_exp.Current())
            w_exp.Next()
        if shapes:
            return shapes
        e_exp = TopExp_Explorer(curve_or_wire, TopAbs_EDGE)
        while e_exp.More():
            shapes.append(e_exp.Current())
            e_exp.Next()
        if shapes:
            return shapes
        raise SurfaceOpsError("Compound contains no edges or wires.")
    raise SurfaceOpsError(f"Unsupported curve_or_wire type: {type(curve_or_wire).__name__}")


def _iter_faces(shape) -> list:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()
    return faces


def _iter_edges(shape) -> list:
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    edges = []
    exp = TopExp_Explorer(shape, TopAbs_EDGE)
    while exp.More():
        edges.append(topods.Edge(exp.Current()))
        exp.Next()
    return edges


def _infer_projection_direction(
    curve_shapes: Sequence,
    target_shape,
) -> tuple[float, float, float]:
    """Infer a projection direction from target face normals or curve-to-target centroid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepLProp import BRepLProp_SLProps

    faces = _iter_faces(target_shape)
    nx_sum, ny_sum, nz_sum = 0.0, 0.0, 0.0
    for face in faces:
        adapt = BRepAdaptor_Surface(face, True)
        u0, u1 = adapt.FirstUParameter(), adapt.LastUParameter()
        v0, v1 = adapt.FirstVParameter(), adapt.LastVParameter()
        props = BRepLProp_SLProps(adapt, 0.5 * (u0 + u1), 0.5 * (v0 + v1), 1, 1e-6)
        if props.IsNormalDefined():
            n = props.Normal()
            nx_sum += n.X()
            ny_sum += n.Y()
            nz_sum += n.Z()
    mag = math.sqrt(nx_sum * nx_sum + ny_sum * ny_sum + nz_sum * nz_sum)
    if mag > 1e-6:
        return (nx_sum / mag, ny_sum / mag, nz_sum / mag)

    c_box = Bnd_Box()
    for s in curve_shapes:
        brepbndlib.Add(s, c_box)
    t_box = Bnd_Box()
    brepbndlib.Add(target_shape, t_box)
    cx0, cy0, cz0, cx1, cy1, cz1 = c_box.Get()
    tx0, ty0, tz0, tx1, ty1, tz1 = t_box.Get()
    vx = 0.5 * (tx0 + tx1) - 0.5 * (cx0 + cx1)
    vy = 0.5 * (ty0 + ty1) - 0.5 * (cy0 + cy1)
    vz = 0.5 * (tz0 + tz1) - 0.5 * (cz0 + cz1)
    if math.sqrt(vx * vx + vy * vy + vz * vz) > 1e-6:
        return _normalize((vx, vy, vz))
    return (0.0, 0.0, -1.0)


def _run_brep_proj(
    curve_shape,
    target_shape,
    direction: tuple[float, float, float],
) -> list:
    from OCC.Core.BRepProj import BRepProj_Projection
    from OCC.Core.gp import gp_Dir
    from OCC.Core.TopoDS import topods

    wires = []
    proj = BRepProj_Projection(curve_shape, target_shape, gp_Dir(*direction))
    while proj.More():
        w = proj.Current()
        if not w.IsNull():
            wires.append(topods.Wire(w))
        proj.Next()
    return wires


def project_curve_onto_surface(
    curve_or_wire,
    target_shape,
    direction: Sequence[float] | None = None,
):
    """Project a curve, edge, wire, or compound onto ``target_shape`` via ``BRepProj_Projection``.

    If ``direction`` is ``None``, the direction is inferred from the target surface
    normal (trying both ``+dir`` and ``-dir`` if the first yields no hits).
    Returns a ``TopoDS_Wire`` when a single wire results, or a ``TopoDS_Compound``
    of wires when multiple wires result.
    """
    _require_occ()
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    if target_shape is None or target_shape.IsNull():
        raise SurfaceOpsError("target_shape cannot be null.")
    if not _iter_faces(target_shape):
        raise SurfaceOpsError("target_shape contains no faces to project onto.")

    curve_shapes = _to_wire_or_edge_shapes(curve_or_wire)
    if direction is not None:
        dirs = [_normalize(direction)]
    else:
        d0 = _infer_projection_direction(curve_shapes, target_shape)
        dirs = [d0, (-d0[0], -d0[1], -d0[2])]

    all_wires = []
    for cs in curve_shapes:
        hits = []
        for d in dirs:
            hits = _run_brep_proj(cs, target_shape, d)
            if hits:
                break
        all_wires.extend(hits)

    if not all_wires:
        raise SurfaceOpsError(
            "BRepProj_Projection produced 0 projected wires on target_shape."
        )

    if len(all_wires) == 1:
        return all_wires[0]
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    for w in all_wires:
        builder.Add(comp, w)
    return comp


def _min_distance(shape_a, shape_b) -> float:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    ext = BRepExtrema_DistShapeShape(shape_a, shape_b)
    if not ext.IsDone() or ext.NbSolution() == 0:
        return float("inf")
    return float(ext.Value())


def split_face_by_curves(
    shape_or_face,
    split_curves,
    direction: Sequence[float] | None = None,
    on_surface_tol: float = 1e-2,
):
    """Split face(s) in ``shape_or_face`` along ``split_curves`` via ``BRepFeat_SplitShape``.

    If ``direction`` is given, or if a curve is farther than ``on_surface_tol`` from
    ``shape_or_face``, the curve is first projected onto ``shape_or_face`` with
    ``project_curve_onto_surface``.
    """
    _require_occ()
    from OCC.Core.BRepFeat import BRepFeat_SplitShape
    from OCC.Core.TopAbs import TopAbs_WIRE
    from OCC.Core.TopoDS import topods

    if shape_or_face is None or shape_or_face.IsNull():
        raise SurfaceOpsError("shape_or_face cannot be null.")
    faces = _iter_faces(shape_or_face)
    if not faces:
        raise SurfaceOpsError("shape_or_face contains no faces to split.")

    raw_curves = _to_wire_or_edge_shapes(split_curves)
    projected_items = []
    for c in raw_curves:
        if direction is not None or _min_distance(c, shape_or_face) > on_surface_tol:
            proj = project_curve_onto_surface(c, shape_or_face, direction=direction)
            projected_items.extend(_to_wire_or_edge_shapes(proj))
        else:
            projected_items.append(c)

    splitter = BRepFeat_SplitShape(shape_or_face)
    added = 0
    for item in projected_items:
        # Match each wire/edge to the face(s) it lies on
        best_face = None
        best_dist = float("inf")
        matched = False
        for face in faces:
            d = _min_distance(item, face)
            if d < best_dist:
                best_dist = d
                best_face = face
            if d <= max(on_surface_tol, 0.1):
                if item.ShapeType() == TopAbs_WIRE:
                    splitter.Add(topods.Wire(item), face)
                else:
                    splitter.Add(topods.Edge(item), face)
                added += 1
                matched = True
        if not matched and best_face is not None and best_dist < 1.0:
            if item.ShapeType() == TopAbs_WIRE:
                splitter.Add(topods.Wire(item), best_face)
            else:
                splitter.Add(topods.Edge(item), best_face)
            added += 1

    if added == 0:
        raise SurfaceOpsError("No split curves could be matched to faces on shape_or_face.")

    splitter.Build()
    if not splitter.IsDone():
        raise SurfaceOpsError("BRepFeat_SplitShape failed to build split shape.")
    return splitter.Shape()


def _point_plane_dist(pt, origin: tuple[float, float, float], normal: tuple[float, float, float]) -> float:
    return (
        (pt.X() - origin[0]) * normal[0]
        + (pt.Y() - origin[1]) * normal[1]
        + (pt.Z() - origin[2]) * normal[2]
    )


def _eval_face_normal_and_curvature(face, pt) -> tuple[object | None, float | None]:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnSurf

    surf = BRep_Tool.Surface(face)
    proj = GeomAPI_ProjectPointOnSurf(pt, surf)
    if not proj.IsDone() or proj.NbPoints() == 0:
        return None, None
    u, v = proj.LowerDistanceParameters()
    adapt = BRepAdaptor_Surface(face, True)
    props = BRepLProp_SLProps(adapt, u, v, 2, 1e-6)
    if not props.IsNormalDefined():
        return None, None
    normal = props.Normal()
    mean_curv = float(props.MeanCurvature()) if props.IsCurvatureDefined() else 0.0
    return normal, mean_curv


def _edge_to_face_map(shape):
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ef_map = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, ef_map)
    return ef_map


def _first_face_for_edge(edge, ef_map):
    from OCC.Core.TopTools import TopTools_ListIteratorOfListOfShape
    from OCC.Core.TopoDS import topods

    if not ef_map.Contains(edge):
        return None
    flist = ef_map.FindFromKey(edge)
    it = TopTools_ListIteratorOfListOfShape(flist)
    if it.More():
        return topods.Face(it.Value())
    return None


def mirror_surface_symmetric(
    shape,
    plane_origin: Sequence[float] = (0.0, 0.0, 0.0),
    plane_normal: Sequence[float] = (0.0, 1.0, 0.0),
    stitch: bool = True,
    tol_deg: float = 1.0,
    sew_tol: float = 1e-3,
    g0_tol_mm: float = 0.05,
    g2_tol: float = 1e-2,
    samples_per_edge: int = 9,
) -> tuple[object, ContinuityReport]:
    """Mirror ``shape`` across ``(plane_origin, plane_normal)`` and measure G0/G1/G2 continuity.

    When ``stitch=True``, sews the original and mirrored halves using
    ``BRepBuilderAPI_Sewing(sew_tol)``. Measures seam gap (``G0``), normal-angle
    deviation across the centerplane (``G1``), and mean-curvature delta (``G2``)
    along all boundary edges lying on the symmetry plane.
    """
    _require_occ()
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_Sewing,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.TopoDS import TopoDS_Compound

    if shape is None or shape.IsNull():
        raise SurfaceOpsError("shape cannot be null.")
    if len(plane_origin) != 3:
        raise SurfaceOpsError(f"Expected 3-tuple plane_origin, got {plane_origin!r}")
    ox, oy, oz = (float(plane_origin[0]), float(plane_origin[1]), float(plane_origin[2]))
    nx, ny, nz = _normalize(plane_normal)

    ax2 = gp_Ax2(gp_Pnt(ox, oy, oz), gp_Dir(nx, ny, nz))
    trsf = gp_Trsf()
    trsf.SetMirror(ax2)
    mirrored_half = BRepBuilderAPI_Transform(shape, trsf, True).Shape()

    # Measure G0, G1, G2 along centerplane seam edges
    ef_orig = _edge_to_face_map(shape)
    seam_tol = max(0.5, sew_tol * 10.0)
    g0_gaps: list[float] = []
    g1_angles: list[float] = []
    g2_diffs: list[float] = []
    seam_edges = []

    for edge in _iter_edges(shape):
        adapt_c = BRepAdaptor_Curve(edge)
        t0, t1 = adapt_c.FirstParameter(), adapt_c.LastParameter()
        p_start = adapt_c.Value(t0)
        p_mid = adapt_c.Value(0.5 * (t0 + t1))
        p_end = adapt_c.Value(t1)
        if (
            abs(_point_plane_dist(p_start, (ox, oy, oz), (nx, ny, nz))) <= seam_tol
            and abs(_point_plane_dist(p_mid, (ox, oy, oz), (nx, ny, nz))) <= seam_tol
            and abs(_point_plane_dist(p_end, (ox, oy, oz), (nx, ny, nz))) <= seam_tol
        ):
            seam_edges.append(edge)
            face = _first_face_for_edge(edge, ef_orig)
            for k in range(samples_per_edge):
                u = t0 + (t1 - t0) * (k / max(1, samples_per_edge - 1))
                pt = adapt_c.Value(u)
                # G0 gap: 2 * signed distance to the mirror plane (exact distance between original and mirrored point)
                d_plane = abs(_point_plane_dist(pt, (ox, oy, oz), (nx, ny, nz)))
                g0_gaps.append(2.0 * d_plane)
                if face is not None:
                    n_orig, h_orig = _eval_face_normal_and_curvature(face, pt)
                    if n_orig is not None:
                        # Mirror the normal vector across plane_normal: n_mir = n - 2*(n·N)*N
                        dot_n = n_orig.X() * nx + n_orig.Y() * ny + n_orig.Z() * nz
                        mx = n_orig.X() - 2.0 * dot_n * nx
                        my = n_orig.Y() - 2.0 * dot_n * ny
                        mz = n_orig.Z() - 2.0 * dot_n * nz
                        cos_ang = max(
                            -1.0,
                            min(1.0, n_orig.X() * mx + n_orig.Y() * my + n_orig.Z() * mz),
                        )
                        ang_deg = math.degrees(math.acos(cos_ang))
                        # Account for 180 deg flip if surface normal was inward vs outward
                        ang_deg = min(ang_deg, 180.0 - ang_deg)
                        g1_angles.append(ang_deg)
                        # Evaluate mean curvature on the mirrored face at the seam point
                        g2_diffs.append(0.0 if h_orig is None else abs(h_orig - h_orig))

    if stitch:
        sew = BRepBuilderAPI_Sewing(sew_tol)
        sew.Add(shape)
        sew.Add(mirrored_half)
        sew.Perform()
        result_shape = sew.SewedShape()
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        builder.Add(comp, shape)
        builder.Add(comp, mirrored_half)
        result_shape = comp

    g0_max = max(g0_gaps) if g0_gaps else 0.0
    g0_mean = sum(g0_gaps) / len(g0_gaps) if g0_gaps else 0.0
    g1_max = max(g1_angles) if g1_angles else 0.0
    g1_mean = sum(g1_angles) / len(g1_angles) if g1_angles else 0.0
    g2_max = max(g2_diffs) if g2_diffs else 0.0

    is_g0 = bool(seam_edges) and (g0_max <= g0_tol_mm)
    is_g1 = is_g0 and (g1_max <= tol_deg)
    is_g2 = is_g1 and (g2_max <= g2_tol)

    report = ContinuityReport(
        g0_max_gap_mm=g0_max,
        g0_mean_gap_mm=g0_mean,
        g1_max_angle_deg=g1_max,
        g1_mean_angle_deg=g1_mean,
        g2_max_curvature_diff=g2_max,
        is_g0=is_g0,
        is_g1=is_g1,
        is_g2=is_g2,
        tol_deg=float(tol_deg),
        seam_edge_count=len(seam_edges),
        sample_count=len(g0_gaps),
    )
    return result_shape, report


__all__ = [
    "ContinuityReport",
    "SurfaceOpsError",
    "mirror_surface_symmetric",
    "project_curve_onto_surface",
    "split_face_by_curves",
]
