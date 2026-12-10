"""
tests/test_sketch_transform_occ.py
==================================
Mirrored and patterned profiles extrude to solids.

The half-square mirror closes a 20 mm × 10 mm rectangle. Extruded
10 mm, the solid is 2000 mm³. The patterned cases are the solids
Kernel measured once the multi-loop builder lands: a 60 mm × 60 mm
× 5 mm plate with r3 holes, six r3 bosses, three squares, four
triangles, a mirror about a construction line, and a mirrored
stadium. The printed volumes are the same on pythonocc-core 7.9.0
and 8.0.1.
"""

from __future__ import annotations

import math

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import Part
from kenforma.sketch.transform import (
    circular_pattern_entities,
    linear_pattern_entities,
    mirror_entities,
)
from kenforma.units import UnitSystem, degree, mm


pytestmark = pytest.mark.occ

#: 20 mm × 10 mm × 10 mm.
_VOLUME_MM3 = 20.0 * 10.0 * 10.0


def _mirrored_plate():
    part = Part(units=UnitSystem(length=mm, angle=degree), name='mirror_plate')

    @part.sketch(part.XY_plane, name='half')
    def half(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 10.0 * mm, name='C')
        d = sk.point(0.0 * mm, 10.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        cd = sk.line(c, d, name='CD')
        mirror_entities(sk, [ab, bc, cd], axis=(a, d))
        return sk

    part.extrude(half, depth=10.0 * mm, name='Plate')
    return part


def _volume_mm3(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return props.Mass()


#: 19 mm × 10 mm × 5 mm. A solved width of 20 mm would be 1000 mm³.
_PAD_VOLUME_MM3 = 19.0 * 10.0 * 5.0


def _inconsistent_pad():
    """Rectangle stored at 19 mm, with a distance constraint of 20 mm.

    An unused point sits off the profile. Writing the solve back onto
    the corners would extrude 1000 mm³ and move the geometry hash.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree), name='pad')

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(19.0 * mm, 0.0 * mm, name='B')
        c = sk.point(19.0 * mm, 10.0 * mm, name='C')
        d = sk.point(0.0 * mm, 10.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        cd = sk.line(c, d, name='CD')
        sk.line(d, a, name='DA')
        sk.point(40.0 * mm, 40.0 * mm, name='unused')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(d),
            sk.horizontal(ab),
            sk.vertical(bc),
            sk.horizontal(cd),
            sk.distance(a, b) == 20.0 * mm,
        )
        return sk

    part.extrude(profile, depth=5.0 * mm, name='Pad')
    return part, profile._last_sketch


def _point_coords(sketch):
    return tuple(
        (point.name, point.x, point.y) for point in sketch._points.values()
    )


def _pad_volume_mm3(part):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    assert not evaluator.warnings
    return _volume_mm3(solid)


def test_patterning_an_unused_point_leaves_the_950_mm3_pad():
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    part, sk = _inconsistent_pad()
    assert _pad_volume_mm3(part) == pytest.approx(_PAD_VOLUME_MM3, rel=1e-9)
    before_hash = part_geometry_hash(part)
    before = _point_coords(sk)
    linear_pattern_entities(sk, [], sk._lines['AB'], count=2, spacing=5.0 * mm)
    assert part_geometry_hash(part) == before_hash
    assert _point_coords(sk) == before
    assert _pad_volume_mm3(part) == pytest.approx(_PAD_VOLUME_MM3, rel=1e-9)

    part, sk = _inconsistent_pad()
    before = _point_coords(sk)
    existing = list(sk._points.values())
    linear_pattern_entities(
        sk, [sk._points['unused']], sk._lines['AB'],
        count=2, spacing=5.0 * mm,
    )
    for point, (name, x, y) in zip(existing, before):
        assert point.name == name
        assert point.x == x
        assert point.y == y
    assert sk._points['B'].x == 0.019
    assert sk._points['B'].y == 0.0
    assert _pad_volume_mm3(part) == pytest.approx(_PAD_VOLUME_MM3, rel=1e-9)


def test_a_mirrored_closed_profile_extrudes_to_the_expected_volume():
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    part = _mirrored_plate()
    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    assert _volume_mm3(solid) == pytest.approx(_VOLUME_MM3, rel=1e-9)
    assert not evaluator.warnings


def _part(name):
    return Part(units=UnitSystem(length=mm, angle=degree), name=name)


def _plate_60(part):
    @part.sketch(part.XY_plane, name='plate')
    def plate(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(60.0 * mm, 0.0 * mm, name='B')
        c = sk.point(60.0 * mm, 60.0 * mm, name='C')
        d = sk.point(0.0 * mm, 60.0 * mm, name='D')
        sk.line(a, b, name='AB')
        sk.line(b, c, name='BC')
        sk.line(c, d, name='CD')
        sk.line(d, a, name='DA')
        return sk

    part.extrude(plate, depth=5.0 * mm, name='Pad')
    return part.offset_plane(part.XY_plane, offset=5.0 * mm)


def _assert_solid(part, analytic, literal, *, literal_abs):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    _compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    assert not evaluator.warnings
    measured = _volume_mm3(solid)
    assert measured == pytest.approx(analytic, abs=1e-6)
    assert measured == pytest.approx(literal, abs=literal_abs)


def test_six_circular_holes_cut_the_60_mm_plate():
    """r3 holes on a radius-20 circle, cut 5 mm down from the top face.

    60·60·5 − 6·π·3²·5 = 18000 − 270π mm³.
    """
    part = _part('holes6')
    top = _plate_60(part)

    @part.sketch(top, name='holes')
    def holes(sk):
        origin = sk.point(30.0 * mm, 30.0 * mm, name='O')
        centre = sk.point(50.0 * mm, 30.0 * mm, name='S')
        seed = sk.circle(centre, 3.0 * mm, name='hole')
        circular_pattern_entities(sk, [seed], origin, count=6)
        return sk

    part.cut_extrude(holes, depth=5.0 * mm, name='Holes')
    _assert_solid(
        part, 18000.0 - 270.0 * math.pi, 17151.769984, literal_abs=5e-7,
    )


def test_three_linear_holes_cut_the_60_mm_plate():
    """Three r3 holes, 15 mm apart, cut through the same plate.

    60·60·5 − 3·π·3²·5 = 18000 − 135π mm³. The direction is a
    component pair, so the helper segment is construction and is
    not a profile edge.
    """
    part = _part('holes3')
    top = _plate_60(part)

    @part.sketch(top, name='holes')
    def holes(sk):
        centre = sk.point(15.0 * mm, 30.0 * mm, name='S')
        seed = sk.circle(centre, 3.0 * mm, name='hole')
        linear_pattern_entities(
            sk, [seed], (1.0, 0.0), count=3, spacing=15.0 * mm,
        )
        return sk

    part.cut_extrude(holes, depth=5.0 * mm, name='Holes')
    _assert_solid(
        part, 18000.0 - 135.0 * math.pi, 17575.884992, literal_abs=5e-7,
    )


def test_six_circular_bosses_extrude_to_the_hole_volume():
    """The six r3 circles extruded 5 mm, with no plate around them.

    6·π·3²·5 = 270π mm³.
    """
    part = _part('bosses')

    @part.sketch(part.XY_plane, name='bosses')
    def bosses(sk):
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        centre = sk.point(20.0 * mm, 0.0 * mm, name='S')
        seed = sk.circle(centre, 3.0 * mm, name='boss')
        circular_pattern_entities(sk, [seed], origin, count=6)
        return sk

    part.extrude(bosses, depth=5.0 * mm, name='Bosses')
    _assert_solid(part, 270.0 * math.pi, 848.230016, literal_abs=5e-7)


def test_three_squares_extrude_to_3000_mm3():
    """A 10 mm square, copied twice at 20 mm spacing, extruded 10 mm."""
    part = _part('squares')

    @part.sketch(part.XY_plane, name='squares')
    def squares(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 10.0 * mm, name='C')
        d = sk.point(0.0 * mm, 10.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        cd = sk.line(c, d, name='CD')
        da = sk.line(d, a, name='DA')
        linear_pattern_entities(
            sk, [ab, bc, cd, da], (1.0, 0.0), count=3, spacing=20.0 * mm,
        )
        return sk

    part.extrude(squares, depth=10.0 * mm, name='Pads')
    _assert_solid(part, 3000.0, 3000.0, literal_abs=1e-6)


def test_four_triangles_extrude_to_1000_mm3():
    """A 10 mm × 10 mm right triangle, four times around the origin.

    Area 50 mm², depth 5 mm, four copies clear of each other:
    4 · 50 · 5 = 1000 mm³.
    """
    part = _part('triangles')

    @part.sketch(part.XY_plane, name='triangles')
    def triangles(sk):
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        a = sk.point(20.0 * mm, 0.0 * mm, name='A')
        b = sk.point(30.0 * mm, 0.0 * mm, name='B')
        c = sk.point(20.0 * mm, 10.0 * mm, name='C')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        ca = sk.line(c, a, name='CA')
        circular_pattern_entities(sk, [ab, bc, ca], origin, count=4)
        return sk

    part.extrude(triangles, depth=5.0 * mm, name='Tris')
    _assert_solid(part, 1000.0, 1000.0, literal_abs=1e-6)


def test_a_mirror_about_a_construction_line_extrudes_to_2000_mm3():
    """The closing side is a construction line, so it is not an edge.

    Three sides of a 10 mm square, mirrored, extruded 10 mm.
    """
    part = _part('construction_mirror')

    @part.sketch(part.XY_plane, name='half')
    def half(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 10.0 * mm, name='C')
        d = sk.point(0.0 * mm, 10.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        cd = sk.line(c, d, name='CD')
        axis = sk.line(d, a, name='axis')
        sk.construction(axis, name='CL')
        mirror_entities(sk, [ab, bc, cd], axis=axis)
        return sk

    part.extrude(half, depth=10.0 * mm, name='Plate')
    _assert_solid(part, 2000.0, 2000.0, literal_abs=1e-6)


def test_a_mirrored_stadium_extrudes_to_2785_mm3():
    """Upper half of a 20 mm × 10 mm slot, mirrored about its centreline.

    The straight run is 20 mm × 10 mm and the two ends are one circle
    of radius 5 mm. Extruded 10 mm: 2000 + 250π mm³.
    """
    part = _part('stadium')

    @part.sketch(part.XY_plane, name='halfslot')
    def halfslot(sk):
        left = sk.point(0.0 * mm, 5.0 * mm, name='L')
        right = sk.point(20.0 * mm, 5.0 * mm, name='R')
        axis = sk.line(left, right, name='axis')
        sk.construction(axis, name='CL')
        top_left = sk.point(0.0 * mm, 10.0 * mm, name='TL')
        top_right = sk.point(20.0 * mm, 10.0 * mm, name='TR')
        top = sk.line(top_left, top_right, name='Top')
        right_arc = sk.arc(right, 5.0 * mm, 0.0 * degree, 90.0 * degree, name='Right')
        left_arc = sk.arc(left, 5.0 * mm, 90.0 * degree, 90.0 * degree, name='Left')
        mirror_entities(sk, [top, right_arc, left_arc], axis=axis)
        return sk

    part.extrude(halfslot, depth=10.0 * mm, name='Slot')
    _assert_solid(
        part, 2000.0 + 250.0 * math.pi, 2785.398, literal_abs=5e-4,
    )
