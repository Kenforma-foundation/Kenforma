"""
tests/test_solver_arc_ends.py
=============================
A2 of the arc-end model (#2529): the solver treats an arc as centre,
start and end (6 variables) with an implicit equal-radius residual
→ 5 DOF, radius derived.

``sk.arc`` is still centre / radius / angles. A1's start and end
SketchPoint refs are the operands ``coincident`` / ``on_curve`` use.
No new constraint kinds, no public ``sk.arc(..., start=, end=)``.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolverConfig,
    entity_dof,
)
from kenforma.units import UnitSystem, degree, inch, meter, mm


UNDER = ConstraintSystemStatus.UNDERCONSTRAINED
WELL = ConstraintSystemStatus.WELL_CONSTRAINED


def _sketch(length):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(length=length, angle=degree),
        registry=ColorRegistry(),
    )


def _solver():
    return ConstraintSolver(SolverConfig(
        tol=1e-8, max_iter=2000, verbose=False, sympy_simplify=True,
        hierarchical=False,
    ))


def _hyp(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)


def _free_arc(length, radius):
    sk = _sketch(length)
    center = sk.point(1.0 * length, 1.0 * length, name='O')
    arc = sk.arc(
        center, radius, 0.0 * degree, 90.0 * degree, name='A',
    )
    return sk, arc


def _fully_dimensioned_arc(length, radius):
    """Centre at origin, start on +X, end on +Y, radius driven."""
    sk = _sketch(length)
    origin = sk.origin
    center = sk.point(0.0 * length, 0.0 * length, name='O')
    x_end = sk.point(2.0 * radius, 0.0 * length, name='X')
    y_end = sk.point(0.0 * length, 2.0 * radius, name='Y')
    x_axis = sk.line(origin, x_end, name='LX')
    y_axis = sk.line(origin, y_end, name='LY')
    arc = sk.arc(
        center, radius, 0.0 * degree, 90.0 * degree, name='A',
    )
    sk.constrain(
        sk.coincident(center, origin),
        sk.fixed_point(x_end),
        sk.fixed_point(y_end),
        sk.horizontal(x_axis),
        sk.vertical(y_axis),
        sk.radius(arc) == radius,
        sk.on_curve(arc.start, x_axis),
        sk.on_curve(arc.end, y_axis),
    )
    return sk, arc


class TestFreeArcDof:
    def test_free_arc_reports_dof_5(self):
        sk, arc = _free_arc(mm, 10.0 * mm)
        report = entity_dof(sk)
        assert report[arc].dof == 5
        assert report[arc].state is UNDER
        assert report.total_dof == 5
        assert report.status is UNDER
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert result.dof_after == 5


class TestFullyDimensionedArc:
    def test_fully_dimensioned_arc_reports_dof_0(self):
        sk, arc = _fully_dimensioned_arc(mm, 10.0 * mm)
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        assert result.dof_after == 0
        report = entity_dof(sk)
        assert report[arc].dof == 0
        assert report.total_dof == 0
        ox, oy = result.positions['O']
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        assert ox == pytest.approx(0.0, abs=1e-9)
        assert oy == pytest.approx(0.0, abs=1e-9)
        assert _hyp(sx, sy, ox, oy) == pytest.approx(0.010, abs=1e-7)
        assert _hyp(ex, ey, ox, oy) == pytest.approx(0.010, abs=1e-7)
        assert sy == pytest.approx(0.0, abs=1e-7)
        assert ex == pytest.approx(0.0, abs=1e-7)


class TestCoincidentAndOnCurveOnEnds:
    def test_coincident_on_arc_start_moves_the_free_point(self):
        sk = _sketch(mm)
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        pin = sk.point(4.0 * mm, 3.0 * mm, name='P')
        arc = sk.arc(
            center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.fixed_point(center),
            sk.fixed_point(pin),
            sk.coincident(arc.start, pin),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        sx, sy = result.positions[arc.start.name]
        px, py = result.positions['P']
        assert sx == pytest.approx(px, abs=1e-9)
        assert sy == pytest.approx(py, abs=1e-9)
        # Authored start was (10, 0) mm; pinned P pulls the end off that seed.
        assert sx == pytest.approx(0.004, abs=1e-6)
        assert sy == pytest.approx(0.003, abs=1e-6)
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        assert _hyp(ex, ey, ox, oy) == pytest.approx(_hyp(sx, sy, ox, oy), abs=1e-8)

    def test_on_curve_on_arc_end_moves_the_end_onto_the_line(self):
        sk = _sketch(mm)
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        a = sk.point(-5.0 * mm, 8.0 * mm, name='A')
        b = sk.point(5.0 * mm, 8.0 * mm, name='B')
        guide = sk.line(a, b, name='G')
        arc = sk.arc(
            center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='AR',
        )
        sk.constrain(
            sk.fixed_point(center),
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.horizontal(guide),
            sk.radius(arc) == 10.0 * mm,
            sk.on_curve(arc.end, guide),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        assert ey == pytest.approx(0.008, abs=1e-6)
        assert _hyp(ex, ey, ox, oy) == pytest.approx(0.010, abs=1e-6)


class TestRewrittenResiduals:
    def test_radius_drives_the_derived_arc_radius(self):
        sk = _sketch(mm)
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        arc = sk.arc(
            center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.fixed_point(center),
            sk.on_curve(arc.start, sk.line(
                sk.origin, sk.point(20.0 * mm, 0.0 * mm, name='X'), name='LX',
            )),
            sk.radius(arc) == 5.0 * mm,
        )
        # Pin the x-axis so on_curve is a real line residual.
        sk.constrain(
            sk.fixed_point(sk.get_entity('X')),
            sk.horizontal(sk.get_entity('LX')),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        assert _hyp(sx, sy, ox, oy) == pytest.approx(0.005, abs=1e-6)
        assert _hyp(ex, ey, ox, oy) == pytest.approx(0.005, abs=1e-6)
        assert sy == pytest.approx(0.0, abs=1e-6)

    def test_tangent_line_uses_derived_radius(self):
        sk = _sketch(inch)
        center = sk.point(0.0 * inch, 2.0 * inch, name='O')
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(3.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        arc = sk.arc(
            center, 1.0 * inch, 180.0 * degree, 180.0 * degree, name='AR',
        )
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.horizontal(line),
            sk.coincident(center, sk.point(0.0 * inch, 2.0 * inch, name='C')),
            sk.fixed_point(sk.get_entity('C')),
            sk.tangent(arc, line),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        ox, oy = result.positions['O']
        # Horizontal y=0; centre x held; tangent drives |oy| to radius.
        r = _hyp(
            result.positions[arc.start.name][0],
            result.positions[arc.start.name][1],
            ox, oy,
        )
        assert abs(oy) == pytest.approx(r, abs=1e-6)

    def test_concentric_shares_centres_under_the_new_model(self):
        sk = _sketch(mm)
        c1 = sk.point(0.0 * mm, 0.0 * mm, name='O1')
        c2 = sk.point(4.0 * mm, 1.0 * mm, name='O2')
        arc = sk.arc(c1, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        circle = sk.circle(c2, 6.0 * mm, name='C')
        sk.constrain(
            sk.fixed_point(c1),
            sk.concentric(arc, circle),
        )
        result = _solver().solve(sk)
        assert result.converged, result.summary()
        ax, ay = result.positions['O1']
        bx, by = result.positions['O2']
        assert ax == pytest.approx(bx, abs=1e-9)
        assert ay == pytest.approx(by, abs=1e-9)


class TestDragStability:
    def test_a_nudge_of_a_fully_dimensioned_arc_snaps_back(self):
        sk, arc = _fully_dimensioned_arc(mm, 10.0 * mm)
        solver = _solver()
        first = solver.solve(sk)
        assert first.converged, first.summary()
        sx0, sy0 = first.positions[arc.start.name]
        ex0, ey0 = first.positions[arc.end.name]
        arc.start._x_si += 2e-4
        arc.start._y_si += 1e-4
        arc.end._x_si -= 1e-4
        second = solver.solve(sk)
        assert second.converged, second.summary()
        assert second.dof_after == 0
        sx, sy = second.positions[arc.start.name]
        ex, ey = second.positions[arc.end.name]
        assert sx == pytest.approx(sx0, abs=2e-6)
        assert sy == pytest.approx(sy0, abs=2e-6)
        assert ex == pytest.approx(ex0, abs=2e-6)
        assert ey == pytest.approx(ey0, abs=2e-6)
        ox, oy = second.positions['O']
        assert _hyp(sx, sy, ox, oy) == pytest.approx(_hyp(ex, ey, ox, oy), abs=1e-8)


class TestScaleProbe:
    @pytest.mark.parametrize('length, radius', (
        (mm, 10.0 * mm),
        (meter, 0.010 * meter),
    ))
    def test_dof_counts_agree_at_mm_and_m(self, length, radius):
        free, free_arc = _free_arc(length, radius)
        full, full_arc = _fully_dimensioned_arc(length, radius)
        free_report = entity_dof(free)
        full_report = entity_dof(full)
        assert free_report[free_arc].dof == 5
        assert free_report.total_dof == 5
        assert _solver().solve(free).dof_after == 5
        full_result = _solver().solve(full)
        assert full_result.converged, full_result.summary()
        assert full_result.dof_after == 0
        assert full_report[full_arc].dof == 0
        assert full_report.total_dof == 0
        assert free_report.status is UNDER
        assert entity_dof(full).total_dof == 0
