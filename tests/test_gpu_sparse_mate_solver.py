"""
tests/test_gpu_sparse_mate_solver.py
====================================
Tests for kenforma/gpu/sparse_mate_solver.py — the sparse-Jacobian
backend behind ``solve_assembly(..., backend='sparse')``.

The backend's whole claim is that it computes the same thing as the dense
path, faster. So the tests are mostly agreement tests:

  - the residual vector matches ``_compute_residuals`` element for element,
    for every mate kind and for mates the dense path silently skips;
  - the analytic Jacobian matches a central-difference Jacobian of the
    backend's own residuals, again per mate kind;
  - dense and sparse land on the same transforms for every shipped example
    assembly, to the solver's tolerance;
  - the dispatch in ``solve_assembly`` is the only thing that changes, and
    an unknown backend name is rejected rather than silently ignored.

Plus the sparsity claim itself (a Jacobian row touches at most two
instances), the OSQP path when the optional package is present, and the
error message when it is not.

Nothing here needs CUDA. The module lives under ``kenforma/gpu/`` because
the mate solver is the GPU seat's charter, but sparse factorisation of the
normal equations is CPU work — see the module docstring — so these tests
carry no ``gpu`` marker and run on the cloud tier.

Run with:
    pytest tests/test_gpu_sparse_mate_solver.py -v
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import scipy.sparse as sp

from kenforma.assembly import (
    Assembly, PartInstance, MateConstraint, MateType,
)
from kenforma.assembly.solver import (
    solve_assembly, _compute_residuals, _pack_pose, _GLOBAL_CACHE,
)
from kenforma.gpu.sparse_mate_solver import (
    SparseMateProblem, minimize_sparse, sparsity_report,
    OSQP_AVAILABLE, _OSQP_MISSING_MSG, _osqp_step,
)
from kenforma.units import UnitSystem, degree, meter


_UNITS = UnitSystem('inch', 'degree')

EXAMPLES = Path(__file__).parent.parent / 'examples'

# Every shipped .kenforma that builds an Assembly, with how far apart the two
# backends may leave that model, in metres. This is the "on every shipped
# example assembly" clause of the backend's contract; if a new assembly
# example lands, add it here.
#
# The tolerances are not one number because the models are not one kind of
# problem, and a single loose bound would hide a regression in the three that
# agree exactly:
#
#   1e-9   angle_bracket, transparency_demo — placed already satisfied, so
#          both backends exit at iteration zero having moved nothing. These
#          agree bit-for-bit and the bound is a formality.
#
#   1e-7   bolt_stack — **not** in that group, though it was until
#          2026-09-08. It is a real solve for `plate_top`, and the two
#          backends stop at different points of it: `solve_assembly`'s own
#          convergence tolerance is `tol=1e-8`, the dense backend stops as
#          soon as the RMS residual is under that (measured 4.205e-09,
#          sometimes at iteration zero), and the sparse backend carries on
#          to 1.2e-15. `plate_top` is then 5.000e-09 apart between them.
#          Asserting pose agreement to 1e-9 is asserting it an order of
#          magnitude tighter than the tolerance either backend is solving
#          to, and the result is bimodal rather than marginal: over eight
#          runs here the gap was either exactly 0 or exactly 5.0e-09,
#          depending on whether the dense residual landed above or below
#          1e-8. That is why it passed in one environment and failed in
#          another.
#
#          It read as a formality until then because `plate_top` was
#          silently being *frozen*: `solve_assembly` re-derived the ground
#          from the poses it had itself written, and a solved `plate_top`
#          sits inside `np.allclose`'s 1e-8 of identity, so the second
#          solve promoted it to ground. Both backends then reported the
#          same pose for it because neither was solving for it. #261
#          stopped that re-derivation — correctly — and the vacuous
#          comparison became a real one. See
#          tests/test_assembly_grounding_is_stable.py::
#          TestTheGroundedSetSurvivesSolving::
#          test_a_near_identity_pose_does_not_become_ground.
#
#          1e-7 is one decade above `solve_assembly`'s own `tol` and 20x
#          the measured gap, and still three decades tighter than
#          rocker_arm.
#
#   1e-6   engine_mount — one real solve. Measured 0 with a JAX gradient,
#          8.8e-09 with scipy finite differences.
#
#   1e-4   rocker_arm — under-constrained. It has a direction in which the
#          pose moves ~50 µm while the residual moves ~6e-9, so the two
#          backends stop at different points of the *same* solution set and
#          how far apart depends on which gradient the dense path had:
#          2.2e-06 with JAX, 4.7e-05 with finite differences. The pose is not
#          the contract here — the residual is, and
#          test_sparse_residual_is_no_worse_than_dense is the strict half.
EXAMPLE_ASSEMBLIES = {
    'angle_bracket.kenforma':     1e-9,
    'bolt_stack.kenforma':        1e-7,
    'engine_mount.kenforma':      1e-6,
    'rocker_arm.kenforma':        1e-4,
    'transparency_demo.kenforma': 1e-9,
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _instance(name: str) -> PartInstance:
    """A bare PartInstance — mate residuals never touch the Part itself."""
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _pose(inst: PartInstance, t, rpy) -> None:
    """Set a transform from a translation and an XYZ Euler triple (radians)."""
    from scipy.spatial.transform import Rotation
    T = np.eye(4)
    T[:3, :3] = Rotation.from_euler('XYZ', rpy).as_matrix()
    T[:3,  3] = t
    inst.transform = T


def _split(asm: Assembly):
    """(free instances, all transforms) the way solve_assembly computes them."""
    fixed = {m.entity_a.instance.name for m in asm.mates
             if m.kind == MateType.FIXED and m.entity_a is not None}
    free  = [i for i in asm.instances if i.name not in fixed]
    allT  = {i.name: i.transform.copy() for i in asm.instances}
    return free, allT


def _problem(asm: Assembly):
    free, allT = _split(asm)
    return SparseMateProblem(free, allT, asm.mates), free, allT


def _x0(free) -> np.ndarray:
    return np.concatenate([_pack_pose(i) for i in free])


def _core_mixed_assembly(name: str, *, with_new_kinds: bool) -> Assembly:
    """
    One assembly carrying the original five residual kinds, in poses
    general enough that no derivative term is accidentally zero.

    ``with_new_kinds`` adds HINGE / MIDPLANE / TANGENT between the two
    *free* bodies so their A-side columns are in the Jacobian. Those
    four extra rows overconstrain the 12-DOF pair, so solve-oriented
    tests use ``_solvable_mixed_assembly`` (the original square system).
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a, b, c = _instance('a'), _instance('b'), _instance('c')
    for inst in (a, b, c):
        asm._instances.append(inst)

    asm.mate_fixed(a, name='anchor')
    _pose(a, [0.011, -0.023, 0.007], [0.31, -0.22, 0.44])
    _pose(b, [-0.041, 0.013, 0.052], [-0.17, 0.63, -0.28])
    _pose(c, [0.033, 0.027, -0.019], [0.52, 0.14, 0.71])

    asm.mate_coincident(a.face('+Z', point=np.array([0.010, 0.020, 0.005])),
                        b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
                        name='flush')
    asm.mate_distance(b.face('+Z', point=np.array([0.0, 0.0, 0.030])),
                      c.face('-Z'), distance=0.004 * meter, name='gap')
    asm.mate_aligned(a.axis('X'), c.axis('Y'), name='square')
    asm.mate_concentric(b.axis('Z', point=np.array([0.020, 0.010, 0.0])),
                        c.axis('Z', point=np.array([-0.020, 0.0, 0.010])),
                        name='bolt')
    asm.mate_angle(a.face('+Y'), b.face('+X'), angle=37 * degree, name='lean')
    if with_new_kinds:
        # +X/−X is active at this pose; +Z/−Z is already inside.
        asm.mate_hinge(
            b.face('+X', point=np.array([0.005, 0.0, 0.0])),
            c.face('-X', point=np.array([-0.005, 0.0, 0.0])),
            name='nest',
        )
        asm.mate_midplane(b.face('+Y'), c.face('+Y'), name='center')
        asm.mate_tangent(
            b.face('+Z'), c.axis('Y'), 0.008 * meter, name='rest')
    return asm


def _mixed_assembly(name: str = 'mixed') -> Assembly:
    """Every sparse kind, including HINGE / MIDPLANE / TANGENT on b/c."""
    return _core_mixed_assembly(name, with_new_kinds=True)


def _solvable_mixed_assembly(name: str = 'mixed') -> Assembly:
    """The original square five-kind system; used by solve-oriented tests."""
    return _core_mixed_assembly(name, with_new_kinds=False)


# ── Residual parity with the dense path ──────────────────────────────────────

class TestResidualParity:
    """The sparse problem must produce the dense path's residual vector —
    same length, same order, same values. Everything else the backend does
    is downstream of that."""

    def test_every_mate_kind_agrees(self):
        asm = _mixed_assembly()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == len(ref)
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)
        kinds = {m.kind.name for m in asm.mates}
        assert {'HINGE', 'MIDPLANE', 'TANGENT'}.issubset(kinds)
        # HINGE between free b/c is active at the authored pose so
        # its row and J block are not the inactive zero.
        nest = next(m for m in asm.mates if m.kind.name == 'HINGE')
        # Declaration order: coincident(4), offset(1), aligned(3),
        # concentric(6), angle(1), hinge(1), midplane(1), tangent(2).
        hinge_row = 4 + 1 + 3 + 6 + 1
        assert nest.name == 'nest'
        assert ref[hinge_row] > 0.0

    def test_mixed_new_kinds_sit_between_free_bodies(self):
        """A-side columns of HINGE / MIDPLANE / TANGENT are present:
        those mates join b and c, both free."""
        asm = _mixed_assembly()
        free, _ = _split(asm)
        free_names = {i.name for i in free}
        assert free_names == {'b', 'c'}
        for name in ('nest', 'center', 'rest'):
            mc = next(m for m in asm.mates if m.name == name)
            assert mc.entity_a.instance.name in free_names
            assert mc.entity_b.instance.name in free_names

    def test_agrees_away_from_the_starting_point(self):
        """Parity has to hold at every x the optimiser might visit, not just
        at the pose the instances happen to be in."""
        asm = _mixed_assembly()
        prob, free, allT = _problem(asm)
        rng = np.random.default_rng(20260906)
        for _ in range(8):
            x = _x0(free) + rng.uniform(-0.5, 0.5, size=prob.n_vars)
            np.testing.assert_allclose(prob.residuals(x),
                                       _compute_residuals(x, free, allT,
                                                          asm.mates),
                                       atol=1e-14)

    def test_fixed_mates_contribute_no_rows(self):
        asm = _mixed_assembly()
        prob, _, _ = _problem(asm)
        # 4 coincident (1 gap + 3 normal) + 1 distance + 3 aligned + 6 concentric + 1 angle
        # + 1 hinge + 1 midplane + 2 tangent.
        assert prob.n_residuals == 19

    def test_mismatched_entity_types_are_skipped_like_the_dense_path(self):
        """A COINCIDENT declared over two axes is nonsense; the dense path
        drops it silently rather than raising, and so must this one — or the
        two would disagree on n_constraints for a malformed assembly."""
        asm = Assembly('bad', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        asm._mates.append(MateConstraint(kind=MateType.COINCIDENT,
                                         entity_a=a.axis('Z'),
                                         entity_b=b.axis('Z'),
                                         name='nonsense'))
        prob, free, allT = _problem(asm)
        assert prob.n_residuals == 0
        assert len(_compute_residuals(_x0(free), free, allT, asm.mates)) == 0

    def test_mate_with_a_missing_entity_is_skipped(self):
        asm = Assembly('halfmate', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        asm._mates.append(MateConstraint(kind=MateType.COINCIDENT,
                                         entity_a=a.face('+Z'),
                                         entity_b=None, name='dangling'))
        prob, _, _ = _problem(asm)
        assert prob.n_residuals == 0


class TestParallelFaceParity:
    """PARALLEL was a sparse raise; it now shares the aligned residual
    (cross of face normals). Pin that against the dense path on a
    dedicated pair so a PARALLEL regression is not hidden inside the
    mixed bag."""

    def _off_parallel(self):
        asm = Assembly('parallel_parity', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.0, 0.0, 0.040], [0.35, -0.20, 0.15])
        asm.mate_parallel(a.face('+Z'), b.face('+Z'), name='flat')
        return asm

    def test_residual_vector_matches_the_dense_path(self):
        asm = self._off_parallel()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 3
        assert len(ref) == 3
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)

    def test_jacobian_matches_finite_differences(self):
        asm = self._off_parallel()
        prob, free, _ = _problem(asm)
        x = _x0(free)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _finite_difference_jacobian(prob, x),
            atol=1e-6,
        )


class TestPerpendicularFaceParity:
    """PERPENDICULAR shares the angle residual (signed ``dot(na, nb)``,
    target 0). Pin that against the dense path on a dedicated pair so
    a PERPENDICULAR regression is not hidden inside the mixed bag."""

    def _off_square(self):
        asm = Assembly('perpendicular_parity', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.0, 0.0, 0.040], [0.35, -0.20, 0.15])
        asm.mate_perpendicular(a.face('+Z'), b.face('+Z'), name='right')
        return asm

    def test_residual_vector_matches_the_dense_path(self):
        asm = self._off_square()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 1
        assert len(ref) == 1
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)

    def test_jacobian_matches_finite_differences(self):
        asm = self._off_square()
        prob, free, _ = _problem(asm)
        x = _x0(free)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _finite_difference_jacobian(prob, x),
            atol=1e-6,
        )


class TestHingeParity:
    """HINGE is max(0, sep − offset). Active rows match the plane
    residual; already-inside is a zero row. Pin both against dense."""

    def _active(self):
        asm = Assembly('hinge_parity', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        # b sits too far along +Z so sep > 0 and the hinge is active.
        _pose(b, [0.003, -0.002, 0.040], [0.12, -0.08, 0.05])
        asm.mate_hinge(
            a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name='nest',
        )
        return asm

    def test_residual_vector_matches_the_dense_path(self):
        asm = self._active()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 1
        assert len(ref) == 1
        assert ref[0] > 0.0
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)

    def test_jacobian_matches_finite_differences(self):
        asm = self._active()
        prob, free, _ = _problem(asm)
        x = _x0(free)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _finite_difference_jacobian(prob, x),
            atol=1e-6,
        )

    def _two_free_active(self):
        """HINGE between two ungrounded bodies, A-side columns present.

        Large +Z gap and small tilts so a ±0.4 pose walk stays on the
        active side (δ>0). KR-A #3254 N1: the dedicated Jacobian suite
        must not land on a zero row.
        """
        asm = Assembly('hinge_two_free', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        _pose(a, [0.011, -0.023, 0.0], [0.08, -0.06, 0.05])
        _pose(b, [-0.041, 0.013, 0.80], [-0.05, 0.07, -0.04])
        asm.mate_hinge(
            a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name='nest',
        )
        return asm

    def _zero_gap(self):
        """Flush nest: sep == offset == 0. Both bodies free."""
        asm = Assembly('hinge_kink', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        _pose(a, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
        # b's −Z point sits on a's +Z: pa_z = 0.005, pb_z = 0.010 − 0.005.
        _pose(b, [0.0, 0.0, 0.010], [0.0, 0.0, 0.0])
        asm.mate_hinge(
            a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name='flush_nest',
        )
        return asm

    def test_zero_gap_residual_and_jacobian_match_dense(self):
        """KR-A S1: at δ=0 the residual is 0 and the slope is 0.5,
        matching dense ``max(0, δ)`` / JAX ``(δ+|δ|)/2``. Not the
        zero row the old comment claimed."""
        asm = self._zero_gap()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 1
        assert len(ref) == 1
        np.testing.assert_allclose(ref, [0.0], atol=1e-15)
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)
        J = prob.jacobian(x).toarray()
        J_dense = _finite_difference_dense_jacobian(x, free, allT, asm.mates)
        np.testing.assert_allclose(J, J_dense, atol=1e-6)
        # Half-slope, not the inactive zero row: translation along +Z
        # on b (free slot 1, tz) is +0.5, on a (slot 0, tz) is −0.5.
        assert free[0].name == 'a' and free[1].name == 'b'
        assert abs(J[0, 2] + 0.5) < 1e-12
        assert abs(J[0, 8] - 0.5) < 1e-12
        assert not np.allclose(J, 0.0)

    @pytest.mark.parametrize('seed', [1, 2, 3, 4, 5, 6, 7, 8])
    def test_two_free_residual_matches_dense_at_random_poses(self, seed):
        asm = self._two_free_active()
        prob, free, allT = _problem(asm)
        assert len(free) == 2
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 1
        assert float(ref[0]) > 0.0
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-14)

    @pytest.mark.parametrize('seed', [1, 2, 3, 4])
    def test_two_free_jacobian_matches_fd_at_random_poses(self, seed):
        asm = self._two_free_active()
        prob, free, _ = _problem(asm)
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        assert float(prob.residuals(x)[0]) > 0.0
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _finite_difference_jacobian(prob, x),
            atol=1e-6,
        )

    def test_already_inside_is_a_zero_row(self):
        asm = Assembly('hinge_inactive', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.0, 0.0, -0.020], [0.0, 0.0, 0.0])
        asm.mate_hinge(
            a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
            b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
            name='nest',
        )
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)
        np.testing.assert_allclose(prob.residuals(x), [0.0], atol=1e-15)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            np.zeros((1, prob.n_vars)),
            atol=1e-15,
        )


class TestMidplaneParity:
    """MIDPLANE at current R with no rotation gradient (J_R = 0)."""

    def _off_center(self):
        asm = Assembly('midplane_parity', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.004, 0.018, 0.003], [0.10, -0.06, 0.08])
        asm.mate_midplane(a.face('+Y'), b.face('+Y'), name='center')
        return asm

    def test_residual_vector_matches_the_dense_path(self):
        asm = self._off_center()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 1
        assert len(ref) == 1
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)

    def test_jacobian_matches_finite_differences(self):
        asm = self._off_center()
        prob, free, _ = _problem(asm)
        x = _x0(free)
        self._assert_stop_gradient_jacobian(prob, x)

    @staticmethod
    def _assert_stop_gradient_jacobian(prob, x):
        """Translation columns match FD; rotation columns are 0."""
        J = prob.jacobian(x).toarray()
        J_fd = _finite_difference_jacobian(prob, x)
        n_free = prob.n_vars // 6
        for i in range(n_free):
            sl_t = slice(i * 6, i * 6 + 3)
            sl_r = slice(i * 6 + 3, i * 6 + 6)
            np.testing.assert_allclose(J[:, sl_t], J_fd[:, sl_t], atol=1e-6)
            np.testing.assert_allclose(J[:, sl_r], 0.0, atol=1e-15)

    def _two_free(self):
        asm = Assembly('midplane_two_free', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        _pose(a, [0.011, -0.023, 0.007], [0.31, -0.22, 0.44])
        _pose(b, [0.004, 0.018, 0.003], [0.10, -0.06, 0.08])
        asm.mate_midplane(a.face('+Y'), b.face('+Y'), name='center')
        return asm

    @pytest.mark.parametrize('seed', [1, 2, 3, 4, 5, 6, 7, 8])
    def test_two_free_residual_matches_dense_at_random_poses(self, seed):
        asm = self._two_free()
        prob, free, allT = _problem(asm)
        assert len(free) == 2
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        np.testing.assert_allclose(
            prob.residuals(x),
            _compute_residuals(x, free, allT, asm.mates),
            atol=1e-14,
        )

    @pytest.mark.parametrize('seed', [1, 2, 3, 4])
    def test_two_free_jacobian_matches_fd_at_random_poses(self, seed):
        asm = self._two_free()
        prob, free, _ = _problem(asm)
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        self._assert_stop_gradient_jacobian(prob, x)


class TestTangentParity:
    """TANGENT is two rows: axis ∥ plane, and axis radius off it."""

    def _off_rest(self):
        asm = Assembly('tangent_parity', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.005, 0.004, 0.050], [0.0, 0.40, 0.0])
        asm.mate_tangent(
            a.face('+Z'), b.axis('X'), 0.008 * meter, name='rest')
        return asm

    def test_residual_vector_matches_the_dense_path(self):
        asm = self._off_rest()
        prob, free, allT = _problem(asm)
        x = _x0(free)
        ref = _compute_residuals(x, free, allT, asm.mates)
        assert prob.n_residuals == 2
        assert len(ref) == 2
        np.testing.assert_allclose(prob.residuals(x), ref, atol=1e-15)

    def test_jacobian_matches_finite_differences(self):
        asm = self._off_rest()
        prob, free, _ = _problem(asm)
        x = _x0(free)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _finite_difference_jacobian(prob, x),
            atol=1e-6,
        )

    def _two_free(self):
        asm = Assembly('tangent_two_free', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        _pose(a, [0.011, -0.023, 0.007], [0.31, -0.22, 0.44])
        _pose(b, [0.005, 0.004, 0.050], [0.0, 0.40, 0.0])
        asm.mate_tangent(
            a.face('+Z'), b.axis('X'), 0.008 * meter, name='rest')
        return asm

    @pytest.mark.parametrize('seed', [1, 2, 3, 4, 5, 6, 7, 8])
    def test_two_free_residual_matches_dense_at_random_poses(self, seed):
        asm = self._two_free()
        prob, free, allT = _problem(asm)
        assert len(free) == 2
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        np.testing.assert_allclose(
            prob.residuals(x),
            _compute_residuals(x, free, allT, asm.mates),
            atol=1e-14,
        )

    @pytest.mark.parametrize('seed', [1, 2, 3, 4])
    def test_two_free_jacobian_matches_fd_at_random_poses(self, seed):
        asm = self._two_free()
        prob, free, _ = _problem(asm)
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _finite_difference_jacobian(prob, x),
            atol=1e-6,
        )


# ── Analytic Jacobian ────────────────────────────────────────────────────────

def _finite_difference_jacobian(prob, x, eps=1e-7):
    J = np.zeros((prob.n_residuals, prob.n_vars))
    for k in range(prob.n_vars):
        xp = x.copy(); xp[k] += eps
        xm = x.copy(); xm[k] -= eps
        J[:, k] = (prob.residuals(xp) - prob.residuals(xm)) / (2 * eps)
    return J


def _fd_with_midplane_stop_gradient(prob, x, eps=1e-7):
    """FD Jacobian with MIDPLANE rotation columns zeroed.

    MIDPLANE evaluates at current R but contributes no rotation
    gradient, so those slots of J are 0 while FD of the forward
    residual is not.
    """
    Jfd = _finite_difference_jacobian(prob, x, eps=eps)
    n_free = prob.n_vars // 6
    for g in prob._groups:
        if g.kind != 'midplane':
            continue
        for i in range(n_free):
            Jfd[np.ix_(g.row0, range(i * 6 + 3, i * 6 + 6))] = 0.0
    return Jfd


def _finite_difference_dense_jacobian(x, free, allT, mates, eps=1e-7):
    """Central FD of the dense residual — the Jacobian reference at
    the HINGE kink, where ``max(0, δ)`` has slope 0.5."""
    r0 = _compute_residuals(x, free, allT, mates)
    J = np.zeros((len(r0), x.size))
    for k in range(x.size):
        xp = x.copy(); xp[k] += eps
        xm = x.copy(); xm[k] -= eps
        J[:, k] = (_compute_residuals(xp, free, allT, mates)
                   - _compute_residuals(xm, free, allT, mates)) / (2 * eps)
    return J


class TestAnalyticJacobian:
    """The Jacobian is hand-derived, one closed form per mate kind. Central
    differences are the check that keeps it honest."""

    def test_matches_finite_differences_on_every_kind(self):
        asm = _mixed_assembly()
        prob, free, _ = _problem(asm)
        x = _x0(free)
        J   = prob.jacobian(x).toarray()
        Jfd = _fd_with_midplane_stop_gradient(prob, x)
        np.testing.assert_allclose(J, Jfd, atol=1e-6)

    @pytest.mark.parametrize('seed', [1, 2, 3, 4])
    def test_matches_finite_differences_at_random_poses(self, seed):
        asm = _mixed_assembly()
        prob, free, _ = _problem(asm)
        rng = np.random.default_rng(seed)
        x = _x0(free) + rng.uniform(-0.4, 0.4, size=prob.n_vars)
        np.testing.assert_allclose(
            prob.jacobian(x).toarray(),
            _fd_with_midplane_stop_gradient(prob, x),
            atol=1e-6,
        )

    def test_columns_of_fixed_instances_are_absent(self):
        """A fixed instance has no columns at all — it contributes no DOF,
        so its slots are dropped when the sparsity pattern is built."""
        asm = _mixed_assembly()
        prob, free, _ = _problem(asm)
        assert prob.n_vars == 6 * len(free)
        assert len(free) == 2          # 'a' is fixed by mate_fixed

    def test_row_touches_at_most_two_instances(self):
        """The sparsity claim the whole backend rests on."""
        asm = _mixed_assembly()
        prob, free, _ = _problem(asm)
        J = prob.jacobian(_x0(free)).tocsr()
        for row in range(J.shape[0]):
            cols = J.indices[J.indptr[row]:J.indptr[row + 1]]
            touched = {c // 6 for c in cols}
            assert len(touched) <= 2, (
                f"row {row} touches {len(touched)} instances")


class TestSparsityReport:

    def test_fill_fraction_falls_as_the_assembly_grows(self):
        """Two sizes of the same shape: the absolute non-zero count grows
        linearly, the fill fraction falls. That is the whole argument for
        a sparse Jacobian, stated as a test."""
        small = _chain_assembly(6)
        big   = _chain_assembly(60)
        rs = sparsity_report(*_report_args(small))
        rb = sparsity_report(*_report_args(big))
        assert rb['nnz'] > rs['nnz']
        assert rb['fill_fraction'] < rs['fill_fraction'] / 5


def _chain_assembly(n: int) -> Assembly:
    """A short bolted chain: instance 0 fixed, each later one mated to the
    one before it."""
    asm = Assembly(f'chain{n}', _UNITS, base_path=Path('/tmp'))
    insts = [_instance(f'p{i}') for i in range(n)]
    for inst in insts:
        asm._instances.append(inst)
    asm.mate_fixed(insts[0], name='anchor')
    for i in range(1, n):
        _pose(insts[i], [0.002 * i, 0.001 * i, 0.012 * i], [0.0, 0.0, 0.05 * i])
        asm.mate_concentric(insts[i - 1].axis('Z', point=np.array([0.02, 0, 0])),
                            insts[i].axis('Z',    point=np.array([0.02, 0, 0])),
                            name=f'bolt{i}')
        asm.mate_coincident(insts[i - 1].face('+Z', point=np.array([0, 0, 0.005])),
                            insts[i].face('-Z',    point=np.array([0, 0, -0.005])),
                            name=f'flush{i}')
    return asm


def _bolted_stack(n: int) -> Assembly:
    """A stack of n plates joined only by a concentric bolt axis and a face
    mate. Enough constraint on paper, and — since the CONCENTRIC fix of
    2026-09-06 — enough in fact. Before it, the drift grew with the stack."""
    asm = Assembly(f'stack{n}', _UNITS, base_path=Path('/tmp'))
    insts = [_instance(f's{i}') for i in range(n)]
    for inst in insts:
        asm._instances.append(inst)
    asm.mate_fixed(insts[0], name='anchor')
    for i in range(1, n):
        T = np.eye(4)
        T[0, 3] = 0.004 * math.sin(i * 0.7)
        T[1, 3] = 0.004 * math.cos(i * 1.3)
        T[2, 3] = i * 0.012
        insts[i].transform = T
        asm.mate_concentric(insts[i - 1].axis('Z', point=np.array([0.02, 0, 0])),
                            insts[i].axis('Z',     point=np.array([0.02, 0, 0])),
                            name=f'bolt{i}')
        asm.mate_coincident(insts[i - 1].face('+Z', point=np.array([0, 0, 0.005])),
                            insts[i].face('-Z',     point=np.array([0, 0, -0.005])),
                            name=f'flush{i}')
    return asm


def _report_args(asm: Assembly):
    prob, free, _ = _problem(asm)
    return prob, _x0(free)


# ── minimize_sparse itself ───────────────────────────────────────────────────

class TestMinimizeSparse:

    def test_drives_the_residual_down(self):
        asm = _solvable_mixed_assembly('minimize_down')
        prob, free, _ = _problem(asm)
        x0 = _x0(free)
        before = float(prob.residuals(x0) @ prob.residuals(x0))
        out = minimize_sparse(x0, prob, tol=1e-8, max_iter=200)
        after = float(prob.residuals(out.x) @ prob.residuals(out.x))
        assert after < before

    def test_costs_almost_nothing_from_the_solution(self):
        """A warm start that is already the answer should cost close to
        nothing — this is what makes MateSolveResult.n_iter fall on a warm
        solve, which tests/test_assembly_solver.py asserts.

        Two Jacobians, not zero: scipy's trust-region-reflective loop
        evaluates once to see where it is and once more to confirm the
        gradient really is flat before it declares gtol."""
        asm = _solvable_mixed_assembly('minimize_warm')
        prob, free, _ = _problem(asm)
        solved = minimize_sparse(_x0(free), prob, tol=1e-8, max_iter=200)
        again  = minimize_sparse(solved.x, prob, tol=1e-8, max_iter=200)
        assert again.nit < solved.nit
        assert again.nit <= 2

    def test_empty_problem_is_a_no_op(self):
        asm = Assembly('empty', _UNITS, base_path=Path('/tmp'))
        a = _instance('a')
        asm._instances.append(a)
        asm.mate_fixed(a, name='anchor')
        prob, free, _ = _problem(asm)
        out = minimize_sparse(np.zeros(prob.n_vars), prob)
        assert out.nit == 0
        assert 'Nothing to solve' in out.message

    def test_cancellation_stops_the_loop(self):
        asm = _chain_assembly(12)
        prob, free, _ = _problem(asm)
        out = minimize_sparse(_x0(free), prob, tol=1e-8, max_iter=200,
                              should_cancel=lambda: True)
        assert out.cancelled
        assert out.nit <= 1
        assert 'cancelled' in out.message

    def test_a_broken_cancel_callback_does_not_break_the_solve(self):
        """Same contract the dense path documents: the callback is
        user-supplied and must never be the reason a solve dies."""
        def boom():
            raise RuntimeError('user callback blew up')

        asm = _solvable_mixed_assembly('minimize_boom')
        prob, free, _ = _problem(asm)
        out = minimize_sparse(_x0(free), prob, tol=1e-8, max_iter=100,
                              should_cancel=boom)
        assert not out.cancelled
        after = float(prob.residuals(out.x) @ prob.residuals(out.x))
        before = float(prob.residuals(_x0(free)) @ prob.residuals(_x0(free)))
        assert after < before


# ── Dispatch in solve_assembly ───────────────────────────────────────────────

class TestBackendDispatch:

    def test_unknown_backend_is_rejected(self):
        asm = _solvable_mixed_assembly('unknown_backend')
        with pytest.raises(ValueError, match='Unknown assembly solver backend'):
            solve_assembly(asm, backend='cuda-sparse-turbo')

    def test_unknown_backend_is_rejected_before_the_trivial_cases(self):
        """An assembly with nothing to solve returns early; the backend name
        still has to be checked, or a typo would pass silently on small
        models and fail on big ones."""
        asm = Assembly('nothing', _UNITS, base_path=Path('/tmp'))
        asm._instances.append(_instance('a'))
        with pytest.raises(ValueError, match='Unknown assembly solver backend'):
            solve_assembly(asm, backend='nope')

    def test_default_backend_is_unchanged(self):
        asm = _solvable_mixed_assembly('default_backend')
        result = solve_assembly(asm)
        assert result.gradient_backend in ('jax', 'scipy')

    def test_sparse_backend_is_labelled(self):
        asm = _solvable_mixed_assembly('sparse_label')
        result = solve_assembly(asm, backend='sparse')
        assert result.gradient_backend == 'sparse-lm'

    def test_sparse_reports_the_same_constraint_count(self):
        dense  = solve_assembly(_solvable_mixed_assembly('count_dense'))
        sparse = solve_assembly(_solvable_mixed_assembly('count_sparse'), backend='sparse')
        assert dense.n_constraints == sparse.n_constraints

    def test_cancellation_reaches_the_result(self):
        """solve_assembly's should_cancel contract has to hold for the
        sparse backend too: the UI polls it to keep Esc working, and a
        cancelled solve must be distinguishable from a failed one."""
        asm = _solvable_mixed_assembly('cancel_sparse')
        _GLOBAL_CACHE.clear(asm)
        result = solve_assembly(asm, backend='sparse',
                                should_cancel=lambda: True)
        assert result.cancelled
        assert 'cancelled' in result.message

    def test_no_cancellation_leaves_the_flag_clear(self):
        asm = _solvable_mixed_assembly('cancel_sparse_off')
        _GLOBAL_CACHE.clear(asm)
        result = solve_assembly(asm, backend='sparse',
                                should_cancel=lambda: False)
        assert not result.cancelled
        assert result.converged

    def test_sparse_result_carries_every_mate(self):
        asm = _solvable_mixed_assembly('residual_keys')
        result = solve_assembly(asm, backend='sparse')
        assert set(result.residuals) == {m.name for m in asm.mates}


# ── Dense / sparse agreement on the shipped examples ─────────────────────────

class TestExampleAssemblyParity:
    """The contract that matters to a user: switching backends does not
    move their model.

    The two methods that solve with ``backend='dense'`` are marked
    ``gpu``: `solve_assembly` JIT-compiles `energy_jax` through JAX,
    which on a machine with a real GPU means a CUDA context per
    process. Under `-n 8` on the laptop runner that is eight processes
    JIT-compiling at once, and it OOMs the card — confirmed
    2026-09-07 (`CUDA_ERROR_OUT_OF_MEMORY`), after months of running
    fine on hosted, GPU-less CI. The marker is exact here, not
    approximate: this is the same reason `hardware.yml`'s serial
    GPU/display/latex step exists at all, just discovered a round
    later than the other tests that needed it. `test_sparse_satisfies_
    every_mate` below stays unmarked -- it only ever calls
    `backend='sparse'`, which is scipy, not JAX.
    """

    @pytest.mark.gpu
    @pytest.mark.parametrize('example,atol', EXAMPLE_ASSEMBLIES.items())
    def test_backends_agree_on_solved_transforms(self, example, atol):
        from kenforma.runner import KenformaRunner

        def solved(backend):
            r = KenformaRunner().run(str(EXAMPLES / example))
            assert r.assembly is not None, f'{example} built no assembly'
            asm = r.assembly
            _GLOBAL_CACHE.clear(asm)
            res = solve_assembly(asm, backend=backend)
            return res, {i.name: i.transform.copy() for i in asm.instances}

        dense_res,  dense_T  = solved('dense')
        sparse_res, sparse_T = solved('sparse')

        assert dense_res.converged == sparse_res.converged
        assert set(dense_T) == set(sparse_T)
        for name in dense_T:
            np.testing.assert_allclose(
                sparse_T[name], dense_T[name], rtol=0, atol=atol,
                err_msg=f"{example}: instance {name} moved between backends",
            )

    @pytest.mark.gpu
    @pytest.mark.parametrize('example', EXAMPLE_ASSEMBLIES)
    def test_sparse_residual_is_no_worse_than_dense(self, example):
        """The strict half of parity. Poses on an under-determined system
        are not unique; residuals are, and the sparse backend must not be
        the worse of the two on any shipped model."""
        from kenforma.runner import KenformaRunner

        def solved(backend):
            r = KenformaRunner().run(str(EXAMPLES / example))
            asm = r.assembly
            _GLOBAL_CACHE.clear(asm)
            return solve_assembly(asm, backend=backend)

        dense  = solved('dense')
        sparse = solved('sparse')
        assert sparse.residual <= max(dense.residual * 10, 1e-9), (
            f'{example}: sparse RMS {sparse.residual:.3e} vs '
            f'dense {dense.residual:.3e}'
        )

    @pytest.mark.parametrize('example', EXAMPLE_ASSEMBLIES)
    def test_sparse_satisfies_every_mate(self, example):
        from kenforma.runner import KenformaRunner

        r = KenformaRunner().run(str(EXAMPLES / example))
        asm = r.assembly
        _GLOBAL_CACHE.clear(asm)
        result = solve_assembly(asm, backend='sparse')
        if not result.converged:
            pytest.skip(f'{example} does not converge on either backend')
        for name, residual in result.residuals.items():
            assert abs(residual) < 1e-5, f'{example}: {name} = {residual:.3e}'


# ── OSQP path ────────────────────────────────────────────────────────────────

class TestOSQPBackend:

    @pytest.mark.skipif(not OSQP_AVAILABLE, reason='osqp not installed')
    def test_osqp_solves_the_mixed_assembly(self):
        asm = _solvable_mixed_assembly('osqp_mixed')
        result = solve_assembly(asm, backend='osqp')
        assert result.gradient_backend == 'sparse-osqp'
        assert result.converged
        assert result.residual < 1e-6

    @pytest.mark.skipif(not OSQP_AVAILABLE, reason='osqp not installed')
    def test_osqp_and_lm_agree(self):
        lm   = solve_assembly(_solvable_mixed_assembly('osqp_vs_lm_a'), backend='sparse')
        osqp = solve_assembly(_solvable_mixed_assembly('osqp_vs_lm_b'), backend='osqp')
        assert lm.converged and osqp.converged
        for name in lm.residuals:
            assert abs(lm.residuals[name]) < 1e-5
            assert abs(osqp.residuals[name]) < 1e-5

    @pytest.mark.skipif(OSQP_AVAILABLE, reason='osqp is installed here')
    def test_missing_osqp_raises_something_actionable(self):
        asm = _solvable_mixed_assembly('osqp_absent')
        with pytest.raises(ImportError) as exc:
            solve_assembly(asm, backend='osqp')
        assert 'pip install osqp' in str(exc.value)

    def test_the_missing_dependency_message_names_the_extra(self):
        """Asserted unconditionally: the message is what a user without the
        package sees, and it should stay useful whether or not this machine
        happens to have it."""
        assert 'pip install osqp' in _OSQP_MISSING_MSG
        assert "kenforma[gpu]" in _OSQP_MISSING_MSG
        assert "backend='sparse'" in _OSQP_MISSING_MSG


# ── The benchmark harness ────────────────────────────────────────────────────

class TestBenchmarkScript:
    """`scripts/run_benchmark.py --ci` is the smoke test that keeps the
    benchmark itself from rotting between the runs anyone actually reads."""

    @staticmethod
    def _load():
        import importlib.util
        path = Path(__file__).parent.parent / 'scripts' / 'run_benchmark.py'
        spec = importlib.util.spec_from_file_location('run_benchmark', path)
        mod  = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_ci_mode_converges_at_n_100(self):
        mod = self._load()
        assert mod.main(['--suite', 'assembly', '--ci',
                         '--assembly-backend', 'sparse']) == 0

    def test_generator_builds_both_topologies(self):
        mod = self._load()
        for topology in mod.TOPOLOGIES:
            asm = mod.build_synthetic_assembly(25, topology=topology)
            assert asm.n_instances == 25
            kinds = {m.kind for m in asm.mates}
            assert MateType.CONCENTRIC in kinds
            assert MateType.COINCIDENT in kinds
            assert MateType.OFFSET     in kinds
            assert MateType.FIXED      in kinds

    def test_generator_rejects_an_unknown_topology(self):
        mod = self._load()
        with pytest.raises(ValueError, match='topology must be one of'):
            mod.build_synthetic_assembly(10, topology='spaghetti')

    def test_every_row_passes_explicit_backend(self, monkeypatch):
        """A row labelled dense must actually run dense, not auto."""
        from types import SimpleNamespace

        from kenforma.assembly import solver as solver_mod

        seen = []

        def fake_solve(asm, **kwargs):
            seen.append(kwargs.get('backend'))
            return SimpleNamespace(
                n_constraints=1, n_free_instances=1, solve_time_ms=1.0,
                n_iter=1, residual=0.0, converged=True,
                gradient_backend='scipy' if kwargs.get('backend') == 'dense'
                else 'sparse-lm',
            )

        monkeypatch.setattr(solver_mod, 'solve_assembly', fake_solve)
        mod = self._load()
        dense_row = mod.benchmark_assembly_solve(4, backend='dense')
        sparse_row = mod.benchmark_assembly_solve(4, backend='sparse')
        assert seen == ['dense', 'sparse']
        assert dense_row['backend'] == 'dense'
        assert dense_row['gradient_backend'] == 'scipy'
        assert sparse_row['backend'] == 'sparse'
        assert sparse_row['gradient_backend'] == 'sparse-lm'

    def test_timed_out_row_is_labelled_timeout_not_the_requested_name(self):
        """A T/O row must not print 'dense' / 'auto' as if that
        backend produced a gradient. KR-A N2."""
        mod = self._load()
        for requested in ('dense', 'auto', 'sparse'):
            row = mod._timed_out_row(
                {'n_instances': 8, 'backend': requested,
                 'topology': 'grouped'},
                timeout_s=5,
            )
            assert row['timed_out'] is True
            assert row['backend'] == requested
            assert row['gradient_backend'] == 'timeout'
            assert row['gradient_backend'] != requested

    def test_grouped_is_shallower_than_chain(self):
        """The two topologies have to actually differ, or reporting both is
        theatre. Depth is measured as the longest mate path back to the
        fixed base."""
        mod = self._load()
        assert _depth(mod.build_synthetic_assembly(60, topology='grouped')) \
            < _depth(mod.build_synthetic_assembly(60, topology='chain'))


def _depth(asm: Assembly) -> int:
    """Longest mate-graph distance from any instance back to the fixed one."""
    fixed = {m.entity_a.instance.name for m in asm.mates
             if m.kind == MateType.FIXED and m.entity_a is not None}
    edges: dict[str, set] = {i.name: set() for i in asm.instances}
    for m in asm.mates:
        if m.kind == MateType.FIXED or m.entity_a is None or m.entity_b is None:
            continue
        a, b = m.entity_a.instance.name, m.entity_b.instance.name
        edges[a].add(b)
        edges[b].add(a)

    dist = {n: 0 for n in fixed}
    frontier = list(fixed)
    while frontier:
        nxt = []
        for node in frontier:
            for other in edges[node]:
                if other not in dist:
                    dist[other] = dist[node] + 1
                    nxt.append(other)
        frontier = nxt
    return max(dist.values(), default=0)


# ── Numerical edge cases ─────────────────────────────────────────────────────

class TestNumericalEdges:

    def test_parallel_normals_do_not_produce_a_nan_angle_derivative(self):
        """arccos' derivative is infinite where the normals are parallel.
        The backend clamps it; a NaN there would poison the factorisation
        and lose the whole solve, not just the step."""
        asm = Assembly('pole', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        # Identical orientation → dot(na, nb) is exactly 1.
        asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=45 * degree,
                       name='pole')
        prob, free, _ = _problem(asm)
        J = prob.jacobian(_x0(free)).toarray()
        assert np.all(np.isfinite(J))

    def test_both_backends_converge_from_the_pole(self):
        """An angle mate whose two normals start exactly parallel used to
        defeat both backends: the dense one returned 'ABNORMAL' with the
        instance unmoved, the sparse one reported a flat gradient. Two
        separate causes, both fixed in round seven.

        The one that looks like the cause is not. `arccos(u)` has an
        unbounded derivative as u approaches ±1, so the Jacobian row blew up
        near the pole; the cos-form residual fixes that and is worth having.
        But it does not fix the pole itself, because `dot(na, nb)` is at its
        *maximum* there — its gradient is exactly zero in every direction, so
        the gradient of any function of it is too, acos and cos alike. No
        scalar residual on two directions can escape that, since every
        rotation-invariant scalar function of two unit vectors is a function
        of their dot product.

        What fixes it is the symmetry-breaking `nudged` start candidate in
        solve_assembly: the pole is a measure-zero starting *pose*, not an
        unsolvable model.
        """
        def solved(backend):
            asm = Assembly(f'pole_solve_{backend}', _UNITS,
                           base_path=Path('/tmp'))
            a, b = _instance('a'), _instance('b')
            asm._instances.append(a)
            asm._instances.append(b)
            asm.mate_fixed(a, name='anchor')
            asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=45 * degree,
                           name='pole')
            _GLOBAL_CACHE.clear(asm)
            result = solve_assembly(asm, backend=backend)
            na = a.face('+Z').normal_world
            nb = b.face('+Z').normal_world
            got = math.degrees(math.acos(float(np.clip(np.dot(na, nb), -1, 1))))
            return result, got

        for backend in ('dense', 'sparse'):
            result, angle = solved(backend)
            assert result.converged, f'{backend} did not converge from the pole'
            assert abs(angle - 45.0) < 0.1, f'{backend} reached {angle:.3f} deg'

    def test_the_angle_jacobian_is_bounded_near_the_pole(self):
        """The half of the pole problem the cos-form residual does fix. With
        `arccos`, the Jacobian row grew as 1/sqrt(1-u**2) and had to be
        clamped at 1e6 to keep the factorisation finite; the cos form is a
        product rule and stays order 1 however close to parallel it starts."""
        worst = 0.0
        for offset_rad in (1e-1, 1e-2, 1e-3, 1e-5, 1e-8, 0.0):
            asm = Assembly(f'near_pole_{offset_rad}', _UNITS,
                           base_path=Path('/tmp'))
            a, b = _instance('a'), _instance('b')
            asm._instances.append(a)
            asm._instances.append(b)
            asm.mate_fixed(a, name='anchor')
            _pose(b, [0.0, 0.0, 0.0], [offset_rad, 0.0, 0.0])
            asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=45 * degree,
                           name='near')
            prob, free, _ = _problem(asm)
            J = prob.jacobian(_x0(free)).toarray()
            assert np.all(np.isfinite(J))
            worst = max(worst, float(np.max(np.abs(J))))
        assert worst < 10.0, f'Jacobian entry reached {worst:.3g} near the pole'

    def test_an_angle_mate_off_the_pole_converges(self):
        """The same mate, started anywhere the gradient is not degenerate,
        solves — so the failure above is the pole and nothing wider."""
        asm = Assembly('angle_off_pole', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.0, 0.0, 0.0], [0.35, 0.0, 0.0])
        asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=45 * degree,
                       name='lean')
        _GLOBAL_CACHE.clear(asm)
        result = solve_assembly(asm, backend='sparse')
        assert result.converged
        na = a.face('+Z').normal_world
        nb = b.face('+Z').normal_world
        got = math.degrees(math.acos(float(np.clip(np.dot(na, nb), -1, 1))))
        assert abs(got - 45.0) < 0.1

    def test_a_bolted_stack_no_longer_runs_away(self):
        """The regression test for Andrew's decision, stated as the symptom
        rather than the mechanism.

        A stack of plates joined only by a concentric bolt axis and a face
        mate is the shape that exposed the old CONCENTRIC defect: it
        constrained one component of the perpendicular offset and left the
        other free, so the solve reached a residual of 1e-14 with the top
        plate 915 m from where it started at N=1000, and 40 plates drifted
        metres. Nothing about the residual looked wrong; only the pose did.

        Now the same model converges *and* stays put. Both halves matter —
        a solver that pinned the plates by failing to converge would pass a
        pose assertion and be useless."""
        asm = _bolted_stack(40)
        prob, free, _ = _problem(asm)
        x0 = _x0(free)
        out = minimize_sparse(x0, prob, tol=1e-8, max_iter=300)

        r = prob.residuals(out.x)
        rms = math.sqrt(float(r @ r) / prob.n_residuals)
        assert rms < 1e-6, f'did not converge: RMS {rms:.3e}'

        moved = (out.x - x0).reshape(-1, 6)[:, :3]
        assert np.max(np.abs(moved)) < 0.5, (
            'plates drifted along a direction the mates should now pin: '
            f'{np.max(np.abs(moved)):.3e} m'
        )
        assert 'unconstrained' not in out.message

    def test_the_concentric_mate_now_makes_the_axes_coaxial(self):
        """The mechanism, checked directly: after solving, the two bolt axes
        are not merely parallel but the same line. The old residual made this
        false for every axis but +Z, and false in one direction even there."""
        for axis_name, direction in (('X', np.array([1.0, 0.0, 0.0])),
                                     ('Y', np.array([0.0, 1.0, 0.0])),
                                     ('Z', np.array([0.0, 0.0, 1.0]))):
            asm = Assembly(f'coaxial_{axis_name}', _UNITS,
                           base_path=Path('/tmp'))
            a, b = _instance('a'), _instance('b')
            asm._instances.append(a)
            asm._instances.append(b)
            asm.mate_fixed(a, name='anchor')
            _pose(b, [0.031, -0.022, 0.017], [0.05, -0.04, 0.03])
            asm.mate_concentric(a.axis(axis_name, point=np.array([0.0, 0.0, 0.0])),
                                b.axis(axis_name, point=np.array([0.0, 0.0, 0.0])),
                                name='bolt')
            _GLOBAL_CACHE.clear(asm)
            result = solve_assembly(asm, backend='sparse')
            assert result.converged, f'{axis_name} axis did not converge'

            da = a.axis(axis_name).direction_world
            offset = (b.axis(axis_name).point_world
                      - a.axis(axis_name).point_world)
            perpendicular = offset - np.dot(offset, da) * da
            assert float(np.linalg.norm(perpendicular)) < 1e-6, (
                f'{axis_name} axis: axes parallel but {np.linalg.norm(perpendicular):.3e} m apart'
            )

    def test_a_well_posed_solve_says_nothing_about_drift(self):
        """The drift note must not cry wolf on a model that behaves."""
        asm = _solvable_mixed_assembly('no_drift')
        prob, free, _ = _problem(asm)
        out = minimize_sparse(_x0(free), prob, tol=1e-8, max_iter=200)
        assert 'unconstrained' not in out.message, (
            'the note fired on a healthy solve: ' + out.message)

    def test_a_mate_between_two_fixed_instances_has_no_columns(self):
        """Both ends fixed: the row exists (the dense path counts it) but has
        nothing to differentiate against."""
        asm = Assembly('bothfixed', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor_a')
        asm.mate_fixed(b, name='anchor_b')
        asm.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
        prob, free, _ = _problem(asm)
        assert free == []
        assert prob.n_residuals == 4
        assert prob.jacobian(np.zeros(0)).nnz == 0

    def test_a_mate_from_an_instance_to_itself_sums_its_two_blocks(self):
        """Both entities on the same free instance put two 6-slot blocks in
        the same columns. COO addition is the right answer — the total
        derivative — and finite differences confirm it."""
        asm = Assembly('selfmate', _UNITS, base_path=Path('/tmp'))
        a, b = _instance('a'), _instance('b')
        asm._instances.append(a)
        asm._instances.append(b)
        asm.mate_fixed(a, name='anchor')
        _pose(b, [0.01, 0.02, 0.03], [0.2, -0.3, 0.4])
        asm.mate_angle(b.face('+X'), b.face('+Y'), angle=90 * degree,
                       name='self')
        prob, free, _ = _problem(asm)
        x = _x0(free)
        np.testing.assert_allclose(prob.jacobian(x).toarray(),
                                   _finite_difference_jacobian(prob, x),
                                   atol=1e-6)


# ── Warm start ───────────────────────────────────────────────────────────────

class TestWarmStartWithSparse:

    def test_second_solve_warm_starts(self):
        asm = _solvable_mixed_assembly('warm_sparse')
        _GLOBAL_CACHE.clear(asm)
        first = solve_assembly(asm, backend='sparse')
        assert first.converged
        assert not first.warm_start
        second = solve_assembly(asm, backend='sparse')
        assert second.converged
        assert second.warm_start
        assert second.n_iter <= first.n_iter

    def test_a_dense_solution_warm_starts_a_sparse_one(self):
        """The cache is shared, and it should be: the pose vector means the
        same thing to both backends."""
        asm = _solvable_mixed_assembly('warm_crossover')
        _GLOBAL_CACHE.clear(asm)
        assert solve_assembly(asm).converged
        crossed = solve_assembly(asm, backend='sparse')
        assert crossed.warm_start
        assert crossed.converged


# ── osqp raise_error ─────────────────────────────────────────────────────────

class TestOsqpRaiseErrorIsPinned:
    """OSQP 1.1 warns that `raise_error`'s default "will change to True in
    the future". This backend depends on the *current* default: a
    non-optimal status is not an error here, it is the signal to take no
    step and damp harder, which is what makes the OSQP path survive a
    stiff assembly. When the default flips, an unpinned call would raise
    instead — the backend going from "retry with more damping" to "abort
    the solve" with no line of ours changing."""

    class _Fake:
        """Stands in for OSQP 1.1: solve() accepts the keyword."""
        def __init__(self):
            self.called_with = 'not called'

        def solve(self, raise_error=None):
            self.called_with = raise_error
            return 'result'

    class _Old:
        """Stands in for OSQP 0.6: solve() takes no arguments. Still
        supported here, same as the polish option."""
        def __init__(self):
            self.called = False

        def solve(self):
            self.called = True
            return 'result'

    @pytest.fixture(autouse=True)
    def _clear_cache(self):
        """The support answer is cached per interpreter; these tests feed
        it two different fakes, so it has to be cleared between them."""
        import kenforma.gpu.sparse_mate_solver as m
        old = m._OSQP_RAISE_ERROR_SUPPORTED
        m._OSQP_RAISE_ERROR_SUPPORTED = None
        yield
        m._OSQP_RAISE_ERROR_SUPPORTED = old

    def test_it_is_passed_explicitly_as_false(self):
        from kenforma.gpu.sparse_mate_solver import _osqp_solve
        fake = self._Fake()
        assert _osqp_solve(fake) == 'result'
        assert fake.called_with is False

    def test_none_is_never_what_reaches_osqp(self):
        """None is the value that triggers both the warning and the future
        behaviour change. It must not survive."""
        from kenforma.gpu.sparse_mate_solver import _osqp_solve
        fake = self._Fake()
        _osqp_solve(fake)
        assert fake.called_with is not None

    def test_an_older_osqp_is_still_called(self):
        from kenforma.gpu.sparse_mate_solver import _osqp_solve
        old = self._Old()
        assert _osqp_solve(old) == 'result'
        assert old.called is True

    def test_support_is_detected_not_assumed(self):
        from kenforma.gpu.sparse_mate_solver import (
            _osqp_solve_takes_raise_error)
        assert _osqp_solve_takes_raise_error(self._Fake()) is True

    def test_support_detection_is_cached(self):
        import kenforma.gpu.sparse_mate_solver as m
        m._osqp_solve_takes_raise_error(self._Fake())
        assert m._OSQP_RAISE_ERROR_SUPPORTED is True

    @pytest.mark.skipif(not OSQP_AVAILABLE, reason="osqp not installed")
    def test_the_real_osqp_solve_raises_no_pending_deprecation(self):
        """The check that would have caught this: run a real OSQP step
        with PendingDeprecationWarning promoted to an error."""
        import warnings
        rng = np.random.default_rng(0)
        J = rng.normal(size=(12, 6))
        JtJ = sp.csc_matrix(J.T @ J)
        g = J.T @ rng.normal(size=12)
        scale = sp.diags(np.ones(6))
        with warnings.catch_warnings():
            warnings.simplefilter('error', PendingDeprecationWarning)
            step = _osqp_step(JtJ, g, 1e-6, scale, 1.0)
        assert step is not None and np.all(np.isfinite(step))
