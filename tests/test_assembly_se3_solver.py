"""
tests/test_assembly_se3_solver.py
=================================
Tests and benchmarks for the Lie-group SE(3) tangent-space assembly mate
solver and rigid-body connected-component cluster partitioning
(``kenforma.assembly._se3_solver`` + ``Assembly.solve(backend='se3')``).
"""

from __future__ import annotations

import math
from pathlib import Path
import time

import numpy as np
import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.assembly._se3_solver import (
    _eval_cluster_residuals_and_jacobian,
    decompose_clusters,
    exp_se3,
    exp_so3,
    log_se3,
    log_so3,
)
from kenforma.units import UnitSystem, degree, mm


_UNITS = UnitSystem('mm', 'degree')


def _inst(name: str) -> PartInstance:
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'), part=None, units=_UNITS,
    )


def _assert_valid_se3(T: np.ndarray) -> None:
    R = T[:3, :3]
    assert np.allclose(R.T @ R, np.eye(3), atol=1e-12)
    assert abs(float(np.linalg.det(R)) - 1.0) < 1e-12
    assert np.allclose(T[3, :], [0.0, 0.0, 0.0, 1.0], atol=1e-14)


def _build_multi_cluster_assembly(
    name: str, *, n_clusters: int = 8, chain_len: int = 5,
) -> Assembly:
    """Grounded baseplate with *n_clusters* independent chains of *chain_len* parts.

    Each part carries 3 mates (coincident + concentric + parallel -> 3 mates/part),
    so ``n_clusters=8, chain_len=5`` produces 40 free instances and 120 mates.
    """
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    base = _inst('base')
    asm._instances.append(base)
    asm.mate_fixed(base, name='fix_base')

    rng = np.random.default_rng(42)
    for c in range(n_clusters):
        prev = base
        cx = c * 0.05
        for k in range(chain_len):
            part = _inst(f'c{c}_p{k}')
            # Perturbed initial pose (translation + rotation)
            xi0 = np.array([
                cx + 0.004 * rng.standard_normal(),
                0.004 * rng.standard_normal(),
                (k + 1) * 0.01 + 0.004 * rng.standard_normal(),
                0.25 * rng.standard_normal(),
                0.25 * rng.standard_normal(),
                0.25 * rng.standard_normal(),
            ])
            part.transform = exp_se3(xi0)
            asm._instances.append(part)

            anchor_pt = np.array([cx, 0.0, 0.005]) if k == 0 else np.array([0.0, 0.0, 0.005])
            asm.mate_coincident(
                prev.face('+Z', point=anchor_pt),
                part.face('-Z', point=np.array([0.0, 0.0, -0.005])),
                name=f'coinc_{c}_{k}',
            )
            asm.mate_concentric(
                prev.axis('Z', point=anchor_pt),
                part.axis('Z', point=np.array([0.0, 0.0, 0.0])),
                name=f'conc_{c}_{k}',
            )
            asm.mate_parallel(
                prev.face('+X'),
                part.face('+X'),
                name=f'par_{c}_{k}',
            )
            prev = part
    return asm


class TestLieGroupPrimitives:
    """Exact Rodrigues exp/log on SO(3) and SE(3)."""

    @pytest.mark.parametrize('omega', [
        (0.0, 0.0, 0.0),
        (1e-10, -2e-10, 3e-10),
        (0.0, math.pi / 2.0, 0.0),
        (0.7, -1.1, 0.4),
        (math.pi - 1e-6, 0.0, 0.0),
    ])
    def test_exp_log_roundtrip_and_orthogonality(self, omega):
        w = np.array(omega, dtype=np.float64)
        R = exp_so3(w)
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-13)
        assert abs(float(np.linalg.det(R)) - 1.0) < 1e-13
        w2 = log_so3(R)
        assert np.allclose(exp_so3(w2), R, atol=1e-12)

        xi = np.concatenate([np.array([0.12, -0.34, 0.56]), w])
        T = exp_se3(xi)
        _assert_valid_se3(T)
        xi2 = log_se3(T)
        assert np.allclose(exp_se3(xi2), T, atol=1e-11)

    def test_analytic_tangent_jacobian_matches_finite_differences(self):
        asm = Assembly('se3_jac_fd', _UNITS, base_path=Path('/tmp'))
        a, b = _inst('a'), _inst('b')
        asm._instances.extend((a, b))
        a.transform = exp_se3(np.array([0.1, -0.2, 0.3, 0.4, -0.5, 0.6]))
        b.transform = exp_se3(np.array([-0.15, 0.25, -0.05, -0.3, math.pi / 2.0, 0.8]))

        asm.mate_coincident(
            a.face('+Z', point=np.array([0.01, 0.02, 0.03])),
            b.face('-Z', point=np.array([-0.02, 0.01, -0.04])),
            name='coinc',
        )
        asm.mate_distance(
            a.face('+X', point=np.array([0.02, 0.0, 0.01])),
            b.face('+Y', point=np.array([0.01, 0.03, 0.0])),
            distance=5 * mm,
            name='dist',
        )
        asm.mate_aligned(a.axis('Z'), b.axis('X'), name='align')
        asm.mate_concentric(
            a.axis('Z', point=np.array([0.01, -0.02, 0.0])),
            b.axis('Y', point=np.array([0.0, 0.01, 0.02])),
            name='conc',
        )
        asm.mate_parallel(a.face('+Y'), b.face('+Z'), name='par')
        asm.mate_perpendicular(a.face('+X'), b.face('+Z'), name='perp')
        asm.mate_angle(a.face('+Z'), b.face('+X'), angle=45 * degree, name='ang45')
        asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=0 * degree, name='ang0')
        asm.mate_tangent(
            a.face('+Z', point=np.array([0.0, 0.0, 0.01])),
            b.axis('X', point=np.array([0.01, 0.02, 0.05])),
            radius=4 * mm,
            name='tan',
        )

        Tmap = {'a': a.transform.copy(), 'b': b.transform.copy()}
        r0, J = _eval_cluster_residuals_and_jacobian(
            Tmap, [a, b], asm.mates, need_jacobian=True)
        Jd = J.toarray()
        eps = 1e-7
        Jfd = np.zeros_like(Jd)
        for li, inst in enumerate([a, b]):
            T_orig = Tmap[inst.name].copy()
            for d in range(6):
                dxi = np.zeros(6)
                dxi[d] = eps
                Tmap[inst.name] = exp_se3(dxi) @ T_orig
                rp, _ = _eval_cluster_residuals_and_jacobian(
                    Tmap, [a, b], asm.mates, need_jacobian=False)
                Tmap[inst.name] = exp_se3(-dxi) @ T_orig
                rm, _ = _eval_cluster_residuals_and_jacobian(
                    Tmap, [a, b], asm.mates, need_jacobian=False)
                Tmap[inst.name] = T_orig
                Jfd[:, li * 6 + d] = (rp - rm) / (2.0 * eps)

        assert float(np.max(np.abs(Jd - Jfd))) < 1e-7


class TestSE3SolverBehavior:
    """Gimbal-lock convergence, cluster decomposition, rigid-transform invariance."""

    def test_gimbal_lock_90_deg_pitch_and_large_rotation_converges(self):
        asm = Assembly('se3_gimbal_90', _UNITS, base_path=Path('/tmp'))
        base, arm = _inst('base'), _inst('arm')
        asm._instances.extend((base, arm))
        asm.mate_fixed(base, name='fix')

        # Target pose sits right at the Euler XYZ gimbal-lock singularity (ry = pi/2)
        base.transform = exp_se3(np.array([0.0, 0.0, 0.0, 0.0, math.pi / 2.0, 0.0]))
        # Start far away with a large ~140-degree rotation + translation offset
        arm.transform = exp_se3(np.array([0.05, -0.04, 0.03, 1.4, -1.6, 1.1]))

        asm.mate_coincident(
            base.face('+Z', point=np.array([0.0, 0.0, 0.01])),
            arm.face('-Z', point=np.array([0.0, 0.0, -0.01])),
            name='flush',
        )
        asm.mate_concentric(base.axis('Z'), arm.axis('Z'), name='bore')
        asm.mate_angle(base.face('+X'), arm.face('+X'), angle=0 * degree, name='clock')

        res = asm.solve(backend='se3')
        assert res.converged, res.summary()
        assert res.gradient_backend == 'se3-lm'
        assert res.residual < 1e-9
        _assert_valid_se3(arm.transform)

        # Arm's Z axis must be collinear with base's Z axis (+X in world due to 90 deg pitch)
        z_base = base.transform[:3, :3] @ np.array([0.0, 0.0, 1.0])
        z_arm = arm.transform[:3, :3] @ np.array([0.0, 0.0, 1.0])
        assert abs(float(np.dot(z_arm, z_base))) == pytest.approx(1.0, abs=1e-8)

    def test_multi_cluster_decomposition_and_decoupled_solve(self):
        asm = _build_multi_cluster_assembly('se3_clusters_6', n_clusters=6, chain_len=3)
        free = [i for i in asm.instances if i.name != 'base']
        clusters = decompose_clusters(free, asm.mates)
        assert len(clusters) == 6
        assert all(len(c.inst_indices) == 3 for c in clusters)
        assert all(len(c.mates) == 9 for c in clusters)

        res = asm.solve(backend='se3')
        assert res.converged, res.summary()
        assert res.residual < 1e-9
        for inst in asm.instances:
            _assert_valid_se3(inst.transform)

    def test_rigid_transform_invariance(self):
        """Applying any global rigid transform G in SE(3) yields G @ T_sol."""
        def _solve_under_global(G: np.ndarray, tag: str) -> np.ndarray:
            asm = Assembly(f'se3_inv_{tag}', _UNITS, base_path=Path('/tmp'))
            a, b = _inst('a'), _inst('b')
            asm._instances.extend((a, b))
            asm.mate_fixed(a, name='fix')
            a.transform = G.copy()
            b.transform = G @ exp_se3(np.array([0.02, -0.01, 0.03, 0.3, -0.4, 0.2]))
            asm.mate_coincident(
                a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
                b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
                name='flush',
            )
            asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
            asm.mate_angle(a.face('+X'), b.face('+X'), angle=0 * degree, name='clock')
            res = asm.solve(backend='se3')
            assert res.converged
            assert res.residual < 1e-8
            return b.transform.copy()

        T_ref = _solve_under_global(np.eye(4), 'id')
        rng = np.random.default_rng(2026)
        # Include exact 90-deg pitch global transform + 15 random SE(3) transforms
        globals_list = [exp_se3(np.array([0.5, -0.3, 0.2, 0.0, math.pi / 2.0, 0.0]))]
        for _ in range(15):
            xi = np.concatenate([
                rng.uniform(-2.0, 2.0, size=3),
                rng.uniform(-math.pi, math.pi, size=3),
            ])
            globals_list.append(exp_se3(xi))

        for idx, G in enumerate(globals_list):
            T_got = _solve_under_global(G, f't{idx}')
            T_expected = G @ T_ref
            assert np.allclose(T_got, T_expected, atol=1e-7), (idx, T_got, T_expected)

    @pytest.mark.timing
    def test_120_mate_assembly_benchmark_beats_baseline(self):
        asm_se3 = _build_multi_cluster_assembly('se3_bench_120_se3', n_clusters=8, chain_len=5)
        asm_np = _build_multi_cluster_assembly('se3_bench_120_np', n_clusters=8, chain_len=5)
        assert len(asm_se3.mates) == 121  # 1 fixed + 120 active mates

        t0 = time.perf_counter()
        res_se3 = asm_se3.solve(backend='se3')
        t_se3_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        res_np = asm_np.solve(backend='numpy')
        t_np_ms = (time.perf_counter() - t1) * 1000.0

        assert res_se3.converged, res_se3.summary()
        assert res_se3.residual < 1e-8
        assert res_np.converged, res_np.summary()
        assert t_se3_ms < t_np_ms, (
            f'Expected SE(3) clustered LM ({t_se3_ms:.1f} ms) to beat '
            f'baseline numpy L-BFGS-B ({t_np_ms:.1f} ms)'
        )
