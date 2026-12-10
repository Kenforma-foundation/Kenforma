"""CSC Sparse-Jacobian Levenberg-Marquardt 2D Sketch Solver with drag warm-start.

Scalable 2D geometric constraint solver targeting 1,000+ constraints using
analytic sparse Jacobian assembly in CSC format, damped Levenberg-Marquardt
normal equations, and warm-start drag updates. Uses ``scipy.sparse`` when
available with an automatic pure-NumPy Jacobi-PCG fallback.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Optional, Sequence, Tuple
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
class SketchConstraint2D:
    kind: str
    p1: int
    p2: int = -1
    p3: int = -1
    value: float = 0.0
    value2: float = 0.0
    weight: float = 1.0


@dataclass(frozen=True)
class SparseSolveResult:
    converged: bool
    iterations: int
    residual_norm: float
    max_error: float
    positions: np.ndarray  # (N_pts, 2) float64
    num_constraints: int
    nnz_jacobian: int
    used_scipy: bool


def _assemble_residual_and_triplets(
    x: np.ndarray,
    constraints: Sequence[SketchConstraint2D],
) -> Tuple[np.ndarray, List[int], List[int], List[float], int]:
    rows: List[int] = []
    cols: List[int] = []
    vals: List[float] = []
    res: List[float] = []
    r_idx = 0

    for c in constraints:
        w = float(c.weight)
        k = c.kind
        i1 = 2 * c.p1
        if k == "fix_x":
            res.append(w * (x[i1] - c.value))
            rows.append(r_idx)
            cols.append(i1)
            vals.append(w)
            r_idx += 1
        elif k == "fix_y":
            res.append(w * (x[i1 + 1] - c.value))
            rows.append(r_idx)
            cols.append(i1 + 1)
            vals.append(w)
            r_idx += 1
        elif k == "drag_point":
            res.append(w * (x[i1] - c.value))
            rows.append(r_idx)
            cols.append(i1)
            vals.append(w)
            r_idx += 1
            res.append(w * (x[i1 + 1] - c.value2))
            rows.append(r_idx)
            cols.append(i1 + 1)
            vals.append(w)
            r_idx += 1
        elif k == "horizontal":
            i2 = 2 * c.p2
            res.append(w * (x[i2 + 1] - x[i1 + 1]))
            rows.extend((r_idx, r_idx))
            cols.extend((i1 + 1, i2 + 1))
            vals.extend((-w, w))
            r_idx += 1
        elif k == "vertical":
            i2 = 2 * c.p2
            res.append(w * (x[i2] - x[i1]))
            rows.extend((r_idx, r_idx))
            cols.extend((i1, i2))
            vals.extend((-w, w))
            r_idx += 1
        elif k == "coincident":
            i2 = 2 * c.p2
            res.append(w * (x[i2] - x[i1]))
            rows.extend((r_idx, r_idx))
            cols.extend((i1, i2))
            vals.extend((-w, w))
            r_idx += 1
            res.append(w * (x[i2 + 1] - x[i1 + 1]))
            rows.extend((r_idx, r_idx))
            cols.extend((i1 + 1, i2 + 1))
            vals.extend((-w, w))
            r_idx += 1
        elif k == "distance":
            i2 = 2 * c.p2
            dx = x[i2] - x[i1]
            dy = x[i2 + 1] - x[i1 + 1]
            dist = math.hypot(dx, dy)
            safe_d = dist if dist > 1e-12 else 1e-12
            gx = w * (dx / safe_d)
            gy = w * (dy / safe_d)
            res.append(w * (dist - c.value))
            rows.extend((r_idx, r_idx, r_idx, r_idx))
            cols.extend((i1, i1 + 1, i2, i2 + 1))
            vals.extend((-gx, -gy, gx, gy))
            r_idx += 1
        elif k == "midpoint":
            i2 = 2 * c.p2
            i3 = 2 * c.p3
            res.append(w * (x[i1] - 0.5 * (x[i2] + x[i3])))
            rows.extend((r_idx, r_idx, r_idx))
            cols.extend((i1, i2, i3))
            vals.extend((w, -0.5 * w, -0.5 * w))
            r_idx += 1
            res.append(w * (x[i1 + 1] - 0.5 * (x[i2 + 1] + x[i3 + 1])))
            rows.extend((r_idx, r_idx, r_idx))
            cols.extend((i1 + 1, i2 + 1, i3 + 1))
            vals.extend((w, -0.5 * w, -0.5 * w))
            r_idx += 1
        else:
            raise ValueError(f"Unsupported constraint kind {k!r}")

    return np.asarray(res, dtype=np.float64), rows, cols, vals, r_idx


def _solve_normal_eq_numpy(
    m: int,
    n: int,
    rows: Sequence[int],
    cols: Sequence[int],
    vals: Sequence[float],
    res: np.ndarray,
    damping: float,
) -> np.ndarray:
    """Pure-NumPy Jacobi-preconditioned CG on (J^T J + lambda D) dx = -J^T r."""
    r_arr = np.asarray(rows, dtype=np.int32)
    c_arr = np.asarray(cols, dtype=np.int32)
    v_arr = np.asarray(vals, dtype=np.float64)

    diag = np.zeros((n,), dtype=np.float64)
    np.add.at(diag, c_arr, v_arr * v_arr)
    damp_diag = damping * np.maximum(diag, 1e-6)
    inv_m = 1.0 / np.maximum(diag + damp_diag, 1e-12)

    # b = -J^T r
    b = np.zeros((n,), dtype=np.float64)
    np.add.at(b, c_arr, -v_arr * res[r_arr])

    def _matvec(p: np.ndarray) -> np.ndarray:
        jp = np.zeros((m,), dtype=np.float64)
        np.add.at(jp, r_arr, v_arr * p[c_arr])
        out = damp_diag * p
        np.add.at(out, c_arr, v_arr * jp[r_arr])
        return out

    dx = np.zeros((n,), dtype=np.float64)
    r_cg = b.copy()
    z_cg = inv_m * r_cg
    p_cg = z_cg.copy()
    rz = float(np.dot(r_cg, z_cg))
    tol = 1e-10 * max(1.0, float(np.linalg.norm(b)))
    for _ in range(min(n + 10, 400)):
        if float(np.linalg.norm(r_cg)) <= tol:
            break
        ap = _matvec(p_cg)
        denom = float(np.dot(p_cg, ap))
        if denom <= 1e-24:
            break
        alpha = rz / denom
        dx += alpha * p_cg
        r_cg -= alpha * ap
        z_cg = inv_m * r_cg
        rz_new = float(np.dot(r_cg, z_cg))
        p_cg = z_cg + (rz_new / max(rz, 1e-24)) * p_cg
        rz = rz_new
    return dx


def _solve_step(
    m: int,
    n: int,
    rows: Sequence[int],
    cols: Sequence[int],
    vals: Sequence[float],
    res: np.ndarray,
    damping: float,
    force_numpy: bool = False,
) -> Tuple[np.ndarray, bool]:
    if _HAS_SCIPY and not force_numpy:
        j_csc = _sp.csc_matrix((vals, (rows, cols)), shape=(m, n), dtype=np.float64)
        jtj = (j_csc.T @ j_csc).tocsc()
        diag = np.maximum(jtj.diagonal(), 1e-6)
        lhs = jtj + _sp.diags(damping * diag, format="csc")
        rhs = -(j_csc.T @ res)
        dx = np.asarray(_spsolve(lhs, rhs), dtype=np.float64)
        return dx, True
    return _solve_normal_eq_numpy(m, n, rows, cols, vals, res, damping), False


def solve_sparse_sketch_lm(
    initial_positions: np.ndarray,
    constraints: Sequence[SketchConstraint2D],
    *,
    max_iterations: int = 50,
    tol: float = 1e-7,
    initial_damping: float = 1e-4,
    warm_start: Optional[np.ndarray] = None,
    force_numpy: bool = False,
) -> SparseSolveResult:
    """Solve 2D sketch constraints via CSC sparse Levenberg-Marquardt."""
    pts = np.asarray(warm_start if warm_start is not None else initial_positions, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 2 or pts.shape[0] < 1:
        raise ValueError(f"positions must have shape (N, 2) with N >= 1, got {pts.shape}")
    if not constraints:
        return SparseSolveResult(True, 0, 0.0, 0.0, pts.copy(), 0, 0, _HAS_SCIPY and not force_numpy)

    n_pts = pts.shape[0]
    n_vars = 2 * n_pts
    x = pts.reshape(-1).copy()
    lam = float(initial_damping)
    used_scipy = False
    nnz = 0
    iters = 0

    res, rows, cols, vals, m = _assemble_residual_and_triplets(x, constraints)
    nnz = len(vals)
    cost = 0.5 * float(np.dot(res, res))

    for it in range(1, max_iterations + 1):
        max_err = float(np.max(np.abs(res))) if res.size else 0.0
        if max_err <= tol:
            return SparseSolveResult(True, iters, float(np.linalg.norm(res)), max_err, x.reshape(n_pts, 2), m, nnz, used_scipy)

        dx, used_scipy = _solve_step(m, n_vars, rows, cols, vals, res, lam, force_numpy=force_numpy)
        if not np.all(np.isfinite(dx)):
            lam = min(lam * 10.0, 1e8)
            continue

        x_trial = x + dx
        res_t, rows_t, cols_t, vals_t, m_t = _assemble_residual_and_triplets(x_trial, constraints)
        cost_t = 0.5 * float(np.dot(res_t, res_t))
        iters = it

        if cost_t <= cost:
            x, res, rows, cols, vals, m = x_trial, res_t, rows_t, cols_t, vals_t, m_t
            cost = cost_t
            nnz = len(vals)
            lam = max(lam * 0.3, 1e-10)
            if float(np.linalg.norm(dx)) <= tol * 1e-2 and float(np.max(np.abs(res))) <= tol:
                break
        else:
            lam = min(lam * 5.0, 1e8)

    max_err = float(np.max(np.abs(res))) if res.size else 0.0
    return SparseSolveResult(
        converged=(max_err <= tol),
        iterations=iters,
        residual_norm=float(np.linalg.norm(res)),
        max_error=max_err,
        positions=x.reshape(n_pts, 2),
        num_constraints=m,
        nnz_jacobian=nnz,
        used_scipy=used_scipy,
    )
