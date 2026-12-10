"""
tests/test_assembly_batched_graph.py
=====================================
The dense JAX residual is a bucketed, data-driven function. These tests
pin three things that used to be true only because every assembly
compiled its own graph:

* the solved poses match the unrolled graph, within ``POSE_ATOL``;
* grounding, warm start, and the result fields that report DOF and
  failure are the same;
* a second assembly in the same size bucket, and an edit of a mate
  value, do not compile again.

``POSE_ATOL`` is 1e-6 on the 4×4 transforms (metres, and the rotation
matrix). That is the solver's own acceptance (``rms < tol * 100`` with
the default ``tol=1e-8``). The example comparison starts from a seeded
non-rigid perturbation of the free instances only. A rigid shift of
every instance, grounds included, is still a solution and the solver
returns in 0 iterations, so that start cannot fail. Kernel measured
the three backends within 8e-13 m of each other from this start.

Run with:
    pytest tests/test_assembly_batched_graph.py -v
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, MateType, PartInstance
from kenforma.assembly.batched_mates import (
    BUCKET_MIN, bucket_size, pack_assembly, numpy_value_and_grad,
    compiled_value_and_grad,
)
from kenforma.assembly.solver import (
    solve_assembly, _compute_residuals, _pack_pose, _unpack_pose,
    _GLOBAL_CACHE,
)
from kenforma.units import UnitSystem, degree, meter


# Transforms: metres and a rotation matrix. See the module docstring.
POSE_ATOL = 1e-6

_UNITS = UnitSystem('inch', 'degree')
EXAMPLES = Path(__file__).parent.parent / 'examples'

# Shipped assembly examples. micro_turbojet is not on main yet; it
# arrives with https://github.com/Kenforma-foundation/kenforma/pull/2548.
# TODO: once that example lands, switch its entry to a strict xfail
# (pytest.param('micro_turbojet.kenforma', marks=pytest.mark.xfail(
# strict=True, reason='500-iteration cap, about 1.25 mm apart'))).
# From a non-rigid start every backend stops at that cap, and that
# predates this change. Do not leave the file out of the list.
EXAMPLE_ASSEMBLIES = (
    'angle_bracket.kenforma',
    'bolt_stack.kenforma',
    'engine_mount.kenforma',
    'rocker_arm.kenforma',
    'starfighter.kenforma',
    'transparency_demo.kenforma',
)


def _instance(name: str) -> PartInstance:
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _reset(asm: Assembly) -> None:
    """Cold start: drop the warm-start vector and the remembered ground."""
    _GLOBAL_CACHE.clear(asm)
    if hasattr(asm, '_inferred_fixed_names'):
        del asm._inferred_fixed_names


def _snapshot(asm: Assembly) -> list[np.ndarray]:
    return [inst.transform.copy() for inst in asm.instances]


def _restore(asm: Assembly, transforms: list[np.ndarray]) -> None:
    for inst, T in zip(asm.instances, transforms):
        inst.transform = T.copy()
    _reset(asm)


def _jax():
    pytest.importorskip('jax')
    import jax
    return jax


# ── Bucket policy ────────────────────────────────────────────────────────────

class TestBucketPolicy:
    """The policy documented on ``batched_mates``."""

    def test_zero_stays_zero(self):
        assert bucket_size(0) == 0

    def test_minimum_covers_the_small_counts(self):
        for n in range(1, BUCKET_MIN + 1):
            assert bucket_size(n) == BUCKET_MIN

    def test_powers_of_two_above_the_minimum(self):
        assert bucket_size(BUCKET_MIN + 1) == BUCKET_MIN * 2
        assert bucket_size(48) == 64
        assert bucket_size(1000) == 1024

    def test_padding_is_mask_zero_and_changes_nothing(self):
        asm = _mixed('pad')
        free, fixed, _all = _view(asm)
        x = np.concatenate([_pack_pose(inst) for inst in free])
        raw = pack_assembly(free, fixed, asm.mates, pad=False)
        padded = pack_assembly(free, fixed, asm.mates, pad=True)
        e_raw, g_raw = numpy_value_and_grad(x, raw)
        e_pad, g_pad = numpy_value_and_grad(x, padded)
        assert e_pad == pytest.approx(e_raw, abs=0.0, rel=0.0)
        np.testing.assert_array_equal(g_pad, g_raw)
        # Spare rows are exactly 0, live rows exactly 1.
        for kind, group in padded.mates.items():
            mask = group['mask']
            live = raw.mates[kind]['mask'].shape[0]
            if live:
                np.testing.assert_array_equal(mask[:live], 1.0)
            if mask.shape[0] > live:
                np.testing.assert_array_equal(mask[live:], 0.0)


# ── Energy and analytic gradient ─────────────────────────────────────────────

def _mixed(name: str) -> Assembly:
    """One of every mate type, in a pose where every derivative is live."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b, c = _instance('a'), _instance('b'), _instance('c')
    asm._instances.extend((a, b, c))
    asm.mate_fixed(a, name='anchor')
    b.transform = _unpack_pose(np.array([0.012, -0.007, 0.021, 0.0, 0.0, 0.0]))
    c.transform = _unpack_pose(np.array([-0.015, 0.018, 0.009, 0.20, -0.15, 0.40]))
    asm.mate_coincident(
        a.face('+Z', point=np.array([0.01, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.004])), name='flush')
    asm.mate_distance(
        a.face('+X', point=np.array([0.02, 0.0, 0.0])),
        c.face('-X', point=np.array([-0.01, 0.0, 0.0])),
        distance=0.004 * meter, name='gap')
    asm.mate_aligned(a.axis('X'), b.axis('Y'), name='square')
    asm.mate_concentric(
        b.axis('Z', point=np.array([0.02, 0.01, 0.0])),
        c.axis('Z', point=np.array([-0.01, 0.0, 0.02])), name='bolt')
    asm.mate_angle(a.face('+Y'), c.axis('X'), angle=30 * degree, name='ang')
    asm.mate_parallel(a.face('+Z'), c.face('+Y'), name='par')
    asm.mate_perpendicular(a.face('+X'), b.face('+Y'), name='perp')
    asm.mate_tangent(
        a.face('+Z', point=np.array([0.0, 0.0, 0.01])),
        c.axis('X', point=np.array([0.0, 0.02, 0.0])),
        radius=0.005 * meter, name='tan')
    asm.mate_hinge(
        a.face('+Y', point=np.array([0.0, 0.01, 0.0])),
        b.face('-Y', point=np.array([0.0, -0.01, 0.0])),
        clearance=0.001 * meter, name='hin')
    asm.mate_midplane(b.face('+Z'), c.face('+Z'), name='mid')
    return asm


def _view(asm: Assembly):
    """Free instances and transforms, the way a FIXED mate grounds them."""
    fixed_names = {
        m.entity_a.instance.name for m in asm.mates
        if m.kind.name == 'FIXED' and m.entity_a is not None
    }
    free = [i for i in asm.instances if i.name not in fixed_names]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    fixed_T = {n: all_T[n] for n in fixed_names}
    return free, fixed_T, all_T


class TestEnergyMatchesTheResidual:
    """The packed energy is ``_compute_residuals`` squared, and the
    analytic gradient is the derivative of that scalar."""

    def test_energy_matches_compute_residuals(self):
        asm = _mixed('energy')
        free, fixed, all_T = _view(asm)
        rng = np.random.default_rng(0)
        x = np.concatenate([_pack_pose(i) for i in free])
        x = x + rng.normal(scale=0.01, size=x.shape)
        reference = _compute_residuals(x, free, all_T, asm.mates)
        pack = pack_assembly(free, fixed, asm.mates, pad=False)
        energy, _grad = numpy_value_and_grad(x, pack)
        assert pack.n_residuals == len(reference)
        assert energy == pytest.approx(float(np.dot(reference, reference)),
                                        rel=0.0, abs=1e-12)

    def test_analytic_gradient_matches_central_differences(self):
        asm = _mixed('grad')
        free, fixed, all_T = _view(asm)
        x = np.concatenate([_pack_pose(i) for i in free])
        x = x + np.array([0.002, -0.001, 0.004, 0.05, -0.03, 0.02,
                          -0.003, 0.004, -0.002, 0.02, 0.04, -0.01])
        pack = pack_assembly(free, fixed, asm.mates, pad=True)
        _energy, analytic = numpy_value_and_grad(x, pack)
        eps = 1e-7
        fd = np.empty_like(x)
        for i in range(x.size):
            xp, xm = x.copy(), x.copy()
            xp[i] += eps
            xm[i] -= eps
            rp = _compute_residuals(xp, free, all_T, asm.mates)
            rm = _compute_residuals(xm, free, all_T, asm.mates)
            fd[i] = (np.dot(rp, rp) - np.dot(rm, rm)) / (2.0 * eps)
        # MIDPLANE stop_gradient: analytic dE/dR omits the midplane
        # contribution, so rotation columns need not match FD of the
        # forward residual. Translation (and every other mate) must.
        trans = np.zeros(x.size, dtype=bool)
        trans[0::6] = trans[1::6] = trans[2::6] = True
        np.testing.assert_allclose(analytic[trans], fd[trans], atol=1e-6)

    def test_analytic_gradient_rotation_columns_match_without_midplane(self):
        # KR-B N2: a tighter pin would zero only the midplane contribution.
        asm = _mixed('grad_nomid')
        dropped = [m for m in asm._mates if m.kind is MateType.MIDPLANE]
        asm._mates = [m for m in asm._mates if m.kind is not MateType.MIDPLANE]
        assert len(dropped) == 1
        assert [m.kind.name for m in asm._mates] == [
            'FIXED', 'COINCIDENT', 'OFFSET', 'ALIGNED', 'CONCENTRIC',
            'ANGLE', 'PARALLEL', 'PERPENDICULAR', 'TANGENT', 'HINGE',
        ]
        free, fixed, all_T = _view(asm)
        x = np.concatenate([_pack_pose(i) for i in free])
        x = x + np.array([0.002, -0.001, 0.004, 0.05, -0.03, 0.02,
                          -0.003, 0.004, -0.002, 0.02, 0.04, -0.01])
        pack = pack_assembly(free, fixed, asm.mates, pad=True)
        _energy, analytic = numpy_value_and_grad(x, pack)
        eps = 1e-7
        fd = np.empty_like(x)
        for i in range(x.size):
            xp, xm = x.copy(), x.copy()
            xp[i] += eps
            xm[i] -= eps
            rp = _compute_residuals(xp, free, all_T, asm.mates)
            rm = _compute_residuals(xm, free, all_T, asm.mates)
            fd[i] = (np.dot(rp, rp) - np.dot(rm, rm)) / (2.0 * eps)
        np.testing.assert_allclose(analytic, fd, atol=1e-6)

    def test_midplane_rotation_gradient_is_zero_with_minus_without_midplane(self):
        # KR-B N1: It does not pin that midplane analytic dE/dR stays 0;
        # subtracting only the midplane contribution on a with-MIDPLANE
        # compare would. Not a blocker.
        asm_with = _mixed('grad_with')
        asm_without = _mixed('grad_without')
        dropped = [m for m in asm_without._mates if m.kind is MateType.MIDPLANE]
        asm_without._mates = [
            m for m in asm_without._mates if m.kind is not MateType.MIDPLANE
        ]
        assert len(dropped) == 1
        free_with, fixed_with, all_T_with = _view(asm_with)
        free_without, fixed_without, all_T_without = _view(asm_without)
        x_with = np.concatenate([_pack_pose(i) for i in free_with])
        x_without = np.concatenate([_pack_pose(i) for i in free_without])
        np.testing.assert_array_equal(x_with, x_without)
        x = x_with + np.array([0.002, -0.001, 0.004, 0.05, -0.03, 0.02,
                               -0.003, 0.004, -0.002, 0.02, 0.04, -0.01])
        pack_with = pack_assembly(free_with, fixed_with, asm_with.mates, pad=True)
        pack_without = pack_assembly(
            free_without, fixed_without, asm_without.mates, pad=True)
        _e_with, analytic_with = numpy_value_and_grad(x, pack_with)
        _e_without, analytic_without = numpy_value_and_grad(x, pack_without)
        eps = 1e-7
        fd_with = np.empty_like(x)
        fd_without = np.empty_like(x)
        for i in range(x.size):
            xp, xm = x.copy(), x.copy()
            xp[i] += eps
            xm[i] -= eps
            rp = _compute_residuals(xp, free_with, all_T_with, asm_with.mates)
            rm = _compute_residuals(xm, free_with, all_T_with, asm_with.mates)
            fd_with[i] = (np.dot(rp, rp) - np.dot(rm, rm)) / (2.0 * eps)
            rp = _compute_residuals(
                xp, free_without, all_T_without, asm_without.mates)
            rm = _compute_residuals(
                xm, free_without, all_T_without, asm_without.mates)
            fd_without[i] = (np.dot(rp, rp) - np.dot(rm, rm)) / (2.0 * eps)
        d = analytic_with - analytic_without
        rot = np.array([3, 4, 5, 9, 10, 11])
        trans = np.array([0, 1, 2, 6, 7, 8])
        np.testing.assert_array_equal(d[rot], 0.0)
        assert np.abs((fd_with - fd_without)[rot]).max() > 1e-4
        np.testing.assert_allclose(
            d[trans], (fd_with - fd_without)[trans], atol=1e-6)

    def test_jax_energy_matches_numpy(self):
        _jax()
        asm = _mixed('jax-energy')
        free, fixed, _all = _view(asm)
        x = np.concatenate([_pack_pose(i) for i in free])
        pack = pack_assembly(free, fixed, asm.mates, pad=True)
        from kenforma.assembly.batched_mates import make_batched_objective
        numpy_e, numpy_g = numpy_value_and_grad(x, pack)
        jax_e, jax_g = make_batched_objective(pack)(x)
        # JAX follows the process dtype (float32 unless x64 is on).
        # Either way the values are the same residual, not a different one.
        assert jax_e == pytest.approx(numpy_e, rel=1e-5, abs=1e-5)
        np.testing.assert_allclose(jax_g, numpy_g, atol=1e-5)


# ── Solved poses ─────────────────────────────────────────────────────────────

def _well_posed(name: str) -> Assembly:
    """A flush stack the solver can actually finish."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    base = _instance('base')
    asm._instances.append(base)
    asm.mate_fixed(base, name='anchor')
    prev = base
    for i, dz in enumerate((0.04, 0.07)):
        part = _instance(f'p{i}')
        asm._instances.append(part)
        T = np.eye(4)
        T[:3, 3] = [0.01 * (i + 1), -0.008, dz]
        part.transform = T
        asm.mate_coincident(
            prev.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            part.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name=f'flush_{i}')
        asm.mate_aligned(prev.axis('X'), part.axis('X'), name=f'x_{i}')
        asm.mate_aligned(prev.axis('Y'), part.axis('Y'), name=f'y_{i}')
        prev = part
    return asm


def _poses(asm: Assembly) -> np.ndarray:
    return np.stack([inst.transform.copy() for inst in asm.instances])


def _solve_from(asm: Assembly, start: list[np.ndarray], **kwargs):
    _restore(asm, start)
    result = solve_assembly(asm, **kwargs)
    return result, _poses(asm)


class TestPosesMatchTheUnrolledGraph:

    def test_in_memory_assembly(self):
        _jax()
        asm = _well_posed('parity-mem')
        start = _snapshot(asm)
        unrolled, pu = _solve_from(asm, start, graph='unrolled')
        batched, pb = _solve_from(asm, start, graph='batched')
        _assert_same_report(unrolled, batched)
        np.testing.assert_allclose(pb, pu, atol=POSE_ATOL)

    def test_numpy_backend_lands_with_the_jax_graph(self):
        _jax()
        asm = _well_posed('parity-numpy')
        start = _snapshot(asm)
        batched, pb = _solve_from(asm, start, graph='batched')
        numeric, pn = _solve_from(asm, start, backend='numpy')
        assert numeric.gradient_backend == 'numpy-analytic'
        assert numeric.converged == batched.converged
        assert numeric.n_free_instances == batched.n_free_instances
        assert numeric.n_constraints == batched.n_constraints
        np.testing.assert_allclose(pn, pb, atol=POSE_ATOL)

    @pytest.mark.parametrize('stem', EXAMPLE_ASSEMBLIES)
    def test_example_assembly(self, stem):
        _jax()
        from kenforma.runner import KenformaRunner
        loaded = KenformaRunner(solve_assembly=False).run(str(EXAMPLES / stem))
        assert loaded.errors == [], loaded.errors
        asm = loaded.assembly
        # Free instances only, and not a rigid shift: a +1 mm on every
        # instance including the grounds is still a solution, so the
        # solver takes 0 iterations and a wrong gradient would pass.
        start = _perturb_free(asm, _snapshot(asm), seed=7)
        unrolled, pu = _solve_from(asm, start, graph='unrolled')
        batched, pb = _solve_from(asm, start, graph='batched')
        numeric, pn = _solve_from(asm, start, backend='numpy')
        _assert_same_report(unrolled, batched)
        np.testing.assert_allclose(pb, pu, atol=POSE_ATOL)
        np.testing.assert_allclose(pn, pb, atol=POSE_ATOL)
        assert numeric.converged == batched.converged
        assert numeric.n_free_instances == batched.n_free_instances
        assert numeric.n_constraints == batched.n_constraints
        # A declared mate is what makes the start non-rigid. An example
        # with nothing to solve (transparency_demo) returns before any
        # backend runs, so every graph reports 0 iterations and the
        # dataclass default. The other five take steps.
        if unrolled.n_constraints:
            assert unrolled.n_iter > 0
            assert batched.n_iter > 0
            assert numeric.n_iter > 0
            assert numeric.gradient_backend == 'numpy-analytic'
        else:
            assert unrolled.n_iter == batched.n_iter == numeric.n_iter == 0


def _assert_same_report(unrolled, batched):
    """DOF, redundancy inputs, and failure reporting. Not the iteration
    count: the two graphs can spend a step differently while the pose
    and the convergence flag stay put."""
    assert batched.converged == unrolled.converged
    assert batched.n_free_instances == unrolled.n_free_instances
    assert batched.n_constraints == unrolled.n_constraints
    assert batched.warm_start == unrolled.warm_start
    assert batched.cancelled == unrolled.cancelled
    assert batched.gradient_backend == unrolled.gradient_backend
    # The early returns (nothing free, nothing to constrain) never build
    # a gradient, so the field stays the dataclass default. A solve that
    # actually minimises reports jax for both graphs.
    if unrolled.n_free_instances and unrolled.n_constraints:
        assert unrolled.gradient_backend == 'jax'
    assert batched.message == unrolled.message
    assert batched.residual == pytest.approx(unrolled.residual, abs=1e-7)
    assert set(batched.residuals) == set(unrolled.residuals)
    for name, value in unrolled.residuals.items():
        assert batched.residuals[name] == pytest.approx(value, abs=1e-5)


class TestWarmStartAndGroundingUnchanged:
    """The batching sits under the start sequence. These are the two
    behaviours that sequence owns."""

    def test_second_solve_is_a_warm_start(self):
        asm = _well_posed('warm')
        _reset(asm)
        first = solve_assembly(asm)
        second = solve_assembly(asm)
        assert first.converged and second.converged
        assert first.warm_start is False
        assert second.warm_start is True
        assert second.n_free_instances == first.n_free_instances

    def test_inferred_ground_is_remembered(self):
        """No FIXED mate: the ground is chosen once, from the poses the
        solver sees first, and the second solve keeps that choice."""
        asm = Assembly('inferred', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.extend((a, b))
        # a sits at identity, b does not. The inference grounds a.
        b.transform = np.eye(4)
        b.transform[2, 3] = 0.02
        asm.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='x')
        _reset(asm)
        first = solve_assembly(asm)
        # Moving b must not make the next solve re-pick the ground.
        b.transform = b.transform.copy()
        b.transform[0, 3] += 0.001
        second = solve_assembly(asm)
        assert first.n_free_instances == 1
        assert second.n_free_instances == 1
        assert second.warm_start is True


# ── Retrace guard ────────────────────────────────────────────────────────────

class TestOneCompilePerBucket:

    def test_same_bucket_and_a_value_edit_do_not_recompile(self):
        jax = _jax()
        fn = compiled_value_and_grad()
        fn.clear_cache()
        jax.clear_caches()
        # clear_caches drops the specialization; the function object remains.
        fn.clear_cache()

        solve_assembly(_offset_stack('bucket-a', n=1, gap=0.002))
        after_first = fn._cache_size()
        assert after_first == 1

        # Different assembly, different gap, still inside the minimum
        # bucket (1 and 3 offset mates, 1 and 3 free instances).
        solve_assembly(_offset_stack('bucket-b', n=3, gap=0.006))
        assert fn._cache_size() == after_first

        # Editing the value on the first assembly is data, not a shape.
        edited = _offset_stack('bucket-a', n=1, gap=0.002)
        for mate in edited.mates:
            if mate.kind.name == 'OFFSET':
                mate.offset_si = 0.011
        solve_assembly(edited)
        assert fn._cache_size() == after_first

    def test_crossing_a_bucket_boundary_does_compile(self):
        """Guards the assertion above. A counter that never moves would
        let the previous test pass while compiling nothing, or while
        compiling every time and forgetting to record it. Nine mates
        is the first count past the minimum bucket of 8."""
        _jax()
        fn = compiled_value_and_grad()
        fn.clear_cache()
        solve_assembly(_offset_stack('boundary-small', n=1, gap=0.002))
        before = fn._cache_size()
        solve_assembly(_offset_stack('boundary-nine', n=9, gap=0.002))
        assert fn._cache_size() == before + 1

    def test_grounding_the_first_instance_compiles(self):
        """``fixed_R`` is its own bucket. No grounded instance is shape
        0; the first one rounds up to the minimum bucket of 8. Free
        count and mate counts stay inside the bucket they already
        occupy, so the new specialization is the fixed-instance one."""
        _jax()
        fn = compiled_value_and_grad()
        fn.clear_cache()
        solve_assembly(_ungrounded_pair('no-ground'))
        before = fn._cache_size()
        assert before == 1
        solve_assembly(_offset_stack('one-ground', n=1, gap=0.002))
        assert fn._cache_size() == before + 1


def _fixed_names(asm: Assembly) -> set[str]:
    """The ground ``solve_assembly`` would pick on a first call.

    Explicit FIXED mates, otherwise every instance still at identity
    when something else is not. Matches the solver so the perturbation
    does not move the instance the solver will hold still.
    """
    from kenforma.assembly import MateType
    fixed: set[str] = set()
    for mc in asm.mates:
        if mc.kind == MateType.FIXED and mc.entity_a is not None:
            fixed.add(mc.entity_a.instance.name)
    if fixed:
        return fixed
    identity = [i for i in asm.instances if np.allclose(i.transform, np.eye(4))]
    non_id = [i for i in asm.instances
              if not np.allclose(i.transform, np.eye(4))]
    if identity and non_id:
        return {i.name for i in identity}
    return set()


def _perturb_free(asm: Assembly, start: list[np.ndarray], seed: int):
    """``T @ _unpack_pose(N(0, 1 mm)³ ⊕ N(0, 0.01 rad)³)`` on free instances.

    Seeded. Grounds are copied unchanged. A rigid translation of the
    whole assembly is not this: that leaves every mate satisfied.
    """
    rng = np.random.default_rng(seed)
    fixed = _fixed_names(asm)
    out = []
    for inst, T in zip(asm.instances, start):
        pose = T.copy()
        if inst.name not in fixed:
            delta = np.concatenate([
                rng.normal(0.0, 0.001, size=3),
                rng.normal(0.0, 0.01, size=3),
            ])
            pose = pose @ _unpack_pose(delta)
        out.append(pose)
    return out


def _ungrounded_pair(name: str) -> Assembly:
    """Two free instances, one offset. Nothing is at identity, so the
    solver grounds nobody and the fixed-instance bucket stays 0."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    a.transform = np.eye(4)
    a.transform[0, 3] = 0.01
    b.transform = np.eye(4)
    b.transform[0, 3] = 0.02
    b.transform[2, 3] = 0.03
    asm.mate_distance(
        a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
        distance=0.002 * meter, name='gap')
    return asm


def _offset_stack(name: str, n: int, gap: float) -> Assembly:
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    base = _instance('base')
    asm._instances.append(base)
    asm.mate_fixed(base, name='anchor')
    prev = base
    for i in range(n):
        part = _instance(f'p{i}')
        asm._instances.append(part)
        T = np.eye(4)
        T[2, 3] = (i + 1) * (0.01 + gap)
        part.transform = T
        asm.mate_distance(
            prev.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            part.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            distance=gap * meter, name=f'gap_{i}')
        prev = part
    return asm


def _xla_compiles_during(fn):
    """Names of the XLA executables compiled while ``fn`` runs.

    ``backend_compile_and_load`` is what cProfile counts. One call is
    one executable. The name is the MLIR module's ``sym_name``.
    """
    from jax._src import compiler as jax_compiler
    names = []
    original = jax_compiler.backend_compile_and_load

    def wrapped(backend, module, executable_devices, options, host_callbacks):
        raw = str(module.operation.attributes['sym_name']).strip('"')
        names.append(raw)
        return original(
            backend, module, executable_devices, options, host_callbacks)

    jax_compiler.backend_compile_and_load = wrapped
    try:
        fn()
    finally:
        jax_compiler.backend_compile_and_load = original
    return names


class TestTheSecondCompileIsThePoseCast:
    """Opening an assembly that does not call ``solve()`` itself still
    compiled twice on the unrolled graph. The runner calls
    ``solve_assembly`` once. Inside that call the warmup is
    ``jit(value_and_grad(energy_jax))(jnp.array(pose))``.

    ``jnp.array`` of the float64 NumPy pose is its own executable even
    after ``solve_assembly`` turns ``jax_enable_x64`` on:
    ``jit_convert_element_type`` on JAX 0.10, ``jit_stage`` on JAX
    0.11. An identity on the pose vector.
    The other executable is the unrolled mate energy. Not a second
    entry point, not the grounding retry, not a DOF pass.

    A persistent-cache hit is not a backend compile, so these two
    tests force ``KENFORMA_JAX_CACHE=0`` themselves. The suite-wide
    setting in ``tests/conftest.py`` is the same opt-out; this one
    stays if that line is removed.
    """

    def _fresh(self):
        jax = _jax()
        fn = compiled_value_and_grad()
        fn.clear_cache()
        jax.clear_caches()
        fn.clear_cache()

    def test_unrolled_warmup_compiles_the_cast_and_the_energy(self, monkeypatch):
        monkeypatch.setenv('KENFORMA_JAX_CACHE', '0')
        self._fresh()
        names = _xla_compiles_during(
            lambda: solve_assembly(
                _offset_stack('cast', n=1, gap=0.002),
                graph='unrolled', max_iter=1))
        cast = [n for n in names if n in (
            'jit_convert_element_type', 'jit_stage')]
        energy = [n for n in names if 'energy_jax' in n]
        assert cast == [cast[0]] and len(cast) == 1
        assert energy == ['jit_energy_jax']
        assert names == cast + energy or names == energy + cast

    def test_batched_compiles_the_energy_once_and_shares_it(self, monkeypatch):
        monkeypatch.setenv('KENFORMA_JAX_CACHE', '0')
        self._fresh()
        first = _xla_compiles_during(
            lambda: solve_assembly(
                _offset_stack('once', n=1, gap=0.002), max_iter=1))
        assert first == ['jit_assembly_energy']

        # Different assembly, different gap, same bucket. And an edit
        # of the distance. Neither is a new executable, including the
        # pose-cast one the unrolled warmup compiled above.
        def again():
            solve_assembly(_offset_stack('twice', n=3, gap=0.006), max_iter=1)
            edited = _offset_stack('once', n=1, gap=0.002)
            for mate in edited.mates:
                if mate.kind.name == 'OFFSET':
                    mate.offset_si = 0.011
            solve_assembly(edited, max_iter=1)

        assert _xla_compiles_during(again) == []


class TestFloat64InAFreshProcess:
    """Headless solves used to inherit ``jax_enable_x64`` from whatever
    ran earlier. The GUI and a sketch solve turn it on; a test process
    does not. Float32 leaves a 30-part chain at 5 m about 8 µm off and
    still reports converged. This process starts with the flag off.
    """

    def test_thirty_part_chain_at_five_metres(self):
        # The child process is this interpreter. Without this guard a
        # machine that has no jax fails the return-code assertion on
        # "No module named 'jax'" instead of skipping.
        pytest.importorskip('jax')
        import json
        import os
        import subprocess
        import sys
        import textwrap
        code = textwrap.dedent("""
        import json
        from pathlib import Path
        import numpy as np
        import jax
        before = bool(jax.config.jax_enable_x64)
        from kenforma.assembly import Assembly, PartInstance
        from kenforma.assembly.solver import (
            solve_assembly, _unpack_pose, _GLOBAL_CACHE,
        )
        from kenforma.units import UnitSystem, meter
        units = UnitSystem('inch', 'degree')
        gap = 5e-6
        n = 30
        origin = 5.0
        asm = Assembly('chain5m', units, base_path=Path('/tmp'))
        base = PartInstance(
            name='base', source_path=Path('base.kenforma'),
            part=None, units=units)
        asm._instances.append(base)
        # mate_fixed() writes the identity transform. Put the base back
        # at 5 m afterwards: the FIXED mate holds whatever pose the
        # instance has when the solve starts, and that pose is the one
        # whose float32 spacing is ~0.6 µm.
        asm.mate_fixed(base, name='anchor')
        base.transform = np.eye(4)
        base.transform[0, 3] = origin
        rng = np.random.default_rng(7)
        prev = base
        for i in range(n):
            part = PartInstance(
                name=f'p{i}', source_path=Path(f'p{i}.kenforma'),
                part=None, units=units)
            T = np.eye(4)
            T[0, 3] = origin
            T[2, 3] = (i + 1) * gap
            delta = np.concatenate([
                rng.uniform(0.001, 0.003, size=3) * np.array([1.0, -1.0, 1.0]),
                rng.normal(0.0, 0.01, size=3),
            ])
            part.transform = T @ _unpack_pose(delta)
            asm._instances.append(part)
            asm.mate_distance(
                prev.face('+Z'), part.face('-Z'),
                distance=gap * meter, name=f'gap_{i}')
            asm.mate_concentric(
                prev.axis('Z'), part.axis('Z'), name=f'axis_{i}')
            asm.mate_aligned(
                prev.axis('X'), part.axis('X'), name=f'spin_{i}')
            prev = part
        start = [inst.transform.copy() for inst in asm.instances]
        batched = solve_assembly(asm)
        batched_T = np.stack([inst.transform.copy() for inst in asm.instances])
        for inst, T0 in zip(asm.instances, start):
            inst.transform = T0.copy()
        _GLOBAL_CACHE.clear(asm)
        if hasattr(asm, '_inferred_fixed_names'):
            del asm._inferred_fixed_names
        numeric = solve_assembly(asm, backend='numpy')
        numeric_T = np.stack([inst.transform.copy() for inst in asm.instances])
        exact = np.zeros_like(batched_T)
        for k in range(n + 1):
            exact[k] = np.eye(4)
            exact[k, 0, 3] = origin
            exact[k, 2, 3] = k * gap
        print('RESULT ' + json.dumps({
            'x64_before': before,
            'x64_after': bool(jax.config.jax_enable_x64),
            'batched_iters': int(batched.n_iter),
            'numpy_iters': int(numeric.n_iter),
            'batched_converged': bool(batched.converged),
            'numpy_converged': bool(numeric.converged),
            'pose_gap': float(np.max(np.abs(batched_T - numeric_T))),
            'exact_gap': float(np.max(np.abs(batched_T - exact))),
        }))
        """)
        env = os.environ.copy()
        env['JAX_PLATFORMS'] = 'cpu'
        env.pop('JAX_ENABLE_X64', None)
        root = str(Path(__file__).resolve().parents[1])
        env['PYTHONPATH'] = root + os.pathsep + env.get('PYTHONPATH', '')
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True, text=True, timeout=180, env=env,
        )
        assert proc.returncode == 0, proc.stderr[-3000:] + proc.stdout[-1000:]
        line = [ln for ln in proc.stdout.splitlines() if ln.startswith('RESULT ')]
        assert line, proc.stdout[-1000:] + proc.stderr[-1000:]
        row = json.loads(line[-1][len('RESULT '):])
        assert row['x64_before'] is False
        assert row['x64_after'] is True
        assert row['batched_iters'] > 0
        assert row['numpy_iters'] > 0
        assert row['batched_converged'] and row['numpy_converged']
        # Float32 on this chain is about 8 µm. 1e-6 m is the bound the
        # review asked for; the float64 solve is well under it.
        assert row['pose_gap'] < 1e-6
        assert row['exact_gap'] < 1e-6


class TestGraphSwitch:
    def test_unknown_graph_is_rejected(self):
        asm = _well_posed('bad-graph')
        with pytest.raises(ValueError, match='Unknown assembly solver graph'):
            solve_assembly(asm, graph='cuda')
