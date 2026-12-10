"""Kernel extend: plan_extend and Sketch.extend."""

import math

import pytest

from kenforma.sketch import ExtendError, Sketch, plan_extend
from kenforma.sketch._base import ConstraintExpr
from kenforma.sketch._fates import _KNOWN
from kenforma.units import inch, meter, radian


def _sketch():
    return Sketch(name='extend')


def _at(sk, x, y, name=None):
    return sk.point(x * meter, y * meter, name=name)


class TestExtendLine:
    def test_grows_the_near_end_to_an_infinite_line(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0, name='A'), _at(sk, 0.5, 0, name='B'), name='L')
        wall = sk.line(_at(sk, 1, -1), _at(sk, 1, 1), name='W')
        created = sk.extend(line, (0.4 * meter, 0 * meter))
        assert created.name == 'L'
        assert created is not line
        assert created.id != line.id
        assert abs(created.end.x - 1.0) < 1e-9
        assert abs(created.end.y) < 1e-9
        assert created.start is line.start
        assert wall.end.x == pytest.approx(1.0)

    def test_the_far_end_does_not_move(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
        sk.line(_at(sk, 1, -1), _at(sk, 1, 1))
        created = sk.extend(line, (0.4 * meter, 0 * meter))
        assert created.start.x == pytest.approx(0.0)
        assert created.start.y == pytest.approx(0.0)

    def test_line_circle_lands_on_the_near_crossing(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
        sk.circle(_at(sk, 3, 0), 1 * meter, name='C')
        created = sk.extend(line, (0.4 * meter, 0 * meter))
        assert created.end.x == pytest.approx(2.0)
        assert created.end.y == pytest.approx(0.0)

    def test_a_finite_line_that_stops_short_still_extends(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
        sk.line(_at(sk, 1, 0.2), _at(sk, 1, 1), name='W')
        created = sk.extend(line, (0.4 * meter, 0 * meter))
        assert created.end.x == pytest.approx(1.0)
        assert created.end.y == pytest.approx(0.0)

    def test_parallel_lines_write_nothing(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 1, 0), name='L')
        sk.line(_at(sk, 0, 1), _at(sk, 1, 1), name='P')
        before = [entity.id for entity in sk.entities]
        with pytest.raises(ExtendError) as caught:
            sk.extend(line, (0.8 * meter, 0 * meter))
        assert caught.value.code == 'parallel'
        assert caught.value.args[0] == (
            "Those lines are parallel, so this one can't extend to the other."
        )
        assert [entity.id for entity in sk.entities] == before

    def test_already_meeting_does_not_take_the_next_hit(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 1, 0), name='L')
        sk.line(_at(sk, 1, -1), _at(sk, 1, 1), name='W')
        sk.line(_at(sk, 2, -1), _at(sk, 2, 1), name='Far')
        with pytest.raises(ExtendError) as caught:
            sk.extend(line, (0.8 * meter, 0 * meter))
        assert caught.value.code == 'already_meeting'
        assert line.end.x == pytest.approx(1.0)

    def test_no_intersection_message(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 1, 0), name='L')
        with pytest.raises(ExtendError) as caught:
            sk.extend(line, (0.8 * meter, 0 * meter))
        assert caught.value.code == 'no_intersection'
        assert caught.value.args[0] == (
            "That line doesn't reach anything to extend to."
        )

    def test_a_circle_has_no_end(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 1 * meter, name='C')
        with pytest.raises(ExtendError) as caught:
            sk.extend(circle, (1 * meter, 0 * meter))
        assert caught.value.code == 'no_end'
        assert caught.value.args[0] == "A circle has no end to extend."

    def test_an_ellipse_polyline_or_curve_cannot_be_extended(self):
        sk = _sketch()
        centre = _at(sk, 0, 0)
        ellipse = sk.ellipse(centre, 1 * meter, 0.5 * meter)
        polyline = sk.polyline([
            (0 * meter, 0 * meter),
            (1 * meter, 0 * meter),
            (1 * meter, 1 * meter),
        ])
        curve = sk.curve_explicit(lambda x: 0.0, (0.0, 1.0), name='wave')
        before = [entity.id for entity in sk.entities]
        for target in (ellipse, polyline, curve):
            with pytest.raises(ExtendError) as caught:
                sk.extend(target, (0.5 * meter, 0 * meter))
            assert caught.value.code == 'unsupported_kind'
            assert caught.value.args[0] == "That curve can't be extended."
        assert [entity.id for entity in sk.entities] == before

    def test_an_arc_that_misses_the_crossing_is_not_a_hit(self):
        """A finite arc is a boundary only on its stroke, not its circle."""
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
        centre = _at(sk, 2, 0, name='O')
        sk.arc(centre, 1 * meter, (math.pi / 2) * radian, 0.4 * radian, name='A')
        before = [entity.id for entity in sk.entities]
        with pytest.raises(ExtendError) as caught:
            sk.extend(line, (0.4 * meter, 0 * meter))
        assert caught.value.code == 'no_intersection'
        assert [entity.id for entity in sk.entities] == before

    def test_planning_does_not_write(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
        sk.line(_at(sk, 1, -1), _at(sk, 1, 1))
        plan = plan_extend(sk, line, (0.4 * meter, 0 * meter))
        assert plan.removed is line
        assert line in sk.entities
        assert abs(line.end.x - 0.5) < 1e-9


class TestExtendArc:
    def test_ccw_grows_forward(self):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(centre, 1 * meter, 0 * radian, math.pi / 2 * radian, name='A')
        sk.line(_at(sk, -1, -2), _at(sk, -1, 2), name='Left')
        created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
        assert created.center is centre
        assert float(created.sweep_angle) == pytest.approx(math.pi)

    def test_extend_then_solve_keeps_the_extended_arc(self):
        """Dropping arc_length on extend must not pull the arc back."""
        from kenforma.solver import ConstraintSolver, SolverConfig

        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(
            centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A',
        )
        sk.line(_at(sk, -1, -2), _at(sk, -1, 2), name='W')
        sk.constrain(sk.arc_length(arc) == (math.pi / 2) * meter)
        created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
        assert float(created.sweep_angle) == pytest.approx(math.pi)
        assert all(expr.kind != 'arc_length' for expr in sk.constraints)
        sk.constrain(
            sk.fixed_point(centre),
            sk.radius(created) == 1 * meter,
        )
        result = ConstraintSolver(SolverConfig(
            tol=1e-8, max_iter=2000, verbose=False, sympy_simplify=True,
            hierarchical=False,
        )).solve(sk)
        assert result.converged, result.summary()
        sx, sy = result.positions[created.start.name]
        ex, ey = result.positions[created.end.name]
        ox, oy = result.positions['O']
        vx, vy = sx - ox, sy - oy
        wx, wy = ex - ox, ey - oy
        raw = math.atan2(vx * wy - vy * wx, vx * wx + vy * wy)
        sweep = raw + 2.0 * math.pi if raw <= 0.0 else raw
        assert sweep == pytest.approx(math.pi, abs=1e-6)

    def test_cw_keeps_a_negative_sweep(self):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(
            centre, 1 * meter, math.pi / 2 * radian, -math.pi / 2 * radian, name='A',
        )
        sk.line(_at(sk, -2, -1), _at(sk, 2, -1))
        created = sk.extend(arc, (0.9 * meter, 0.1 * meter))
        assert float(created.sweep_angle) < 0
        assert abs(float(created.sweep_angle)) == pytest.approx(math.pi)

    def test_full_circle_writes_nothing(self):
        sk = _sketch()
        centre = _at(sk, 0, 0)
        sweep = 2 * math.pi - 0.002
        arc = sk.arc(centre, 1 * meter, 0 * radian, sweep * radian, name='A')
        past = sweep + 0.01
        sk.line(
            _at(sk, math.cos(past), -2),
            _at(sk, math.cos(past), 2),
        )
        before = float(arc.sweep_angle)
        with pytest.raises(ExtendError) as caught:
            sk.extend(arc, (
                math.cos(sweep - 0.0004) * meter,
                math.sin(sweep - 0.0004) * meter,
            ))
        assert caught.value.code == 'full_circle'
        assert caught.value.args[0] == (
            "That extend would close the arc into a circle."
        )
        assert float(arc.sweep_angle) == pytest.approx(before)

    def test_inch_fixture_matches_the_spec(self):
        sk = _sketch()
        line = sk.line(
            sk.point(0 * inch, 0 * inch),
            sk.point(0.5 * inch, 0 * inch),
            name='L',
        )
        sk.line(
            sk.point(1 * inch, -1 * inch),
            sk.point(1 * inch, 1 * inch),
        )
        created = sk.extend(line, (0.4 * inch, 0 * inch))
        assert created.end.x == pytest.approx(0.0254)
        assert created.end.y == pytest.approx(0.0)

    def test_extends_to_a_finite_arc(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
        centre = _at(sk, 2, 0, name='O')
        sk.arc(centre, 1 * meter, (math.pi - 0.4) * radian, 0.8 * radian, name='A')
        created = sk.extend(line, (0.4 * meter, 0 * meter))
        assert created.end.x == pytest.approx(1.0)
        assert created.end.y == pytest.approx(0.0)

    def test_a_collinear_segment_out_of_reach_is_not_already_meeting(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.01, 0), name='L')
        sk.line(_at(sk, 0.02, -0.01), _at(sk, 0.02, 0.01), name='W')
        sk.line(_at(sk, 0.03, 0), _at(sk, 0.04, 0), name='Far')
        created = sk.extend(line, (0.009 * meter, 0 * meter))
        assert created.end.x == pytest.approx(0.02)
        assert created.end.y == pytest.approx(0.0)

    def test_a_collinear_segment_that_contains_the_end_still_meets(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.01, 0), name='L')
        sk.line(_at(sk, 0.01, 0), _at(sk, 0.02, 0), name='On')
        sk.line(_at(sk, 0.03, -0.01), _at(sk, 0.03, 0.01), name='W')
        with pytest.raises(ExtendError) as caught:
            sk.extend(line, (0.009 * meter, 0 * meter))
        assert caught.value.code == 'already_meeting'
        assert caught.value.args[0] == "That end already meets the other curve."
        assert line.end.x == pytest.approx(0.01)

    def test_an_end_inside_an_overlapping_collinear_segment_is_refused(self):
        """Lead S2: 10 mm end inside a 5–15 mm collinear segment."""
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 0.01, 0), name='L')
        sk.line(_at(sk, 0.005, 0), _at(sk, 0.015, 0), name='Over')
        sk.line(_at(sk, 0.03, -0.01), _at(sk, 0.03, 0.01), name='W')
        ids = [entity.id for entity in sk.entities]
        with pytest.raises(ExtendError) as caught:
            sk.extend(line, (0.009 * meter, 0 * meter))
        assert caught.value.code == 'already_meeting'
        assert caught.value.args[0] == "That end already meets the other curve."
        assert [entity.id for entity in sk.entities] == ids
        assert line.end.x == pytest.approx(0.01)

    def test_extend_keeps_the_line_at_its_index(self):
        sk = _sketch()
        first = sk.line(_at(sk, 0, 0), _at(sk, 1, 0), name='S1')
        sk.line(_at(sk, 1, 0), _at(sk, 1, 1), name='S2')
        sk.line(_at(sk, -1, -1), _at(sk, -1, 1), name='W')
        sk.extend(first, (0.2 * meter, 0 * meter))
        assert list(sk._lines)[:2] == ['S1', 'S2']


_EXTEND_ON_LINE = {
    'coincident': 'kept_on_old_end',
    'horizontal': 'reanchored',
    'vertical': 'reanchored',
    'length': 'dropped',
    'path_length': 'dropped',
    'distance': 'dropped',
    'angle': 'reanchored',
    'radius': 'reanchored',
    'arc_length': 'dropped',
    'parallel': 'reanchored',
    'perpendicular': 'reanchored',
    'equal': 'dropped',
    'equal_angle': 'reanchored',
    'equal_point_line_distance': 'reanchored',
    'length_ratio': 'dropped',
    'length_difference': 'dropped',
    'merge': 'kept_on_old_end',
    'equal_curve_length': 'dropped',
    'curvature': 'reanchored',
    'fixed_point': 'kept_on_old_end',
    'midpoint': 'dropped',
    'concentric': 'reanchored',
    'symmetric': 'reanchored',
    'horizontally_symmetric': 'kept_on_old_end',
    'vertically_symmetric': 'kept_on_old_end',
    'tangent': 'reanchored',
    'on_curve': 'followed',
    'above': 'kept_on_old_end',
    'left_of': 'kept_on_old_end',
    'taller': 'dropped',
    'inside': 'reanchored',
    'centered': 'dropped',
}

_ON_MOVED = {
    'coincident', 'merge', 'fixed_point', 'horizontally_symmetric',
    'vertically_symmetric', 'above', 'left_of',
}


@pytest.mark.parametrize('kind', sorted(_KNOWN))
def test_extend_line_fate_for_each_kind(kind):
    sk = _sketch()
    start = _at(sk, 0, 0, name='A')
    end = _at(sk, 1, 0, name='B')
    line = sk.line(start, end, name='L')
    sk.line(_at(sk, 2, -1), _at(sk, 2, 1), name='W')
    subject = end if kind in _ON_MOVED else line
    expr = ConstraintExpr(kind=kind, lhs=subject)
    sk._constraints.append(expr)
    plan = plan_extend(sk, line, (0.8 * meter, 0 * meter))
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == _EXTEND_ON_LINE[kind]
    assert any(
        item.kind == 'on_curve' and item.action == 'added'
        for item in plan.fates
    )
    sk.extend(line, (0.8 * meter, 0 * meter))
    applied = next(item for item in sk.constraint_report if item.source is expr)
    assert applied.action == _EXTEND_ON_LINE[kind]
    held = {id(item) for item in sk.constraints}
    if applied.action == 'dropped':
        assert id(expr) not in held
        assert applied.results == ()
    else:
        assert applied.results
        assert id(applied.results[0]) in held


def _quarter(sk, name='A'):
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name=name)
    return centre, arc


def test_ccw_arc_extends_to_a_finite_arc_and_to_a_circle():
    def boundary(kind):
        sk = _sketch()
        _centre, arc = _quarter(sk)
        other = _at(sk, -2, 0, name='P')
        if kind == 'arc':
            sk.arc(other, 1 * meter, -0.4 * radian, 0.8 * radian, name='B')
        else:
            sk.circle(other, 1 * meter, name='C')
        created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
        assert float(created.start_angle) == pytest.approx(0.0)
        assert float(created.sweep_angle) == pytest.approx(math.pi)
    boundary('arc')
    boundary('circle')


def test_cw_arc_grows_backward_to_an_arc_and_to_a_circle():
    def grow(kind):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(
            centre, 1 * meter, (math.pi / 2) * radian,
            (-math.pi / 2) * radian, name='A',
        )
        other = _at(sk, -2, 0, name='P')
        if kind == 'arc':
            sk.arc(other, 1 * meter, -0.4 * radian, 0.8 * radian, name='B')
        else:
            sk.circle(other, 1 * meter, name='C')
        created = sk.extend(arc, (0.05 * meter, 0.99 * meter))
        assert float(created.sweep_angle) < 0
        assert float(created.start_angle) == pytest.approx(math.pi)
        assert float(created.sweep_angle) == pytest.approx(-math.pi)
    grow('arc')
    grow('circle')


def test_an_arc_end_already_on_a_boundary_does_not_grow():
    sk = _sketch()
    _centre, arc = _quarter(sk)
    sk.line(_at(sk, 0, -1), _at(sk, 0, 2), name='W')
    before = float(arc.sweep_angle)
    with pytest.raises(ExtendError) as caught:
        sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert caught.value.code == 'already_meeting'
    assert float(arc.sweep_angle) == pytest.approx(before)


def test_a_cocircular_arc_stops_the_extend():
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A')
    sk.arc(centre, 1 * meter, math.pi * radian, (math.pi / 2) * radian, name='B')
    created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert float(created.start_angle) == pytest.approx(0.0)
    assert float(created.sweep_angle) == pytest.approx(math.pi)


def test_a_cocircular_arc_beats_a_farther_crossing():
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A')
    sk.arc(centre, 1 * meter, math.pi * radian, (math.pi / 2) * radian, name='B')
    angle = 5 * math.pi / 4
    sk.line(
        _at(sk, 2 * math.cos(angle), 2 * math.sin(angle)),
        _at(sk, -2 * math.cos(angle), -2 * math.sin(angle)),
    )
    created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert float(created.sweep_angle) == pytest.approx(math.pi)
    assert float(created.sweep_angle) != pytest.approx(angle)


def test_a_radius_gap_of_1e_8_m_still_stops_on_the_sibling():
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A')
    sk.arc(
        centre, (1.0 + 1e-8) * meter, math.pi * radian,
        (math.pi / 2) * radian, name='B')
    angle = 5 * math.pi / 4
    sk.line(
        _at(sk, 2 * math.cos(angle), 2 * math.sin(angle)),
        _at(sk, -2 * math.cos(angle), -2 * math.sin(angle)),
    )
    created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert float(created.sweep_angle) == pytest.approx(math.pi)


def _offset_sibling(sk, dx, dy):
    """Arc A at 0..90° and sibling B at 180..270°, B's centre shifted."""
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A')
    other = _at(sk, dx, dy, name='Q')
    sk.arc(other, 1 * meter, math.pi * radian, (math.pi / 2) * radian, name='B')
    angle = 5 * math.pi / 4
    sk.line(
        _at(sk, 2 * math.cos(angle), 2 * math.sin(angle)),
        _at(sk, -2 * math.cos(angle), -2 * math.sin(angle)),
    )
    return arc


def test_a_centre_offset_of_1e_8_m_in_x_still_stops_on_the_sibling():
    sk = _sketch()
    arc = _offset_sibling(sk, 1e-8, 0.0)
    created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert float(created.sweep_angle) == pytest.approx(math.pi)


def test_a_centre_offset_of_1e_8_m_diagonally_still_stops_on_the_sibling():
    sk = _sketch()
    arc = _offset_sibling(sk, 1e-8, 1e-8)
    created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert float(created.sweep_angle) == pytest.approx(math.pi)


def test_a_concentric_arc_does_not_stop_the_extend():
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A')
    sk.arc(
        centre, (1.0 + 1e-3) * meter, math.pi * radian,
        (math.pi / 2) * radian, name='B')
    angle = 5 * math.pi / 4
    sk.line(
        _at(sk, 2 * math.cos(angle), 2 * math.sin(angle)),
        _at(sk, -2 * math.cos(angle), -2 * math.sin(angle)),
    )
    created = sk.extend(arc, (0.1 * meter, 0.9 * meter))
    assert float(created.sweep_angle) == pytest.approx(angle)
    assert float(created.sweep_angle) != pytest.approx(math.pi)


def test_extend_reanchors_horizontal_on_a_construction_wrapper():
    from kenforma.sketch._base import SketchEntity

    sk = _sketch()
    line = sk.line(_at(sk, 0, 0, name='A'), _at(sk, 0.5, 0, name='B'), name='L')
    wrapper = sk.construction(line, name='CL')
    expr = sk.horizontal(wrapper)
    sk.constrain(expr)
    point = _at(sk, 0, 1, name='P')
    distance = sk.distance(wrapper, point) == 1 * meter
    sk.constrain(distance)
    sk.line(_at(sk, 1, -1), _at(sk, 1, 1), name='W')
    created = sk.extend(line, (0.4 * meter, 0 * meter))
    fate = next(item for item in sk.constraint_report if item.source is expr)
    assert fate.action == 'reanchored'
    dropped = next(item for item in sk.constraint_report if item.source is distance)
    assert dropped.action == 'dropped'
    assert fate.results
    assert fate.results[0].lhs is not wrapper
    assert fate.results[0].lhs.underlying is created
    live = set(sk.entities)
    for constraint in sk.constraints:
        for value in (constraint.lhs, constraint.rhs, *constraint.params.values()):
            if isinstance(value, SketchEntity):
                assert value in live


def test_extend_keeps_the_name_keepers_color_index():
    sk = _sketch()
    line = sk.line(_at(sk, 0, 0), _at(sk, 0.5, 0), name='L')
    sk.line(_at(sk, 1, -1), _at(sk, 1, 1))
    key = (line.name, line.entity_type)
    index = sk._registry._registry[key][0]
    created = sk.extend(line, (0.4 * meter, 0 * meter))
    assert sk._registry._registry[(created.name, created.entity_type)][0] == index


def test_symmetric_on_the_moved_end_stays_on_that_end():
    sk = _sketch()
    line = sk.line(_at(sk, 0, 0, name='A'), _at(sk, 0.5, 0, name='B'), name='L')
    other = _at(sk, 0, 1, name='P')
    about = sk.line(_at(sk, -1, -1), _at(sk, -1, 1), name='M')
    expr = sk.symmetric(line.end, other, about=about)
    sk.constrain(expr)
    sk.line(_at(sk, 1, -1), _at(sk, 1, 1), name='W')
    sk.extend(line, (0.4 * meter, 0 * meter))
    fate = next(item for item in sk.constraint_report if item.source is expr)
    assert fate.action == 'kept_on_old_end'
    assert expr.lhs is line.end


def test_trim_does_not_cut_on_a_cocircular_sibling():
    """Main leaves a co-circular sibling as not a cutter. Extend stops on it."""
    from kenforma.sketch import TrimError

    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    first = sk.arc(centre, 1 * meter, 0 * radian, math.pi * radian, name='A')
    sk.arc(centre, 1 * meter, math.pi * radian, math.pi * radian, name='B')
    with pytest.raises(TrimError) as caught:
        sk.trim(first, (0 * meter, 1 * meter))
    assert caught.value.code == 'no_intersection'


_EXTEND_ON_ARC = {
    'coincident': 'kept',
    'horizontal': 'reanchored',
    'vertical': 'reanchored',
    'length': 'dropped',
    'path_length': 'dropped',
    'distance': 'dropped',
    'angle': 'reanchored',
    'radius': 'reanchored',
    'arc_length': 'dropped',
    'parallel': 'reanchored',
    'perpendicular': 'reanchored',
    'equal': 'reanchored',
    'equal_angle': 'reanchored',
    'equal_point_line_distance': 'reanchored',
    'length_ratio': 'dropped',
    'length_difference': 'dropped',
    'merge': 'kept',
    'equal_curve_length': 'dropped',
    'curvature': 'reanchored',
    'fixed_point': 'kept',
    'midpoint': 'reanchored',
    'concentric': 'reanchored',
    'symmetric': 'reanchored',
    'horizontally_symmetric': 'kept',
    'vertically_symmetric': 'kept',
    'tangent': 'reanchored',
    'on_curve': 'followed',
    'above': 'kept',
    'left_of': 'kept',
    'taller': 'reanchored',
    'inside': 'reanchored',
    'centered': 'reanchored',
}

_ARC_POINT = {
    'coincident', 'merge', 'fixed_point', 'horizontally_symmetric',
    'vertically_symmetric', 'above', 'left_of',
}


@pytest.mark.parametrize('kind', sorted(_KNOWN))
def test_extend_arc_fate_for_each_kind(kind):
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 1 * meter, 0 * radian, (math.pi / 2) * radian, name='A')
    sk.line(_at(sk, -1, -2), _at(sk, -1, 2), name='W')
    subject = centre if kind in _ARC_POINT else arc
    expr = ConstraintExpr(kind=kind, lhs=subject)
    sk._constraints.append(expr)
    plan = plan_extend(sk, arc, (0.1 * meter, 0.9 * meter))
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == _EXTEND_ON_ARC[kind]
    assert not any(
        item.kind == 'on_curve' and item.action == 'added' for item in plan.fates
    )
    sk.extend(arc, (0.1 * meter, 0.9 * meter))
    applied = next(item for item in sk.constraint_report if item.source is expr)
    assert applied.action == _EXTEND_ON_ARC[kind]
    held = {id(item) for item in sk.constraints}
    if applied.action == 'dropped':
        assert id(expr) not in held
    else:
        assert applied.results
        assert id(applied.results[0]) in held
