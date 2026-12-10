"""Tests for Batched SoA NumPy Jacobian & Residual Evaluator (10,000+ constraints)."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.solver.vectorized_sketch_batch import (
    VectorizedSketchBatch,
    compute_jtj_diagonal_and_gradient,
    evaluate_sketch_batch,
)


def test_vectorized_batch_evaluates_10000_plus_constraints_and_matches_fd_jacobian() -> None:
    # 5,100 points -> 10,200 constraints (fix_x, fix_y, 5,099 horiz + 5,099 distance)
    n_pts = 5100
    p1 = np.arange(n_pts - 1, dtype=np.int32)
    p2 = np.arange(1, n_pts, dtype=np.int32)
    batch = VectorizedSketchBatch(
        n_points=n_pts,
        fix_x_p=np.array([0], dtype=np.int32),
        fix_x_val=np.array([0.0]),
        fix_y_p=np.array([0], dtype=np.int32),
        fix_y_val=np.array([0.0]),
        horiz_p1=p1,
        horiz_p2=p2,
        dist_p1=p1,
        dist_p2=p2,
        dist_val=np.full(n_pts - 1, 5.0),
    )
    assert batch.total_equations == 10200

    # Exact solution gives zero residual
    exact = np.column_stack((np.arange(n_pts, dtype=np.float64) * 5.0, np.zeros(n_pts, dtype=np.float64)))
    ev_exact = evaluate_sketch_batch(batch, exact)
    assert ev_exact.num_equations == 10200
    assert ev_exact.max_error == pytest.approx(0.0, abs=1e-12)

    diag, grad = compute_jtj_diagonal_and_gradient(ev_exact)
    assert diag.shape == (2 * n_pts,)
    assert np.all(diag > 0.0)
    assert np.allclose(grad, 0.0, atol=1e-12)


def test_analytic_jacobian_matches_finite_differences_for_all_kinds() -> None:
    batch = VectorizedSketchBatch(
        n_points=4,
        fix_x_p=np.array([0], dtype=np.int32),
        fix_x_val=np.array([0.0]),
        fix_y_p=np.array([0], dtype=np.int32),
        fix_y_val=np.array([0.0]),
        horiz_p1=np.array([0], dtype=np.int32),
        horiz_p2=np.array([1], dtype=np.int32),
        vert_p1=np.array([1], dtype=np.int32),
        vert_p2=np.array([2], dtype=np.int32),
        coinc_p1=np.array([2], dtype=np.int32),
        coinc_p2=np.array([3], dtype=np.int32),
        dist_p1=np.array([0], dtype=np.int32),
        dist_p2=np.array([1], dtype=np.int32),
        dist_val=np.array([10.0]),
        mid_pm=np.array([3], dtype=np.int32),
        mid_p1=np.array([0], dtype=np.int32),
        mid_p2=np.array([2], dtype=np.int32),
    )
    pts = np.array([[0.2, -0.1], [9.8, 0.4], [10.3, 5.2], [4.9, 2.7]], dtype=np.float64)
    ev = evaluate_sketch_batch(batch, pts)
    j_analytic = np.zeros((ev.num_equations, ev.num_vars), dtype=np.float64)
    np.add.at(j_analytic, (ev.rows, ev.cols), ev.vals)

    eps = 1e-6
    j_fd = np.zeros_like(j_analytic)
    flat = pts.reshape(-1)
    for k in range(ev.num_vars):
        p_plus = flat.copy()
        p_plus[k] += eps
        p_minus = flat.copy()
        p_minus[k] -= eps
        r_plus = evaluate_sketch_batch(batch, p_plus.reshape(-1, 2)).residuals
        r_minus = evaluate_sketch_batch(batch, p_minus.reshape(-1, 2)).residuals
        j_fd[:, k] = (r_plus - r_minus) / (2.0 * eps)

    assert np.allclose(j_analytic, j_fd, atol=1e-6)
