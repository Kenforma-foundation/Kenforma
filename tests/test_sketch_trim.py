"""
tests/test_sketch_trim.py
=========================
Kernel trim: ``plan_trim`` and ``Sketch.trim``.

No display. Geometry is in metres so a radius of 10 and a line at
x = 3 meet at cos θ = 0.3 with no unit conversion in the way.
"""

import math

import pytest

from kenforma.color import EntityType
from kenforma.part import Part
from kenforma.polygon_validation import validate_polyline
from kenforma.sketch import (
    ArcPiece, LinePiece, Point2D, Sketch, SketchArc,
    SketchCircle, SketchConstruction, SketchLine, SketchPoint, TrimError,
    TrimPlan, plan_trim,
)
from kenforma.sketch._trim import NO_INTERSECTION_MESSAGE, ONE_CROSSING_MESSAGE
from kenforma.solver import ConstraintSolver
from kenforma.units import UnitSystem, meter, mm, radian


def _sketch():
    return Sketch(name='trim')


def _at(sk, x, y, name=None):
    return sk.point(x * meter, y * meter, name=name)


def _segment(sk, x0, y0, x1, y1):
    return sk.line(_at(sk, x0, y0), _at(sk, x1, y1))


class TestCircleBecomesArc:
    """A circle trimmed on the side the pick names becomes one arc."""

    def test_circle_between_two_lines_becomes_arc_and_profile_closes(self):
        """Right-hand cap of a circle cut by x = ±3 comes off as an arc.

        The lines span the circle (they run past both intersections).
        Each intersection on the right-hand line sits at angle
        ±acos(0.3) from +X, because cos θ = x/r = 3/10. The clicked
        cap is that minor arc, sweep 2·acos(0.3). The kept arc is the
        complement, 2π − 2·acos(0.3).

        asin(0.3) is the complementary angle off +Y. Twice that is
        the short top gap *between* the two lines — the backlog
        acceptance pick, covered by
        ``test_backlog_acceptance_inner_span`` — not this cap.

        The arc plus the chord along x = 3 (the right-hand cutter
        between the two intersections) is a closed polygon.
        ``validate_polyline`` checks that polygon. Whether the sketch
        can be swept is a kind check on whatever cutters remain; a
        circle-only profile is ``test_an_arc_left_by_a_circle_trim_is_a_profile_kind``.
        """
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0, name='O'), 10 * meter, name='C')
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)

        plan = plan_trim(sk, circle, (10 * meter, 0 * meter))
        assert plan.removed is circle
        assert len(plan.pieces) == 1
        assert isinstance(plan.pieces[0], ArcPiece)
        # Planning does not write.
        assert circle in sk.entities
        assert isinstance(circle, SketchCircle)

        created = sk.trim(circle, (10 * meter, 0 * meter))
        assert len(created) == 1
        arc = created[0]
        assert isinstance(arc, SketchArc)
        assert circle not in sk.entities
        assert sk._circles == {}
        assert arc.center is circle.center
        assert arc.radius == pytest.approx(10.0, abs=1e-12)

        expected = 2.0 * math.pi - 2.0 * math.acos(0.3)
        assert arc.sweep_angle == pytest.approx(expected, abs=1e-9)
        assert 0.0 < arc.sweep_angle < 2.0 * math.pi

        # Endpoints lie on the right-hand cutter, so the chord closes.
        y = math.sqrt(10.0 ** 2 - 3.0 ** 2)
        assert arc.start_point.x == pytest.approx(3.0, abs=1e-9)
        assert arc.end_point.x == pytest.approx(3.0, abs=1e-9)
        ends = sorted((arc.start_point.y, arc.end_point.y))
        assert ends[0] == pytest.approx(-y, abs=1e-9)
        assert ends[1] == pytest.approx(y, abs=1e-9)
        # The kept arc is the long way around, through the left side.
        assert arc.point_at(0.5).x < 0.0

        samples = [(float(row[0]), float(row[1])) for row in arc.to_polyline(64)]
        report = validate_polyline(samples, name='trimmed-circle')
        assert report.ok
        assert report.errors == []
        assert not any('self-intersect' in warning for warning in report.warnings)


class TestMiddleSegment:
    """Clicking between two crossings deletes that span only."""

    def test_middle_segment_removal_leaves_two_outer_pieces(self):
        """A line crossed at x = 2 and x = 4 loses the span between them.

        Three spans lay on the line. One — the middle — is gone. The
        two outer pieces remain, with the original endpoints and the
        intersection points exactly.
        """
        sk = _sketch()
        start = _at(sk, 0, 0, name='A')
        end = _at(sk, 6, 0, name='B')
        target = sk.line(start, end, name='L')
        _segment(sk, 2, -1, 2, 1)
        _segment(sk, 4, -1, 4, 1)
        # A constraint on a point the outer piece keeps, and one on
        # the line itself (dropped: the line is split in two).
        fixed = sk.fixed_point(start)
        length = sk.length(target) == 6 * meter
        sk.constrain(fixed, length)
        other = _segment(sk, 0, 5, 6, 5)
        horizontal = sk.horizontal(other)
        sk.constrain(horizontal)

        pick = (3 * meter, 0 * meter)
        plan = plan_trim(sk, target, pick)
        assert isinstance(plan, TrimPlan)
        assert plan.removed is target
        assert [(piece.start, piece.end) for piece in plan.pieces] == [
            ((0.0, 0.0), (2.0, 0.0)),
            ((4.0, 0.0), (6.0, 0.0)),
        ]
        assert plan.pieces[0].start_cutter is None
        assert plan.pieces[1].end_cutter is None
        assert plan.pieces[0].end_cutter is not plan.pieces[1].start_cutter
        assert target in sk.entities

        created = sk.trim(target, pick)
        assert len(created) == 2
        assert all(isinstance(piece, SketchLine) for piece in created)
        assert target not in sk.entities

        left, right = created
        assert left.start is start
        assert left.end.x == 2.0 and left.end.y == 0.0
        assert right.start.x == 4.0 and right.start.y == 0.0
        assert right.end is end

        def span(line):
            return tuple(sorted((
                (line.start.x, line.start.y),
                (line.end.x, line.end.y),
            )))

        spans = [span(line) for line in sk._lines.values()]
        assert span(left) in spans
        assert span(right) in spans
        assert ((2.0, 0.0), (4.0, 0.0)) not in spans
        assert ((0.0, 0.0), (6.0, 0.0)) not in spans
        # The two cutters are untouched objects.
        assert ((2.0, -1.0), (2.0, 1.0)) in spans
        assert ((4.0, -1.0), (4.0, 1.0)) in spans
        # Two cutters, the unrelated line, and the two outer pieces.
        assert other in sk._lines.values()
        assert len(sk._lines) == 5

        kinds = [expr.kind for expr in sk.constraints]
        assert 'length' not in kinds
        # ConstraintExpr.__eq__ builds a constraint; identity is the check.
        assert any(expr is fixed for expr in sk.constraints)
        assert any(expr is horizontal for expr in sk.constraints)


class TestArcAndCircleCutters:
    """Arcs and circles cut, the same as lines."""

    def test_arc_as_cutter_trims_line_to_the_intersection(self):
        """A semicircle tangent to a line trims the clicked end to the touch.

        Centre (5, 2), radius 2, sweep from π to 2π. The line y = 0
        meets that arc once, at (5, 0). The pick is on the start side
        of that crossing, so the line keeps (5, 0) → (10, 0).
        """
        sk = _sketch()
        start = _at(sk, 0, 0)
        end = _at(sk, 10, 0)
        target = sk.line(start, end)
        centre = _at(sk, 5, 2)
        sk.arc(centre, 2 * meter, math.pi * radian, math.pi * radian)

        created = sk.trim(target, (1 * meter, 0 * meter))
        assert len(created) == 1
        piece = created[0]
        assert target not in sk.entities
        assert piece.start.x == 5.0 and piece.start.y == 0.0
        assert piece.end is end
        assert piece.start is not start

    def test_circle_as_cutter_removes_the_middle_of_a_line(self):
        """A circle that crosses a line twice deletes the inner span."""
        sk = _sketch()
        start = _at(sk, 0, 0)
        end = _at(sk, 10, 0)
        target = sk.line(start, end)
        sk.circle(_at(sk, 5, 0), 2 * meter)

        created = sk.trim(target, (5 * meter, 0 * meter))
        assert len(created) == 2
        left, right = created
        assert left.start is start
        assert left.end.x == 3.0 and left.end.y == 0.0
        assert right.start.x == 7.0 and right.start.y == 0.0
        assert right.end is end
        assert target not in sk.entities


class TestArcTarget:
    """An arc splits the same way a line does."""

    def test_middle_of_an_arc_between_two_lines_splits_into_two(self):
        sk = _sketch()
        centre = _at(sk, 0, 0)
        # Upper semicircle, radius 5. Lines x = ±2 cut it.
        arc = sk.arc(centre, 5 * meter, 0 * radian, math.pi * radian)
        _segment(sk, 2, -1, 2, 6)
        _segment(sk, -2, -1, -2, 6)

        created = sk.trim(arc, (0 * meter, 5 * meter))
        assert arc not in sk.entities
        assert len(created) == 2
        assert all(isinstance(piece, SketchArc) for piece in created)
        assert all(piece.center is centre for piece in created)
        assert all(piece.radius == pytest.approx(5.0) for piece in created)
        # The two outer pieces meet the cutters and do not cover the crown.
        for piece in created:
            assert piece.point_at(0.5).y < 5.0 - 1e-6
        sweeps = sorted(abs(piece.sweep_angle) for piece in created)
        # Each outer run is atan2(sqrt(21), 2) long, from the axis up
        # to the cutter. The crown between the cutters is gone.
        outer = math.atan2(math.sqrt(21.0), 2.0)
        assert sweeps[0] == pytest.approx(outer, abs=1e-9)
        assert sweeps[1] == pytest.approx(outer, abs=1e-9)


class TestCrossingRule:
    """A T-junction cuts. A shared corner does not."""

    def test_t_junction_is_a_cut_and_a_shared_corner_is_not(self):
        sk = _sketch()
        start = _at(sk, 0, 0)
        end = _at(sk, 6, 0)
        target = sk.line(start, end)
        # The cutter ends on the target's interior.
        cutter = _segment(sk, 3, 0, 3, 2)
        created = sk.trim(target, (1 * meter, 0 * meter))
        assert len(created) == 1
        assert created[0].start is cutter.start
        assert created[0].start.x == 3.0 and created[0].start.y == 0.0
        assert created[0].end is end

        corner = _sketch()
        a = _at(corner, 0, 0)
        b = _at(corner, 4, 0)
        c = _at(corner, 4, 3)
        first = corner.line(a, b)
        corner.line(b, c)
        with pytest.raises(TrimError, match=NO_INTERSECTION_MESSAGE) as caught:
            corner.trim(first, (1 * meter, 0 * meter))
        assert caught.value.code == 'no_intersection'


class TestNoIntersection:
    def test_trim_without_intersection_raises(self):
        """Parallel lines do not meet. The error text is stable."""
        sk = _sketch()
        target = _segment(sk, 0, 0, 4, 0)
        _segment(sk, 0, 1, 4, 1)
        before = list(sk.entities)

        with pytest.raises(TrimError, match=(
                '^That curve does not cross another sketch line, '
                'arc, or circle\\.$')) as caught:
            sk.trim(target, (1 * meter, 0 * meter))

        assert caught.value.code == 'no_intersection'
        assert str(TrimError(
            NO_INTERSECTION_MESSAGE, code='no_intersection',
        )) == NO_INTERSECTION_MESSAGE
        assert list(sk.entities) == before

        # An ellipse that does cross the line is not a cutter, so the
        # same error is raised — ellipses stay neither cutter nor target.
        sk.ellipse(_at(sk, 2, 0), 1 * meter, 0.5 * meter)
        with pytest.raises(TrimError, match='^' + NO_INTERSECTION_MESSAGE.replace(
                '.', r'\.') + '$'):
            plan_trim(sk, target, (1 * meter, 0 * meter))

        ellipse = next(iter(sk._ellipses.values()))
        with pytest.raises(TrimError) as caught:
            sk.trim(ellipse, (2 * meter, 0 * meter))
        assert caught.value.code == 'unsupported_kind'


class TestConstraintRule:
    """The rule in kenforma.sketch._trim's module docstring."""

    def test_end_trim_reanchors_direction_and_keeps_unrelated(self):
        sk = _sketch()
        start = _at(sk, 0, 0)
        end = _at(sk, 10, 0)
        target = sk.line(start, end)
        _segment(sk, 4, -1, 4, 1)
        unrelated = _segment(sk, 0, 2, 0, 6)
        vertical = sk.vertical(unrelated)
        horizontal = sk.horizontal(target)
        length = sk.length(target) == 10 * meter
        sk.constrain(vertical, horizontal, length)

        created = sk.trim(target, (1 * meter, 0 * meter))
        assert len(created) == 1
        piece = created[0]
        assert piece.start.x == 4.0 and piece.start.y == 0.0
        assert piece.end is end

        assert any(expr is vertical for expr in sk.constraints)
        kinds = [(expr.kind, expr.lhs) for expr in sk.constraints]
        assert ('horizontal', piece) in kinds
        assert all(expr.kind != 'length' for expr in sk.constraints)
        assert all(expr is not horizontal for expr in sk.constraints)

    def test_circle_radius_and_concentric_follow_the_arc(self):
        sk = _sketch()
        origin = _at(sk, 0, 0)
        circle = sk.circle(origin, 10 * meter)
        other = sk.circle(_at(sk, 0, 0), 4 * meter)
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)
        radius = sk.radius(circle) == 10 * meter
        concentric = sk.concentric(circle, other)
        kept_radius = sk.radius(other) == 4 * meter
        sk.constrain(radius, concentric, kept_radius)

        created = sk.trim(circle, (10 * meter, 0 * meter))
        arc = created[0]
        by_kind = {}
        for expr in sk.constraints:
            by_kind.setdefault(expr.kind, []).append(expr)

        assert len(by_kind['radius']) == 2
        assert any(expr.lhs is arc and expr.value == 10 * meter
                   for expr in by_kind['radius'])
        assert any(expr.lhs is other for expr in by_kind['radius'])
        assert any(expr is kept_radius for expr in sk.constraints)
        assert len(by_kind['concentric']) == 1
        assert by_kind['concentric'][0].lhs is arc
        assert by_kind['concentric'][0].rhs is other

    def test_construction_status_survives_a_split(self):
        """A split keeps construction on both pieces and drops the wrapper constraint.

        One wrapper cannot be copied as one constraint onto both
        pieces, so ``horizontal`` on the wrapper goes. The pieces
        themselves stay construction. The first piece reuses the
        wrapper's name. The minted ends are tied to their cutters;
        that is the only constraint left.
        """
        sk = _sketch()
        target = _segment(sk, 0, 0, 6, 0)
        wrapper = sk.construction(target)
        cut_at_2 = _segment(sk, 2, -1, 2, 1)
        cut_at_4 = _segment(sk, 4, -1, 4, 1)
        on_wrapper = sk.horizontal(wrapper)
        sk.constrain(on_wrapper)

        left, right = sk.trim(target, (3 * meter, 0 * meter))
        assert wrapper not in sk.entities
        assert all(
            any(item.underlying is piece for item in sk._constructions.values())
            for piece in (left, right)
        )
        kept = sk.get_entity(wrapper.name)
        assert isinstance(kept, SketchConstruction)
        assert kept.underlying is left
        assert kept is not wrapper
        assert all(expr is not on_wrapper for expr in sk.constraints)
        assert {expr.kind for expr in sk.constraints} == {'on_curve'}
        assert _on_curve_to(sk, left.end, cut_at_2)
        assert _on_curve_to(sk, right.start, cut_at_4)


def _freeze(sk):
    """The sketch state ``_restore`` puts back, including coordinates.

    Entity and constraint identities, the name→entity maps, point
    coordinates, both counter maps, and colour-registry names and
    overrides. A refusal has to match all of it.
    """
    registry = sk._registry

    def _ids(store):
        return tuple((name, id(entity)) for name, entity in store.items())

    return (
        tuple(id(entity) for entity in sk.entities),
        tuple(id(expr) for expr in sk.constraints),
        tuple((name, point.x, point.y) for name, point in sk._points.items()),
        _ids(sk._lines),
        _ids(sk._arcs),
        _ids(sk._circles),
        _ids(sk._ellipses),
        _ids(sk._polylines),
        _ids(sk._constructions),
        _ids(sk._curves),
        tuple(sorted(sk._counters.items())),
        tuple(sorted(
            (name, kind.name, idx)
            for (name, kind), (idx, _cfg) in registry._registry.items()
        )),
        tuple(sorted(
            (kind.name, count) for kind, count in registry._counters.items()
        )),
        tuple(sorted(
            ((name, kind.name), (color.r, color.g, color.b))
            for (name, kind), color in registry._overrides.items()
        )),
    )


def _assert_unchanged(sk, target, pick, code):
    """A planning error writes nothing, whether called as plan or trim."""
    frozen = _freeze(sk)
    with pytest.raises(TrimError) as planned:
        plan_trim(sk, target, pick)
    assert planned.value.code == code
    assert _freeze(sk) == frozen
    return _assert_trim_unchanged(sk, target, pick, code)


def _assert_trim_unchanged(sk, target, pick, code):
    """Applying a trim that raises leaves the sketch as it was."""
    frozen = _freeze(sk)
    with pytest.raises(TrimError) as applied:
        sk.trim(target, pick)
    assert applied.value.code == code
    assert _freeze(sk) == frozen
    return applied.value


def _dof_points_and_constraints(sk):
    """DOF contribution that a trim must not change by dropping a constraint."""
    return 2 * len(sk._points) - len(sk._constraints)


class TestBacklogAcceptance:
    """The inner span, not the right-hand cap."""

    def test_backlog_acceptance_inner_span(self):
        sk = Sketch()
        circle = sk.circle(sk.point(0 * meter, 0 * meter, name='O'), 10 * meter)
        for x in (3, -3):
            sk.line(
                sk.point(x * meter, -20 * meter),
                sk.point(x * meter, 20 * meter),
            )
        (arc,) = sk.trim(circle, (0 * meter, 10 * meter))
        assert isinstance(arc, SketchArc) and arc.center is circle.center
        assert arc.sweep_angle == pytest.approx(
            2 * math.pi - 2 * math.asin(0.3), abs=1e-9)
        y = math.sqrt(91)
        ends = sorted([
            (arc.start_point.x, arc.start_point.y),
            (arc.end_point.x, arc.end_point.y),
        ])
        assert ends == [
            pytest.approx((-3, y), abs=1e-9),
            pytest.approx((3, y), abs=1e-9),
        ]
        report = validate_polyline(
            [tuple(map(float, point)) for point in arc.to_polyline(64)],
            name='acc',
        )
        assert report.ok and not any('self-intersect' in warning for warning in report.warnings)


class TestTangency:
    """One tangent root, in length units, at metre and millimetre scale."""

    @pytest.mark.parametrize('radius', [10.0, 0.005])
    def test_trig_line_is_tangent_once(self, radius):
        units = UnitSystem('mm') if radius < 1.0 else None
        sk = Sketch(name='tan', units=units)
        s = math.sqrt(0.5)
        sk.circle(sk.point(0 * meter, 0 * meter), radius * meter)
        start = (radius * s - 2 * radius * s, radius * s + 2 * radius * s)
        end = (radius * s + 2 * radius * s, radius * s - 2 * radius * s)
        line = sk.line(
            sk.point(start[0] * meter, start[1] * meter),
            sk.point(end[0] * meter, end[1] * meter),
        )
        contact = (radius * s * meter, radius * s * meter)
        _assert_unchanged(sk, line, contact, 'on_crossing')

        sk2 = Sketch(name='tan2', units=units)
        sk2.circle(sk2.point(0 * meter, 0 * meter), radius * meter)
        line2 = sk2.line(
            sk2.point(start[0] * meter, start[1] * meter),
            sk2.point(end[0] * meter, end[1] * meter),
        )
        (piece,) = sk2.trim(line2, (start[0] * meter, start[1] * meter))
        assert piece.end.x == pytest.approx(end[0], abs=1e-9)
        assert piece.end.y == pytest.approx(end[1], abs=1e-9)
        assert piece.start.x == pytest.approx(radius * s, abs=1e-6)
        assert piece.start.y == pytest.approx(radius * s, abs=1e-6)

    @pytest.mark.parametrize('radius', [10.0, 0.005])
    def test_noisy_tangent_direction_is_one_crossing(self, radius):
        theta = 4.798937463950548
        px = radius * math.cos(theta)
        py = radius * math.sin(theta)
        tx, ty = -math.sin(theta), math.cos(theta)
        sk = _sketch()
        sk.circle(_at(sk, 0, 0), radius * meter)
        line = sk.line(
            _at(sk, px - 2 * radius * tx, py - 2 * radius * ty),
            _at(sk, px + 2 * radius * tx, py + 2 * radius * ty),
        )
        _assert_unchanged(sk, line, (px * meter, py * meter), 'on_crossing')

    @pytest.mark.parametrize('radius', [10.0, 0.005])
    def test_external_and_internal_circle_tangency(self, radius):
        units = UnitSystem('mm') if radius < 1.0 else None

        def fresh():
            return Sketch(name='cc', units=units)

        external = fresh()
        circle = external.circle(external.point(0 * meter, 0 * meter), radius * meter)
        external.circle(external.point((2 * radius) * meter, 0 * meter), radius * meter)
        _assert_unchanged(external, circle, (0 * meter, radius * meter), 'one_crossing')

        noisy = fresh()
        circle = noisy.circle(noisy.point(0 * meter, 0 * meter), radius * meter)
        noisy.circle(
            noisy.point((2 * radius + 5e-10) * meter, 0 * meter),
            radius * meter,
        )
        _assert_unchanged(noisy, circle, (0 * meter, radius * meter), 'one_crossing')

        internal = fresh()
        circle = internal.circle(internal.point(0 * meter, 0 * meter), radius * meter)
        internal.circle(
            internal.point((radius / 2) * meter, 0 * meter),
            (radius / 2) * meter,
        )
        _assert_unchanged(internal, circle, (0 * meter, radius * meter), 'one_crossing')

        internal_noisy = fresh()
        circle = internal_noisy.circle(
            internal_noisy.point(0 * meter, 0 * meter), radius * meter)
        internal_noisy.circle(
            internal_noisy.point((radius / 2 + 1e-12) * meter, 0 * meter),
            (radius / 2) * meter,
        )
        _assert_unchanged(
            internal_noisy, circle, (0 * meter, radius * meter), 'one_crossing')
        assert str(TrimError(ONE_CROSSING_MESSAGE, code='one_crossing')) == (
            ONE_CROSSING_MESSAGE
        )


class TestCoincidentCircles:
    def test_coincident_and_concentric_with_centre_noise_do_not_cross(self):
        coincident = _sketch()
        circle = coincident.circle(_at(coincident, 0, 0), 10 * meter)
        coincident.circle(_at(coincident, 1e-13, 0), 10 * meter)
        _assert_unchanged(coincident, circle, (10 * meter, 0 * meter), 'no_intersection')

        concentric = _sketch()
        circle = concentric.circle(_at(concentric, 0, 0), 10 * meter)
        concentric.circle(_at(concentric, 1e-13, 0), 5 * meter)
        _assert_unchanged(concentric, circle, (10 * meter, 0 * meter), 'no_intersection')

        exact = _sketch()
        origin = _at(exact, 0, 0)
        circle = exact.circle(origin, 10 * meter)
        exact.circle(origin, 4 * meter)
        _assert_unchanged(exact, circle, (10 * meter, 0 * meter), 'no_intersection')

        duplicate = _sketch()
        shared = _at(duplicate, 0, 0)
        circle = duplicate.circle(shared, 10 * meter)
        duplicate.circle(shared, 10 * meter)
        _assert_unchanged(duplicate, circle, (10 * meter, 0 * meter), 'no_intersection')


class TestEndpointScale:
    @pytest.mark.parametrize('length', [0.005, 5.0])
    def test_t_foot_within_1nm_of_the_end_is_a_corner(self, length):
        sk = _sketch()
        target = sk.line(
            sk.point(0 * meter, 0 * meter),
            sk.point(length * meter, 0 * meter),
        )
        x = length - 4e-10
        sk.line(
            sk.point(x * meter, 0 * meter),
            sk.point(x * meter, (length / 2) * meter),
        )
        _assert_unchanged(sk, target, (0.2 * length * meter, 0 * meter), 'no_intersection')

    @pytest.mark.parametrize('radius', [10.0, 0.005])
    def test_arc_end_within_1nm_is_not_an_interior_cut(self, radius):
        sk = _sketch()
        delta = 4e-10 / radius
        ang = math.pi / 2 - delta
        centre = _at(sk, 0, 0)
        arc = sk.arc(centre, radius * meter, 0 * radian, (math.pi / 2) * radian)
        px = radius * math.cos(ang)
        py = radius * math.sin(ang)
        sk.line(_at(sk, px, py), _at(sk, px + radius, py))
        pick_ang = math.pi / 4
        _assert_unchanged(
            sk, arc,
            (radius * math.cos(pick_ang) * meter, radius * math.sin(pick_ang) * meter),
            'no_intersection',
        )

    def test_arc_cutter_that_stops_5um_short_does_not_cut(self):
        sk = _sketch()
        target = sk.arc(
            _at(sk, 0, 0), 10 * meter,
            (-0.5 * math.pi) * radian, math.pi * radian,
        )
        r1 = 12.0
        dist = 20.0
        a = (10.0 ** 2 - r1 ** 2 + dist ** 2) / (2.0 * dist)
        h = math.sqrt(10.0 ** 2 - a * a)
        ang = math.atan2(h - 0.0, a - dist)
        short = 5e-6 / r1
        sk.arc(
            _at(sk, dist, 0), r1 * meter,
            (ang - short - 0.5) * radian, 0.5 * radian,
        )
        _assert_unchanged(sk, target, (10 * meter, 0 * meter), 'no_intersection')


class TestCircleCrossings:
    def test_one_crossing_is_not_the_no_intersection_message(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        sk.line(_at(sk, 0, 0), _at(sk, 20, 0))
        error = _assert_unchanged(sk, circle, (-10 * meter, 0 * meter), 'one_crossing')
        assert str(error) == ONE_CROSSING_MESSAGE

    def test_pick_on_a_crossing_of_a_line_an_arc_and_a_circle(self):
        line_sk = _sketch()
        target = _segment(line_sk, 0, 0, 6, 0)
        _segment(line_sk, 3, -1, 3, 1)
        _assert_unchanged(line_sk, target, (3 * meter, 0 * meter), 'on_crossing')

        arc_sk = _sketch()
        arc = arc_sk.arc(_at(arc_sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian)
        _segment(arc_sk, 0, -1, 0, 6)
        _assert_unchanged(arc_sk, arc, (0 * meter, 5 * meter), 'on_crossing')

        circle_sk = _sketch()
        circle = circle_sk.circle(_at(circle_sk, 0, 0), 10 * meter)
        _segment(circle_sk, 3, -20, 3, 20)
        _segment(circle_sk, -3, -20, -3, 20)
        y = math.sqrt(91)
        _assert_unchanged(circle_sk, circle, (3 * meter, y * meter), 'on_crossing')


class TestArcParameters:
    def test_crossings_outside_the_sweep_are_ignored(self):
        sk = _sketch()
        arc = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian)
        _segment(sk, -10, -1, 10, -1)
        _assert_unchanged(sk, arc, (0 * meter, 5 * meter), 'no_intersection')

    def test_cw_arc_and_an_arc_across_pi(self):
        cw = _sketch()
        radius = 5.0
        arc = cw.arc(
            _at(cw, 0, 0), radius * meter,
            math.radians(200) * radian, math.radians(-40) * radian,
        )
        _segment(cw, -radius, -1, -radius, 1)
        start_side = math.radians(190)
        (early,) = cw.trim(arc, (
            radius * math.cos(start_side) * meter,
            radius * math.sin(start_side) * meter,
        ))
        assert early.start_angle == pytest.approx(math.radians(180), abs=1e-9)
        assert early.sweep_angle == pytest.approx(math.radians(-20), abs=1e-9)

        cw2 = _sketch()
        arc2 = cw2.arc(
            _at(cw2, 0, 0), radius * meter,
            math.radians(200) * radian, math.radians(-40) * radian,
        )
        _segment(cw2, -radius, -1, -radius, 1)
        end_side = math.radians(170)
        (late,) = cw2.trim(arc2, (
            radius * math.cos(end_side) * meter,
            radius * math.sin(end_side) * meter,
        ))
        assert late.start_angle == pytest.approx(math.radians(200), abs=1e-9)
        assert late.sweep_angle == pytest.approx(math.radians(-20), abs=1e-9)

        seam = _sketch()
        seam_arc = seam.arc(
            _at(seam, 0, 0), radius * meter,
            math.radians(170) * radian, math.radians(40) * radian,
        )
        _segment(seam, -radius, -1, -radius, 1)
        pick = math.radians(175)
        (piece,) = seam.trim(seam_arc, (
            radius * math.cos(pick) * meter,
            radius * math.sin(pick) * meter,
        ))
        # The cut is at π. The kept piece starts there and runs across
        # the seam to 210°, so the ±π wrap did not drop the crossing.
        assert piece.start_angle == pytest.approx(math.radians(180), abs=1e-9)
        assert piece.sweep_angle == pytest.approx(math.radians(30), abs=1e-9)

    def test_two_cutters_through_one_point_are_one_bound(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 6, 0)
        _segment(sk, 3, -1, 3, 1)
        _segment(sk, 1, 1, 5, -1)
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert piece.start.x == pytest.approx(3.0, abs=1e-12)
        assert piece.start.y == pytest.approx(0.0, abs=1e-12)
        assert piece.end.x == pytest.approx(6.0, abs=1e-12)
        assert len(sk._lines) == 3

    def test_end_span_of_an_arc_keeps_one_piece(self):
        sk = _sketch()
        arc = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian)
        _segment(sk, 2, -1, 2, 6)
        _segment(sk, -2, -1, -2, 6)
        ang = 0.05
        (piece,) = sk.trim(arc, (5 * math.cos(ang) * meter, 5 * math.sin(ang) * meter))
        outer = math.atan2(math.sqrt(21.0), 2.0)
        assert piece.sweep_angle == pytest.approx(math.pi - outer, abs=1e-9)
        assert piece.start_angle == pytest.approx(outer, abs=1e-9)

    def test_full_turn_arc_is_refused(self):
        sk = _sketch()
        arc = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * radian, (2 * math.pi) * radian)
        _assert_unchanged(sk, arc, (5 * meter, 0 * meter), 'unsupported_kind')


class TestConstraintKinds:
    def test_equal_on_a_circle_follows_the_arc(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        other = sk.circle(_at(sk, 40, 0), 10 * meter)
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)
        equal = sk.equal(circle, other)
        sk.constrain(equal)
        (arc,) = sk.trim(circle, (10 * meter, 0 * meter))
        assert any(
            expr.kind == 'equal' and expr.lhs is arc and expr.rhs is other
            for expr in sk.constraints
        )

    def test_full_curve_constraints_stay_and_span_constraints_go(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 10, 0)
        _segment(sk, 4, -1, 4, 1)
        other = _segment(sk, 0, 2, 10, 2)
        on_point = _at(sk, 12, 0)
        mid = _at(sk, 5, 0)
        same_length = _segment(sk, 0, 5, 10, 5)
        sk.constrain(
            sk.tangent(target, other),
            sk.on_curve(on_point, target),
            sk.midpoint(mid, target),
            sk.equal(target, same_length),
        )
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert any(
            expr.kind == 'tangent' and expr.lhs is piece for expr in sk.constraints)
        assert any(
            expr.kind == 'on_curve' and expr.rhs is piece for expr in sk.constraints)
        assert all(expr.kind != 'midpoint' for expr in sk.constraints)
        assert all(expr.kind != 'equal' for expr in sk.constraints)

    def test_radius_follows_an_arc_end_trim(self):
        sk = _sketch()
        arc = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian)
        _segment(sk, 2, -1, 2, 6)
        radius = sk.radius(arc) == 5 * meter
        sk.constrain(radius)
        (piece,) = sk.trim(arc, (5 * meter, 0.2 * meter))
        assert any(
            expr.kind == 'radius' and expr.lhs is piece and expr.value == 5 * meter
            for expr in sk.constraints
        )

    def test_arc_length_is_dropped_on_end_trim(self):
        """A shortened arc must not keep the stale full-span arc_length."""
        sk = _sketch()
        arc = sk.arc(_at(sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian)
        _segment(sk, 2, -1, 2, 6)
        dim = sk.arc_length(arc) == (5 * math.pi) * meter
        sk.constrain(dim)
        (piece,) = sk.trim(arc, (5 * meter, 0.2 * meter))
        assert piece in sk.entities
        assert id(dim) not in {id(expr) for expr in sk.constraints}
        assert all(expr.kind != 'arc_length' for expr in sk.constraints)

    def test_construction_end_trim_reanchors_the_wrapper(self):
        sk = _sketch()
        target = sk.line(_at(sk, 0, 0), _at(sk, 10, 0), name='L')
        wrapper = sk.construction(target, name='CL')
        _segment(sk, 4, -1, 4, 1)
        sk.constrain(sk.horizontal(wrapper))
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert piece.name == 'L'
        kept = sk.get_entity('CL')
        assert isinstance(kept, SketchConstruction)
        assert kept.underlying is piece
        assert any(
            expr.kind == 'horizontal' and expr.lhs is kept
            for expr in sk.constraints
        )


def _solver_names(sk):
    registry = ConstraintSolver()._build_variable_registry(sk)
    return {var.name for var in registry.all_vars}


def _on_curve_to(sk, point, curve):
    return any(
        expr.kind == 'on_curve' and expr.lhs is point and expr.rhs is curve
        for expr in sk.constraints
    )


class TestOnCurveFollowsThePoint:
    """``on_curve(P)`` stays on the piece that contains P.

    It is dropped only when P lies on the span the trim removed.
    """

    def test_end_trim_keeps_a_point_on_the_kept_span(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 10, 0)
        _segment(sk, 4, -1, 4, 1)
        kept = _at(sk, 7, 0)
        sk.constrain(sk.on_curve(kept, target))
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert _on_curve_to(sk, kept, piece)

    def test_end_trim_drops_a_point_on_the_removed_span(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 10, 0)
        _segment(sk, 4, -1, 4, 1)
        removed = _at(sk, 1, 0)
        sk.constrain(sk.on_curve(removed, target))
        (piece,) = sk.trim(target, (2 * meter, 0 * meter))
        assert piece.end.x == pytest.approx(10.0)
        assert not any(
            expr.kind == 'on_curve' and expr.lhs is removed
            for expr in sk.constraints
        )

    def test_split_keeps_a_point_on_the_piece_that_contains_it(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 6, 0)
        _segment(sk, 2, -1, 2, 1)
        _segment(sk, 4, -1, 4, 1)
        on_left = _at(sk, 1, 0)
        on_right = _at(sk, 5, 0)
        sk.constrain(
            sk.on_curve(on_left, target),
            sk.on_curve(on_right, target),
        )
        left, right = sk.trim(target, (3 * meter, 0 * meter))
        assert _on_curve_to(sk, on_left, left)
        assert _on_curve_to(sk, on_right, right)
        assert not _on_curve_to(sk, on_left, right)
        assert not _on_curve_to(sk, on_right, left)

    def test_split_drops_a_point_on_the_removed_middle(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 6, 0)
        _segment(sk, 2, -1, 2, 1)
        _segment(sk, 4, -1, 4, 1)
        middle = _at(sk, 3, 0)
        sk.constrain(sk.on_curve(middle, target))
        sk.trim(target, (3 * meter, 0 * meter))
        assert not any(
            expr.kind == 'on_curve' and expr.lhs is middle
            for expr in sk.constraints
        )

    def test_split_keeps_an_extension_on_the_nearest_piece(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 6, 0)
        _segment(sk, 2, -1, 2, 1)
        _segment(sk, 4, -1, 4, 1)
        beyond = _at(sk, 8, 0)
        sk.constrain(sk.on_curve(beyond, target))
        _left, right = sk.trim(target, (3 * meter, 0 * meter))
        assert _on_curve_to(sk, beyond, right)

    def test_circle_keeps_a_point_on_the_kept_arc(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)
        kept = _at(sk, 0, 10)
        sk.constrain(sk.on_curve(kept, circle))
        (arc,) = sk.trim(circle, (10 * meter, 0 * meter))
        assert _on_curve_to(sk, kept, arc)

    def test_circle_drops_a_point_in_the_removed_gap(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)
        gap = _at(sk, 10, 0)
        sk.constrain(sk.on_curve(gap, circle))
        sk.trim(circle, (10 * meter, 0 * meter))
        assert not any(
            expr.kind == 'on_curve' and expr.lhs is gap
            for expr in sk.constraints
        )


class TestDegreesOfFreedom:
    """Full-curve constraints stay. Point deletions move the estimator.

    An ordinary crossing deletes the unreferenced end and ties the
    new one, so the kept line goes from 3 DOF to 2 (delta −1). A
    T-junction shares the cutter's endpoint and deletes the
    unreferenced end (delta −2). Neither change comes from dropping
    a full-curve constraint.

    Arc and circle cases use constraints the solver actually applies
    to those entities: radius, concentric, equal, tangent, on_curve.
    ``angle`` and ``symmetric`` have no residual on an arc or a circle
    (``_angle`` needs a line, ``_symmetric`` needs two points), so they
    are not the DOF probe here. They still re-anchor on a line.
    """

    def test_line_t_junction_does_not_drop_full_curve_constraints(self):
        """Sharing the cutter's endpoint and deleting the orphan is −2.

        The cutter starts on the target, so the trimmed end reuses
        that point and no ``on_curve`` tie is added. The old end is
        referenced by nothing and is deleted. The five full-curve
        constraints stay, so the estimator moves only by that
        point's 2 DOF.
        """
        line_sk = _sketch()
        removed = _at(line_sk, 0, 0, name='A')
        target = line_sk.line(removed, _at(line_sk, 10, 0), name='L')
        cutter = line_sk.line(_at(line_sk, 4, 0), _at(line_sk, 4, 3))
        other = _segment(line_sk, 0, 2, 8, 2)
        on_point = _at(line_sk, 12, 0)
        left = _at(line_sk, -1, 1)
        right = _at(line_sk, -1, -1)
        line_sk.constrain(
            line_sk.tangent(target, other),
            line_sk.angle(target, other),
            line_sk.on_curve(on_point, target),
            line_sk.symmetric(left, right, target),
            line_sk.horizontal(target),
        )
        before = line_sk.degrees_of_freedom()
        n_constraints = len(line_sk.constraints)
        (piece,) = line_sk.trim(target, (1 * meter, 0 * meter))
        assert piece.start is cutter.start
        assert removed not in line_sk._points.values()
        assert removed not in line_sk.entities
        assert len(line_sk.constraints) == n_constraints
        assert line_sk.degrees_of_freedom() == before - 2
        assert {
            expr.kind for expr in line_sk.constraints
        } == {'tangent', 'angle', 'on_curve', 'symmetric', 'horizontal'}
        assert sum(expr.kind == 'on_curve' for expr in line_sk.constraints) == 1
        assert not _on_curve_to(line_sk, piece.start, cutter)

    def test_ordinary_crossing_ties_the_new_end(self):
        """A cutter that crosses, rather than ending on the line, mints X.

        The kept line goes from 3 DOF (free end 2 + kept end 2 −
        horizontal) to 2 (X on the cutter is 1 + kept end 2 −
        horizontal). That is −1. The trimmed-away end is deleted,
        so it is not charged. The same line built directly, with
        the tie and without the orphan, has the same estimator.
        """
        sk = _sketch()
        removed = _at(sk, 0, 0, name='A')
        kept = _at(sk, 10, 0)
        target = sk.line(removed, kept, name='L')
        cutter = _segment(sk, 4, -1, 4, 1)
        sk.constrain(sk.horizontal(target))
        before = sk.degrees_of_freedom()
        n_points = len(sk._points)
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert piece.start is not cutter.start
        assert piece.start is not cutter.end
        assert piece.end is kept
        assert removed not in sk._points.values()
        assert len(sk._points) == n_points
        assert _on_curve_to(sk, piece.start, cutter)
        assert sk.degrees_of_freedom() == before - 1
        assert not any(expr.kind == 'coincident' for expr in sk.constraints)

        direct = _sketch()
        direct_end = _at(direct, 4, 0)
        direct_kept = _at(direct, 10, 0)
        direct_line = direct.line(direct_end, direct_kept, name='L')
        direct_cutter = _segment(direct, 4, -1, 4, 1)
        direct.constrain(
            direct.horizontal(direct_line),
            direct.on_curve(direct_end, direct_cutter),
        )
        assert sk.degrees_of_freedom() == direct.degrees_of_freedom()

    def test_arc_dof_keeps_solver_constraints(self):
        arc_sk = _sketch()
        arc = arc_sk.arc(
            _at(arc_sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian, name='A')
        crown = _at(arc_sk, 0, 5)
        arc_sk.line(crown, _at(arc_sk, 0, 8))
        far_line = _segment(arc_sk, -2, -3, 2, -3)
        far_arc = arc_sk.arc(
            _at(arc_sk, 30, 0), 1 * meter, 0 * radian, math.pi * radian)
        arc_sk.constrain(
            arc_sk.radius(arc) == 5 * meter,
            arc_sk.tangent(arc, far_line),
            arc_sk.on_curve(crown, arc),
            arc_sk.equal(arc, far_arc),
            arc_sk.concentric(arc, far_arc),
        )
        before = arc_sk.degrees_of_freedom()
        residue = _dof_points_and_constraints(arc_sk)
        pick = (5 * math.cos(0.2) * meter, 5 * math.sin(0.2) * meter)
        (arc_piece,) = arc_sk.trim(arc, pick)
        assert arc_sk.degrees_of_freedom() == before
        assert _dof_points_and_constraints(arc_sk) == residue
        assert {expr.kind for expr in arc_sk.constraints} == {
            'radius', 'tangent', 'on_curve', 'equal', 'concentric',
        }
        assert any(
            expr.kind == 'radius' and expr.lhs is arc_piece
            for expr in arc_sk.constraints
        )
        assert any(
            expr.kind == 'tangent' and expr.lhs is arc_piece
            for expr in arc_sk.constraints
        )
        assert any(
            expr.kind == 'on_curve' and expr.rhs is arc_piece
            for expr in arc_sk.constraints
        )
        assert any(
            expr.kind == 'equal' and expr.lhs is arc_piece
            for expr in arc_sk.constraints
        )
        assert any(
            expr.kind == 'concentric' and expr.lhs is arc_piece
            for expr in arc_sk.constraints
        )
        assert not any(
            expr.kind in {'angle', 'symmetric'} for expr in arc_sk.constraints
        )

    def test_circle_dof_matches_an_arc_built_directly(self):
        """Circle → arc, ends untied, these constraints kept.

        The three counts, recorded rather than folded into ``before + 1``:

        * **+2 geometric.** A circle is 3, a free arc is 5, and no
          incidence is added at the untied ends.
        * **+1 estimator.** :meth:`Sketch.degrees_of_freedom` charges
          an arc 2 and a circle 1, and does not charge the arc's
          radius. That is the 9a/9d miscount. The check is equality
          with the same arc built by ``sk.arc`` and the same
          constraints, not a hard-coded offset from the circle sketch.
        * **+4 solver.** A2 registers the arc's start and end and
          drops ``{name}_r``. The circle snapshot still has ``C_r``.
        """
        circle_sk, circle, on_point = _circle_with_solver_constraints()
        before = circle_sk.degrees_of_freedom()
        names_before = _solver_names(circle_sk)
        (arc,) = circle_sk.trim(circle, (10 * meter, 0 * meter))
        direct, direct_arc, direct_point = _circle_with_solver_constraints(
            arc_angles=(arc.start_angle, arc.sweep_angle),
        )
        assert circle_sk.degrees_of_freedom() == direct.degrees_of_freedom()
        # The estimator's own +1, beside the direct-arc comparison.
        assert circle_sk.degrees_of_freedom() - before == 1
        after = _solver_names(circle_sk)
        assert after == _solver_names(direct)
        assert 'C_r' in names_before
        assert 'C_r' not in after
        assert {
            f'{arc.name}.start_x', f'{arc.name}.start_y',
            f'{arc.name}.end_x', f'{arc.name}.end_y',
        } <= after
        assert any(
            expr.kind == 'radius' and expr.lhs is arc
            for expr in circle_sk.constraints
        )
        assert any(
            expr.kind == 'tangent' and expr.lhs is arc
            for expr in circle_sk.constraints
        )
        assert _on_curve_to(circle_sk, on_point, arc)
        assert any(
            expr.kind == 'equal' and expr.lhs is arc
            for expr in circle_sk.constraints
        )
        assert any(
            expr.kind == 'concentric' and expr.lhs is arc
            for expr in circle_sk.constraints
        )
        assert not any(
            expr.kind in {'angle', 'symmetric'} for expr in circle_sk.constraints
        )
        assert direct_arc.name == 'C'
        assert direct_point.y == pytest.approx(10.0)


def _circle_with_solver_constraints(arc_angles=None):
    """A circle cut by x = ±3, or that same arc built with no trim.

    Constraints are ones the solver writes a residual for: radius,
    tangent to a line that does not cut the circle, on_curve of the
    top point (on the kept arc when the right cap is removed), equal
    radii, and concentric.
    """
    sk = _sketch()
    centre = _at(sk, 0, 0)
    if arc_angles is None:
        curve = sk.circle(centre, 10 * meter, name='C')
    else:
        start, sweep = arc_angles
        curve = sk.arc(
            centre, 10 * meter, start * radian, sweep * radian, name='C')
    _segment(sk, 3, -20, 3, 20)
    _segment(sk, -3, -20, -3, 20)
    other = _segment(sk, 0, 30, 5, 30)
    on_point = _at(sk, 0, 10)
    far = sk.circle(_at(sk, 40, 0), 1 * meter)
    sk.constrain(
        sk.radius(curve) == 10 * meter,
        sk.tangent(curve, other),
        sk.on_curve(on_point, curve),
        sk.equal(curve, far),
        sk.concentric(curve, far),
    )
    return sk, curve, on_point


class TestReusedTrimPoint:
    """A point already at the trim point is the new end, and it is tied.

    Reuse is within :data:`POINT_MATCH_M` (1 nm). The point gains
    ``on_curve(P, cutter)`` unless that tie is already there. The
    ``on_curve(P, own line)`` the re-anchor would write is dropped:
    once P is the endpoint, that residual is identically zero.
    """

    @pytest.mark.parametrize('offset', [0.0, 5e-10])
    def test_reused_point_at_a_crossing_is_tied(self, offset):
        """End trim. The sitting point replaces the free end.

        ``offset`` is 0, or 0.5 nm, inside the reuse tolerance.
        The orphan end is deleted (−2) and the vacuous ``on_curve``
        is swapped for the cutter tie (constraint count unchanged),
        so the estimator moves by −2. The same sketch built with
        the tie and without the orphan matches.
        """
        sk = _sketch()
        removed = _at(sk, 0, 0, name='A')
        kept = _at(sk, 10, 0)
        target = sk.line(removed, kept, name='L')
        cutter = _segment(sk, 4, -1, 4, 1)
        sitting = _at(sk, 4, offset, name='P')
        sk.constrain(sk.horizontal(target), sk.on_curve(sitting, target))
        before = sk.degrees_of_freedom()
        n_points = len(sk._points)
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert piece.start is sitting
        assert piece.end is kept
        assert removed not in sk._points.values()
        assert len(sk._points) == n_points - 1
        assert _on_curve_to(sk, sitting, cutter)
        assert not _on_curve_to(sk, sitting, piece)
        assert [(expr.kind, expr.lhs, expr.rhs) for expr in sk.constraints] == [
            ('horizontal', piece, None),
            ('on_curve', sitting, cutter),
        ]
        assert sk.degrees_of_freedom() == before - 2

        direct = _sketch()
        direct_end = _at(direct, 4, offset)
        direct_kept = _at(direct, 10, 0)
        direct_line = direct.line(direct_end, direct_kept, name='L')
        direct_cutter = _segment(direct, 4, -1, 4, 1)
        direct.constrain(
            direct.horizontal(direct_line),
            direct.on_curve(direct_end, direct_cutter),
        )
        assert sk.degrees_of_freedom() == direct.degrees_of_freedom()

    def test_existing_cutter_tie_is_not_duplicated(self):
        """An equivalent ``on_curve(P, cutter)`` is left as the one tie."""
        sk = _sketch()
        removed = _at(sk, 0, 0)
        target = sk.line(removed, _at(sk, 10, 0))
        cutter = _segment(sk, 4, -1, 4, 1)
        sitting = _at(sk, 4, 0)
        existing = sk.on_curve(sitting, cutter)
        sk.constrain(sk.on_curve(sitting, target), existing)
        before = sk.degrees_of_freedom()
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert piece.start is sitting
        assert removed not in sk._points.values()
        ties = [
            expr for expr in sk.constraints
            if expr.kind == 'on_curve' and expr.lhs is sitting
        ]
        assert ties == [existing]
        assert ties[0].rhs is cutter
        assert not _on_curve_to(sk, sitting, piece)
        # The orphan is −2. Dropping the vacuous ``on_curve`` without
        # adding a second tie is +1. Net −1.
        assert sk.degrees_of_freedom() == before - 1

    def test_reused_points_at_a_split_are_tied(self):
        """Each split bound already has a point. Both are reused.

        Each ``on_curve(P, target)`` would land on the piece whose
        endpoint P now is, so both are dropped. Each end gains
        ``on_curve(P, its cutter)``. Nothing is minted and neither
        original end is an orphan, so the estimator does not move.
        """
        sk = _sketch()
        start = _at(sk, 0, 0)
        end = _at(sk, 6, 0)
        target = sk.line(start, end, name='L')
        cut_at_2 = _segment(sk, 2, -1, 2, 1)
        cut_at_4 = _segment(sk, 4, -1, 4, 1)
        at_2 = _at(sk, 2, 0, name='P')
        at_4 = _at(sk, 4, 0, name='Q')
        sk.constrain(sk.on_curve(at_2, target), sk.on_curve(at_4, target))
        before = sk.degrees_of_freedom()
        n_points = len(sk._points)
        left, right = sk.trim(target, (3 * meter, 0 * meter))
        assert left.start is start
        assert left.end is at_2
        assert right.start is at_4
        assert right.end is end
        assert len(sk._points) == n_points
        assert start in sk._points.values()
        assert end in sk._points.values()
        assert [(expr.kind, expr.lhs, expr.rhs) for expr in sk.constraints] == [
            ('on_curve', at_2, cut_at_2),
            ('on_curve', at_4, cut_at_4),
        ]
        assert not _on_curve_to(sk, at_2, left)
        assert not _on_curve_to(sk, at_4, right)
        assert sk.degrees_of_freedom() == before


class TestArcEndsStayUntied:
    """Arc ends are not tied. Waived for backlog 19a.

    A circle and an arc have no endpoint points, and the solver has
    no arc-angle variables. Tying the ends needs one of those, which
    is a kernel extension. This pins the waiver: a trim adds neither
    an endpoint point nor an ``on_curve`` / ``coincident`` at the ends.
    """

    def test_circle_and_arc_ends_are_not_tied(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * meter, name='C')
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)
        n_points = len(sk._points)
        (arc,) = sk.trim(circle, (10 * meter, 0 * meter))
        assert isinstance(arc.start_point, Point2D)
        assert isinstance(arc.end_point, Point2D)
        assert not isinstance(arc.start_point, SketchPoint)
        assert not isinstance(arc.end_point, SketchPoint)
        assert len(sk._points) == n_points
        assert sk.constraints == []
        for point in sk._points.values():
            for end in (arc.start_point, arc.end_point):
                assert math.hypot(point.x - end.x, point.y - end.y) > 1e-6

        arc_sk = _sketch()
        target = arc_sk.arc(
            _at(arc_sk, 0, 0), 5 * meter, 0 * radian, math.pi * radian)
        _segment(arc_sk, 2, -1, 2, 6)
        n_points = len(arc_sk._points)
        (piece,) = arc_sk.trim(target, (5 * meter, 0.2 * meter))
        assert isinstance(piece, SketchArc)
        assert isinstance(piece.start_point, Point2D)
        assert len(arc_sk._points) == n_points
        assert arc_sk.constraints == []


class TestRefusalsLeaveTheSketch:
    def test_not_on_curve_writes_nothing(self):
        sk = _sketch()
        target = _segment(sk, 0, 0, 4, 0)
        _segment(sk, 2, -1, 2, 1)
        _assert_unchanged(sk, target, (-1 * meter, 0 * meter), 'not_on_curve')

    def test_no_length_writes_nothing(self):
        sk = _sketch()
        origin = sk.point(0 * meter, 0 * meter)
        same = sk.point(0 * meter, 0 * meter)
        target = sk.line(origin, same)
        _assert_unchanged(sk, target, (0 * meter, 0 * meter), 'no_length')

    def test_not_in_sketch_writes_nothing(self):
        home = _sketch()
        foreign = _segment(_sketch(), 0, 0, 4, 0)
        _segment(home, 2, -1, 2, 1)
        _assert_unchanged(home, foreign, (1 * meter, 0 * meter), 'not_in_sketch')

    def test_name_collision_writes_nothing(self):
        """An arc already named ``C`` blocks a circle of that name becoming an arc.

        Planning still succeeds. Applying raises ``name_collision``
        before any write, and the sketch is unchanged.
        """
        sk = _sketch()
        blocking = sk.arc(
            _at(sk, 40, 0), 1 * meter, 0 * radian, math.pi * radian, name='C')
        circle = sk.circle(_at(sk, 0, 0), 10 * meter, name='C')
        _segment(sk, 3, -20, 3, 20)
        _segment(sk, -3, -20, -3, 20)
        frozen = _freeze(sk)
        plan = plan_trim(sk, circle, (10 * meter, 0 * meter))
        assert plan.removed is circle
        assert _freeze(sk) == frozen
        error = _assert_trim_unchanged(
            sk, circle, (10 * meter, 0 * meter), 'name_collision')
        assert 'C' in str(error)
        assert circle in sk._circles.values()
        assert blocking in sk._arcs.values()
        assert circle in sk.entities
        assert blocking in sk.entities


class TestNamesAndAtomicity:
    def test_replacement_inherits_the_name_and_its_slot(self):
        sk = _sketch()
        target = sk.line(_at(sk, 0, 0), _at(sk, 10, 0), name='L')
        cutter = _segment(sk, 4, -1, 4, 1)
        colour = sk._registry._registry[('L', EntityType.LINE)][0]
        before = [entity.name for entity in sk.entities]
        slot = before.index('L')
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert piece.name == 'L'
        assert sk.get_entity('L') is piece
        assert piece.id != target.id
        assert sk._registry._registry[('L', EntityType.LINE)][0] == colour
        after = [entity.name for entity in sk.entities]
        assert after[slot] != cutter.name
        assert 'L' in after
        assert after.index(cutter.name) > after.index('L')
        assert ('C', EntityType.CIRCLE) not in sk._registry._registry

        circle_sk = _sketch()
        circle = circle_sk.circle(_at(circle_sk, 0, 0), 10 * meter, name='C')
        _segment(circle_sk, 3, -20, 3, 20)
        _segment(circle_sk, -3, -20, -3, 20)
        (arc,) = circle_sk.trim(circle, (10 * meter, 0 * meter))
        assert arc.name == 'C'
        assert circle_sk.get_entity('C') is arc
        assert ('C', EntityType.CIRCLE) not in circle_sk._registry._registry
        assert ('C', EntityType.ARC) in circle_sk._registry._registry

    def test_split_skips_a_taken_auto_name(self):
        sk = _sketch()
        target = sk.line(_at(sk, 0, 0), _at(sk, 6, 0))
        sk.line(_at(sk, 2, -1), _at(sk, 2, 1))
        user = sk.line(_at(sk, 0, 3), _at(sk, 1, 3), name='L2')
        sk.line(_at(sk, 4, -1), _at(sk, 4, 1), name='V2')
        left, right = sk.trim(target, (3 * meter, 0 * meter))
        assert left.name == 'L0'
        assert right.name == 'L3'
        assert sk.get_entity('L2') is user
        assert user in sk.entities

    def test_a_failed_build_leaves_no_minted_point(self, monkeypatch):
        sk = _sketch()
        target = _segment(sk, 0, 0, 6, 0)
        _segment(sk, 2, -1, 2, 1)
        _segment(sk, 4, -1, 4, 1)
        frozen = _freeze(sk)

        def boom(*_args, **_kwargs):
            raise RuntimeError('boom')

        monkeypatch.setattr(sk, 'line', boom)
        with pytest.raises(RuntimeError, match='boom'):
            sk.trim(target, (3 * meter, 0 * meter))
        assert _freeze(sk) == frozen

    def test_referenced_endpoint_is_kept(self):
        """A trimmed-away end stays when something still names it.

        ``fixed_point`` keeps it, and so does another line that still
        uses the point. The sketch origin stays when the trim removes
        the end that was the origin and nothing else names it. An
        end that nothing references is deleted; the crossing tests
        pin that, and this one pins the keep.
        """
        sk = _sketch()
        start = _at(sk, 0, 0, name='A')
        target = sk.line(start, _at(sk, 10, 0))
        cutter = _segment(sk, 4, -1, 4, 1)
        fixed = sk.fixed_point(start)
        sk.constrain(fixed)
        (piece,) = sk.trim(target, (1 * meter, 0 * meter))
        assert start in sk._points.values()
        assert start in sk.entities
        assert piece.start is not start
        assert any(expr is fixed for expr in sk.constraints)
        assert any(
            expr.kind == 'on_curve' and expr.lhs is piece.start and expr.rhs is cutter
            for expr in sk.constraints
        )
        assert not any(expr.kind == 'coincident' for expr in sk.constraints)

        shared = _sketch()
        corner = _at(shared, 0, 0, name='A')
        target = shared.line(corner, _at(shared, 10, 0))
        other = shared.line(corner, _at(shared, 0, 3))
        _segment(shared, 4, -1, 4, 1)
        shared.trim(target, (1 * meter, 0 * meter))
        assert corner in shared._points.values()
        assert other.start is corner

        origin_sk = _sketch()
        target = origin_sk.line(origin_sk.origin, _at(origin_sk, 10, 0))
        _segment(origin_sk, 4, -1, 4, 1)
        (piece,) = origin_sk.trim(target, (1 * meter, 0 * meter))
        assert origin_sk.origin in origin_sk._points.values()
        assert origin_sk.origin in origin_sk.entities
        assert piece.start is not origin_sk.origin
        assert piece.end is not origin_sk.origin


class TestProfileAfterCircleTrim:
    def test_an_arc_left_by_a_circle_trim_is_a_profile_kind(self):
        """Trimming the only circle leaves one arc, and that kind is a profile.

        ``_require_profile`` checks entity kind, not whether the arc
        closes. A closed arc loop builds. An open arc is accepted here
        and refused at export as an open loop.
        """
        sk = Sketch(name='only-circle')
        circle = sk.circle(_at(sk, 0, 0), 10 * meter)
        sk.arc(
            _at(sk, 14, 0), 6 * meter,
            (-math.pi) * radian, (2 * math.pi - 1e-3) * radian,
        )
        (arc,) = sk.trim(circle, (0 * meter, 10 * meter))
        assert isinstance(arc, SketchArc)
        assert sk._circles == {}
        assert sk._lines == {}
        assert Part._require_profile(
            Part, sk, _method='extrude', _arg_name='sketch') is sk


class TestParallelSine:
    def test_scale_free_parallel_test(self):
        parallel = _sketch()
        target = parallel.line(_at(parallel, 0, 0), _at(parallel, 1, 0))
        parallel.line(_at(parallel, 0.2, 0), _at(parallel, 1.2, 1e-13))
        _assert_unchanged(parallel, target, (0.5 * meter, 0 * meter), 'no_intersection')

        crossing = _sketch()
        target = crossing.line(_at(crossing, 0, 0), _at(crossing, 1, 0))
        crossing.line(_at(crossing, 0.2, -1e-6), _at(crossing, 1.2, 1e-6))
        (piece,) = crossing.trim(target, (0.1 * meter, 0 * meter))
        assert piece.start.x == pytest.approx(0.7, abs=1e-6)
