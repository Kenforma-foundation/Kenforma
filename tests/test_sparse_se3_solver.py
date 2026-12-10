"""Tests for Block-Sparse Lie-Algebra SE(3) Assembly Mate Solver."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.assembly.sparse_se3_solver import (
    MateConstraintSE3,
    SE3Pose,
    so3_exp,
    solve_sparse_se3_mates,
)


def _build_chain_assembly(n_bodies: int, spacing: float = 10.0):
    rng = np.random.default_rng(11)
    poses = []
    for i in range(n_bodies):
        dw = rng.uniform(-0.08, 0.08, size=3) if i > 0 else np.zeros(3)
        dt = rng.uniform(-0.5, 0.5, size=3) if i > 0 else np.zeros(3)
        poses.append(SE3Pose(so3_exp(dw), np.array([i * spacing, 0.0, 0.0]) + dt))

    mates = [MateConstraintSE3("ground", 0, p1=(0.0, 0.0, 0.0))]
    for i in range(n_bodies - 1):
        mates.append(MateConstraintSE3("coincident_point", i, i + 1, p1=(spacing, 0.0, 0.0), p2=(0.0, 0.0, 0.0)))
        mates.append(MateConstraintSE3("parallel_axis", i, i + 1, axis1=(0.0, 0.0, 1.0), axis2=(0.0, 0.0, 1.0)))
        mates.append(MateConstraintSE3("parallel_axis", i, i + 1, axis1=(1.0, 0.0, 0.0), axis2=(1.0, 0.0, 0.0)))
    return poses, mates


def test_sparse_se3_solves_500_plus_mates() -> None:
    # 175 bodies -> 1 + 174 * 3 = 523 mates (> 1,500 equations)
    poses, mates = _build_chain_assembly(175, spacing=10.0)
    assert len(mates) >= 523
    res = solve_sparse_se3_mates(poses, mates, max_iterations=35, tol=1e-9, initial_damping=1e-6)
    assert res.converged is True
    assert res.max_error < 1e-9
    assert res.poses[-1].translation == pytest.approx([1740.0, 0.0, 0.0], abs=1e-3)
    # Rotations remain orthonormal
    rot_err = np.linalg.norm(res.poses[-1].rotation.T @ res.poses[-1].rotation - np.eye(3))
    assert rot_err < 1e-10


def test_active_set_axis_limit_projection() -> None:
    # Body 0 grounded at origin; Body 1 starts at x=25 but is limited to x in [0, 15]
    p0 = SE3Pose.identity()
    p1 = SE3Pose(np.eye(3), np.array([25.0, 0.0, 0.0]))
    mates = [
        MateConstraintSE3("ground", 0, p1=(0.0, 0.0, 0.0)),
        MateConstraintSE3("axis_limit", 0, 1, axis1=(1.0, 0.0, 0.0), min_limit=0.0, max_limit=15.0),
    ]
    res = solve_sparse_se3_mates([p0, p1], mates, max_iterations=25, tol=1e-6)
    assert res.converged is True
    assert res.poses[1].translation[0] == pytest.approx(15.0, abs=1e-5)

    # When already inside [0, 15], limit is inactive and body stays at x=8
    p1_in = SE3Pose(np.eye(3), np.array([8.0, 0.0, 0.0]))
    res_in = solve_sparse_se3_mates([p0, p1_in], mates)
    assert res_in.converged is True
    assert res_in.active_limit_count == 0
    assert res_in.poses[1].translation[0] == pytest.approx(8.0, abs=1e-6)


def test_se3_warm_start_and_numpy_fallback() -> None:
    poses, mates = _build_chain_assembly(10, spacing=5.0)
    res_np = solve_sparse_se3_mates(poses, mates, force_numpy=True, max_iterations=35, tol=1e-5)
    assert res_np.used_scipy is False
    assert res_np.converged is True

    # Warm-starting from converged solution terminates in 0 iterations
    res_warm = solve_sparse_se3_mates(poses, mates, warm_start=res_np.poses, tol=1e-5)
    assert res_warm.converged is True
    assert res_warm.iterations == 0
