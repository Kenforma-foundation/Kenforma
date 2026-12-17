"""Thin FEM stiffness solver bridge backed by GPU Jacobi-PCG with NumPy fallback.

Accepts dense ``(N, N)`` stiffness matrices, COO triplets ``(rows, cols, vals, n_dof)``,
or ``scipy.sparse`` matrices, applies Dirichlet boundary conditions cleanly, and
dispatches to ``kenforma.gpu._cuda_engineering_kernels.gpu_pcg_solve``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Sequence, Tuple, Union

import numpy as np

from kenforma.gpu._cuda_engineering_kernels import gpu_pcg_solve

StiffnessInput = Union[
    np.ndarray,
    Tuple[np.ndarray, np.ndarray, np.ndarray, int],
    Any,
]


@dataclass(frozen=True)
class FemGpuSolveResult:
    """Structured FEM linear static solve result from GPU/CPU Jacobi-PCG."""

    displacements: np.ndarray
    residual_norm: float
    relative_residual: float
    iterations: int
    converged: bool
    backend: str
    device: str
    n_dof: int

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["displacements"] = self.displacements.tolist()
        return d


def _to_coo_and_diag(
    stiffness_matrix: StiffnessInput,
    fixed_dofs: Sequence[int],
    rhs: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    fixed_set = {int(i) for i in fixed_dofs}
    f_mod = np.asarray(rhs, dtype=np.float64).copy()
    n_dof = f_mod.shape[0]

    if isinstance(stiffness_matrix, tuple) and len(stiffness_matrix) == 4:
        rows_raw, cols_raw, vals_raw, n_from_coo = stiffness_matrix
        if int(n_from_coo) != n_dof:
            raise ValueError(f"COO n_dof ({n_from_coo}) != len(force_vector) ({n_dof})")
        rows_arr = np.asarray(rows_raw, dtype=np.int32)
        cols_arr = np.asarray(cols_raw, dtype=np.int32)
        vals_arr = np.asarray(vals_raw, dtype=np.float64)
    elif hasattr(stiffness_matrix, "tocoo"):
        coo = stiffness_matrix.tocoo()
        if coo.shape != (n_dof, n_dof):
            raise ValueError(f"Sparse stiffness shape {coo.shape} != ({n_dof}, {n_dof})")
        rows_arr = np.asarray(coo.row, dtype=np.int32)
        cols_arr = np.asarray(coo.col, dtype=np.int32)
        vals_arr = np.asarray(coo.data, dtype=np.float64)
    else:
        dense = np.asarray(stiffness_matrix, dtype=np.float64)
        if dense.shape != (n_dof, n_dof):
            raise ValueError(f"Dense stiffness shape {dense.shape} != ({n_dof}, {n_dof})")
        nz_r, nz_c = np.nonzero(dense)
        rows_arr = nz_r.astype(np.int32)
        cols_arr = nz_c.astype(np.int32)
        vals_arr = dense[nz_r, nz_c].astype(np.float64)

    if fixed_set:
        fixed_mask = np.zeros((n_dof,), dtype=bool)
        for dof in fixed_set:
            if not (0 <= dof < n_dof):
                raise IndexError(f"fixed_dof {dof} out of bounds for n_dof={n_dof}")
            fixed_mask[dof] = True
            f_mod[dof] = 0.0
        keep = (~fixed_mask[rows_arr]) & (~fixed_mask[cols_arr])
        fixed_idx = np.nonzero(fixed_mask)[0].astype(np.int32)
        rows_arr = np.concatenate([rows_arr[keep], fixed_idx])
        cols_arr = np.concatenate([cols_arr[keep], fixed_idx])
        vals_arr = np.concatenate([vals_arr[keep], np.ones((fixed_idx.size,), dtype=np.float64)])

    diag = np.zeros((n_dof,), dtype=np.float64)
    diag_mask = rows_arr == cols_arr
    np.add.at(diag, rows_arr[diag_mask], vals_arr[diag_mask])
    return rows_arr, cols_arr, vals_arr, diag, f_mod


def solve_fem_stiffness_gpu(
    stiffness_matrix: StiffnessInput,
    force_vector: np.ndarray,
    *,
    fixed_dofs: Sequence[int] = (),
    max_iter: int = 300,
    tol: float = 1e-6,
    use_gpu: bool = True,
) -> FemGpuSolveResult:
    """Solve FEM linear static system ``K u = f`` with Dirichlet BCs via GPU/CPU PCG."""
    f_arr = np.asarray(force_vector, dtype=np.float64)
    if f_arr.ndim != 1 or f_arr.size == 0:
        raise ValueError(f"force_vector must be non-empty 1D array, got shape {f_arr.shape!r}")
    rows, cols, vals, diag, f_mod = _to_coo_and_diag(stiffness_matrix, fixed_dofs, f_arr)
    res = gpu_pcg_solve(rows, cols, vals, diag, f_mod, max_iter=max_iter, tol=tol, use_gpu=use_gpu)
    return FemGpuSolveResult(
        displacements=res.solution,
        residual_norm=res.residual_norm,
        relative_residual=res.relative_residual,
        iterations=res.iterations,
        converged=res.converged,
        backend=res.backend,
        device=res.device,
        n_dof=int(f_arr.size),
    )
