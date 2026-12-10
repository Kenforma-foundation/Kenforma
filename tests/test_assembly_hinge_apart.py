"""HINGE from an apart start lands on the touching boundary.

``Assembly.mate_hinge`` promises "A miss drives to the touching
boundary". HINGE residual is ``max(0, sep − offset)``, so energy is
identically 0 on the whole feasible half-space. Dense / numpy
L-BFGS-B's first trial step is 1 m in pose units and used to walk
through that plane (80 mm → −920 mm; 41 mm → −292.17 mm). After the
solve, an open hinge that finished through the flat zero is pulled
back along the packed pose to first contact. Touching and
interpenetrating starts are left alone. Sparse LM already sat on
the boundary; it is not rerouted.

Numeric pins are literal ``==`` (Decision 5). Sparse uses
``approx(abs=1e-9)`` for the documented LM float noise. The 1e-5 mm
band is only the off-axis-face guard, matching solver tol 1e-8 m.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import numpy as np
import pytest

from scipy.optimize import minimize

from kenforma.assembly import Assembly, MateType, PartInstance
import kenforma.assembly.solver as _solver_mod
from kenforma.assembly.solver import (
    _GLOBAL_CACHE,
    _energy_np,
    _grounded_names,
    _pack_pose,
    _unpack_pose,
    solve_assembly,
)
from kenforma.runner import KenformaRunner
from kenforma.solver import assembly_from_aidl, emit_aidl, solve_aidl
from kenforma.units import UnitSystem, degree, inch, mm

from .aidl_solve_fixtures import INCH_SI, _inside_from_mates


_UNITS = UnitSystem('mm', 'degree')
_IDENTITY = np.eye(3)
_MM = 1000.0
# 1e-5 mm == solver tol 1e-8 m: convergence slack for off-axis faces (Lead ruling, Decision 5)
_OFFAXIS_BAND_MM = 1e-5

# Dense L-BFGS-B COINCIDENT from 80 mm on main @ 6a8be46. Byte-identical
# because an assembly with no HINGE must not take the pull-back path.
# backend='dense' has two gradient sources (solve_assembly): scipy
# finite-diff when JAX is absent (PR quick tier, ci.yml) and JAX
# autodiff when it is present (hardware full installs jax[cuda12]).
# FD lands a few nm short; autodiff lands exactly on 40 mm. Both are
# Decision-5 literals, keyed by result.gradient_backend.
_DENSE_COINCIDENT_FROM_80_MM = 39.999996009480164
_DENSE_COINCIDENT_FROM_80_MM_BY_GRADIENT = {
    'scipy': _DENSE_COINCIDENT_FROM_80_MM,
    'jax': 40.0,
}

_EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
_EXAMPLE_TRANSFORM_SHA256 = {
    # angle_bracket: FD vs JAX autodiff differ by 3.2e-9 m / 4.9e-9
    # rad; tolerance pose pins in test_angle_bracket_pose_pins below.
    'bolt_stack.kenforma':
        'be54c43e1183f343c50942035cba5d30c992aa3a4aa76b9b643ed68165fa4339',
    'engine_mount.kenforma':
        'a4128e153b1eb5e4cc160af72a6bb7cf64f9a793c82d98030f22d23c1fcba8cc',
    # rocker_arm: under-constrained (free Y); tolerance pose pins in tests/test_assembly_rocker_arm_pose.py
    'starfighter.kenforma':
        'fdcbe6b85abb59b4817e39d18c132b52826ae891905ef51357a17a539d8db08c',
    'micro_turbojet/micro_turbojet.kenforma':
        '67c7619eba547352d87446b7cb1739e14b5ba3deac3ac8517ce905345db9cc15',
}


def _instance(name: str) -> PartInstance:
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=None, units=_UNITS,
    )


def _pt(x_mm: float, y_mm: float, z_mm: float) -> np.ndarray:
    return np.array([x_mm / _MM, y_mm / _MM, z_mm / _MM], dtype=np.float64)


def _two_cubes(translation_mm, *, axis='Z', offaxis=False, off_mm=20.0):
    """40 mm cubes via point-specified FaceRefs. No OCC.

    box_a is fixed at the origin. box_b starts at ``translation_mm``
    along ``axis``. On-axis face points sit on the axis; off-axis
    uses local (off_mm, off_mm, ·) mm (default 20 mm) as the guard
    fixture.
    """
    asm = Assembly('cubes', _UNITS, base_path=Path('/tmp'))
    a, b = _instance('box_a'), _instance('box_b')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    t = np.zeros(3)
    t[{'X': 0, 'Y': 1, 'Z': 2}[axis]] = translation_mm / _MM
    b.transform[:3, 3] = t
    if axis == 'Z':
        a_pt = _pt(off_mm, off_mm, 40.0) if offaxis else _pt(0.0, 0.0, 40.0)
        b_pt = _pt(off_mm, off_mm, 0.0) if offaxis else _pt(0.0, 0.0, 0.0)
        fa, fb = a.face('+Z', point=a_pt), b.face('-Z', point=b_pt)
    elif axis == 'X':
        a_pt = _pt(40.0, off_mm, off_mm) if offaxis else _pt(40.0, 0.0, 0.0)
        b_pt = _pt(0.0, off_mm, off_mm) if offaxis else _pt(0.0, 0.0, 0.0)
        fa, fb = a.face('+X', point=a_pt), b.face('-X', point=b_pt)
    else:
        raise ValueError(axis)
    return asm, a, b, fa, fb


def _mm(value_si: float) -> float:
    return float(value_si) * _MM


def _bottom_mm(inst: PartInstance, point=None) -> float:
    pt = _pt(0.0, 0.0, 0.0) if point is None else point
    return _mm(inst.face('-Z', point=pt).point_world[2])


def _x_mm(inst: PartInstance, point=None) -> float:
    pt = _pt(0.0, 0.0, 0.0) if point is None else point
    return _mm(inst.face('-X', point=pt).point_world[0])


def _unpulled_minimise(asm: Assembly):
    """L-BFGS-B energy min without the HINGE pull-back (dense scipy path)."""
    fixed = _grounded_names(asm)
    free = [i for i in asm.instances if i.name not in fixed]
    allT = {i.name: i.transform.copy() for i in asm.instances}
    x0 = np.concatenate([_pack_pose(i) for i in free])
    opt = minimize(
        fun=_energy_np, x0=x0,
        args=(free, allT, list(asm.mates)),
        method='L-BFGS-B',
        options={'maxiter': 500, 'ftol': (1e-8) ** 2, 'gtol': 1e-8},
    )
    return free, allT, opt


def _unpulled_mate_residual(asm: Assembly, name: str) -> float:
    """L-BFGS-B energy min without the HINGE pull-back (dense scipy path)."""
    free, _, opt = _unpulled_minimise(asm)
    saved = [inst.transform.copy() for inst in free]
    for i, inst in enumerate(free):
        inst.transform = _unpack_pose(opt.x[i * 6: i * 6 + 6])
    residual = next(m.residual() for m in asm.mates if m.name == name)
    for inst, T in zip(free, saved):
        inst.transform = T
    return float(residual)


def _solve_capturing_overshot(asm: Assembly, backend: str):
    """``solve_assembly`` plus the pre-pull packed pose and its RMS."""
    captured = {}
    orig = _solver_mod._pull_back_hinge_overshoot

    def wrapped(x0, x_sol, free_insts, all_transforms, mates,
                residuals_fn, tol):
        captured['x_sol'] = np.array(x_sol, dtype=np.float64, copy=True)
        r = np.asarray(residuals_fn(x_sol), dtype=np.float64)
        n = max(int(r.size), 1)
        captured['rms'] = math.sqrt(float(np.dot(r, r)) / n)
        return orig(
            x0, x_sol, free_insts, all_transforms, mates,
            residuals_fn, tol)

    _solver_mod._pull_back_hinge_overshoot = wrapped
    try:
        result = solve_assembly(asm, backend=backend)
    finally:
        _solver_mod._pull_back_hinge_overshoot = orig
    return result, captured


def _signed_gap(mc) -> float:
    d = mc.entity_b.point_world - mc.entity_a.point_world
    return float(np.dot(d, mc.entity_a.normal_world)) - mc.offset_si


def _assert_identity_xy(inst: PartInstance, *, axis='Z') -> None:
    R = inst.transform[:3, :3]
    assert np.array_equal(R, _IDENTITY)
    t = inst.transform[:3, 3]
    if axis == 'Z':
        assert t[0] == 0.0
        assert t[1] == 0.0
    else:
        assert t[1] == 0.0
        assert t[2] == 0.0


# ── Numeric pins ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
@pytest.mark.parametrize('z0, expected, n_iter', [
    (80.0, 40.0, None),
    (41.0, 40.0, None),
    (40.0, 40.0, 0),
    (39.0, 39.0, None),
    (20.0, 20.0, None),
])
def test_hinge_z_numeric_pins(backend, z0, expected, n_iter):
    asm, _, b, fa, fb = _two_cubes(z0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest')
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    assert _bottom_mm(b) == pytest.approx(expected, abs=1e-11)
    _assert_identity_xy(b, axis='Z')
    assert result.residual == 0.0
    assert result.residuals['nest'] == 0.0
    if n_iter is not None:
        assert result.n_iter == n_iter


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_hinge_clearance_numeric_pin(backend):
    asm, _, b, fa, fb = _two_cubes(80.0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest', clearance=2.0 * mm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    assert _bottom_mm(b) == 38.0
    _assert_identity_xy(b, axis='Z')
    assert result.residual == 0.0
    assert result.residuals['nest'] == 0.0


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_hinge_x_numeric_pin(backend):
    asm, _, b, fa, fb = _two_cubes(100.0, axis='X')
    asm.mate_hinge(fa, fb, name='nest')
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    assert _x_mm(b) == 40.0
    _assert_identity_xy(b, axis='X')
    assert result.residual == 0.0
    assert result.residuals['nest'] == 0.0


@pytest.mark.parametrize('z0', [80.0, 41.0])
def test_hinge_sparse_lands_on_the_boundary(z0):
    asm, _, b, fa, fb = _two_cubes(z0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest')
    result = solve_assembly(asm, backend='sparse')
    assert result.converged
    assert _bottom_mm(b) == pytest.approx(40.0, abs=1e-9)


# ── Guard: residual must be nonzero or position correct ───────────────────────


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('offaxis', [False, True])
@pytest.mark.parametrize('z0', [80.0, 41.0])
def test_open_hinge_does_not_report_zero_past_the_boundary(backend, offaxis, z0):
    asm, a, b, fa, fb = _two_cubes(z0, axis='Z', offaxis=offaxis)
    nest = asm.mate_hinge(fa, fb, name='nest')
    n_a = fa.normal_world.copy()
    pb0 = fb.point_world.copy()
    delta0 = _signed_gap(nest)
    assert delta0 > 0.0

    result = solve_assembly(asm, backend=backend)
    assert result.converged
    sep_minus_offset = _signed_gap(nest)
    travel = float(np.dot(pb0 - fb.point_world, n_a))
    residual = result.residuals['nest']

    if not offaxis:
        if backend == 'sparse':
            assert sep_minus_offset == pytest.approx(0.0, abs=1e-9)
        else:
            assert sep_minus_offset == 0.0
        assert not (residual == 0.0 and sep_minus_offset < 0.0)
        return

    gap_mm = sep_minus_offset * _MM
    travel_mm = travel * _MM
    delta0_mm = delta0 * _MM
    assert -_OFFAXIS_BAND_MM <= gap_mm <= _OFFAXIS_BAND_MM
    assert travel_mm <= delta0_mm + _OFFAXIS_BAND_MM
    assert not (residual == 0.0 and
                sep_minus_offset < -_OFFAXIS_BAND_MM / _MM)


# ── Regressions ───────────────────────────────────────────────────────────────


def test_inside_wider_taller_stays_strictly_inside():
    src = _inside_from_mates()
    plate = src.instances[1]
    plate.translate(4.0 * inch, 0.0 * inch, 3.0 * inch)
    result = solve_aidl(src)
    assert result.converged, result.summary()
    assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)
    assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
    assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-6)
    assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
    assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)
    assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    asm, skipped = assembly_from_aidl(emit_aidl(src), source=src)
    assert skipped == []
    solved = solve_assembly(asm)
    assert solved.converged
    hinges = [m for m in asm.mates if m.kind == MateType.HINGE]
    assert len(hinges) == 4
    gaps = {m.entity_a.name: _signed_gap(m) for m in hinges}
    # Wider/Taller hold +X/+Z strictly inside by the size deltas
    # (1.75 in / 2.5 in). Pull-back must not promote those open
    # hinges to the touching boundary.
    assert gaps['+X'] < -0.01
    assert gaps['+Z'] < -0.01


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_hinge_plus_concentric_from_apart(backend):
    asm, a, b, fa, fb = _two_cubes(80.0, axis='Z')
    nest = asm.mate_hinge(fa, fb, name='nest')
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    unpulled = _unpulled_mate_residual(asm, 'bore')
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    assert _bottom_mm(b) == 40.0
    assert _signed_gap(nest) == 0.0
    assert result.residuals['bore'] <= max(unpulled, 0.0) + 1e-12


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_hinge_plus_aligned_from_apart_keeps_solved_rotation(backend):
    """HINGE + ALIGNED (90° about Z) from 80 mm lands on the plane.

    Cold-rotation-only pull-back rejects every candidate (aligned
    residual grows) and leaves the overshoot. Solved rotation first
    keeps R and pulls translation to 40 mm.
    """
    asm, a, b, fa, fb = _two_cubes(80.0, axis='Z')
    nest = asm.mate_hinge(fa, fb, name='nest')
    asm.mate_aligned(a.axis('X'), b.axis('Y'), name='square')
    result, overshot = _solve_capturing_overshot(asm, backend)
    assert result.converged
    assert _bottom_mm(b) == 40.0
    assert _signed_gap(nest) == 0.0
    R_sol = _unpack_pose(overshot['x_sol'][:6])[:3, :3]
    assert np.array_equal(b.transform[:3, :3], R_sol)
    assert not np.array_equal(b.transform[:3, :3], _IDENTITY)


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_hinge_plus_angle_from_apart_keeps_solved_rotation(backend):
    """HINGE + 30° ANGLE from 80 mm lands on the plane."""
    asm, a, b, fa, fb = _two_cubes(80.0, axis='Z')
    nest = asm.mate_hinge(fa, fb, name='nest')
    asm.mate_angle(a.face('+X'), b.face('+X'), angle=30 * degree, name='lean')
    result, overshot = _solve_capturing_overshot(asm, backend)
    assert result.converged
    assert _bottom_mm(b) == 40.0
    assert _signed_gap(nest) == 0.0
    R_sol = _unpack_pose(overshot['x_sol'][:6])[:3, :3]
    assert np.array_equal(b.transform[:3, :3], R_sol)
    assert not np.array_equal(b.transform[:3, :3], _IDENTITY)


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_result_residual_is_the_accepted_rms_not_overshot(backend):
    """Skip-rms keeps overshot rms_final; dense concentric differs."""
    asm, a, b, fa, fb = _two_cubes(80.0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest')
    asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
    result, overshot = _solve_capturing_overshot(asm, backend)
    assert result.converged
    assert _bottom_mm(b) == 40.0
    assert overshot['rms'] is not None
    if backend == 'dense' and result.gradient_backend == 'scipy':
        # FD leaves the concentric a few nm off, so the overshot RMS is
        # non-zero and must not be what the result reports.
        assert overshot['rms'] != 0.0
        assert result.residual != overshot['rms']
    else:
        # numpy-analytic, and dense under JAX autodiff, solve the
        # concentric exactly: both RMS values are literally 0.0.
        assert result.gradient_backend in ('numpy-analytic', 'jax')
        assert result.residual == 0.0


@pytest.mark.parametrize('backend, expected', [
    ('dense', _DENSE_COINCIDENT_FROM_80_MM),
    ('numpy', 40.0),
])
def test_coincident_from_80_is_byte_identical_to_main(backend, expected):
    asm, _, b, fa, fb = _two_cubes(80.0, axis='Z')
    asm.mate_coincident(fa, fb, name='flush')
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    if backend == 'dense':
        expected = _DENSE_COINCIDENT_FROM_80_MM_BY_GRADIENT[
            result.gradient_backend]
    assert _bottom_mm(b) == pytest.approx(expected, abs=1e-11)
    if backend == 'dense':
        assert np.allclose(b.transform[:3, :3], _IDENTITY, atol=1e-7)
        assert np.allclose(b.transform[:2, 3], 0.0, atol=1e-7)
    else:
        _assert_identity_xy(b, axis='Z')


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_two_hinges_in_series_both_open(backend):
    asm = Assembly('series', _UNITS, base_path=Path('/tmp'))
    a, b, c = _instance('a'), _instance('b'), _instance('c')
    asm._instances.extend((a, b, c))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.0, 0.0, 80.0 / _MM]
    c.transform = np.eye(4)
    c.transform[:3, 3] = [0.0, 0.0, 160.0 / _MM]
    ab = asm.mate_hinge(
        a.face('+Z', point=_pt(0.0, 0.0, 40.0)),
        b.face('-Z', point=_pt(0.0, 0.0, 0.0)),
        name='ab',
    )
    bc = asm.mate_hinge(
        b.face('+Z', point=_pt(0.0, 0.0, 40.0)),
        c.face('-Z', point=_pt(0.0, 0.0, 0.0)),
        name='bc',
    )
    assert _signed_gap(ab) > 0.0
    assert _signed_gap(bc) > 0.0
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    if backend == 'sparse':
        assert _bottom_mm(b) == pytest.approx(40.0, abs=1e-9)
        assert _bottom_mm(c) == pytest.approx(80.0, abs=1e-9)
        assert _signed_gap(ab) == pytest.approx(0.0, abs=1e-9)
        assert _signed_gap(bc) == pytest.approx(0.0, abs=1e-9)
        return
    assert _signed_gap(ab) == 0.0
    assert _signed_gap(bc) == 0.0
    assert _bottom_mm(b) == 40.0
    assert _bottom_mm(c) == 80.0
    assert result.residual == 0.0


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_accepted_pose_is_what_gets_cached(backend):
    """Warm start is the pulled-back pose, not the overshot x_sol."""
    asm, _, b, fa, fb = _two_cubes(80.0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest')
    first = solve_assembly(asm, backend=backend)
    assert first.converged
    assert _bottom_mm(b) == 40.0
    cached = _GLOBAL_CACHE.get(asm)
    assert cached is not None
    assert cached[2] == 0.04
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.0, 0.0, -0.920]
    second = solve_assembly(asm, backend=backend)
    assert second.warm_start is True
    assert _bottom_mm(b) == 40.0
    cached_again = _GLOBAL_CACHE.get(asm)
    assert cached_again is not None
    assert cached_again[2] == 0.04


# just outside: δ0 = 2e-8 m > default tol 1e-8, < 10× looser 1e-7.
# just inside: δ0 = 9e-9 m < 1e-8, > 10× tighter 1e-9; L-BFGS-B still
# steps through the plane, so a tighter-tol mutant would pull to 40 mm.
# Sign/inequality pins: hardware quick may run under JAX, so the
# unpulled just-inside float is not a Decision-5 literal.
_JUST_OUTSIDE_Z0_MM = (0.040 + 2.0e-8) * _MM
_JUST_INSIDE_Z0_MM = (0.040 + 9.0e-9) * _MM


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_pull_back_tol_just_inside_and_just_outside(backend):
    """δ0 just above default tol fires; just below does not.

    10× looser (1e-7) would skip the outside case; 10× tighter (1e-9)
    would pull the inside case.
    """
    # R9a t* × 0.5 is equivalent: bisection on [t*/2, 1] walks back to contact.
    asm_out, _, b_out, fa_out, fb_out = _two_cubes(
        _JUST_OUTSIDE_Z0_MM, axis='Z')
    out_h = asm_out.mate_hinge(fa_out, fb_out, name='nest')
    out = solve_assembly(asm_out, backend=backend)
    assert out.converged
    assert _bottom_mm(b_out) == 40.0
    assert _signed_gap(out_h) == 0.0
    asm_in, _, b_in, fa_in, fb_in = _two_cubes(
        _JUST_INSIDE_Z0_MM, axis='Z')
    in_h = asm_in.mate_hinge(fa_in, fb_in, name='nest')
    inside = solve_assembly(asm_in, backend=backend)
    assert inside.converged
    assert _signed_gap(in_h) < 0.0
    assert _bottom_mm(b_in) < 40.0


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_only_the_violated_hinge_is_pulled(backend):
    """An already-inside hinge on a second body stays put.

    box_c also has an X coincident, so L-BFGS-B moves it in X while
    leaving Z inside. A global-t* always-fire mutant
    (t* = max δ0/(δ0−δend) over every HINGE, interpolating the whole
    packed pose) would drag c's X off 40 mm even though the inside
    hinge's own denominator is 0.
    """
    asm = Assembly('one_violated', _UNITS, base_path=Path('/tmp'))
    a, b, c = _instance('a'), _instance('b'), _instance('c')
    asm._instances.extend((a, b, c))
    asm.mate_fixed(a, name='anchor')
    b.transform = np.eye(4)
    b.transform[:3, 3] = [0.0, 0.0, 80.0 / _MM]
    c.transform = np.eye(4)
    c.transform[:3, 3] = [0.0, 0.0, 20.0 / _MM]
    open_h = asm.mate_hinge(
        a.face('+Z', point=_pt(0.0, 0.0, 40.0)),
        b.face('-Z', point=_pt(0.0, 0.0, 0.0)),
        name='open',
    )
    inside_h = asm.mate_hinge(
        a.face('+Z', point=_pt(0.0, 0.0, 40.0)),
        c.face('-Z', point=_pt(0.0, 0.0, 0.0)),
        name='inside',
    )
    asm.mate_coincident(
        a.face('+X', point=_pt(40.0, 0.0, 0.0)),
        c.face('-X', point=_pt(0.0, 0.0, 0.0)),
        name='flush_x',
    )
    assert _signed_gap(open_h) > 0.0
    assert _signed_gap(inside_h) < 0.0
    result = solve_assembly(asm, backend=backend)
    assert result.converged
    assert _bottom_mm(b) == 40.0
    assert _signed_gap(open_h) == 0.0
    # Dense coincident on X is the usual FD 40 mm − a few nm; a global-t*
    # always-fire interpolates c from x=0 toward x=40 at t*_open ≈ 0.08
    # and lands near 3 mm. Numpy is bit-exact 40; dense keeps a sign pin
    # (Decision 5 band is only the off-axis-face guard).
    if backend == 'numpy':
        assert _x_mm(c) == 40.0
    else:
        assert _x_mm(c) > 39.0
    assert _bottom_mm(c) == 20.0
    assert _signed_gap(inside_h) < 0.0


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_cold_fallback_when_solved_rotation_is_rejected(backend):
    """Off-axis hinge: finite-diff tilt rejects the solved rotation.

    Face points 39 mm off the Z axis from a 41 mm start. The solved
    Euler tilt already has δ ≤ 0 at the cold translation, so the
    solved-rotation candidate is rejected and pull-back keeps the
    cold (identity) rotation. S3d (no cold fallback) leaves the
    overshoot near −292 mm.
    """
    asm, _, b, fa, fb = _two_cubes(
        41.0, axis='Z', offaxis=True, off_mm=39.0)
    nest = asm.mate_hinge(fa, fb, name='nest')
    R_cold = np.array(b.transform[:3, :3], copy=True)
    result, overshot = _solve_capturing_overshot(asm, backend)
    assert result.converged
    assert _bottom_mm(b) == 40.0
    assert _signed_gap(nest) == 0.0
    R_sol = _unpack_pose(overshot['x_sol'][:6])[:3, :3]
    assert not np.array_equal(R_sol, R_cold)
    assert np.array_equal(b.transform[:3, :3], R_cold)


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_pull_back_skips_when_not_converged(backend):
    """Lone HINGE overshoot reports rms=0, so it counts as converged.

    Pair it with an unsatisfied PARALLEL so the attempt stays
    unconverged; pull-back must not run.
    """
    asm, a, b, fa, fb = _two_cubes(80.0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest')
    asm.mate_parallel(a.face('+Z'), b.face('+X'), name='bad')
    result = solve_assembly(asm, backend=backend, max_iter=1)
    assert result.converged is False
    assert result.cancelled is False
    assert _bottom_mm(b) != 40.0


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_pull_back_skips_when_cancelled(backend):
    asm, _, b, fa, fb = _two_cubes(80.0, axis='Z')
    asm.mate_hinge(fa, fb, name='nest')
    result = solve_assembly(
        asm, backend=backend, should_cancel=lambda: True)
    assert result.cancelled is True
    assert _bottom_mm(b) != 40.0


@pytest.mark.parametrize('relpath', list(_EXAMPLE_TRANSFORM_SHA256))
def test_example_assemblies_without_hinge_match_main(relpath):
    loaded = KenformaRunner(solve_assembly=False).run(str(_EXAMPLES / relpath))
    assert loaded.errors == [], loaded.errors
    asm = loaded.assembly
    assert asm is not None
    kinds = {m.kind.name for m in asm.mates}
    assert 'HINGE' not in kinds
    result = solve_assembly(asm)
    assert result.converged
    # np.round(T, 12) + 0.0 (kills -0.0), instances in sorted name order.
    digest = hashlib.sha256()
    for inst in sorted(asm.instances, key=lambda i: i.name):
        T = np.round(np.asarray(inst.transform, dtype=np.float64), 12) + 0.0
        digest.update(np.ascontiguousarray(T).tobytes())
    assert digest.hexdigest() == _EXAMPLE_TRANSFORM_SHA256[relpath]


# angle_bracket.kenforma (was a sha256 row). bracket_horiz is fixed;
# bracket_vert translation is (0, 4 in, 0). Authored start was rx=90°,
# a stationary point of ANGLE(90): joint-face normals already parallel,
# energy a maximum, gradient 0. Cold RMS stayed at 4.472e-1 with 0
# iterations. Main landed on R=I via the identity (origin) start
# (cold then identity, 1 iteration): bracket_vert sat end-to-end above
# bracket_horiz (world AABB y 4..8 in, z 0..0.25 in). Identity is gone.
# A milliradian 3-axis Euler nudge then split backends — dense/numpy/JAX
# to Rx(180), sparse to Rz(180) (side by side in −X). The example's
# authored rx is 135° so the cold start is off that ridge; every
# backend (dense, numpy, JAX unrolled, sparse) lands on Rx(180) =
# diag(1, −1, −1): face-to-face directly under bracket_horiz
# (AABB y 0..4 in, z −0.25..0 in). Translation stays (0, 4 in, 0).
# ANGLE_BRACKET_ATOL = 1e-7 is 10x solver tol 1e-8; a dropped mate
# or pull-back moves it by mm.
ANGLE_BRACKET_ATOL = 1e-7
_ANGLE_BRACKET_VERT_T_M = np.array([0.0, 4.0 * INCH_SI, 0.0])
_ANGLE_BRACKET_VERT_R = np.diag([1.0, -1.0, -1.0])


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_angle_bracket_pose_pins(backend):
    loaded = KenformaRunner(solve_assembly=False).run(
        str(_EXAMPLES / 'angle_bracket.kenforma'))
    assert loaded.errors == [], loaded.errors
    asm = loaded.assembly
    assert asm is not None
    assert 'HINGE' not in {m.kind.name for m in asm.mates}
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert result.start == 'cold'
    T = {i.name: np.asarray(i.transform, dtype=np.float64)
         for i in asm.instances}
    assert np.array_equal(T['bracket_horiz'], np.eye(4))
    v = T['bracket_vert']
    assert np.array_equal(v[3], [0.0, 0.0, 0.0, 1.0])
    assert np.max(np.abs(v[:3, 3] - _ANGLE_BRACKET_VERT_T_M)) <= ANGLE_BRACKET_ATOL
    assert np.max(np.abs(v[:3, :3] - _ANGLE_BRACKET_VERT_R)) <= ANGLE_BRACKET_ATOL


def test_angle_bracket_pose_pins_jax_unrolled():
    pytest.importorskip('jax')
    loaded = KenformaRunner(solve_assembly=False).run(
        str(_EXAMPLES / 'angle_bracket.kenforma'))
    assert loaded.errors == [], loaded.errors
    asm = loaded.assembly
    assert asm is not None
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    assert result.start == 'cold'
    v = np.asarray(
        next(i.transform for i in asm.instances if i.name == 'bracket_vert'),
        dtype=np.float64)
    assert np.max(np.abs(v[:3, 3] - _ANGLE_BRACKET_VERT_T_M)) <= ANGLE_BRACKET_ATOL
    assert np.max(np.abs(v[:3, :3] - _ANGLE_BRACKET_VERT_R)) <= ANGLE_BRACKET_ATOL
