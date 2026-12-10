"""
tests/test_sketch_collinear.py
=============================
``sk.collinear`` — S3 Kernel residual for two sketch lines.

Two scalar rows (stated on ``ConstraintBuilder._collinear``):

1. ``atan2(cross(dA, dB), s·dot + s·ε²)`` — orientation-preserving
   direction (``s`` locked at build; ``dot == 0`` → ``s = +1``).
2. ``cross(dA, B.start − A.start) / sqrt(|dA|² + ε²)`` — B's start
   on A's line.

Collinear preserves the drawn orientation. The un-normalised
length² form is a root at ``dA = 0`` (#2835). Tests still check
the geometric crosses (they vanish on a non-degenerate pair).

A line plus a circle (or any non line-line pair) returns ``[]``.
The second row is the mutation that proves this is not just
``parallel``: drop it and ``test_collinear_lines_share_a_direction``
fails (the free line stays parallel but offset).
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.solver import (
    ConstraintBuilder,
    ConstraintSolver,
    ConstraintSystemStatus,
    diagnose_sketch,
    entity_dof,
    layer_of,
)
from kenforma.solver.hierarchical import ConstraintItem, HierarchicalLoop
from kenforma.units import UnitSystem, degree, inch, mm


INCH = 0.0254
OVER = ConstraintSystemStatus.OVERCONSTRAINED
WELL = ConstraintSystemStatus.WELL_CONSTRAINED
UNDER = ConstraintSystemStatus.UNDERCONSTRAINED


@pytest.fixture
def solver():
    return ConstraintSolver()


def _sketch(unit):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(unit, 'degree'),
        registry=ColorRegistry(),
    )


def _dir(result, start, end):
    sx, sy = result.positions[start]
    ex, ey = result.positions[end]
    return ex - sx, ey - sy


def _length(result, start, end):
    dx, dy = _dir(result, start, end)
    return (dx * dx + dy * dy) ** 0.5


def _drawn_length(p0, p1, scale):
    dx = (p1[0] - p0[0]) * scale
    dy = (p1[1] - p0[1]) * scale
    return (dx * dx + dy * dy) ** 0.5


def _collinear_rows(result, a_start, a_end, b_start, b_end):
    """Evaluate the two residual rows from solved SI positions."""
    dax, day = _dir(result, a_start, a_end)
    dbx, dby = _dir(result, b_start, b_end)
    ax, ay = result.positions[a_start]
    bx, by = result.positions[b_start]
    direction = dax * dby - day * dbx
    on_line = dax * (by - ay) - day * (bx - ax)
    return direction, on_line


def _assert_rows_zero(result, a_start='A', a_end='B', b_start='C', b_end='D'):
    direction, on_line = _collinear_rows(
        result, a_start, a_end, b_start, b_end,
    )
    assert abs(direction) < 1e-9, f'direction row {direction}'
    assert abs(on_line) < 1e-9, f'on-line row {on_line}'


def _build_rows(sketch, expr):
    var_reg = ConstraintSolver()._build_variable_registry(sketch)
    return ConstraintBuilder(var_reg, sketch).build(expr)


def _hierarchical_status(sketch):
    solver = ConstraintSolver()
    var_reg = solver._build_variable_registry(sketch)
    builder = ConstraintBuilder(var_reg, sketch)
    items = []
    for expr in sketch.constraints:
        built = builder.build(expr)
        if built:
            items.append(ConstraintItem(expr, built))
    return HierarchicalLoop(solver._config).run(items, var_reg).system_status


def _assert_over_from_diagnose_solve_and_hier(sketch, solver=None):
    assert diagnose_sketch(sketch) is OVER
    result = (solver or ConstraintSolver()).solve(sketch)
    assert result.system_status is OVER
    assert _hierarchical_status(sketch) is OVER
    return result


def _sloped_pair(fixed):
    """L1 at 30°, L2 seeded off that line."""
    sk = _sketch(mm)
    angle = math.radians(30.0)
    length = 40.0
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(
        (length * math.cos(angle)) * mm,
        (length * math.sin(angle)) * mm,
        name='B',
    )
    c = sk.point(10.0 * mm, 20.0 * mm, name='C')
    d = sk.point(30.0 * mm, 35.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    return sk, a, b, l1, l2, fixed


def _constrain_par_col(sk, a, b, l1, l2, order, fixed):
    par = sk.parallel(l1, l2)
    col = sk.collinear(l1, l2)
    extras = (sk.fixed_point(a), sk.fixed_point(b)) if fixed else ()
    if order == 'par_then_col':
        sk.constrain(*extras, par, col)
    else:
        sk.constrain(*extras, col, par)


class TestCollinearLinesShareADirection:
    def test_collinear_lines_share_a_direction(self, solver):
        """Two non-parallel lines become parallel and overlapping.

        L1 is fixed on the x-axis. L2 starts sloped and offset. After
        the solve both residual rows are below 1e-9. A line plus a
        circle returns ``[]``.
        """
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        expr = sk.collinear(l1, l2)
        assert isinstance(expr, ConstraintExpr)
        assert expr.kind == 'collinear'
        assert len(_build_rows(sk, expr)) == 2
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        _assert_rows_zero(result)

        mixed = _sketch(mm)
        p = mixed.point(0.0 * mm, 0.0 * mm, name='P')
        q = mixed.point(40.0 * mm, 0.0 * mm, name='Q')
        line = mixed.line(p, q, name='L')
        centre = mixed.point(10.0 * mm, 10.0 * mm, name='O')
        circle = mixed.circle(centre, 5.0 * mm, name='C1')
        assert _build_rows(mixed, mixed.collinear(line, circle)) == []

    def test_line_plus_circle_returns_empty_rows(self):
        sk = _sketch(inch)
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        line = sk.line(c, d, name='L')
        centre = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        assert _build_rows(sk, sk.collinear(line, circle)) == []
        assert _build_rows(sk, sk.collinear(circle, line)) == []

        sk.constrain(
            sk.fixed_point(c),
            sk.fixed_point(centre),
            sk.collinear(line, circle),
        )
        result = ConstraintSolver().solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)
        _, dy = result.positions['D']
        assert dy == pytest.approx(3.0 * INCH, abs=1e-8)


class TestAlreadyCollinearIsIdle:
    def test_already_collinear_pair_does_not_move(self, solver):
        """Two segments already on y = 0 stay put."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(20.0 * mm, 0.0 * mm, name='B')
        c = sk.point(30.0 * mm, 0.0 * mm, name='C')
        d = sk.point(50.0 * mm, 0.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        start = {
            'A': (0.0, 0.0),
            'B': (0.020, 0.0),
            'C': (0.030, 0.0),
            'D': (0.050, 0.0),
        }
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        _assert_rows_zero(result)
        for name, (x, y) in start.items():
            px, py = result.positions[name]
            assert px == pytest.approx(x, abs=1e-12)
            assert py == pytest.approx(y, abs=1e-12)


class TestCollinearPlusLength:
    def test_collinear_plus_length_converges(self, solver):
        """L1 fixed; L2 starts off the line and short of 20 mm."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(5.0 * mm, 6.0 * mm, name='C')
        d = sk.point(15.0 * mm, 12.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
            sk.length(l2) == 20.0 * mm,
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        _assert_rows_zero(result)
        dx, dy = _dir(result, 'C', 'D')
        length = (dx * dx + dy * dy) ** 0.5
        assert length == pytest.approx(0.020, abs=1e-9)
        _, cy = result.positions['C']
        _, dy_pos = result.positions['D']
        assert cy == pytest.approx(0.0, abs=1e-9)
        assert dy_pos == pytest.approx(0.0, abs=1e-9)


class TestRedundantAndDof:
    def test_collinear_twice_is_redundant(self):
        """Same pair twice: Jacobian rank stays 2, status OVER.

        Matches the existing ``horizontal``-twice path in
        ``tests/test_entity_dof.py`` — a dependent row flips the
        sketch to over-constrained without removing more DOF.
        """
        sk = _sketch(inch)
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(1.0 * inch, 1.0 * inch, name='C')
        d = sk.point(3.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        once = entity_dof(sk)
        assert once.total_dof == 8

        sk.constrain(sk.collinear(l1, l2))
        single = entity_dof(sk)
        assert single.total_dof == 6

        sk.constrain(sk.collinear(l1, l2))
        twice = entity_dof(sk)
        assert twice.status is OVER
        assert twice.total_dof == 6
        assert twice[l1.id].state is OVER
        assert twice[l2.id].state is OVER

        # #2835: the duplicate still reads redundant / OVER, but the
        # free line must not collapse. On main e2e9ed59 this solve
        # drove |L1| to ~1.8e-16 m (residual 3.5e-18, status OVER).
        result = ConstraintSolver().solve(sk)
        assert result.converged, result.summary()
        assert result.system_status is OVER
        drawn_l1 = _drawn_length((0.0, 0.0), (4.0, 0.0), INCH)
        drawn_l2 = _drawn_length((1.0, 1.0), (3.0, 2.0), INCH)
        l1_len = _length(result, 'A', 'B')
        l2_len = _length(result, 'C', 'D')
        assert l1_len >= 0.5 * drawn_l1
        assert l2_len >= 0.5 * drawn_l2

    @pytest.mark.parametrize('offline', (True, False), ids=('off_line', 'on_line'))
    @pytest.mark.parametrize('order', ('par_then_col', 'col_then_par'))
    def test_parallel_plus_collinear_with_fixed_l1_reads_over(
        self, offline, order,
    ):
        """S1: parallel + collinear, L1 fixed — redundant pair, OVER, L2 dof 2.

        Main e2e9ed59 and the 9d stack read OVER / total_dof 2 / L2 dof 2
        on this fixture. Option A's atan2 direction row is independent
        of ``parallel``'s cross away from the solution, which wrongly
        read UNDER dof 1 when L2 was seeded off-line.
        """
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        if offline:
            c = sk.point(10.0 * mm, 8.0 * mm, name='C')
            d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        else:
            c = sk.point(10.0 * mm, 0.0 * mm, name='C')
            d = sk.point(30.0 * mm, 0.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        par = sk.parallel(l1, l2)
        col = sk.collinear(l1, l2)
        if order == 'par_then_col':
            sk.constrain(sk.fixed_point(a), sk.fixed_point(b), par, col)
        else:
            sk.constrain(sk.fixed_point(a), sk.fixed_point(b), col, par)
        report = entity_dof(sk)
        assert report.status is OVER
        assert report.total_dof == 2
        assert report[l2.id].dof == 2
        assert report[l2.id].state is OVER
        assert diagnose_sketch(sk) is OVER
        result = ConstraintSolver().solve(sk)
        assert result.system_status is OVER
        assert _hierarchical_status(sk) is OVER


class TestRound3RedundantCollinear:
    """Kernel RC 5883065544 / KR-A RC 5883238912 requested cases."""

    @pytest.mark.parametrize('order', ('par_then_col', 'col_then_par'))
    def test_fixed_l1_sloped_30_plus_parallel_collinear_reads_over(
        self, solver, order,
    ):
        """(a) Fixed L1 at 30°, off-line L2, both orders."""
        sk, a, b, l1, l2, fixed = _sloped_pair(fixed=True)
        _constrain_par_col(sk, a, b, l1, l2, order, fixed)
        _assert_over_from_diagnose_solve_and_hier(sk, solver)
        report = entity_dof(sk)
        assert report.status is OVER
        assert report[l2.id].dof == 2

    @pytest.mark.parametrize('order', ('par_then_col', 'col_then_par'))
    def test_free_l1_sloped_30_plus_parallel_collinear_reads_over(
        self, solver, order,
    ):
        """(b) Free L1 at 30°, off-line L2, both orders."""
        sk, a, b, l1, l2, fixed = _sloped_pair(fixed=False)
        _constrain_par_col(sk, a, b, l1, l2, order, fixed)
        _assert_over_from_diagnose_solve_and_hier(sk, solver)

    def test_parallel_plus_collinear_with_l1_free_reads_over(self, solver):
        """(c) Axis-aligned free L1 + parallel + collinear."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.parallel(l1, l2), sk.collinear(l1, l2))
        _assert_over_from_diagnose_solve_and_hier(sk, solver)

    def test_collinear_triangle_reads_over(self, solver):
        """(d) Three pairwise collinear constraints — third pair redundant."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        e = sk.point(50.0 * mm, 5.0 * mm, name='E')
        f = sk.point(70.0 * mm, 15.0 * mm, name='F')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        l3 = sk.line(e, f, name='L3')
        sk.constrain(
            sk.collinear(l1, l2),
            sk.collinear(l2, l3),
            sk.collinear(l1, l3),
        )
        _assert_over_from_diagnose_solve_and_hier(sk, solver)

    def test_coincident_plus_parallel_plus_collinear_reads_over(self, solver):
        """(e) coincident of an endpoint pair + parallel + collinear."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        b2 = sk.point(40.0 * mm, 1.0 * mm, name='B2')
        c = sk.point(55.0 * mm, 12.0 * mm, name='C')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b2, c, name='L2')
        sk.constrain(
            sk.coincident(b, b2),
            sk.parallel(l1, l2),
            sk.collinear(l1, l2),
        )
        _assert_over_from_diagnose_solve_and_hier(sk, solver)

    @pytest.mark.xfail(strict=True, reason='#2852')
    def test_collinear_plus_horizontal_l2_with_fixed_l1_reads_over(self, solver):
        """(f) collinear + horizontal(L2), L1 fixed, L2 off-line. Main OVER/2."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
            sk.horizontal(l2),
        )
        _assert_over_from_diagnose_solve_and_hier(sk, solver)

    @pytest.mark.xfail(strict=True, reason='#2852')
    def test_collinear_plus_angle_zero_with_fixed_l1_reads_over(self, solver):
        """(g) collinear + angle 0°, L1 fixed, L2 off-line. Main OVER/2."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
            sk.angle(l1, l2) == 0.0 * degree,
        )
        _assert_over_from_diagnose_solve_and_hier(sk, solver)

    def test_dof_of_two_free_lines_drops_by_exactly_2(self):
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        before = entity_dof(sk)
        assert before.total_dof == 8
        sk.constrain(sk.collinear(l1, l2))
        after = entity_dof(sk)
        assert after.total_dof == before.total_dof - 2
        assert after.total_dof == 6


# Starts recorded on main e2e9ed59 (ConstraintSolver default). A
# collinear pair alone must never drive a free line to zero length.
# Columns: start points (ambient), unit, |L1| after solve, residual,
# system_status. "collapse" means |L1| < 1e-9 m.
#
#   name                     A,B,C,D (ambient)              unit  |L1| m        residual     status
#   fixture                  (0,0)(4,0)(1,1)(3,2)           inch  0             0            UNDER
#   mm_sloped                (0,0)(40,0)(10,8)(30,20)       mm    3.5e-18       3.8e-20      UNDER
#   already_collinear        (0,0)(20,0)(30,0)(50,0)        mm    0.020         0            UNDER
#   antiparallel             (0,0)(40,0)(30,8)(10,16)       mm    0.032         2.5e-16      UNDER
#   near_coincident          (0,0)(40,0)(0.1,0.2)(40.1,0.3) mm    0.040         1.3e-18      UNDER
#   vertical_vs_horiz        (0,0)(0,40)(10,5)(30,8)        mm    5.9e-14       2.6e-16      UNDER
#   both_sloped              (0,0)(30,10)(5,20)(25,5)       mm    2.5e-18       7.6e-21      UNDER
#   antiparallel_offset      (0,0)(20,0)(25,5)(5,5)         mm    0.018         1.1e-16      UNDER
#
# KR-A (comment 5882553425): 2 of 3 seeds collapsed, and so did this
# fixture. Of these 8 starts, 4 collapsed below 1e-9 m (fixture,
# mm_sloped, vertical_vs_horiz, both_sloped) — not 5 of 8.
_FREE_PAIR_STARTS = (
    ('fixture', inch, (0.0, 0.0), (4.0, 0.0), (1.0, 1.0), (3.0, 2.0)),
    ('mm_sloped', mm, (0.0, 0.0), (40.0, 0.0), (10.0, 8.0), (30.0, 20.0)),
    ('already_collinear', mm, (0.0, 0.0), (20.0, 0.0), (30.0, 0.0), (50.0, 0.0)),
    ('antiparallel', mm, (0.0, 0.0), (40.0, 0.0), (30.0, 8.0), (10.0, 16.0)),
    ('near_coincident', mm, (0.0, 0.0), (40.0, 0.0), (0.1, 0.2), (40.1, 0.3)),
    ('vertical_vs_horiz', mm, (0.0, 0.0), (0.0, 40.0), (10.0, 5.0), (30.0, 8.0)),
    ('both_sloped', mm, (0.0, 0.0), (30.0, 10.0), (5.0, 20.0), (25.0, 5.0)),
    ('antiparallel_offset', mm, (0.0, 0.0), (20.0, 0.0), (25.0, 5.0), (5.0, 5.0)),
    # Exact 90° (H/V with offset) and 87° from L1. Lead 2 option A.
    ('perpendicular', mm, (0.0, 0.0), (40.0, 0.0), (10.0, 5.0), (10.0, 25.0)),
    ('near_perpendicular', mm, (0.0, 0.0), (40.0, 0.0), (10.0, 5.0),
     (10.0 + 20.0 * math.cos(math.radians(87.0)),
      5.0 + 20.0 * math.sin(math.radians(87.0)))),
)


class TestFreePairDoesNotCollapse:
    """#2835: a bare collinear pair must not shrink a free line to 0."""

    @pytest.mark.parametrize(
        'label, unit, a_xy, b_xy, c_xy, d_xy',
        _FREE_PAIR_STARTS,
        ids=[row[0] for row in _FREE_PAIR_STARTS],
    )
    def test_free_pair_keeps_drawn_length_from_every_start(
        self, solver, label, unit, a_xy, b_xy, c_xy, d_xy,
    ):
        sk = _sketch(unit)
        a = sk.point(a_xy[0] * unit, a_xy[1] * unit, name='A')
        b = sk.point(b_xy[0] * unit, b_xy[1] * unit, name='B')
        c = sk.point(c_xy[0] * unit, c_xy[1] * unit, name='C')
        d = sk.point(d_xy[0] * unit, d_xy[1] * unit, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.collinear(l1, l2))

        result = solver.solve(sk)
        assert result.converged, f'{label}: {result.summary()}'
        scale = INCH if unit is inch else 0.001
        drawn_l1 = _drawn_length(a_xy, b_xy, scale)
        drawn_l2 = _drawn_length(c_xy, d_xy, scale)
        l1_len = _length(result, 'A', 'B')
        l2_len = _length(result, 'C', 'D')
        assert l1_len >= 0.5 * drawn_l1, (
            f'{label}: L1 {l1_len} < 50% of drawn {drawn_l1}'
        )
        assert l2_len >= 0.5 * drawn_l2, (
            f'{label}: L2 {l2_len} < 50% of drawn {drawn_l2}'
        )
        _assert_rows_zero(result)

    def test_free_pair_with_length_still_converges(self, solver):
        """Collinear plus a length on the free line still converges."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.collinear(l1, l2),
            sk.length(l1) == 40.0 * mm,
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        l1_len = _length(result, 'A', 'B')
        l2_len = _length(result, 'C', 'D')
        assert l1_len == pytest.approx(0.040, abs=1e-9)
        drawn_l2 = _drawn_length((10.0, 8.0), (30.0, 20.0), 0.001)
        assert l2_len >= 0.5 * drawn_l2
        _assert_rows_zero(result)


class TestOrientationSign:
    def test_perpendicular_dot_locks_s_plus_one(self):
        """dot == 0 at build locks s = +1 (Lead 2 option A tie)."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 5.0 * mm, name='C')
        d = sk.point(10.0 * mm, 25.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        var_reg = ConstraintSolver()._build_variable_registry(sk)
        builder = ConstraintBuilder(var_reg, sk)
        dax = b.x - a.x
        day = b.y - a.y
        dbx = d.x - c.x
        dby = d.y - c.y
        assert dax * dbx + day * dby == 0.0
        assert builder._collinear_orientation_sign(l1, l2) == 1


class TestDegenerateLineIsFinite:
    @pytest.mark.parametrize('which', ('L1', 'L2'))
    def test_collinear_with_a_zero_length_line_reads_over_and_does_not_raise(
        self, solver, which,
    ):
        """KR-A B1: zero-length L1 or L2 → OVER, no raise, no NaN.

        The ε guard keeps the distance row finite through the real
        solve path. atan2(0, s·ε²) is 0 and must not snap the
        other line horizontal.
        """
        sk = _sketch(mm)
        if which == 'L1':
            a = sk.point(0.0 * mm, 0.0 * mm, name='A')
            b = sk.point(0.0 * mm, 0.0 * mm, name='B')
            c = sk.point(10.0 * mm, 8.0 * mm, name='C')
            d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        else:
            a = sk.point(0.0 * mm, 10.0 * mm, name='A')
            b = sk.point(40.0 * mm, 30.0 * mm, name='B')
            c = sk.point(10.0 * mm, 8.0 * mm, name='C')
            d = sk.point(10.0 * mm, 8.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        expr = sk.collinear(l1, l2)
        rows = _build_rows(sk, expr)
        assert rows
        var_reg = ConstraintSolver()._build_variable_registry(sk)
        values = var_reg.full_substitution_dict()
        for row in rows:
            val = float(row.subs(values))
            assert math.isfinite(val), val
        sk.constrain(expr)
        drawn = entity_dof(sk)
        assert drawn.status is OVER
        assert diagnose_sketch(sk) is OVER
        result = solver.solve(sk)
        assert result.system_status is OVER
        assert math.isfinite(result.residual)
        assert not math.isnan(result.residual)
        for x, y in result.positions.values():
            assert math.isfinite(x) and math.isfinite(y)
        if which == 'L1':
            cx, cy = result.positions['C']
            dx, dy = result.positions['D']
            assert abs(dy - cy) > 1e-9
        else:
            ax, ay = result.positions['A']
            bx, by = result.positions['B']
            assert abs(by - ay) > 1e-9

    def test_line_of_a_point_with_itself_is_finite(self, solver):
        """sk.line(a, a) plus collinear: finite residual, OVER, no raise."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, a, name='L1')
        l2 = sk.line(c, d, name='L2')
        expr = sk.collinear(l1, l2)
        rows = _build_rows(sk, expr)
        assert rows
        var_reg = ConstraintSolver()._build_variable_registry(sk)
        values = var_reg.full_substitution_dict()
        for row in rows:
            val = float(row.subs(values))
            assert math.isfinite(val), val
        sk.constrain(expr)
        result = solver.solve(sk)
        assert result.system_status is OVER
        assert math.isfinite(result.residual)
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dy - cy) > 1e-9

    def test_both_ends_fixed_at_one_point_is_finite(self, solver):
        """Two coincident endpoints, both fixed, plus collinear."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        expr = sk.collinear(l1, l2)
        rows = _build_rows(sk, expr)
        assert rows
        var_reg = ConstraintSolver()._build_variable_registry(sk)
        values = var_reg.full_substitution_dict()
        for row in rows:
            val = float(row.subs(values))
            assert math.isfinite(val), val
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            expr,
        )
        result = solver.solve(sk)
        assert result.system_status is OVER
        assert math.isfinite(result.residual)
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dy - cy) > 1e-9


class TestPerpendicularStartsStayUnder:
    def test_hv_with_offset_is_under_at_drawn_and_after_solve(self, solver):
        """H/V offset: main's UNDER, not a rank-1 OVER (option A)."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 5.0 * mm, name='C')
        d = sk.point(10.0 * mm, 25.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.collinear(l1, l2))
        drawn = entity_dof(sk)
        assert drawn.status is UNDER
        assert drawn.status is not OVER
        assert diagnose_sketch(sk) is UNDER
        assert drawn.total_dof == 6
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.system_status is UNDER
        assert result.system_status is not OVER

    def test_t_layout_is_under_at_drawn_and_after_solve(self, solver):
        """T (C on A's line): main's UNDER, not a rank-1 OVER."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(20.0 * mm, 0.0 * mm, name='C')
        d = sk.point(20.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.collinear(l1, l2))
        drawn = entity_dof(sk)
        assert drawn.status is UNDER
        assert drawn.status is not OVER
        assert diagnose_sketch(sk) is UNDER
        assert drawn.total_dof == 6
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.system_status is UNDER
        assert result.system_status is not OVER


class TestScaleConvergence:
    def test_mm_scale_converges(self, solver):
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(8.0 * mm, 5.0 * mm, name='C')
        d = sk.point(22.0 * mm, 14.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        _assert_rows_zero(result)

    def test_inch_scale_converges(self, solver):
        sk = _sketch(inch)
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(1.0 * inch, 0.5 * inch, name='C')
        d = sk.point(3.0 * inch, 1.5 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        _assert_rows_zero(result)


class TestRegistration:
    def test_layer_matches_parallel(self):
        assert layer_of('collinear') == layer_of('parallel')

    def test_construction_line_is_the_same_collinear(self, solver):
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        raw = sk.line(c, d, name='L2')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, centreline),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        _assert_rows_zero(result)

    def test_kenforma_source_round_trips(self):
        from kenforma.runner import KenformaRunner

        source = """
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='collinear_roundtrip',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(10 * mm, 8 * mm, name='C')
    d = sk.point(30 * mm, 20 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.collinear(l1, l2),
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(
            source, file_path='collinear_roundtrip.kenforma',
        )
        second = KenformaRunner().run_source(
            source, file_path='collinear_roundtrip.kenforma',
        )
        assert first.success, first.errors
        assert second.success, second.errors
        sketch = next(
            node.params['sketch']
            for node in first.part.features
            if node.kind == 'sketch'
        )
        kinds = [expr.kind for expr in sketch.constraints]
        assert kinds.count('collinear') == 1
        assert first.part.geometry_hash == second.part.geometry_hash


# ── KR-A 5872136712 ──────────────────────────────────────────────────────────


def _chain(sk, *, reverse_second=False):
    """Three points; L1 = A→B. L2 is B→C, or C→A when reversed."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(55.0 * mm, 12.0 * mm, name='C')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, a, name='L2') if reverse_second else sk.line(b, c, name='L2')
    return a, b, c, l1, l2


def _all_share_pairings(sk):
    """The four start/end pairings of a shared point entity."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(55.0 * mm, 12.0 * mm, name='C')
    return (
        ('end_start', sk.line(a, b, name='L1es'), sk.line(b, c, name='L2es')),
        ('start_end', sk.line(a, b, name='L1se'), sk.line(c, a, name='L2se')),
        ('start_start', sk.line(b, a, name='L1ss'), sk.line(b, c, name='L2ss')),
        ('end_end', sk.line(a, b, name='L1ee'), sk.line(c, b, name='L2ee')),
    )


class TestSharedEndpointChain:
    """B1: a shared point must not make collinear order-dependent."""

    @pytest.mark.parametrize('order', ('L1_L2', 'L2_L1'))
    @pytest.mark.parametrize('reverse_second', (False, True))
    def test_both_orders_on_a_chain_are_under_by_one(self, order, reverse_second):
        sk = _sketch(mm)
        _a, _b, _c, l1, l2 = _chain(sk, reverse_second=reverse_second)
        first, second = (l1, l2) if order == 'L1_L2' else (l2, l1)
        assert len(_build_rows(sk, sk.collinear(first, second))) == 1
        before = entity_dof(sk)
        assert before.total_dof == 6
        sk.constrain(sk.collinear(first, second))
        after = entity_dof(sk)
        assert after.total_dof == 5
        assert after.status is UNDER
        assert diagnose_sketch(sk) is UNDER

    @pytest.mark.parametrize('order', ('L1_L2', 'L2_L1'))
    @pytest.mark.parametrize('reverse_second', (False, True))
    def test_fully_defined_chain_is_well_in_both_orders(
        self, solver, order, reverse_second,
    ):
        """fixed A, horizontal L1, both lengths — reviewer fixture."""
        sk = _sketch(mm)
        a, _b, _c, l1, l2 = _chain(sk, reverse_second=reverse_second)
        first, second = (l1, l2) if order == 'L1_L2' else (l2, l1)
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(l1),
            sk.length(l1) == 40.0 * mm,
            sk.length(l2) == 20.0 * mm,
            sk.collinear(first, second),
        )
        report = entity_dof(sk)
        assert report.status is WELL, report.status
        assert report.fully_defined
        assert diagnose_sketch(sk) is WELL
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.system_status is WELL
        assert not any('overconstrained' in w.lower() for w in result.warnings)
        _assert_rows_zero(result, 'A', 'B', *self._l2_names(reverse_second))

    @staticmethod
    def _l2_names(reverse_second):
        return ('C', 'A') if reverse_second else ('B', 'C')

    def test_every_shared_endpoint_pairing_emits_one_row(self):
        sk = _sketch(mm)
        for label, l1, l2 in _all_share_pairings(sk):
            assert len(_build_rows(sk, sk.collinear(l1, l2))) == 1, label
            assert len(_build_rows(sk, sk.collinear(l2, l1))) == 1, label


class TestCoincidentJoinedEndpoints:
    """S1: distinct endpoints already joined by coincident."""

    def test_coincident_endpoints_use_the_one_row_rule(self, solver):
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        b2 = sk.point(40.0 * mm, 1.0 * mm, name='B2')
        c = sk.point(55.0 * mm, 12.0 * mm, name='C')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b2, c, name='L2')
        sk.constrain(sk.coincident(b, b2))
        assert len(_build_rows(sk, sk.collinear(l1, l2))) == 1
        assert len(_build_rows(sk, sk.collinear(l2, l1))) == 1
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(l1),
            sk.length(l1) == 40.0 * mm,
            sk.length(l2) == 20.0 * mm,
            sk.collinear(l2, l1),
        )
        report = entity_dof(sk)
        assert report.status is WELL, report.status
        assert report.fully_defined
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.system_status is WELL
        assert not any('overconstrained' in w.lower() for w in result.warnings)


class TestAntiparallel:
    def test_antiparallel_lines_solve_collinear(self, solver):
        """S2: a reversed L2 stays reversed and lands on A's line."""
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(30.0 * mm, 8.0 * mm, name='C')
        d = sk.point(10.0 * mm, 16.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.collinear(l1, l2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        _assert_rows_zero(result)
        cx, _ = result.positions['C']
        dx, _ = result.positions['D']
        assert dx < cx
        da = _dir(result, 'A', 'B')
        db = _dir(result, 'C', 'D')
        assert da[0] * db[0] + da[1] * db[1] < 0


class TestSameLineRefused:
    def test_collinear_of_a_line_with_itself_is_refused(self):
        sk = _sketch(mm)
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        with pytest.raises(ValueError, match='two distinct lines'):
            sk.collinear(line, line)
