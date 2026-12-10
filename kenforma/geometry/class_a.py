"""Open-surface loft (ThruSections / pipe / Coons-Curved bays) and N-sided fill.

Provides OpenCASCADE B-Rep surfacing primitives:
  - ``build_surface_loft(sections, guides=None, continuity="G2", ruled=False)``
  - ``build_surface_fill(boundary_edges, adjacent_faces=None, continuity="G1", interior_points=None)``

Each multi-guide bay is a Coons/Curved BSpline patch. Adjacent bays meet
G0 (sewn). ``continuity`` selects the patch style (G0 -> Stretch, G1 -> Coons,
G2 -> Curved) for multi-guide lofts and the ThruSections continuity for
guide-less lofts.

All coordinates are in the caller's OCC model units (typically millimetres in Kenforma).
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence


class ClassASurfacingError(RuntimeError):
    """Raised when a surface loft or N-sided fill fails to build."""


def _require_occ():
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace  # noqa: F401
    except ImportError as exc:
        raise ClassASurfacingError("pythonocc-core is required for Class-A surfacing.") from exc


def _continuity_enum(continuity: str, *, use_c: bool = False):
    from OCC.Core.GeomAbs import GeomAbs_C0, GeomAbs_C1, GeomAbs_C2, GeomAbs_G1, GeomAbs_G2

    key = (continuity or "G2").strip().upper()
    if key in ("C0", "G0"):
        return GeomAbs_C0
    if key in ("C1", "G1"):
        return GeomAbs_C1 if use_c else GeomAbs_G1
    if key in ("C2", "G2"):
        return GeomAbs_C2 if use_c else GeomAbs_G2
    raise ValueError(f"Unsupported continuity {continuity!r}; expected 'G0'/'C0', 'G1'/'C1', or 'G2'/'C2'.")


def _to_wire(obj):
    """Convert a TopoDS_Wire, TopoDS_Edge, or Geom_Curve to a TopoDS_Wire."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.Geom import Geom_Curve
    from OCC.Core.TopoDS import TopoDS_Edge, TopoDS_Wire

    if isinstance(obj, TopoDS_Wire):
        return obj
    if isinstance(obj, TopoDS_Edge):
        wb = BRepBuilderAPI_MakeWire(obj)
        if not wb.IsDone():
            raise ClassASurfacingError("Failed to wrap edge into wire.")
        return wb.Wire()
    if isinstance(obj, Geom_Curve):
        eb = BRepBuilderAPI_MakeEdge(obj)
        if not eb.IsDone():
            raise ClassASurfacingError("Failed to create edge from Geom_Curve.")
        wb = BRepBuilderAPI_MakeWire(eb.Edge())
        if not wb.IsDone():
            raise ClassASurfacingError("Failed to wrap curve edge into wire.")
        return wb.Wire()
    raise TypeError(f"Expected TopoDS_Wire, TopoDS_Edge, or Geom_Curve; got {type(obj).__name__}.")


def _to_edges(obj) -> list:
    """Extract TopoDS_Edge list from a TopoDS_Edge, TopoDS_Wire, or Geom_Curve."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.Geom import Geom_Curve
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Edge, TopoDS_Wire, topods

    if isinstance(obj, TopoDS_Edge):
        return [obj]
    if isinstance(obj, Geom_Curve):
        eb = BRepBuilderAPI_MakeEdge(obj)
        if not eb.IsDone():
            raise ClassASurfacingError("Failed to create edge from Geom_Curve.")
        return [eb.Edge()]
    if isinstance(obj, TopoDS_Wire):
        edges = []
        exp = TopExp_Explorer(obj, TopAbs_EDGE)
        while exp.More():
            edges.append(topods.Edge(exp.Current()))
            exp.Next()
        if not edges:
            raise ClassASurfacingError("Wire contains no edges.")
        return edges
    raise TypeError(f"Expected TopoDS_Edge, TopoDS_Wire, or Geom_Curve; got {type(obj).__name__}.")


def _wire_to_bspline_curve(wire):
    """Convert a single-edge or multi-edge wire to a single Geom_BSplineCurve."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve
    from OCC.Core.Geom import Geom_BSplineCurve
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline
    from OCC.Core.GeomAbs import GeomAbs_C2
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    edges = []
    exp = TopExp_Explorer(wire, TopAbs_EDGE)
    while exp.More():
        edges.append(topods.Edge(exp.Current()))
        exp.Next()
    if len(edges) == 1:
        curve, _u0, _u1 = BRep_Tool.Curve(edges[0])
        bspline = Geom_BSplineCurve.DownCast(curve)
        if bspline is not None:
            copied = Geom_BSplineCurve.DownCast(bspline.Copy())
            return copied if copied is not None else bspline

    adaptor = BRepAdaptor_CompCurve(wire)
    u0 = adaptor.FirstParameter()
    u1 = adaptor.LastParameter()
    n_pts = 33
    arr = TColgp_Array1OfPnt(1, n_pts)
    for i in range(n_pts):
        u = u0 + (u1 - u0) * (i / (n_pts - 1))
        arr.SetValue(i + 1, adaptor.Value(u))
    fit = GeomAPI_PointsToBSpline(arr, 3, 8, GeomAbs_C2, 1.0e-4)
    if not fit.IsDone():
        raise ClassASurfacingError("Failed to convert wire to BSpline curve.")
    return fit.Curve()


def _orient_pair(c0, c1):
    """Ensure c1 runs in the same general start->end direction as c0."""
    p0_start = c0.Value(c0.FirstParameter())
    p1_start = c1.Value(c1.FirstParameter())
    p1_end = c1.Value(c1.LastParameter())
    if p0_start.Distance(p1_end) < p0_start.Distance(p1_start):
        return c1.Reversed()
    return c1


def _trim_curve_between_points(curve, p_start, p_end):
    """Extract a Geom_BSplineCurve sub-segment with exact corner endpoints p_start and p_end."""
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline, GeomAPI_ProjectPointOnCurve
    from OCC.Core.GeomAbs import GeomAbs_C2
    from OCC.Core.TColgp import TColgp_Array1OfPnt

    proj0 = GeomAPI_ProjectPointOnCurve(p_start, curve)
    proj1 = GeomAPI_ProjectPointOnCurve(p_end, curve)
    if proj0.NbPoints() == 0 or proj1.NbPoints() == 0:
        raise ClassASurfacingError("Guide/section curves do not intersect within projection range.")
    u0 = proj0.LowerDistanceParameter()
    u1 = proj1.LowerDistanceParameter()
    n_pts = 21
    arr = TColgp_Array1OfPnt(1, n_pts)
    arr.SetValue(1, p_start)
    for i in range(1, n_pts - 1):
        u = u0 + (u1 - u0) * (i / (n_pts - 1))
        arr.SetValue(i + 1, curve.Value(u))
    arr.SetValue(n_pts, p_end)
    fit = GeomAPI_PointsToBSpline(arr, 3, 8, GeomAbs_C2, 1.0e-4)
    if not fit.IsDone():
        raise ClassASurfacingError("Failed to trim curve segment.")
    seg = fit.Curve()
    # Snap first/last poles so GeomFill_BSplineCurves sees exact 0.0 mm coincidence
    seg.SetPole(1, p_start)
    seg.SetPole(seg.NbPoles(), p_end)
    return seg


def _curve_curve_meet(sec_curve, guide_curve, i: int, j: int):
    """True section/guide intersection via extrema, with sample+project refine fallback.

    Raises ClassASurfacingError when the minimum distance exceeds 1e-3 mm.
    """
    from OCC.Core.GeomAPI import GeomAPI_ExtremaCurveCurve, GeomAPI_ProjectPointOnCurve
    from OCC.Core.gp import gp_Pnt

    best_d = float("inf")
    best_p_sec = None
    extrema_ok = False

    try:
        extrema = GeomAPI_ExtremaCurveCurve(sec_curve, guide_curve)
        if extrema.NbExtrema() > 0:
            best_d = float(extrema.LowerDistance())
            p1 = gp_Pnt()
            p2 = gp_Pnt()
            extrema.NearestPoints(p1, p2)
            best_p_sec = p1
            extrema_ok = True
    except RuntimeError:
        pass

    if not extrema_ok:
        # Fallback: 33-sample closest approach, then refine by alternating projection.
        u_a, u_b = sec_curve.FirstParameter(), sec_curve.LastParameter()
        sample_p = None
        for k in range(33):
            pt = sec_curve.Value(u_a + (u_b - u_a) * (k / 32.0))
            proj = GeomAPI_ProjectPointOnCurve(pt, guide_curve)
            if proj.NbPoints() > 0 and proj.LowerDistance() < best_d:
                best_d = float(proj.LowerDistance())
                sample_p = pt
        if sample_p is not None:
            p_sec = sample_p
            p_guide = sample_p
            for _ in range(8):
                proj_g = GeomAPI_ProjectPointOnCurve(p_sec, guide_curve)
                if proj_g.NbPoints() == 0:
                    break
                p_guide = proj_g.NearestPoint()
                proj_s = GeomAPI_ProjectPointOnCurve(p_guide, sec_curve)
                if proj_s.NbPoints() == 0:
                    break
                p_sec = proj_s.NearestPoint()
            best_d = float(p_sec.Distance(p_guide))
            best_p_sec = p_sec

    if best_p_sec is None:
        raise ClassASurfacingError(
            f"Surface loft: guide {j} does not meet section {i} (gap inf mm)."
        )
    if best_d > 1e-3:
        raise ClassASurfacingError(
            f"Surface loft: guide {j} does not meet section {i} (gap {best_d:.3g} mm)."
        )
    return best_p_sec


def _build_multi_guide_network(sec_wires: list, guide_wires: list, continuity: str):
    """Build a multi-patch Coons/Curved Gordon surface network over S sections x G guides.

    Each bay is a Coons/Curved BSpline patch (G0 -> Stretch, G1 -> Coons,
    G2 -> Curved). Adjacent bays meet G0 (sewn at 1e-3 mm).
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing
    from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnCurve
    from OCC.Core.GeomFill import (
        GeomFill_BSplineCurves,
        GeomFill_CoonsStyle,
        GeomFill_CurvedStyle,
        GeomFill_StretchStyle,
    )

    sec_curves = [_wire_to_bspline_curve(w) for w in sec_wires]
    guide_curves = [_wire_to_bspline_curve(w) for w in guide_wires]

    # Align all sections to section[0] and all guides to guide[0]
    sec_curves = [sec_curves[0]] + [_orient_pair(sec_curves[0], c) for c in sec_curves[1:]]
    guide_curves = [guide_curves[0]] + [_orient_pair(guide_curves[0], g) for g in guide_curves[1:]]

    # Order guides transversely along section[0] parameter
    def _guide_u_on_sec0(g):
        p_mid = g.Value(g.FirstParameter())
        proj = GeomAPI_ProjectPointOnCurve(p_mid, sec_curves[0])
        return proj.LowerDistanceParameter() if proj.NbPoints() > 0 else 0.0

    guide_curves.sort(key=_guide_u_on_sec0)

    key = (continuity or "G2").strip().upper()
    if key in ("G0", "C0"):
        style = GeomFill_StretchStyle
    elif key in ("G1", "C1"):
        style = GeomFill_CoonsStyle
    else:
        style = GeomFill_CurvedStyle

    # True section/guide intersections (extrema, with sample+project refine)
    grid_pts = []
    for i, sc in enumerate(sec_curves):
        row = []
        for j, gc in enumerate(guide_curves):
            row.append(_curve_curve_meet(sc, gc, i, j))
        grid_pts.append(row)

    sewer = BRepBuilderAPI_Sewing(1.0e-3)
    faces = []
    for i in range(len(sec_curves) - 1):
        for j in range(len(guide_curves) - 1):
            p00 = grid_pts[i][j]
            p01 = grid_pts[i][j + 1]
            p10 = grid_pts[i + 1][j]
            p11 = grid_pts[i + 1][j + 1]

            c_u0 = _trim_curve_between_points(sec_curves[i], p00, p01)
            c_u1 = _trim_curve_between_points(sec_curves[i + 1], p10, p11)
            c_v0 = _trim_curve_between_points(guide_curves[j], p00, p10)
            c_v1 = _trim_curve_between_points(guide_curves[j + 1], p01, p11)

            try:
                gf = GeomFill_BSplineCurves(c_u0, c_v1, c_u1, c_v0, style)
            except Exception:
                gf = GeomFill_BSplineCurves(c_u0, c_v1, c_u1, c_v0, GeomFill_CoonsStyle)
            surf = gf.Surface()
            fb = BRepBuilderAPI_MakeFace(surf, 1.0e-5)
            if not fb.IsDone():
                raise ClassASurfacingError(f"Failed to make face for Gordon bay ({i}, {j}).")
            face = fb.Face()
            faces.append(face)
            sewer.Add(face)

    if len(faces) == 1:
        return faces[0]
    sewer.Perform()
    return sewer.SewedShape()


def build_surface_loft(
    sections: Sequence,
    guides: Sequence | None = None,
    continuity: str = "G2",
    ruled: bool = False,
):
    """Build an open or closed surface loft through 2+ sections.

    Each multi-guide bay is a Coons/Curved BSpline patch. Adjacent bays
    meet G0 (sewn). ``continuity`` selects the patch style (G0 -> Stretch,
    G1 -> Coons, G2 -> Curved) for multi-guide lofts and the ThruSections
    continuity for guide-less lofts. With one guide, the sections are
    swept along the guide as a path.

    Args:
        sections: 2 or more ``TopoDS_Wire``, ``TopoDS_Edge``, or ``Geom_Curve`` profiles.
        guides: Optional 1 or more guide curves/wires intersecting the sections.
        continuity: ``"G0"``/``"C0"``, ``"G1"``/``"C1"``, or ``"G2"``/``"C2"``.
        ruled: When True (and no guides), build a ruled C0 spanwise surface.

    Returns:
        ``TopoDS_Shape`` (surface face or sewn shell) validated by ``BRepCheck_Analyzer``.
    """
    _require_occ()
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections

    if len(sections) < 2:
        raise ClassASurfacingError("build_surface_loft requires at least 2 section profiles.")

    sec_wires = [_to_wire(s) for s in sections]
    guide_wires = [_to_wire(g) for g in guides] if guides else []
    cont_enum = _continuity_enum(continuity, use_c=True)

    if not guide_wires:
        maker = BRepOffsetAPI_ThruSections(False, bool(ruled))
        if hasattr(maker, "SetSmoothing"):
            maker.SetSmoothing(not bool(ruled))
        if hasattr(maker, "SetContinuity"):
            maker.SetContinuity(cont_enum)
        if hasattr(maker, "CheckCompatibility"):
            maker.CheckCompatibility(True)
        for w in sec_wires:
            maker.AddWire(w)
        maker.Build()
        if not maker.IsDone():
            raise ClassASurfacingError("BRepOffsetAPI_ThruSections surface loft failed.")
        shape = maker.Shape()
    elif len(guide_wires) == 1:
        # One guide is the MakePipeShell spine: sections are swept along it as a path.
        pipe = BRepOffsetAPI_MakePipeShell(guide_wires[0])
        for w in sec_wires:
            pipe.Add(w, False, False)
        pipe.Build()
        if not pipe.IsDone():
            raise ClassASurfacingError("BRepOffsetAPI_MakePipeShell 1-guide surface loft failed.")
        shape = pipe.Shape()
    else:
        shape = _build_multi_guide_network(sec_wires, guide_wires, continuity=continuity)

    if shape is None or shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        raise ClassASurfacingError("Resulting surface loft failed BRepCheck validation.")
    return shape


def build_surface_fill(
    boundary_edges: Sequence,
    adjacent_faces: Sequence | Mapping[int, object] | None = None,
    continuity: str = "G1",
    interior_points: Iterable[tuple[float, float, float]] | None = None,
):
    """Build an N-sided fill surface patch (3, 4, 5, 6+ edges) via BRepOffsetAPI_MakeFilling.

    Args:
        boundary_edges: 3 or more ``TopoDS_Edge``, ``TopoDS_Wire``, or ``Geom_Curve`` forming a closed loop.
        adjacent_faces: Optional list (aligned to ``boundary_edges``) or ``{idx: TopoDS_Face}`` mapping
            for ``G1``/``G2`` tangency/curvature continuity along those edges.
        continuity: Continuity order (``"G0"``/``"C0"``, ``"G1"``/``"C1"``, or ``"G2"``/``"C2"``) used
            where ``adjacent_faces`` are provided.
        interior_points: Optional iterable of ``(x, y, z)`` points the patch must pass through.

    Returns:
        ``TopoDS_Face`` validated by ``BRepCheck_Analyzer``.
    """
    _require_occ()
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakeFilling
    from OCC.Core.GeomAbs import GeomAbs_C0
    from OCC.Core.gp import gp_Pnt

    flat_edges = []
    for item in boundary_edges:
        flat_edges.extend(_to_edges(item))
    if len(flat_edges) < 3:
        raise ClassASurfacingError(f"build_surface_fill requires at least 3 boundary edges, got {len(flat_edges)}.")

    cont_enum = _continuity_enum(continuity)
    maker = BRepOffsetAPI_MakeFilling(3, 15, 2, False, 1.0e-4, 1.0e-3, 1.0e-2, 0.1, 8, 9)

    for idx, edge in enumerate(flat_edges):
        adj_face = None
        if isinstance(adjacent_faces, Mapping):
            adj_face = adjacent_faces.get(idx)
        elif adjacent_faces is not None and idx < len(adjacent_faces):
            adj_face = adjacent_faces[idx]

        if adj_face is not None:
            maker.Add(edge, adj_face, cont_enum, True)
        else:
            maker.Add(edge, GeomAbs_C0, True)

    if interior_points is not None:
        for pt in interior_points:
            maker.Add(gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))

    maker.Build()
    if not maker.IsDone():
        raise ClassASurfacingError("BRepOffsetAPI_MakeFilling failed to build N-sided patch.")
    face = maker.Shape()
    if face is None or face.IsNull() or not BRepCheck_Analyzer(face).IsValid():
        raise ClassASurfacingError("N-sided fill face failed BRepCheck validation.")
    return face
