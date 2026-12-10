"""
tests/test_sketch_offset.py
===========================
Kernel sketch offset: lines, arcs, circles, and chains.

Geometry is in metres, same as the trim tests, so a circle of radius
10 offset by +2 has radius 12 with no unit conversion in the way.
"""

import math

import pytest

from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine
from kenforma.sketch.offset import OffsetError, offset_entities
from kenforma.units import UnitSystem, degree, meter, mm, radian


def _sketch():
    return Sketch(name='offset')


def _at(sk, x, y, name=None):
    return sk.point(x * meter, y * meter, name=name)


def _rectangle(sk, width, height):
    """CCW rectangle from the origin. Returns the four lines and corners."""
    a = _at(sk, 0, 0, name='A')
    b = _at(sk, width, 0, name='B')
    c = _at(sk, width, height, name='C')
    d = _at(sk, 0, height, name='D')
    edges = [
        sk.line(a, b, name='AB'),
        sk.line(b, c, name='BC'),
        sk.line(c, d, name='CD'),
        sk.line(d, a, name='DA'),
    ]
    return edges, (a, b, c, d)


def _slot(sk, length, radius):
    """CCW stadium: two lines and two semicircles of ``radius``."""
    left = _at(sk, 0, 0, name='SL')
    right = _at(sk, length, 0, name='SR')
    bottom = sk.line(
        _at(sk, 0, -radius), _at(sk, length, -radius), name='bottom',
    )
    cap_right = sk.arc(
        right, radius * meter, -90 * degree, 180 * degree, name='cap_r',
    )
    top = sk.line(
        _at(sk, length, radius), _at(sk, 0, radius), name='top',
    )
    cap_left = sk.arc(
        left, radius * meter, 90 * degree, 180 * degree, name='cap_l',
    )
    return [bottom, cap_right, top, cap_left]


def _closed(entities, tol=1e-9):
    """True when each curve's end meets the next curve's start."""
    if len(entities) < 2:
        return False
    for index, entity in enumerate(entities):
        nxt = entities[(index + 1) % len(entities)]
        end = _end_xy(entity)
        start = _start_xy(nxt)
        if math.hypot(end[0] - start[0], end[1] - start[1]) > tol:
            return False
    return True


def _start_xy(entity):
    if isinstance(entity, SketchLine):
        return (entity.start.x, entity.start.y)
    return (entity.start_point.x, entity.start_point.y)


def _end_xy(entity):
    if isinstance(entity, SketchLine):
        return (entity.end.x, entity.end.y)
    return (entity.end_point.x, entity.end_point.y)


def _enclosed_area(entities):
    """Absolute area of a closed chain, exact for lines and circular arcs."""
    twice = 0.0
    for entity in entities:
        if isinstance(entity, SketchLine):
            x0, y0 = entity.start.x, entity.start.y
            x1, y1 = entity.end.x, entity.end.y
            twice += x0 * y1 - y0 * x1
            continue
        # ∫ (x dy − y dx) along the arc. See the offset module for the
        # same split: lines use the shoelace term, arcs the sector term.
        cx, cy = entity.center.x, entity.center.y
        radius = entity.radius
        a0 = entity.start_angle
        a1 = entity.end_angle
        sweep = entity.sweep_angle
        twice += (
            cx * radius * (math.sin(a1) - math.sin(a0))
            - cy * radius * (math.cos(a1) - math.cos(a0))
            + radius * radius * sweep
        )
    return abs(twice) / 2.0


class TestCircle:
    """A circle keeps its centre. Positive distance grows the radius."""

    def test_offset_plus_two_grows_radius_and_keeps_centre(self):
        sk = _sketch()
        center = _at(sk, 1, 2, name='O')
        circle = sk.circle(center, 10 * meter, name='C')

        made = offset_entities(sk, [circle], 2 * meter)

        assert len(made) == 1
        assert isinstance(made[0], SketchCircle)
        assert made[0].center is center
        assert made[0].radius == pytest.approx(12.0, abs=1e-12)
        assert circle.radius == pytest.approx(10.0, abs=1e-12)
        assert circle in sk.entities

    def test_inward_by_radius_or_more_collapses(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        before = len(sk.entities)

        for distance in (10 * meter, 12 * meter):
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, [circle], -distance)
            assert caught.value.code == 'collapse'
        assert len(sk.entities) == before


class TestRectangle:
    """40 by 20, closed, offset by 2.

    Outward, the profile is a rounded rectangle whose bounding box is
    44 by 24. The four straight edges keep the source lengths 40 and
    20; each corner is an arc of radius 2 centred on the original
    corner, and those arcs make up the extra 4. The enclosed area is
    ``44*24 - (4 - pi)*4``.

    Inward, the corners are concave, so the offset is trimmed to a
    sharp 36 by 16 rectangle. Inward by 10 eats the 20 side.
    """

    def test_outward_by_two_rounds_the_corners(self):
        sk = _sketch()
        edges, corners = _rectangle(sk, 40, 20)

        made = offset_entities(sk, edges, 2 * meter)

        lines = [entity for entity in made if isinstance(entity, SketchLine)]
        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        assert len(lines) == 4
        assert len(arcs) == 4
        assert _closed(made)

        lengths = sorted(line.length for line in lines)
        assert lengths[0] == pytest.approx(20.0, abs=1e-9)
        assert lengths[1] == pytest.approx(20.0, abs=1e-9)
        assert lengths[2] == pytest.approx(40.0, abs=1e-9)
        assert lengths[3] == pytest.approx(40.0, abs=1e-9)

        samples = []
        for entity in made:
            if isinstance(entity, SketchLine):
                samples.append(_start_xy(entity))
                samples.append(_end_xy(entity))
            else:
                samples.append((entity.start_point.x, entity.start_point.y))
                samples.append((entity.point_at(0.5).x, entity.point_at(0.5).y))
                samples.append((entity.end_point.x, entity.end_point.y))
        xs = [point[0] for point in samples]
        ys = [point[1] for point in samples]
        assert max(xs) - min(xs) == pytest.approx(44.0, abs=1e-9)
        assert max(ys) - min(ys) == pytest.approx(24.0, abs=1e-9)

        corner_xy = {(point.x, point.y) for point in corners}
        for arc in arcs:
            assert arc.radius == pytest.approx(2.0, abs=1e-12)
            assert abs(arc.sweep_angle) == pytest.approx(math.pi / 2, abs=1e-9)
            assert (arc.center.x, arc.center.y) in _approx_set(corner_xy)
            assert arc.center in corners

        expected = 44.0 * 24.0 - (4.0 - math.pi) * 4.0
        assert _enclosed_area(made) == pytest.approx(expected, abs=1e-9)

    def test_side_outward_matches_a_positive_distance(self):
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)
        made = offset_entities(sk, edges, 2 * meter, side='outward')
        expected = 44.0 * 24.0 - (4.0 - math.pi) * 4.0
        assert _enclosed_area(made) == pytest.approx(expected, abs=1e-9)
        assert sum(isinstance(entity, SketchArc) for entity in made) == 4

    def test_inward_by_two_is_a_sharp_36_by_16(self):
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)

        made = offset_entities(sk, edges, 2 * meter, side='inward')

        assert len(made) == 4
        assert all(isinstance(entity, SketchLine) for entity in made)
        assert not any(isinstance(entity, SketchArc) for entity in made)
        assert _closed(made)
        lengths = sorted(line.length for line in made)
        assert lengths[0] == pytest.approx(16.0, abs=1e-9)
        assert lengths[1] == pytest.approx(16.0, abs=1e-9)
        assert lengths[2] == pytest.approx(36.0, abs=1e-9)
        assert lengths[3] == pytest.approx(36.0, abs=1e-9)
        assert _enclosed_area(made) == pytest.approx(36.0 * 16.0, abs=1e-9)

    def test_negative_distance_is_inward(self):
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)
        made = offset_entities(sk, edges, -2 * meter)
        lengths = sorted(line.length for line in made)
        assert lengths == pytest.approx([16.0, 16.0, 36.0, 36.0], abs=1e-9)

    def test_inward_by_ten_or_more_collapses(self):
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)
        before = [id(entity) for entity in sk.entities]

        for distance in (10 * meter, 11 * meter, 25 * meter):
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, edges, distance, side='inward')
            assert caught.value.code == 'collapse'

        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, edges, -10 * meter)
        assert caught.value.code == 'collapse'
        assert [id(entity) for entity in sk.entities] == before


class TestOpenChain:
    """An open chain has no outward side until the caller names one."""

    def test_missing_side_is_open_chain_side(self):
        sk = _sketch()
        corner = _at(sk, 10, 0)
        leg_a = sk.line(_at(sk, 0, 0), corner)
        leg_b = sk.line(corner, _at(sk, 10, 6))

        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [leg_a, leg_b], 1 * meter)
        assert caught.value.code == 'open_chain_side'

        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [leg_a, leg_b], 1 * meter, side='outward')
        assert caught.value.code == 'open_chain_side'

    def test_l_chain_offsets_to_the_requested_side(self):
        sk = _sketch()
        corner = _at(sk, 10, 0, name='K')
        leg_a = sk.line(_at(sk, 0, 0), corner, name='LA')
        leg_b = sk.line(corner, _at(sk, 10, 6), name='LB')

        right = offset_entities(sk, [leg_a, leg_b], 1 * meter, side='right')
        arcs = [entity for entity in right if isinstance(entity, SketchArc)]
        lines = [entity for entity in right if isinstance(entity, SketchLine)]
        assert len(arcs) == 1
        assert len(lines) == 2
        assert arcs[0].center is corner
        assert arcs[0].radius == pytest.approx(1.0, abs=1e-12)
        assert _closed(right) is False
        # Right of +X then +Y is below the first leg and to the right
        # of the second. The free ends move, and the arc joins them.
        starts = [_start_xy(entity) for entity in lines]
        ends = [_end_xy(entity) for entity in lines]
        assert _near(starts[0], (0.0, -1.0))
        assert _near(ends[1], (11.0, 6.0))
        assert math.hypot(
            _end_xy(lines[0])[0] - _start_xy(arcs[0])[0],
            _end_xy(lines[0])[1] - _start_xy(arcs[0])[1],
        ) <= 1e-9

        left = offset_entities(sk, [leg_a, leg_b], 1 * meter, side='left')
        assert all(isinstance(entity, SketchLine) for entity in left)
        assert len(left) == 2
        # The inside of the L is trimmed: the legs meet at (9, 1).
        assert _near(_end_xy(left[0]), (9.0, 1.0))
        assert _near(_start_xy(left[1]), (9.0, 1.0))
        assert _near(_start_xy(left[0]), (0.0, 1.0))
        assert _near(_end_xy(left[1]), (9.0, 6.0))


class TestSlot:
    """Two lines and two arcs. Outward grows both caps by the distance."""

    def test_outward_slot_grows_the_radius(self):
        sk = _sketch()
        radius = 5.0
        entities = _slot(sk, length=20.0, radius=radius)
        caps = [entity for entity in entities if isinstance(entity, SketchArc)]

        made = offset_entities(sk, entities, 2 * meter)

        new_caps = [entity for entity in made if isinstance(entity, SketchArc)]
        new_lines = [entity for entity in made if isinstance(entity, SketchLine)]
        assert len(new_caps) == 2
        assert len(new_lines) == 2
        assert _closed(made)
        for source, offset in zip(caps, new_caps):
            assert offset.center is source.center
            assert offset.radius == pytest.approx(radius + 2.0, abs=1e-9)
        assert all(
            line.length == pytest.approx(20.0, abs=1e-9) for line in new_lines
        )
        # The caps sat 2*r apart. Outward, they are 2*(r+2) apart.
        ys = sorted({round(line.start.y, 9) for line in new_lines})
        assert ys[1] - ys[0] == pytest.approx(2.0 * (radius + 2.0), abs=1e-9)


class TestSignConvention:
    """One rule for circles and for chains.

    A positive distance moves toward the named side. A negative
    distance moves toward the opposite side. With ``side`` omitted,
    positive is outward and negative is inward. On a circle, left is
    inward and right is outward.
    """

    def test_circle_and_square_share_the_sign(self):
        cases = (
            (None, 2.0, 12.0, 24.0),
            (None, -2.0, 8.0, 16.0),
            ('outward', 2.0, 12.0, 24.0),
            ('outward', -2.0, 8.0, 16.0),
            ('inward', 2.0, 8.0, 16.0),
            ('inward', -2.0, 12.0, 24.0),
            ('left', 2.0, 8.0, 16.0),
            ('left', -2.0, 12.0, 24.0),
            ('right', 2.0, 12.0, 24.0),
            ('right', -2.0, 8.0, 16.0),
        )
        for side, distance, radius, width in cases:
            kwargs = {} if side is None else {'side': side}
            sk = _sketch()
            circle = sk.circle(_at(sk, 0, 0), 10 * meter)
            made = offset_entities(sk, [circle], distance * meter, **kwargs)
            assert made[0].radius == pytest.approx(radius, abs=1e-12), side

            sk = _sketch()
            edges, _corners = _rectangle(sk, 20, 20)
            made = offset_entities(sk, edges, distance * meter, **kwargs)
            span = _span(made)
            assert span[0] == pytest.approx(width, abs=1e-9), side
            assert span[1] == pytest.approx(width, abs=1e-9), side


class TestBlockedRegressions:
    """The two blockers, plus the inputs that must not write geometry."""

    def _short_arc_loop(self, sk):
        """Line, CCW arc r=3 sweep +20°, line, closing line.

        Each end of the arc kinks 30° toward the interior, so an
        inward offset trims the arc from both ends.
        """
        radius = 3.0
        line_dir = (math.cos(math.radians(60)), math.sin(math.radians(60)))
        arc_start = (radius, 0.0)
        origin = (
            arc_start[0] - 10.0 * line_dir[0],
            arc_start[1] - 10.0 * line_dir[1],
        )
        end_angle = math.radians(20)
        arc_end = (radius * math.cos(end_angle), radius * math.sin(end_angle))
        tangent = (-math.sin(end_angle), math.cos(end_angle))
        tangent_angle = math.atan2(tangent[1], tangent[0])
        out_dir = (
            math.cos(tangent_angle + math.radians(30)),
            math.sin(tangent_angle + math.radians(30)),
        )
        far = (
            arc_end[0] + 10.0 * out_dir[0],
            arc_end[1] + 10.0 * out_dir[1],
        )
        center = _at(sk, 0, 0)
        start = _at(sk, *origin)
        return [
            sk.line(start, _at(sk, *arc_start)),
            sk.arc(center, radius * meter, 0 * degree, 20 * degree),
            sk.line(_at(sk, *arc_end), _at(sk, *far)),
            sk.line(_at(sk, *far), start),
        ]

    def test_short_arc_consumed_from_both_ends_is_collapse(self):
        # Catches: the arc collapse check in _finalize removed.
        # At 1.5 the trimmed sweep used to come back at about -5.88°
        # and the loop was a bow-tie. 2 already collapsed; it must
        # still collapse.
        for distance in (1.5, 2.0):
            sk = _sketch()
            entities = self._short_arc_loop(sk)
            before = _ids(sk)
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, entities, distance * meter, side='inward')
            assert caught.value.code == 'collapse'
            assert 'inward' in str(caught.value)
            assert _ids(sk) == before

        sk = _sketch()
        made = offset_entities(
            sk, self._short_arc_loop(sk), 0.5 * meter, side='inward',
        )
        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        assert len(arcs) == 1
        assert arcs[0].sweep_angle > 0.0
        assert arcs[0].radius == pytest.approx(2.5, abs=1e-9)

    def _kernel_corner_arc_loop(self, sk):
        """Closed loop. The top-right corner is a CCW arc, r=3.

        The arc starts at 35° and sweeps +20°. Each end kinks 35°:
        a vertical line arrives from below, a horizontal line leaves
        to the left.
        """
        radius = 3.0
        center_xy = (20.0, 10.0)
        start = math.radians(35.0)
        sweep = math.radians(20.0)
        start_xy = (
            center_xy[0] + radius * math.cos(start),
            center_xy[1] + radius * math.sin(start),
        )
        end_xy = (
            center_xy[0] + radius * math.cos(start + sweep),
            center_xy[1] + radius * math.sin(start + sweep),
        )
        below = (start_xy[0], start_xy[1] - 15.0)
        left = (end_xy[0] - 15.0, end_xy[1])
        far = (left[0], below[1])
        return [
            sk.line(_at(sk, *below), _at(sk, *start_xy)),
            sk.arc(
                _at(sk, *center_xy), radius * meter,
                35 * degree, 20 * degree,
            ),
            sk.line(_at(sk, *end_xy), _at(sk, *left)),
            sk.line(_at(sk, *left), _at(sk, *far)),
            sk.line(_at(sk, *far), _at(sk, *below)),
        ]

    def test_kernel_reversed_corner_arc_is_collapse(self):
        # Kernel's own loop. Inward 0.5 keeps sweep 13.069°. Inward
        # 1.0 keeps 3.560°. Inward 1.5 used to return −10.669°; it
        # raises collapse, and inward 2.0 does too.
        expected = ((0.5, 13.069), (1.0, 3.560))
        for distance, sweep_deg in expected:
            sk = _sketch()
            made = offset_entities(
                sk, self._kernel_corner_arc_loop(sk),
                distance * meter, side='inward',
            )
            arcs = [entity for entity in made if isinstance(entity, SketchArc)]
            assert len(arcs) == 1
            assert math.degrees(arcs[0].sweep_angle) == pytest.approx(
                sweep_deg, abs=0.001,
            )
            assert arcs[0].sweep_angle > 0.0

        for distance in (1.5, 2.0):
            sk = _sketch()
            entities = self._kernel_corner_arc_loop(sk)
            before = _counts(sk)
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, entities, distance * meter, side='inward')
            assert caught.value.code == 'collapse'
            assert _counts(sk) == before

    def test_nan_and_inf_millimetres_write_nothing(self):
        # Kernel's reproduction: nan*mm and inf*mm, on a circle and
        # on a square.
        distances = (
            float('nan') * mm,
            float('inf') * mm,
            float('-inf') * mm,
        )

        def circle(sk):
            return [sk.circle(sk.point(0 * mm, 0 * mm), 10 * mm)]

        def square(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(20 * mm, 0 * mm)
            c = sk.point(20 * mm, 20 * mm)
            d = sk.point(0 * mm, 20 * mm)
            return [
                sk.line(a, b), sk.line(b, c),
                sk.line(c, d), sk.line(d, a),
            ]

        for build in (circle, square):
            for distance in distances:
                sk = _sketch()
                entities = build(sk)
                before = _counts(sk)
                with pytest.raises(OffsetError) as caught:
                    offset_entities(sk, entities, distance)
                assert caught.value.code == 'non_finite'
                assert _counts(sk) == before

    def test_non_finite_distance_writes_nothing(self):
        distances = (float('nan'), float('inf'), float('-inf'))

        def circle(sk):
            return [sk.circle(_at(sk, 0, 0), 10 * meter)], {}

        def square(sk):
            edges, _corners = _rectangle(sk, 20, 20)
            return edges, {}

        def chain(sk):
            corner = _at(sk, 10, 0)
            legs = [sk.line(_at(sk, 0, 0), corner), sk.line(corner, _at(sk, 10, 6))]
            return legs, {'side': 'left'}

        for build in (circle, square, chain):
            for distance in distances:
                sk = _sketch()
                entities, kwargs = build(sk)
                before = _ids(sk)
                with pytest.raises(OffsetError) as caught:
                    offset_entities(sk, entities, distance * meter, **kwargs)
                assert caught.value.code == 'non_finite'
                assert _ids(sk) == before

    def test_zero_distance_is_refused(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [circle], 0 * meter)
        assert caught.value.code == 'zero_distance'
        assert _ids(sk) == before
        assert circle.radius == pytest.approx(10.0, abs=1e-12)

        sk = _sketch()
        edges, _corners = _rectangle(sk, 20, 20)
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, edges, 0 * meter, side='inward')
        assert caught.value.code == 'zero_distance'
        assert _ids(sk) == before


class TestTrimGeometry:
    """Concave trims, fillets, and the root the join is allowed to keep.

    These are the assertions that fail if ``_closest`` picks the far
    root, if ``_circle_line`` keeps only its first root, or if
    ``_circle_circle`` returns no roots.
    """

    def test_line_arc_trim_uses_the_near_root(self):
        # Arc at the origin, r=5, 0° to 40°. The incoming line meets
        # it at 60° to the tangent. Left by 1.5 is concave, and the
        # offset line cuts the offset circle twice. The near root is
        # the second hit ``_circle_line`` returns.
        sk = _sketch()
        start = (5.0, 0.0)
        incoming = math.pi / 2.0 - math.radians(60)
        direction = (math.cos(incoming), math.sin(incoming))
        origin = (start[0] - 8.0 * direction[0], start[1] - 8.0 * direction[1])
        line = sk.line(_at(sk, *origin), _at(sk, *start))
        arc = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * degree, 40 * degree)

        made = offset_entities(sk, [line, arc], 1.5 * meter, side='left')

        lines = [entity for entity in made if isinstance(entity, SketchLine)]
        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        assert len(lines) == 1 and len(arcs) == 1
        assert _near(_end_xy(lines[0]), (3.404737509655562, 0.8110255793404035))
        assert _near(_start_xy(arcs[0]), (3.404737509655562, 0.8110255793404035))
        # The far root sits near (-2.41, -2.54). Keeping it would
        # still be 1.5 from both curves, so the point itself is the
        # assertion that the near root won.
        assert not _near(_end_xy(lines[0]), (-2.405, -2.543), tol=0.1)
        assert arcs[0].radius == pytest.approx(3.5, abs=1e-12)
        _assert_offset_distance(lines[0], line, 1.5)
        _assert_offset_distance(arcs[0], arc, 1.5)

    def test_arc_arc_concave_trim_meets_at_the_near_root(self):
        sk = _sketch()
        # End tangent of the first arc is 150°. A +60° turn puts the
        # second arc's start angle at 120°. Left is the concave side.
        joint = (
            5.0 * math.cos(math.radians(60)),
            5.0 * math.sin(math.radians(60)),
        )
        radius_b = 4.0
        start_b = math.radians(120)
        center_b = (
            joint[0] - radius_b * math.cos(start_b),
            joint[1] - radius_b * math.sin(start_b),
        )
        arc_a = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * degree, 60 * degree)
        arc_b = sk.arc(
            _at(sk, *center_b), radius_b * meter, 120 * degree, 50 * degree,
        )

        made = offset_entities(sk, [arc_a, arc_b], 1 * meter, side='left')

        assert len(made) == 2
        assert all(isinstance(entity, SketchArc) for entity in made)
        assert _near(
            _end_xy(made[0]), (2.512049963525734, 3.112813033375175),
        )
        assert made[0].radius == pytest.approx(4.0, abs=1e-12)
        assert made[1].radius == pytest.approx(3.0, abs=1e-12)
        _assert_offset_distance(made[0], arc_a, 1.0)
        _assert_offset_distance(made[1], arc_b, 1.0)

    def test_arc_arc_fillet_follows_the_turn(self):
        # Catches: fillet sweep forced CCW. This turn is clockwise,
        # so the corner arc is clockwise too.
        sk = _sketch()
        joint = (
            5.0 * math.cos(math.radians(60)),
            5.0 * math.sin(math.radians(60)),
        )
        radius_b = 4.0
        start_b = math.radians(10)
        center_b = (
            joint[0] - radius_b * math.cos(start_b),
            joint[1] - radius_b * math.sin(start_b),
        )
        sk.arc(_at(sk, 0, 0), 5 * meter, 0 * degree, 60 * degree)
        sk.arc(_at(sk, *center_b), radius_b * meter, 10 * degree, 40 * degree)
        entities = list(sk._arcs.values())

        made = offset_entities(sk, entities, 1 * meter, side='left')

        fillets = [
            entity for entity in made
            if isinstance(entity, SketchArc)
            and entity.radius == pytest.approx(1.0, abs=1e-9)
        ]
        assert len(fillets) == 1
        assert fillets[0].sweep_angle == pytest.approx(math.radians(-50), abs=1e-9)
        assert fillets[0].sweep_angle < 0.0
        assert _near((fillets[0].center.x, fillets[0].center.y), joint)

    def test_cw_rectangle_fillet_follows_the_winding(self):
        sk = _sketch()
        a = _at(sk, 0, 0)
        b = _at(sk, 40, 0)
        c = _at(sk, 40, 20)
        d = _at(sk, 0, 20)
        edges = [sk.line(a, d), sk.line(d, c), sk.line(c, b), sk.line(b, a)]

        made = offset_entities(sk, edges, 2 * meter, side='outward')

        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        assert len(arcs) == 4
        for arc in arcs:
            assert arc.sweep_angle == pytest.approx(-math.pi / 2, abs=1e-9)
            assert arc.radius == pytest.approx(2.0, abs=1e-12)
        assert _span(made) == pytest.approx((44.0, 24.0), abs=1e-9)

        # The CCW loop's outward fillets are the other way.
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)
        made = offset_entities(sk, edges, 2 * meter, side='outward')
        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        assert len(arcs) == 4
        assert all(arc.sweep_angle > 0.0 for arc in arcs)


class TestChainOrientation:
    """Winding, order, and which entity the side is measured from."""

    def test_cw_slot_reverses_the_caps(self):
        # Catches: ``reverse`` ignored for arcs in ``_make_seg``.
        # The caps are stored CCW. The chain walks clockwise, so each
        # cap is flipped and a positive distance grows it.
        sk = _sketch()
        left = _at(sk, 0, 0)
        right = _at(sk, 20, 0)
        entities = [
            sk.line(_at(sk, 20, -5), _at(sk, 0, -5)),
            sk.arc(left, 5 * meter, 90 * degree, 180 * degree),
            sk.line(_at(sk, 0, 5), _at(sk, 20, 5)),
            sk.arc(right, 5 * meter, -90 * degree, 180 * degree),
        ]
        expected = ((2.0, 7.0), (-2.0, 3.0), (-4.9, 0.1))
        for distance, radius in expected:
            made = offset_entities(sk, entities, distance * meter)
            arcs = [entity for entity in made if isinstance(entity, SketchArc)]
            assert len(arcs) == 2
            for arc in arcs:
                assert arc.radius == pytest.approx(radius, abs=1e-9)
                assert arc.sweep_angle == pytest.approx(-math.pi, abs=1e-9)

    def test_inward_slot_shrinks_the_caps(self):
        sk = _sketch()
        entities = _slot(sk, length=20.0, radius=5.0)
        made = offset_entities(sk, entities, 2 * meter, side='inward')
        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        lines = [entity for entity in made if isinstance(entity, SketchLine)]
        assert len(arcs) == 2 and len(lines) == 2
        assert _closed(made)
        for source, offset in zip(
            [entity for entity in entities if isinstance(entity, SketchArc)],
            arcs,
        ):
            assert offset.radius == pytest.approx(3.0, abs=1e-9)
            _assert_offset_distance(offset, source, 2.0)
        assert all(line.length == pytest.approx(20.0, abs=1e-9) for line in lines)
        ys = sorted({round(line.start.y, 9) for line in lines})
        assert ys[1] - ys[0] == pytest.approx(6.0, abs=1e-9)

    def test_open_chain_listed_from_the_middle(self):
        # Catches: the open-chain back-walk in ``_orient`` removed.
        # The vertical leg is listed first. Left of its direction is
        # still left of the whole chain, including the leg that sits
        # before it.
        sk = _sketch()
        points = [_at(sk, x, y) for x, y in ((0, 0), (10, 0), (10, 6), (16, 6))]
        leg_h = sk.line(points[0], points[1])
        leg_v = sk.line(points[1], points[2])
        leg_t = sk.line(points[2], points[3])

        made = offset_entities(
            sk, [leg_v, leg_t, leg_h], 1 * meter, side='left',
        )

        lines = [entity for entity in made if isinstance(entity, SketchLine)]
        arcs = [entity for entity in made if isinstance(entity, SketchArc)]
        assert _near(_start_xy(lines[0]), (0.0, 1.0))
        assert _near(_end_xy(lines[0]), (9.0, 1.0))
        assert _near(_end_xy(lines[1]), (9.0, 6.0))
        assert len(arcs) == 1
        assert arcs[0].radius == pytest.approx(1.0, abs=1e-12)
        assert arcs[0].sweep_angle < 0.0
        assert _near((arcs[0].center.x, arcs[0].center.y), (10.0, 6.0))
        assert _near(_start_xy(lines[2]), (10.0, 7.0))
        assert _near(_end_xy(lines[2]), (16.0, 7.0))

    def test_side_follows_a_reversed_first_entity(self):
        sk = _sketch()
        start = _at(sk, 0, 0)
        end = _at(sk, 10, 0)
        up = _at(sk, 0, 6)
        # The first entity points -X. Left of -X is -Y.
        made = offset_entities(
            sk, [sk.line(end, start), sk.line(start, up)], 1 * meter, side='left',
        )
        lines = [entity for entity in made if isinstance(entity, SketchLine)]
        assert _near(_start_xy(lines[0]), (10.0, -1.0))
        assert _near(_end_xy(lines[0]), (0.0, -1.0))
        assert _near(_end_xy(lines[1]), (-1.0, 6.0))

    def test_scrambled_reversed_rectangle_matches_the_ccw_one(self):
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)
        canonical = _enclosed_area(offset_entities(sk, edges, 2 * meter))

        sk = _sketch()
        a = _at(sk, 0, 0)
        b = _at(sk, 40, 0)
        c = _at(sk, 40, 20)
        d = _at(sk, 0, 20)
        scrambled = [
            sk.line(c, b),
            sk.line(a, d),
            sk.line(d, c),
            sk.line(b, a),
        ]
        made = offset_entities(sk, scrambled, 2 * meter)
        assert _closed(made)
        assert _enclosed_area(made) == pytest.approx(canonical, abs=1e-9)

    def test_two_semicircles_offset_outward(self):
        # Catches: the arc term dropped from ``_area2``. Without it
        # the loop has zero area and outward is refused.
        sk = _sketch()
        center = _at(sk, 0, 0)
        right = sk.arc(center, 5 * meter, -90 * degree, 180 * degree)
        left = sk.arc(center, 5 * meter, 90 * degree, 180 * degree)
        made = offset_entities(sk, [right, left], 2 * meter)
        assert len(made) == 2
        for source, offset in zip((right, left), made):
            assert offset.radius == pytest.approx(7.0, abs=1e-9)
            assert offset.center is center
            _assert_offset_distance(offset, source, 2.0)

    def test_zero_area_closed_chain_refuses_outward(self):
        # Catches: the zero-area closed-chain refusal removed.
        sk = _sketch()
        a = _at(sk, 0, 0)
        b = _at(sk, 10, 0)
        edges = [sk.line(a, b), sk.line(b, a)]
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, edges, 1 * meter, side='outward')
        assert caught.value.code == 'open_chain_side'
        assert _ids(sk) == before

    def test_inward_rectangle_reuses_corner_points(self):
        # Catches: the point cache disabled. Each corner is the end
        # of one line and the start of the next, one sketch point.
        sk = _sketch()
        edges, _corners = _rectangle(sk, 40, 20)
        made = offset_entities(sk, edges, 2 * meter, side='inward')
        assert len(made) == 4
        for index, line in enumerate(made):
            nxt = made[(index + 1) % len(made)]
            assert line.end is nxt.start
        # The four corners and one new point per offset corner.
        # The origin datum is not a user-point (len omits it).
        # A disabled cache would add eight.
        assert len(sk._points) == 8


class TestJoinsAndTolerance:
    """Slivers, parallel joints, and the scale of the collapse test."""

    def test_smooth_join_closes_the_gap(self):
        # Catches: a smooth join that keeps the raw ends. The kink is
        # 5e-9 rad, so the unjoined ends sit about 5e-9 apart, which
        # is outside the point cache.
        sk = _sketch()
        turn = 5e-9
        first = sk.line(_at(sk, 0, 0), _at(sk, 10, 0))
        second = sk.line(
            _at(sk, 10, 0),
            _at(sk, 20, 10.0 * math.sin(turn)),
        )
        made = offset_entities(sk, [first, second], 1 * meter, side='left')
        assert len(made) == 2
        assert all(isinstance(entity, SketchLine) for entity in made)
        gap = math.hypot(
            made[0].end.x - made[1].start.x,
            made[0].end.y - made[1].start.y,
        )
        assert gap < 1e-12

    def test_parallel_offset_that_does_not_meet_collapses(self):
        # Catches: the parallel-no-meet raise removed. The turn is
        # inside the angle tolerance, and |d|·|turn| is too long to
        # be folded into a smooth join.
        sk = _sketch()
        turn = 5e-9
        first = sk.line(_at(sk, 0, 0), _at(sk, 10, 0))
        second = sk.line(
            _at(sk, 10, 0),
            _at(sk, 10.0 + 10.0 * math.cos(-turn), 10.0 * math.sin(-turn)),
        )
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [first, second], 1000 * meter, side='left')
        assert caught.value.code == 'collapse'
        assert 'left' in str(caught.value)
        assert 'inward' not in str(caught.value)
        assert _ids(sk) == before

    def test_near_straight_joint_has_no_sliver_fillet(self):
        cases = (
            (1e-7, 2.0),
            (1.01e-8, 100.0),
        )
        for turn, distance in cases:
            sk = _sketch()
            first = sk.line(_at(sk, 0, 0), _at(sk, 10, 0))
            second = sk.line(
                _at(sk, 10, 0),
                _at(sk, 10.0 + 10.0 * math.cos(-turn), 10.0 * math.sin(-turn)),
            )
            made = offset_entities(
                sk, [first, second], distance * meter, side='left',
            )
            assert not any(isinstance(entity, SketchArc) for entity in made)
            assert _closed(made) is False
            gap = math.hypot(
                made[0].end.x - made[1].start.x,
                made[0].end.y - made[1].start.y,
            )
            assert gap < 1e-12

    def test_tiny_circle_offsets_outward(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 5e-10 * meter)
        made = offset_entities(sk, [circle], 1e-10 * meter, side='outward')
        assert made[0].radius == pytest.approx(6e-10, abs=1e-18)

    def test_huge_circle_near_collapse_is_collapse(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 1e9 * meter)
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [circle], -(1e9 - 1e-7) * meter)
        assert caught.value.code == 'collapse'
        assert 'inward' in str(caught.value)
        assert _ids(sk) == before

    def test_small_sweep_on_a_large_arc_is_not_a_length(self):
        # 1e-10 rad is below the old 1e-9 m epsilon, but the arc is
        # 0.1 mm long. Comparing the angle to a length collapses it.
        sk = _sketch()
        arc = sk.arc(
            _at(sk, 0, 0), 1e6 * meter, 0 * radian, 1e-10 * radian,
        )
        made = offset_entities(sk, [arc], 1 * meter, side='right')
        assert made[0].radius == pytest.approx(1e6 + 1.0, abs=1e-6)
        assert made[0].sweep_angle == pytest.approx(1e-10, rel=1e-6)


class TestSelfIntersection:
    """Non-adjacent crossings are refused. A local trim is not enough."""

    def _hourglass(self, sk):
        coords = (
            (0, 0), (20, 0), (20, 9), (10.5, 9.5), (20, 10),
            (20, 20), (0, 20), (0, 10), (9.5, 9.5), (0, 9),
        )
        points = [_at(sk, x, y) for x, y in coords]
        return [
            sk.line(points[index], points[(index + 1) % len(points)])
            for index in range(len(points))
        ]

    def _line_arc(self, sk, kink_deg, sweep_deg, radius):
        start_deg = kink_deg - 90.0
        start = math.radians(start_deg)
        center = (
            10.0 - radius * math.cos(start),
            -radius * math.sin(start),
        )
        return [
            sk.line(_at(sk, 0, 0), _at(sk, 10, 0)),
            sk.arc(
                _at(sk, *center), radius * meter,
                start_deg * degree, sweep_deg * degree,
            ),
        ]

    def test_hourglass_inward_past_the_neck_crosses(self):
        sk = _sketch()
        edges = self._hourglass(sk)
        # The neck is 1 wide. 0.4 from each side still clears it.
        made = offset_entities(sk, edges, 0.4 * meter, side='inward')
        assert _closed(made)

        for distance in (0.6, 2.0):
            sk = _sketch()
            edges = self._hourglass(sk)
            before = _ids(sk)
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, edges, distance * meter, side='inward')
            assert caught.value.code == 'self_intersection'
            assert 'inward' in str(caught.value)
            assert _ids(sk) == before

    def test_folded_open_line_arc_crosses(self):
        sk = _sketch()
        entities = self._line_arc(sk, kink_deg=120, sweep_deg=90, radius=5)
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, entities, 1 * meter, side='left')
        assert caught.value.code == 'self_intersection'
        assert 'left' in str(caught.value)
        assert _ids(sk) == before

        sk = _sketch()
        entities = self._line_arc(sk, kink_deg=179, sweep_deg=90, radius=5)
        before = _ids(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, entities, 1 * meter, side='right')
        assert caught.value.code == 'self_intersection'
        assert 'right' in str(caught.value)
        assert 'inward' not in str(caught.value)
        assert _ids(sk) == before

        # The same 120° kink on the other side is a fillet and does
        # not fold back through itself.
        sk = _sketch()
        entities = self._line_arc(sk, kink_deg=120, sweep_deg=90, radius=5)
        made = offset_entities(sk, entities, 1 * meter, side='right')
        assert len(made) >= 2

    def _closed_poly(self, sk, coords):
        points = [_at(sk, x, y) for x, y in coords]
        return [
            sk.line(points[index], points[(index + 1) % len(points)])
            for index in range(len(points))
        ]

    def test_dumbbell_neck_crosses_on_a_wide_inward_offset(self):
        # Two 10×10 lobes, neck 10 long and 2 wide. Inward 0.5 clears
        # the neck (16 pieces). Inward 1.5 sends the reflex fillets
        # through each other. The neck edges themselves stay long, so
        # only the pairwise check sees it.
        coords = (
            (0, 0), (10, 0), (10, 4), (20, 4), (20, 0), (30, 0),
            (30, 10), (20, 10), (20, 6), (10, 6), (10, 10), (0, 10),
        )
        sk = _sketch()
        made = offset_entities(
            sk, self._closed_poly(sk, coords), 0.5 * meter, side='inward',
        )
        assert len(made) == 16
        assert _closed(made)

        sk = _sketch()
        edges = self._closed_poly(sk, coords)
        before = _counts(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, edges, 1.5 * meter, side='inward')
        assert caught.value.code == 'self_intersection'
        assert 'inward' in str(caught.value)
        assert _counts(sk) == before

    def test_c_mouth_crosses_on_a_wide_outward_offset(self):
        # Mouth 2 wide. Outward 0.5 stays clear. Outward 1.5 crosses.
        coords = (
            (0, 0), (30, 0), (30, 14), (25, 14), (25, 5), (5, 5),
            (5, 25), (25, 25), (25, 16), (30, 16), (30, 30), (0, 30),
        )
        sk = _sketch()
        made = offset_entities(
            sk, self._closed_poly(sk, coords), 0.5 * meter, side='outward',
        )
        assert _closed(made)
        assert len(made) == 20

        sk = _sketch()
        edges = self._closed_poly(sk, coords)
        before = _counts(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, edges, 1.5 * meter, side='outward')
        assert caught.value.code == 'self_intersection'
        assert 'outward' in str(caught.value)
        assert _counts(sk) == before

    def test_u_shape_and_j_hook_still_use_local_collapse(self):
        # Closed U: slot 10 wide, arms 10 wide, base 10 thick.
        # Outward 4 is clear. Outward 5, outward 6, and inward 6
        # eat a span. Open U, left 4 is clear; left 5 and 6 collapse.
        # J-hook (tangent line, CCW semicircle r=5, line): left 2 is
        # LAL with r=3; left 6 collapses.
        closed_u = (
            (0, 0), (30, 0), (30, 20), (20, 20),
            (20, 10), (10, 10), (10, 20), (0, 20),
        )
        sk = _sketch()
        made = offset_entities(
            sk, self._closed_poly(sk, closed_u), 4 * meter, side='outward',
        )
        assert _closed(made)
        assert len(made) == 14

        for side, distance in (
            ('outward', 5), ('outward', 6), ('inward', 6),
        ):
            sk = _sketch()
            edges = self._closed_poly(sk, closed_u)
            before = _counts(sk)
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, edges, distance * meter, side=side)
            assert caught.value.code == 'collapse'
            assert _counts(sk) == before

        open_u = (
            (0, 20), (0, 0), (30, 0), (30, 20),
            (20, 20), (20, 10), (10, 10), (10, 20),
        )
        sk = _sketch()
        points = [_at(sk, x, y) for x, y in open_u]
        edges = [
            sk.line(points[index], points[index + 1])
            for index in range(len(points) - 1)
        ]
        made = offset_entities(sk, edges, 4 * meter, side='left')
        assert len(made) == 9

        for distance in (5, 6):
            sk = _sketch()
            points = [_at(sk, x, y) for x, y in open_u]
            edges = [
                sk.line(points[index], points[index + 1])
                for index in range(len(points) - 1)
            ]
            before = _counts(sk)
            with pytest.raises(OffsetError) as caught:
                offset_entities(sk, edges, distance * meter, side='left')
            assert caught.value.code == 'collapse'
            assert _counts(sk) == before

        def j_hook(sk):
            center = _at(sk, 5, 0)
            return [
                sk.line(_at(sk, 0, 10), _at(sk, 0, 0)),
                sk.arc(center, 5 * meter, 180 * degree, 180 * degree),
                sk.line(_at(sk, 10, 0), _at(sk, 10, 8)),
            ]

        sk = _sketch()
        made = offset_entities(sk, j_hook(sk), 2 * meter, side='left')
        assert [type(entity) for entity in made] == [
            SketchLine, SketchArc, SketchLine,
        ]
        assert made[1].radius == pytest.approx(3.0, abs=1e-9)

        sk = _sketch()
        entities = j_hook(sk)
        before = _counts(sk)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, entities, 6 * meter, side='left')
        assert caught.value.code == 'collapse'
        assert _counts(sk) == before


class TestDuplicatesAndMessages:
    def test_a_repeated_circle_is_offset_once(self):
        sk = _sketch()
        first = sk.circle(_at(sk, 0, 0), 5 * meter, name='A')
        made = offset_entities(sk, [first, first], 1 * meter)
        assert len(made) == 1
        assert made[0].radius == pytest.approx(6.0, abs=1e-12)
        assert made[0].center is first.center
        circles = [
            entity for entity in sk.entities if isinstance(entity, SketchCircle)
        ]
        assert len(circles) == 2

        sk = _sketch()
        first = sk.circle(_at(sk, 0, 0), 5 * meter)
        second = sk.circle(_at(sk, 3, 0), 2 * meter)
        made = offset_entities(sk, [first, second, first], 1 * meter)
        assert [entity.radius for entity in made] == pytest.approx(
            [6.0, 3.0], abs=1e-12,
        )
        assert made[0].center is first.center
        assert made[1].center is second.center

    def test_messages_name_the_side_that_was_requested(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [circle], 12 * meter, side='left')
        assert caught.value.code == 'collapse'
        assert 'left' in str(caught.value)
        assert 'inward' not in str(caught.value)

        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [circle], -12 * meter, side='outward')
        assert 'inward' in str(caught.value)

        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [circle], -12 * meter, side='right')
        assert 'left' in str(caught.value)


class TestRefusals:
    def test_a_point_is_unsupported(self):
        sk = _sketch()
        point = _at(sk, 0, 0)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [point], 1 * meter)
        assert caught.value.code == 'unsupported_entity'

    def test_distance_must_be_a_length(self):
        # A bare float is refused on a metre sketch and on a millimetre
        # sketch. The sign rule applies to a length Quantity: outward
        # 2 mm grows a 10 mm circle to 12 mm.
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        before = _ids(sk)
        with pytest.raises(TypeError):
            offset_entities(sk, [circle], 2.0)
        with pytest.raises(TypeError):
            offset_entities(sk, [circle], -2)
        with pytest.raises(TypeError):
            offset_entities(sk, [circle], 2.0 * radian)
        assert _ids(sk) == before

        sk = Sketch(name='mm', units=UnitSystem('mm', 'degree'))
        circle = sk.circle(sk.point(0 * mm, 0 * mm), 10 * mm)
        before = _ids(sk)
        with pytest.raises(TypeError):
            offset_entities(sk, [circle], 2.0)
        assert _ids(sk) == before
        made = offset_entities(sk, [circle], 2 * mm, side='outward')
        assert made[0].radius == pytest.approx(0.012, abs=1e-12)
        made = offset_entities(sk, [circle], -2 * mm, side='outward')
        assert made[0].radius == pytest.approx(0.008, abs=1e-12)

    def test_a_bad_side_and_a_foreign_entity_are_offset_errors(self):
        assert issubclass(OffsetError, ValueError)
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [circle], 1 * meter, side='north')
        assert caught.value.code == 'bad_side'
        assert isinstance(caught.value, ValueError)

        other = _sketch()
        foreign = other.line(_at(other, 0, 0), _at(other, 1, 0))
        with pytest.raises(OffsetError) as caught:
            offset_entities(sk, [foreign], 1 * meter)
        assert caught.value.code == 'not_in_sketch'
        assert isinstance(caught.value, ValueError)


class TestUnusedNamesAdvanceCounters:
    """B1 / N1 / N3: offset names start at the counter and advance it."""

    def test_explicit_l1_l4_chain_gets_l0_then_l5_l6_l7(self):
        sk = _sketch()
        a = _at(sk, 0, 0, name='A')
        b = _at(sk, 40, 0, name='B')
        c = _at(sk, 40, 20, name='C')
        d = _at(sk, 0, 20, name='D')
        edges = [
            sk.line(a, b, name='L1'),
            sk.line(b, c, name='L2'),
            sk.line(c, d, name='L3'),
            sk.line(d, a, name='L4'),
        ]
        made = offset_entities(sk, edges, 2 * meter, side='outward')
        lines = [entity for entity in made if isinstance(entity, SketchLine)]
        assert [entity.name for entity in lines] == ['L0', 'L5', 'L6', 'L7']

    def test_auto_naming_works_after_an_offset(self):
        from kenforma.sketch._corner import apply_fillet

        sk = _sketch()
        a = sk.point(0 * meter, 0 * meter)
        b = sk.point(40 * meter, 0 * meter)
        c = sk.point(40 * meter, 20 * meter)
        d = sk.point(0 * meter, 20 * meter)
        edges = [
            sk.line(a, b),
            sk.line(b, c),
            sk.line(c, d),
            sk.line(d, a),
        ]
        used = {entity.name for entity in sk.entities}
        offset_entities(sk, edges, 2 * meter, side='outward')
        used_after = {entity.name for entity in sk.entities}
        point = sk.point(50 * meter, 50 * meter)
        line = sk.line(point, a)
        assert point.name == 'P12'
        assert line.name == 'L8'
        assert point.name not in used
        assert point.name not in used_after
        assert line.name not in used
        assert line.name not in used_after
        assert sk.get_entity(point.name) is point
        assert sk.get_entity(line.name) is line
        fillet = apply_fillet(sk, edges[0], edges[1], 1 * meter)
        assert fillet.name == 'A4'
        assert fillet.name not in used
        assert fillet.name not in used_after
        assert sk.get_entity(fillet.name) is fillet


def _ids(sk):
    return [id(entity) for entity in sk.entities]


def _counts(sk):
    """Entity counts. A refusal must leave every store unchanged."""
    return (
        len(sk.entities),
        len(sk._points),
        len(sk._lines),
        len(sk._arcs),
        len(sk._circles),
        len(sk._constructions),
    )


def _span(entities):
    """Axis-aligned size, sampling arc midpoints so a fillet counts."""
    xs, ys = [], []
    for entity in entities:
        if isinstance(entity, SketchLine):
            xs.extend((entity.start.x, entity.end.x))
            ys.extend((entity.start.y, entity.end.y))
            continue
        for t in (0.0, 0.5, 1.0):
            point = entity.point_at(t)
            xs.append(point.x)
            ys.append(point.y)
    return max(xs) - min(xs), max(ys) - min(ys)


def _samples(entity, count=8):
    if isinstance(entity, SketchLine):
        return [
            (
                (1.0 - t) * entity.start.x + t * entity.end.x,
                (1.0 - t) * entity.start.y + t * entity.end.y,
            )
            for t in (i / count for i in range(count + 1))
        ]
    return [
        (entity.point_at(i / count).x, entity.point_at(i / count).y)
        for i in range(count + 1)
    ]


def _dist_to_source(point, entity):
    """Distance from ``point`` to the source curve.

    Lines use the infinite line (a trimmed offset stays parallel).
    Arcs and circles use the radial distance to the parent circle.
    """
    if isinstance(entity, SketchLine):
        ax, ay = entity.start.x, entity.start.y
        bx, by = entity.end.x, entity.end.y
        length = math.hypot(bx - ax, by - ay)
        cross = (point[0] - ax) * (ay - by) + (point[1] - ay) * (bx - ax)
        return abs(cross) / length
    radial = math.hypot(point[0] - entity.center.x, point[1] - entity.center.y)
    return abs(radial - entity.radius)


def _assert_offset_distance(offset, source, distance, tol=1e-9):
    for point in _samples(offset):
        assert _dist_to_source(point, source) == pytest.approx(distance, abs=tol)


def _near(point, expected, tol=1e-9):
    return math.hypot(point[0] - expected[0], point[1] - expected[1]) <= tol


def _approx_set(points, tol=1e-9):
    """Membership test that tolerates a float corner landing on a point."""

    class _Set:
        def __contains__(self, item):
            return any(
                math.hypot(item[0] - point[0], item[1] - point[1]) <= tol
                for point in points
            )

    return _Set()
