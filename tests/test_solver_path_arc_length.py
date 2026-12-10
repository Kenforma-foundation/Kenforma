"""
tests/test_solver_path_arc_length.py
====================================
Kernel A2: ``sk.path_length`` and ``sk.arc_length`` solver kinds.

Each driving constraint removes 1 DOF. Units are kenforma.units
Quantities. Exact-string refusals: empty path, non-connected /
non-chained path entities, unsupported entity type, nonpositive
length.
"""

from __future__ import annotations

import math
import pickle

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.sketch._sketch import (
    EMPTY_PATH,
    NONPOSITIVE_LENGTH,
    UNCONNECTED_PATH,
    UNSUPPORTED_ENTITY_TYPE,
    ZERO_LENGTH_ENTITY,
)
from kenforma.solver.constraints import oriented_arc_sweep
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolverConfig,
    entity_dof,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


OVER = ConstraintSystemStatus.OVERCONSTRAINED


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _solver():
    return ConstraintSolver(SolverConfig(
        tol=1e-8, max_iter=2000, verbose=False, sympy_simplify=True,
        hierarchical=False,
    ))


def _hyp(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)


def _sweep(sx, sy, ex, ey, ox, oy):
    vx, vy = sx - ox, sy - oy
    wx, wy = ex - ox, ey - oy
    return math.atan2(vx * wy - vy * wx, vx * wx + vy * wy)


def _free_arc(radius=10.0 * mm):
    sk = _sketch()
    center = sk.point(1.0 * mm, 1.0 * mm, name='O')
    arc = sk.arc(center, radius, 0.0 * degree, 90.0 * degree, name='A')
    return sk, arc


class TestArcLengthSolve:
    def test_arc_length_solves_radius_times_angle_to_30mm(self):
        sk = _sketch()
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        arc = sk.arc(center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        sk.constrain(
            sk.coincident(center, sk.origin),
            sk.on_curve(arc.start, sk.line(
                sk.origin, sk.point(40.0 * mm, 0.0 * mm, name='X'), name='LX',
            )),
            sk.fixed_point(sk.get_entity('X')),
            sk.horizontal(sk.get_entity('LX')),
            sk.arc_length(arc) == 30.0 * mm,
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        radius = _hyp(sx, sy, ox, oy)
        sweep = abs(_sweep(sx, sy, ex, ey, ox, oy))
        assert radius * sweep == pytest.approx(0.030, abs=1e-6)
        assert sy == pytest.approx(0.0, abs=1e-6)


def _length_mm(radius_mm, sweep_deg):
    return (radius_mm * math.radians(sweep_deg)) * mm


def _pinned_arc(start_deg, sweep_deg, radius=10.0 * mm):
    """Centre at origin, start on +X, radius held. Only sweep is free."""
    sk = _sketch()
    center = sk.point(0.0 * mm, 0.0 * mm, name='O')
    arc = sk.arc(
        center, radius, start_deg * degree, sweep_deg * degree, name='A',
    )
    x_end = sk.point(40.0 * mm, 0.0 * mm, name='X')
    lx = sk.line(sk.origin, x_end, name='LX')
    sk.constrain(
        sk.coincident(center, sk.origin),
        sk.fixed_point(x_end),
        sk.horizontal(lx),
        sk.on_curve(arc.start, lx),
        sk.radius(arc) == radius,
    )
    return sk, arc


class TestSweepCrossesPi:
    """A solve must remake the sweep each evaluation, not freeze 2πk."""

    @pytest.mark.parametrize(
        'start_sweep_deg, target_sweep_deg',
        [
            (90.0, 190.0),
            (270.0, 170.0),
        ],
    )
    def test_ccw_crosses_pi(self, start_sweep_deg, target_sweep_deg):
        sk, arc = _pinned_arc(0.0, start_sweep_deg)
        sk.constrain(sk.arc_length(arc) == _length_mm(10.0, target_sweep_deg))
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        radius = _hyp(sx, sy, ox, oy)
        vx, vy = sx - ox, sy - oy
        wx, wy = ex - ox, ey - oy
        sweep = oriented_arc_sweep(vx * wy - vy * wx, vx * wx + vy * wy, True)
        assert radius * sweep == pytest.approx(
            0.010 * math.radians(target_sweep_deg), abs=1e-6,
        )
        assert sweep == pytest.approx(
            math.radians(target_sweep_deg), abs=1e-5,
        )

    @pytest.mark.parametrize(
        'start_sweep_deg, target_sweep_deg',
        [
            (-90.0, -190.0),
            (-270.0, -170.0),
        ],
    )
    def test_cw_crosses_pi(self, start_sweep_deg, target_sweep_deg):
        sk, arc = _pinned_arc(0.0, start_sweep_deg)
        sk.constrain(
            sk.arc_length(arc) == _length_mm(10.0, abs(target_sweep_deg)),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        radius = _hyp(sx, sy, ox, oy)
        vx, vy = sx - ox, sy - oy
        wx, wy = ex - ox, ey - oy
        sweep = oriented_arc_sweep(vx * wy - vy * wx, vx * wx + vy * wy, False)
        assert radius * abs(sweep) == pytest.approx(
            0.010 * math.radians(abs(target_sweep_deg)), abs=1e-6,
        )
        assert sweep == pytest.approx(
            math.radians(target_sweep_deg), abs=1e-5,
        )


class TestPathLengthSolve:
    def test_line_arc_line_path_solves_to_120mm(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        center = sk.point(50.0 * mm, 0.0 * mm, name='O')
        arc = sk.arc(
            center, 10.0 * mm, 180.0 * degree, 90.0 * degree, name='AR',
        )
        d = sk.point(50.0 * mm, 50.0 * mm, name='D')
        line1 = sk.line(a, arc.start, name='L1')
        line2 = sk.line(arc.end, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(center),
            sk.horizontal(line1),
            sk.vertical(line2),
            sk.path_length([line1, arc, line2]) == 120.0 * mm,
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        ax, ay = result.positions['A']
        ox, oy = result.positions['O']
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        dx, dy = result.positions['D']
        line1_len = _hyp(ax, ay, sx, sy)
        arc_len = _hyp(sx, sy, ox, oy) * abs(_sweep(sx, sy, ex, ey, ox, oy))
        line2_len = _hyp(ex, ey, dx, dy)
        assert line1_len + arc_len + line2_len == pytest.approx(0.120, abs=1e-5)


class TestDofDrop:
    def test_arc_length_drops_static_dof_by_1(self):
        sk, arc = _free_arc()
        before = sk.degrees_of_freedom()
        sk.constrain(sk.arc_length(arc) == 30.0 * mm)
        assert sk.degrees_of_freedom() == before - 1

    def test_path_length_drops_static_and_solver_dof_by_1(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.fixed_point(a), sk.horizontal(line))
        before_static = sk.degrees_of_freedom()
        report_before = entity_dof(sk)
        before = _solver().solve(sk)
        assert before.converged, before.summary()
        sk.constrain(sk.path_length([line]) == 50.0 * mm)
        assert sk.degrees_of_freedom() == before_static - 1
        after = _solver().solve(sk)
        assert after.converged, after.summary()
        assert after.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        assert after.jacobian_rank == before.jacobian_rank + 1
        report_after = entity_dof(sk)
        assert report_after.total_dof == report_before.total_dof - 1
        ax, _ = after.positions['A']
        bx, _ = after.positions['B']
        assert abs(bx - ax) == pytest.approx(0.050, abs=1e-6)


class TestOverDefined:
    def test_conflicting_arc_lengths_are_overconstrained(self):
        sk, arc = _free_arc()
        sk.constrain(
            sk.fixed_point(arc.center),
            sk.arc_length(arc) == 30.0 * mm,
            sk.arc_length(arc) == 40.0 * mm,
        )
        result = _solver().solve(sk)
        report = entity_dof(sk)
        assert result.system_status is OVER or report.status is OVER
        assert sk.degrees_of_freedom() < 5

    def test_path_length_conflicts_with_line_length(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.length(line) == 100.0 * mm,
            sk.path_length([line]) == 120.0 * mm,
        )
        result = _solver().solve(sk)
        report = entity_dof(sk)
        assert result.system_status is OVER or report.status is OVER


class TestRefusals:
    def test_empty_path(self):
        sk = _sketch()
        with pytest.raises(ValueError, match=f'^{EMPTY_PATH}$'):
            sk.path_length([])

    def test_unconnected_path(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 10.0 * mm, name='C')
        d = sk.point(10.0 * mm, 10.0 * mm, name='D')
        left = sk.line(a, b, name='L1')
        right = sk.line(c, d, name='L2')
        with pytest.raises(ValueError, match=f'^{UNCONNECTED_PATH}$'):
            sk.path_length([left, right])

    def test_unsupported_entity_type_on_path(self):
        sk = _sketch()
        o = sk.point(0.0 * mm, 0.0 * mm, name='O')
        circ = sk.circle(o, 5.0 * mm, name='C')
        with pytest.raises(TypeError, match=f'^{UNSUPPORTED_ENTITY_TYPE}$'):
            sk.path_length([circ])

    def test_unsupported_entity_type_on_arc_length(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        with pytest.raises(TypeError, match=f'^{UNSUPPORTED_ENTITY_TYPE}$'):
            sk.arc_length(line)

    def test_nonpositive_path_length(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        with pytest.raises(ValueError, match=f'^{NONPOSITIVE_LENGTH}$'):
            sk.constrain(sk.path_length([line]) == 0.0 * mm)
        with pytest.raises(ValueError, match=f'^{NONPOSITIVE_LENGTH}$'):
            sk.constrain(sk.path_length([line]) == -5.0 * mm)

    def test_nonpositive_arc_length(self):
        sk, arc = _free_arc()
        with pytest.raises(ValueError, match=f'^{NONPOSITIVE_LENGTH}$'):
            sk.constrain(sk.arc_length(arc) == 0.0 * mm)

    def test_bare_number_is_refused(self):
        sk, arc = _free_arc()
        with pytest.raises(TypeError, match='length Quantity'):
            sk.constrain(sk.arc_length(arc) == 30.0)

    def test_zero_length_line_is_refused(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        line = sk.line(a, a, name='L')
        with pytest.raises(ValueError, match=f'^{ZERO_LENGTH_ENTITY}$'):
            sk.path_length([line])

    def test_zero_radius_arc_is_refused(self):
        sk = _sketch()
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        arc = sk.arc(center, 0.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        with pytest.raises(ValueError, match=f'^{ZERO_LENGTH_ENTITY}$'):
            sk.arc_length(arc)
        with pytest.raises(ValueError, match=f'^{ZERO_LENGTH_ENTITY}$'):
            sk.path_length([arc])


class TestMeasuredValue:
    def test_path_length_measured_value_is_sketch_units(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(30.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        expr = sk.path_length([line], reference=True)
        value = expr.measured_value()
        assert value is not None
        assert float(value.to(mm).magnitude) == pytest.approx(30.0)
        assert str(value.units) == str((1.0 * mm).units)


class TestSaveLoad:
    def test_pickle_round_trip_keeps_constraints(self):
        sk, arc = _free_arc()
        a = sk.point(0.0 * mm, 0.0 * mm, name='P0')
        line = sk.line(a, arc.start, name='L0')
        sk.constrain(
            sk.arc_length(arc) == 30.0 * mm,
            sk.path_length([line, arc]) == 80.0 * mm,
        )
        restored = pickle.loads(pickle.dumps(sk))
        kinds = [expr.kind for expr in restored.constraints]
        assert kinds == ['arc_length', 'path_length']
        assert restored.constraints[0].lhs is restored._arcs['A']
        assert float(restored.constraints[0].rhs.to(mm).magnitude) == 30.0
        assert float(restored.constraints[1].rhs.to(mm).magnitude) == 80.0

    def test_source_round_trip_keeps_constraints(self):
        source = """
from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, degree, mm

sk = Sketch(
    plane=SketchPlane.XY,
    units=UnitSystem('mm', 'degree'),
    registry=ColorRegistry(),
)
o = sk.point(0.0 * mm, 0.0 * mm, name='O')
arc = sk.arc(o, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
a = sk.point(-20.0 * mm, 0.0 * mm, name='P0')
line = sk.line(a, arc.start, name='L0')
sk.constrain(
    sk.arc_length(arc) == 30.0 * mm,
    sk.path_length([line, arc]) == 80.0 * mm,
)
"""
        ns = execute_kenforma_source(source)
        kinds = [expr.kind for expr in ns['sk'].constraints]
        assert kinds == ['arc_length', 'path_length']
        assert float(ns['sk'].constraints[0].rhs.to(mm).magnitude) == 30.0
