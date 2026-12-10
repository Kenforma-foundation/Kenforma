"""#3310 row-scaled GN repolish and #3311 scale-aware convergence.

On main, a 0.5 mm ``equal_angle`` inside a 100 mm sketch is cut by
the unscaled ``lstsq`` rcond (σmin/σmax ~ 2.5e-9) and the polish
leaves a several-milliradian angle error. A 1 mm length that is
29 % short has an m² residual under ``tol=1e-6`` and reports
converged; the same miss at 1 m does not.

These pins fail on that main behaviour and pass after the row
weights and the max L^k-scaled row gate. KR-A pins add a
length-only 1 mm miss, a small feature in a larger frame
(per-entity L), and the amended #3311 1e-4-rel-err contract
(True/False/False at 1e-3/1/1e3).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolverConfig, entity_dof
from kenforma.solver.hierarchical import (
    _try_converge_from_current,
    solve_residual_subset,
)
from kenforma.solver.pcg import PCGSolver
from kenforma.solver.reduction import SympyReducer
from kenforma.solver.scaling import (
    residual_length_power,
    symbolic_meets_tol,
    symbolic_row_errors,
)
from kenforma.solver.solver import (
    _SKETCH_CACHE,
    _length_constraints_meet_tol,
    _pull_residual_worsened,
    _repolish_residuals,
    _repolish_sketch_cap,
    _residuals_meet_tol_at,
    _unsubstituted_residuals,
    pin_eliminated_variables,
)
from kenforma.solver.variables import VariableRegistry
from kenforma.solver.variational import VariationalSystem
from kenforma.units import UnitSystem, degree, mm


def _sk(name='row_scale'):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name=name,
    )


def _mixed_collinear_equal_angle(small_mm=0.5, large_mm=100.0, ay_mm=0.0):
    """0.5 mm OA / AD inside a 100 mm OB / OC frame (#3310)."""
    sk = _sk('half_mm_in_100')
    small = small_mm * mm
    large = large_mm * mm
    zero = 0.0 * mm
    origin = sk.point(zero, zero, name='O')
    point_a = sk.point(small, ay_mm * mm, name='A')
    point_b = sk.point(large, zero, name='B')
    point_c = sk.point(zero, large, name='C')
    point_d = sk.point(small, small, name='D')
    first = sk.line(origin, point_a, name='oa')
    second = sk.line(point_a, point_b, name='ab')
    guide = sk.line(origin, point_c, name='oc')
    match = sk.line(point_a, point_d, name='ad')
    sk.constrain(
        sk.fixed_point(origin),
        sk.fixed_point(point_b),
        sk.fixed_point(point_c),
        sk.fixed_point(point_d),
        sk.collinear(first, second),
        sk.equal_angle(first, guide, second, match),
    )
    return sk


def _signed_angle(start_a, end_a, start_b, end_b):
    ax, ay = end_a[0] - start_a[0], end_a[1] - start_a[1]
    bx, by = end_b[0] - start_b[0], end_b[1] - start_b[1]
    return math.atan2(ax * by - ay * bx, ax * bx + ay * by)


def _equal_angle_error(positions):
    first = _signed_angle(positions['O'], positions['A'], positions['O'], positions['C'])
    second = _signed_angle(positions['A'], positions['B'], positions['A'], positions['D'])
    return abs(first - second)


def _positions(var_reg, values):
    names = [var.name for var in var_reg.free_vars]
    held = {name: float(values[i]) for i, name in enumerate(names)}

    def xy(name):
        x_name, y_name = f'{name}_x', f'{name}_y'
        if x_name in held:
            return held[x_name], held[y_name]
        x_var, y_var = var_reg.get(x_name), var_reg.get(y_name)
        return float(x_var.value), float(y_var.value)

    return {name: xy(name) for name in ('O', 'A', 'B', 'C', 'D')}


def _pinned_system(sketch):
    """The variational system ``_polish`` hands to ``_repolish_residuals``."""
    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    residuals = solver._collect_residuals(sketch, var_reg)
    reduction = SympyReducer(solver._config).reduce(residuals, var_reg)
    pin_eliminated_variables(var_reg, reduction.substitutions)
    system = VariationalSystem(
        reduction.residuals, var_reg, reduction.substitutions, solver._config,
    )
    return system, var_reg


def _forced_length_miss(scale=1.0, frac=0.71):
    """All-held 1 mm (× ``scale``) arm whose length is ``frac`` of target."""
    sketch = _sk('forced_miss')
    length_mm = 1.0 * scale
    q_mm = frac * length_mm / math.sqrt(2.0)
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(length_mm * mm, 0.0 * mm, name='P')
    point_q = sketch.point(q_mm * mm, q_mm * mm, name='Q')
    first = sketch.line(origin, point_p, name='first')
    second = sketch.line(origin, point_q, name='second')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_p),
        sketch.fixed_point(point_q),
        sketch.length(second) == (length_mm * mm),
        sketch.angle(first, second) == 90.0 * degree,
    )
    return sketch


def test_repolish_half_mm_in_100_mm_equal_angle():
    """#3310: 0.5 mm equal_angle in a 100 mm sketch, error ≤ 1e-4 rad.

    Fails on main: unscaled GN leaves several milliradians (KR-B
    S1, σmin/σmax ~ 2.5e-9 below rcond 1e-8).
    """
    sketch = _mixed_collinear_equal_angle()
    system, var_reg = _pinned_system(sketch)
    seed = var_reg.initial_values()
    assert list(v.name for v in var_reg.free_vars) == ['A_x', 'A_y']
    cap = _repolish_sketch_cap(sketch)
    rng = np.random.default_rng(3310)
    worst = 0.0
    for _ in range(30):
        bump = rng.normal(size=seed.size)
        norm = float(np.linalg.norm(bump))
        if norm == 0.0:
            continue
        pulled = seed + bump * (2e-5 / norm)
        polished = _repolish_residuals(system, pulled, cap=cap, sketch=sketch)
        error = _equal_angle_error(_positions(var_reg, polished))
        worst = max(worst, error)
        assert error <= 1e-4, f'equal_angle error {error:.3e} rad > 1e-4'
    assert worst < 1e-4


def test_repolish_half_mm_in_100_mm_at_one_metre():
    """#3310: same mixed-scale feature, frame drawn 1 m from the origin."""
    sketch = _sk('half_mm_in_100_offset')
    small = 0.5 * mm
    large = 100.0 * mm
    ox = 1000.0 * mm
    zero = 0.0 * mm
    origin = sketch.point(ox, zero, name='O')
    point_a = sketch.point(ox + small, zero, name='A')
    point_b = sketch.point(ox + large, zero, name='B')
    point_c = sketch.point(ox, large, name='C')
    point_d = sketch.point(ox + small, small, name='D')
    first = sketch.line(origin, point_a, name='oa')
    second = sketch.line(point_a, point_b, name='ab')
    guide = sketch.line(origin, point_c, name='oc')
    match = sketch.line(point_a, point_d, name='ad')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_b),
        sketch.fixed_point(point_c),
        sketch.fixed_point(point_d),
        sketch.collinear(first, second),
        sketch.equal_angle(first, guide, second, match),
    )
    system, var_reg = _pinned_system(sketch)
    seed = var_reg.initial_values()
    cap = _repolish_sketch_cap(sketch)
    rng = np.random.default_rng(33101)
    bump = rng.normal(size=seed.size)
    pulled = seed + bump * (2e-5 / float(np.linalg.norm(bump)))
    polished = _repolish_residuals(system, pulled, cap=cap, sketch=sketch)
    error = _equal_angle_error(_positions(var_reg, polished))
    assert error <= 1e-4, f'equal_angle error {error:.3e} rad > 1e-4'


@pytest.mark.parametrize('scale', (1e-3, 1.0, 1e3))
def test_one_mm_length_miss_is_not_converged(scale):
    """#3311: 29 % short on a 1 mm arm is not solved, at every scale.

    Fails on main at scale 1e-3 and 1 (rms 4.99e-13 / 4.99e-7 <
    1e-6) while scale 1e3 already refuses.
    """
    result = ConstraintSolver().solve(_forced_length_miss(scale))
    target = 0.001 * scale
    length = math.hypot(*result.positions['Q'])
    assert length == pytest.approx(0.71 * target, rel=1e-9)
    assert result.converged is False
    # Unscaled RMS stays the old SI figure; the gate is the
    # L^k-scaled max, so residual < tol can coexist with a miss.
    if scale <= 1.0:
        assert result.residual < ConstraintSolver()._config.tol


def test_length_miss_verdict_is_scale_invariant():
    """#3311: 1e-3 / 1 / 1e3 give the same converged flag."""
    flags = [
        ConstraintSolver().solve(_forced_length_miss(scale)).converged
        for scale in (1e-3, 1.0, 1e3)
    ]
    assert flags == [False, False, False]


def _forced_length_root(scale=1.0):
    """All-held 90° arm already on the asked length."""
    sketch = _sk('forced_root')
    length_mm = 1.0 * scale
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(length_mm * mm, 0.0 * mm, name='P')
    point_q = sketch.point(0.0 * mm, length_mm * mm, name='Q')
    first = sketch.line(origin, point_p, name='first')
    second = sketch.line(origin, point_q, name='second')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_p),
        sketch.fixed_point(point_q),
        sketch.length(second) == (length_mm * mm),
        sketch.angle(first, second) == 90.0 * degree,
    )
    return sketch


@pytest.mark.parametrize('scale', (1e-3, 1.0, 1e3))
def test_satisfied_one_mm_arm_stays_converged(scale):
    """#3311: a root at the target length still converges at every scale."""
    result = ConstraintSolver().solve(_forced_length_root(scale))
    target = 0.001 * scale
    assert math.hypot(*result.positions['Q']) == pytest.approx(target, rel=1e-9)
    assert result.converged is True
    assert result.residual < ConstraintSolver()._config.tol


def test_degree_l_cache_does_not_drift_on_repeat():
    """Degree / L cache must not change the #3311 metre+relative pair."""
    sketch = _length_only_miss()
    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    rows = _unsubstituted_residuals(sketch, var_reg)
    first = symbolic_row_errors(rows, var_reg)
    powers = [residual_length_power(row) for row in rows]
    second = symbolic_row_errors(rows, var_reg)
    assert second == first
    assert [residual_length_power(row) for row in rows] == powers
    assert first[1] > 1e-3 or first[0] > 1e-6


def test_unevaluable_symbolic_row_returns_inf():
    """A1: None / TypeError / ValueError / ZeroDivisionError is not satisfied."""
    reg = VariableRegistry()
    reg.add_point('A', 1.0, 0.0)
    zero = 0

    metre, rel = symbolic_row_errors([None], reg)
    assert metre == float('inf') and rel == float('inf')
    assert symbolic_meets_tol([None], reg, 1e-6) is False

    metre, rel = symbolic_row_errors([zero, None], reg)
    assert metre == float('inf') and rel == float('inf')

    for exc in (TypeError, ValueError, ZeroDivisionError):
        class Boom:
            def __init__(self, err):
                self.err = err

            def subs(self, _subs):
                raise self.err('unevaluable')

        boom = Boom(exc)
        metre, rel = symbolic_row_errors([boom], reg)
        assert metre == float('inf') and rel == float('inf'), exc
        assert symbolic_meets_tol([boom], reg, 1e-6) is False


def _metre_arm_100um_miss():
    """1 m arm drawn 100 µm short; all points held."""
    sketch = _sk('metre_100um')
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(999.9 * mm, 0.0 * mm, name='P')
    arm = sketch.line(origin, point_p, name='arm')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_p),
        sketch.length(arm) == 1000.0 * mm,
    )
    return sketch


def test_hundred_um_miss_on_one_metre_is_not_converged():
    """A2: 100 µm on 1 m passes the 1e-3 relative cap, fails the metre clause."""
    sketch = _metre_arm_100um_miss()
    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    residuals = solver._collect_residuals(sketch, var_reg)
    metre, rel = symbolic_row_errors(residuals, var_reg)
    assert rel < 1e-3
    assert metre > 1e-6

    result = ConstraintSolver().solve(sketch)
    assert math.hypot(*result.positions['P']) == pytest.approx(0.9999, rel=1e-9)
    assert result.converged is False


def _forced_equal_angle_miss():
    """All-held equal_angle whose two angles differ by 45°."""
    sketch = _sk('equal_angle_miss')
    zero = 0.0 * mm
    ten = 10.0 * mm
    origin = sketch.point(zero, zero, name='O')
    point_a = sketch.point(ten, zero, name='A')
    point_c = sketch.point(zero, ten, name='C')
    point_b = sketch.point(20.0 * mm, zero, name='B')
    point_d = sketch.point(20.0 * mm, ten, name='D')
    first = sketch.line(origin, point_a, name='oa')
    guide = sketch.line(origin, point_c, name='oc')
    second = sketch.line(point_a, point_b, name='ab')
    match = sketch.line(point_a, point_d, name='ad')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_a),
        sketch.fixed_point(point_b),
        sketch.fixed_point(point_c),
        sketch.fixed_point(point_d),
        sketch.equal_angle(first, guide, second, match),
    )
    return sketch


def _forced_collinear_miss():
    """All-held collinear whose join is ~5.7° off (atan2 row)."""
    sketch = _sk('collinear_miss')
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_a = sketch.point(10.0 * mm, 0.0 * mm, name='A')
    point_b = sketch.point(20.0 * mm, 1.0 * mm, name='B')
    first = sketch.line(origin, point_a, name='oa')
    second = sketch.line(point_a, point_b, name='ab')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_a),
        sketch.fixed_point(point_b),
        sketch.collinear(first, second),
    )
    return sketch


def test_equal_angle_miss_is_not_converged():
    """A2: planted equal_angle mismatch is not a root."""
    sketch = _forced_equal_angle_miss()
    result = ConstraintSolver().solve(sketch)
    assert _equal_angle_error(result.positions) > 0.1
    assert result.converged is False


def test_atan2_collinear_miss_is_not_converged():
    """A2: planted atan2 / collinear miss is not a root."""
    result = ConstraintSolver().solve(_forced_collinear_miss())
    assert result.converged is False


def test_hierarchical_refuses_hundred_um_metre_miss():
    """A3: hierarchical=True uses the same metre+relative verdict."""
    result = ConstraintSolver(SolverConfig(hierarchical=True)).solve(
        _metre_arm_100um_miss(),
    )
    assert result.hierarchical is True
    assert result.converged is False


def test_try_converge_and_subset_refuse_hundred_um_metre_miss():
    """A3: _try_converge_from_current and solve_residual_subset refuse 100 µm."""
    sketch = _metre_arm_100um_miss()
    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    residuals = solver._collect_residuals(sketch, var_reg)
    assert _try_converge_from_current(list(residuals), var_reg) is False

    var_reg = solver._build_variable_registry(sketch)
    residuals = solver._collect_residuals(sketch, var_reg)
    subset = solve_residual_subset(list(residuals), var_reg, SolverConfig())
    assert subset.converged is False


def test_warm_start_planted_hundred_um_miss_is_not_converged(monkeypatch):
    """A3: identity PCG + planted 100 µm cache is refused by the warm-start gate."""
    sketch = _sk('warm_100um')
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(999.9 * mm, 0.0 * mm, name='P')
    arm = sketch.line(origin, point_p, name='arm')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.horizontal(arm),
        sketch.length(arm) == 1000.0 * mm,
    )

    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    residuals = solver._collect_residuals(sketch, var_reg)
    reduction = SympyReducer(solver._config).reduce(residuals, var_reg)
    pin_eliminated_variables(var_reg, reduction.substitutions)
    planted = var_reg.initial_values()
    assert planted.size > 0
    _SKETCH_CACHE.set(sketch, var_reg, planted)

    system = VariationalSystem(
        reduction.residuals, var_reg, reduction.substitutions, solver._config,
    )
    assert _residuals_meet_tol_at(
        residuals, var_reg, system, planted,
        reduction.substitutions, solver._config.tol,
    ) is False

    def identity_solve(self, x0):
        x = np.asarray(x0, dtype=float).copy()
        return x, [self._system.rms_residual(x)], 0

    monkeypatch.setattr(PCGSolver, 'solve', identity_solve)
    result = solver.solve(sketch)
    assert result.warm_start is True
    assert result.converged is False
    assert math.hypot(*result.positions['P']) == pytest.approx(0.9999, rel=1e-9)


def _near_tau_pair():
    """10 mm against 10.0005 mm — the near-τ compromise (#3311 relative cap)."""
    sketch = _sk('near_tau')
    start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
    end = sketch.point(10.0 * mm, 0.0 * mm, name='B')
    sketch.constrain(
        sketch.distance(start, end) == 10.0 * mm,
        sketch.distance(start, end) == 10.0005 * mm,
    )
    return sketch


def test_near_tau_ten_mm_pair_converges_and_entity_dof_conflicts():
    """A4: 10 / 10.0005 mm still converges; entity_dof stays conflicting."""
    sketch = _near_tau_pair()
    result = ConstraintSolver().solve(sketch)
    assert result.converged is True
    report = entity_dof(sketch)
    assert [(finding.code, finding.label) for finding in report.findings] == [
        ('conflicting', 'distance(A,B)'),
    ]
    assert report.provisional is False


def _length_only_miss(scale=1.0, frac=0.71):
    """All-held 1 mm (× ``scale``) length row only; no angle constraint."""
    sketch = _sk('length_only_miss')
    length_mm = 1.0 * scale
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(frac * length_mm * mm, 0.0 * mm, name='P')
    arm = sketch.line(origin, point_p, name='arm')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_p),
        sketch.length(arm) == (length_mm * mm),
    )
    return sketch


@pytest.mark.parametrize('scale', (1e-3, 1.0, 1e3))
def test_length_only_one_mm_miss_is_not_converged(scale):
    """KR-A (3): 29 % short on a length-only 1 mm arm, at every scale."""
    result = ConstraintSolver().solve(_length_only_miss(scale))
    target = 0.001 * scale
    assert math.hypot(*result.positions['P']) == pytest.approx(
        0.71 * target, rel=1e-9,
    )
    assert result.converged is False


def _small_length_in_frame(feature_mm, frame_mm, frac=0.71):
    """Held ``feature_mm`` arm ``frac`` of target, plus a held frame point."""
    sketch = _sk('small_in_frame')
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(frac * feature_mm * mm, 0.0 * mm, name='P')
    far = sketch.point(frame_mm * mm, 0.0 * mm, name='Far')
    arm = sketch.line(origin, point_p, name='arm')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_p),
        sketch.fixed_point(far),
        sketch.length(arm) == (feature_mm * mm),
    )
    return sketch


@pytest.mark.parametrize(
    ('feature_mm', 'frame_mm', 'frac'),
    (
        (1.0, 1000.0, 0.71),
        (0.1, 100.0, 0.71),
        (0.1, 10000.0, 0.50),
    ),
)
def test_small_feature_miss_in_larger_frame_is_not_converged(
    feature_mm, frame_mm, frac,
):
    """KR-A (1): per-row L; a small miss is not hidden by a large frame."""
    sketch = _small_length_in_frame(feature_mm, frame_mm, frac)
    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    rows = _unsubstituted_residuals(sketch, var_reg)
    metre, rel = symbolic_row_errors(rows, var_reg)
    assert rel > 1e-3 or metre > 1e-6

    result = ConstraintSolver().solve(sketch)
    assert math.hypot(*result.positions['P']) == pytest.approx(
        0.001 * frac * feature_mm, rel=1e-9,
    )
    assert result.converged is False


def test_hierarchical_refuses_small_feature_in_metre_frame():
    """KR-A (1): hierarchical path uses the same per-row verdict."""
    sketch = _small_length_in_frame(1.0, 1000.0, 0.71)
    result = ConstraintSolver(SolverConfig(hierarchical=True)).solve(sketch)
    assert result.hierarchical is True
    assert result.converged is False

    solver = ConstraintSolver(SolverConfig(hierarchical=False))
    var_reg = solver._build_variable_registry(sketch)
    rows = _unsubstituted_residuals(sketch, var_reg)
    assert _try_converge_from_current(list(rows), var_reg) is False
    var_reg = solver._build_variable_registry(sketch)
    rows = _unsubstituted_residuals(sketch, var_reg)
    subset = solve_residual_subset(list(rows), var_reg, SolverConfig())
    assert subset.converged is False


def _length_only_rel_err(base_mm=100.0, rel=1e-4, scale=1.0):
    """Held ``base_mm × scale`` arm short by relative ``rel`` (ΔL/L)."""
    sketch = _sk('rel_err')
    target = base_mm * scale
    actual = target * (1.0 - rel)
    origin = sketch.point(0.0 * mm, 0.0 * mm, name='O')
    point_p = sketch.point(actual * mm, 0.0 * mm, name='P')
    arm = sketch.line(origin, point_p, name='arm')
    sketch.constrain(
        sketch.fixed_point(origin),
        sketch.fixed_point(point_p),
        sketch.length(arm) == (target * mm),
    )
    return sketch


def test_one_e_minus_4_rel_err_is_not_scale_invariant():
    """KR-A (2): 1e-4 ΔL/L on 100 mm is True/False/False at 1e-3/1/1e3.

    #3311's filed acceptance (same verdict at those scales) is the
    29 % toy. The 1e-6 m floor is an absolute CAD millimetre
    tolerance, so a 1e-4 relative miss is accepted at 1e-3 scale
    (10 nm) and refused at 1 and 1e3 (10 µm / 10 mm).
    """
    flags = [
        ConstraintSolver().solve(
            _length_only_rel_err(base_mm=100.0, rel=1e-4, scale=scale),
        ).converged
        for scale in (1e-3, 1.0, 1e3)
    ]
    assert flags == [True, False, False]


def test_repolish_does_not_worsen_unscaled_rows():
    """Scaled GN must not raise an unscaled row (A3 / sweep 149)."""
    sketch = _mixed_collinear_equal_angle()
    system, var_reg = _pinned_system(sketch)
    seed = var_reg.initial_values()
    cap = _repolish_sketch_cap(sketch)
    rng = np.random.default_rng(149)
    for _ in range(20):
        bump = rng.normal(size=seed.size)
        norm = float(np.linalg.norm(bump))
        if norm == 0.0:
            continue
        pulled = seed + bump * (2e-5 / norm)
        r0 = system.residual_vector(pulled)
        out = _repolish_residuals(system, pulled, cap=cap, sketch=sketch)
        r1 = system.residual_vector(out)
        assert _pull_residual_worsened(
            r0, r1,
            float(np.sqrt(np.mean(r0 ** 2))),
            float(np.sqrt(np.mean(r1 ** 2))),
        ) is False


def test_unresolved_driving_length_is_not_satisfied():
    """KR-A N1: a driving length whose point is missing is a miss."""
    sketch = _length_only_miss()
    solver = ConstraintSolver()
    var_reg = solver._build_variable_registry(sketch)
    var_reg._by_name.pop('P_x', None)
    assert _length_constraints_meet_tol(sketch, var_reg, 1e-6) is False
