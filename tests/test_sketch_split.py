"""Kernel split: plan_split and Sketch.split."""

import math

import pytest

from kenforma.sketch import Sketch, SplitError, plan_split
from kenforma.sketch._base import ConstraintExpr
from kenforma.sketch._fates import _KNOWN
from kenforma.solver import entity_dof
from kenforma.solver.config import ConstraintSystemStatus
from kenforma.units import meter, mm, radian


def _sketch():
    return Sketch(name='split')


def _at(sk, x, y, name=None):
    return sk.point(x * mm, y * mm, name=name)


class TestSplitLine:
    def test_an_interior_point_breaks_the_span(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0, name='A'), _at(sk, 6, 0, name='B'), name='L')
        start, end = line.start, line.end
        created = sk.split(line, (2 * mm, 0 * mm))
        assert len(created) == 2
        first, second = created
        assert first.name == 'L'
        assert first is not line
        assert first.id != line.id
        assert first.start is start
        assert second.end is end
        assert first.end is second.start
        assert first.end.x == pytest.approx(0.002)
        assert second.start.x == pytest.approx(0.002)

    def test_planning_does_not_write(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
        plan = plan_split(sk, line, (2 * mm, 0 * mm))
        assert plan.removed is line
        assert line in sk.entities

    def test_an_endpoint_is_not_interior(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
        with pytest.raises(SplitError) as caught:
            sk.split(line, (0 * mm, 0 * mm))
        assert caught.value.code == 'not_interior'
        assert caught.value.args[0] == (
            "That click is on an end, not a point to split at."
        )
        assert line in sk.entities

    def test_a_one_micrometre_piece_is_interior(self):
        """1 µm from an end is interior. The kernel does not raise that floor."""
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0, name='A'), _at(sk, 6, 0, name='B'), name='L')
        first, second = sk.split(line, (1e-6 * meter, 0 * meter))
        assert first.end.x == pytest.approx(1e-6)
        assert second.start.x == pytest.approx(1e-6)
        assert first.end is second.start

    def test_a_pick_off_the_stroke_still_splits_at_the_projection(self):
        sk = _sketch()
        line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
        first, second = sk.split(line, (2 * mm, 4 * mm))
        assert first.end.x == pytest.approx(0.002)
        assert first.end.y == pytest.approx(0.0)

    def test_split_length_carry_is_underconstrained(self):
        sk = _sketch()
        a = _at(sk, 0, 0, name='a')
        b = _at(sk, 60, 0, name='b')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.length(line) == 60 * mm,
        )
        before = entity_dof(sk)
        assert before.fully_defined
        assert before.status == ConstraintSystemStatus.WELL_CONSTRAINED
        first, second = sk.split(line, (20 * mm, 0 * mm))
        report = entity_dof(sk)
        assert report.total_dof == 1
        assert report.status == ConstraintSystemStatus.UNDERCONSTRAINED
        assert report[first.end].dof == 1
        assert report[b].dof == 0
        kinds = [expr.kind for expr in sk.constraints]
        assert 'length' not in kinds
        assert any(
            expr.kind == 'distance' and expr.lhs is a and expr.rhs is b
            for expr in sk.constraints
        )
        assert any(
            expr.kind == 'horizontal' and expr.lhs is first
            for expr in sk.constraints
        )
        assert not any(
            expr.kind == 'horizontal' and expr.lhs is second
            for expr in sk.constraints
        )
        assert any(
            expr.kind == 'parallel' and expr.lhs is first and expr.rhs is second
            for expr in sk.constraints
        )

    def test_horizontal_on_both_plus_parallel_is_overconstrained(self):
        sk = _sketch()
        a = _at(sk, 0, 0, name='a')
        b = _at(sk, 60, 0, name='b')
        m = _at(sk, 20, 0, name='m')
        first = sk.line(a, m, name='L')
        second = sk.line(m, b, name='A0')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(first),
            sk.horizontal(second),
            sk.parallel(first, second),
            sk.distance(a, b) == 60 * mm,
        )
        report = entity_dof(sk)
        assert report.status == ConstraintSystemStatus.OVERCONSTRAINED

    def test_both_ends_fixed_kinks_without_parallel(self):
        sk = _sketch()
        a = _at(sk, 0, 0, name='a')
        b = _at(sk, 60, 0, name='b')
        m = _at(sk, 20, 4, name='m')
        first = sk.line(a, m, name='L')
        second = sk.line(m, b, name='A0')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        report = entity_dof(sk)
        assert report.total_dof == 2
        assert report.status == ConstraintSystemStatus.UNDERCONSTRAINED
        assert report[m].dof == 2
        sk.constrain(sk.parallel(first, second))
        tied = entity_dof(sk)
        assert tied.total_dof == 1
        assert tied.status == ConstraintSystemStatus.UNDERCONSTRAINED
        assert tied[m].dof == 1

    def test_split_of_a_fixed_ended_line_adds_parallel(self):
        sk = _sketch()
        a = _at(sk, 0, 0, name='a')
        b = _at(sk, 60, 0, name='b')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        first, second = sk.split(line, (20 * mm, 0 * mm))
        report = entity_dof(sk)
        assert report.total_dof == 1
        assert report.status == ConstraintSystemStatus.UNDERCONSTRAINED
        assert any(
            expr.kind == 'parallel' and {expr.lhs, expr.rhs} == {first, second}
            for expr in sk.constraints
        )


class TestSplitArc:
    def test_a_ccw_arc_keeps_the_sign(self):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(centre, 10 * mm, 0 * radian, math.pi * radian, name='A')
        first, second = sk.split(arc, (0 * mm, 10 * mm))
        assert float(first.sweep_angle) == pytest.approx(math.pi / 2)
        assert float(second.sweep_angle) == pytest.approx(math.pi / 2)
        assert first.center is centre
        assert second.center is centre

    def test_a_cw_arc_stays_clockwise(self):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(centre, 10 * mm, math.pi * radian, -math.pi * radian, name='A')
        first, second = sk.split(arc, (0 * mm, 10 * mm))
        assert float(first.sweep_angle) == pytest.approx(-math.pi / 2)
        assert float(second.sweep_angle) == pytest.approx(-math.pi / 2)

    def test_a_pick_outside_the_sweep_is_not_on_the_curve(self):
        sk = _sketch()
        centre = _at(sk, 0, 0)
        arc = sk.arc(centre, 10 * mm, 0 * radian, math.pi / 2 * radian, name='A')
        with pytest.raises(SplitError) as caught:
            sk.split(arc, (-10 * mm, 0 * mm))
        assert caught.value.code == 'not_on_curve'
        assert caught.value.args[0] == "That click isn't on the curve."

    def test_arc_length_is_dropped_not_reanchored(self):
        """A split must not keep the stale full-span arc_length on a piece."""
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        arc = sk.arc(centre, 10 * mm, 0 * radian, math.pi * radian, name='A')
        dim = sk.arc_length(arc) == 30.0 * mm
        sk.constrain(dim)
        first, second = sk.split(arc, (0 * mm, 10 * mm))
        fate = next(
            item for item in sk.constraint_report if item.source is dim)
        assert fate.action == 'dropped'
        assert fate.results == ()
        assert id(dim) not in {id(expr) for expr in sk.constraints}
        assert all(expr.kind != 'arc_length' for expr in sk.constraints)
        assert first in sk.entities
        assert second in sk.entities


class TestSplitCircle:
    def test_one_point_writes_nothing(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * mm, name='C')
        with pytest.raises(SplitError) as caught:
            sk.split(circle, (10 * mm, 0 * mm))
        assert caught.value.code == 'needs_second_point'
        assert circle in sk.entities

    def test_a_pick_on_the_centre_is_not_on_the_curve(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * mm, name='C')
        with pytest.raises(SplitError) as caught:
            sk.split(circle, (0 * mm, 0 * mm), (10 * mm, 0 * mm))
        assert caught.value.code == 'not_on_curve'
        assert circle in sk.entities

    def test_a_pick_off_the_stroke_still_uses_the_angle(self):
        def piece(a, b):
            sk = _sketch()
            circle = sk.circle(_at(sk, 0, 0), 10 * mm, name='C')
            first, _second = sk.split(circle, a, b)
            return float(first.start_angle), float(first.sweep_angle)

        on = ((10 * mm, 0 * mm), (0 * mm, 10 * mm))
        off = ((20 * mm, 0 * mm), (0 * mm, 20 * mm))
        assert piece(*on) == pytest.approx(piece(*off))

    def test_the_same_angle_twice_has_no_length(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * mm, name='C')
        with pytest.raises(SplitError) as caught:
            sk.split(circle, (10 * mm, 0 * mm), (10 * mm, 0 * mm))
        assert caught.value.code == 'no_length'
        assert caught.value.args[0] == (
            "That edit would leave a curve with no length."
        )
        assert circle in sk.entities

    def test_swapped_arguments_keep_the_same_first_arc(self):
        def piece(a, b):
            sk = _sketch()
            circle = sk.circle(_at(sk, 0, 0), 10 * mm, name='C')
            first, _second = sk.split(circle, a, b)
            return float(first.start_angle), float(first.sweep_angle)

        zero = (10 * mm, 0 * mm)
        quarter = (0 * mm, 10 * mm)
        assert piece(zero, quarter) == pytest.approx(piece(quarter, zero))

    def test_one_hundred_seventy_degrees_starts_a_twenty_degree_arc(self):
        sk = _sketch()
        circle = sk.circle(_at(sk, 0, 0), 10 * mm, name='C')
        a = (10 * math.cos(math.radians(170)) * mm,
             10 * math.sin(math.radians(170)) * mm)
        b = (10 * math.cos(math.radians(-170)) * mm,
             10 * math.sin(math.radians(-170)) * mm)
        first, second = sk.split(circle, a, b)
        assert float(first.sweep_angle) == pytest.approx(math.radians(20))
        assert float(first.sweep_angle) + float(second.sweep_angle) == pytest.approx(
            2 * math.pi,
        )
        assert first.name == 'C'
        assert second.name == 'A0'
        assert circle not in sk.entities
        assert sk._circles == {}

    def test_radius_on_the_name_keeper_is_well_constrained(self):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        circle = sk.circle(centre, 10 * mm, name='C')
        sk.constrain(sk.fixed_point(centre), sk.radius(circle) == 10 * mm)
        before = entity_dof(sk)
        assert before.fully_defined
        assert before.status == ConstraintSystemStatus.WELL_CONSTRAINED
        first, second = sk.split(
            circle, (10 * mm, 0 * mm), (0 * mm, 10 * mm),
        )
        report = entity_dof(sk)
        assert report.total_dof == 0
        assert report.status == ConstraintSystemStatus.WELL_CONSTRAINED
        assert any(expr.kind == 'radius' and expr.lhs is first for expr in sk.constraints)
        assert not any(expr.kind == 'radius' and expr.lhs is second for expr in sk.constraints)
        assert any(
            expr.kind == 'equal' and {expr.lhs, expr.rhs} == {first, second}
            for expr in sk.constraints
        )

    def test_radius_on_both_plus_equal_is_overconstrained(self):
        sk = _sketch()
        centre = _at(sk, 0, 0, name='O')
        first = sk.arc(centre, 10 * mm, 0 * radian, math.pi * radian, name='C')
        second = sk.arc(
            centre, 10 * mm, math.pi * radian, math.pi * radian, name='A0',
        )
        sk.constrain(
            sk.fixed_point(centre),
            sk.radius(first) == 10 * mm,
            sk.radius(second) == 10 * mm,
            sk.equal(first, second),
        )
        report = entity_dof(sk)
        assert report.total_dof == 0
        assert report.status == ConstraintSystemStatus.OVERCONSTRAINED


_LINE_SPLIT = {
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
    'equal': 'dropped',
    'equal_angle': 'reanchored',
    'equal_point_line_distance': 'reanchored',
    'length_ratio': 'dropped',
    'length_difference': 'dropped',
    'merge': 'kept',
    'equal_curve_length': 'dropped',
    'curvature': 'dropped',
    'fixed_point': 'kept',
    'midpoint': 'dropped',
    'concentric': 'reanchored',
    'symmetric': 'reanchored',
    'horizontally_symmetric': 'kept',
    'vertically_symmetric': 'kept',
    'tangent': 'reanchored',
    'on_curve': 'followed',
    'above': 'kept',
    'left_of': 'kept',
    'taller': 'dropped',
    'inside': 'reanchored',
    'centered': 'dropped',
}

_POINT_ATTACHED = {
    'coincident', 'merge', 'fixed_point', 'horizontally_symmetric',
    'vertically_symmetric', 'above', 'left_of',
}


@pytest.mark.parametrize('kind', sorted(_KNOWN))
def test_split_line_fate_for_each_kind(kind):
    sk = _sketch()
    start = _at(sk, 0, 0, name='A')
    end = _at(sk, 6, 0, name='B')
    line = sk.line(start, end, name='L')
    subject = start if kind in _POINT_ATTACHED else line
    expr = ConstraintExpr(kind=kind, lhs=subject)
    sk._constraints.append(expr)
    plan = plan_split(sk, line, (2 * mm, 0 * mm))
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == _LINE_SPLIT[kind]
    assert any(
        item.kind == 'parallel' and item.action == 'added'
        for item in plan.fates
    )
    if kind == 'length':
        assert any(
            item.kind == 'distance' and item.action == 'added'
            for item in plan.fates
        )
    sk.split(line, (2 * mm, 0 * mm))
    applied = next(item for item in sk.constraint_report if item.source is expr)
    assert applied.action == _LINE_SPLIT[kind]
    held = {id(item) for item in sk.constraints}
    if applied.action == 'dropped':
        assert id(expr) not in held
        assert applied.results == ()
    else:
        assert applied.results
        assert id(applied.results[0]) in held
    assert any(
        item.kind == 'parallel' and item.action == 'added'
        and item.results and id(item.results[0]) in held
        for item in sk.constraint_report
    )


def test_split_distance_on_a_surviving_point_is_kept():
    sk = _sketch()
    start = _at(sk, 0, 0, name='A')
    end = _at(sk, 6, 0, name='B')
    line = sk.line(start, end, name='L')
    expr = ConstraintExpr(kind='distance', lhs=start, rhs=end)
    sk._constraints.append(expr)
    plan = plan_split(sk, line, (2 * mm, 0 * mm))
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == 'kept'


def test_an_ellipse_polyline_or_curve_cannot_be_split():
    sk = _sketch()
    centre = _at(sk, 0, 0)
    ellipse = sk.ellipse(centre, 10 * mm, 5 * mm)
    polyline = sk.polyline([
        (0 * mm, 0 * mm), (6 * mm, 0 * mm), (6 * mm, 4 * mm),
    ])
    curve = sk.curve_explicit(lambda x: 0.0, (0.0, 1.0), name='wave')
    before = [entity.id for entity in sk.entities]
    for target in (ellipse, polyline, curve):
        with pytest.raises(SplitError) as caught:
            sk.split(target, (2 * mm, 0 * mm))
        assert caught.value.code == 'unsupported_kind'
        assert caught.value.args[0] == "That curve can't be trimmed or split."
    assert [entity.id for entity in sk.entities] == before


def test_an_unknown_kind_writes_nothing():
    sk = _sketch()
    line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
    sk._constraints.append(ConstraintExpr(kind='not_a_kind', lhs=line))
    with pytest.raises(SplitError) as caught:
        sk.split(line, (2 * mm, 0 * mm))
    assert caught.value.code == 'unreported_constraint'
    assert caught.value.args[0] == (
        "That constraint can't be kept or moved, so nothing was changed."
    )
    assert line in sk.entities


def test_a_construction_wrapper_follows_the_name_keeping_piece():
    from kenforma.sketch._entities_curve import SketchConstruction

    sk = _sketch()
    line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
    wrapper = sk.construction(line, name='CL')
    sk.constrain(sk.horizontal(wrapper))
    first, second = sk.split(line, (2 * mm, 0 * mm))
    born = [
        item for item in sk.entities
        if isinstance(item, SketchConstruction)
    ]
    assert any(item.name == 'CL' and item.underlying is first for item in born)
    assert any(item.underlying is second for item in born)
    keeper = next(item for item in born if item.underlying is first)
    assert any(
        expr.kind == 'horizontal' and expr.lhs is keeper
        for expr in sk.constraints
    )


def test_a_construction_circle_wraps_both_arcs():
    from kenforma.sketch._entities_curve import SketchConstruction

    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    circle = sk.circle(centre, 10 * mm, name='C')
    sk.construction(circle, name='CL')
    first, second = sk.split(
        circle, (10 * mm, 0 * mm), (0 * mm, 10 * mm),
    )
    born = [
        item for item in sk.entities
        if isinstance(item, SketchConstruction)
    ]
    assert {item.underlying for item in born} == {first, second}
    assert any(item.name == 'CL' and item.underlying is first for item in born)


def test_split_advances_the_line_counter_and_keeps_the_line_prefix():
    sk = _sketch()
    line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0))
    assert line.name == 'L0'
    first, second = sk.split(line, (2 * mm, 0 * mm))
    assert first.name == 'L0'
    assert second.name == 'L1'
    assert sk.line(_at(sk, 0, 1), _at(sk, 1, 1)).name == 'L2'
    assert sk.arc(_at(sk, 0, 2), 1 * mm, 0 * radian, 1 * radian).name == 'A0'


def test_split_advances_the_arc_counter():
    sk = _sketch()
    centre = _at(sk, 0, 0)
    arc = sk.arc(centre, 10 * mm, 0 * radian, math.pi * radian)
    assert arc.name == 'A0'
    first, second = sk.split(arc, (0 * mm, 10 * mm))
    assert first.name == 'A0'
    assert second.name == 'A1'
    assert sk.arc(centre, 4 * mm, 0 * radian, 1 * radian).name == 'A2'


def test_name_collision_writes_nothing():
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    circle = sk.circle(centre, 10 * mm, name='C')
    sk.arc(centre, 4 * mm, 0 * radian, math.pi * radian, name='C')
    before = [entity.id for entity in sk.entities]
    counters = dict(sk._counters)
    constraints = list(sk.constraints)
    with pytest.raises(SplitError) as caught:
        sk.split(circle, (10 * mm, 0 * mm), (0 * mm, 10 * mm))
    assert caught.value.code == 'name_collision'
    assert caught.value.args[0] == (
        "That name is already used, so nothing was changed."
    )
    assert [entity.id for entity in sk.entities] == before
    assert dict(sk._counters) == counters
    assert list(sk.constraints) == constraints
    assert circle in sk.entities


def test_splitting_the_first_side_keeps_side_0():
    """Element N of the closed walk is side_N. Splitting S1 adds one face."""
    from kenforma.geometry._propagation import _walk_closed_line_chain

    sk = _sketch()
    a = _at(sk, 0, 0, name='A')
    b = _at(sk, 40, 0, name='B')
    c = _at(sk, 40, 40, name='C')
    d = _at(sk, 0, 40, name='D')
    s1 = sk.line(a, b, name='S1')
    sk.line(b, c, name='S2')
    sk.line(c, d, name='S3')
    sk.line(d, a, name='S4')
    assert _walk_closed_line_chain(sk._lines) == ['S1', 'S2', 'S3', 'S4']
    _first, second = sk.split(s1, (20 * mm, 0 * mm))
    assert _walk_closed_line_chain(sk._lines) == [
        'S1', second.name, 'S2', 'S3', 'S4',
    ]


def _touching_arc_loop(order):
    from kenforma.part import Part

    part = Part(name='plate')

    def draw(sk):
        sk.line(
            sk.point(0 * mm, 0 * mm, name='A'),
            sk.point(40 * mm, 0 * mm, name='Bpt'),
            name='L1',
        )
        centre = sk.point(20 * mm, 20 * mm, name='O')
        beside = sk.point(25 * mm, 30 * mm, name='P')
        made = {
            'C': lambda: sk.arc(
                centre, 5 * mm, 0 * radian, (math.pi / 2) * radian, name='C'),
            'A0': lambda: sk.arc(
                centre, 5 * mm, (math.pi / 2) * radian,
                (3 * math.pi / 2) * radian, name='A0'),
            'B': lambda: sk.arc(
                beside, 10 * mm, (-math.pi / 2) * radian,
                (math.pi / 2) * radian, name='B'),
        }
        for name in order:
            made[name]()
        return sk

    sketch = part.sketch(part.XY_plane, name='plate')(draw)()
    return part, sketch


@pytest.mark.parametrize('order', [('B', 'C', 'A0'), ('C', 'A0', 'B')])
def test_an_arc_loop_beside_a_line_is_a_profile(order):
    part, sketch = _touching_arc_loop(order)
    assert part._require_profile(
        sketch, _method='Part.extrude', _arg_name='sketch') is sketch


def test_construction_semicircles_beside_a_square_are_not_a_loop():
    from kenforma.part import Part

    part = Part(name='plate')

    def draw(sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(40 * mm, 0 * mm, name='B')
        c = sk.point(40 * mm, 40 * mm, name='Cpt')
        d = sk.point(0 * mm, 40 * mm, name='D')
        sk.line(a, b, name='S1')
        sk.line(b, c, name='S2')
        sk.line(c, d, name='S3')
        sk.line(d, a, name='S4')
        centre = sk.point(60 * mm, 20 * mm, name='O')
        first = sk.arc(centre, 10 * mm, 0 * radian, math.pi * radian, name='K1')
        second = sk.arc(
            centre, 10 * mm, math.pi * radian, math.pi * radian, name='K2')
        sk.construction(first, name='CK1')
        sk.construction(second, name='CK2')
        return sk

    sketch = part.sketch(part.XY_plane, name='plate')(draw)()
    assert part._require_profile(
        sketch, _method='Part.extrude', _arg_name='sketch') is sketch


_ARC_POINT = {
    'coincident', 'merge', 'fixed_point', 'horizontally_symmetric',
    'vertically_symmetric', 'above', 'left_of',
}

_ARC_SPLIT = {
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


def _arc_kind_sketch(kind, circle=False):
    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    if circle:
        target = sk.circle(centre, 10 * mm, name='C')
    else:
        target = sk.arc(
            centre, 10 * mm, 0 * radian, math.pi * radian, name='A')
    subject = centre if kind in _ARC_POINT else target
    expr = ConstraintExpr(kind=kind, lhs=subject)
    sk._constraints.append(expr)
    return sk, target, expr


@pytest.mark.parametrize('kind', sorted(_KNOWN))
def test_split_arc_fate_for_each_kind(kind):
    sk, arc, expr = _arc_kind_sketch(kind)
    plan = plan_split(sk, arc, (0 * mm, 10 * mm))
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == _ARC_SPLIT[kind]
    assert any(item.kind == 'equal' and item.action == 'added' for item in plan.fates)
    first, second = sk.split(arc, (0 * mm, 10 * mm))
    applied = next(item for item in sk.constraint_report if item.source is expr)
    assert applied.action == _ARC_SPLIT[kind]
    held = {id(item) for item in sk.constraints}
    if applied.action == 'dropped':
        assert id(expr) not in held
    else:
        assert applied.results
        assert id(applied.results[0]) in held
    assert any(
        item.kind == 'equal' and item.results
        and {item.results[0].lhs, item.results[0].rhs} == {first, second}
        and id(item.results[0]) in held
        for item in sk.constraint_report
    )


@pytest.mark.parametrize('kind', sorted(_KNOWN))
def test_split_circle_fate_for_each_kind(kind):
    sk, circle, expr = _arc_kind_sketch(kind, circle=True)
    points = ((10 * mm, 0 * mm), (0 * mm, 10 * mm))
    plan = plan_split(sk, circle, *points)
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == _ARC_SPLIT[kind]
    first, second = sk.split(circle, *points)
    applied = next(item for item in sk.constraint_report if item.source is expr)
    assert applied.action == _ARC_SPLIT[kind]
    assert any(
        item.kind == 'equal' and item.action == 'added'
        and item.results
        and {item.results[0].lhs, item.results[0].rhs} == {first, second}
        for item in sk.constraint_report
    )


def test_split_keeps_midpoint_of_an_endpoint_on_another_line():
    """``midpoint(endpoint, other)`` names neither piece. It stays."""
    sk = _sketch()
    start = _at(sk, 0, 0, name='A')
    end = _at(sk, 6, 0, name='B')
    line = sk.line(start, end, name='L')
    other = sk.line(_at(sk, 0, 2, name='C'), _at(sk, 6, 2, name='D'), name='L2')
    kept = sk.midpoint(start, other)
    sk.constrain(kept)
    plan = plan_split(sk, line, (2 * mm, 0 * mm))
    fate = next(item for item in plan.fates if item.source is kept)
    assert fate.action == 'kept'
    sk.split(line, (2 * mm, 0 * mm))
    assert id(kept) in {id(item) for item in sk.constraints}


def test_split_drops_distance_that_names_a_construction_wrapper():
    from kenforma.sketch._base import SketchEntity

    sk = _sketch()
    line = sk.line(_at(sk, 0, 0, name='A'), _at(sk, 6, 0, name='B'), name='L')
    wrapper = sk.construction(line, name='CL')
    point = _at(sk, 0, 4, name='P')
    expr = sk.distance(wrapper, point) == 10 * mm
    sk.constrain(expr)
    plan = plan_split(sk, line, (2 * mm, 0 * mm))
    fate = next(item for item in plan.fates if item.source is expr)
    assert fate.action == 'dropped'
    sk.split(line, (2 * mm, 0 * mm))
    assert all(item.source is not expr or item.action == 'dropped'
               for item in sk.constraint_report if item.kind == 'distance'
               and item.action != 'added')
    assert all(getattr(item, 'lhs', None) is not wrapper for item in sk.constraints)
    live = set(sk.entities)
    for constraint in sk.constraints:
        for value in (constraint.lhs, constraint.rhs, *constraint.params.values()):
            if isinstance(value, SketchEntity):
                assert value in live


def test_a_construction_arc_wraps_both_pieces_and_advances_cl():
    from kenforma.sketch._entities_curve import SketchConstruction

    sk = _sketch()
    centre = _at(sk, 0, 0, name='O')
    arc = sk.arc(centre, 10 * mm, 0 * radian, math.pi * radian, name='A')
    sk.construction(arc, name='CL')
    assert sk._counters['CL'] == 0
    first, second = sk.split(arc, (0 * mm, 10 * mm))
    born = [item for item in sk.entities if isinstance(item, SketchConstruction)]
    assert {item.underlying for item in born} == {first, second}
    extra = next(item for item in born if item.underlying is second)
    assert extra.name == 'CL0'
    assert sk._counters['CL'] == 1


def test_split_keeps_the_name_keepers_color_index():
    sk = _sketch()
    line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
    key = (line.name, line.entity_type)
    index = sk._registry._registry[key][0]
    first, _second = sk.split(line, (2 * mm, 0 * mm))
    assert sk._registry._registry[(first.name, first.entity_type)][0] == index


def test_a_refused_split_restores_the_constraint_report(monkeypatch):
    sk = _sketch()
    line = sk.line(_at(sk, 0, 0), _at(sk, 6, 0), name='L')
    other = sk.line(_at(sk, 0, 2), _at(sk, 6, 2), name='M')
    sk.split(line, (2 * mm, 0 * mm))
    previous = sk.constraint_report
    assert previous
    before = list(sk.entities)

    def dead(_sketch):
        return object()

    monkeypatch.setattr('kenforma.sketch._split._dead_constraint', dead)
    with pytest.raises(SplitError) as caught:
        sk.split(other, (2 * mm, 2 * mm))
    assert caught.value.code == 'unreported_constraint'
    assert sk.constraint_report == previous
    assert list(sk.entities) == before


def test_a_clockwise_arc_loop_is_a_profile():
    from kenforma.part import Part

    part = Part(name='plate')

    def draw(sk):
        sk.line(
            sk.point(0 * mm, 0 * mm, name='A'),
            sk.point(40 * mm, 0 * mm, name='B'),
            name='L1',
        )
        centre = sk.point(20 * mm, 20 * mm, name='O')
        sk.arc(centre, 5 * mm, (math.pi / 2) * radian,
               (-math.pi / 2) * radian, name='C')
        sk.arc(centre, 5 * mm, 0 * radian,
               (-3 * math.pi / 2) * radian, name='A0')
        return sk

    sketch = part.sketch(part.XY_plane, name='plate')(draw)()
    assert part._require_profile(
        sketch, _method='Part.extrude', _arg_name='sketch') is sketch


def test_an_open_two_arc_chain_beside_a_square_builds():
    from kenforma.part import Part

    part = Part(name='plate')

    def draw(sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(40 * mm, 0 * mm, name='B')
        c = sk.point(40 * mm, 40 * mm, name='C')
        d = sk.point(0 * mm, 40 * mm, name='D')
        sk.line(a, b, name='S1')
        sk.line(b, c, name='S2')
        sk.line(c, d, name='S3')
        sk.line(d, a, name='S4')
        centre = sk.point(60 * mm, 20 * mm, name='O')
        sk.arc(centre, 10 * mm, 0 * radian, (math.pi / 2) * radian, name='A0')
        sk.arc(
            centre, 10 * mm, (math.pi / 2) * radian,
            (math.pi / 2) * radian, name='A1')
        return sk

    sketch = part.sketch(part.XY_plane, name='plate')(draw)()
    assert part._require_profile(
        sketch, _method='Part.extrude', _arg_name='sketch') is sketch


def test_a_61_arc_ladder_is_a_profile():
    from kenforma.part import Part

    part = Part(name='plate')

    def draw(sk):
        sk.line(
            sk.point(0 * mm, -5 * mm),
            sk.point(1 * mm, -5 * mm),
            name='L',
        )
        for i in range(20):
            top = sk.point((i + 0.5) * mm, 0 * mm)
            sk.arc(top, 0.5 * mm, math.pi * radian, -math.pi * radian, name=f'T{i}')
            bottom = sk.point((i + 0.5) * mm, 1 * mm)
            sk.arc(
                bottom, 0.5 * mm, math.pi * radian, -math.pi * radian, name=f'B{i}')
        for i in range(21):
            rung = sk.point(i * mm, 0.5 * mm)
            sk.arc(
                rung, 0.5 * mm, (-math.pi / 2) * radian, math.pi * radian,
                name=f'R{i}')
        return sk

    sketch = part.sketch(part.XY_plane, name='ladder')(draw)()
    assert len(sketch._arcs) == 61
    assert part._require_profile(
        sketch, _method='Part.extrude', _arg_name='sketch') is sketch


def test_a_1200_arc_chain_is_a_profile():
    from kenforma.part import Part

    part = Part(name='plate')
    count = 1200

    def draw(sk):
        sk.line(
            sk.point(-30 * mm, 0 * mm),
            sk.point(-20 * mm, 0 * mm),
            name='L',
        )
        centre = sk.point(0 * mm, 0 * mm, name='O')
        sweep = 2.0 * math.pi / count
        for index in range(count):
            sk.arc(
                centre, 10 * mm, (index * sweep) * radian, sweep * radian,
                name=f'A{index}')
        return sk

    sketch = part.sketch(part.XY_plane, name='chain')(draw)()
    assert part._require_profile(
        sketch, _method='Part.extrude', _arg_name='sketch') is sketch
