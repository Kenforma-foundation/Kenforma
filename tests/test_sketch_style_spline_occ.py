"""Style spline OCC build and STEP-export refusal.

Requires pythonocc-core. Evaluate builds a clamped B-spline edge;
STEP write still refuses with the exact Lead 2 message.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator, export_step
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

_STEP_REFUSAL = "Style spline bump can't be exported to STEP yet."


def _part_with_style_spline():
    part = Part(
        name='boss',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        p0 = sk.point(0 * mm, 0 * mm, name='P0')
        p1 = sk.point(10 * mm, 15 * mm, name='P1')
        p2 = sk.point(30 * mm, 15 * mm, name='P2')
        p3 = sk.point(40 * mm, 0 * mm, name='P3')
        sk.style_spline([p0, p1, p2, p3], degree=3, name='bump')
        p4 = sk.point(40 * mm, -10 * mm, name='P4')
        p5 = sk.point(0 * mm, -10 * mm, name='P5')
        sk.line(p3, p4, name='R')
        sk.line(p4, p5, name='B')
        sk.line(p5, p0, name='L')
        return sk

    part.extrude(profile, depth=8 * mm, name='Pad')
    return part


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _expected_volume_mm3(part) -> float:
    sk = part.get_feature('profile').params['sketch']
    spline = sk.get_entity('bump')
    pts = [(float(x), float(y)) for x, y in spline.to_polyline(n=512)]
    pts.append((0.040, -0.010))
    pts.append((0.000, -0.010))
    closed = pts + [pts[0]]
    area_m2 = 0.0
    for (x0, y0), (x1, y1) in zip(closed, closed[1:]):
        area_m2 += x0 * y1 - x1 * y0
    return abs(area_m2) * 0.5 * 0.008 * 1e9


def _xy(point):
    return (float(point.X()), float(point.Y()))


def test_style_spline_step_export_raises_the_exact_message(tmp_path):
    part = _part_with_style_spline()
    compound, _solids = FeatureEvaluator(part).evaluate()
    assert compound is not None
    written = export_step(part, tmp_path / 'boss.step')
    assert written.success is False
    assert (written.errors or [''])[0] == _STEP_REFUSAL
    assert not (tmp_path / 'boss.step').exists()


def test_style_spline_closed_profile_builds_valid_solid_matching_kernel():
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.GeomAbs import GeomAbs_BSplineCurve
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    part = _part_with_style_spline()
    spline = part.get_feature('profile').params['sketch'].get_entity('bump')
    compound, solids = FeatureEvaluator(part).evaluate()
    solid = solids[0] if solids else compound
    assert BRepCheck_Analyzer(solid).IsValid()
    volume = _volume_mm3(solid)
    assert volume > 3200.0
    assert volume == pytest.approx(_expected_volume_mm3(part), rel=1e-3)

    start = spline.evaluate_at(0.0) * 1000.0
    mid = spline.evaluate_at(0.5) * 1000.0
    end = spline.evaluate_at(1.0) * 1000.0
    expected_ends = {
        (float(start[0]), float(start[1])),
        (float(end[0]), float(end[1])),
    }
    expected_mid = (float(mid[0]), float(mid[1]))

    def _close(a, b, tol=1e-4):
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= tol

    matched = 0
    explorer = TopExp_Explorer(solid, TopAbs_EDGE)
    while explorer.More():
        adaptor = BRepAdaptor_Curve(explorer.Current())
        if adaptor.GetType() == GeomAbs_BSplineCurve:
            geom = adaptor.BSpline()
            ends = {_xy(geom.Value(0.0)), _xy(geom.Value(1.0))}
            if all(
                any(_close(got, want) for got in ends)
                for want in expected_ends
            ):
                assert _close(_xy(geom.Value(0.5)), expected_mid)
                matched += 1
        explorer.Next()
    assert matched >= 2
