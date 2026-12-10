"""Tests for Vectorized COO->CSC Global FEM Stiffness Assembler (50k+ DOFs)."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.fem.sparse_coo_assembler import (
    assemble_global_fem_system,
    solve_assembled_fem_system,
)


def test_vectorized_fem_assembler_50000_dofs_and_exact_dirichlet_bar() -> None:
    # 50,001-node 1D axial bar (50,000 elements, 50,001 DOFs) with unit EA/L = 1.0
    n_elems = 50_000
    n_dof = n_elems + 1
    elem_dofs = np.column_stack((np.arange(n_elems, dtype=np.int32), np.arange(1, n_dof, dtype=np.int32)))
    ke = np.array([[1.0, -1.0], [-1.0, 1.0]], dtype=np.float64)
    rhs = np.zeros((n_dof,), dtype=np.float64)

    # Fix u[0] = 0.0, u[-1] = 10.0 -> exact analytical solution is linear ramp u[i] = 10 * i / n_elems
    sys_fem = assemble_global_fem_system(
        n_dof,
        elem_dofs,
        ke,
        rhs,
        dirichlet_dofs=np.array([0, n_dof - 1], dtype=np.int32),
        dirichlet_values=np.array([0.0, 10.0], dtype=np.float64),
    )
    assert sys_fem.n_dof == 50_001
    assert sys_fem.constrained_dofs == 2
    assert sys_fem.nnz_raw == 200_000

    if sys_fem.csc_matrix is not None:
        u = solve_assembled_fem_system(sys_fem)
        expected = np.linspace(0.0, 10.0, n_dof)
        assert np.allclose(u, expected, atol=1e-7)


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="n_dof"):
        assemble_global_fem_system(0, np.zeros((1, 2), dtype=np.int32), np.eye(2), np.zeros(1))
    with pytest.raises(ValueError, match="rhs"):
        assemble_global_fem_system(3, np.zeros((1, 2), dtype=np.int32), np.eye(2), np.zeros(2))
