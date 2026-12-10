"""
tests/test_dof_findings_review.py
=================================
Review cases for the findings walk, the BLAS pin, row scales,
and solve parity with main.

Each test names the mutant it kills. Diagnosis uses the solve's
finite positions. A public ``entity_dof(sketch, *, should_stop)``
returns a partial report instead of raising.
"""

from __future__ import annotations

import inspect
import math
import os
import subprocess
import sys
import textwrap
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
import sympy as sp

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintBuilder,
    ConstraintSolver,
    ConstraintSystemStatus,
    DiagnosisStopped,
    SolveMethod,
    SolverConfig,
    entity_dof,
)
from kenforma.solver.solver import _dependency_findings, _row_scale, _tau
from kenforma.units import UnitSystem, degree, inch, meter, mm


UNDER = ConstraintSystemStatus.UNDERCONSTRAINED
OVER = ConstraintSystemStatus.OVERCONSTRAINED


def _codes(report):
    return [(finding.code, finding.label) for finding in report.findings]


def _pair(name, x0, y0, x1, y1, sketch):
    start = sketch.point(x0, y0, name=name + 'a')
    end = sketch.point(x1, y1, name=name + 'b')
    return sketch.line(start, end, name=name)


def _solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS,
        tol=1e-6,
        max_iter=2000,
        verbose=False,
        sympy_simplify=True,
    ))


def _inch_sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )


def _mm_sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


class TestPartialConstraint:
    def test_coincident_keeps_one_row_and_distance_conflicts(self):
        """A and P fixed, B on P. Horizontal, coincident, distance 6 mm.

        Dropping both coincident rows hides the distance conflict.
        The coincident stays redundant; the distance is the conflict.
        """
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        pin = sketch.point(10.0 * mm, 0.0 * mm, name='P')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(start, end, name='L')
        sketch.constrain(sketch.fixed_point(start))
        sketch.constrain(sketch.fixed_point(pin))
        sketch.constrain(sketch.horizontal(line))
        sketch.constrain(sketch.coincident(end, pin))
        sketch.constrain(sketch.distance(start, end) == 6.0 * mm)

        report = entity_dof(sketch)

        assert report.status is OVER
        assert _codes(report) == [
            ('redundant', 'coincident(B,P)'),
            ('conflicting', 'distance(A,B)'),
        ]


class TestScaledRankAgreesWithStatus:
    def test_equal_angle_on_half_millimetre_lines_is_under(self):
        """Absolute 1e-9 on the raw Jacobian calls this redundant."""
        sketch = _mm_sketch()
        first = _pair('L1', 0.0 * mm, 0.0 * mm, 0.5 * mm, 0.0 * mm, sketch)
        first_arm = _pair('M1', 0.0 * mm, 0.0 * mm, 0.0 * mm, 0.5 * mm, sketch)
        second = _pair('L2', 2.0 * mm, 0.0 * mm, 2.5 * mm, 0.0 * mm, sketch)
        second_arm = _pair('M2', 2.0 * mm, 0.0 * mm, 2.0 * mm, 0.5 * mm, sketch)
        sketch.constrain(sketch.equal_angle(first, first_arm, second, second_arm))

        report = entity_dof(sketch)

        assert report.status is UNDER
        assert report.findings == ()

    def test_duplicate_equal_angle_on_a_kilometre_is_redundant_and_over(self):
        """The same absolute cut sees both singular values and no finding."""
        sketch = _mm_sketch()
        origin = 1000.0 * meter
        span = 1000.0 * meter
        first = _pair('L1', origin, 0.0 * mm, origin + span, 0.0 * mm, sketch)
        first_arm = _pair('M1', origin, 0.0 * mm, origin, span, sketch)
        shifted = origin + 10.0 * meter
        second = _pair('L2', shifted, 0.0 * mm, shifted + span, 0.0 * mm, sketch)
        second_arm = _pair('M2', shifted, 0.0 * mm, shifted, span, sketch)
        sketch.constrain(
            sketch.equal_angle(first, first_arm, second, second_arm),
            sketch.equal_angle(first, first_arm, second, second_arm),
        )

        report = entity_dof(sketch)

        assert report.status is OVER
        assert _codes(report) == [
            ('redundant', 'equal_angle(L1,M1,L2,M2)'),
        ]


class TestTauUsesEntityBox:
    def test_one_micrometre_conflict_a_kilometre_from_the_origin(self):
        """Including the origin inflates tau and reads this as redundant."""
        sketch = _mm_sketch()
        base = 1000.0 * meter
        start = sketch.point(base, 0.0 * mm, name='A')
        end = sketch.point(base + 10.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10.0 * mm,
            sketch.distance(start, end) == 10.001 * mm,
        )

        report = entity_dof(sketch)

        assert _tau(sketch) == pytest.approx(1e-9)
        assert report.status is OVER
        assert _codes(report) == [('conflicting', 'distance(A,B)')]

    def test_gap_under_the_bbox_term_stays_redundant(self):
        """Removing the diagonal term makes this 2 nm gap conflicting."""
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(2000.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 2000.0 * mm,
            sketch.distance(start, end) == 2000.0 * mm + 2e-6 * mm,
        )

        report = entity_dof(sketch)

        assert _tau(sketch) == pytest.approx(2e-9)
        assert _tau(sketch) > 1e-9
        assert _codes(report) == [('redundant', 'distance(A,B)')]


class TestFindingsForMoreKinds:
    def test_duplicate_arc_radius_is_redundant_and_a_mismatch_conflicts(self):
        sketch = _mm_sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='O')
        arc = sketch.arc(center, 5.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        sketch.constrain(sketch.radius(arc) == 5.0 * mm, sketch.radius(arc) == 5.0 * mm)
        assert _codes(entity_dof(sketch)) == [('redundant', 'radius(A)')]

        other = _mm_sketch()
        center = other.point(0.0 * mm, 0.0 * mm, name='O')
        arc = other.arc(center, 5.0 * mm, 0.0 * degree, 90.0 * degree, name='A')
        other.constrain(other.radius(arc) == 5.0 * mm, other.radius(arc) == 8.0 * mm)
        assert _codes(entity_dof(other)) == [('conflicting', 'radius(A)')]

    def test_duplicate_circle_radius_is_redundant_and_a_mismatch_conflicts(self):
        sketch = _mm_sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='O')
        circle = sketch.circle(center, 5.0 * mm, name='C')
        sketch.constrain(
            sketch.radius(circle) == 5.0 * mm,
            sketch.radius(circle) == 5.0 * mm,
        )
        assert _codes(entity_dof(sketch)) == [('redundant', 'radius(C)')]

        other = _mm_sketch()
        center = other.point(0.0 * mm, 0.0 * mm, name='O')
        circle = other.circle(center, 5.0 * mm, name='C')
        other.constrain(
            other.radius(circle) == 5.0 * mm,
            other.radius(circle) == 8.0 * mm,
        )
        assert _codes(entity_dof(other)) == [('conflicting', 'radius(C)')]

    def test_duplicate_angle_is_redundant(self):
        """The target enters the angle row, so 30 against 40 is independent."""
        sketch = _mm_sketch()
        corner = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        right = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        up = sketch.point(0.0 * mm, 10.0 * mm, name='C')
        horizontal = sketch.line(corner, right, name='L1')
        vertical = sketch.line(corner, up, name='L2')
        sketch.constrain(
            sketch.angle(horizontal, vertical) == 90.0 * degree,
            sketch.angle(horizontal, vertical) == 90.0 * degree,
        )

        report = entity_dof(sketch)

        assert report.status is OVER
        assert _codes(report) == [('redundant', 'angle(L1,L2)')]

    def test_duplicate_tangent_is_redundant(self):
        sketch = _mm_sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='O')
        circle = sketch.circle(center, 5.0 * mm, name='C')
        start = sketch.point(0.0 * mm, 5.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 5.0 * mm, name='B')
        line = sketch.line(start, end, name='L')
        sketch.constrain(sketch.tangent(circle, line), sketch.tangent(circle, line))

        assert _codes(entity_dof(sketch)) == [('redundant', 'tangent(C,L)')]

    def test_duplicate_equal_angle_is_redundant(self):
        sketch = _mm_sketch()
        first = _pair('L1', 0.0 * mm, 0.0 * mm, 10.0 * mm, 0.0 * mm, sketch)
        first_arm = _pair('M1', 0.0 * mm, 0.0 * mm, 0.0 * mm, 10.0 * mm, sketch)
        second = _pair('L2', 20.0 * mm, 0.0 * mm, 30.0 * mm, 0.0 * mm, sketch)
        second_arm = _pair('M2', 20.0 * mm, 0.0 * mm, 20.0 * mm, 10.0 * mm, sketch)
        sketch.constrain(
            sketch.equal_angle(first, first_arm, second, second_arm),
            sketch.equal_angle(first, first_arm, second, second_arm),
        )

        assert _codes(entity_dof(sketch)) == [
            ('redundant', 'equal_angle(L1,M1,L2,M2)'),
        ]

    def test_duplicate_on_curve_is_redundant(self):
        sketch = _mm_sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='O')
        circle = sketch.circle(center, 5.0 * mm, name='C')
        point = sketch.point(5.0 * mm, 0.0 * mm, name='P')
        sketch.constrain(
            sketch.on_curve(point, circle),
            sketch.on_curve(point, circle),
        )

        assert _codes(entity_dof(sketch)) == [('redundant', 'on_curve(P,C)')]

    def test_sub_millimetre_distance_conflict(self):
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(0.45 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 0.4 * mm,
            sketch.distance(start, end) == 0.5 * mm,
        )

        report = entity_dof(sketch)

        assert report.status is OVER
        assert _codes(report) == [('conflicting', 'distance(A,B)')]

    def test_registration_order_picks_which_distance_is_the_conflict(self):
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(11.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 12 * mm,
            sketch.distance(start, end) == 10 * mm,
            sketch.distance(start, end) == 12 * mm,
        )

        assert _codes(entity_dof(sketch)) == [
            ('conflicting', 'distance(A,B) == 10 mm'),
            ('redundant', 'distance(A,B) == 12 mm'),
        ]

    def test_same_conflict_after_a_translation(self):
        sketch = _mm_sketch()
        start = sketch.point(50.0 * mm, 40.0 * mm, name='A')
        end = sketch.point(61.0 * mm, 40.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10.0 * mm,
            sketch.distance(start, end) == 12.0 * mm,
        )

        report = entity_dof(sketch)

        assert report.status is OVER
        assert _codes(report) == [('conflicting', 'distance(A,B)')]

    def test_half_micrometre_gap_on_ten_millimetres_is_conflicting(self):
        """‖U0^T (D r)‖ is about |ΔL| / sqrt(2), here 3.5e-7, above tau."""
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10.0 * mm,
            sketch.distance(start, end) == 10.0005 * mm,
        )

        report = entity_dof(sketch)

        assert _tau(sketch) == pytest.approx(1e-9)
        assert 0.0000005 / math.sqrt(2) > _tau(sketch)
        assert _codes(report) == [('conflicting', 'distance(A,B)')]


class TestFindingsStop:
    def test_should_stop_is_checked_between_constraints(self):
        class Expr:
            kind = 'horizontal'
            lhs = None
            rhs = None
            params = {}
            value = None
            origin = None

        first, second = Expr(), Expr()
        jacobian = np.array([[1.0, 0.0], [1.0, 0.0]])
        calls = {'n': 0}

        def should_stop():
            calls['n'] += 1
            return calls['n'] >= 3

        with pytest.raises(DiagnosisStopped) as caught:
            _dependency_findings(
                None,
                [(first, 0.0), (second, 0.0)],
                jacobian,
                np.array([0.0, 0.0]),
                np.array([1.0, 1.0]),
                should_stop=should_stop,
            )

        assert caught.value.rows_finished == 1


class TestRowScales:
    def test_distance_scale_is_one_over_two_target(self):
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        expr = sketch.distance(start, end) == 6.0 * mm

        assert _row_scale(expr, 0) == pytest.approx(1.0 / (2.0 * 0.006))

    def test_distance_scale_todo_names_2688(self):
        assert '#2688' in inspect.getsource(_row_scale)

    def test_trivial_first_row_does_not_renumber_the_inside_scale(self, monkeypatch):
        """Inside's squared row stays index 1 after the hinge is dropped."""
        sketch = _mm_sketch()
        inner_center = sketch.point(0.0 * mm, 0.0 * mm, name='I')
        outer_center = sketch.point(0.0 * mm, 0.0 * mm, name='O')
        inner = sketch.circle(inner_center, 2.0 * mm, name='A')
        outer = sketch.circle(outer_center, 10.0 * mm, name='B')
        expr = sketch.inside(inner, outer, 1.0 * mm)
        sketch.constrain(expr)
        real_build = ConstraintBuilder.build

        def drop_hinge(self, built):
            rows = real_build(self, built)
            if getattr(built, 'kind', None) == 'inside' and len(rows) >= 2:
                return [sp.Integer(0), *rows[1:]]
            return rows

        monkeypatch.setattr(ConstraintBuilder, 'build', drop_hinge)
        seen = []
        real_scale = _row_scale

        def spy(built, row):
            if getattr(built, 'kind', None) == 'inside':
                seen.append(row)
            return real_scale(built, row)

        monkeypatch.setattr('kenforma.solver.solver._row_scale', spy)
        entity_dof(sketch)

        assert seen == [1]
        assert real_scale(expr, 0) == pytest.approx(1.0)
        assert real_scale(expr, 1) == pytest.approx(1.0 / (2.0 * 0.007))


class TestBlasPin:
    def test_svd_is_inside_the_pin_and_lambdify_is_outside(self, monkeypatch):
        threadpoolctl = pytest.importorskip('threadpoolctl')
        state = {'depth': 0, 'svd_on': 0, 'svd_off': 0, 'lambdify_on': 0, 'lambdify': 0}
        real_limits = threadpoolctl.threadpool_limits

        @contextmanager
        def spy_limits(*args, **kwargs):
            state['depth'] += 1
            try:
                with real_limits(*args, **kwargs):
                    yield
            finally:
                state['depth'] -= 1

        monkeypatch.setattr(threadpoolctl, 'threadpool_limits', spy_limits)
        real_svd = np.linalg.svd

        def spy_svd(*args, **kwargs):
            if state['depth']:
                state['svd_on'] += 1
            else:
                state['svd_off'] += 1
            return real_svd(*args, **kwargs)

        monkeypatch.setattr(np.linalg, 'svd', spy_svd)
        real_lambdify = sp.lambdify

        def spy_lambdify(*args, **kwargs):
            state['lambdify'] += 1
            if state['depth']:
                state['lambdify_on'] += 1
            return real_lambdify(*args, **kwargs)

        monkeypatch.setattr(sp, 'lambdify', spy_lambdify)
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(11.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10.0 * mm,
            sketch.distance(start, end) == 12.0 * mm,
        )
        entity_dof(sketch)

        assert state['lambdify'] > 0
        assert state['lambdify_on'] == 0
        assert state['svd_on'] >= 1

    def test_solve_does_not_enter_the_pin(self, monkeypatch):
        threadpoolctl = pytest.importorskip('threadpoolctl')
        entered = {'n': 0}

        @contextmanager
        def spy_limits(*args, **kwargs):
            entered['n'] += 1
            yield

        monkeypatch.setattr(threadpoolctl, 'threadpool_limits', spy_limits)
        sketch = _inch_sketch()
        point = sketch.point(3.0 * inch, 4.0 * inch, name='A')
        sketch.constrain(sketch.coincident(point, sketch.origin))
        result = _solver().solve(sketch)

        assert result.status.name == 'CONVERGED'
        assert entered['n'] == 0


class TestWithoutThreadpoolctl:
    """#2698 follow-up (QA review S2): the BLAS pin is optional.

    ``threadpoolctl`` is in setup.py and the occ-gate 8.0.1 lock, but an
    env built without it must still diagnose and solve. Mutant killed:
    an unguarded ``from threadpoolctl import threadpool_limits`` in
    ``_single_thread_blas`` (ModuleNotFoundError from ``entity_dof``).
    """

    def _conflict(self):
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        pin = sketch.point(10.0 * mm, 0.0 * mm, name='P')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(start, end, name='L')
        sketch.constrain(sketch.fixed_point(start))
        sketch.constrain(sketch.fixed_point(pin))
        sketch.constrain(sketch.horizontal(line))
        sketch.constrain(sketch.coincident(end, pin))
        sketch.constrain(sketch.distance(start, end) == 6.0 * mm)
        return sketch

    def test_entity_dof_and_solve_run_with_threadpoolctl_blocked(self, monkeypatch):
        # None in sys.modules makes ``import threadpoolctl`` raise
        # ModuleNotFoundError even where it is installed.
        monkeypatch.setitem(sys.modules, 'threadpoolctl', None)

        report = entity_dof(self._conflict())

        assert report.status is OVER
        assert report.complete is True
        assert _codes(report) == [
            ('redundant', 'coincident(B,P)'),
            ('conflicting', 'distance(A,B)'),
        ]
        sketch = _inch_sketch()
        point = sketch.point(3.0 * inch, 4.0 * inch, name='A')
        sketch.constrain(sketch.coincident(point, sketch.origin))
        assert _solver().solve(sketch).status.name == 'CONVERGED'

    def test_fresh_interpreter_without_threadpoolctl_diagnoses(self):
        """No kenforma module is cached: the block is in place before import."""
        root = Path(__file__).resolve().parents[1]
        code = textwrap.dedent("""
            import sys
            sys.modules['threadpoolctl'] = None
            from kenforma.color import ColorRegistry
            from kenforma.sketch import Sketch, SketchPlane
            from kenforma.solver import entity_dof
            from kenforma.units import UnitSystem, mm
            sketch = Sketch(plane=SketchPlane.XY, units=UnitSystem('mm', 'degree'),
                            registry=ColorRegistry())
            a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
            b = sketch.point(11.0 * mm, 0.0 * mm, name='B')
            sketch.constrain(sketch.distance(a, b) == 10.0 * mm,
                             sketch.distance(a, b) == 12.0 * mm)
            report = entity_dof(sketch)
            assert 'threadpoolctl' not in {m.split('.')[0] for m in sys.modules
                                           if sys.modules[m] is not None}
            print('STATUS', report.status.name, report.complete)
        """)
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            p for p in (str(root), env.get('PYTHONPATH', '')) if p
        )
        done = subprocess.run(
            [sys.executable, '-c', code], cwd=root, env=env,
            capture_output=True, text=True, timeout=300,
        )

        assert done.returncode == 0, done.stderr[-2000:]
        assert 'STATUS OVERCONSTRAINED True' in done.stdout, done.stdout


class TestSolvedPositions:
    def _rough_rectangle(self, error_mm):
        """A fixed, H/V on four sides, lengths 5 and 10, plus length(CD)."""
        sketch = _mm_sketch()
        error = error_mm * mm
        corner_a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        corner_b = sketch.point(10.0 * mm + error, error, name='B')
        corner_c = sketch.point(10.0 * mm + error, 5.0 * mm + error, name='C')
        corner_d = sketch.point(error, 5.0 * mm + error, name='D')
        bottom = sketch.line(corner_a, corner_b, name='AB')
        right = sketch.line(corner_b, corner_c, name='BC')
        top = sketch.line(corner_c, corner_d, name='CD')
        left = sketch.line(corner_d, corner_a, name='DA')
        sketch.constrain(sketch.fixed_point(corner_a))
        sketch.constrain(sketch.horizontal(bottom), sketch.horizontal(top))
        sketch.constrain(sketch.vertical(right), sketch.vertical(left))
        sketch.constrain(
            sketch.length(left) == 5.0 * mm,
            sketch.length(bottom) == 10.0 * mm,
            sketch.length(top) == 10.0 * mm,
        )
        return sketch

    def test_tenth_millimetre_rough_rectangle_extra_is_redundant(self):
        """Drawn 0.1 mm off, the extra length is a conflict; solved, redundant.

        Kills a mutant that diagnoses only at the authored positions.
        #2706's variable scaling converges this sketch, so the
        finding is not provisional. The extra is still redundant
        at the solved point.
        """
        sketch = self._rough_rectangle(0.1)
        report = entity_dof(sketch)

        assert _codes(report) == [('redundant', 'length(CD)')]
        assert report.provisional is False
        assert all(not finding.provisional for finding in report.findings)

        solver = ConstraintSolver()

        def drawn(self, _sketch):
            return self._build_variable_registry(_sketch), True

        solver._diagnosis_point = drawn.__get__(solver, ConstraintSolver)
        authored = solver.entity_dof(sketch)

        assert _codes(authored) == [('conflicting', 'length(CD)')]

    def test_genuine_near_tau_conflict_stays_conflicting(self):
        """10 mm against 10.0005 mm still conflicts after the solve."""
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10.0 * mm,
            sketch.distance(start, end) == 10.0005 * mm,
        )

        report = entity_dof(sketch)

        assert _codes(report) == [('conflicting', 'distance(A,B)')]
        assert report.provisional is False
        assert report.complete is True

    def test_nonconverging_conflict_is_provisional(self):
        """10 mm against 12 mm does not converge. The code stays conflicting."""
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10 * mm,
            sketch.distance(start, end) == 12 * mm,
        )

        report = entity_dof(sketch)

        assert _codes(report) == [('conflicting', 'distance(A,B)')]
        assert report.provisional is True
        assert report.findings[0].provisional is True


class TestPartialStop:
    def test_stop_mid_loop_returns_an_incomplete_report(self):
        """The public hook does not raise. Findings so far stay."""
        sketch = _mm_sketch()
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        sketch.constrain(
            sketch.distance(start, end) == 10 * mm,
            sketch.distance(start, end) == 10 * mm,
            sketch.distance(start, end) == 12 * mm,
        )
        calls = {'n': 0}

        def never():
            calls['n'] += 1
            return False

        full = entity_dof(sketch, should_stop=never)
        assert full.complete is True
        assert calls['n'] >= 2

        seen = {'n': 0}

        def stop_before_last():
            seen['n'] += 1
            return seen['n'] >= calls['n']

        partial = entity_dof(sketch, should_stop=stop_before_last)

        assert partial.complete is False
        assert partial.constraints_processed == full.constraints_processed - 1
        assert [finding.code for finding in partial.findings] == ['redundant']
        assert all('12' not in finding.label for finding in partial.findings)
        assert any(
            finding.code == 'conflicting' and '12' in finding.label
            for finding in full.findings
        )


class TestPublicDiagnosisShape:
    def test_public_entity_dof_takes_should_stop(self):
        """Lead ruling: ``entity_dof(sketch, *, should_stop=None)``."""
        signature = inspect.signature(entity_dof)
        assert tuple(signature.parameters) == ('sketch', 'should_stop')
        stop = signature.parameters['should_stop']
        assert stop.kind is inspect.Parameter.KEYWORD_ONLY
        assert stop.default is None


# Measured on main 101b7531 with SolverConfig LBFGS tol 1e-6,
# max_iter 2000, sympy_simplify True. Positions are metres.
_MAIN_SOLVE = (
    {
        'name': 'origin',
        'status': 'CONVERGED',
        'system': 'WELL_CONSTRAINED',
        'rank': 2,
        'residual': 0.0,
        'positions': {'A': (0.0, 0.0), 'origin': (0.0, 0.0)},
    },
    {
        'name': 'coin2',
        'status': 'CONVERGED',
        'system': 'UNDERCONSTRAINED',
        'rank': 2,
        'residual': 0.0,
        'positions': {
            'A': (0.1016, 0.127),
            'B': (0.1016, 0.127),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'chain',
        'status': 'CONVERGED',
        'system': 'WELL_CONSTRAINED',
        'rank': 4,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.0, 0.0),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'horiz',
        'status': 'CONVERGED',
        'system': 'UNDERCONSTRAINED',
        'rank': 3,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.0762, 0.0),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'vert',
        'status': 'CONVERGED',
        'system': 'UNDERCONSTRAINED',
        'rank': 3,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.0, 0.0762),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'hv',
        'status': 'CONVERGED',
        'system': 'UNDERCONSTRAINED',
        'rank': 4,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.0762, 0.0),
            'C': (0.0, 0.1016),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'length',
        'status': 'CONVERGED',
        'system': 'WELL_CONSTRAINED',
        'rank': 4,
        'residual': 7.587680483922554e-15,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.1523999999999751, 0.0),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'par',
        'status': 'CONVERGED',
        'system': 'UNDERCONSTRAINED',
        'rank': 7,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.1016, 0.0),
            'C': (0.0, 0.0508),
            'D': (0.0762, 0.0508),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'perp',
        'status': 'CONVERGED',
        'system': 'UNDERCONSTRAINED',
        'rank': 7,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.1016, 0.0),
            'C': (0.0508, 0.0),
            'D': (0.0508, 0.0762),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'mid',
        'status': 'CONVERGED',
        'system': 'WELL_CONSTRAINED',
        'rank': 6,
        'residual': 0.0,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.1524, 0.0),
            'M': (0.0762, 0.0),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'equal',
        'status': 'CONVERGED',
        'system': 'WELL_CONSTRAINED',
        'rank': 8,
        'residual': 1.0656406312925526e-14,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.1016, 0.0),
            'C': (0.0, 0.0508),
            'D': (0.10159999999994755, 0.0508),
            'origin': (0.0, 0.0),
        },
    },
    {
        'name': 'rect',
        'status': 'CONVERGED',
        'system': 'WELL_CONSTRAINED',
        'rank': 8,
        'residual': 1.458565675211308e-14,
        'positions': {
            'A': (0.0, 0.0),
            'B': (0.15240000000003068, 0.0),
            'C': (0.15240000000003068, 0.10160000000009048),
            'D': (0.0, 0.10160000000009048),
            'origin': (0.0, 0.0),
        },
    },
)


def _build_sample(name: str):
    sketch = _inch_sketch()
    if name == 'origin':
        point = sketch.point(3.0 * inch, 4.0 * inch, name='A')
        sketch.constrain(sketch.coincident(point, sketch.origin))
    elif name == 'coin2':
        left = sketch.point(1.0 * inch, 2.0 * inch, name='A')
        right = sketch.point(4.0 * inch, 5.0 * inch, name='B')
        sketch.constrain(sketch.coincident(left, right))
    elif name == 'chain':
        left = sketch.point(2.0 * inch, 3.0 * inch, name='A')
        right = sketch.point(5.0 * inch, 6.0 * inch, name='B')
        sketch.constrain(
            sketch.coincident(left, sketch.origin),
            sketch.coincident(right, left),
        )
    elif name == 'horiz':
        start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        end = sketch.point(3.0 * inch, 2.0 * inch, name='B')
        line = sketch.line(start, end, name='L1')
        sketch.constrain(sketch.fixed_point(start), sketch.horizontal(line))
    elif name == 'vert':
        start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        end = sketch.point(2.0 * inch, 3.0 * inch, name='B')
        line = sketch.line(start, end, name='L1')
        sketch.constrain(sketch.fixed_point(start), sketch.vertical(line))
    elif name == 'hv':
        corner = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        right = sketch.point(3.0 * inch, 0.0 * inch, name='B')
        up = sketch.point(0.0 * inch, 4.0 * inch, name='C')
        across = sketch.line(corner, right, name='L1')
        rise = sketch.line(corner, up, name='L2')
        sketch.constrain(
            sketch.fixed_point(corner),
            sketch.horizontal(across),
            sketch.vertical(rise),
        )
    elif name == 'length':
        start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        end = sketch.point(3.0 * inch, 0.0 * inch, name='B')
        line = sketch.line(start, end, name='L1')
        sketch.constrain(
            sketch.fixed_point(start),
            sketch.horizontal(line),
            sketch.length(line) == 6.0,
        )
    elif name == 'par':
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(4.0 * inch, 0.0 * inch, name='B')
        c = sketch.point(0.0 * inch, 2.0 * inch, name='C')
        d = sketch.point(3.0 * inch, 3.0 * inch, name='D')
        first = sketch.line(a, b, name='L1')
        second = sketch.line(c, d, name='L2')
        sketch.constrain(
            sketch.fixed_point(a),
            sketch.fixed_point(b),
            sketch.fixed_point(c),
            sketch.parallel(first, second),
        )
    elif name == 'perp':
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(4.0 * inch, 0.0 * inch, name='B')
        c = sketch.point(2.0 * inch, 0.0 * inch, name='C')
        d = sketch.point(3.0 * inch, 3.0 * inch, name='D')
        first = sketch.line(a, b, name='L1')
        second = sketch.line(c, d, name='L2')
        sketch.constrain(
            sketch.fixed_point(a),
            sketch.fixed_point(b),
            sketch.fixed_point(c),
            sketch.perpendicular(first, second),
        )
    elif name == 'mid':
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(6.0 * inch, 0.0 * inch, name='B')
        mid = sketch.point(1.0 * inch, 0.0 * inch, name='M')
        line = sketch.line(a, b, name='L1')
        sketch.constrain(
            sketch.fixed_point(a),
            sketch.fixed_point(b),
            sketch.midpoint(mid, line),
        )
    elif name == 'equal':
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(4.0 * inch, 0.0 * inch, name='B')
        c = sketch.point(0.0 * inch, 2.0 * inch, name='C')
        d = sketch.point(2.0 * inch, 2.0 * inch, name='D')
        first = sketch.line(a, b, name='L1')
        second = sketch.line(c, d, name='L2')
        sketch.constrain(
            sketch.fixed_point(a),
            sketch.fixed_point(b),
            sketch.fixed_point(c),
            sketch.horizontal(second),
            sketch.equal(first, second),
        )
    elif name == 'rect':
        a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        b = sketch.point(5.0 * inch, 0.0 * inch, name='B')
        c = sketch.point(5.0 * inch, 3.0 * inch, name='C')
        d = sketch.point(0.0 * inch, 3.0 * inch, name='D')
        bottom = sketch.line(a, b, name='L1')
        right = sketch.line(b, c, name='L2')
        top = sketch.line(c, d, name='L3')
        left = sketch.line(d, a, name='L4')
        sketch.constrain(
            sketch.coincident(a, sketch.origin),
            sketch.horizontal(bottom),
            sketch.horizontal(top),
            sketch.vertical(right),
            sketch.vertical(left),
            sketch.length(bottom) == 6.0,
            sketch.length(right) == 4.0,
        )
    return sketch


class TestSolveMatchesMain:
    @pytest.mark.parametrize('expected', _MAIN_SOLVE, ids=[item['name'] for item in _MAIN_SOLVE])
    def test_sample_sketch_matches_main(self, expected):
        result = _solver().solve(_build_sample(expected['name']))
        assert result.status.name == expected['status']
        assert result.system_status.name == expected['system']
        assert result.jacobian_rank == expected['rank']
        assert result.residual == pytest.approx(expected['residual'], abs=1e-12)
        for name, (x_pos, y_pos) in expected['positions'].items():
            assert result.positions[name][0] == pytest.approx(x_pos, abs=1e-9)
            assert result.positions[name][1] == pytest.approx(y_pos, abs=1e-9)

    def test_failing_tangent_row_matches_main(self):
        """A zero-length tangent row stays active. Rank stays 1, residual nan."""
        sketch = _mm_sketch()
        center = sketch.point(0.0 * mm, 0.0 * mm, name='O')
        circle = sketch.circle(center, 5.0 * mm, name='C')
        start = sketch.point(10.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(start, end, name='L')
        sketch.constrain(sketch.tangent(circle, line))

        result = _solver().solve(sketch)

        assert result.status.name == 'UNDERCONSTRAINED'
        assert result.system_status.name == 'UNDERCONSTRAINED'
        assert result.jacobian_rank == 1
        assert math.isnan(result.residual)
        assert result.positions['A'][0] == pytest.approx(0.01, abs=1e-9)
        assert result.positions['A'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.positions['B'] == pytest.approx((0.01, 0.0), abs=1e-9)
        assert result.positions['O'] == pytest.approx((0.0, 0.0), abs=1e-9)
        assert result.positions['origin'] == pytest.approx((0.0, 0.0), abs=1e-9)
