"""B5 loft connectors and centerline — OCC solids."""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


def _part(name='b5_occ'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, 'loft produced no solid'
    return solids[0]


def _near(a, b, tol=1e-3):
    return math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) <= tol


def _edge_endpoints_mm(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(edge)
    p0 = curve.Value(curve.FirstParameter())
    p1 = curve.Value(curve.LastParameter())
    return (
        (float(p0.X()), float(p0.Y()), float(p0.Z())),
        (float(p1.X()), float(p1.Y()), float(p1.Z())),
    )


def _edge_midpoint_mm(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(edge)
    mid = curve.Value(0.5 * (curve.FirstParameter() + curve.LastParameter()))
    return (float(mid.X()), float(mid.Y()), float(mid.Z()))


def _find_edge(solid, a, b, tol=1e-3):
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    walk = TopExp_Explorer(solid, TopAbs_EDGE)
    while walk.More():
        e0, e1 = _edge_endpoints_mm(walk.Current())
        if ((_near(e0, a, tol) and _near(e1, b, tol))
                or (_near(e0, b, tol) and _near(e1, a, tol))):
            return walk.Current()
        walk.Next()
    return None


def _dist_point_to_segment_mm(p, a, b):
    vx, vy, vz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    span = vx * vx + vy * vy + vz * vz
    if span <= 0.0:
        return math.hypot(p[0] - a[0], p[1] - a[1], p[2] - a[2])
    t = ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy + (p[2] - a[2]) * vz) / span
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return math.hypot(
        p[0] - (a[0] + t * vx),
        p[1] - (a[1] + t * vy),
        p[2] - (a[2] + t * vz),
    )


def test_loft_connectors_remove_twist():
    part = _part('twist')
    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(part.XY_plane, name='s0')
    def s0(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    @part.sketch(top, name='s1')
    def s1(sk):
        sk.polyline([
            (10 * mm, 0 * mm), (10 * mm, 10 * mm),
            (0 * mm, 10 * mm), (0 * mm, 0 * mm),
        ])
        return sk

    part.loft(
        s0, s1,
        connectors=[((0 * mm, 0 * mm), (10 * mm, 0 * mm))],
        name='Loft1',
    )
    solid = _evaluate(part)
    p1 = (0.0, 0.0, 0.0)
    p2 = (10.0, 0.0, 20.0)
    edge = _find_edge(solid, p1, p2)
    assert edge is not None, 'no loft edge from connector p1 to p2'
    mid = _edge_midpoint_mm(edge)
    assert _dist_point_to_segment_mm(mid, p1, p2) * 1e-3 <= 1e-6


def test_loft_centerline():
    part = Part(
        name='elbow_loft',
        units=UnitSystem(length=inch, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='C1')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(
            o, radius=1 * inch,
            start_angle=0 * degree, sweep_angle=90 * degree, name='spine',
        )
        return sk

    @part.sketch(part.XZ_plane, name='start')
    def start(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    @part.sketch(part.YZ_plane, name='end')
    def end(sk):
        o = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    path()
    part.loft(start, end, centerline='C1', name='Elbow')
    solid = _evaluate(part)
    radius_mm = 25.4
    mid = (
        radius_mm / math.sqrt(2.0),
        radius_mm / math.sqrt(2.0),
        0.0,
    )
    tangent = (-1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0), 0.0)
    centroid = _section_centroid_mm(solid, mid, tangent)
    dist_mm = math.hypot(
        centroid[0] - mid[0],
        centroid[1] - mid[1],
        centroid[2] - mid[2],
    )
    assert dist_mm <= 0.5


def _section_centroid_mm(solid, origin_mm, normal):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    plane = gp_Pln(
        gp_Pnt(float(origin_mm[0]), float(origin_mm[1]), float(origin_mm[2])),
        gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
    )
    face = BRepBuilderAPI_MakeFace(plane, -200.0, 200.0, -200.0, 200.0).Face()
    section = BRepAlgoAPI_Section(solid, face)
    section.Build()
    assert section.IsDone(), 'mid-centerline section was not done'
    props = GProp_GProps()
    brepgprop.LinearProperties(section.Shape(), props)
    com = props.CentreOfMass()
    return (float(com.X()), float(com.Y()), float(com.Z()))
