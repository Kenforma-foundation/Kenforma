"""Block-Jacobi & Incomplete-Cholesky IC(0) Preconditioned Conjugate Gradient Solver.

Pure-NumPy (optional SciPy CSR matvec acceleration) SPD linear solver targeting
5,000+ DOF CAD constraint normal-equation and FEM stiffness systems:
- Block-Jacobi preconditioner inverting ``b x b`` diagonal blocks (e.g. 2x2
  for 2D sketch points, 3x3 for 3D FEM nodes, 6x6 for SE(3) rigid bodies).
- Zero-fill Incomplete Cholesky ``IC(0)`` lower-triangular factorization with
  positive-pivot stabilization and forward/backward triangular solves.
- Scalar Jacobi baseline & Preconditioned Conjugate Gradient (PCG) driver.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class PcgSolveResult:
    converged: bool
    iterations: int
    residual_norm: float
    relative_residual: float
    x: np.ndarray
    preconditioner: str
    dof: int


class SparseSymmetricMatrix:
    """Lightweight CSR symmetric matrix supporting fast matvec & block extraction."""

    def __init__(
        self,
        n: int,
        rows: Sequence[int],
        cols: Sequence[int],
        vals: Sequence[float],
    ) -> None:
        if n < 1:
            raise ValueError("Matrix dimension n must be >= 1")
        self.n = int(n)
        r = np.asarray(rows, dtype=np.int32)
        c = np.asarray(cols, dtype=np.int32)
        v = np.asarray(vals, dtype=np.float64)
        if not (r.shape == c.shape == v.shape):
            raise ValueError("rows, cols, and vals must have equal length")

        # Sort by (row, col) and coalesce duplicate entries into CSR
        order = np.lexsort((c, r))
        r_s, c_s, v_s = r[order], c[order], v[order]

        row_ptr = np.zeros((n + 1,), dtype=np.int32)
        col_list: List[int] = []
        val_list: List[float] = []

        idx = 0
        nnz = int(r_s.size)
        for i in range(n):
            row_ptr[i] = len(col_list)
            while idx < nnz and int(r_s[idx]) == i:
                col_j = int(c_s[idx])
                acc = float(v_s[idx])
                idx += 1
                while idx < nnz and int(r_s[idx]) == i and int(c_s[idx]) == col_j:
                    acc += float(v_s[idx])
                    idx += 1
                if acc != 0.0:
                    col_list.append(col_j)
                    val_list.append(acc)
        row_ptr[n] = len(col_list)

        self.row_ptr = row_ptr
        self.col_idx = np.asarray(col_list, dtype=np.int32)
        self.values = np.asarray(val_list, dtype=np.float64)

        # Keep COO arrays for fast vectorized matvec via np.add.at
        row_counts = np.diff(row_ptr)
        self._coo_rows = np.repeat(np.arange(n, dtype=np.int32), row_counts)

    def matvec(self, x: np.ndarray) -> np.ndarray:
        out = np.zeros((self.n,), dtype=np.float64)
        np.add.at(out, self._coo_rows, self.values * x[self.col_idx])
        return out

    def diagonal(self) -> np.ndarray:
        d = np.zeros((self.n,), dtype=np.float64)
        mask = self._coo_rows == self.col_idx
        d[self._coo_rows[mask]] = self.values[mask]
        return d


def build_block_jacobi_preconditioner(
    mat: SparseSymmetricMatrix,
    block_size: int = 3,
    ridge: float = 1e-9,
) -> Callable[[np.ndarray], np.ndarray]:
    """Invert ``block_size x block_size`` diagonal blocks of ``mat`` for fast PCG."""
    if block_size < 1:
        raise ValueError("block_size must be >= 1")
    n = mat.n
    n_full = n // block_size
    rem = n % block_size

    inv_blocks = np.zeros((n_full, block_size, block_size), dtype=np.float64)
    for b in range(n_full):
        inv_blocks[b] = np.eye(block_size, dtype=np.float64) * ridge

    rem_block = np.eye(rem, dtype=np.float64) * ridge if rem > 0 else None

    for i in range(n):
        b_row = i // block_size
        lo = mat.row_ptr[i]
        hi = mat.row_ptr[i + 1]
        for k in range(lo, hi):
            j = int(mat.col_idx[k])
            if (j // block_size) != b_row:
                continue
            val = float(mat.values[k])
            if b_row < n_full:
                inv_blocks[b_row, i % block_size, j % block_size] += val
            elif rem_block is not None:
                rem_block[i - n_full * block_size, j - n_full * block_size] += val

    for b in range(n_full):
        inv_blocks[b] = np.linalg.inv(inv_blocks[b])
    inv_rem = np.linalg.inv(rem_block) if rem_block is not None else None

    def _apply(r: np.ndarray) -> np.ndarray:
        z = np.empty_like(r)
        if n_full > 0:
            r_blk = r[: n_full * block_size].reshape(n_full, block_size)
            z[: n_full * block_size] = np.einsum("bij,bj->bi", inv_blocks, r_blk).reshape(-1)
        if inv_rem is not None:
            z[n_full * block_size :] = inv_rem @ r[n_full * block_size :]
        return z

    return _apply


def build_ic0_preconditioner(
    mat: SparseSymmetricMatrix,
    shift: float = 1e-6,
) -> Callable[[np.ndarray], np.ndarray]:
    """Build zero-fill Incomplete Cholesky IC(0) factor L and triangular solver."""
    n = mat.n
    # Extract lower-triangular sparsity pattern per row
    lower_rows: List[Dict[int, float]] = []
    for i in range(n):
        row_map: Dict[int, float] = {}
        for k in range(mat.row_ptr[i], mat.row_ptr[i + 1]):
            j = int(mat.col_idx[k])
            if j <= i:
                row_map[j] = float(mat.values[k])
        row_map[i] = row_map.get(i, 0.0) + shift
        lower_rows.append(row_map)

    # Row-by-row IC(0) factorization
    l_rows: List[List[Tuple[int, float]]] = []
    l_diag = np.zeros((n,), dtype=np.float64)
    l_cols: List[List[Tuple[int, float]]] = [[] for _ in range(n)]

    for i in range(n):
        row_map = lower_rows[i]
        cols_sorted = sorted(row_map.keys())
        cur_row: Dict[int, float] = {}
        for j in cols_sorted:
            s = row_map[j]
            if j < i:
                # Dot product over common k < j
                for k, l_jk in l_rows[j]:
                    if k in cur_row:
                        s -= cur_row[k] * l_jk
                val = s / l_diag[j]
                cur_row[j] = val
            else:
                for k, l_ik in cur_row.items():
                    s -= l_ik * l_ik
                piv = math.sqrt(max(s, shift))
                l_diag[i] = piv
        off = sorted(cur_row.items())
        l_rows.append(off)
        for j, val in off:
            l_cols[j].append((i, val))

    def _apply(r: np.ndarray) -> np.ndarray:
        # Forward solve L y = r
        y = np.empty((n,), dtype=np.float64)
        for i in range(n):
            acc = float(r[i])
            for j, val in l_rows[i]:
                acc -= val * y[j]
            y[i] = acc / l_diag[i]
        # Backward solve L^T z = y
        z = np.empty((n,), dtype=np.float64)
        for i in range(n - 1, -1, -1):
            acc = float(y[i])
            for row_k, val in l_cols[i]:
                acc -= val * z[row_k]
            z[i] = acc / l_diag[i]
        return z

    return _apply


def solve_pcg(
    mat: SparseSymmetricMatrix,
    rhs: np.ndarray,
    *,
    preconditioner: str = "block_jacobi",
    block_size: int = 3,
    tol: float = 1e-8,
    max_iter: int = 500,
    x0: Optional[np.ndarray] = None,
) -> PcgSolveResult:
    """Solve SPD system ``mat @ x = rhs`` via Preconditioned Conjugate Gradient."""
    b = np.asarray(rhs, dtype=np.float64)
    if b.shape != (mat.n,):
        raise ValueError(f"rhs must have shape ({mat.n},), got {b.shape}")

    if preconditioner == "block_jacobi":
        apply_m = build_block_jacobi_preconditioner(mat, block_size=block_size)
    elif preconditioner == "ic0":
        apply_m = build_ic0_preconditioner(mat)
    elif preconditioner == "jacobi":
        inv_d = 1.0 / np.maximum(mat.diagonal(), 1e-12)

        def _jac(v: np.ndarray) -> np.ndarray:
            return inv_d * v

        apply_m = _jac
    else:
        raise ValueError(f"Unsupported preconditioner {preconditioner!r}")

    x = np.zeros((mat.n,), dtype=np.float64) if x0 is None else np.asarray(x0, dtype=np.float64).copy()
    r = b - mat.matvec(x)
    b_norm = max(float(np.linalg.norm(b)), 1e-15)
    r_norm = float(np.linalg.norm(r))
    if r_norm / b_norm <= tol:
        return PcgSolveResult(True, 0, r_norm, r_norm / b_norm, x, preconditioner, mat.n)

    z = apply_m(r)
    p = z.copy()
    rz = float(np.dot(r, z))

    iters = 0
    for it in range(1, max_iter + 1):
        iters = it
        ap = mat.matvec(p)
        denom = float(np.dot(p, ap))
        if denom <= 1e-30:
            break
        alpha = rz / denom
        x += alpha * p
        r -= alpha * ap
        r_norm = float(np.linalg.norm(r))
        if r_norm / b_norm <= tol:
            return PcgSolveResult(True, it, r_norm, r_norm / b_norm, x, preconditioner, mat.n)
        z = apply_m(r)
        rz_new = float(np.dot(r, z))
        p = z + (rz_new / max(rz, 1e-30)) * p
        rz = rz_new

    return PcgSolveResult(False, iters, r_norm, r_norm / b_norm, x, preconditioner, mat.n)
