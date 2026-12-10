"""Tests for Block-Jacobi & IC(0) Preconditioned Conjugate Gradient Solver."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.solver.block_preconditioner import SparseSymmetricMatrix, solve_pcg


def _build_block_coupled_spd(n_blocks: int, block_size: int = 3):
    """Build a block-tridiagonal SPD matrix with strongly coupled diagonal blocks."""
    n = n_blocks * block_size
    rows = []
    cols = []
    vals = []
    # Strongly anisotropic 3x3 diagonal block
    d_blk = np.array([[20.0, 6.0, 2.0], [6.0, 18.0, 5.0], [2.0, 5.0, 15.0]], dtype=np.float64)
    c_blk = -2.0 * np.eye(block_size, dtype=np.float64)

    for b in range(n_blocks):
        base = b * block_size
        for i in range(block_size):
            for j in range(block_size):
                rows.append(base + i)
                cols.append(base + j)
                vals.append(float(d_blk[i, j]))
        if b + 1 < n_blocks:
            nxt = (b + 1) * block_size
            for i in range(block_size):
                rows.extend((base + i, nxt + i))
                cols.extend((nxt + i, base + i))
                vals.extend((float(c_blk[i, i]), float(c_blk[i, i])))
    return SparseSymmetricMatrix(n, rows, cols, vals)


def test_block_jacobi_pcg_solves_5000_plus_dof_faster_than_scalar_jacobi() -> None:
    # 1,700 blocks x 3 DOF = 5,100 DOF
    mat = _build_block_coupled_spd(1700, block_size=3)
    assert mat.n == 5100
    rng = np.random.default_rng(19)
    x_true = rng.standard_normal(mat.n)
    rhs = mat.matvec(x_true)

    res_bj = solve_pcg(mat, rhs, preconditioner="block_jacobi", block_size=3, tol=1e-8)
    res_sc = solve_pcg(mat, rhs, preconditioner="jacobi", tol=1e-8)
    assert res_bj.converged is True
    assert res_sc.converged is True
    assert res_bj.iterations < res_sc.iterations
    assert np.allclose(res_bj.x, x_true, atol=1e-6)


def test_ic0_preconditioner_converges_in_few_iterations() -> None:
    mat = _build_block_coupled_spd(150, block_size=3)
    rng = np.random.default_rng(23)
    x_true = rng.standard_normal(mat.n)
    rhs = mat.matvec(x_true)

    res_ic0 = solve_pcg(mat, rhs, preconditioner="ic0", tol=1e-8)
    res_sc = solve_pcg(mat, rhs, preconditioner="jacobi", tol=1e-8)
    assert res_ic0.converged is True
    assert res_ic0.iterations < res_sc.iterations
    assert np.allclose(res_ic0.x, x_true, atol=1e-6)


def test_validation_errors() -> None:
    mat = _build_block_coupled_spd(4, block_size=3)
    with pytest.raises(ValueError, match="Unsupported preconditioner"):
        solve_pcg(mat, np.ones(mat.n), preconditioner="bogus")
    with pytest.raises(ValueError, match="shape"):
        solve_pcg(mat, np.ones(mat.n + 1))
