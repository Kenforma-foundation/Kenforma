"""Vectorized COO->CSC Global FEM Stiffness Assembler & Dirichlet Elimination.

Zero-Python-element-loop NumPy/SciPy global stiffness matrix assembler targeting
50,000+ DOFs:
- Scatters ``(E, d, d)`` element stiffness matrices + ``(E, d)`` DOF connectivity
  into flat COO triplets in a single vectorized broadcast.
- Applies exact symmetric Dirichlet boundary-condition elimination (lifting
  prescribed DOF values into RHS, zeroing constrained rows/columns, and setting
  unit diagonal entries) without dense matrices.
- Builds a coalesced ``scipy.sparse.csc_matrix`` when SciPy is installed, or a
  lightweight pure-NumPy COO/CSR bundle otherwise.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Tuple
import numpy as np

try:
    from scipy import sparse as _sp
    from scipy.sparse.linalg import spsolve as _spsolve
    _HAS_SCIPY = True
except Exception:
    _sp = None
    _spsolve = None
    _HAS_SCIPY = False


@dataclass(frozen=True)
class AssembledFemSystem:
    n_dof: int
    rows: np.ndarray            # (NNZ,) int32
    cols: np.ndarray            # (NNZ,) int32
    vals: np.ndarray            # (NNZ,) float64
    rhs: np.ndarray             # (n_dof,) float64
    csc_matrix: Optional[Any]   # scipy.sparse.csc_matrix if SciPy available
    nnz_raw: int
    nnz_csc: int
    constrained_dofs: int


def assemble_coo_triplets_vectorized(
    elem_dofs: np.ndarray,
    elem_ke: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized scatter of ``(E, d, d)`` element matrices into flat COO arrays."""
    dofs = np.asarray(elem_dofs, dtype=np.int32)
    ke = np.asarray(elem_ke, dtype=np.float64)
    if dofs.ndim != 2:
        raise ValueError(f"elem_dofs must have shape (E, d), got {dofs.shape}")
    e_cnt, d = dofs.shape
    if ke.shape == (d, d):
        # Broadcast uniform element stiffness matrix across all E elements
        ke_all = np.broadcast_to(ke[None, :, :], (e_cnt, d, d))
    elif ke.shape == (e_cnt, d, d):
        ke_all = ke
    else:
        raise ValueError(f"elem_ke must have shape ({e_cnt}, {d}, {d}) or ({d}, {d}), got {ke.shape}")

    rows = np.broadcast_to(dofs[:, :, None], (e_cnt, d, d)).reshape(-1).copy()
    cols = np.broadcast_to(dofs[:, None, :], (e_cnt, d, d)).reshape(-1).copy()
    vals = ke_all.reshape(-1).copy()
    return rows, cols, vals


def assemble_global_fem_system(
    n_dof: int,
    elem_dofs: np.ndarray,
    elem_ke: np.ndarray,
    rhs: np.ndarray,
    *,
    dirichlet_dofs: Optional[np.ndarray] = None,
    dirichlet_values: Optional[np.ndarray] = None,
) -> AssembledFemSystem:
    """Assemble global stiffness matrix & apply exact symmetric Dirichlet elimination."""
    if n_dof < 1:
        raise ValueError("n_dof must be >= 1")
    f = np.asarray(rhs, dtype=np.float64).copy()
    if f.shape != (n_dof,):
        raise ValueError(f"rhs must have shape ({n_dof},), got {f.shape}")

    rows, cols, vals = assemble_coo_triplets_vectorized(elem_dofs, elem_ke)
    nnz_raw = int(vals.size)

    n_bc = 0
    if dirichlet_dofs is not None and len(dirichlet_dofs) > 0:
        bc_idx = np.asarray(dirichlet_dofs, dtype=np.int32).reshape(-1)
        bc_val = (
            np.zeros((bc_idx.size,), dtype=np.float64)
            if dirichlet_values is None
            else np.asarray(dirichlet_values, dtype=np.float64).reshape(-1)
        )
        if bc_val.shape != bc_idx.shape:
            raise ValueError("dirichlet_values must match dirichlet_dofs length")
        n_bc = int(bc_idx.size)

        is_bc = np.zeros((n_dof,), dtype=bool)
        is_bc[bc_idx] = True
        u_bc = np.zeros((n_dof,), dtype=np.float64)
        u_bc[bc_idx] = bc_val

        # Lift K_free_bc * u_bc into RHS for free rows
        row_bc = is_bc[rows]
        col_bc = is_bc[cols]
        lift_mask = (~row_bc) & col_bc
        if np.any(lift_mask):
            np.add.at(f, rows[lift_mask], -vals[lift_mask] * u_bc[cols[lift_mask]])

        # Drop all entries touching constrained rows or columns, then append unit diagonal
        keep = (~row_bc) & (~col_bc)
        rows = np.concatenate((rows[keep], bc_idx))
        cols = np.concatenate((cols[keep], bc_idx))
        vals = np.concatenate((vals[keep], np.ones((n_bc,), dtype=np.float64)))
        f[bc_idx] = bc_val

    if _HAS_SCIPY:
        csc = _sp.coo_matrix((vals, (rows, cols)), shape=(n_dof, n_dof), dtype=np.float64).tocsc()
        nnz_csc = int(csc.nnz)
    else:
        csc = None
        nnz_csc = int(vals.size)

    return AssembledFemSystem(n_dof, rows, cols, vals, f, csc, nnz_raw, nnz_csc, n_bc)


def solve_assembled_fem_system(system: AssembledFemSystem) -> np.ndarray:
    """Solve assembled CSC FEM system ``K u = f`` (requires SciPy)."""
    if system.csc_matrix is None or _spsolve is None:
        raise ImportError("SciPy is required for direct CSC sparse solve")
    return np.asarray(_spsolve(system.csc_matrix, system.rhs), dtype=np.float64)
