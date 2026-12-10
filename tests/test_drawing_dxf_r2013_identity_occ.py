"""
tests/test_drawing_dxf_r2013_identity_occ.py
===========================================
D1 / D2 OCC pins for the R2013 curve identity.

D1: a trimmed B-spline must emit the *edge*, not the parent curve,
and a periodic copy must export poles+degree+1 knots.

D2: an indirect-axis (z = -1) quarter ellipse must emit DXF start/end
that match the samples; DXF ELLIPSE is CCW about +Z.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from OCC.Core.BRepAdaptor import BRepAdaptor_Curve  # noqa: E402
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge  # noqa: E402
from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Elips, gp_Pnt  # noqa: E402
from OCC.Core.TColgp import TColgp_Array1OfPnt  # noqa: E402

from kenforma.drawing.view._hidden_line import (  # noqa: E402
    _CURVE_IDENTITY_TOLERANCE_MM,
    _curve_identity,
    _edge_to_polyline,
    _ellipse_dxf_point,
    _ellipse_identity,
    _spline_identity,
)


def _sample_adaptor(adaptor, n=17):
    u0 = float(adaptor.FirstParameter())
    u1 = float(adaptor.LastParameter())
    pts = []
    for i in range(n):
        t = i / (n - 1)
        p = adaptor.Value(u0 + t * (u1 - u0))
        pts.append((p.X(), p.Y()))
    return pts, u0, u1


def _parent_bspline():
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline

    poles = TColgp_Array1OfPnt(1, 4)
    poles.SetValue(1, gp_Pnt(0.0, 0.0, 0.0))
    poles.SetValue(2, gp_Pnt(10.0, 20.0, 0.0))
    poles.SetValue(3, gp_Pnt(20.0, 5.0, 0.0))
    poles.SetValue(4, gp_Pnt(30.0, 15.0, 0.0))
    return GeomAPI_PointsToBSpline(poles).Curve()


def _periodic_bspline():
    from OCC.Core.Geom import Geom_Circle
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal

    circ = Geom_Circle(gp_Ax2(gp_Pnt(12.0, 4.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                       8.0)
    converted = None
    try:
        from OCC.Core.GeomConvert import GeomConvert
        convert = getattr(GeomConvert, 'CurveToBSplineCurve', None)
        if convert is not None:
            try:
                from OCC.Core.Convert import Convert_Periodic
                converted = convert(circ, Convert_Periodic)
            except Exception:
                converted = convert(circ)
    except Exception:
        converted = None
    if converted is None:
        try:
            from OCC.Core.GeomConvert import GeomConvert_CurveToBSplineCurve
            converted = GeomConvert_CurveToBSplineCurve(circ).Curve()
        except Exception:
            converted = None
    if converted is not None and converted.IsPeriodic():
        return converted

    # OCC 8 may convert a circle to a clamped spline. A periodic
    # cubic needs Poles.Length() == Sum(Mults) except first or last,
    # so five knots (period 1) with four quadrant poles.
    from OCC.Core.Geom import Geom_BSplineCurve

    poles = TColgp_Array1OfPnt(1, 4)
    poles.SetValue(1, gp_Pnt(20.0, 4.0, 0.0))
    poles.SetValue(2, gp_Pnt(12.0, 12.0, 0.0))
    poles.SetValue(3, gp_Pnt(4.0, 4.0, 0.0))
    poles.SetValue(4, gp_Pnt(12.0, -4.0, 0.0))
    knots = TColStd_Array1OfReal(1, 5)
    for i, value in enumerate((0.0, 0.25, 0.5, 0.75, 1.0), start=1):
        knots.SetValue(i, value)
    mults = TColStd_Array1OfInteger(1, 5)
    for i in range(1, 6):
        mults.SetValue(i, 1)
    return Geom_BSplineCurve(poles, knots, mults, 3, True)


class TestD1TrimmedAndPeriodicSpline:
    def test_trimmed_spline_emits_the_edge_not_the_parent(self):
        parent = _parent_bspline()
        u0, u1 = 0.3, 0.6
        edge = BRepBuilderAPI_MakeEdge(parent, u0, u1).Edge()
        adaptor = BRepAdaptor_Curve(edge)
        pts, first, last = _sample_adaptor(adaptor)
        assert first == pytest.approx(u0, abs=1e-9)
        assert last == pytest.approx(u1, abs=1e-9)

        curve = _spline_identity(adaptor, pts, first, last)
        assert curve is not None
        assert curve.kind == 'spline'
        start = pts[0]
        first_pole = curve.control_points[0]
        assert math.hypot(first_pole[0] - start[0],
                          first_pole[1] - start[1]) <= 1e-3
        # Without Segment the parent first pole is (0, 0) and the edge
        # start is not.
        assert math.hypot(start[0], start[1]) > 1.0
        assert math.hypot(first_pole[0], first_pole[1]) > 1.0
        assert len(curve.knots) == len(curve.control_points) + curve.degree + 1
        assert curve.knots[0] == pytest.approx(u0, abs=1e-6)
        assert curve.knots[-1] == pytest.approx(u1, abs=1e-6)
        assert curve.periodic is False

        via_edge = _edge_to_polyline(edge, 16)
        assert via_edge.curve is not None
        assert via_edge.curve.kind == 'spline'
        assert via_edge.curve.control_points[0] == pytest.approx(
            first_pole, abs=1e-6)

    def test_periodic_spline_exports_poles_plus_degree_plus_one_knots(self):
        parent = _periodic_bspline()
        assert parent.IsPeriodic()
        edge = BRepBuilderAPI_MakeEdge(parent).Edge()
        adaptor = BRepAdaptor_Curve(edge)
        pts, u0, u1 = _sample_adaptor(adaptor)
        curve = _spline_identity(adaptor, pts, u0, u1)
        assert curve is not None
        assert curve.kind == 'spline'
        assert curve.periodic is False
        assert len(curve.knots) == len(curve.control_points) + curve.degree + 1
        start = pts[0]
        first_pole = curve.control_points[0]
        # SetNotPeriodic alone keeps the parent first pole. Segment
        # first clamps the knot vector so the first pole sits on the
        # edge start, not a parent control point.
        assert math.hypot(first_pole[0] - start[0],
                          first_pole[1] - start[1]) <= 0.5


class TestD2IndirectAxisQuarterEllipse:
    def test_dxf_start_and_end_match_the_samples(self):
        # gp_Ax2(Z=(0,0,-1), X=(1,0,0)) → Y = (0,-1,0). OCC mid is
        # (7.071, -3.536); an unflipped DXF mid is (7.071, +3.536).
        ell = gp_Elips(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0),
                   gp_Dir(0.0, 0.0, -1.0),
                   gp_Dir(1.0, 0.0, 0.0)),
            10.0, 5.0,
        )
        assert float(ell.Position().Direction().Z()) < 0.0
        u0, u1 = 0.0, math.pi / 2.0
        edge = BRepBuilderAPI_MakeEdge(ell, u0, u1).Edge()
        adaptor = BRepAdaptor_Curve(edge)
        pts, first, last = _sample_adaptor(adaptor)
        mid = pts[len(pts) // 2]
        assert mid[1] < 0.0

        curve = _ellipse_identity(adaptor, pts, first, last)
        assert curve is not None
        assert curve.kind == 'ellipse'
        assert curve.start_param is not None
        assert curve.end_param is not None
        p0 = _ellipse_dxf_point(
            curve.center, curve.major_axis, curve.ratio, curve.start_param)
        p1 = _ellipse_dxf_point(
            curve.center, curve.major_axis, curve.ratio, curve.end_param)
        assert p0 == pytest.approx(pts[0], abs=_CURVE_IDENTITY_TOLERANCE_MM)
        assert p1 == pytest.approx(pts[-1], abs=_CURVE_IDENTITY_TOLERANCE_MM)

        # Mid of the emitted param interval, walking the short way.
        start, end = curve.start_param, curve.end_param
        if end >= start:
            mid_t = 0.5 * (start + end)
        else:
            mid_t = start + 0.5 * (end - start)
        mid_dxf = _ellipse_dxf_point(
            curve.center, curve.major_axis, curve.ratio, mid_t)
        assert mid_dxf[1] < 0.0
        assert mid_dxf == pytest.approx(mid, abs=0.05)

        via_curve = _curve_identity(adaptor, pts, first, last)
        assert via_curve is not None
        assert via_curve.kind == 'ellipse'
        via_p0 = _ellipse_dxf_point(
            via_curve.center, via_curve.major_axis, via_curve.ratio,
            via_curve.start_param)
        assert via_p0 == pytest.approx(pts[0], abs=_CURVE_IDENTITY_TOLERANCE_MM)
