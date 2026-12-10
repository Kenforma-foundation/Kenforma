"""Angled datums and wrapped lofts on pythonocc. Occ tier.

The ``3.75e-8`` mm gate is pcurve fidelity through the cone,
``max |S(c2(t)) − chart(t)|``, on both the constant-``s`` edge and
the mixed edge. It is not the 3D curve ``BuildCurves3d`` writes.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for datum-plane solids')

from kenforma.export.step import (  # noqa: E402
    CONE_PCURVE_SAMPLES,
    FeatureEvaluator,
    cone_pcurve_chart_error_mm,
)
from kenforma.part import Part  # noqa: E402
from kenforma.units import UnitSystem, degree, mm  # noqa: E402


HOUSE = [
    (-5 * mm, 0 * mm),
    (5 * mm, 0 * mm),
    (5 * mm, 15 * mm),
    (0 * mm, 20 * mm),
    (-5 * mm, 15 * mm),
]

SQUARE = [
    (0 * mm, 0 * mm),
    (10 * mm, 0 * mm),
    (10 * mm, 10 * mm),
    (0 * mm, 10 * mm),
]


def _part():
    return Part(units=UnitSystem(length=mm, angle=degree))


def _polyline(part, plane, name, points):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline(points, name='profile')
        return sk
    return profile()


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _face_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    count = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _solid(part):
    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate()
    assert shapes, 'export produced no solid'
    return evaluator, shapes[0]


def _assert_valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    assert BRepCheck_Analyzer(shape).IsValid()


def _planar_centroid_mm(shape, nearest):
    """Centroid, in millimetres, of the planar face nearest ``nearest``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    best = None
    best_d = None
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = explorer.Current()
        if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
            explorer.Next()
            continue
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        point = (centre.X(), centre.Y(), centre.Z())
        distance = math.dist(point, nearest)
        if best_d is None or distance < best_d:
            best, best_d = point, distance
        explorer.Next()
    assert best is not None
    return best


def test_cone_pcurve_fidelity_on_both_edges():
    assert CONE_PCURVE_SAMPLES == 33
    alpha = math.radians(10.0)
    constant_s = cone_pcurve_chart_error_mm(
        0.050, alpha, 0.020, 0.0, 0.020, 0.030)
    mixed = cone_pcurve_chart_error_mm(
        0.050, alpha, 0.005, 0.015, 0.0, 0.020)
    assert constant_s <= 3.75e-8
    assert mixed <= 3.75e-8
    # Constructor parameters, not chord length. Review 5326833756
    # measured these on 7.9 and 8.0.1.
    assert constant_s == pytest.approx(2.082e-9, rel=0.02)
    assert mixed == pytest.approx(2.017e-11, rel=0.05)
    # The midpoint gate is the same pcurve, sampled at the segment
    # ends and at t = 0.5. It is not the built 3D curve.
    constant_mid = cone_pcurve_chart_error_mm(
        0.050, alpha, 0.020, 0.0, 0.020, 0.030, samples=3)
    mixed_mid = cone_pcurve_chart_error_mm(
        0.050, alpha, 0.005, 0.015, 0.0, 0.020, samples=3)
    assert constant_mid <= 1e-6
    assert mixed_mid <= 1e-6


def _station_edge_ok(shape, radii_mm):
    """Section edges stay on their station radius. Generators do not."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GCPnts import GCPnts_AbscissaPoint
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    saw_floor = False
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    while explorer.More():
        edge = explorer.Current()
        curve = BRepAdaptor_Curve(edge)
        first = curve.FirstParameter()
        last = curve.LastParameter()
        start = curve.Value(first)
        mid = curve.Value(0.5 * (first + last))
        end = curve.Value(last)
        r0 = math.hypot(start.X(), start.Y())
        r1 = math.hypot(end.X(), end.Y())
        rm = math.hypot(mid.X(), mid.Y())
        station = min(radii_mm, key=lambda radius: abs(radius - r0))
        if abs(r0 - station) < 1e-3 and abs(r1 - station) < 1e-3:
            assert abs(rm - station) <= 1e-6
            length = GCPnts_AbscissaPoint.Length(curve)
            if abs(length - 10.0) <= 1e-6:
                saw_floor = True
        explorer.Next()
    assert saw_floor


def test_cylinder_house_and_mixed_loft():
    part = _part()
    wraps = []
    for radius, name in ((40, 'R40'), (60, 'R60'), (80, 'R80')):
        sketch = _polyline(part, part.XY_plane, f'Sk{name}', HOUSE)
        wraps.append(part.wrap_section(
            sketch, radius=radius * mm, name=name))
    part.loft(*wraps, name='House')
    _evaluator, shape = _solid(part)
    _assert_valid(shape)
    assert _face_count(shape) == 7
    assert _volume_mm3(shape) == pytest.approx(7000.0, abs=1.0)
    _station_edge_ok(shape, (40.0, 60.0, 80.0))

    mixed = _part()
    side = mixed.offset_plane(mixed.YZ_plane, 40 * mm, name='X40')
    planar = _polyline(mixed, side, 'Planar', HOUSE)
    mid = part_wrap(mixed, 60, 'Mid')
    tip = part_wrap(mixed, 80, 'Tip')
    mixed.loft(planar, mid, tip, name='Mixed')
    _evaluator, mixed_shape = _solid(mixed)
    _assert_valid(mixed_shape)
    assert _face_count(mixed_shape) == 7
    assert _volume_mm3(mixed_shape) == pytest.approx(6985.8254, abs=0.001)


def test_ruled_cylinder_house_volume():
    part = _part()
    inner = part_wrap(part, 40, 'R40')
    outer = part_wrap(part, 80, 'R80')
    part.loft(inner, outer, name='Ruled')
    _evaluator, shape = _solid(part)
    _assert_valid(shape)
    # Outside the smooth house's ±1 mm³ gate: generators are chords.
    assert _volume_mm3(shape) == pytest.approx(6997.8845, abs=1e-3)


def part_wrap(part, radius_mm, name):
    sketch = _polyline(part, part.XY_plane, f'Sk{name}', HOUSE)
    return part.wrap_section(sketch, radius=radius_mm * mm, name=name)


def test_cone_house_volume():
    part = _part()
    carrier = {
        'kind': 'cone',
        'apex': (0.0, 0.0, 0.0),
        'axis': (0.0, 0.0, 1.0),
        'half_angle': math.radians(10.0),
    }
    wraps = []
    for radius, name in ((40, 'C40'), (60, 'C60'), (80, 'C80')):
        sketch = _polyline(part, part.XY_plane, f'Sk{name}', HOUSE)
        wraps.append(part.wrap_section(
            sketch, radius=radius * mm, carrier=carrier, name=name))
    part.loft(*wraps, name='ConeHouse')
    _evaluator, shape = _solid(part)
    _assert_valid(shape)
    assert _face_count(shape) == 7
    volume = _volume_mm3(shape)
    assert volume == pytest.approx(7000.0, abs=1.0)
    assert volume == pytest.approx(6999.9324, abs=1e-3)


def test_angled_extrude_volume():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    sketch = _polyline(part, plane, 'Square', SQUARE)
    part.extrude(sketch, depth=20 * mm, direction='-Y', name='Block')
    evaluator, shape = _solid(part)
    assert not any('non-axial' in warning for warning in evaluator._warnings)
    _assert_valid(shape)
    assert _volume_mm3(shape) == pytest.approx(2000.0, abs=1e-6)


def _pipe_without_correction(evaluator, part):
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCC.Core.BRepTools import breptools

    node = next(feature for feature in part.features if feature.kind == 'sweep')
    params = node.params
    spine, spine_plane = evaluator._sketches_by_name[params['spine']]
    spine_wire = evaluator._open_wire(spine, spine_plane, node, role='spine')
    profile, profile_plane = evaluator._sketches_by_name[params['sketch_start']]
    face = evaluator._sketch_to_face(profile, profile_plane, node)
    maker = BRepOffsetAPI_MakePipeShell(spine_wire)
    maker.SetMode(True)
    # Contact off, correction off. Caps stay on the spine; volume is
    # the cos 30° squash. Contact on would shift the tube by a radius.
    maker.Add(breptools.OuterWire(face), False, False)
    maker.Build()
    if hasattr(maker, 'MakeSolid'):
        maker.MakeSolid()
    return maker.Shape()


def test_angled_datum_sweep_with_correction():
    part = _part()
    cosine = math.cos(math.radians(30.0))
    sine = math.sin(math.radians(30.0))

    @part.sketch(part.XY_plane, name='Spine')
    def spine(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.arc(origin, 50 * mm, 0 * degree, 90 * degree, name='path')
        return sk

    # Normal (0, cos 30°, sin 30°) is 30° off the spine tangent +Y.
    # ax_x = +X, ax_y = normal × ax_x.
    plane = part.plane_through_points(
        (50 * mm, 0 * mm, 0 * mm),
        (60 * mm, 0 * mm, 0 * mm),
        (50 * mm, sine * 10 * mm, -cosine * 10 * mm),
        name='Oblique',
    )

    @part.sketch(plane, name='Section')
    def section(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=5 * mm, name='disc')
        return sk

    part.sweep(section(), spine=spine(), name='Pipe')
    evaluator, shape = _solid(part)
    assert _volume_mm3(shape) == pytest.approx(6168.5028, abs=0.001)
    # Volume matches contact-on. The start cap tells them apart.
    start = _planar_centroid_mm(shape, (50.0, 0.0, 0.0))
    assert start == pytest.approx((50.0, 0.0, 0.0), abs=1e-6)
    without = _pipe_without_correction(evaluator, part)
    assert _volume_mm3(without) == pytest.approx(5342.0801, abs=0.001)
