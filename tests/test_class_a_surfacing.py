"""OCC B-Rep tests for open-surface loft, multi-guide Coons/Curved bays, and N-sided fill."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip("OCC.Core")

from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire
from OCC.Core.BRepCheck import BRepCheck_Analyzer
from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
from OCC.Core.BRepGProp import brepgprop
from OCC.Core.GProp import GProp_GProps
from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline, GeomAPI_ProjectPointOnCurve
from OCC.Core.GeomAbs import GeomAbs_C2
from OCC.Core.TColgp import TColgp_Array1OfPnt
from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCC.Core.TopExp import TopExp_Explorer
from OCC.Core.TopoDS import topods
from OCC.Core.gp import gp_Pnt, gp_Pln, gp_Dir

from kenforma.geometry.class_a import (
    ClassASurfacingError,
    _curve_curve_meet,
    _to_wire,
    _trim_curve_between_points,
    _wire_to_bspline_curve,
    build_surface_fill,
    build_surface_loft,
)


def _bspline_wire(pts: list[tuple[float, float, float]]):
    arr = TColgp_Array1OfPnt(1, len(pts))
    for idx, (x, y, z) in enumerate(pts, start=1):
        arr.SetValue(idx, gp_Pnt(x, y, z))
    curve = GeomAPI_PointsToBSpline(arr, 3, 8, GeomAbs_C2, 1.0e-4).Curve()
    edge = BRepBuilderAPI_MakeEdge(curve).Edge()
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _surface_area(shape) -> float:
    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return props.Mass()


def _dist_point_to_shape(pt: tuple[float, float, float], shape) -> float:
    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*pt)).Vertex()
    dist = BRepExtrema_DistShapeShape(v, shape)
    return dist.Value()


def _hood_sections_and_guides():
    sec0 = _bspline_wire([(0.0, -400.0, 100.0), (0.0, 0.0, 150.0), (0.0, 400.0, 100.0)])
    sec1 = _bspline_wire([(500.0, -420.0, 120.0), (500.0, 0.0, 190.0), (500.0, 420.0, 120.0)])
    sec2 = _bspline_wire([(1000.0, -400.0, 130.0), (1000.0, 0.0, 170.0), (1000.0, 400.0, 130.0)])
    g_port = _bspline_wire([(0.0, -400.0, 100.0), (500.0, -420.0, 120.0), (1000.0, -400.0, 130.0)])
    g_mid = _bspline_wire([(0.0, 0.0, 150.0), (500.0, 0.0, 190.0), (1000.0, 0.0, 170.0)])
    g_stbd = _bspline_wire([(0.0, 400.0, 100.0), (500.0, 420.0, 120.0), (1000.0, 400.0, 130.0)])
    return [sec0, sec1, sec2], [g_port, g_mid, g_stbd]


def _faces(shape):
    faces = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()
    return faces


def test_open_profile_surface_loft_g2():
    sec0 = _bspline_wire([(0.0, -500.0, 100.0), (0.0, 0.0, 140.0), (0.0, 500.0, 100.0)])
    sec1 = _bspline_wire([(500.0, -520.0, 120.0), (500.0, 0.0, 175.0), (500.0, 520.0, 120.0)])
    sec2 = _bspline_wire([(1000.0, -500.0, 130.0), (1000.0, 0.0, 165.0), (1000.0, 500.0, 130.0)])

    surf = build_surface_loft([sec0, sec1, sec2], continuity="G2", ruled=False)
    assert BRepCheck_Analyzer(surf).IsValid()
    assert surf.ShapeType() != TopAbs_SOLID
    assert _surface_area(surf) > 900_000.0


def test_open_profile_surface_loft_ruled():
    sec0 = _bspline_wire([(0.0, -200.0, 0.0), (0.0, 0.0, 20.0), (0.0, 200.0, 0.0)])
    sec1 = _bspline_wire([(400.0, -200.0, 50.0), (400.0, 0.0, 70.0), (400.0, 200.0, 50.0)])

    surf = build_surface_loft([sec0, sec1], continuity="G0", ruled=True)
    assert BRepCheck_Analyzer(surf).IsValid()
    assert _surface_area(surf) > 150_000.0


def test_multi_guide_surface_loft_3x3_hood_network():
    sections, guides = _hood_sections_and_guides()
    surf = build_surface_loft(sections, guides=guides, continuity="G2")
    assert BRepCheck_Analyzer(surf).IsValid()
    assert _surface_area(surf) > 750_000.0
    # Verify guide midpoints lie tightly on the skin
    assert _dist_point_to_shape((500.0, 0.0, 190.0), surf) < 0.05
    assert _dist_point_to_shape((500.0, -420.0, 120.0), surf) < 0.05
    assert _dist_point_to_shape((500.0, 420.0, 120.0), surf) < 0.05


def test_multi_guide_grid_nodes_lie_on_both_curves():
    sections, guides = _hood_sections_and_guides()
    surf = build_surface_loft(sections, guides=guides, continuity="G2")
    assert BRepCheck_Analyzer(surf).IsValid()
    sec_curves = [_wire_to_bspline_curve(_to_wire(s)) for s in sections]
    guide_curves = [_wire_to_bspline_curve(_to_wire(g)) for g in guides]
    for i, sc in enumerate(sec_curves):
        for j, gc in enumerate(guide_curves):
            p = _curve_curve_meet(sc, gc, i, j)
            assert GeomAPI_ProjectPointOnCurve(p, sc).LowerDistance() < 1e-6
            assert GeomAPI_ProjectPointOnCurve(p, gc).LowerDistance() < 1e-6


def test_multi_guide_offset_guide_raises_gap_error():
    sections, guides = _hood_sections_and_guides()
    g_port, _g_mid, g_stbd = guides
    g_mid_off = _bspline_wire([(0.0, 0.0, 150.5), (500.0, 0.0, 190.5), (1000.0, 0.0, 170.5)])
    with pytest.raises(
        ClassASurfacingError,
        match=r"^Surface loft: guide 1 does not meet section 0 \(gap 0\.5 mm\)\.$",
    ):
        build_surface_loft(sections, guides=[g_port, g_mid_off, g_stbd], continuity="G2")


def test_multi_guide_bays_meet_g0_along_internal_seams():
    sections, guides = _hood_sections_and_guides()
    surf = build_surface_loft(sections, guides=guides, continuity="G2")
    faces = _faces(surf)
    assert len(faces) >= 2
    sec_curves = [_wire_to_bspline_curve(_to_wire(s)) for s in sections]
    guide_curves = [_wire_to_bspline_curve(_to_wire(g)) for g in guides]
    grid = [
        [_curve_curve_meet(sc, gc, i, j) for j, gc in enumerate(guide_curves)]
        for i, sc in enumerate(sec_curves)
    ]
    seams = []
    for i in range(len(sec_curves) - 1):
        for j in range(1, len(guide_curves) - 1):
            seams.append(_trim_curve_between_points(guide_curves[j], grid[i][j], grid[i + 1][j]))
    for i in range(1, len(sec_curves) - 1):
        for j in range(len(guide_curves) - 1):
            seams.append(_trim_curve_between_points(sec_curves[i], grid[i][j], grid[i][j + 1]))
    assert seams
    for seam in seams:
        u0, u1 = seam.FirstParameter(), seam.LastParameter()
        for k in range(5):
            u = u0 + (u1 - u0) * (k / 4.0)
            pt = seam.Value(u)
            xyz = (pt.X(), pt.Y(), pt.Z())
            near = sum(1 for f in faces if _dist_point_to_shape(xyz, f) <= 1e-3)
            assert near >= 2


def test_build_surface_loft_doc_says_g0():
    assert "G0" in build_surface_loft.__doc__


def test_one_guide_straight_line_matches_thru_sections():
    sec0 = _bspline_wire([(0.0, -50.0, 0.0), (0.0, 0.0, 0.0), (0.0, 50.0, 0.0)])
    sec1 = _bspline_wire([(100.0, -50.0, 0.0), (100.0, 0.0, 0.0), (100.0, 50.0, 0.0)])
    guide = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(100.0, 0.0, 0.0)).Edge()
    ).Wire()
    surf_guide = build_surface_loft([sec0, sec1], guides=[guide])
    surf_thru = build_surface_loft([sec0, sec1])
    a_guide = _surface_area(surf_guide)
    a_thru = _surface_area(surf_thru)
    assert a_thru > 0.0
    assert abs(a_guide - a_thru) / a_thru < 1e-3


def test_surface_fill_5_sided_and_interior_point():
    pts = [
        (0.0, 0.0, 0.0),
        (200.0, 0.0, 10.0),
        (260.0, 150.0, 25.0),
        (100.0, 240.0, 15.0),
        (-40.0, 120.0, 5.0),
    ]
    edges = [
        BRepBuilderAPI_MakeEdge(gp_Pnt(*pts[i]), gp_Pnt(*pts[(i + 1) % len(pts)])).Edge()
        for i in range(len(pts))
    ]
    face = build_surface_fill(edges, continuity="G1", interior_points=[(110.0, 110.0, 45.0)])
    assert BRepCheck_Analyzer(face).IsValid()
    assert _surface_area(face) > 40_000.0
    assert _dist_point_to_shape((110.0, 110.0, 45.0), face) < 0.1


def test_surface_fill_3_sided_with_adjacent_face_g1():
    pln = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    adj_face = BRepBuilderAPI_MakeFace(pln, -100.0, 0.0, 0.0, 100.0).Face()

    e0 = BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(0.0, 100.0, 0.0)).Edge()
    e1 = BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 100.0, 0.0), gp_Pnt(100.0, 50.0, 25.0)).Edge()
    e2 = BRepBuilderAPI_MakeEdge(gp_Pnt(100.0, 50.0, 25.0), gp_Pnt(0.0, 0.0, 0.0)).Edge()

    face = build_surface_fill([e0, e1, e2], adjacent_faces={0: adj_face}, continuity="G1")
    assert BRepCheck_Analyzer(face).IsValid()
    assert _surface_area(face) > 4_000.0


def test_class_a_error_handling():
    w0 = _bspline_wire([(0.0, 0.0, 0.0), (0.0, 100.0, 0.0)])
    with pytest.raises(ClassASurfacingError):
        build_surface_loft([w0])
    with pytest.raises(ValueError):
        build_surface_loft([w0, w0], continuity="G9")
    e0 = BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 0), gp_Pnt(10, 0, 0)).Edge()
    with pytest.raises(ClassASurfacingError):
        build_surface_fill([e0, e0])
