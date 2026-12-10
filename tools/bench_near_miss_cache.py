#!/usr/bin/env python3
"""N3 drag-step bench: strict cache writes vs near-miss refresh.

Compares the #2949 gate (write only when ``converged``) against a
candidate that also refreshes when status is CONVERGED and residual
is within ``k * tol``.

Not collected by pytest (``testpaths = tests``). Run from the repo
root:

    python3 tools/bench_near_miss_cache.py
    python3 tools/bench_near_miss_cache.py --step-frac 0.02

Dimension steps are ``STEP_FRAC`` of the seeded length (default 0.1%
per step, 50 steps). Point steps add ``POINT_STEP_M`` (50 µm SI) to
``B._x_si``. Each sketch×policy cell is the median of 3 repeats.
Numbers for PR #3015 were taken from those two commands.
"""

from __future__ import annotations

import argparse
import statistics
import time

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolverConfig, SolveStatus
from kenforma.solver.solver import ConstraintSolver as SolverCls
from kenforma.solver.solver import _SKETCH_CACHE
from kenforma.units import UnitSystem, degree, inch, mm


NEAR_MISS_MULT = 10.0
N_STEPS = 50
N_REPEATS = 3
DEFAULT_TOL = 1e-8
STEP_FRAC = 0.001
POINT_STEP_M = 5.0e-5


def _units_inch():
    return UnitSystem(length=inch, angle=degree)


def _units_mm():
    return UnitSystem(length=mm, angle=degree)


def _set_length(expr, quantity):
    expr.rhs = quantity
    expr.value = quantity


def _radius_set(expr, quantity):
    expr.rhs = quantity
    expr.value = quantity


def _length_expr(sketch, line):
    for expr in sketch.constraints:
        if expr.kind == 'length' and expr.lhs is line:
            return expr
    raise LookupError('length constraint not found')


def make_rectangle():
    units = _units_inch()
    sk = Sketch(
        plane=SketchPlane.XY, units=units,
        registry=ColorRegistry(), name='bench_rect',
    )
    width = 6.0 * inch
    height = 4.0 * inch
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(width, 0.0 * inch, name='B')
    c = sk.point(width, height, name='C')
    d = sk.point(0.0 * inch, height, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(b, c, name='L2')
    sk.line(c, d, name='L3')
    sk.line(d, a, name='L4')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1), sk.vertical(l2),
        sk.length(l1) == width, sk.length(l2) == height,
    )
    return sk, _length_expr(sk, l1), width


def make_flange():
    units = _units_inch()
    sk = Sketch(
        plane=SketchPlane.XY, units=units,
        registry=ColorRegistry(), name='bench_flange',
    )
    width = 6.0 * inch
    height = 4.0 * inch
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(width, 0.0 * inch, name='B')
    c = sk.point(width, height, name='C')
    d = sk.point(0.0 * inch, height, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(b, c, name='L2')
    l3 = sk.line(c, d, name='L3')
    l4 = sk.line(d, a, name='L4')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1), sk.horizontal(l3),
        sk.vertical(l2), sk.vertical(l4),
        sk.length(l1) == width,
        sk.length(l2) == height,
    )
    return sk, _length_expr(sk, l1), width


def make_linkage():
    """Parallel + length system that stays on the numeric polish path."""
    units = _units_mm()
    sk = Sketch(
        plane=SketchPlane.XY, units=units,
        registry=ColorRegistry(), name='bench_link',
    )
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(8.0 * mm, 25.0 * mm, name='C')
    d = sk.point(48.0 * mm, 22.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    l3 = sk.line(a, c, name='L3')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(l1),
        sk.length(l1) == 40.0 * mm,
        sk.parallel(l1, l2),
        sk.length(l2) == 40.0 * mm,
        sk.length(l3) == 25.0 * mm,
        sk.vertical(l3),
    )
    return sk, _length_expr(sk, l3), 25.0 * mm


def make_circle_boss():
    units = _units_mm()
    sk = Sketch(
        plane=SketchPlane.XY, units=units,
        registry=ColorRegistry(), name='bench_boss',
    )
    side = 40.0 * mm
    radius = 8.0 * mm
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(side, 0.0 * mm, name='B')
    c = sk.point(side, side, name='C')
    d = sk.point(0.0 * mm, side, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(b, c, name='L2')
    sk.line(c, d, name='L3')
    sk.line(d, a, name='L4')
    center = sk.point(20.0 * mm, 20.0 * mm, name='O')
    circle = sk.circle(center, radius, name='Boss')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1), sk.vertical(l2),
        sk.length(l1) == side, sk.length(l2) == side,
        sk.fixed_point(center),
        sk.radius(circle) == radius,
    )
    for expr in sk.constraints:
        if expr.kind == 'radius' and expr.lhs is circle:
            return sk, expr, radius
    raise LookupError('radius constraint not found')


def _install_policy(policy, *, mult=NEAR_MISS_MULT):
    real_polish = SolverCls._polish

    def wrapped(
        self, residuals, var_reg, sketch,
        use_cache=True, write_cache=True,
    ):
        if policy == 'strict':
            return real_polish(
                self, residuals, var_reg, sketch,
                use_cache=use_cache, write_cache=write_cache,
            )
        polish = real_polish(
            self, residuals, var_reg, sketch,
            use_cache=use_cache, write_cache=False,
        )
        if not write_cache:
            return polish
        near = (
            polish.status is SolveStatus.CONVERGED
            and polish.residual < mult * self._config.tol
        )
        if polish.converged or near:
            x_sol = var_reg.initial_values()
            if len(x_sol) > 0:
                _SKETCH_CACHE.set(sketch, var_reg, x_sol)
        return polish

    SolverCls._polish = wrapped
    return real_polish


def _restore_policy(real_polish):
    SolverCls._polish = real_polish


def _drag_dimension(_sk, expr, base, step_index, set_value):
    set_value(expr, base * (1.0 + STEP_FRAC * (step_index + 1)))


def _drag_point(sk, _step_index):
    point = sk._points['B']
    point._x_si = point._x_si + POINT_STEP_M


SKETCHES = (
    ('rectangle_width', make_rectangle, 'dimension', _set_length),
    ('flange_width', make_flange, 'dimension', _set_length),
    ('circle_boss_radius', make_circle_boss, 'dimension', _radius_set),
    ('rectangle_point_B', make_rectangle, 'point', None),
    ('linkage_height', make_linkage, 'dimension', _set_length),
)


def run_one(name, factory, kind, set_value, policy):
    _SKETCH_CACHE._cache.clear()
    real = _install_policy(policy)
    try:
        sk, expr, base = factory()
        solver = ConstraintSolver(SolverConfig(tol=DEFAULT_TOL))
        first = solver.solve(sk)
        if not first.converged:
            raise RuntimeError(f'{name}: seed solve missed: {first.summary()}')
        iters = []
        times = []
        residuals = []
        near_misses = 0
        warm_hits = 0
        for step in range(N_STEPS):
            if kind == 'dimension':
                _drag_dimension(sk, expr, base, step, set_value)
            else:
                _drag_point(sk, step)
            t0 = time.perf_counter()
            result = solver.solve(sk)
            dt = time.perf_counter() - t0
            iters.append(result.iterations)
            times.append(dt)
            residuals.append(result.residual)
            if result.warm_start:
                warm_hits += 1
            if (
                result.status is SolveStatus.CONVERGED
                and not result.converged
            ):
                near_misses += 1
        return {
            'name': name,
            'policy': policy,
            'seed_iters': first.iterations,
            'iters': iters,
            'times': times,
            'residuals': residuals,
            'near_misses': near_misses,
            'n_converged': sum(1 for residual in residuals if residual < DEFAULT_TOL),
            'n_warm': warm_hits,
        }
    finally:
        _restore_policy(real)
        _SKETCH_CACHE._cache.clear()


def median_of_repeats(name, factory, kind, set_value, policy):
    repeats = [
        run_one(name, factory, kind, set_value, policy)
        for _ in range(N_REPEATS)
    ]
    return {
        'name': name,
        'policy': policy,
        'med_iters': statistics.median(
            [statistics.median(row['iters']) for row in repeats]
        ),
        'med_ms': statistics.median(
            [statistics.median(row['times']) for row in repeats]
        ) * 1000.0,
        'mean_iters': statistics.median(
            [statistics.mean(row['iters']) for row in repeats]
        ),
        'near_misses': statistics.median(
            [row['near_misses'] for row in repeats]
        ),
        'n_converged': statistics.median(
            [row['n_converged'] for row in repeats]
        ),
        'n_warm': statistics.median([row['n_warm'] for row in repeats]),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mult', type=float, default=NEAR_MISS_MULT)
    parser.add_argument('--step-frac', type=float, default=STEP_FRAC)
    args = parser.parse_args()
    globals()['NEAR_MISS_MULT'] = args.mult
    globals()['STEP_FRAC'] = args.step_frac

    print(f'N3 drag bench: {N_STEPS} steps, {N_REPEATS} repeats, '
          f'tol={DEFAULT_TOL}, near-miss mult={NEAR_MISS_MULT}, '
          f'step_frac={STEP_FRAC}, point_step={POINT_STEP_M} m')
    print(f'{"sketch":<24} {"policy":<10} '
          f'{"med it":>8} {"mean it":>8} '
          f'{"med ms":>9} {"near":>6} {"ok/50":>6} {"warm":>6}')
    for name, factory, kind, set_value in SKETCHES:
        for policy in ('strict', 'near_miss'):
            row = median_of_repeats(name, factory, kind, set_value, policy)
            print(f'{name:<24} {policy:<10} '
                  f'{row["med_iters"]:8.2f} {row["mean_iters"]:8.2f} '
                  f'{row["med_ms"]:9.3f} {row["near_misses"]:6.1f} '
                  f'{row["n_converged"]:6.1f} {row["n_warm"]:6.1f}')


if __name__ == '__main__':
    main()
