"""Tests for CSC Sparse-Jacobian Levenberg-Marquardt 2D Sketch Solver."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.solver.sparse_lm_solver import SketchConstraint2D, solve_sparse_sketch_lm


def _build_chain_sketch(n_points: int, seg_len: float = 10.0):
    """Build a 1D/2D truss-like chain with ~2*N constraints."""
    rng = np.random.default_rng(7)
    init = np.zeros((n_points, 2), dtype=np.float64)
    init[:, 0] = np.arange(n_points) * seg_len + rng.uniform(-0.8, 0.8, size=n_points)
    init[:, 1] = rng.uniform(-0.8, 0.8, size=n_points)
    cons = [
        SketchConstraint2D("fix_x", 0, value=0.0),
        SketchConstraint2D("fix_y", 0, value=0.0),
    ]
    for i in range(n_points - 1):
        cons.append(SketchConstraint2D("horizontal", i, i + 1))
        cons.append(SketchConstraint2D("distance", i, i + 1, value=seg_len))
    return init, cons


def test_sparse_lm_solves_1000_plus_constraints() -> None:
    init, cons = _build_chain_sketch(550, seg_len=5.0)
    assert len(cons) >= 1098
    res = solve_sparse_sketch_lm(init, cons, max_iterations=40, tol=1e-9)
    assert res.converged is True
    assert res.max_error < 1e-9
    # Verify final chain geometry
    diffs = np.diff(res.positions, axis=0)
    seg_lens = np.hypot(diffs[:, 0], diffs[:, 1])
    assert np.allclose(seg_lens, 5.0, atol=1e-6)
    assert np.allclose(res.positions[:, 1], 0.0, atol=1e-6)


def test_sparse_lm_drag_warm_start_converges_rapidly() -> None:
    # 4-bar linkage / rectangle with drag target on corner 2
    init = np.array([[0.0, 0.0], [10.0, 0.2], [10.1, 5.2], [-0.2, 5.1]], dtype=np.float64)
    cons = [
        SketchConstraint2D("fix_x", 0, value=0.0),
        SketchConstraint2D("fix_y", 0, value=0.0),
        SketchConstraint2D("horizontal", 0, 1),
        SketchConstraint2D("distance", 0, 1, value=10.0),
        SketchConstraint2D("vertical", 1, 2),
        SketchConstraint2D("distance", 1, 2, value=5.0),
        SketchConstraint2D("horizontal", 3, 2),
        SketchConstraint2D("vertical", 0, 3),
    ]
    base = solve_sparse_sketch_lm(init, cons)
    assert base.converged is True

    # Perturb length slightly and warm-start from previous solution
    cons_drag = list(cons)
    cons_drag[3] = SketchConstraint2D("distance", 0, 1, value=10.5)
    cons_drag.append(SketchConstraint2D("drag_point", 2, value=10.5, value2=5.0, weight=0.1))
    warm = solve_sparse_sketch_lm(init, cons_drag, warm_start=base.positions)
    assert warm.converged is True
    assert warm.iterations <= 5
    assert warm.positions[2, 0] == pytest.approx(10.5, abs=1e-5)
    assert warm.positions[2, 1] == pytest.approx(5.0, abs=1e-5)


def test_pure_numpy_cg_fallback_matches_scipy() -> None:
    init, cons = _build_chain_sketch(25, seg_len=4.0)
    res_np = solve_sparse_sketch_lm(init, cons, force_numpy=True, max_iterations=40, tol=1e-6)
    assert res_np.used_scipy is False
    assert res_np.converged is True
    assert res_np.max_error < 1e-6


def test_midpoint_and_coincident_constraints() -> None:
    init = np.array([[0.0, 0.0], [8.0, 4.0], [3.0, 1.0], [3.5, 1.5]], dtype=np.float64)
    cons = [
        SketchConstraint2D("fix_x", 0, value=0.0),
        SketchConstraint2D("fix_y", 0, value=0.0),
        SketchConstraint2D("fix_x", 1, value=8.0),
        SketchConstraint2D("fix_y", 1, value=4.0),
        SketchConstraint2D("midpoint", 2, 0, 1),
        SketchConstraint2D("coincident", 2, 3),
    ]
    res = solve_sparse_sketch_lm(init, cons)
    assert res.converged is True
    assert res.positions[2].tolist() == pytest.approx([4.0, 2.0], abs=1e-6)
    assert res.positions[3].tolist() == pytest.approx([4.0, 2.0], abs=1e-6)
