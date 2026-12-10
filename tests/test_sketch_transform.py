"""
tests/test_sketch_transform.py
==============================
Sketch-entity mirror and patterns.

The seed stays. ``count`` includes it. A mirror copies across a line
or two points and does not copy an entity that already lies on that
line. A mirrored arc keeps its radius and reverses its sweep, so a
half-profile closed by the axis becomes a profile of twice the signed
area. A 360° circular pattern of count 6 is six stations, not a
seventh on the seed; 90° with count 3 is spaced at 45°. A linear
pattern of count 4 and spacing 10 places centres at 0, 10, 20, 30.

Copies that would land on the seed or on each other are refused.
Construction stays construction. A mirrored circle's radius, an
on-axis point, and a pattern's spacing still hold after a drag and
a re-solve. ``total_angle`` is an angle Quantity.
"""

from __future__ import annotations

import math
import re

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPlane
from kenforma.sketch._entities_geom import SketchPoint
from kenforma.sketch._entities_curve import (
    SketchConstruction,
    SketchEllipse,
)
from kenforma.sketch.transform import (
    SketchTransformError,
    SketchTransformWarning,
    circular_pattern_entities,
    linear_pattern_entities,
    mirror_entities,
)
from kenforma.units import UnitSystem, degree, meter, mm, radian


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('meter', 'degree'),
        registry=ColorRegistry(),
    )


def _vertical_axis(sk, x=0.0):
    a = sk.point(x * meter, 0.0 * meter, name='axis_a')
    b = sk.point(x * meter, 1.0 * meter, name='axis_b')
    return sk.line(a, b, name='axis'), a, b


# ── Signed area of a chain of lines and arcs ─────────────────────────────────


def _endpoints(entity):
    if isinstance(entity, SketchLine):
        return (entity.start.x, entity.start.y), (entity.end.x, entity.end.y)
    start, end = entity.start_point, entity.end_point
    return (start.x, start.y), (end.x, end.y)


def _near(a, b, eps=1e-8):
    return abs(a[0] - b[0]) <= eps and abs(a[1] - b[1]) <= eps


def _contrib(entity, reverse):
    if isinstance(entity, SketchLine):
        x0, y0 = entity.start.x, entity.start.y
        x1, y1 = entity.end.x, entity.end.y
        area = 0.5 * (x0 * y1 - x1 * y0)
    else:
        cx, cy, r = entity.center.x, entity.center.y, entity.radius
        t0 = entity.start_angle
        t1 = t0 + entity.sweep_angle

        def antiderivative(t):
            return r * cx * math.sin(t) - r * cy * math.cos(t) + r * r * t

        area = 0.5 * (antiderivative(t1) - antiderivative(t0))
    return -area if reverse else area


def _loop_points(lines):
    """Points of one closed line loop, in walk order.

    Two lines meet when they share a sketch point. The start is not
    repeated at the end. ``None`` when the lines are not one loop.
    """
    if len(lines) < 3:
        return None
    adjacency = {}
    for line in lines:
        adjacency.setdefault(id(line.start), []).append((line, line.end))
        adjacency.setdefault(id(line.end), []).append((line, line.start))
    if any(len(neighbors) != 2 for neighbors in adjacency.values()):
        return None
    start = lines[0].start
    current_line = lines[0]
    current = lines[0].end
    ordered = [start]
    seen = {id(lines[0])}
    while True:
        ordered.append(current)
        nxt = None
        nxt_point = None
        for line, other in adjacency[id(current)]:
            if line is current_line or id(line) in seen:
                continue
            nxt = line
            nxt_point = other
            break
        if nxt is None:
            if current is start and len(seen) == len(lines):
                ordered.pop()
                return ordered
            return None
        seen.add(id(nxt))
        current_line = nxt
        current = nxt_point


def _shoelace(points):
    """Signed area of a closed point chain. The chain does not repeat its start."""
    area = 0.0
    count = len(points)
    for index, point in enumerate(points):
        nxt = points[(index + 1) % count]
        area += point.x * nxt.y - nxt.x * point.y
    return 0.5 * area


def _signed_area(entities):
    """Signed area of one closed chain, reversing an entity to continue."""
    pending = list(entities)
    first = pending.pop(0)
    area = _contrib(first, False)
    start, here = _endpoints(first)
    while not _near(here, start):
        match = None
        for index, entity in enumerate(pending):
            begin, end = _endpoints(entity)
            if _near(begin, here):
                match = (index, False, end)
                break
            if _near(end, here):
                match = (index, True, begin)
                break
        assert match is not None, 'the profile does not close'
        index, reverse, here = match
        area += _contrib(pending.pop(index), reverse)
    assert pending == []
    return area


# ── Mirror ────────────────────────────────────────────────────────────────────


class TestMirrorArcDoublesSignedArea:
    """A half-disk mirrored about its diameter is the full disk.

    The arc's radius is unchanged and its sweep changes sign, so the
    two arcs add. The diameter lies on the axis and is not copied.
    """

    def test_radius_holds_and_sweep_flips_and_area_doubles(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        arc = sk.arc(
            center, 1.0 * meter,
            start_angle=-90.0 * degree, sweep_angle=180.0 * degree,
            name='half',
        )
        end = sk.point(0.0 * meter, 1.0 * meter, name='E')
        start = sk.point(0.0 * meter, -1.0 * meter, name='S')
        closing = sk.line(end, start, name='diameter')

        half = _signed_area([arc, closing])
        created = mirror_entities(sk, [arc, closing], axis=closing)

        assert len(created) == 1
        mirrored = created[0]
        assert isinstance(mirrored, SketchArc)
        assert mirrored.radius == arc.radius
        assert mirrored.sweep_angle == -arc.sweep_angle
        assert mirrored.center is center

        mid = arc.point_at(0.5)
        mirrored_mid = mirrored.point_at(0.5)
        assert mid.x > 0.0
        assert mirrored_mid.x < 0.0
        assert mirrored_mid.x == pytest.approx(-mid.x)
        assert mirrored_mid.y == pytest.approx(mid.y)

        full = _signed_area([arc, mirrored])
        assert full == 2.0 * half
        assert closing not in created


class TestMirrorRectangleDoublesSignedArea:
    """Three sides of a 4 m × 2 m rectangle, mirrored about the fourth.

    The fourth side is the axis, so it is not copied. The six lines
    are one closed loop whose signed area is exactly twice the half.
    """

    def _half(self, sk):
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(4.0 * meter, 0.0 * meter, name='B')
        c = sk.point(4.0 * meter, 2.0 * meter, name='C')
        d = sk.point(0.0 * meter, 2.0 * meter, name='D')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        cd = sk.line(c, d, name='CD')
        axis = sk.line(d, a, name='axis')
        return ab, bc, cd, axis

    def test_signed_area_is_exactly_double(self):
        sk = _sketch()
        ab, bc, cd, axis = self._half(sk)
        half_points = _loop_points([ab, bc, cd, axis])
        assert half_points is not None
        half = _shoelace(half_points)
        created = mirror_entities(sk, [ab, bc, cd, axis], axis=axis)
        assert len(created) == 3
        assert axis not in created
        # The axis stays in the sketch. The closed loop is the three
        # sides plus their three images, walked on the sketch's points.
        full_points = _loop_points([ab, bc, cd, *created])
        assert full_points is not None
        assert len(full_points) == 6
        assert all(point in sk._points.values() for point in full_points)
        full = _shoelace(full_points)
        assert full == 2.0 * half
        assert half == 8.0
        assert full == 16.0

    def test_the_mirrored_lines_share_the_image_of_the_corner(self):
        sk = _sketch()
        ab, bc, cd, axis = self._half(sk)
        created = mirror_entities(sk, [ab, bc, cd], axis=axis)
        images = []
        for line in created:
            images.extend((line.start, line.end))
        # A and D stay; B and C each have one image, shared by two lines.
        assert len({id(point) for point in images}) == 4


class TestEntitiesOnTheAxisAreNotDuplicated:

    def test_a_point_and_a_line_on_the_axis_stay_single(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        on = sk.point(0.0 * meter, 0.4 * meter, name='on')
        off = sk.point(2.0 * meter, 0.4 * meter, name='off')
        also = sk.point(0.0 * meter, 0.2 * meter, name='p')
        q = sk.point(0.0 * meter, 0.8 * meter, name='q')
        segment = sk.line(also, q, name='on_axis')
        before = sk.n_entities

        created = mirror_entities(sk, [axis, on, segment, off], axis=axis)

        assert len(created) == 1
        assert isinstance(created[0], type(off))
        assert created[0] is not off
        assert created[0].x == pytest.approx(-2.0)
        assert created[0].y == pytest.approx(0.4)
        assert sk.n_entities == before + 1
        assert axis in sk.entities
        assert segment in sk.entities

    def test_a_circle_centred_on_the_axis_is_its_own_mirror(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        center = sk.point(0.0 * meter, 0.5 * meter, name='C')
        circle = sk.circle(center, 0.2 * meter, name='ring')
        before = sk.n_entities
        assert mirror_entities(sk, [circle], axis=axis) == []
        assert sk.n_entities == before

    def test_two_points_define_the_same_axis(self):
        sk = _sketch()
        axis, a, b = _vertical_axis(sk)
        off = sk.point(3.0 * meter, 1.0 * meter, name='off')
        created = mirror_entities(sk, [off], axis=(a, b))
        assert len(created) == 1
        assert created[0].x == pytest.approx(-3.0)
        assert created[0].y == pytest.approx(1.0)
        # The two points are already the line, so the pair is constrained.
        assert sk.constraints[-1].params['about'] is axis


class TestSymmetricConstraint:
    """``sk.symmetric`` — the point residual in ConstraintBuilder._symmetric."""

    def test_each_mirrored_point_is_constrained_about_the_line(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        start = sk.point(2.0 * meter, 0.0 * meter, name='S')
        end = sk.point(2.0 * meter, 1.0 * meter, name='E')
        line = sk.line(start, end, name='L')
        created = mirror_entities(sk, [line], axis=axis)

        assert len(created) == 1
        sym = [c for c in sk.constraints if c.kind == 'symmetric']
        pairs = {(c.lhs, c.rhs) for c in sym}
        assert pairs == {(start, created[0].start), (end, created[0].end)}
        assert {c.params['about'] for c in sym} == {axis}

    def test_two_points_with_no_line_mirror_without_a_constraint(self):
        sk = _sketch()
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(0.0 * meter, 1.0 * meter, name='B')
        off = sk.point(2.0 * meter, 0.5 * meter, name='P')
        created = mirror_entities(sk, [off], axis=(a, b))
        assert created[0].x == pytest.approx(-2.0)
        assert sk.constraints == []


class TestMirrorRefusals:

    def test_a_zero_length_line_is_degenerate(self):
        sk = _sketch()
        a = sk.point(1.0 * meter, 1.0 * meter, name='A')
        b = sk.point(1.0 * meter, 1.0 * meter, name='B')
        axis = sk.line(a, b, name='axis')
        point = sk.point(2.0 * meter, 0.0 * meter, name='P')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            mirror_entities(sk, [point], axis)
        assert exc.value.code == 'degenerate_axis'
        assert sk.n_entities == before
        assert 'origin' in sk._points
        assert sk.origin in sk._points.values()

    def test_two_coincident_points_are_degenerate(self):
        sk = _sketch()
        a = sk.point(1.0 * meter, 1.0 * meter, name='A')
        b = sk.point(1.0 * meter, 1.0 * meter, name='B')
        point = sk.point(2.0 * meter, 0.0 * meter, name='P')
        with pytest.raises(SketchTransformError) as exc:
            mirror_entities(sk, [point], (a, b))
        assert exc.value.code == 'degenerate_axis'

    def test_a_curve_is_unsupported_and_adds_nothing(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        curve = sk.curve_explicit(lambda x: x, (0.0, 1.0), name='wave')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            mirror_entities(sk, [curve], axis)
        assert exc.value.code == 'unsupported_entity'
        assert sk.n_entities == before


# ── Linear pattern ────────────────────────────────────────────────────────────


class TestLinearPattern:

    def test_four_circles_at_spacing_ten(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (1.0, 0.0), count=4, spacing=10.0 * meter,
        )
        circles = [circle, *created]
        assert all(isinstance(entity, SketchCircle) for entity in circles)
        assert [entity.center.x for entity in circles] == [0.0, 10.0, 20.0, 30.0]
        assert [entity.center.y for entity in circles] == [0.0, 0.0, 0.0, 0.0]
        assert [entity.radius for entity in circles] == [circle.radius] * 4
        assert len([e for e in sk.entities if isinstance(e, SketchCircle)]) == 4

    def test_direction_length_does_not_scale_the_spacing(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (5.0, 0.0), count=2, spacing=10.0 * meter,
        )
        assert created[0].center.x == 10.0

    def test_a_line_is_a_direction(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk, x=0.0)
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.2 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], axis, count=3, spacing=10.0 * meter,
        )
        assert [circle.center.y, created[0].center.y, created[1].center.y] == [
            0.0, 10.0, 20.0,
        ]

    def test_count_below_one_adds_nothing(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = sk.n_entities
        for count in (0, -1):
            with pytest.raises(SketchTransformError) as exc:
                linear_pattern_entities(
                    sk, [circle], (1.0, 0.0), count=count, spacing=10.0 * meter,
                )
            assert exc.value.code == 'count'
        assert sk.n_entities == before

    def test_count_one_keeps_only_the_seed(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = sk.n_entities
        assert linear_pattern_entities(
            sk, [circle], (1.0, 0.0), count=1, spacing=10.0 * meter,
        ) == []
        assert sk.n_entities == before

    def test_a_zero_direction_is_degenerate(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        with pytest.raises(SketchTransformError) as exc:
            linear_pattern_entities(
                sk, [circle], (0.0, 0.0), count=4, spacing=10.0 * meter,
            )
        assert exc.value.code == 'degenerate_axis'

    def test_a_curve_is_unsupported(self):
        sk = _sketch()
        curve = sk.curve_explicit(lambda x: x, (0.0, 1.0), name='wave')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            linear_pattern_entities(
                sk, [curve], (1.0, 0.0), count=3, spacing=1.0 * meter,
            )
        assert exc.value.code == 'unsupported_entity'
        assert sk.n_entities == before

    def test_skip_omits_those_instance_indices_without_renumbering(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (1.0, 0.0), count=6, spacing=10.0 * meter,
            skip=(2, 5),
        )
        circles = [circle, *created]
        assert [entity.center.x for entity in circles] == [0.0, 10.0, 30.0, 40.0]
        assert [entity.center.y for entity in circles] == [0.0, 0.0, 0.0, 0.0]
        assert len(created) == 3

    def test_skip_zero_is_the_exact_string(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = (sk.n_entities, sk.n_constraints)
        message = 'Linear pattern skip cannot include 0 (the seed).'
        with pytest.raises(SketchTransformError, match=re.escape(message)) as exc:
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=4, spacing=10.0 * meter,
                skip=(0,),
            )
        assert str(exc.value) == message
        assert exc.value.code == 'skip'
        assert (sk.n_entities, sk.n_constraints) == before
        with pytest.raises(SketchTransformError, match=re.escape(message)):
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=4, spacing=10.0 * meter,
                skip=(7, 0),
            )
        assert (sk.n_entities, sk.n_constraints) == before

    def test_skip_out_of_range_is_the_exact_string(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = (sk.n_entities, sk.n_constraints)
        message = (
            'Linear pattern skip index 7 is out of range '
            'for count=4; valid indices are 0..3.'
        )
        with pytest.raises(SketchTransformError, match=message) as exc:
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=4, spacing=10.0 * meter,
                skip=(7,),
            )
        assert str(exc.value) == message
        assert exc.value.code == 'skip'
        assert (sk.n_entities, sk.n_constraints) == before

    def test_skip_duplicate_index_is_the_exact_string(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = (sk.n_entities, sk.n_constraints)
        message = 'Linear pattern skip has duplicate index 2.'
        with pytest.raises(SketchTransformError, match=message) as exc:
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=6, spacing=10.0 * meter,
                skip=(2, 5, 2),
            )
        assert str(exc.value) == message
        assert exc.value.code == 'skip'
        assert (sk.n_entities, sk.n_constraints) == before


# ── Circular pattern ──────────────────────────────────────────────────────────


def _angles(circles):
    return [
        math.degrees(math.atan2(circle.center.y, circle.center.x)) % 360.0
        for circle in circles
    ]


class TestCircularPattern:

    def test_a_full_turn_of_six_has_no_seventh_at_360(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(
            sk, [circle], origin, count=6, total_angle=360 * degree,
        )
        circles = [circle, *created]
        assert len(circles) == 6
        assert len([e for e in sk.entities if isinstance(e, SketchCircle)]) == 6
        got = sorted(_angles(circles))
        expect = [0.0, 60.0, 120.0, 180.0, 240.0, 300.0]
        assert got == pytest.approx(expect, abs=1e-6)
        seed = (circle.center.x, circle.center.y)
        for copy in created:
            assert (copy.center.x, copy.center.y) != pytest.approx(seed)

    def test_the_default_angle_is_a_full_turn(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(sk, [circle], origin, count=4)
        got = sorted(_angles([circle, *created]))
        assert got == pytest.approx([0.0, 90.0, 180.0, 270.0], abs=1e-6)

    def test_ninety_degrees_with_count_three_spaces_at_45(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(
            sk, [circle], origin, count=3, total_angle=90 * degree,
        )
        got = sorted(_angles([circle, *created]))
        assert got == pytest.approx([0.0, 45.0, 90.0], abs=1e-6)
        assert len(created) == 2

    def test_an_angle_quantity_is_degrees(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(
            sk, [circle], origin, count=3, total_angle=90.0 * degree,
        )
        got = sorted(_angles([circle, *created]))
        assert got == pytest.approx([0.0, 45.0, 90.0], abs=1e-6)

    def test_a_rotated_arc_keeps_its_sweep_and_turns_its_start(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        arc = sk.arc(
            center, 0.2 * meter,
            start_angle=0.0 * degree, sweep_angle=90.0 * degree,
            name='seed',
        )
        created = circular_pattern_entities(
            sk, [arc], origin, count=2, total_angle=90 * degree,
        )
        copy = created[0]
        assert isinstance(copy, SketchArc)
        assert copy.radius == arc.radius
        assert copy.sweep_angle == pytest.approx(arc.sweep_angle)
        assert copy.center.x == pytest.approx(0.0, abs=1e-9)
        assert copy.center.y == pytest.approx(1.0)
        assert copy.start_angle == pytest.approx(arc.start_angle + math.pi / 2)

    def test_circular_pattern_of_a_circle_and_an_arc(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        hub = sk.point(1.0 * meter, 0.0 * meter, name='H')
        circle = sk.circle(hub, 0.3 * meter, name='seed_c')
        arc = sk.arc(
            hub, 0.3 * meter,
            start_angle=0.0 * degree, sweep_angle=90.0 * degree,
            name='seed_a',
        )
        before = (
            (circle.center.x, circle.center.y, circle.radius),
            (arc.center.x, arc.center.y, arc.radius,
             arc.start_angle, arc.sweep_angle),
        )
        created = circular_pattern_entities(
            sk, [circle, arc], origin, count=2, total_angle=90 * degree,
        )
        assert len(created) == 2
        copy_c, copy_a = created
        assert isinstance(copy_c, SketchCircle)
        assert isinstance(copy_a, SketchArc)
        assert copy_c.center is copy_a.center
        assert copy_c.center is not hub
        assert copy_c.center.x == pytest.approx(0.0, abs=1e-9)
        assert copy_c.center.y == pytest.approx(1.0)
        assert copy_c.radius == circle.radius
        assert copy_a.radius == arc.radius
        assert copy_a.sweep_angle == pytest.approx(arc.sweep_angle)
        assert copy_a.start_angle == pytest.approx(arc.start_angle + math.pi / 2)
        assert (
            (circle.center.x, circle.center.y, circle.radius),
            (arc.center.x, arc.center.y, arc.radius,
             arc.start_angle, arc.sweep_angle),
        ) == before
        equals = [c for c in sk.constraints if c.kind == 'equal']
        pairs = {frozenset((c.lhs, c.rhs)) for c in equals}
        assert frozenset((circle, copy_c)) in pairs
        assert frozenset((arc, copy_a)) in pairs

    def test_count_below_one_adds_nothing(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(sk, [circle], origin, count=0)
        assert exc.value.code == 'count'
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [circle], origin, count=-3, total_angle=90 * degree,
            )
        assert exc.value.code == 'count'
        assert sk.n_entities == before

    def test_a_curve_is_unsupported(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        curve = sk.curve_explicit(lambda x: x, (0.0, 1.0), name='wave')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(sk, [curve], origin, count=4)
        assert exc.value.code == 'unsupported_entity'
        assert sk.n_entities == before


# ── Review B: copies must not stack, and they must keep following ───────────


def _solver():
    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig

    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=4000,
        verbose=False, sympy_simplify=True,
    ))


def _reflect(px, py, ax, ay, dx, dy):
    length = math.hypot(dx, dy)
    nx, ny = -dy / length, dx / length
    dot = (px - ax) * nx + (py - ay) * ny
    return px - 2.0 * dot * nx, py - 2.0 * dot * ny


class TestCopiesMustNotStack:
    """A pattern that lands on the seed or on another copy is refused."""

    def test_720_degrees_with_count_6_lands_on_the_seed(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        before = (sk.n_entities, sk.n_constraints)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [circle], origin, count=6, total_angle=720 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        message = str(exc.value)
        assert '720' in message
        assert '360' in message
        assert 'count=6' in message
        assert (sk.n_entities, sk.n_constraints) == before

    def test_720_degrees_with_count_5_steps_by_144(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(
            sk, [circle], origin, count=5, total_angle=720 * degree,
        )
        assert len(created) == 4
        angles = _angles(created)
        assert angles == pytest.approx([144.0, 288.0, 72.0, 216.0], abs=1e-6)

    def test_a_total_angle_of_zero_stacks_every_copy(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [circle], origin, count=3, total_angle=0 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert '0' in str(exc.value)
        assert sk.n_entities == before

    def test_minus_360_matches_the_full_turn(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(
            sk, [circle], origin, count=6, total_angle=-360 * degree,
        )
        got = sorted(_angles([circle, *created]))
        assert got == pytest.approx(
            [0.0, 60.0, 120.0, 180.0, 240.0, 300.0], abs=1e-6,
        )
        assert len(created) == 5

    def test_a_spacing_of_zero_stacks_every_copy(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=4, spacing=0.0 * meter,
            )
        assert exc.value.code == 'coincident_copy'
        assert '0' in str(exc.value)
        assert sk.n_entities == before

    def test_a_negative_spacing_reverses_the_direction(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (1.0, 0.0), count=3, spacing=-10.0 * meter,
        )
        assert [circle.center.x, created[0].center.x, created[1].center.x] == [
            0.0, -10.0, -20.0,
        ]

    def test_an_entity_listed_twice_is_copied_once(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        start = sk.point(2.0 * meter, 0.0 * meter, name='S')
        end = sk.point(2.0 * meter, 1.0 * meter, name='E')
        line = sk.line(start, end, name='L')
        created = mirror_entities(sk, [line, line], axis)
        assert len(created) == 1
        sym = [c for c in sk.constraints if c.kind == 'symmetric']
        assert len(sym) == 2
        assert all(isinstance(c.lhs, type(start)) for c in sym)

    def test_a_point_at_the_pattern_centre_is_refused(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [origin], origin, count=4, total_angle=360 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert 'O' in str(exc.value)
        assert sk.n_entities == before

    def test_a_truncated_two_pi_with_count_6_is_within_1_um_of_the_seed(self):
        """``6.28318`` rad is not a full turn at 1e-6°, and not 1 nm.

        Count 6 at a 10 mm radius puts the last copy about 53 nm
        from the seed. That is inside 1 µm, so the pattern is refused
        and the sketch is unchanged.
        """
        sk = _sketch()
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        seed = sk.point(10.0 * mm, 0.0 * mm, name='S')
        before = (sk.n_entities, sk.n_constraints, seed.x, seed.y)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [seed], origin, count=6,
                total_angle=6.28318 * radian,
            )
        assert exc.value.code == 'coincident_copy'
        assert '1 µm' in str(exc.value)
        assert 'S' in str(exc.value)
        assert (sk.n_entities, sk.n_constraints, seed.x, seed.y) == before

    def test_360_0001_degrees_with_count_6_is_within_1_um_of_the_seed(self):
        """``360.0001°`` is outside the 1e-6° full-turn check.

        At 10 mm the last copy is about 17 nm from the seed.
        """
        sk = _sketch()
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        seed = sk.point(10.0 * mm, 0.0 * mm, name='S')
        before = (sk.n_entities, sk.n_constraints)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [seed], origin, count=6,
                total_angle=360.0001 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert '1 µm' in str(exc.value)
        assert (sk.n_entities, sk.n_constraints) == before

    def test_a_centred_ellipse_count_4_coincides_with_the_seed(self):
        """Count 4 about the ellipse's own centre lands at 180°.

        Ellipse axes repeat every half turn. Before 272b6581 this
        raised ``coincident_copy``. After it, two copies stacked at
        90° and 270°.
        """
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        ellipse = sk.ellipse(
            origin, 0.4 * meter, 0.2 * meter, 0.0, name='E',
        )
        before = (sk.n_entities, sk.n_constraints)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [ellipse], origin, count=4, total_angle=360 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert (sk.n_entities, sk.n_constraints) == before

    def test_a_centred_ellipse_count_2_coincides_with_the_seed(self):
        """Count 2 about the ellipse's own centre is a half turn.

        Before 272b6581 this raised ``coincident_copy``. After it,
        the copy was dropped and the call returned ``[]``.
        """
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        ellipse = sk.ellipse(
            origin, 0.4 * meter, 0.2 * meter, 0.0, name='E',
        )
        before = (sk.n_entities, sk.n_constraints)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [ellipse], origin, count=2, total_angle=360 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert (sk.n_entities, sk.n_constraints) == before

    def test_a_full_turn_arc_about_its_own_centre_is_refused(self):
        """A 360° arc patterned about its own centre is the same arc.

        Before 272b6581 this raised ``coincident_copy``. After it,
        the copy was dropped and the call returned ``[]``.
        """
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        arc = sk.arc(
            origin, 0.2 * meter,
            start_angle=20.0 * degree, sweep_angle=360.0 * degree,
            name='full',
        )
        before = (sk.n_entities, sk.n_constraints)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [arc], origin, count=2, total_angle=360 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert (sk.n_entities, sk.n_constraints) == before

    def test_a_circle_centred_on_the_pattern_centre_is_refused(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        circle = sk.circle(origin, 0.2 * meter, name='seed')
        before = (sk.n_entities, sk.n_constraints, circle.radius)
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [circle], origin, count=4, total_angle=360 * degree,
            )
        assert exc.value.code == 'coincident_copy'
        assert 'seed' in str(exc.value)
        assert (sk.n_entities, sk.n_constraints, circle.radius) == before


class TestConstructionIsKept:

    def _off_line(self, sk):
        axis, _a, _b = _vertical_axis(sk)
        start = sk.point(2.0 * meter, 0.0 * meter, name='S')
        end = sk.point(2.0 * meter, 1.0 * meter, name='E')
        line = sk.line(start, end, name='L')
        return axis, line

    def test_a_construction_wrapper_copies_as_construction(self):
        sk = _sketch()
        axis, line = self._off_line(sk)
        wrapped = sk.construction(line, name='CL_src')
        created = mirror_entities(sk, [wrapped], axis)
        assert len(created) == 1
        assert isinstance(created[0], SketchConstruction)
        assert isinstance(created[0].underlying, SketchLine)
        assert created[0].underlying is not line
        assert created[0].underlying.start.x == pytest.approx(-2.0)

    def test_a_line_already_marked_construction_copies_as_construction(self):
        sk = _sketch()
        axis, line = self._off_line(sk)
        sk.construction(line, name='CL_src')
        created = mirror_entities(sk, [line], axis)
        assert len(created) == 1
        assert isinstance(created[0], SketchConstruction)
        assert isinstance(created[0].underlying, SketchLine)
        assert created[0].underlying.start.x == pytest.approx(-2.0)
        assert created[0].underlying.end.x == pytest.approx(-2.0)


class TestConstraintsHoldAfterADrag:
    """The ties are solver constraints, so a drag and a re-solve keep them."""

    def test_a_dragged_point_stays_the_mirror(self):
        sk = _sketch()
        axis, a, b = _vertical_axis(sk)
        src = sk.point(2.0 * meter, 0.5 * meter, name='S')
        image = mirror_entities(sk, [src], axis)[0]
        src._x_si = 4.0
        src._y_si = 1.0
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.fixed_point(src))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ix, iy = result.positions[image.name]
        assert ix == pytest.approx(-4.0, abs=1e-6)
        assert iy == pytest.approx(1.0, abs=1e-6)

    def test_a_reused_on_axis_point_is_held_on_the_axis(self):
        sk = _sketch()
        axis, a, b = _vertical_axis(sk)
        src = sk.point(0.0 * meter, 0.4 * meter, name='on')
        assert mirror_entities(sk, [src], axis) == []
        assert any(
            c.kind == 'on_curve' and c.lhs is src and c.rhs is axis
            for c in sk.constraints
        )
        src._x_si = 0.05
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        x, _y = result.positions['on']
        assert x == pytest.approx(0.0, abs=1e-6)

    def test_a_mirrored_circle_radius_follows_the_source(self):
        sk = _sketch()
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(0.0 * meter, 4.0 * meter, name='B')
        axis = sk.line(a, b, name='axis')
        center = sk.point(2.0 * meter, 2.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='ring')
        image = mirror_entities(sk, [circle], axis)[0]
        assert isinstance(image, SketchCircle)
        sym = [c for c in sk.constraints if c.kind == 'symmetric']
        assert sym
        assert all(isinstance(c.lhs, type(center)) for c in sym)
        assert any(
            c.kind == 'equal' and {c.lhs, c.rhs} == {circle, image}
            for c in sk.constraints
        )
        spoke = sk.point(2.0 * meter, 3.5 * meter, name='spoke')
        spoke_line = sk.line(center, spoke, name='spoke_line')
        probe = sk.point(
            image.center.x * meter,
            (image.center.y + 1.0) * meter,
            name='probe',
        )
        probe_line = sk.line(image.center, probe, name='probe_line')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(center),
            sk.fixed_point(spoke),
            sk.vertical(spoke_line),
            sk.on_curve(spoke, circle),
            sk.vertical(probe_line),
            sk.on_curve(probe, image),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        cx, cy = result.positions[image.center.name]
        px, py = result.positions['probe']
        assert math.hypot(px - cx, py - cy) == pytest.approx(1.5, abs=1e-4)
        sx, sy = result.positions['spoke']
        assert math.hypot(sx - 2.0, sy - 2.0) == pytest.approx(1.5, abs=1e-4)

    def test_a_linear_copy_follows_a_drag_of_the_seed(self):
        sk = _sketch()
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(1.0 * meter, 0.0 * meter, name='B')
        direction = sk.line(a, b, name='dir')
        seed = sk.point(0.0 * meter, 1.0 * meter, name='S')
        image = linear_pattern_entities(
            sk, [seed], direction, count=2, spacing=10.0 * meter,
        )[0]
        seed._y_si = 3.0
        sk.constrain(
            sk.fixed_point(a), sk.fixed_point(b), sk.fixed_point(seed),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ix, iy = result.positions[image.name]
        assert ix == pytest.approx(10.0, abs=1e-5)
        assert iy == pytest.approx(3.0, abs=1e-5)

    def test_a_circular_copy_follows_a_drag_along_the_circle(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        seed = sk.point(1.0 * meter, 0.0 * meter, name='S')
        image = circular_pattern_entities(
            sk, [seed], origin, count=2, total_angle=180 * degree,
        )[0]
        seed._x_si = 0.0
        seed._y_si = 1.0
        sk.constrain(sk.fixed_point(origin), sk.fixed_point(seed))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ix, iy = result.positions[image.name]
        # 180° is the point reflection through the centre, a linear
        # midpoint, so the copy is the exact opposite of the seed.
        assert ix == pytest.approx(0.0, abs=1e-9)
        assert iy == pytest.approx(-1.0, abs=1e-9)

    def test_a_patterned_circle_is_tied_to_the_source_radius(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (1.0, 0.0), count=2, spacing=5.0 * meter,
        )
        equal = [c for c in sk.constraints if c.kind == 'equal']
        assert len(equal) == 1
        assert {equal[0].lhs, equal[0].rhs} == {circle, created[0]}

    def test_a_mirror_refuses_when_the_solved_point_differs_from_the_stored_one(self):
        sk = _sketch()
        axis, a, b = _vertical_axis(sk)
        authored = sk.point(2.0 * meter, 2.0 * meter, name='S')
        target = sk.point(2.0 * meter, 0.0 * meter, name='T')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(target),
            sk.coincident(authored, target),
        )
        before = (sk.n_entities, sk.n_constraints, authored.x, authored.y)
        with pytest.raises(SketchTransformError) as exc:
            mirror_entities(sk, [authored], axis)
        assert exc.value.code == 'unsolved_sketch'
        assert 'S' in str(exc.value)
        assert (sk.n_entities, sk.n_constraints, authored.x, authored.y) == before
        assert authored.x == 2.0
        assert authored.y == 2.0
        # A refused transform must not leave a probe snapshot on the
        # sketch. The warm-start cache is rolled back.
        assert not hasattr(sk, '_last_converged_coords')
        from kenforma.solver.solver import _SKETCH_CACHE
        assert getattr(sk, '_solve_cache_id', None) is not None
        assert not any(_SKETCH_CACHE.belongs(key, sk) for key in _SKETCH_CACHE._cache)


def _record(entity):
    """Coordinates, radii, and angles exactly as stored on one entity."""
    if isinstance(entity, SketchPoint):
        return ('point', entity.name, entity.x, entity.y)
    if isinstance(entity, SketchLine):
        return (
            'line', entity.name,
            entity.start.x, entity.start.y, entity.end.x, entity.end.y,
        )
    if isinstance(entity, SketchArc):
        return (
            'arc', entity.name,
            entity.center.x, entity.center.y, entity.radius,
            entity.start_angle, entity.sweep_angle,
        )
    if isinstance(entity, SketchCircle):
        return (
            'circle', entity.name,
            entity.center.x, entity.center.y, entity.radius,
        )
    if isinstance(entity, SketchEllipse):
        return (
            'ellipse', entity.name,
            entity.center.x, entity.center.y,
            entity.semi_major, entity.semi_minor, entity.angle_rad,
        )
    if isinstance(entity, SketchConstruction):
        return ('construction', entity.name, _record(entity.underlying))
    return ('other', entity.name, type(entity).__name__)


def _seed_sketch(constrained):
    """A point stored at x=9, plus a line, arc, circle, and ellipse.

    With constraints, the point at x=9 is coincident with a fixed
    point at x=10. Solving that sketch would move it. The transform
    must not.
    """
    sk = _sketch()
    axis_a = sk.point(0.0 * meter, 0.0 * meter, name='axis_a')
    axis_b = sk.point(0.0 * meter, 4.0 * meter, name='axis_b')
    axis = sk.line(axis_a, axis_b, name='axis')
    hub = sk.point(0.0 * meter, 0.0 * meter, name='hub')
    stored = sk.point(9.0 * meter, 1.0 * meter, name='stored')
    target = sk.point(10.0 * meter, 1.0 * meter, name='target')
    line_end = sk.point(9.0 * meter, 2.0 * meter, name='line_end')
    line = sk.line(stored, line_end, name='seed_line')
    arc_center = sk.point(3.0 * meter, 1.0 * meter, name='arc_c')
    arc = sk.arc(
        arc_center, 0.4 * meter,
        start_angle=20.0 * degree, sweep_angle=50.0 * degree,
        name='seed_arc',
    )
    circle_center = sk.point(4.0 * meter, 1.0 * meter, name='circ_c')
    circle = sk.circle(circle_center, 0.3 * meter, name='seed_circle')
    ellipse_center = sk.point(5.0 * meter, 1.5 * meter, name='ell_c')
    ellipse = sk.ellipse(
        ellipse_center, 0.5 * meter, 0.2 * meter, 15.0, name='seed_ellipse',
    )
    if constrained:
        sk.constrain(
            sk.fixed_point(axis_a),
            sk.fixed_point(axis_b),
            sk.fixed_point(hub),
            sk.fixed_point(target),
            sk.coincident(stored, target),
        )
    seeds = [stored, line, arc, circle, ellipse]
    return sk, axis, hub, stored, seeds


class TestSourceCoordinatesStayStored:
    """Copies are placed from stored coordinates. Nothing is written back."""

    def test_sources_match_before_and_after_each_transform(self):
        for kind in ('mirror', 'linear', 'circular'):
            sk, axis, hub, stored, seeds = _seed_sketch(False)
            sources = list(sk.entities)
            before = tuple(_record(entity) for entity in sources)
            if kind == 'mirror':
                created = mirror_entities(sk, seeds, axis)
                image = created[0]
                assert image.x == -9.0
                assert image.y == 1.0
            elif kind == 'linear':
                created = linear_pattern_entities(
                    sk, seeds, (1.0, 0.0), count=2, spacing=1.0 * meter,
                )
                image = created[0]
                assert image.x == 10.0
                assert image.y == 1.0
            else:
                created = circular_pattern_entities(
                    sk, seeds, hub, count=2, total_angle=180 * degree,
                )
                image = created[0]
                assert image.x == pytest.approx(-9.0, abs=1e-9)
                assert image.y == pytest.approx(-1.0, abs=1e-9)
            assert isinstance(image, SketchPoint)
            assert image is not stored
            after = tuple(_record(entity) for entity in sources)
            assert after == before, kind
            assert stored.x == 9.0
            assert stored.y == 1.0

    def test_a_constrained_seed_is_refused_and_not_moved(self):
        for kind in ('mirror', 'linear', 'circular'):
            sk, axis, hub, stored, seeds = _seed_sketch(True)
            sources = list(sk.entities)
            before = tuple(_record(entity) for entity in sources)
            n_before = (sk.n_entities, sk.n_constraints)
            with pytest.raises(SketchTransformError) as exc:
                if kind == 'mirror':
                    mirror_entities(sk, seeds, axis)
                elif kind == 'linear':
                    linear_pattern_entities(
                        sk, seeds, (1.0, 0.0), count=2, spacing=1.0 * meter,
                    )
                else:
                    circular_pattern_entities(
                        sk, seeds, hub, count=2, total_angle=180 * degree,
                    )
            assert exc.value.code == 'unsolved_sketch', kind
            assert 'stored' in str(exc.value)
            assert tuple(_record(entity) for entity in sources) == before
            assert (sk.n_entities, sk.n_constraints) == n_before
            assert stored.x == 9.0
            assert stored.y == 1.0


def _dof(sketch):
    from kenforma.solver import entity_dof
    return entity_dof(sketch)


class TestPatternConstraintsAreIndependent:
    """Each copy adds no free motion and no redundant row.

    ``total_dof`` is the Jacobian nullity. A copy that is fully
    determined relative to the seed leaves that count where it was.
    Status stays off ``OVERCONSTRAINED``: a parallel row on top of
    equal-and-distance, or both the chord and the orbit at 180°, is
    the redundant set this refuses.
    """

    def _assert_same_dof(self, sketch, before, expected):
        report = _dof(sketch)
        assert report.status.value != 'overconstrained'
        assert all(
            item.state.value != 'overconstrained'
            for item in report.by_id.values()
        )
        assert report.total_dof == expected
        assert report.total_dof == before

    def test_linear_along_a_line_keeps_six(self):
        sk = _sketch()
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(1.0 * meter, 0.0 * meter, name='B')
        direction = sk.line(a, b, name='dir')
        seed = sk.point(0.0 * meter, 1.0 * meter, name='S')
        before = _dof(sk).total_dof
        linear_pattern_entities(
            sk, [seed], direction, count=2, spacing=10.0 * meter,
        )
        # Direction endpoints (4) and the seed (2). The copy is held
        # by distance and equal point-line distance.
        self._assert_same_dof(sk, before, 6)

    def test_linear_along_xy_keeps_two(self):
        sk = _sketch()
        seed = sk.point(0.0 * meter, 1.0 * meter, name='S')
        before = _dof(sk).total_dof
        linear_pattern_entities(
            sk, [seed], (1.0, 1.0), count=2, spacing=10.0 * meter,
        )
        # Distance alone leaves the copy free to flip across the
        # seed. The construction line's angle removes that motion.
        self._assert_same_dof(sk, before, 2)

    def test_circular_about_a_fixed_centre_keeps_two(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        seed = sk.point(1.0 * meter, 0.0 * meter, name='S')
        sk.constrain(sk.fixed_point(origin))
        before = _dof(sk).total_dof
        circular_pattern_entities(
            sk, [seed], origin, count=4, total_angle=90 * degree,
        )
        self._assert_same_dof(sk, before, 2)

    def test_circular_about_a_free_centre_keeps_six(self):
        sk = _sketch()
        origin = sk.point(1.0 * meter, 2.0 * meter, name='O')
        start = sk.point(4.0 * meter, 2.0 * meter, name='P')
        end = sk.point(4.0 * meter, 3.0 * meter, name='Q')
        seed = sk.line(start, end, name='seed')
        before = _dof(sk).total_dof
        circular_pattern_entities(
            sk, [seed], origin, count=4, total_angle=90 * degree,
        )
        # Free centre (2) plus the seed line (4). Equal spokes and
        # the pattern angle remove the copy's 4.
        self._assert_same_dof(sk, before, 6)

    def test_circular_count_2_at_180_degrees_keeps_two(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        seed = sk.point(1.0 * meter, 0.0 * meter, name='S')
        sk.constrain(sk.fixed_point(origin))
        before = _dof(sk).total_dof
        circular_pattern_entities(
            sk, [seed], origin, count=2, total_angle=180 * degree,
        )
        kinds = [c.kind for c in sk.constraints]
        assert 'midpoint' in kinds
        assert kinds.count('distance') == 0
        assert kinds.count('angle') == 0
        self._assert_same_dof(sk, before, 2)

    def test_a_half_turn_of_a_line_about_a_free_centre_keeps_six(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        start = sk.point(1.0 * meter, 0.0 * meter, name='P')
        end = sk.point(1.0 * meter, 2.0 * meter, name='Q')
        seed = sk.line(start, end, name='seed')
        before = _dof(sk).total_dof
        circular_pattern_entities(
            sk, [seed], origin, count=2, total_angle=180 * degree,
        )
        assert any(c.kind == 'midpoint' for c in sk.constraints)
        assert not any(c.kind == 'angle' for c in sk.constraints)
        self._assert_same_dof(sk, before, 6)


class TestAMillimetreHalfTurnFollowsTheSeed:

    def test_a_millimetre_mirror_follows_the_seed(self):
        """Mirror of (7 mm, 4 mm) across x = 0 is (−7 mm, 4 mm).

        The image is the point reflection of the seed through the
        axis: x changes sign, y does not. 7 mm is 0.007 m.
        """
        sk = _sketch()
        axis, a, b = _vertical_axis(sk)
        src = sk.point(2.0 * mm, 0.5 * mm, name='S')
        image = mirror_entities(sk, [src], axis)[0]
        src._x_si = (7.0 * mm).to(meter).magnitude
        src._y_si = (4.0 * mm).to(meter).magnitude
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.fixed_point(src))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        ix, iy = result.positions[image.name]
        assert ix == pytest.approx(-0.007, abs=1e-9)
        assert iy == pytest.approx(0.004, abs=1e-9)

    def test_moving_the_seed_carries_the_copy_within_1e_9_m(self):
        sk = _sketch()
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        seed = sk.point(4.0 * mm, 3.0 * mm, name='S')
        image = circular_pattern_entities(
            sk, [seed], origin, count=2, total_angle=180 * degree,
        )[0]
        seed._x_si = (6.0 * mm).to(meter).magnitude
        seed._y_si = (1.0 * mm).to(meter).magnitude
        sk.constrain(sk.fixed_point(origin), sk.fixed_point(seed))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        ix, iy = result.positions[image.name]
        assert ix == pytest.approx(-0.006, abs=1e-9)
        assert iy == pytest.approx(-0.001, abs=1e-9)


def _mm(value):
    return (value * mm).to(meter).magnitude


def _rotated(x, y, angle):
    """``(x, y)`` rotated about the origin by ``angle`` radians."""
    c, s = math.cos(angle), math.sin(angle)
    return (x * c - y * s, x * s + y * c)


class TestTheCopyFollowsTheLiveSeed:

    def test_a_circular_copy_is_not_pinned_to_the_authored_radius(self):
        """Count 4 of a full turn is stations at 90°, 180°, 270°.

        180° is the midpoint. 90° and 270° are an equal spoke and the
        pattern angle. Neither station stores ``distance == 20 mm``.
        """
        sk = _sketch()
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        seed = sk.point(20.0 * mm, 0.0 * mm, name='S')
        circular_pattern_entities(
            sk, [seed], origin, count=4, total_angle=360 * degree,
        )
        assert not any(c.kind == 'distance' for c in sk.constraints)
        assert any(c.kind == 'midpoint' for c in sk.constraints)
        equals = [c for c in sk.constraints if c.kind == 'equal']
        angles = [c for c in sk.constraints if c.kind == 'angle']
        assert len(equals) == 2
        assert len(angles) == 2
        got = {round(float(c.value.to(degree).magnitude), 6) for c in angles}
        assert got == {90.0, 270.0}


class TestMillimetreSeedMovesFollow:
    """The copy is formulated against the live seed.

    Each expectation is the rigid image of the moved seed. The
    linear 3 mm / 5 mm move, the +10° and +90° circular moves,
    and the radial / centre pair all re-solve at millimetre scale.
    """

    def test_a_linear_seed_moves_to_3_mm_5_mm(self):
        """Spacing 10 mm along +x, count 3. Seed at (3 mm, 5 mm).

        Copy i is the seed plus ``(10 i, 0)`` mm, so (13 mm, 5 mm)
        and (23 mm, 5 mm). In metres that is (0.013, 0.005) and
        (0.023, 0.005).
        """
        sk = _sketch()
        seed = sk.point(0.0 * mm, 0.0 * mm, name='S')
        images = linear_pattern_entities(
            sk, [seed], (1.0, 0.0), count=3, spacing=10.0 * mm,
        )
        seed._x_si = _mm(3.0)
        seed._y_si = _mm(5.0)
        sk.constrain(sk.fixed_point(seed))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert result.positions[images[0].name] == pytest.approx(
            (0.013, 0.005), abs=1e-9,
        )
        assert result.positions[images[1].name] == pytest.approx(
            (0.023, 0.005), abs=1e-9,
        )

    def test_a_circular_seed_moves_by_10_degrees(self):
        """Radius 20 mm, full turn, count 4. Stations 90°, 180°, 270°.

        The seed moves from 0° to 10° on that circle. Each copy
        moves by the same 10°. The 100° station is
        ``20 mm * (cos 100°, sin 100°)``.
        """
        sk = _sketch()
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        radius = _mm(20.0)
        seed = sk.point(20.0 * mm, 0.0 * mm, name='S')
        images = circular_pattern_entities(
            sk, [seed], origin, count=4, total_angle=360 * degree,
        )
        turn = math.radians(10.0)
        seed._x_si, seed._y_si = _rotated(radius, 0.0, turn)
        sk.constrain(sk.fixed_point(origin), sk.fixed_point(seed))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        for index, station in enumerate((90.0, 180.0, 270.0)):
            expected = _rotated(radius, 0.0, math.radians(station + 10.0))
            assert result.positions[images[index].name] == pytest.approx(
                expected, abs=1e-9,
            )

    def test_a_circular_seed_moves_by_90_degrees(self):
        """Same pattern. The seed moves from 0° to 90°, to (0, 20 mm).

        The old 90° station lands at 180°, which is (−20 mm, 0).
        """
        sk = _sketch()
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        radius = _mm(20.0)
        seed = sk.point(20.0 * mm, 0.0 * mm, name='S')
        images = circular_pattern_entities(
            sk, [seed], origin, count=4, total_angle=360 * degree,
        )
        seed._x_si, seed._y_si = _rotated(radius, 0.0, math.radians(90.0))
        sk.constrain(sk.fixed_point(origin), sk.fixed_point(seed))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        for index, station in enumerate((90.0, 180.0, 270.0)):
            expected = _rotated(radius, 0.0, math.radians(station + 90.0))
            assert result.positions[images[index].name] == pytest.approx(
                expected, abs=1e-9,
            )

    def test_a_radial_move_and_a_centre_move_follow(self):
        """20 mm out to 25 mm, then a centre shift of 5 mm.

        Radial: the seed goes from (20 mm, 0) to (25 mm, 0). The
        90° copy is (0, 25 mm). Centre: the centre goes to
        (5 mm, 0) and the seed stays at (20 mm, 0), so the radius
        is 15 mm. The 90° copy is the centre plus (0, 15 mm),
        which is (5 mm, 15 mm).
        """
        radial = _sketch()
        origin = radial.point(0.0 * mm, 0.0 * mm, name='O')
        seed = radial.point(20.0 * mm, 0.0 * mm, name='S')
        images = circular_pattern_entities(
            radial, [seed], origin, count=4, total_angle=360 * degree,
        )
        seed._x_si = _mm(25.0)
        radial.constrain(radial.fixed_point(origin), radial.fixed_point(seed))
        result = _solver().solve(radial)
        assert result.converged, result.summary()
        assert result.positions[images[0].name] == pytest.approx(
            (0.0, 0.025), abs=1e-9,
        )

        shifted = _sketch()
        origin = shifted.point(0.0 * mm, 0.0 * mm, name='O')
        seed = shifted.point(20.0 * mm, 0.0 * mm, name='S')
        images = circular_pattern_entities(
            shifted, [seed], origin, count=4, total_angle=360 * degree,
        )
        origin._x_si = _mm(5.0)
        shifted.constrain(
            shifted.fixed_point(origin), shifted.fixed_point(seed),
        )
        result = _solver().solve(shifted)
        assert result.converged, result.summary()
        # centre (0.005, 0) + rotate(seed − centre, 90°)
        # seed − centre = (0.015, 0); 90° CCW is (0, 0.015).
        assert result.positions[images[0].name] == pytest.approx(
            (0.005, 0.015), abs=1e-9,
        )


class TestRotationAboutAnEndpointReusesIt:

    def test_the_endpoint_is_not_copied(self):
        for total in (90 * degree, 180 * degree):
            sk = _sketch()
            start = sk.point(0.0 * meter, 0.0 * meter, name='A')
            end = sk.point(1.0 * meter, 0.0 * meter, name='B')
            line = sk.line(start, end, name='seed')
            created = circular_pattern_entities(
                sk, [line], start, count=2, total_angle=total,
            )
            image = created[0]
            assert isinstance(image, SketchLine)
            assert image.start is start
            assert image.end is not end
            assert image.end is not start
            names = set(sk._points)
            # Main hides the reserved origin from _points keys / set().
            assert names == {'A', 'B', image.end.name}
            assert sk._points['A'] is start
            assert 'origin' in sk._points
            assert sk.origin in sk._points.values()


def _pad_19_by_10():
    """A 19 mm × 10 mm profile whose width constraint says 20 mm.

    Solving it and writing the result back would move corner B from
    19 mm to about 20 mm. The point named ``unused`` is not on the
    profile. Returns the part and the sketch the extrude stored.
    """
    from kenforma.part import Part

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


class TestAnUnusedPointDoesNotMoveThePad:
    """A pattern must not write a solution onto points it does not copy.

    The part geometry hash reads every sketch point. An empty copy
    list adds nothing, so that hash stays byte-identical. Patterning
    the unused point adds the copy, which the hash has to include;
    the pad's own points stay the coordinates it was authored with.
    """

    def test_an_empty_copy_list_leaves_the_hash_and_every_point(self):
        from kenforma.geometry.hashing import part_geometry_hash

        part, sk = _pad_19_by_10()
        before_hash = part_geometry_hash(part)
        before = _point_coords(sk)
        n_before = (sk.n_entities, sk.n_constraints)
        linear_pattern_entities(
            sk, [], sk._lines['AB'], count=2, spacing=5.0 * mm,
        )
        assert part_geometry_hash(part) == before_hash
        assert _point_coords(sk) == before
        assert (sk.n_entities, sk.n_constraints) == n_before
        assert sk._points['B'].x == 0.019
        assert sk._points['B'].y == 0.0

    def test_default_skip_matches_explicit_empty_skip_hash(self):
        from kenforma.geometry.hashing import part_geometry_hash

        part, sk = _pad_19_by_10()
        linear_pattern_entities(
            sk, [sk._points['unused']], sk._lines['AB'],
            count=4, spacing=5.0 * mm,
        )
        twin, tsk = _pad_19_by_10()
        linear_pattern_entities(
            tsk, [tsk._points['unused']], tsk._lines['AB'],
            count=4, spacing=5.0 * mm, skip=(),
        )
        assert part_geometry_hash(part) == part_geometry_hash(twin)

    def test_patterning_the_unused_point_leaves_every_existing_point(self):
        from kenforma.geometry.hashing import part_geometry_hash

        part, sk = _pad_19_by_10()
        before = _point_coords(sk)
        existing = list(sk._points.values())
        linear_pattern_entities(
            sk, [sk._points['unused']], sk._lines['AB'],
            count=2, spacing=5.0 * mm,
        )
        assert _point_coords(sk)[:len(before)] == before
        for point, (name, x, y) in zip(existing, before):
            assert point.name == name
            assert point.x == x
            assert point.y == y
        assert sk._points['B'].x == 0.019
        assert sk._points['B'].y == 0.0
        image = sk._points['P0']
        assert image.x == 0.045
        assert image.y == 0.04

        twin, twin_sk = _pad_19_by_10()
        twin_sk.point(45.0 * mm, 40.0 * mm)
        assert part_geometry_hash(part) == part_geometry_hash(twin)


class TestAngleAndDirectionUnits:

    def test_a_bare_angle_is_refused(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        before = sk.n_entities
        with pytest.raises(TypeError, match='angle Quantity'):
            circular_pattern_entities(
                sk, [circle], origin, count=4, total_angle=2 * math.pi,
            )
        assert sk.n_entities == before

    def test_a_radian_quantity_is_a_full_turn(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 0.1 * meter, name='seed')
        created = circular_pattern_entities(
            sk, [circle], origin, count=4,
            total_angle=(2 * math.pi) * radian,
        )
        got = sorted(_angles([circle, *created]))
        assert got == pytest.approx([0.0, 90.0, 180.0, 270.0], abs=1e-6)

    def test_a_mixed_direction_is_refused(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = sk.n_entities
        with pytest.raises(TypeError, match='Mixed'):
            linear_pattern_entities(
                sk, [circle], (1.0 * mm, 1), count=2, spacing=10.0 * meter,
            )
        assert sk.n_entities == before

    def test_two_length_components_are_normalised(self):
        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (1.0 * mm, 0.0 * mm), count=2, spacing=10.0 * meter,
        )
        assert created[0].center.x == pytest.approx(10.0)
        assert created[0].center.y == pytest.approx(0.0)


class TestTiltedAxisAndEllipse:

    def test_a_point_mirrors_across_a_tilted_axis(self):
        sk = _sketch()
        ang = math.radians(30.0)
        a = sk.point(1.0 * meter, 2.0 * meter, name='A')
        b = sk.point(
            (1.0 + math.cos(ang)) * meter,
            (2.0 + math.sin(ang)) * meter,
            name='B',
        )
        axis = sk.line(a, b, name='axis')
        point = sk.point(2.0 * meter, 2.0 * meter, name='P')
        created = mirror_entities(sk, [point], axis)
        assert created[0].x == pytest.approx(1.5, abs=1e-12)
        assert created[0].y == pytest.approx(2.8660254037844384, abs=1e-12)

    def test_an_arc_mirrors_across_a_tilted_axis(self):
        sk = _sketch()
        ang = math.radians(30.0)
        a = sk.point(1.0 * meter, 2.0 * meter, name='A')
        b = sk.point(
            (1.0 + math.cos(ang)) * meter,
            (2.0 + math.sin(ang)) * meter,
            name='B',
        )
        axis = sk.line(a, b, name='axis')
        center = sk.point(2.0 * meter, 2.0 * meter, name='C')
        arc = sk.arc(
            center, 0.5 * meter,
            start_angle=20.0 * degree, sweep_angle=130.0 * degree,
            name='arc',
        )
        image = mirror_entities(sk, [arc], axis)[0]
        assert isinstance(image, SketchArc)
        assert image.radius == pytest.approx(arc.radius)
        assert image.sweep_angle == pytest.approx(-arc.sweep_angle)
        assert image.center.x == pytest.approx(1.5, abs=1e-12)
        assert image.center.y == pytest.approx(2.8660254037844384, abs=1e-12)
        samples = (arc.start_point, arc.end_point, arc.point_at(0.5))
        images = (image.start_point, image.end_point, image.point_at(0.5))
        for sample in samples:
            rx, ry = _reflect(
                sample.x, sample.y, 1.0, 2.0, math.cos(ang), math.sin(ang),
            )
            assert any(
                abs(point.x - rx) <= 1e-9 and abs(point.y - ry) <= 1e-9
                for point in images
            )

    def test_an_ellipse_mirrors_to_60_degrees_across_a_45_degree_axis(self):
        sk = _sketch()
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(1.0 * meter, 1.0 * meter, name='B')
        axis = sk.line(a, b, name='axis')
        center = sk.point(2.0 * meter, 0.0 * meter, name='C')
        ellipse = sk.ellipse(
            center, 0.4 * meter, 0.2 * meter, 30.0, name='E',
        )
        image = mirror_entities(sk, [ellipse], axis)[0]
        assert isinstance(image, SketchEllipse)
        assert image.center.x == pytest.approx(0.0, abs=1e-9)
        assert image.center.y == pytest.approx(2.0, abs=1e-9)
        assert math.degrees(image.angle_rad) == pytest.approx(60.0, abs=1e-6)
        assert image.semi_major == pytest.approx(ellipse.semi_major)
        assert image.semi_minor == pytest.approx(ellipse.semi_minor)

    def test_an_ellipse_patterns_in_a_line_and_around_a_point(self):
        sk = _sketch()
        center = sk.point(1.0 * meter, 0.0 * meter, name='C')
        ellipse = sk.ellipse(
            center, 0.4 * meter, 0.2 * meter, 30.0, name='E',
        )
        copied = linear_pattern_entities(
            sk, [ellipse], (1.0, 0.0), count=2, spacing=10.0 * meter,
        )[0]
        assert isinstance(copied, SketchEllipse)
        assert copied.center.x == pytest.approx(11.0)
        assert copied.center.y == pytest.approx(0.0)
        assert math.degrees(copied.angle_rad) == pytest.approx(30.0, abs=1e-6)

        sk2 = _sketch()
        origin = sk2.point(0.0 * meter, 0.0 * meter, name='O')
        center = sk2.point(1.0 * meter, 0.0 * meter, name='C')
        ellipse = sk2.ellipse(
            center, 0.4 * meter, 0.2 * meter, 10.0, name='E',
        )
        created = circular_pattern_entities(
            sk2, [ellipse], origin, count=4, total_angle=360 * degree,
        )
        angles = sorted(
            math.degrees(copy.angle_rad) % 360.0 for copy in created
        )
        assert angles == pytest.approx([100.0, 190.0, 280.0], abs=1e-6)
        assert created[0].center.x == pytest.approx(0.0, abs=1e-9)
        assert created[0].center.y == pytest.approx(1.0, abs=1e-9)


class TestOnAxisBoundaryAndReporting:

    def test_one_nanometre_is_on_the_axis_and_just_past_it_is_not(self):
        import warnings

        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        on = sk.point(1e-9 * meter, 0.4 * meter, name='on')
        off = sk.point(1.0000001e-9 * meter, 0.6 * meter, name='off')
        with warnings.catch_warnings():
            warnings.simplefilter('error', SketchTransformWarning)
            assert mirror_entities(sk, [on], axis) == []
        with pytest.warns(SketchTransformWarning, match='1 nm'):
            created = mirror_entities(sk, [off], axis)
        assert len(created) == 1
        assert created[0] is not off

    def test_a_point_just_over_1_nm_names_the_gap(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        point = sk.point(2e-9 * meter, 0.5 * meter, name='near')
        with pytest.warns(SketchTransformWarning, match='near') as recorded:
            created = mirror_entities(sk, [point], axis)
        assert len(created) == 1
        text = str(recorded[0].message)
        assert '2.000000e-09' in text
        assert '4.000000e-09' in text

    def test_a_full_turn_arc_centred_on_the_axis_is_not_copied(self):
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        center = sk.point(0.0 * meter, 0.5 * meter, name='C')
        arc = sk.arc(
            center, 0.2 * meter,
            start_angle=20.0 * degree, sweep_angle=360.0 * degree,
            name='full',
        )
        before = sk.n_entities
        assert mirror_entities(sk, [arc], axis) == []
        assert sk.n_entities == before


class TestNamesFiniteAndNumpyCount:

    def test_a_user_named_p3_is_skipped(self):
        """Main's auto-name skips a taken P3; the shipped UI depends on that."""
        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        taken = sk.point(9.0 * meter, 9.0 * meter, name='P3')
        points = [
            sk.point((index + 1) * meter, 0.2 * meter, name=f'S{index}')
            for index in range(4)
        ]
        created = mirror_entities(sk, points, axis)
        assert len(created) == 4
        assert taken is sk._points['P3']
        assert {p.name for p in created} == {'P0', 'P1', 'P2', 'P4'}

    def test_linear_pattern_skips_a_user_named_p3(self):
        sk = _sketch()
        taken = sk.point(9.0 * meter, 9.0 * meter, name='P3')
        points = [
            sk.point((index + 1) * meter, 0.2 * meter, name=f'S{index}')
            for index in range(4)
        ]
        created = linear_pattern_entities(
            sk, points, (1.0, 0.0), count=2, spacing=10.0 * meter,
        )
        assert len(created) == 4
        assert taken is sk._points['P3']
        assert taken.x == 9.0
        assert taken.y == 9.0
        assert {p.name for p in created} == {'P0', 'P1', 'P2', 'P4'}

    def test_circular_pattern_skips_a_user_named_l1(self):
        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        taken_a = sk.point(8.0 * meter, 8.0 * meter, name='TA')
        taken_b = sk.point(9.0 * meter, 8.0 * meter, name='TB')
        taken = sk.line(taken_a, taken_b, name='L1')
        start = sk.point(1.0 * meter, 0.0 * meter, name='S')
        end = sk.point(2.0 * meter, 0.0 * meter, name='E')
        seed = sk.line(start, end, name='seed')
        created = circular_pattern_entities(
            sk, [seed], origin, count=3, total_angle=90 * degree,
        )
        assert len(created) == 2
        assert taken is sk._lines['L1']
        assert taken.start is taken_a
        assert taken.end is taken_b
        assert {line.name for line in created}.isdisjoint({'L1', 'seed'})
        assert 'L0' in sk._lines
        assert 'L2' in sk._lines

    def test_a_pattern_refusal_still_leaves_the_sketch_unchanged(self):
        from kenforma.sketch._base import Point2D

        def _assert_refused(code, sketch, call):
            sources = list(sketch.entities)
            before = tuple(_record(entity) for entity in sources)
            n_before = (sketch.n_entities, sketch.n_constraints)
            with pytest.raises(SketchTransformError) as exc:
                call()
            assert exc.value.code == code
            assert tuple(_record(entity) for entity in sources) == before
            assert (sketch.n_entities, sketch.n_constraints) == n_before

        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        _assert_refused(
            'coincident_copy', sk,
            lambda: linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=4, spacing=0.0 * meter,
            ),
        )

        sk = _sketch()
        origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
        _assert_refused(
            'coincident_copy', sk,
            lambda: circular_pattern_entities(
                sk, [origin], origin, count=4, total_angle=360 * degree,
            ),
        )

        sk = _sketch()
        authored = sk.point(2.0 * meter, 2.0 * meter, name='S')
        target = sk.point(2.0 * meter, 0.0 * meter, name='T')
        sk.constrain(sk.fixed_point(target), sk.coincident(authored, target))
        _assert_refused(
            'unsolved_sketch', sk,
            lambda: linear_pattern_entities(
                sk, [authored], (1.0, 0.0), count=2, spacing=1.0 * meter,
            ),
        )

        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        _assert_refused(
            'non_finite', sk,
            lambda: linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=2,
                spacing=float('nan') * meter,
            ),
        )

        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        _assert_refused(
            'non_finite', sk,
            lambda: circular_pattern_entities(
                sk, [circle], Point2D(float('inf'), 0.0), count=4,
                total_angle=360 * degree,
            ),
        )

        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        _assert_refused(
            'count', sk,
            lambda: linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=0, spacing=10.0 * meter,
            ),
        )

        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        _assert_refused(
            'count', sk,
            lambda: circular_pattern_entities(
                sk, [circle], center, count=True, total_angle=360 * degree,
            ),
        )

    def test_transform_names_are_reexported_from_kenforma_sketch(self):
        from kenforma import sketch as sketch_pkg
        from kenforma.sketch import (
            SketchTransformError as exported_error,
            circular_pattern_entities as exported_circular,
            linear_pattern_entities as exported_linear,
            mirror_entities as exported_mirror,
        )

        assert exported_error is SketchTransformError
        assert exported_mirror is mirror_entities
        assert exported_linear is linear_pattern_entities
        assert exported_circular is circular_pattern_entities
        for name in (
            'SketchTransformError',
            'mirror_entities',
            'linear_pattern_entities',
            'circular_pattern_entities',
        ):
            assert name in sketch_pkg.__all__

    def test_nan_and_inf_are_refused(self):
        from kenforma.sketch._base import Point2D

        sk = _sketch()
        axis, _a, _b = _vertical_axis(sk)
        bad = sk.point(float('nan') * meter, 0.0 * meter, name='bad')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            mirror_entities(sk, [bad], axis)
        assert exc.value.code == 'non_finite'
        assert sk.n_entities == before

        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=2,
                spacing=float('nan') * meter,
            )
        assert exc.value.code == 'non_finite'
        assert sk.n_entities == before
        with pytest.raises(SketchTransformError) as exc:
            circular_pattern_entities(
                sk, [circle], Point2D(float('inf'), 0.0), count=4,
                total_angle=360 * degree,
            )
        assert exc.value.code == 'non_finite'
        assert sk.n_entities == before

    def test_a_numpy_integer_count_is_accepted_and_a_bool_is_not(self):
        import numpy as np

        sk = _sketch()
        center = sk.point(0.0 * meter, 0.0 * meter, name='C')
        circle = sk.circle(center, 1.0 * meter, name='seed')
        created = linear_pattern_entities(
            sk, [circle], (1.0, 0.0), count=np.int64(3), spacing=10.0 * meter,
        )
        assert len(created) == 2
        before = sk.n_entities
        with pytest.raises(SketchTransformError) as exc:
            linear_pattern_entities(
                sk, [circle], (1.0, 0.0), count=True, spacing=10.0 * meter,
            )
        assert exc.value.code == 'count'
        assert sk.n_entities == before
