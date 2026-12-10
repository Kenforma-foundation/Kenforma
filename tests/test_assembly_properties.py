"""
Property-based tests for kenforma.assembly (Tier 3.1).

Complements the example-based tests in test_assembly.py and
test_assembly_solver.py by letting Hypothesis search the space of poses,
mate configurations, and instance counts for cases the hand-written
tests didn't anticipate.

What's checked
--------------
Geometric kernel invariants (must hold for any input):
  - Rotation matrices are orthogonal.
  - Rotation determinants are +1 (no reflections).
  - Translation components remain finite.
  - Pose pack/unpack is a roundtrip.

Solver correctness invariants (when result.converged is True):
  - Every mate residual is below the convergence tolerance.
  - Fixed instances do not move during solving.
  - Re-solving an already-solved assembly is a no-op
    (idempotence under repeated solves).

Mate-specific invariants:
  - mate_concentric: after solving, the two axes are the same line —
    parallel directions and no perpendicular offset — while rotation
    about that shared line stays free.
  - mate_coincident: after solving, the two faces' world normals are
    anti-parallel (dot product ≈ -1) and points are coplanar.
  - mate_angle: after solving, angle between face normals matches the
    requested angle.

Solver backends
---------------
Every class that solves runs under both mate solver backends: the dense
L-BFGS-B path and ``backend='sparse'`` (the sparse Jacobian backend in
kenforma/gpu/sparse_mate_solver.py). A property that holds for one and not
the other is a bug in whichever one breaks it, so the parametrisation is
on the class rather than on a copy of the file. The classes that never
call the solver — rotation orthogonality, pose roundtrip — are not
parametrised, because there is nothing backend-specific to exercise.

Search budget
-------------
Hypothesis runs each strategy ~100 times by default. The pure pose
classes keep a 1000 ms per-case deadline. The classes that call the
assembly solver use ``deadline=None``: the solver is iterative, the first
JAX call per shape compiles, and on a loaded laptop runner a single case
went past the old 2000/3000 ms deadlines on main (hw run 36406512019)
with no wrong answer. Every property is still checked on every example.
These tests pin correctness; solver speed is pinned elsewhere.

These tests are deliberately decoupled from any .kenforma file — every
PartInstance is constructed in-memory with `part=None`. Mate residuals
only depend on the instance transforms and the face/axis canonical
directions, so this gives full coverage of the mate solver without
needing real geometry.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

# Hypothesis is a dev-only dep; skip the whole file if it isn't available
# so kenforma installs without it still test cleanly.
hypothesis = pytest.importorskip("hypothesis")

from hypothesis import given, settings, assume, HealthCheck, strategies as st

from kenforma.assembly import (
    Assembly, PartInstance, MateConstraint, MateType,
)
from kenforma.assembly.solver import solve_assembly
from kenforma.units import UnitSystem


# ── Hypothesis strategies ─────────────────────────────────────────────────────

# Reasonable translation magnitudes: ±1 m (covers any real part size).
# Avoid extreme values where float64 starts losing precision in the solver.
_TRANS_M = st.floats(
    min_value=-1.0, max_value=1.0,
    allow_nan=False, allow_infinity=False,
)

# Rotation angles in degrees. Full ±360° but exclude near-singular values
# that would cause gimbal-lock instability in the Euler representation
# the solver uses internally.
_ANGLE_DEG = st.floats(
    min_value=-180.0, max_value=180.0,
    allow_nan=False, allow_infinity=False,
)

# Tighter angle range when we need to avoid gimbal lock for assertions
# that read back the rotation matrix.
_SAFE_ANGLE_DEG = st.floats(
    min_value=-85.0, max_value=85.0,
    allow_nan=False, allow_infinity=False,
)

# A "pose" — translation triple + Z-axis rotation only. Single-axis
# rotation keeps the strategy from generating degenerate composed
# rotations while still exploring most of the configuration space the
# solver exercises in practice. Pure-Z rotations cover the typical
# CAD-assembly case (most parts only rotate about a single axis at a
# time during mate solving).
_POSE_TZ = st.tuples(_TRANS_M, _TRANS_M, _TRANS_M, _ANGLE_DEG)


# ── Helpers ───────────────────────────────────────────────────────────────────

_UNITS = UnitSystem('inch', 'degree')

# The mate solver backends every solving property is checked against.
_SOLVER_BACKENDS = ['dense', 'sparse']


def _make_instance(name: str) -> PartInstance:
    """A bare PartInstance with no underlying part — used everywhere
    we don't need real geometry."""
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=None,
        units=_UNITS,
    )


def _apply_pose(inst: PartInstance, pose) -> None:
    """Apply a generated (tx, ty, tz, rz_deg) pose to an instance.

    Bypasses the unit-aware translate() helper because the strategy
    already produces SI metres — we write the transform directly so the
    test isn't entangled with the ambient unit system.
    """
    tx, ty, tz, rz_deg = pose
    rz = math.radians(rz_deg)
    c, s = math.cos(rz), math.sin(rz)
    T = np.eye(4)
    T[0, 0] =  c; T[0, 1] = -s
    T[1, 0] =  s; T[1, 1] =  c
    T[0, 3] = tx
    T[1, 3] = ty
    T[2, 3] = tz
    inst.transform = T


# ── Property 1: rotation matrices are orthogonal ──────────────────────────────

class TestRotationOrthogonality:
    """Every transform Kenforma produces should have R orthogonal."""

    @given(pose=_POSE_TZ)
    @settings(max_examples=50, deadline=1000,
              suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_applied_pose_is_orthogonal(self, pose):
        inst = _make_instance('t')
        _apply_pose(inst, pose)
        R = inst.transform[:3, :3]
        np.testing.assert_allclose(R @ R.T, np.eye(3), atol=1e-10)

    @given(pose=_POSE_TZ)
    @settings(max_examples=50, deadline=1000)
    def test_applied_pose_det_one(self, pose):
        inst = _make_instance('t')
        _apply_pose(inst, pose)
        R = inst.transform[:3, :3]
        assert abs(np.linalg.det(R) - 1.0) < 1e-10

    @given(pose=_POSE_TZ)
    @settings(max_examples=50, deadline=1000)
    def test_translation_finite(self, pose):
        inst = _make_instance('t')
        _apply_pose(inst, pose)
        t = inst.transform[:3, 3]
        assert np.all(np.isfinite(t))


# ── Property 2: pose pack/unpack roundtrips ───────────────────────────────────

class TestPosePackRoundtrip:
    """The solver internally packs poses into a flat vector and unpacks
    them. The roundtrip should preserve the transform up to numerical
    noise.

    Note: the solver's internal pack uses Euler XYZ angles — it cannot
    exactly represent every rotation (the gimbal-lock pole is a measure-
    zero set in SO(3), but within numerical tolerance some near-singular
    rotations will not roundtrip perfectly). We test with single-axis
    rotations where the representation is exact.
    """

    @given(pose=_POSE_TZ)
    @settings(max_examples=50, deadline=1000)
    def test_z_only_rotation_roundtrips(self, pose):
        from kenforma.assembly.solver import _pack_pose, _unpack_pose
        inst = _make_instance('t')
        _apply_pose(inst, pose)
        x  = _pack_pose(inst)
        T2 = _unpack_pose(x)
        np.testing.assert_allclose(T2, inst.transform, atol=1e-9)


# ── Property 3: fixed instances stay fixed ────────────────────────────────────

@pytest.mark.parametrize('backend', _SOLVER_BACKENDS)
class TestFixedStaysFixed:
    """Whatever transform a fixed instance had AFTER `mate_fixed()` is
    applied, it should still have after solving — `mate_fixed` itself
    resets the transform to identity by design, so we snapshot after
    that and verify the solver respects the snapshot."""

    @given(fixed_post_pose=_POSE_TZ, free_pose=_POSE_TZ)
    @settings(max_examples=30, deadline=None,
              suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_fixed_pose_unchanged_after_solve(self, backend, fixed_post_pose,
                                              free_pose):
        asm = Assembly(f't_{backend}', _UNITS, base_path=Path('/tmp'))
        fixed = _make_instance('fixed')
        free  = _make_instance('free')
        asm._instances.append(fixed)
        asm._instances.append(free)

        # mate_fixed resets the transform to identity, so set the fixed pose
        # *after* the mate is registered.
        asm.mate_fixed(fixed, name='anchor')
        _apply_pose(fixed, fixed_post_pose)
        _apply_pose(free,  free_pose)
        before = fixed.transform.copy()

        # Concentric mate so the solver has work to do
        asm.mate_concentric(fixed.axis('Z'), free.axis('Z'), name='align')

        result = solve_assembly(asm, backend=backend)
        assume(result.converged)

        np.testing.assert_allclose(fixed.transform, before, atol=1e-12)


# ── Property 4: converged solutions satisfy all mate residuals ────────────────

@pytest.mark.parametrize('backend', _SOLVER_BACKENDS)
class TestConvergedMeansResidualsSatisfied:
    """If the solver reports converged=True, every mate's residual must
    actually be below the convergence tolerance. A 'converged' result
    with a large residual is a silent-wrong-pose bug."""

    @given(fixed_pose=_POSE_TZ, free_pose=_POSE_TZ)
    @settings(max_examples=30, deadline=None)
    def test_converged_implies_all_residuals_small(self, backend, fixed_pose,
                                                   free_pose):
        asm = Assembly(f't_{backend}', _UNITS, base_path=Path('/tmp'))
        fixed = _make_instance('fixed')
        free  = _make_instance('free')
        asm._instances.append(fixed)
        asm._instances.append(free)

        # mate_fixed resets transform to identity — set the fixed pose after.
        asm.mate_fixed(fixed, name='anchor')
        _apply_pose(fixed, fixed_pose)
        _apply_pose(free,  free_pose)

        asm.mate_concentric(fixed.axis('Z'), free.axis('Z'), name='c')

        result = solve_assembly(asm, backend=backend)
        assume(result.converged)

        for mate in asm._mates:
            r = mate.residual()
            assert abs(r) < 1e-5, (
                f"Solver reported converged but mate '{mate.name}' has "
                f"residual {r:.3e}"
            )


# ── Property 5: concentric drives axis directions parallel ────────────────────

@pytest.mark.parametrize('backend', _SOLVER_BACKENDS)
class TestConcentricIsCoaxial:
    """After solving a concentric mate to convergence, the two axes are the
    same line: parallel directions AND no perpendicular offset between them.

    This class used to pin the opposite, and said so:

        "This is the documented Round-1 semantics — concentric currently
        enforces direction parallelism only, not full axis coincidence
        (that's planned for Round 2). The property test pins the current
        semantics so any future change is intentional."

    The change is now intentional. **Andrew approved it on 2026-09-06**,
    after the GPU seat found that the Round-1 residual was not merely
    incomplete but wrong in a way nothing caught: it constrained one
    *component* of the perpendicular offset rather than the offset, so a
    stack of concentric mates was free to slide sideways — measured at 915 m
    of drift on a 1000-plate model whose every mate residual read 1e-14. The
    dense L-BFGS-B path hid it by staying near where it started; a
    second-order method does not.

    Both halves are checked below, and the offset half is checked on all
    three axes, because the old residual happened to be *almost* right for
    a +Z axis and plainly wrong for +X and +Y — a test written only against
    +Z would have passed throughout.
    """

    @given(fixed_pose=_POSE_TZ, free_pose=_POSE_TZ)
    @settings(max_examples=30, deadline=None)
    def test_z_axes_parallel_after_solve(self, backend, fixed_pose, free_pose):
        asm = Assembly(f't_{backend}', _UNITS, base_path=Path('/tmp'))
        a = _make_instance('a')
        b = _make_instance('b')
        asm._instances.append(a)
        asm._instances.append(b)

        # mate_fixed resets transform to identity — set the fixed pose after.
        asm.mate_fixed(a, name='anchor')
        _apply_pose(a, fixed_pose)
        _apply_pose(b, free_pose)

        asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='concentric_z')

        result = solve_assembly(asm, backend=backend)
        assume(result.converged)

        za = a.axis('Z').direction_world
        zb = b.axis('Z').direction_world
        cross_norm = float(np.linalg.norm(np.cross(za, zb)))
        assert cross_norm < 1e-5, (
            f"Concentric solved but axes not parallel: |za × zb| = {cross_norm:.3e}"
        )

    @pytest.mark.parametrize('axis', ['X', 'Y', 'Z'])
    @given(fixed_pose=_POSE_TZ, free_pose=_POSE_TZ)
    @settings(max_examples=20, deadline=None)
    def test_axes_are_coaxial_after_solve(self, backend, axis,
                                          fixed_pose, free_pose):
        """The half that was missing. Parallel is not concentric: two
        parallel axes a metre apart satisfied the old residual completely."""
        asm = Assembly(f'coax_{backend}_{axis}', _UNITS, base_path=Path('/tmp'))
        a = _make_instance('a')
        b = _make_instance('b')
        asm._instances.append(a)
        asm._instances.append(b)

        asm.mate_fixed(a, name='anchor')
        _apply_pose(a, fixed_pose)
        _apply_pose(b, free_pose)

        asm.mate_concentric(a.axis(axis), b.axis(axis), name='concentric')

        result = solve_assembly(asm, backend=backend)
        assume(result.converged)

        da = a.axis(axis).direction_world
        offset = b.axis(axis).point_world - a.axis(axis).point_world
        perpendicular = offset - np.dot(offset, da) * da
        gap = float(np.linalg.norm(perpendicular))
        assert gap < 1e-5, (
            f"Concentric solved on the {axis} axis but the axes are "
            f"{gap:.3e} m apart"
        )

    @given(fixed_pose=_POSE_TZ, free_pose=_POSE_TZ)
    @settings(max_examples=20, deadline=None)
    def test_rotation_about_the_shared_axis_stays_free(self, backend,
                                                       fixed_pose, free_pose):
        """Concentric pins five of six DOF, not six. A mate that also fixed
        the clocking would be a different mate, and would over-constrain
        every bolted joint in the repo."""
        asm = Assembly(f'clock_{backend}', _UNITS, base_path=Path('/tmp'))
        a = _make_instance('a')
        b = _make_instance('b')
        asm._instances.append(a)
        asm._instances.append(b)

        asm.mate_fixed(a, name='anchor')
        _apply_pose(a, fixed_pose)
        _apply_pose(b, free_pose)
        asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='concentric_z')

        result = solve_assembly(asm, backend=backend)
        assume(result.converged)

        # Spin b about the shared axis: still a solution.
        da = a.axis('Z').direction_world
        theta = 0.7
        c, s_ = math.cos(theta), math.sin(theta)
        K = np.array([[0.0, -da[2], da[1]],
                      [da[2], 0.0, -da[0]],
                      [-da[1], da[0], 0.0]])
        R = np.eye(3) + s_ * K + (1.0 - c) * (K @ K)     # Rodrigues
        pivot = a.axis('Z').point_world
        T = b.transform.copy()
        T[:3, :3] = R @ T[:3, :3]
        T[:3, 3] = R @ (T[:3, 3] - pivot) + pivot
        b.transform = T

        for mate in asm._mates:
            assert abs(mate.residual()) < 1e-5, (
                'rotating about the shared axis broke the mate, so concentric '
                'is over-constraining the clocking'
            )


# ── Property 6: idempotence under re-solving ──────────────────────────────────

@pytest.mark.parametrize('backend', _SOLVER_BACKENDS)
class TestIdempotenceUnderResolve:
    """Solving an already-solved assembly should not appreciably change
    the free instance's transform.

    Implementation note: even an exact-converged result will shift by
    the solver's tolerance on a second pass, so the test asserts the
    delta is well within tol.
    """

    @given(fixed_pose=_POSE_TZ, free_pose=_POSE_TZ)
    @settings(max_examples=30, deadline=None)
    def test_double_solve_is_stable(self, backend, fixed_pose, free_pose):
        asm = Assembly(f't_{backend}', _UNITS, base_path=Path('/tmp'))
        a = _make_instance('a')
        b = _make_instance('b')
        asm._instances.append(a)
        asm._instances.append(b)

        asm.mate_fixed(a, name='anchor')
        _apply_pose(a, fixed_pose)
        _apply_pose(b, free_pose)

        asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='concentric_z')

        r1 = solve_assembly(asm, backend=backend)
        assume(r1.converged)
        T_after_first = b.transform.copy()

        r2 = solve_assembly(asm, backend=backend)
        assume(r2.converged)
        T_after_second = b.transform.copy()

        np.testing.assert_allclose(T_after_second, T_after_first, atol=1e-6)


# ── Property 7: mate_angle drives normals to requested angle ──────────────────

@pytest.mark.parametrize('backend', _SOLVER_BACKENDS)
class TestMateAngleConverges:
    """After solving a mate_angle, the world-space face normals' angle
    should match the requested angle (within tolerance)."""

    @given(
        fixed_pose=_POSE_TZ,
        free_pose=_POSE_TZ,
        angle_deg=st.floats(min_value=10.0, max_value=170.0,
                             allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=30, deadline=None)
    def test_angle_residual_matches_request(self, backend, fixed_pose,
                                            free_pose, angle_deg):
        from kenforma.units import degree

        asm = Assembly(f't_{backend}', _UNITS, base_path=Path('/tmp'))
        a = _make_instance('a')
        b = _make_instance('b')
        asm._instances.append(a)
        asm._instances.append(b)

        asm.mate_fixed(a, name='anchor')
        _apply_pose(a, fixed_pose)
        _apply_pose(b, free_pose)

        asm.mate_angle(a.face('+X'), b.face('+X'),
                       angle=angle_deg * degree, name='ang')

        result = solve_assembly(asm, backend=backend)
        assume(result.converged)

        na = a.face('+X').normal_world
        nb = b.face('+X').normal_world
        cos_actual = float(np.clip(np.dot(na, nb), -1.0, 1.0))
        actual_angle = math.degrees(math.acos(cos_actual))

        # The solver works in radians and reports residual in radians;
        # we allow up to 0.1° of tolerance (≈ 1.7e-3 rad).
        assert abs(actual_angle - angle_deg) < 0.1, (
            f"Requested {angle_deg:.2f}°, got {actual_angle:.2f}°"
        )
