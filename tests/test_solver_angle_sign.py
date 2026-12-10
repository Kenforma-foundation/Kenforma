"""
tests/test_solver_angle_sign.py
===============================
#3046 / #3253: a 90° two-line angle has two roots. ``sin(θ − 90°)``
is ``-dot``, zero at both +90° and −90°. L-BFGS can take either, and
hash-order walks of symbol names can change the path across
``PYTHONHASHSEED`` / xdist workers.

The solver locks the drawn winding so the nearer root stays. These
tests fail if that hinge is removed (the antipode is a root again)
or if a re-solve flips the signed heading.

#3253 pins the should-fixes from the #3248 reviews: far-side sketches
whose other constraints force the asked target still converge; a
relative tie band makes collinear / reversed / zero-length ties take
``+1``; one-line, non-90°, declaration-order, and align≈0 cases are
revert-sensitive.

#3259 pins the #3257 follow-ups: the yield moves only the free end
(a pivot-only ``above`` keeps −90°); coincident / distance /
on-line / H/V and a side constraint on ``line_a`` also yield; an
``above`` that requires the antipode takes the feasible root; the
far-side + ``above`` converge test asserts ``WELL_CONSTRAINED``.

#3265 round-1 fold: ``_pivot_of`` (shared vertex / coincident-to-origin),
constrained-length and antipode-ray distance, partners must be fixed.
#3265 R2: equality-only partner gate; ``above`` / ``left_of`` ungated.
Remaining non-convergence is #3266.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolveMethod,
    SolveStatus,
    SolverConfig,
    entity_dof,
)
from kenforma.solver.constraints import ConstraintBuilder, _ANGLE_ALIGN_TIE_REL
from kenforma.solver.variables import VariableRegistry
from kenforma.units import UnitSystem, degree, inch, mm


INCH_M = 0.0254
_N_LOOP = 50
_HASH_SEEDS = ('0', '1', '2', '7', '42', '100', '12345', '99991')

_SOLVE_SNIPPET = r'''
import math
from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.units import UnitSystem, degree, inch

sk = Sketch(plane=SketchPlane.XY,
            units=UnitSystem('inch', 'degree'),
            registry=ColorRegistry())
o = sk.point(0.0 * inch, 0.0 * inch, name='O')
p = sk.point(1.0 * inch, 0.0 * inch, name='P')
q = sk.point(1.0 * inch, 0.3 * inch, name='Q')
first = sk.line(o, p, name='first')
second = sk.line(o, q, name='second')
sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
             sk.length(second) == 1.0 * inch,
             sk.angle(first, second) == 90.0 * degree)
result = ConstraintSolver(SolverConfig(
    method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
    verbose=False, sympy_simplify=False,
)).solve(sk)
ox, oy = result.positions['O']
ex, ey = result.positions['Q']
print(f"{math.degrees(math.atan2(ey - oy, ex - ox)):.6f} {int(result.converged)}")
'''


def _builder(sk):
    """ConstraintBuilder over ``sk`` with every point registered free."""
    reg = VariableRegistry()
    for name, point in sk._points.items():
        reg.add_point(name, point.x, point.y, fixed=False)
    if 'origin' not in sk._points:
        reg.add_point('origin', 0.0, 0.0, fixed=True)
    return ConstraintBuilder(reg, sk)


def _solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _ninety_sketch(qy: float = 0.3):
    """Same geometry as ``test_a_ninety_degree_target_is_not_a_singularity``."""
    sk = Sketch(plane=SketchPlane.XY,
                units=UnitSystem('inch', 'degree'),
                registry=ColorRegistry())
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, qy * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree)
    return sk


def _angle_deg(result, origin='O', end='Q'):
    ox, oy = result.positions[origin]
    ex, ey = result.positions[end]
    return math.degrees(math.atan2(ey - oy, ex - ox))


def _angle_residuals_at(qy_si: float):
    """Angle residuals with Q placed at ``(0, qy_si)`` metres."""
    sk = _ninety_sketch(qy=0.3)
    reg = VariableRegistry()
    reg.add_point('origin', 0.0, 0.0, fixed=True)
    for name, point in sk._points.items():
        if name == 'origin':
            continue
        reg.add_point(name, point.x, point.y, fixed=False)
    builder = ConstraintBuilder(reg, sk)
    expr = next(item for item in sk.constraints if item.kind == 'angle')
    values = {
        reg.get('O_x').sym: 0.0,
        reg.get('O_y').sym: 0.0,
        reg.get('P_x').sym: INCH_M,
        reg.get('P_y').sym: 0.0,
        reg.get('Q_x').sym: 0.0,
        reg.get('Q_y').sym: qy_si,
    }
    return [float(residual.subs(values)) for residual in builder.build(expr)]


def test_the_reflected_ninety_is_not_a_root():
    """Fails on main: ``-dot`` is ~0 at both +90° and −90°.

    After the orientation hinge, Q starts above so only +90° is a
    root. Revert the product change and this assertion fails.
    """
    plus = _angle_residuals_at(INCH_M)
    minus = _angle_residuals_at(-INCH_M)
    assert plus, 'angle produced no residuals'
    assert max(abs(value) for value in plus) < 1e-12
    assert max(abs(value) for value in minus) > 1e-6


def test_a_start_above_solves_to_plus_ninety():
    result = _solver().solve(_ninety_sketch(0.3))
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_a_start_below_solves_to_minus_ninety():
    """Drawn winding below +X keeps the −90° root."""
    result = _solver().solve(_ninety_sketch(-0.3))
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_ninety_degree_sign_is_stable_across_fifty_in_process_solves():
    solver = _solver()
    angles = []
    for _ in range(_N_LOOP):
        result = solver.solve(_ninety_sketch(0.3))
        assert result.converged, result.summary()
        angles.append(_angle_deg(result))
    assert angles[0] == pytest.approx(90.0, abs=0.05)
    for angle in angles:
        assert angle == pytest.approx(angles[0], abs=0.05), angles


@pytest.mark.slow
def test_ninety_degree_sign_is_stable_across_hash_seeds():
    """Cross-process: hash-order flakes show up as a mixed sign here.

    On main (product change reverted) a seed that walks symbols in
    the other order can land on −90°. Every seed must stay +90°.
    Eight subprocesses each import sympy; marked slow (#3253 / KR-A N2).
    """
    angles = []
    for seed in _HASH_SEEDS:
        env = os.environ.copy()
        env['PYTHONHASHSEED'] = seed
        proc = subprocess.run(
            [sys.executable, '-c', _SOLVE_SNIPPET],
            capture_output=True, text=True, env=env, check=False,
        )
        assert proc.returncode == 0, (
            f'seed={seed} rc={proc.returncode}\n'
            f'{proc.stdout}\n{proc.stderr}'
        )
        angle_s, conv_s = proc.stdout.strip().split()
        assert conv_s == '1', f'seed={seed} did not converge: {proc.stdout}'
        angles.append(float(angle_s))
    assert angles[0] == pytest.approx(90.0, abs=0.05), angles
    for angle in angles:
        assert angle == pytest.approx(90.0, abs=0.05), angles


def _new_sketch():
    return Sketch(plane=SketchPlane.XY,
                  units=UnitSystem('inch', 'degree'),
                  registry=ColorRegistry())


def _opq(qy=-0.3, qx=1.0, *, reverse=False):
    """Standard O/P/Q two-line sketch. Coordinates in inches."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(qx * inch, qy * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(q, o, name='second') if reverse else sk.line(o, q, name='second')
    return sk, o, p, q, first, second


def _two_line_residuals(drawn_q, eval_q, target_deg, *, reverse_order=False):
    """Angle residuals with Q drawn at ``drawn_q`` and evaluated at ``eval_q``.

    Coordinates are inches. ``reverse_order`` registers entities and
    constraints backwards (KR-A S3c).
    """
    sk = _new_sketch()
    if reverse_order:
        q = sk.point(drawn_q[0] * inch, drawn_q[1] * inch, name='Q')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        second = sk.line(o, q, name='second')
        first = sk.line(o, p, name='first')
        sk.constrain(sk.angle(first, second) == target_deg * degree,
                     sk.length(second) == 1.0 * inch,
                     sk.fixed_point(p), sk.fixed_point(o))
    else:
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        q = sk.point(drawn_q[0] * inch, drawn_q[1] * inch, name='Q')
        first = sk.line(o, p, name='first')
        second = sk.line(o, q, name='second')
        sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                     sk.length(second) == 1.0 * inch,
                     sk.angle(first, second) == target_deg * degree)
    reg = VariableRegistry()
    for name, point in sk._points.items():
        reg.add_point(name, point.x, point.y, fixed=False)
    builder = ConstraintBuilder(reg, sk)
    expr = next(item for item in sk.constraints if item.kind == 'angle')
    values = {
        reg.get('O_x').sym: 0.0,
        reg.get('O_y').sym: 0.0,
        reg.get('P_x').sym: INCH_M,
        reg.get('P_y').sym: 0.0,
        reg.get('Q_x').sym: eval_q[0] * INCH_M,
        reg.get('Q_y').sym: eval_q[1] * INCH_M,
    }
    return [float(residual.subs(values)) for residual in builder.build(expr)]


def _one_line_residuals(drawn_q, eval_q, target_deg):
    """One-line ``sk.angle(line)`` residuals. Coordinates in inches."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    q = sk.point(drawn_q[0] * inch, drawn_q[1] * inch, name='Q')
    line = sk.line(o, q, name='only')
    sk.constrain(sk.fixed_point(o),
                 sk.length(line) == 1.0 * inch,
                 sk.angle(line) == target_deg * degree)
    reg = VariableRegistry()
    for name, point in sk._points.items():
        reg.add_point(name, point.x, point.y, fixed=False)
    builder = ConstraintBuilder(reg, sk)
    expr = next(item for item in sk.constraints if item.kind == 'angle')
    values = {
        reg.get('O_x').sym: 0.0,
        reg.get('O_y').sym: 0.0,
        reg.get('Q_x').sym: eval_q[0] * INCH_M,
        reg.get('Q_y').sym: eval_q[1] * INCH_M,
    }
    return [float(residual.subs(values)) for residual in builder.build(expr)]


def _assert_preferred_root(residuals_at_preferred, residuals_at_antipode):
    """Fails if the orientation hinge is removed: both sides become roots."""
    assert residuals_at_preferred, 'angle produced no residuals'
    assert max(abs(value) for value in residuals_at_preferred) < 1e-12
    assert max(abs(value) for value in residuals_at_antipode) > 1e-6


def test_far_side_held_on_plus_y_still_converges():
    """KR-A S1: drawn below +X, ``sk.above`` holds Q on +Y.

    On #3248 the far-side hinge made +90° infeasible. Narrowing yields
    to the side constraint so the asked target is a root again. Revert
    the S1 hunk (always lock the drawn antipode) and this fails to
    converge.
    """
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, -0.3 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)
    plus = _two_line_residuals((1.0, -0.3), (0.0, 1.0), 90.0)
    minus = _two_line_residuals((1.0, -0.3), (0.0, -1.0), 90.0)
    # The S1 sketch also carries ``above``; rebuild without it would
    # keep the drawn far-side lock. Rebuild *with* above via the same
    # drawn Q and evaluate the angle rows after the hinge sign flip.
    sk_rows = _new_sketch()
    o = sk_rows.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk_rows.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk_rows.point(1.0 * inch, -0.3 * inch, name='Q')
    first = sk_rows.line(o, p, name='first')
    second = sk_rows.line(o, q, name='second')
    sk_rows.constrain(sk_rows.fixed_point(o), sk_rows.fixed_point(p),
                      sk_rows.angle(first, second) == 90.0 * degree,
                      sk_rows.above(q, o))
    reg = VariableRegistry()
    for name, point in sk_rows._points.items():
        reg.add_point(name, point.x, point.y, fixed=False)
    builder = ConstraintBuilder(reg, sk_rows)
    expr = next(item for item in sk_rows.constraints if item.kind == 'angle')
    def _at(qx, qy):
        values = {
            reg.get('O_x').sym: 0.0,
            reg.get('O_y').sym: 0.0,
            reg.get('P_x').sym: INCH_M,
            reg.get('P_y').sym: 0.0,
            reg.get('Q_x').sym: qx * INCH_M,
            reg.get('Q_y').sym: qy * INCH_M,
        }
        return [float(residual.subs(values)) for residual in builder.build(expr)]
    _assert_preferred_root(_at(0.0, 1.0), _at(0.0, -1.0))
    assert plus  # drawn-below without above still has a far-side lock
    assert max(abs(value) for value in plus) > 1e-6
    assert max(abs(value) for value in minus) < 1e-12


def test_pivot_only_above_keeps_the_drawn_far_side():
    """#3259 / KR-A S1: yield must not swing the pivot.

    O is fixed at (0, 0), Q is drawn at (1, −0.3), and
    ``sk.above(r, o)`` holds an unrelated R at (3, 0.5). On
    77e1aaf2 the start-mover places O at the asked / antipode
    slots and that already-satisfied pivot constraint flips the
    hinge, so Q solves to +90°. After the fix only the free end
    moves and Q stays at −90°.

    Fails on main: ``_angle_deg(result) == pytest.approx(-90.0, abs=0.05)``
    (main returns +90.0).
    """
    sk, o, p, q, first, second = _opq()
    r = sk.point(3.0 * inch, 0.5 * inch, name='R')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(r),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(r, o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_above_forcing_the_antipode_takes_the_feasible_root():
    """#3266: held-base ``above`` that only fits the antipode takes it.

    Q is drawn on the asked +90° side. ``sk.above(o, q)`` requires
    Q below O. The only feasible root is −90°. Andrew's as-drawn
    rule (Oct 6) takes that forced root rather than reporting a
    conflict. The #3259 pin expected OVER; that encoded a flip
    the spec now requires.
    """
    sk, o, p, q, first, second = _opq(qy=0.3)
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(o, q))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)
    assert result.positions['Q'][1] <= result.positions['O'][1] + 1e-6


def test_coincident_on_free_end_yields_to_asked_target():
    """#3259 / KR-A S2: coincident on Q with a point on +Y.

    Fails on main: ``result.converged`` (main is OVERCONSTRAINED).
    """
    sk, o, p, q, first, second = _opq()
    t = sk.point(0.0 * inch, 1.0 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.coincident(q, t))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_distance_on_free_end_yields_to_asked_target():
    """#3259 / KR-A S2: distance on Q is only satisfiable on +Y.

    Fails on main: ``result.converged`` (main is OVERCONSTRAINED).
    """
    sk, o, p, q, first, second = _opq()
    t = sk.point(0.0 * inch, 2.0 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.distance(q, t) == 1.0 * inch)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_on_line_on_free_end_yields_to_asked_target():
    """#3259 / KR-A S2: ``on_curve`` onto a horizontal line at y = 1.

    Fails on main: ``result.converged`` (main is OVERCONSTRAINED).
    """
    sk, o, p, q, first, second = _opq()
    a = sk.point(-1.0 * inch, 1.0 * inch, name='A')
    b = sk.point(1.0 * inch, 1.0 * inch, name='B')
    guide = sk.line(a, b, name='guide')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.fixed_point(a), sk.fixed_point(b),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.on_curve(q, guide))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_horizontal_pairing_on_free_end_yields_to_asked_target():
    """#3259 / KR-A S2: horizontal H–Q with H fixed on +Y.

    Fails on main: ``result.converged`` (main is OVERCONSTRAINED).
    """
    sk, o, p, q, first, second = _opq()
    h = sk.point(2.0 * inch, 1.0 * inch, name='H')
    hv = sk.line(h, q, name='hv')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(h),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.horizontal(hv))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_side_constraint_on_line_a_yields_to_asked_target():
    """#3259 / KR-A S2: two-line form, side constraint on line_a.

    Second is fixed along +Y. First is drawn on the far side of
    +X. ``sk.left_of(o, p)`` requires P on +X — the asked
    direction of line_a for a 90° target. On 77e1aaf2 only
    line_b is scanned, so this stays OVERCONSTRAINED.

    Fails on main: ``result.converged`` (main is OVERCONSTRAINED).
    """
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(-1.0 * inch, -0.3 * inch, name='P')
    q = sk.point(0.0 * inch, 1.0 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(q),
                 sk.length(first) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.left_of(o, p))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result, origin='O', end='P') == pytest.approx(
        0.0, abs=0.05,
    )


def test_reversed_line_pivot_only_above_keeps_drawn_root():
    """#3265 B1(a): ``line(q, o)`` + ``coincident(o, origin)``.

    End is the pivot, held only by coincident-to-origin. A pivot-only
    ``above`` must not flip the drawn far-side root.

    Fails on main 77e1aaf2: heading is −90° (two-mover swings O).
    """
    sk, o, p, q, first, second = _opq(qy=0.3, qx=-1.0, reverse=True)
    r = sk.point(3.0 * inch, -0.5 * inch, name='R')
    sk.constrain(sk.coincident(o, sk.origin), sk.fixed_point(p),
                 sk.fixed_point(r),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(o, r))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    # Drawn far-side root for line(q, o) at q=(-1, 0.3) is Q at (0, +1)
    # (heading +90°). The asked root is −90°. Pre-fold / main move O
    # and flip to −90°.
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_drawn_into_pivot_above_on_free_end_converges():
    """#3265 B1(b) / start-mover: ``line(q, o)`` + ``above(t, q)``.

    Converges on main 77e1aaf2 (two-mover sees Q). Pre-fold head was
    OVERCONSTRAINED because the mover was the coincident-pinned pivot.

    Holds on main 77e1aaf2: WELL_CONSTRAINED at −90°.
    """
    sk, o, p, q, first, second = _opq(qy=1.0, qx=0.3, reverse=True)
    t = sk.point(2.0 * inch, 0.0 * inch, name='T')
    sk.constrain(sk.coincident(o, sk.origin), sk.fixed_point(p),
                 sk.fixed_point(t),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(t, q))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_chain_shared_vertex_pivot_only_above_keeps_drawn_root():
    """#3265 R2 B2 / A1(c): shared vertex B must not move.

    C=(1,+0.3), X fixed at (3,0.5), ``above(x, b)``. Holds on main
    and the tip at +90°. Fails on ba0e78ab (line_a moves B → −90°).
    """
    sk = _new_sketch()
    a = sk.point(1.0 * inch, 0.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    c = sk.point(1.0 * inch, 0.3 * inch, name='C')
    x = sk.point(3.0 * inch, 0.5 * inch, name='X')
    first = sk.line(a, b, name='first')
    second = sk.line(b, c, name='second')
    sk.constrain(sk.coincident(b, sk.origin), sk.fixed_point(a),
                 sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(x, b))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result, origin='B', end='C') == pytest.approx(
        90.0, abs=0.05,
    )


def test_length_mismatch_distance_keeps_feasible_root():
    """#3265 B2 case 1: authored length ≠ drawn length.

    Drawn |OQ| is 1.1 in; ``length == 1``. Distance 1.05 in from
    T at (0, 0.05) is met at −90° / L=1, not at +90°. Must keep
    −90° and converge (as on main).

    Coverage, holds on main (distance is not scanned). Fails on
    ba0e78ab (pre-fold used the drawn length and flipped).
    """
    sk, o, p, q, first, second = _opq(qy=-0.88, qx=0.66)
    t = sk.point(0.0 * inch, 0.05 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.distance(q, t) == 1.05 * inch)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_free_length_distance_on_both_rays_keeps_drawn_root():
    """#3265 B2 case 2: length free; antipode ray can still hit T.

    Q drawn at (1, −0.3), T at (0, 0.3), ``distance(q, t) == 0.744``.
    Main solves Q ≈ (0, −0.444) at −90°. Pre-fold flipped to +90°.

    Coverage, holds on main (distance is not scanned). Fails on
    ba0e78ab (pre-fold flipped to +90°).
    """
    sk, o, p, q, first, second = _opq()
    t = sk.point(0.0 * inch, 0.3 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.distance(q, t) == 0.744 * inch)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)
    assert result.positions['Q'][1] < 0.0


def test_free_partner_horizontal_keeps_drawn_root():
    """#3265 B3: ``horizontal(hv)`` with H free, drawn at y = +1.

    Both roots are feasible (H follows Q). Yield must not flip on
    drawing noise. Main keeps −90°.

    Coverage, holds on main (H/V is not scanned). Fails on
    ba0e78ab (pre-fold flipped to +90°).
    """
    sk, o, p, q, first, second = _opq()
    h = sk.point(2.0 * inch, 1.0 * inch, name='H')
    hv = sk.line(h, q, name='hv')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.horizontal(hv))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_both_ends_fixed_does_not_yield():
    """#3265 N: both ends fixed → ``_angle_side_forces_asked_target`` is False.

    Coverage, holds on main.
    """
    sk, o, p, q, first, second = _opq()
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(q),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, o))
    builder = _builder(sk)
    assert builder._angle_side_forces_asked_target(
        second, (0.0, 1.0), other_line=first,
    ) is False


def test_start_end_is_pivot_moves_the_start():
    """#3265 N: ``_pivot_of(line(q, o), line(o, p))`` is O (the end).

    Coverage for the start-mover branch. Holds on the folded detector.
    """
    sk, o, p, q, first, second = _opq(qy=1.0, qx=0.3, reverse=True)
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p))
    builder = _builder(sk)
    assert builder._pivot_of(second, first) is o


def test_equality_prefers_asked_threshold():
    """#3265 N: just-under 4× must not yield.

    Coverage, holds on main (helper is new; the inequality is the pin).
    """
    prefer = ConstraintBuilder._equality_prefers_asked
    assert prefer(1.0, 3.99) is False
    assert prefer(1.0, 4.0) is True
    assert prefer(1.0, 4.01) is True
    assert prefer(0.0, 1e-13) is False
    assert prefer(1.0, 1e-13) is False


def test_dimension_placed_partner_above_matches_main():
    """#3265 R2 B1 / QA2 NA1: R by horizontal+distance, above(q,r).

    Same as main 77e1aaf2: WELL_CONSTRAINED at +90°. OVER on 0198666d.
    """
    sk, o, p, q, first, second = _opq()
    r = sk.point(3.0 * inch, 0.5 * inch, name='R')
    guide = sk.line(o, r, name='guide')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.horizontal(guide), sk.distance(o, r) == 3.0 * inch,
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, r))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_dimension_located_pivot_above_matches_main():
    """#3265 R2 B1 / KR-B: O free, set by dimensions, above(q,o).

    Same as main 77e1aaf2: WELL_CONSTRAINED at +90°. OVER on 0198666d.
    """
    sk, o, p, q, first, second = _opq()
    sk.constrain(sk.fixed_point(p),
                 sk.horizontal(first), sk.length(first) == 1.0 * inch,
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_coincident_origin_far_side_above_matches_main():
    """#3265 R2 B1: O via coincident-to-origin, above(q,o).

    Same as main 77e1aaf2: WELL_CONSTRAINED at +90°.
    """
    sk, o, p, q, first, second = _opq()
    sk.constrain(sk.coincident(o, sk.origin), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_free_radius_circle_on_curve_keeps_drawn_root():
    """#3265 R2 S1: centre-fixed free-radius on_curve keeps −90° (as main)."""
    sk, o, p, q, first, second = _opq()
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    circ = sk.circle(c, 1.0 * inch, name='guide_c')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(c),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.on_curve(q, circ))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_sixty_degree_coincident_yields_to_asked_target():
    """#3265 R2: relative ray tolerance; 60° coincident yields to +60°."""
    sk, o, p, q, first, second = _opq(qy=-0.7)
    t = sk.point(math.cos(math.radians(60.0)) * inch,
                 math.sin(math.radians(60.0)) * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 60.0 * degree,
                 sk.coincident(q, t))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(60.0, abs=0.05)


def test_fixed_end_above_does_not_flip_shared_vertex():
    """#3265 R3 / QA2 NA3: a directly-fixed end is never a mover.

    A fixed, B coincident-to-origin, C=(1,0.3), X=(3,-0.5) fixed,
    ``above(a, x)``. WELL +90° on main and the tip; −90° on 95aeba7f.
    """
    sk = _new_sketch()
    a = sk.point(1.0 * inch, 0.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    c = sk.point(1.0 * inch, 0.3 * inch, name='C')
    x = sk.point(3.0 * inch, -0.5 * inch, name='X')
    first = sk.line(a, b, name='first')
    second = sk.line(b, c, name='second')
    sk.constrain(sk.fixed_point(a), sk.coincident(b, sk.origin),
                 sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(a, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result, origin='B', end='C') == pytest.approx(
        90.0, abs=0.05,
    )


def test_fixed_base_triangle_converges_below():
    """#3265 R4 / KR-A: P,Q fixed, O free, above(x,o).

    Converged with O below PQ (as main ebbd67da). OVER on 365fed00.
    """
    sk = _new_sketch()
    p = sk.point(2.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 0.0 * inch, name='Q')
    o = sk.point(1.0 * inch, 0.8 * inch, name='O')
    x = sk.point(5.0 * inch, -0.2 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(p), sk.fixed_point(q), sk.fixed_point(x),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(x, o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.positions['O'][1] < 0.0


def test_chain_fixed_end_above_does_not_flip_shared_vertex():
    """#3265 R4 / KR-B: A held by coincident(a,f)+fixed(f).

    WELL +90° on main and the tip; −90° on 365fed00.
    """
    sk = _new_sketch()
    a = sk.point(1.0 * inch, 0.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    c = sk.point(1.0 * inch, 0.3 * inch, name='C')
    x = sk.point(3.0 * inch, -0.5 * inch, name='X')
    f = sk.point(1.0 * inch, 0.0 * inch, name='F')
    first = sk.line(a, b, name='first')
    second = sk.line(b, c, name='second')
    sk.constrain(sk.coincident(a, f), sk.fixed_point(f),
                 sk.coincident(b, sk.origin), sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(a, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result, origin='B', end='C') == pytest.approx(
        90.0, abs=0.05,
    )


def test_start_mover_free_length_distance_keeps_drawn_root():
    """#3265 R4 / QA2 NA4: ``line(q, o)`` free-length distance.

    Start-mover ray must use −u. WELL, Q.y > 0, O→Q +90° (as main).
    OVER on 365fed00 / 0198666d.
    """
    sk, o, p, q, first, second = _opq(qy=1.0, qx=0.3, reverse=True)
    t = sk.point(0.5 * inch, 1.5 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.distance(q, t) == 0.6 * inch)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert result.positions['Q'][1] > 0.0
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_coincident_origin_a_dimension_placed_b_keeps_plus_ninety():
    """#3265 R4 / QA2 NA3 variant: A via origin, B by H+length.

    WELL +90° on main; −90° on 365fed00.
    """
    sk = _new_sketch()
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(-1.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 0.3 * inch, name='C')
    x = sk.point(2.0 * inch, -0.5 * inch, name='X')
    first = sk.line(a, b, name='first')
    second = sk.line(b, c, name='second')
    sk.constrain(sk.coincident(a, sk.origin),
                 sk.horizontal(first), sk.length(first) == 1.0 * inch,
                 sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(a, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result, origin='B', end='C') == pytest.approx(
        90.0, abs=0.05,
    )


def test_reverse_p_held_above_o_keeps_drawn_root():
    """#3266: ``line(q, o)`` + P fixed + ``above(x, o)`` must not yield.

    O is free; only one far end is held. The side constraint is
    met by moving O below X. Yielding the hinge (R4 two-mover on
    a single held far end) flips the drawn root. Sanity pin:
    main already keeps −1 (the asked O violates ``above``).
    """
    sk, o, p, q, first, second = _opq(qy=0.3, reverse=True)
    x = sk.point(5.0 * inch, -0.2 * inch, name='X')
    sk.constrain(sk.fixed_point(p), sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(x, o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.positions['O'][1] <= float(x.y) + 1e-7
    ox, oy = result.positions['O']
    px, py = result.positions['P']
    qx, qy = result.positions['Q']
    cross = (px - ox) * (oy - qy) - (py - oy) * (ox - qx)
    drawn_cross = (INCH_M - 0.0) * (0.0 - 0.3 * INCH_M)
    assert drawn_cross < 0.0
    assert cross < 0.0


def test_reverse_held_base_above_q_takes_antipode():
    """#3266: ``line(q, o)`` + O,P held + ``above(q, x)`` at y=2.

    Drawn winding is already the asked +90° root, but that
    half-plane cannot reach Q.y ≥ 2 in. The held base forces
    the antipode. Fails on main (OVER / no converge).
    """
    sk, o, p, q, first, second = _opq(qy=-0.3, reverse=True)
    x = sk.point(0.0 * inch, 2.0 * inch, name='X')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(x),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.positions['Q'][1] + 1e-6 >= float(x.y)


def test_held_base_length_keeps_drawn_thales_root():
    """#3280 KR-B B2: both fars held + length; drawn far root stays.

    P=(1, 1.5), Q=(2, 1) fixed, O drawn (1.3, 1.0), X=(5, 0.56).
    ``length(second)==1``, 90°, ``above(o, x)``. Both roots meet
    ``above``; the drawn root is the far one at O≈(1, 1). The
    48-sample 1e-4 m filter misses that root and yields to
    (1.4, 1.8). Fails on 60a4f3e2; passes on main.
    """
    sk = _new_sketch()
    o = sk.point(1.3 * inch, 1.0 * inch, name='O')
    p = sk.point(1.0 * inch, 1.5 * inch, name='P')
    q = sk.point(2.0 * inch, 1.0 * inch, name='Q')
    x = sk.point(5.0 * inch, 0.56 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(p), sk.fixed_point(q), sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(o, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    ox, oy = result.positions['O']
    assert ox == pytest.approx(1.0 * INCH_M, abs=0.05 * INCH_M)
    assert oy == pytest.approx(1.0 * INCH_M, abs=0.05 * INCH_M)


def test_dimension_placed_line_a_end_keeps_plus_ninety():
    """#3280 KR-B B3 / #3265 R3 S1: A placed by H+length, not fixed.

    B at the origin, C=(1, 0.3), X=(3, −0.5), ``above(a, x)``.
    Main: WELL +90° with A=(1, 0). Head yields to −90° or A=(−1, 0).
    """
    sk = _new_sketch()
    a = sk.point(1.0 * inch, 0.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    c = sk.point(1.0 * inch, 0.3 * inch, name='C')
    x = sk.point(3.0 * inch, -0.5 * inch, name='X')
    first = sk.line(a, b, name='first')
    second = sk.line(b, c, name='second')
    sk.constrain(sk.coincident(b, sk.origin),
                 sk.horizontal(first), sk.length(first) == 1.0 * inch,
                 sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(a, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result, origin='B', end='C') == pytest.approx(
        90.0, abs=0.05,
    )
    assert result.positions['A'][0] == pytest.approx(INCH_M, abs=1e-4)
    assert result.positions['A'][1] == pytest.approx(0.0, abs=1e-4)


def test_free_above_partner_keeps_drawn_root():
    """#3280 KR-B B4: free X on ``above(q, x)`` must not flip Q.

    O,P fixed, Q drawn (1, −0.3), X free (0, −0.5). The drawn
    −90° root is feasible by moving X down. Head and main yield
    to +90°. Andrew: fix main too.
    """
    sk, o, p, q, first, second = _opq(qy=-0.3)
    x = sk.point(0.0 * inch, -0.5 * inch, name='X')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.positions['Q'][1] < 0.0
    assert _angle_deg(result) == pytest.approx(-90.0, abs=0.05)


def test_plus_side_horizontal_keeps_drawn_root():
    """#3280 QA2 A1a: drawn +1 + horizontal(H at y=1) must not flip."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    h = sk.point(2.0 * inch, 1.0 * inch, name='H')
    hv = sk.line(h, q, name='hv')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(h),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.horizontal(hv))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_plus_side_vertical_keeps_drawn_root():
    """#3280 QA2 A1: drawn +1 + vertical(H at x=0) must not flip."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    h = sk.point(0.0 * inch, 2.0 * inch, name='H')
    hv = sk.line(h, q, name='hv')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(h),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.vertical(hv))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_plus_side_on_line_keeps_drawn_root():
    """#3280 QA2 A1b: drawn +1 + on_line at y=1 must not flip."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    a = sk.point(-1.0 * inch, 1.0 * inch, name='A')
    b = sk.point(1.0 * inch, 1.0 * inch, name='B')
    guide = sk.line(a, b, name='guide')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.fixed_point(a), sk.fixed_point(b),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.on_curve(q, guide))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_plus_side_free_length_coincident_keeps_drawn_root():
    """#3280 QA2 A1c: drawn +1 + free-length coincident to (0,1)."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    t = sk.point(0.0 * inch, 1.0 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.coincident(q, t))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_plus_side_free_length_distance_keeps_drawn_root():
    """#3280 QA2 A1d: drawn +1 + free-length distance 0.5 in."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    t = sk.point(0.0 * inch, 1.5 * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.distance(q, t) == 0.5 * inch)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.positions['Q'][1] > 0.0
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_plus_side_on_curve_circle_keeps_drawn_root():
    """#3280 QA2 A1e: drawn +1 + radius-locked circle, free length."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    c = sk.point(0.0 * inch, 1.0 * inch, name='C')
    circ = sk.circle(c, 0.2 * inch, name='guide_c')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(c),
                 sk.angle(first, second) == 90.0 * degree,
                 sk.on_curve(q, circ))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.positions['Q'][1] > 0.0
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_plus_side_one_line_horizontal_keeps_drawn_root():
    """#3280 QA2 A1f: one-line 30° + horizontal, drawn +1."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    q = sk.point(0.8 * inch, 0.5 * inch, name='Q')
    h = sk.point(3.0 * inch, 0.5 * inch, name='H')
    line = sk.line(o, q, name='only')
    hv = sk.line(h, q, name='hv')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(h),
                 sk.length(line) == 1.0 * inch,
                 sk.angle(line) == 30.0 * degree,
                 sk.horizontal(hv))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(30.0, abs=0.05)


def test_plus_side_re_solve_is_idempotent():
    """#3280 QA2 A1: solve, then solve again; positions unchanged."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    h = sk.point(2.0 * inch, 1.0 * inch, name='H')
    hv = sk.line(h, q, name='hv')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(h),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.horizontal(hv))
    first_result = _solver().solve(sk)
    assert first_result.converged, first_result.summary()
    qx, qy = first_result.positions['Q']
    sk2, o2, p2, q2, first2, second2 = _opq(
        qy=qy / INCH_M, qx=qx / INCH_M,
    )
    h2 = sk2.point(2.0 * inch, 1.0 * inch, name='H')
    hv2 = sk2.line(h2, q2, name='hv')
    sk2.constrain(
        sk2.fixed_point(o2), sk2.fixed_point(p2), sk2.fixed_point(h2),
        sk2.length(second2) == 1.0 * inch,
        sk2.angle(first2, second2) == 90.0 * degree,
        sk2.horizontal(hv2),
    )
    second_result = _solver().solve(sk2)
    assert second_result.converged, second_result.summary()
    assert second_result.positions['Q'][0] == pytest.approx(qx, abs=1e-9)
    assert second_result.positions['Q'][1] == pytest.approx(qy, abs=1e-9)
    assert _angle_deg(second_result) == pytest.approx(90.0, abs=0.05)


def test_nudge_does_not_move_unsigned_perpendicular():
    """#3280 KR-B S4: inequality nudge leaves a perpendicular root."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    x = sk.point(5.0 * inch, -2.0 * inch, name='X')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(x),
                 sk.length(second) == 1.0 * inch,
                 sk.perpendicular(first, second),
                 sk.above(o, x))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_sixty_three_degree_free_length_coincident_hits_ray():
    """#3265 R3 NN7: no length; 63° coincident reaches ``_ray_hits_circle``."""
    sk, o, p, q, first, second = _opq(qy=-0.7)
    t = sk.point(math.cos(math.radians(63.0)) * inch,
                 math.sin(math.radians(63.0)) * inch, name='T')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
                 sk.angle(first, second) == 63.0 * degree,
                 sk.coincident(q, t))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(63.0, abs=0.05)


def test_collinear_forward_tie_takes_asked_for_sign():
    """KR-A S2: collinear-forward at 90° is a true tie → +1 → +90°."""
    assert ConstraintBuilder._angle_align_sign(
        1.0, 0.0, 1.0, 0.0, math.pi / 2,
    ) == 1
    sk = _ninety_sketch(0.0)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_collinear_reversed_tie_takes_asked_for_sign():
    """KR-A S2: collinear-reversed leftover is inside the relative band.

    Without the band, ``cos(π/2) ≈ 6e-17`` makes align slightly
    negative and the hinge locks −90°. Revert the band and this
    signed pin fails.
    """
    assert ConstraintBuilder._angle_align_sign(
        1.0, 0.0, -1.0, 0.0, math.pi / 2,
    ) == 1
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(-1.0 * inch, 0.0 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)
    plus = _two_line_residuals((-1.0, 0.0), (0.0, 1.0), 90.0)
    minus = _two_line_residuals((-1.0, 0.0), (0.0, -1.0), 90.0)
    _assert_preferred_root(plus, minus)


def test_zero_length_drawn_line_tie_takes_asked_for_sign():
    """KR-A S2: zero-length operand is a tie (scale 0) → +1 → +90°."""
    assert ConstraintBuilder._angle_align_sign(
        1.0, 0.0, 0.0, 0.0, math.pi / 2,
    ) == 1
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 0.0 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


def test_align_near_zero_tie_takes_asked_for_sign():
    """KR-B S1: the align≈0 branch is +1, not leftover-sign.

    A 90°-from-target pair (target 0°, second line along +Y) is an
    exact halfway tie. Flip the band / ``>=`` to prefer −1 and this
    fails. A leftover just outside the band stays a real preference.
    """
    assert _ANGLE_ALIGN_TIE_REL == 1e-12
    assert ConstraintBuilder._angle_align_sign(
        1.0, 0.0, 0.0, 1.0, 0.0,
    ) == 1
    # |a||b| ≈ 1 so the band is 1e-12. A slightly negative align
    # inside that band is still a tie; ten times the band is not.
    inside = 0.5 * _ANGLE_ALIGN_TIE_REL
    assert ConstraintBuilder._angle_align_sign(
        1.0, 0.0, -inside, 1.0, 0.0,
    ) == 1
    outside = 10.0 * _ANGLE_ALIGN_TIE_REL
    assert ConstraintBuilder._angle_align_sign(
        1.0, 0.0, -outside, 1.0, 0.0,
    ) == -1


def test_one_line_leftward_zero_keeps_the_far_side():
    """KR-A S3a: one-line ``sk.angle(line) == 0°`` drawn left stays left.

    Primary ``dy = 0`` is a root at both 0° and 180°. Revert the
    one-line hinge and the +X evaluation becomes a root too.
    """
    left = _one_line_residuals((-1.0, 0.1), (-1.0, 0.0), 0.0)
    right = _one_line_residuals((-1.0, 0.1), (1.0, 0.0), 0.0)
    _assert_preferred_root(left, right)
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    q = sk.point(-1.0 * inch, 0.1 * inch, name='Q')
    line = sk.line(o, q, name='only')
    sk.constrain(sk.fixed_point(o),
                 sk.length(line) == 1.0 * inch,
                 sk.angle(line) == 0.0 * degree)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    heading = _angle_deg(result)
    assert heading == pytest.approx(180.0, abs=0.05)


def test_forty_five_antipode_is_not_a_root():
    """KR-A S3b / KR-B N2: non-90° hinge. 45° is a root; −135° is not.

    Revert the orientation hinge and both evaluations are ~0.
    """
    plus = math.cos(math.radians(45.0)), math.sin(math.radians(45.0))
    minus = math.cos(math.radians(-135.0)), math.sin(math.radians(-135.0))
    _assert_preferred_root(
        _two_line_residuals((1.0, 0.4), plus, 45.0),
        _two_line_residuals((1.0, 0.4), minus, 45.0),
    )
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, 0.4 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 45.0 * degree)
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(45.0, abs=0.05)


def test_reversed_declaration_order_keeps_the_same_signed_root():
    """KR-A S3c: entities and constraints declared backwards.

    The hinge sign is a function of authored coordinates, not
    insertion order. Revert the hinge and both orders have two
    roots — the antipode pin fails.
    """
    plus_fwd = _two_line_residuals((1.0, 0.3), (0.0, 1.0), 90.0)
    minus_fwd = _two_line_residuals((1.0, 0.3), (0.0, -1.0), 90.0)
    plus_rev = _two_line_residuals(
        (1.0, 0.3), (0.0, 1.0), 90.0, reverse_order=True,
    )
    minus_rev = _two_line_residuals(
        (1.0, 0.3), (0.0, -1.0), 90.0, reverse_order=True,
    )
    _assert_preferred_root(plus_fwd, minus_fwd)
    _assert_preferred_root(plus_rev, minus_rev)
    for left, right in zip(plus_fwd, plus_rev):
        assert left == pytest.approx(right, abs=1e-18)
    for left, right in zip(minus_fwd, minus_rev):
        assert left == pytest.approx(right, abs=1e-18)
    sk = _new_sketch()
    q = sk.point(1.0 * inch, 0.3 * inch, name='Q')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    second = sk.line(o, q, name='second')
    first = sk.line(o, p, name='first')
    sk.constrain(sk.angle(first, second) == 90.0 * degree,
                 sk.length(second) == 1.0 * inch,
                 sk.fixed_point(p), sk.fixed_point(o))
    result = _solver().solve(sk)
    assert result.converged, result.summary()
    assert _angle_deg(result) == pytest.approx(90.0, abs=0.05)


# ── #3280 r3: KR-B E1–E3 (comment 6025630793) + KR-A two-figure ────────

def _forced_arm(sk):
    # Same as test_far_side_held_on_plus_y_still_converges: above(q,o) forces +90.
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, -0.3 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.above(q, o))


def _independent_arm(sk, with_side):
    # R fixed, |RS| = 1, 60 deg from +X, S drawn at 50 deg: drawn root is +60.
    r = sk.point(3.0 * inch, 0.0 * inch, name='R')
    s = sk.point(3.5 * inch, 0.6 * inch, name='S')
    third = sk.line(r, s, name='third')
    sk.constrain(sk.fixed_point(r), sk.length(third) == 1.0 * inch,
                 sk.angle(third) == 60.0 * degree)
    if with_side:
        sk.constrain(sk.above(s, r))


def test_e1_second_angle_keeps_drawn_root():
    """KR-B E1: forced +90° arm + unrelated 60° arm keeps the 60° root."""
    sk = _new_sketch()
    _forced_arm(sk)
    _independent_arm(sk, with_side=False)
    res = _solver().solve(sk)
    assert res.converged
    assert res.positions['Q'][1] > 0.0          # forced +90
    assert res.positions['S'][1] > 0.0          # independent arm keeps +60


def test_e2_infeasible_antipode_elsewhere_still_converges():
    """KR-B E2: same sketch, second arm's flipped root made infeasible."""
    sk = _new_sketch()
    _forced_arm(sk)
    _independent_arm(sk, with_side=True)
    res = _solver().solve(sk)
    assert res.converged
    assert res.positions['Q'][1] > 0.0
    assert res.positions['S'][1] > 0.0


def test_e3_unrelated_conflict_does_not_flip_angle():
    """KR-B E3: unrelated conflict must not show the 90° arm flipped."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, 0.3 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    z1 = sk.point(4.0 * inch, 0.0 * inch, name='Z1')
    z2 = sk.point(5.0 * inch, 0.0 * inch, name='Z2')
    zz = sk.line(z1, z2, name='zz')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree,
                 sk.fixed_point(z1),
                 sk.length(zz) == 1.0 * inch,
                 sk.distance(z1, z2) == 2.0 * inch)
    res = _solver().solve(sk)
    assert not res.converged                   # genuinely conflicting
    assert res.positions['Q'][1] > 0.0         # drawn +90 winding still shown


def test_angle_c_sharing_o_with_violated_above_keeps_drawn_root():
    """KR-A B5: angle C shares O with a violated above(X, O).

    Forced +90 figure (c) plus C = angle(RS, OT)==60°, T free.
    X is drawn below O so above(X, O) is violated at the authored
    point. C's drawn +60 root is feasible. Sharing O must not
    select C for a flip, and the solve must keep T on +60.
    Fails on 71bc7563 (shared-point clause selects C).
    """
    sk = _new_sketch()
    _forced_arm(sk)
    o = sk._points['O']
    x = sk.point(0.0 * inch, -0.5 * inch, name='X')
    r = sk.point(3.0 * inch, 0.0 * inch, name='R')
    s = sk.point(4.0 * inch, 0.0 * inch, name='S')
    t = sk.point(0.5 * inch, 0.8660254037844386 * inch, name='T')
    rs = sk.line(r, s, name='rs')
    ot = sk.line(o, t, name='ot')
    angle_c = sk.angle(rs, ot) == 60.0 * degree
    sk.constrain(
        sk.above(x, o),
        sk.fixed_point(r), sk.fixed_point(s),
        sk.length(ot) == 1.0 * inch,
        angle_c,
    )
    sol = _solver()
    var_reg = sol._build_variable_registry(sk)
    _residuals, _warn, _items, labeled = sol._constraint_residuals(
        var_reg, sk, hinge_lock='drawn',
    )
    active = sol._active_drawn_angle_hinges(var_reg, labeled, 1e-6)
    assert id(angle_c) not in active
    res = sol.solve(sk)
    assert res.converged, res.summary()
    assert res.positions['Q'][1] > 0.0
    assert res.positions['T'][1] > 0.0


def test_kra_two_figure_free_arm_keeps_plus_ninety():
    """KR-A B4: forced +90 figure plus an unrelated 90° arm keeps +90.

    Not covered by E1 (E1's second arm is a free 60° from +X).
    """
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    t = sk.point(0.0 * inch, 1.0 * inch, name='T')
    q = sk.point(1.0 * inch, -0.3 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    r = sk.point(3.0 * inch, 0.0 * inch, name='R')
    s = sk.point(4.0 * inch, 0.0 * inch, name='S')
    u = sk.point(4.0 * inch, 0.3 * inch, name='U')
    rs = sk.line(r, s, name='rs')
    ru = sk.line(r, u, name='ru')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(t),
        sk.length(second) == 1.0 * inch,
        sk.coincident(q, t),
        sk.angle(first, second) == 90.0 * degree,
        sk.fixed_point(r), sk.fixed_point(s),
        sk.length(ru) == 1.0 * inch,
        sk.angle(rs, ru) == 90.0 * degree,
    )
    res = _solver().solve(sk)
    assert res.converged, res.summary()
    assert res.positions['Q'][1] > 0.0
    assert res.positions['U'][1] > 0.0


def test_as_drawn_pull_rejects_row_rise_below_tol():
    """QA2 A3: a satisfied residual row cannot rise toward tol."""
    from kenforma.solver.solver import _pull_residual_worsened

    r0 = [1e-16, 1e-16]
    r1 = [5e-7, 1e-16]  # 5e-7 < default tol 1e-6, but worse
    assert _pull_residual_worsened(r0, r1, 1e-16, 5e-7)
    assert not _pull_residual_worsened(r0, r0, 1e-16, 1e-16)
    # Old gate `max(|r_before|, tol)` would accept this rise.
    assert _pull_residual_worsened([1e-16], [9e-7], 1e-16, 9e-7)


# ── #3292 chunk 3: F1 / F3–F6 + E2E B5 ────────────────────────────────


def _chunk3_solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False, hierarchical=False,
    ))


def test_f1_just_over_tol_angle_row_keeps_drawn_root(monkeypatch):
    """#3292 F1: a drawn solve that just misses tol stays on its root.

    The drawn polish is forced just over ``tol`` and the angle is
    offered for a flip. Accepting that flip would walk to −90°.
    Fails on a0457097: ``flipped.converged`` is enough to switch roots.
    """
    from dataclasses import replace

    from kenforma.solver.solver import ConstraintSolver as SolverCls

    sk = _ninety_sketch(0.3)
    angle = next(item for item in sk.constraints if item.kind == 'angle')
    original_polish = SolverCls._polish
    calls = {'n': 0}

    def polish(self, *args, **kwargs):
        out = original_polish(self, *args, **kwargs)
        calls['n'] += 1
        if calls['n'] == 1:
            return replace(out, converged=False, residual=1.1e-6)
        return replace(out, residual=max(float(out.residual), 2.0e-7))

    def active(self, var_reg, labeled, tol, seed_values=None):
        return frozenset({id(angle)})

    monkeypatch.setattr(SolverCls, '_polish', polish)
    monkeypatch.setattr(SolverCls, '_active_drawn_angle_hinges', active)
    res = _chunk3_solver().solve(sk)
    assert res.positions['Q'][1] > 0.0
    assert _angle_deg(res) == pytest.approx(90.0, abs=0.05)


def test_f6_side_row_over_tol_stops_as_drawn_and_names_row():
    """#3292 F6: Lead 2 (a) — no retry; name the over-tol side row.

    Angle rows are met as drawn; only ``above(X,O)`` stays over tol
    (no line collapse). Geometry stays on the drawn +90 root.
    Fails on a0457097: the diagnostic string is absent.
    """
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 1.0 * inch, name='Q')
    x = sk.point(0.0 * inch, -0.5 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.fixed_point(x),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(x, o),
    )
    drawn_q = (float(q.x), float(q.y))
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    assert res.status is SolveStatus.OVERCONSTRAINED
    assert res.positions['Q'][1] > 0.0
    assert res.positions['Q'] == pytest.approx(drawn_q, abs=0.0, rel=0.0)
    assert res.errors[0] == (
        'Side row above(X,O) is over tolerance; sketch left as drawn '
        'because it could not be solved.'
    )


def test_f4_diagnose_matches_solve_and_entity_dof_on_forced_flip():
    """#3292 F4: diagnose uses the same chosen signs as solve / entity_dof."""
    sk, o, p, q, first, second = _opq(qy=0.3)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(o, q),
    )
    sol = _chunk3_solver()
    res = sol.solve(sk)
    assert res.converged, res.summary()
    assert res.positions['Q'][1] < 0.0
    diag = sol.diagnose(sk)
    dof = entity_dof(sk)
    assert diag is res.system_status
    assert dof.status is res.system_status
    assert diag is ConstraintSystemStatus.WELL_CONSTRAINED


def test_f5_chosen_signs_do_not_leak_after_edit():
    """#3292 F5: after an edit that makes the drawn sign valid, stay drawn."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, 0.3 * inch, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    above = sk.above(o, q)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        above,
    )
    sol = _chunk3_solver()
    first_res = sol.solve(sk)
    assert first_res.converged, first_res.summary()
    assert first_res.positions['Q'][1] < 0.0
    sk._constraints[:] = [c for c in sk._constraints if c is not above]
    from kenforma.solver.solver import _hinge_lock_for
    assert _hinge_lock_for(sk) == 'drawn'
    second_res = sol.solve(sk)
    assert second_res.converged, second_res.summary()
    assert second_res.positions['Q'][1] > 0.0
    assert _angle_deg(second_res) == pytest.approx(90.0, abs=0.05)
    assert getattr(sk, '_hinge_lock_used', None) == 'drawn'


def test_f3_failed_retry_restores_drawn_pins(monkeypatch):
    """#3292 F3: failed-retry restore re-applies the drawn polish pins."""
    from kenforma.solver.solver import ConstraintSolver as SolverCls

    sk, o, p, q, first, second = _opq(qy=0.3)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(q),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(o, q),
    )
    original = SolverCls._polish

    def polish(self, residuals, var_reg, sketch, **kwargs):
        out = original(self, residuals, var_reg, sketch, **kwargs)
        var = var_reg.get('P_x')
        if var is not None:
            var.fixed = True
        return out

    monkeypatch.setattr(SolverCls, '_polish', polish)
    sol = _chunk3_solver()
    res, var_reg = sol._solve_to_registry(sk, use_cache=False, write_cache=False)
    assert res.converged is False
    assert res.system_status is ConstraintSystemStatus.OVERCONSTRAINED
    assert var_reg.get('P_x').fixed is True


def test_e2e_b5_x_fixed_o_free_angle_c_keeps_drawn_root():
    """#3292 E2E B5: X fixed, O free, above(X,O) must not flip angle C."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    x = sk.point(0.0 * inch, -0.5 * inch, name='X')
    r = sk.point(3.0 * inch, 0.0 * inch, name='R')
    s = sk.point(4.0 * inch, 0.0 * inch, name='S')
    t = sk.point(0.5 * inch, 0.8660254037844386 * inch, name='T')
    rs = sk.line(r, s, name='rs')
    ot = sk.line(o, t, name='ot')
    sk.constrain(
        sk.fixed_point(x),
        sk.above(x, o),
        sk.fixed_point(r), sk.fixed_point(s),
        sk.length(ot) == 1.0 * inch,
        sk.angle(rs, ot) == 60.0 * degree,
    )
    res = _chunk3_solver().solve(sk)
    assert res.converged, res.summary()
    ox, oy = res.positions['O']
    tx, ty = res.positions['T']
    heading = math.degrees(math.atan2(ty - oy, tx - ox))
    assert heading == pytest.approx(60.0, abs=0.5)
    assert res.positions['T'][1] > res.positions['O'][1]


def _mm_sk():
    return Sketch(plane=SketchPlane.XY, units=UnitSystem('mm', 'degree'),
                  registry=ColorRegistry())


def _forced_mm_arm(length_mm, k=0, ox_m=0.0):
    sk = _mm_sk(); ox = ox_m * 1e3
    o = sk.point(ox * mm, 0.0 * mm, name='O')
    p = sk.point((ox + length_mm) * mm, 0.0 * mm, name='P')
    q = sk.point(ox * mm, length_mm * mm, name='Q')
    first = sk.line(o, p, name='first'); second = sk.line(o, q, name='second')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == length_mm * mm,
        sk.angle(first, second) == 90.0 * degree, sk.above(o, q),
        *[sk.length(first) == length_mm * mm for _ in range(int(k))])
    return sk


def _solve_h(sk, hierarchical):
    cfg = SolverConfig(method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
                       verbose=False, sympy_simplify=False, hierarchical=hierarchical)
    return ConstraintSolver(cfg).solve(sk)


@pytest.mark.parametrize('L,k,ox,h', [
    (2, 0, 0, False), (2, 0, 0, True), (3, 0, 0, False), (3, 0, 0, True),
    (3.5, 0, 0, False), (3.5, 0, 0, True), (5, 0, 0, False), (5, 0, 0, True),
    (5, 30, 0, False), (5, 30, 0, True), (10, 100, 0, False), (10, 100, 0, True),
    (25.4, 0, 0, False), (25.4, 0, 0, True), (3, 0, 1, False), (3, 0, 1, True),
])
def test_b1_forced_mm_arm_flips_to_minus_ninety(L, k, ox, h):
    """Forced +Y arm takes −90. Failed on 797299ca (F1 10× m² gate)."""
    res = _solve_h(_forced_mm_arm(L, k, ox), h)
    o, q = res.positions['O'], res.positions['Q']; span = L * 1e-3
    assert res.converged, res.summary(); assert q[1] < o[1]
    assert math.hypot(q[0] - o[0], q[1] - o[1]) > 0.2 * span
    stuck = abs((q[0] - o[0]) - 0.84 * span) < 0.08 * span and abs(q[1] - o[1]) < 0.08 * span
    assert not stuck


@pytest.mark.parametrize('h', [False, True])
def test_b1_one_metre_near_miss_stays_drawn(h):
    """1 m arm 5 µm short of +90 stays on the drawn root."""
    sk = _mm_sk()
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(1000.0 * mm, 0.0 * mm, name='P')
    q = sk.point(0.005 * mm, 1000.0 * mm, name='Q')
    a, b = sk.line(o, p, name='first'), sk.line(o, q, name='second')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.length(b) == 1000.0 * mm,
                 sk.angle(a, b) == 90.0 * degree)
    assert _solve_h(sk, h).positions['Q'][1] > 0.0


def test_a3a_f1_selector_skips_midband_unitless():
    """QA2 A3(a): unitless < 1e-3 inactive. Fails on a0457097 (worst>10×tol)."""
    sk = _mm_sk()
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(150.0 * mm, 0.0 * mm, name='P')
    q = sk.point(0.13 * mm, 150.0 * mm, name='Q')
    a, b = sk.line(o, p, name='first'), sk.line(o, q, name='second')
    sk.constrain(sk.angle(a, b) == 90.0 * degree)
    sol = ConstraintSolver(); reg = sol._build_variable_registry(sk)
    labeled = sol._constraint_residuals(reg, sk, hinge_lock='drawn')[3]
    assert sol._active_drawn_angle_hinges(reg, labeled, 1e-6) == frozenset()


def test_a3b_s5_central_j_clears_sub_mm_circle():
    """QA2 A3(b): R=0.5 mm, cap 5e-7. Fails if central is forced off."""
    import numpy as np
    from kenforma.solver.solver import _repolish_residuals
    radius = 0.5e-3
    class _Toy:
        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0]**2 + vec[1]**2 - radius**2,
                             math.hypot(float(vec[0]), float(vec[1])) - radius])
    out = _repolish_residuals(_Toy(), np.array([radius + 1e-7, 0.0]), cap=5e-7)
    assert float(np.max(np.abs(_Toy().residual_vector(out)))) < 1e-10


def test_a3c_f5_clears_cache_when_prev_lock_is_flip_set(monkeypatch):
    """QA2 A3(c): fails if cache clear is dropped for a prior flip set."""
    from kenforma.solver import solver as solver_mod
    hits = []; orig = solver_mod._SKETCH_CACHE.clear
    monkeypatch.setattr(
        solver_mod._SKETCH_CACHE, 'clear',
        lambda sk, reg: hits.append(True) or orig(sk, reg))
    sk, o, p, q, first, second = _opq(qy=0.3)
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                 sk.length(second) == 1.0 * inch,
                 sk.angle(first, second) == 90.0 * degree, sk.above(o, q))
    sol = _chunk3_solver()
    assert sol.solve(sk).positions['Q'][1] < 0.0
    sol.solve(sk); assert hits


# ── #3292 chunk 4: F6 restore / F1 / S5 / A4 / N1 ─────────────────────

_SIDE_ROW_AS_DRAWN = (
    'Side row above(X,O) is over tolerance; sketch left as drawn '
    'because it could not be solved.'
)
_SIDE_ROW_WITHOUT_FLIPPING = (
    'Side row above(X,O) is over tolerance; sketch left as drawn '
    'because it could not be solved without flipping.'
)
_SIDE_ROW_XQ = (
    'Side row above(X,Q) is over tolerance; sketch left as drawn '
    'because it could not be solved.'
)
_F6_GENERIC_AS_DRAWN = 'could not be solved; sketch left as drawn'


def _f6_q_free_inexact():
    """Q free at 0.9 in; length == 1 in; ``above(X,O)`` violated."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 0.9 * inch, name='Q')
    x = sk.point(0.0 * inch, -0.5 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.fixed_point(x),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(x, o),
    )
    return sk


def _f6_xq_repro(*, with_angle=True):
    """KR-A B1: O, P, X fixed; Q free; ``above(X,Q)``. X below both roots."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 1.0 * inch, name='Q')
    x = sk.point(0.0 * inch, -1.5 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    items = [
        sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(x),
        sk.length(second) == 1.0 * inch,
    ]
    if with_angle:
        items.append(sk.angle(first, second) == 90.0 * degree)
    items.append(sk.above(x, q))
    sk.constrain(*items)
    return sk


def _authored_positions(sk):
    return {
        name: (float(pt.x), float(pt.y)) for name, pt in sk._points.items()
    }


def _assert_geometry_as_authored(res, drawn):
    for name, xy in drawn.items():
        assert res.positions[name] == pytest.approx(xy, abs=0.0, rel=0.0)


def _assert_side_row(res, sentence):
    matches = [err for err in res.errors if err == sentence]
    assert matches, res.errors
    assert matches[0] == sentence


def test_f6_inexact_authored_q_still_names_side_row():
    """#3309 KR-B S-a / KR-A B1: side-row text at the restored points."""
    sk = _f6_q_free_inexact()
    drawn = _authored_positions(sk)
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    assert res.status is SolveStatus.OVERCONSTRAINED
    _assert_geometry_as_authored(res, drawn)
    _assert_side_row(res, _SIDE_ROW_AS_DRAWN)


def test_f6_mixed_conflict_inexact_q_still_names_side_row():
    """#3309 KR-B S-a: mixed ``left_of`` toy, Q free at 0.9 in."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 0.9 * inch, name='Q')
    x = sk.point(0.5 * inch, 0.0 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.fixed_point(x),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.left_of(x, o),
    )
    drawn = _authored_positions(sk)
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    assert res.status is SolveStatus.OVERCONSTRAINED
    _assert_geometry_as_authored(res, drawn)
    sentence = (
        'Side row left_of(X,O) is over tolerance; sketch left as drawn '
        'because it could not be solved.'
    )
    _assert_side_row(res, sentence)


def test_f6_xq_free_names_side_row_with_and_without_angle():
    """KR-A B1: Q free, ``above(X,Q)`` — with and without the angle row."""
    for with_angle in (True, False):
        sk = _f6_xq_repro(with_angle=with_angle)
        drawn = _authored_positions(sk)
        res = _chunk3_solver().solve(sk)
        assert res.converged is False
        _assert_geometry_as_authored(res, drawn)
        _assert_side_row(res, _SIDE_ROW_XQ)


def test_f6_restore_result_describes_authored_point():
    """KR-A (b) / QA2 A2: residual is the restored-point polish RMS.

    Hand-computed: squared-length miss ``|0.9² − 1|`` in² plus the
    0.5 in ``above(X,O)`` hinge, over the 10 labeled rows (6 fixed
    zeros + length + 2 angle + above). Does not call ``_labeled_rms``.
    """
    sk = _f6_q_free_inexact()
    length_row = abs((0.9 ** 2 - 1.0 ** 2) * INCH_M ** 2)
    side_row = 0.5 * INCH_M
    expected = math.sqrt((length_row ** 2 + side_row ** 2) / 10)
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    assert res.status is SolveStatus.OVERCONSTRAINED
    assert res.residual == pytest.approx(expected, abs=1e-15, rel=0.0)
    assert res.system_status is ConstraintSystemStatus.OVERCONSTRAINED


def test_f6_restored_residual_never_below_tol_when_not_converged():
    """QA2 A3: polish-metric residual ≥ tol when converged is False."""
    sol = _chunk3_solver()
    res = sol.solve(_f6_q_free_inexact())
    assert res.converged is False
    assert res.residual >= sol._config.tol


def test_f6_wording_without_flipping_when_f1_refuses(monkeypatch):
    """KR-B S-b: keep 'without flipping' only when F1 refused a flip."""
    from dataclasses import replace

    from kenforma.solver.solver import ConstraintSolver as SolverCls

    sk = _f6_q_free_inexact()
    angle = next(item for item in sk.constraints if item.kind == 'angle')
    original_polish = SolverCls._polish
    calls = {'n': 0}

    def polish(self, *args, **kwargs):
        out = original_polish(self, *args, **kwargs)
        calls['n'] += 1
        if calls['n'] == 1:
            return replace(out, converged=False, residual=1.1e-6)
        return replace(
            out, converged=True,
            residual=max(float(out.residual), 2.0e-7),
        )

    def active(self, var_reg, labeled, tol, seed_values=None):
        return frozenset({id(angle)})

    monkeypatch.setattr(SolverCls, '_polish', polish)
    monkeypatch.setattr(SolverCls, '_active_drawn_angle_hinges', active)
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    _assert_side_row(res, _SIDE_ROW_WITHOUT_FLIPPING)


def test_s5_repolish_uses_central_j_when_cap_sub_mm():
    """Lead 2 A2: central J when cap < 1e-6. Fails with central=False.

    Residual outcomes of the sub-mm circle and several exp/quart
    toys differ only at ≲1e-15 (QA2 / KR-B). The product path is
    pinned by the central stencil (x−eps is sampled).
    """
    import numpy as np
    from kenforma.solver.solver import _repolish_residuals

    seen = []

    class _Rec:
        def residual_vector(self, x):
            v = float(np.asarray(x, dtype=float).reshape(-1)[0])
            seen.append(v)
            return np.array([v * v - 1e-8])

    x0 = np.array([1.1e-4])
    _repolish_residuals(_Rec(), x0, cap=5e-7)
    minus = x0[0] - 1e-8
    assert any(abs(sample - minus) < 1e-15 for sample in seen)


def test_f1_e2e_stalled_near_miss_stays_drawn(monkeypatch):
    """Lead 2 A3 / KR-B S-2: F1 runs on the failed polish, not only at drawn.

    Q is pinned at a 1 m / 0.5 mm near-miss (δ/L ≈ 5e-4). The real
    solve's polish stays in that band (unitless < 1e-3, worst > tol).
    F1 returns empty; Q stays on +Y. Fails if the selector is
    ``worst > tol`` (that call during solve is non-empty).
    """
    from kenforma.solver.solver import ConstraintSolver as SolverCls
    from kenforma.solver.solver import _FLIP_UNITLESS

    L = 1000.0
    delta = 0.5
    sk = _mm_sk()
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(L * mm, 0.0 * mm, name='P')
    q = sk.point(delta * mm, L * mm, name='Q')
    first, second = sk.line(o, p, name='first'), sk.line(o, q, name='second')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(q),
        sk.length(second) == L * mm,
        sk.angle(first, second) == 90.0 * degree,
    )
    calls = []
    original = SolverCls._active_drawn_angle_hinges

    def spy(self, var_reg, labeled, tol, seed_values=None):
        result = original(self, var_reg, labeled, tol, seed_values)
        angle = next(item for item in sk.constraints if item.kind == 'angle')
        worst = 0.0
        for pair in labeled:
            if pair[0] is angle:
                worst = max(
                    worst,
                    self._eval_labeled_row(
                        pair[1], var_reg.full_substitution_dict(),
                    ),
                )
        calls.append((result, worst, worst / self._angle_scale(angle, var_reg)))
        return result

    monkeypatch.setattr(SolverCls, '_active_drawn_angle_hinges', spy)
    res = _chunk3_solver().solve(sk)
    assert calls, 'F1 must run on the failed polish'
    result, worst, unitless = calls[-1]
    assert unitless < _FLIP_UNITLESS
    assert worst > 1e-6
    assert result == frozenset()
    assert res.converged is False
    assert res.positions['Q'][1] > 0.0

    sib = _mm_sk()
    so = sib.point(0.0 * mm, 0.0 * mm, name='O')
    sp = sib.point(L * mm, 0.0 * mm, name='P')
    sq = sib.point(delta * mm, L * mm, name='Q')
    sa, sb = sib.line(so, sp, name='first'), sib.line(so, sq, name='second')
    sib.constrain(
        sib.fixed_point(so), sib.fixed_point(sp),
        sib.length(sb) == L * mm,
        sib.angle(sa, sb) == 90.0 * degree,
    )
    sol = _chunk3_solver()
    sreg = sol._build_variable_registry(sib)
    sangle = next(item for item in sib.constraints if item.kind == 'angle')
    seeds = {v.name: v.value for v in sreg.all_vars}
    flip_res, _w, _items, _lab = sol._constraint_residuals(
        sreg, sib, hinge_lock=frozenset({id(sangle)}),
    )
    flipped = sol._polish(
        flip_res, sreg, sib,
        use_cache=False, write_cache=False, seed_values=seeds,
    )
    assert flipped.converged is True
    assert float(flipped.residual) < 1e-11


def test_f1_selector_1m_5um_is_inactive():
    """KR-B N-c: selector-level 1 m / 5 µm pin."""
    sk = _mm_sk()
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(1000.0 * mm, 0.0 * mm, name='P')
    q = sk.point(0.005 * mm, 1000.0 * mm, name='Q')
    first, second = sk.line(o, p, name='first'), sk.line(o, q, name='second')
    sk.constrain(sk.angle(first, second) == 90.0 * degree)
    sol = ConstraintSolver()
    reg = sol._build_variable_registry(sk)
    labeled = sol._constraint_residuals(reg, sk, hinge_lock='drawn')[3]
    assert sol._active_drawn_angle_hinges(reg, labeled, 1e-6) == frozenset()


def test_f1_selector_innocent_coupled_angle_10mm():
    """KR-B S-1 / N-c: innocent 60° at ≤10 mm is solved and stays on +60."""
    sk = _mm_sk()
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    x = sk.point(0.0 * mm, -4.0 * mm, name='X')
    r = sk.point(8.0 * mm, 0.0 * mm, name='R')
    s = sk.point(10.0 * mm, 0.0 * mm, name='S')
    t = sk.point(5.2 * mm, 8.4 * mm, name='T')
    rs = sk.line(r, s, name='rs')
    ot = sk.line(o, t, name='ot')
    sk.constrain(
        sk.fixed_point(x),
        sk.above(x, o),
        sk.fixed_point(r), sk.fixed_point(s),
        sk.length(ot) == 10.0 * mm,
        sk.angle(rs, ot) == 60.0 * degree,
    )
    drawn_t = (float(t.x), float(t.y))
    res = _chunk3_solver().solve(sk)
    assert res.converged, res.summary()
    assert res.positions['T'] != pytest.approx(drawn_t, abs=0.0, rel=0.0)
    ox, oy = res.positions['O']
    tx, ty = res.positions['T']
    heading = math.degrees(math.atan2(ty - oy, tx - ox))
    assert heading == pytest.approx(60.0, abs=0.5)
    assert ty > oy


def test_a4_stored_nan_ignored_diagnose_matches_authored():
    """QA2 A4: non-finite stored values are ignored. Fails on main."""
    sk, o, p, q, first, second = _opq(qy=1.0, qx=0.0)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
    )
    sol = _chunk3_solver()
    authored = sol.diagnose(sk)
    assert sol.solve(sk).converged
    sk._hinge_lock_values = {
        key: float('nan') for key in sk._hinge_lock_values
    }
    assert sol.diagnose(sk) == authored


def test_a4_diagnose_entity_dof_diagnose_same_status():
    """QA2 A4: diagnose → entity_dof → diagnose status is stable."""
    sk, o, p, q, first, second = _opq(qy=1.0, qx=0.0)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
    )
    sol = _chunk3_solver()
    first_status = sol.diagnose(sk)
    entity_dof(sk)
    second_status = sol.diagnose(sk)
    assert second_status == first_status


def test_n1_a5_radius_edit_falls_back_to_drawn():
    """N1/A5: a radius-only edit misses the fingerprint. Fails on main."""
    from kenforma.solver.solver import _hinge_lock_for

    sk, o, p, q, first, second = _opq(qy=0.3)
    circle = sk.circle(o, 0.5 * inch, name='C')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(o, q),
    )
    sol = _chunk3_solver()
    assert sol.solve(sk).positions['Q'][1] < 0.0
    assert _hinge_lock_for(sk) != 'drawn'
    circle._radius_si = 0.6 * INCH_M
    assert _hinge_lock_for(sk) == 'drawn'


def test_n1_a5_constraint_value_edit_falls_back_to_drawn():
    """N1/A5: an in-place constraint value edit misses. Fails on main."""
    from kenforma.solver.solver import _hinge_lock_for

    sk, o, p, q, first, second = _opq(qy=0.3)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(o, q),
    )
    sol = _chunk3_solver()
    assert sol.solve(sk).positions['Q'][1] < 0.0
    assert _hinge_lock_for(sk) != 'drawn'
    length = next(item for item in sk.constraints if item.kind == 'length')
    length.value = 1.1 * inch
    assert _hinge_lock_for(sk) == 'drawn'


def test_n1_trivial_solve_clears_stale_hinge_values():
    """KR-A N1: a later trivial solve must not keep stale values."""
    sk, o, p, q, first, second = _opq(qy=1.0, qx=0.0)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
    )
    sol = _chunk3_solver()
    assert sol.solve(sk).converged
    assert sk._hinge_lock_values
    sk._constraints.clear()
    sol.solve(sk)
    assert sk._hinge_lock_values == {}


def test_f6_mixed_conflict_generic_as_drawn_fallback():
    """KR-B S-3: restore with no side row over tol at authored → generic."""
    sk = _new_sketch()
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(0.0 * inch, 1.0 * inch, name='Q')
    x = sk.point(0.0 * inch, 1.2 * inch, name='X')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(x),
        sk.length(second) == 1.0 * inch,
        sk.length(second) == 2.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(x, q),
    )
    drawn = _authored_positions(sk)
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    _assert_geometry_as_authored(res, drawn)
    assert _F6_GENERIC_AS_DRAWN in res.errors
    assert res.errors[res.errors.index(_F6_GENERIC_AS_DRAWN)] == (
        _F6_GENERIC_AS_DRAWN
    )


def test_f6_relabel_converged_status_to_overconstrained(monkeypatch):
    """KR-B N-1: F6 relabels polish CONVERGED → OVERCONSTRAINED."""
    from dataclasses import replace

    from kenforma.solver.solver import ConstraintSolver as SolverCls

    original = SolverCls._polish

    def polish(self, *args, **kwargs):
        out = original(self, *args, **kwargs)
        if out.converged:
            return out
        return replace(out, status=SolveStatus.CONVERGED)

    monkeypatch.setattr(SolverCls, '_polish', polish)
    res = _chunk3_solver().solve(_f6_xq_repro())
    assert res.converged is False
    assert res.status is SolveStatus.OVERCONSTRAINED


def test_f6_wording_flip_tried_and_failed(monkeypatch):
    """KR-B N-5: a tried flip that does not converge is not 'without flipping'."""
    from dataclasses import replace

    from kenforma.solver.solver import ConstraintSolver as SolverCls

    sk = _f6_q_free_inexact()
    angle = next(item for item in sk.constraints if item.kind == 'angle')
    original = SolverCls._polish

    def polish(self, *args, **kwargs):
        out = original(self, *args, **kwargs)
        return replace(out, converged=False, residual=1.1e-6)

    def active(self, var_reg, labeled, tol, seed_values=None):
        return frozenset({id(angle)})

    monkeypatch.setattr(SolverCls, '_polish', polish)
    monkeypatch.setattr(SolverCls, '_active_drawn_angle_hinges', active)
    res = _chunk3_solver().solve(sk)
    assert res.converged is False
    _assert_side_row(res, _SIDE_ROW_AS_DRAWN)


def test_a4_partly_nan_falls_back_to_full_drawn():
    """KR-B N-3: any NaN stored value drops the whole stored point."""
    from kenforma.solver.solver import _apply_stored_solve_values

    sk, o, p, q, first, second = _opq(qy=0.3)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        sk.above(o, q),
    )
    sol = _chunk3_solver()
    authored = sol.diagnose(sk)
    assert sol.solve(sk).positions['Q'][1] < 0.0
    sk._hinge_lock_values['Q_y'] = float('nan')
    reg = sol._build_variable_registry(sk)
    assert _apply_stored_solve_values(sk, reg) is False
    assert float(reg.get('Q_x').value) == pytest.approx(float(q.x), abs=0.0, rel=0.0)
    assert sol.diagnose(sk) == authored


def test_n1_a5_params_gap_and_reference_change_fingerprint():
    """KR-B N-4: ``expr.params`` (gap / reference) miss the fingerprint."""
    from kenforma.solver.solver import _hinge_fingerprint, _hinge_lock_for

    sk, o, p, q, first, second = _opq(qy=0.3)
    above = sk.above(o, q)
    sk.constrain(
        sk.fixed_point(o), sk.fixed_point(p),
        sk.length(second) == 1.0 * inch,
        sk.angle(first, second) == 90.0 * degree,
        above,
    )
    sol = _chunk3_solver()
    assert sol.solve(sk).positions['Q'][1] < 0.0
    assert _hinge_lock_for(sk) != 'drawn'
    fp0 = _hinge_fingerprint(sk)
    above.params['reference'] = True
    assert _hinge_fingerprint(sk) != fp0
    assert _hinge_lock_for(sk) == 'drawn'
    above.params.pop('reference')
    sol.solve(sk)
    assert _hinge_lock_for(sk) != 'drawn'
    fp1 = _hinge_fingerprint(sk)
    above.params['gap'] = 0.1 * inch
    assert _hinge_fingerprint(sk) != fp1
    assert _hinge_lock_for(sk) == 'drawn'
