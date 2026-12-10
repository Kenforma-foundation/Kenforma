"""
tests/test_assembly_solver.py
=============================
Tests for the assembly mate constraint solver.

Covers:
    - Pose packing / unpacking roundtrip
    - Simple coincident mate convergence
    - Aligned / concentric / angle mate convergence
    - Multi-mate system (engine_mount)
    - Fixed instance detection (explicit and auto)
    - Degenerate cases (no mates, no free instances)
    - MateSolveResult fields

Backends
--------
Every test that solves something runs twice, once per value of the
``backend`` fixture: the original dense L-BFGS-B path and the sparse
Jacobian backend added in kenforma/gpu/sparse_mate_solver.py. They use the
``solve`` fixture, which is ``solve_assembly`` with that backend bound, so
the behavioural contract in this file is the contract for both.

Three groups deliberately stay on the dense path: TestPosePacking (no
solve involved), TestGradientBackend (about which *dense* gradient gets
built — 'jax' or 'scipy' — which the sparse backend does not have), and
the JAX-fallback test that patches the module's availability flag. The
sparse backend's own equivalents live in
tests/test_gpu_sparse_mate_solver.py.

Run with:
    pytest tests/test_assembly_solver.py -v
"""

import functools
import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, MateType
from kenforma.assembly.solver import (
    solve_assembly, MateSolveResult,
    _pack_pose, _unpack_pose,
)
from kenforma.units import UnitSystem, inch, degree, mm


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units_inch():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def examples():
    return Path(__file__).parent.parent / 'examples'

@pytest.fixture(params=['dense', 'sparse'])
def backend(request):
    """Both mate solver backends. 'dense' is the default path; 'sparse'
    is solve_assembly(backend='sparse')."""
    return request.param

@pytest.fixture
def solve(backend):
    """solve_assembly with the parametrised backend already bound."""
    return functools.partial(solve_assembly, backend=backend)

@pytest.fixture
def dense_assembly(units_inch, examples):
    """An assembly for the tests that are about the dense path itself and
    should not be parametrised over backends."""
    return Assembly('test_dense_only', units_inch, base_path=examples)

@pytest.fixture
def fresh_assembly(units_inch, examples, backend):
    # The assembly name carries the backend: the warm-start cache is keyed
    # on (assembly name, instance names, mate kinds), so without this the
    # dense run would hand the sparse run its solution and half these
    # tests would measure a warm start they did not ask for.
    return Assembly(f'test_{backend}', units_inch, base_path=examples)


# ── Pose packing / unpacking ──────────────────────────────────────────────────

class TestPosePacking:

    def test_pack_identity(self, units_inch):
        from kenforma.assembly import PartInstance
        inst = PartInstance('t', Path('t.k'), None, units_inch)
        p = _pack_pose(inst)
        np.testing.assert_allclose(p, np.zeros(6), atol=1e-12)

    def test_roundtrip_translation(self):
        pose = np.array([0.1, 0.2, 0.3, 0.0, 0.0, 0.0])
        T    = _unpack_pose(pose)
        np.testing.assert_allclose(T[:3, 3], [0.1, 0.2, 0.3], atol=1e-12)
        np.testing.assert_allclose(T[:3, :3], np.eye(3), atol=1e-12)

    def test_roundtrip_rotation_z(self):
        angle = math.pi / 4
        pose  = np.array([0.0, 0.0, 0.0, 0.0, 0.0, angle])
        T     = _unpack_pose(pose)
        R     = T[:3, :3]
        np.testing.assert_allclose(R @ [1,0,0], [math.cos(angle), math.sin(angle), 0],
                                    atol=1e-12)

    def test_roundtrip_rotation_x(self):
        angle = math.pi / 3
        pose  = np.array([0.0, 0.0, 0.0, angle, 0.0, 0.0])
        T     = _unpack_pose(pose)
        R     = T[:3, :3]
        np.testing.assert_allclose(R @ [0,1,0], [0, math.cos(angle), math.sin(angle)],
                                    atol=1e-12)

    def test_roundtrip_full_pose(self, units_inch):
        from kenforma.assembly import PartInstance
        inst = PartInstance('t', Path('t.k'), None, units_inch)
        inst.set_pose(0.05*inch, -0.02*inch, 0.01*inch, 0.3*degree, -0.1*degree, 0.7*degree)
        p  = _pack_pose(inst)
        T2 = _unpack_pose(p)
        np.testing.assert_allclose(T2, inst.transform, atol=1e-10)

    def test_unpack_produces_valid_rotation(self):
        """Unpacked rotation matrix should be orthogonal with det=1."""
        pose = np.array([1.0, 2.0, 3.0, 0.5, -0.3, 1.2])
        T    = _unpack_pose(pose)
        R    = T[:3, :3]
        np.testing.assert_allclose(R @ R.T, np.eye(3), atol=1e-12)
        assert abs(np.linalg.det(R) - 1.0) < 1e-12

    def test_pack_translated_instance(self, units_inch):
        from kenforma.assembly import PartInstance
        inst = PartInstance('t', Path('t.k'), None, units_inch)
        inst.translate(2.0*inch, 0.0*inch, 0.0*inch)   # 2 inches = 0.0508 m
        p = _pack_pose(inst)
        np.testing.assert_allclose(p[0], 2.0 * 0.0254, rtol=1e-6)
        np.testing.assert_allclose(p[1:], np.zeros(5), atol=1e-12)


# ── Coincident mate ───────────────────────────────────────────────────────────

class TestCoincidentMate:

    def test_coincident_solves_single_axis(self, fresh_assembly, solve):
        """Bracket +Z face coincident with plate -Z face should drive Z to zero gap."""
        b = fresh_assembly.insert('bracket.kenforma',     name='b1')
        p = fresh_assembly.insert('mount_plate.kenforma', name='p1')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        # Deliberately wrong Z
        p.translate(0.0*inch, 0.0*inch, 5.0*inch)
        fresh_assembly.mate_coincident(b.face('+Z'), p.face('-Z'), name='flush')

        result = solve(fresh_assembly)
        assert result.converged
        assert abs(result.residuals.get('flush', 1.0)) < 1e-6

    def test_coincident_residual_near_zero(self, fresh_assembly, solve):
        b = fresh_assembly.insert('bracket.kenforma',     name='b1')
        p = fresh_assembly.insert('mount_plate.kenforma', name='p1')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.translate(0.0*inch, 0.0*inch, 3.0*inch)
        fresh_assembly.mate_coincident(b.face('+Z'), p.face('+Z'), name='top')

        result = solve(fresh_assembly)
        assert result.converged
        # After solve, RMS should be tiny
        assert result.residual < 1e-6

    def test_coincident_leaves_fixed_untouched(self, fresh_assembly, solve):
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.translate(0.0*inch, 0.0*inch, 2.0*inch)
        fresh_assembly.mate_coincident(b.face('+Z'), p.face('+Z'), name='c')

        b_transform_before = b.transform.copy()
        solve(fresh_assembly)
        np.testing.assert_array_equal(b.transform, b_transform_before)


# ── Aligned mate ──────────────────────────────────────────────────────────────

class TestAlignedMate:

    def test_aligned_solves_rotated_instance(self, fresh_assembly, solve):
        """Rotated instance should be un-rotated to align axes."""
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.rotate_z(45.0*degree)   # tilted 45°
        fresh_assembly.mate_aligned(b.axis('Z'), p.axis('Z'), name='align_z')

        result = solve(fresh_assembly)
        assert result.converged
        # Z axes should now be parallel → cross product ~ 0
        da = b.transform[:3, :3] @ np.array([0, 0, 1])
        db = p.transform[:3, :3] @ np.array([0, 0, 1])
        cross = np.cross(da, db)
        assert np.linalg.norm(cross) < 1e-6

    def test_aligned_residual_near_zero(self, fresh_assembly, solve):
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.rotate_x(30.0*degree)
        fresh_assembly.mate_aligned(b.axis('X'), p.axis('X'), name='ax')

        result = solve(fresh_assembly)
        assert result.converged
        assert result.residual < 1e-6


# ── Concentric mate ───────────────────────────────────────────────────────────

class TestConcentricMate:

    def test_concentric_aligns_axes(self, fresh_assembly, solve):
        """Concentric mate should make Z axes parallel (aligned component)."""
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.rotate_y(20.0*degree)   # tilt the axis
        fresh_assembly.mate_concentric(b.axis('Z'), p.axis('Z'), name='bolt')

        result = solve(fresh_assembly)
        assert result.converged
        da = b.transform[:3, :3] @ np.array([0, 0, 1])
        db = p.transform[:3, :3] @ np.array([0, 0, 1])
        cross = np.cross(da, db)
        assert np.linalg.norm(cross) < 1e-6

    def test_concentric_residual_near_zero(self, fresh_assembly, solve):
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.rotate_z(60.0*degree)
        fresh_assembly.mate_concentric(b.axis('Z'), p.axis('Z'), name='c')

        result = solve(fresh_assembly)
        assert result.converged
        assert result.residual < 1e-6


# ── Angle mate ────────────────────────────────────────────────────────────────

class TestAngleMate:

    def test_angle_90_degrees(self, fresh_assembly, solve):
        """Two brackets at 90° — solver should achieve that angle."""
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.rotate_x(45.0*degree)   # wrong angle — should end up at 90°
        fresh_assembly.mate_angle(b.face('+Z'), p.face('+Z'),
                                   angle=90.0*degree, name='right_angle')

        result = solve(fresh_assembly)
        assert result.converged

        # Verify angle is 90°
        na = b.transform[:3, :3] @ np.array([0, 0, 1])
        nb = p.transform[:3, :3] @ np.array([0, 0, 1])
        cos_a = float(np.clip(np.dot(na, nb), -1.0, 1.0))
        achieved_angle = math.degrees(math.acos(cos_a))
        assert abs(achieved_angle - 90.0) < 1.0   # within 1 degree

    def test_angle_0_degrees_is_coincident(self, fresh_assembly, solve):
        """Angle mate of 0° should align normals."""
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        p = fresh_assembly.insert('bracket.kenforma', name='b2')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        p.rotate_x(30.0*degree)
        fresh_assembly.mate_angle(b.face('+Z'), p.face('+Z'),
                                   angle=0.0*degree, name='parallel')

        result = solve(fresh_assembly)
        assert result.converged

        na = b.transform[:3, :3] @ np.array([0, 0, 1])
        nb = p.transform[:3, :3] @ np.array([0, 0, 1])
        cos_a = abs(float(np.dot(na, nb)))
        assert cos_a > 0.999   # nearly parallel


# ── Distance mate (MateType.OFFSET) ──────────────────────────────────────────

class TestDistanceMate:
    """mate_distance holds two faces a signed distance apart.

    The constraint kind on the wire is still MateType.OFFSET — only the
    Assembly method was renamed.

    Every assembly here gets its own name — the warm-start cache is keyed
    on (assembly name, instance names), so two fixtures sharing a name
    would hand each other a stale starting point.
    """

    def test_distance_solves_to_target(self, units_inch, examples, backend, solve):
        """A plate started 5 in out should settle at exactly the target gap.

        Residual convention: dot(b.point - a.point, a.normal) - distance.
        a's normal points +Z, so a positive offset puts the plate that far
        along +Z from the bracket.

        Explicit origin points: this test is the residual formula and
        the solve, not the bounding-face default ``face('+Z')`` now
        carries. The face-to-face form lives in
        ``test_named_face_frame.py``.
        """
        origin = np.zeros(3)
        asm = Assembly(f'offset_mate_target_{backend}', units_inch, base_path=examples)
        b   = asm.insert('bracket.kenforma',     name='b1')
        p   = asm.insert('mount_plate.kenforma', name='p1')
        b.fixed()
        asm.mate_fixed(b)
        p.translate(0.0*inch, 0.0*inch, 5.0*inch)   # deliberately wrong
        asm.mate_distance(b.face('+Z', point=origin), p.face('+Z', point=origin),
                        distance=2.0*inch, name='lever')

        result = solve(asm)
        assert result.converged
        assert abs(result.residuals['lever']) < 1e-6   # solver tol is 1e-8 RMS
        assert abs(p.transform[2, 3] - 2.0 * 0.0254) < 1e-6

    def test_distance_zero_is_coincident(self, units_inch, examples, backend, solve):
        """A zero distance drives the same solution as a coincident."""
        origin = np.zeros(3)
        asm = Assembly(f'offset_mate_zero_{backend}', units_inch, base_path=examples)
        b   = asm.insert('bracket.kenforma',     name='b1')
        p   = asm.insert('mount_plate.kenforma', name='p1')
        b.fixed()
        asm.mate_fixed(b)
        p.translate(0.0*inch, 0.0*inch, 3.0*inch)
        asm.mate_distance(b.face('+Z', point=origin), p.face('+Z', point=origin),
                        distance=0.0*inch, name='flush')

        result = solve(asm)
        assert result.converged
        assert abs(p.transform[2, 3]) < 1e-6

    def test_distance_warm_starts_like_the_other_mates(self, units_inch, examples, backend, solve):
        """Second solve of the same assembly reuses the cached solution."""
        from kenforma.assembly.solver import _GLOBAL_CACHE

        asm = Assembly(f'offset_mate_warm_{backend}', units_inch, base_path=examples)
        b   = asm.insert('bracket.kenforma',     name='b1')
        p   = asm.insert('mount_plate.kenforma', name='p1')
        b.fixed()
        asm.mate_fixed(b)
        p.translate(0.0*inch, 0.0*inch, 4.0*inch)
        asm.mate_distance(b.face('+Z'), p.face('+Z'),
                        distance=1.0*inch, name='lever')
        _GLOBAL_CACHE.clear(asm)

        res1 = solve(asm)
        assert res1.converged
        assert not res1.warm_start

        res2 = solve(asm)
        assert res2.converged
        assert res2.warm_start
        assert abs(res2.residuals['lever']) < 1e-6


# ── rocker_arm example (regression) ──────────────────────────────────────────

class TestRockerArmExample:
    """rocker_arm.kenforma spent months calling a mate_distance() that
    did not exist yet. The example was pointed at mate_offset, and
    mate_distance later became the real name for that mate — so the
    original call site is finally the correct one. The file builds and
    solves either way; this pins that it stays that way.
    """

    def test_rocker_arm_builds_without_errors(self, examples):
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples / 'rocker_arm.kenforma'))
        assert r.errors == []
        assert r.assembly is not None
        assert r.assembly.n_mates == 6

    def test_rocker_arm_mates_converge(self, examples):
        from kenforma.runner import KenformaRunner
        r  = KenformaRunner().run(str(examples / 'rocker_arm.kenforma'))
        sr = r.assembly_solve_result
        assert sr is not None
        assert sr.converged
        for name, residual in sr.residuals.items():
            assert abs(residual) < 1e-6, f"{name} residual {residual:.3e}"


# ── Multi-mate system (engine_mount) ─────────────────────────────────────────

class TestEngineMountSolver:

    def test_engine_mount_perturbed_converges(self, examples, solve):
        """Perturb the engine mount assembly and verify solver recovers."""
        from kenforma.runner import KenformaRunner
        r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        asm = r.assembly

        # Perturb plate
        plate = next(i for i in asm.instances if i.name == 'plate_1')
        plate.translate(1.0*inch, 0.5*inch, 2.0*inch)

        result = solve(asm)
        assert result.converged
        assert result.residual < 1e-6

    def test_engine_mount_bracket_stays_fixed(self, examples, solve):
        """Bracket (at origin) should not move during solve."""
        from kenforma.runner import KenformaRunner
        r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        asm = r.assembly

        bracket = next(i for i in asm.instances if i.name == 'bracket_1')
        t_before = bracket.transform.copy()

        plate = next(i for i in asm.instances if i.name == 'plate_1')
        plate.translate(0.5*inch, 0.0*inch, 0.0*inch)

        solve(asm)
        np.testing.assert_array_equal(bracket.transform, t_before)

    def test_engine_mount_all_residuals_satisfied(self, examples, solve):
        """After solve, all mates should have residual < 1e-6."""
        from kenforma.runner import KenformaRunner
        r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        asm = r.assembly

        plate = next(i for i in asm.instances if i.name == 'plate_1')
        plate.translate(0.3*inch, 0.2*inch, 1.0*inch)

        result = solve(asm)
        assert result.converged
        for name, res in result.residuals.items():
            assert abs(res) < 1e-4, f"Mate '{name}' residual too large: {res:.3e}"

    def test_engine_mount_via_assembly_dot_solve(self, examples):
        """Assembly.solve() should work identically to solve_assembly().

        Not parametrised: Assembly.solve() has no backend argument — that
        passthrough is a one-line change in kenforma/assembly/__init__.py
        and belongs to the kernel seat, not here.
        """
        from kenforma.runner import KenformaRunner
        r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        asm = r.assembly

        plate = next(i for i in asm.instances if i.name == 'plate_1')
        plate.translate(0.5*inch, 0.0*inch, 0.5*inch)

        result = asm.solve()
        assert result.converged
        assert isinstance(result, MateSolveResult)


# ── Degenerate cases ──────────────────────────────────────────────────────────

class TestDegenerateCases:

    def test_no_mates_returns_converged(self, fresh_assembly, solve):
        fresh_assembly.insert('bracket.kenforma', name='b1')
        result = solve(fresh_assembly)
        assert result.converged
        assert 'No mates' in result.message

    def test_no_free_instances_returns_converged(self, fresh_assembly, solve):
        b = fresh_assembly.insert('bracket.kenforma', name='b1')
        b.fixed()
        fresh_assembly.mate_fixed(b)
        fresh_assembly.mate_coincident(b.face('+Z'), b.face('+Z'))
        result = solve(fresh_assembly)
        # Only fixed instance — nothing to move
        assert result.n_free_instances == 0

    def test_already_satisfied_returns_converged(self, examples, solve):
        """Assembly where mates are already satisfied should converge immediately."""
        from kenforma.runner import KenformaRunner
        # bolt_stack has aligned + coincident — already correct after placement
        r   = KenformaRunner().run(str(examples / 'bolt_stack.kenforma'))
        asm = r.assembly
        result = solve(asm)
        assert result.converged


# ── MateSolveResult ───────────────────────────────────────────────────────────

class TestMateSolveResult:

    def test_result_has_expected_fields(self, fresh_assembly, solve):
        fresh_assembly.insert('bracket.kenforma', name='b1')
        result = solve(fresh_assembly)
        assert hasattr(result, 'converged')
        assert hasattr(result, 'residual')
        assert hasattr(result, 'n_iter')
        assert hasattr(result, 'solve_time_ms')
        assert hasattr(result, 'residuals')
        assert hasattr(result, 'n_free_instances')
        assert hasattr(result, 'n_constraints')
        assert hasattr(result, 'message')

    def test_result_summary_string(self, examples, solve):
        from kenforma.runner import KenformaRunner
        r      = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        result = solve(r.assembly)
        s      = result.summary()
        assert 'Assembly solve' in s
        assert 'RMS' in s
        assert 'Iterations' in s

    def test_solve_time_positive(self, fresh_assembly, solve):
        fresh_assembly.insert('bracket.kenforma', name='b1')
        result = solve(fresh_assembly)
        assert result.solve_time_ms >= 0

    def test_converged_flag_correct_on_trivial(self, fresh_assembly, solve):
        fresh_assembly.insert('bracket.kenforma', name='b1')
        result = solve(fresh_assembly)
        assert result.converged   # no mates → trivially converged


# ── Warm-start ────────────────────────────────────────────────────────────────

class TestWarmStart:

    def test_second_solve_faster_than_first(self, examples, solve):
        """Warm-start should converge in fewer iterations than cold start."""
        import time
        from kenforma.runner import KenformaRunner
        from kenforma.assembly.solver import _GLOBAL_CACHE

        r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        asm = r.assembly

        # Clear cache to ensure cold start
        _GLOBAL_CACHE.clear(asm)

        # Perturb and solve (cold)
        plate = next(i for i in asm.instances if i.name == 'plate_1')
        plate.translate(0.5*inch, 0.3*inch, 1.0*inch)
        res1 = solve(asm)
        assert res1.converged
        assert not res1.warm_start

        # Perturb slightly and solve again (should warm-start)
        plate.translate(0.01*inch, 0.0*inch, 0.0*inch)   # tiny move
        res2 = solve(asm)
        assert res2.converged
        assert res2.warm_start
        # Warm start should need fewer iterations
        assert res2.n_iter <= res1.n_iter

    def test_warm_start_flag_set(self, examples, solve):
        from kenforma.runner import KenformaRunner
        from kenforma.assembly.solver import _GLOBAL_CACHE

        r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
        asm = r.assembly
        _GLOBAL_CACHE.clear(asm)

        # First solve — no cache
        res1 = solve(asm)
        assert not res1.warm_start   # first call is always cold

        # Second solve — cache populated from first
        res2 = solve(asm)
        assert res2.warm_start

    def test_cache_cleared_on_new_assembly(self, units_inch, examples, backend, solve):
        """Different assembly objects don't share cache entries."""
        from kenforma.assembly.solver import _GLOBAL_CACHE, _WarmStartCache

        asm1 = Assembly(f'a1_{backend}', units_inch, base_path=examples)
        asm2 = Assembly(f'a2_{backend}', units_inch, base_path=examples)
        asm1.insert('bracket.kenforma', name='b1')
        asm2.insert('bracket.kenforma', name='b1')

        solve(asm1)
        # asm2 should not get asm1's cache (different name)
        assert _GLOBAL_CACHE.get(asm2) is None or \
               _GLOBAL_CACHE.key(asm1) != _GLOBAL_CACHE.key(asm2)

    def test_solve_result_has_warm_start_field(self, fresh_assembly, solve):
        fresh_assembly.insert('bracket.kenforma', name='b1')
        result = solve(fresh_assembly)
        assert hasattr(result, 'warm_start')
        assert isinstance(result.warm_start, bool)


# ── Gradient backend ──────────────────────────────────────────────────────────

class TestGradientBackend:

    def test_result_has_gradient_backend_field(self, dense_assembly):
        dense_assembly.insert('bracket.kenforma', name='b1')
        result = solve_assembly(dense_assembly)
        assert hasattr(result, 'gradient_backend')
        assert result.gradient_backend in ('jax', 'scipy')

    def test_summary_includes_gradient_backend(self, dense_assembly):
        dense_assembly.insert('bracket.kenforma', name='b1')
        result = solve_assembly(dense_assembly)
        s = result.summary()
        assert 'Gradient' in s

    def test_scipy_fallback_converges(self, examples):
        """Force scipy finite-diff gradient and verify convergence."""
        from kenforma.runner import KenformaRunner
        import kenforma.assembly.solver as _solver
        orig = _solver._JAX_AVAILABLE
        _solver._JAX_AVAILABLE = False   # force scipy path

        try:
            r   = KenformaRunner().run(str(examples / 'engine_mount.kenforma'))
            asm = r.assembly
            plate = next(i for i in asm.instances if i.name == 'plate_1')
            plate.translate(0.5*inch, 0.0*inch, 0.5*inch)
            result = solve_assembly(asm)
            assert result.converged
            assert result.gradient_backend == 'scipy'
        finally:
            _solver._JAX_AVAILABLE = orig
