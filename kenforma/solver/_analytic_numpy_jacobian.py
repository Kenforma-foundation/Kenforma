"""Direct analytic NumPy residual & Jacobian evaluator for 2D sketch constraints.

Eliminates SymPy ``subs()``/``diff()``/``lambdify()`` overhead on standard 2D
sketch constraints while matching ``ConstraintBuilder`` equations and sign
conventions to machine precision. Any unsupported constraint returns ``None``
from :func:`try_build_analytic_system` so callers fall back seamlessly to SymPy.

Zero eager SymPy, OCC, or PyQt6 imports at module load.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Any, Optional, Sequence

import numpy as np

from kenforma.sketch import (
    SketchArc,
    SketchCircle,
    SketchConstruction,
    SketchLine,
    SketchPoint,
)
from kenforma.sketch._base import measured_line_ends
from kenforma.units import Q_, meter, radian

ANALYTIC_SOLVER_ENV = 'KENFORMA_ANALYTIC_SOLVER'
_COLLINEAR_EPS2 = 1e-24  # (1e-12 m)^2 — exact match to constraints._COLLINEAR_EPS2
_TRIVIAL_TOL = 1e-15


def analytic_solver_enabled() -> bool:
    """Return False when ``KENFORMA_ANALYTIC_SOLVER`` disables the fast path."""
    raw = os.environ.get(ANALYTIC_SOLVER_ENV, '1').strip().lower()
    return raw not in ('0', 'false', 'no', 'off')


def _unwrap(entity: Any) -> Any:
    while isinstance(entity, SketchConstruction):
        entity = entity.underlying
    return entity


def _is_circle_like(entity: Any) -> bool:
    return isinstance(entity, (SketchCircle, SketchArc))


def _to_si_length(val: Any, sketch: Any) -> Optional[float]:
    resolve = getattr(val, 'resolve_for', None)
    if callable(resolve) and getattr(val, 'is_part_property', False):
        val = resolve('length')
    if hasattr(val, 'to'):
        return float(val.to(meter).magnitude)
    if sketch is None or not hasattr(sketch, '_units'):
        return None
    qty = sketch._units.wrap_float(float(val))
    return float(qty.to(meter).magnitude)


def _to_si_angle(val: Any, sketch: Any) -> Optional[float]:
    resolve = getattr(val, 'resolve_for', None)
    if callable(resolve) and getattr(val, 'is_part_property', False):
        val = resolve('angle')
    if hasattr(val, 'to'):
        return float(val.to(radian).magnitude)
    if sketch is None or not hasattr(sketch, '_units'):
        return None
    qty = Q_(float(val), sketch._units.angle)
    return float(qty.to(radian).magnitude)


@dataclass(frozen=True)
class _AnalyticRow:
    op: str
    idx: tuple[int, ...]
    c: tuple[float, ...]


class AnalyticConstraintSystem:
    """Compiled pure-NumPy residual & exact Jacobian evaluator."""

    def __init__(
        self,
        rows: list[_AnalyticRow],
        var_reg: Any,
        name_to_all: dict[str, int],
    ) -> None:
        self._rows = rows
        self._var_reg = var_reg
        self._name_to_all = name_to_all
        self._all_vars = list(var_reg.all_vars)
        self._free_vars = list(var_reg.free_vars)
        self._n_all = len(self._all_vars)
        self._n_free = len(self._free_vars)
        self._all_to_free = [-1] * self._n_all
        self._free_to_all = np.empty(self._n_free, dtype=np.intp)
        for col, var in enumerate(self._free_vars):
            ai = name_to_all[var.name]
            self._all_to_free[ai] = col
            self._free_to_all[col] = ai
        self._base_values = np.array(
            [float(v.value) for v in self._all_vars], dtype=np.float64,
        )

    @property
    def n_rows(self) -> int:
        return len(self._rows)

    @property
    def n_free(self) -> int:
        return self._n_free

    def _full_vec(self, x_free: Optional[np.ndarray]) -> np.ndarray:
        v = self._base_values.copy()
        if x_free is not None and self._n_free > 0:
            v[self._free_to_all] = np.asarray(x_free, dtype=np.float64)
        else:
            for i, var in enumerate(self._all_vars):
                v[i] = float(var.value)
        return v

    def eval_residuals(self, x_free: Optional[np.ndarray] = None) -> np.ndarray:
        """Evaluate the 1-D residual vector at ``x_free`` (or current ``var_reg``)."""
        r, _ = self.eval_residuals_and_jacobian(x_free, need_jacobian=False)
        return r

    def eval_residuals_and_jacobian(
        self,
        x_free: Optional[np.ndarray] = None,
        *,
        need_jacobian: bool = True,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Evaluate ``(residuals, jacobian)`` in pure float64 NumPy/math."""
        v = self._full_vec(x_free)
        m = len(self._rows)
        r = np.zeros(m, dtype=np.float64)
        J = np.zeros((m, self._n_free), dtype=np.float64) if need_jacobian else np.empty((0, 0), dtype=np.float64)
        a2f = self._all_to_free

        def add_j(row_i: int, ai: int, val: float) -> None:
            if ai >= 0:
                col = a2f[ai]
                if col >= 0:
                    J[row_i, col] += val

        for row_i, row in enumerate(self._rows):
            op = row.op
            idx = row.idx
            c = row.c
            if op == 'linear':
                val = c[0]
                for k, ai in enumerate(idx):
                    ck = c[k + 1]
                    val += ck * v[ai]
                    if need_jacobian:
                        add_j(row_i, ai, ck)
                r[row_i] = val
            elif op == 'dist2':
                ax, ay, bx, by = idx
                dx = v[bx] - v[ax]
                dy = v[by] - v[ay]
                r[row_i] = dx * dx + dy * dy - c[0]
                if need_jacobian:
                    add_j(row_i, ax, -2.0 * dx)
                    add_j(row_i, ay, -2.0 * dy)
                    add_j(row_i, bx, 2.0 * dx)
                    add_j(row_i, by, 2.0 * dy)
            elif op == 'dist2_diff':
                ax, ay, bx, by, cx, cy, dx_i, dy_i = idx
                ux = v[bx] - v[ax]
                uy = v[by] - v[ay]
                wx = v[dx_i] - v[cx]
                wy = v[dy_i] - v[cy]
                r[row_i] = (ux * ux + uy * uy) - (wx * wx + wy * wy)
                if need_jacobian:
                    add_j(row_i, ax, -2.0 * ux)
                    add_j(row_i, ay, -2.0 * uy)
                    add_j(row_i, bx, 2.0 * ux)
                    add_j(row_i, by, 2.0 * uy)
                    add_j(row_i, cx, 2.0 * wx)
                    add_j(row_i, cy, 2.0 * wy)
                    add_j(row_i, dx_i, -2.0 * wx)
                    add_j(row_i, dy_i, -2.0 * wy)
            elif op == 'dist2_minus_r2':
                px, py, cx, cy, ri = idx
                sgn = c[0]
                rv = v[ri] if ri >= 0 else c[1]
                dx = v[px] - v[cx]
                dy = v[py] - v[cy]
                r[row_i] = sgn * (dx * dx + dy * dy - rv * rv)
                if need_jacobian:
                    add_j(row_i, px, 2.0 * sgn * dx)
                    add_j(row_i, py, 2.0 * sgn * dy)
                    add_j(row_i, cx, -2.0 * sgn * dx)
                    add_j(row_i, cy, -2.0 * sgn * dy)
                    if ri >= 0:
                        add_j(row_i, ri, -2.0 * sgn * rv)
            elif op == 'cross':
                ax, ay, bx, by, cx, cy, dx_i, dy_i = idx
                ux = v[bx] - v[ax]
                uy = v[by] - v[ay]
                wx = v[dx_i] - v[cx]
                wy = v[dy_i] - v[cy]
                r[row_i] = ux * wy - uy * wx - c[0]
                if need_jacobian:
                    add_j(row_i, ax, -wy)
                    add_j(row_i, bx, wy)
                    add_j(row_i, ay, wx)
                    add_j(row_i, by, -wx)
                    add_j(row_i, cx, uy)
                    add_j(row_i, dx_i, -uy)
                    add_j(row_i, cy, -ux)
                    add_j(row_i, dy_i, ux)
            elif op == 'dot':
                ax, ay, bx, by, cx, cy, dx_i, dy_i = idx
                ux = v[bx] - v[ax]
                uy = v[by] - v[ay]
                wx = v[dx_i] - v[cx]
                wy = v[dy_i] - v[cy]
                r[row_i] = ux * wx + uy * wy - c[0]
                if need_jacobian:
                    add_j(row_i, ax, -wx)
                    add_j(row_i, bx, wx)
                    add_j(row_i, ay, -wy)
                    add_j(row_i, by, wy)
                    add_j(row_i, cx, -ux)
                    add_j(row_i, dx_i, ux)
                    add_j(row_i, cy, -uy)
                    add_j(row_i, dy_i, uy)
            elif op == 'sym_mid_on_line':
                ax, ay, bx, by, lx1, ly1, lx2, ly2 = idx
                mx = 0.5 * (v[ax] + v[bx]) - v[lx1]
                my = 0.5 * (v[ay] + v[by]) - v[ly1]
                ldx = v[lx2] - v[lx1]
                ldy = v[ly2] - v[ly1]
                r[row_i] = mx * ldy - my * ldx
                if need_jacobian:
                    add_j(row_i, ax, 0.5 * ldy)
                    add_j(row_i, bx, 0.5 * ldy)
                    add_j(row_i, ay, -0.5 * ldx)
                    add_j(row_i, by, -0.5 * ldx)
                    add_j(row_i, lx1, -ldy + my)
                    add_j(row_i, lx2, -my)
                    add_j(row_i, ly1, ldx - mx)
                    add_j(row_i, ly2, mx)
            elif op == 'collinear_dir':
                a0x, a0y, a1x, a1y, b0x, b0y, b1x, b1y = idx
                sgn = c[0]
                ux = v[a1x] - v[a0x]
                uy = v[a1y] - v[a0y]
                wx = v[b1x] - v[b0x]
                wy = v[b1y] - v[b0y]
                Y = ux * wy - uy * wx
                X = sgn * (ux * wx + uy * wy + _COLLINEAR_EPS2)
                r[row_i] = math.atan2(Y, X)
                if need_jacobian:
                    denom = X * X + Y * Y
                    if denom == 0.0:
                        J[row_i, :] = math.nan
                    else:
                        dY = X / denom
                        dX = -Y / denom
                        dux = dY * wy + dX * sgn * wx
                        duy = -dY * wx + dX * sgn * wy
                        dwx = -dY * uy + dX * sgn * ux
                        dwy = dY * ux + dX * sgn * uy
                        add_j(row_i, a1x, dux)
                        add_j(row_i, a0x, -dux)
                        add_j(row_i, a1y, duy)
                        add_j(row_i, a0y, -duy)
                        add_j(row_i, b1x, dwx)
                        add_j(row_i, b0x, -dwx)
                        add_j(row_i, b1y, dwy)
                        add_j(row_i, b0y, -dwy)
            elif op == 'collinear_dist':
                a0x, a0y, a1x, a1y, b0x, b0y = idx
                ux = v[a1x] - v[a0x]
                uy = v[a1y] - v[a0y]
                wx = v[b0x] - v[a0x]
                wy = v[b0y] - v[a0y]
                n2 = ux * ux + uy * uy + _COLLINEAR_EPS2
                n = math.sqrt(n2)
                num = ux * wy - uy * wx
                r[row_i] = num / n
                if need_jacobian:
                    inv_n = 1.0 / n
                    inv_n3 = inv_n / n2
                    dux = wy * inv_n - num * ux * inv_n3
                    duy = -wx * inv_n - num * uy * inv_n3
                    dwx = -uy * inv_n
                    dwy = ux * inv_n
                    add_j(row_i, a1x, dux)
                    add_j(row_i, a0x, -dux - dwx)
                    add_j(row_i, b0x, dwx)
                    add_j(row_i, a1y, duy)
                    add_j(row_i, a0y, -duy - dwy)
                    add_j(row_i, b0y, dwy)
            elif op == 'circle_line_tan':
                cx, cy, ax, ay, bx, by, ri, sx, sy = idx
                dx = v[bx] - v[ax]
                dy = v[by] - v[ay]
                L2 = dx * dx + dy * dy
                if L2 == 0.0:
                    r[row_i] = math.nan
                    if need_jacobian:
                        J[row_i, :] = math.nan
                    continue
                cross = (v[cx] - v[ax]) * dy - (v[cy] - v[ay]) * dx
                if sx >= 0:
                    dsx = v[sx] - v[cx]
                    dsy = v[sy] - v[cy]
                    r2 = dsx * dsx + dsy * dsy
                else:
                    rv = v[ri] if ri >= 0 else c[0]
                    r2 = rv * rv
                r[row_i] = (cross * cross) / L2 - r2
                if need_jacobian:
                    k = 2.0 * cross / L2
                    m_c = -2.0 * cross * cross / (L2 * L2)
                    ddx = k * (-(v[cy] - v[ay])) + m_c * dx
                    ddy = k * (v[cx] - v[ax]) + m_c * dy
                    add_j(row_i, cx, k * dy)
                    add_j(row_i, cy, -k * dx)
                    add_j(row_i, ax, -k * dy - ddx)
                    add_j(row_i, ay, k * dx - ddy)
                    add_j(row_i, bx, ddx)
                    add_j(row_i, by, ddy)
                    if sx >= 0:
                        add_j(row_i, sx, -2.0 * dsx)
                        add_j(row_i, sy, -2.0 * dsy)
                        add_j(row_i, cx, 2.0 * dsx)
                        add_j(row_i, cy, 2.0 * dsy)
                    elif ri >= 0:
                        add_j(row_i, ri, -2.0 * rv)
            elif op == 'arc_line_tan_rank':
                cx, cy, px, py, ax, ay, bx, by = idx
                dx = v[bx] - v[ax]
                dy = v[by] - v[ay]
                L2 = dx * dx + dy * dy
                if L2 == 0.0:
                    r[row_i] = math.nan
                    if need_jacobian:
                        J[row_i, :] = math.nan
                    continue
                L = math.sqrt(L2)
                ux = v[cx] - v[px]
                uy = v[cy] - v[py]
                dot = ux * dx + uy * dy
                r[row_i] = dot / L
                if need_jacobian:
                    inv_L = 1.0 / L
                    inv_L3 = inv_L / L2
                    dux = dx * inv_L
                    duy = dy * inv_L
                    ddx = ux * inv_L - dot * dx * inv_L3
                    ddy = uy * inv_L - dot * dy * inv_L3
                    add_j(row_i, cx, dux)
                    add_j(row_i, px, -dux)
                    add_j(row_i, cy, duy)
                    add_j(row_i, py, -duy)
                    add_j(row_i, bx, ddx)
                    add_j(row_i, ax, -ddx)
                    add_j(row_i, by, ddy)
                    add_j(row_i, ay, -ddy)
            elif op == 'circle_circle_tan':
                ax, ay, bx, by, r1i, s1x, s1y, r2i, s2x, s2y = idx
                dx = v[ax] - v[bx]
                dy = v[ay] - v[by]
                if s1x >= 0:
                    d1x, d1y = v[s1x] - v[ax], v[s1y] - v[ay]
                    r1 = math.hypot(d1x, d1y)
                else:
                    r1 = v[r1i] if r1i >= 0 else c[0]
                if s2x >= 0:
                    d2x, d2y = v[s2x] - v[bx], v[s2y] - v[by]
                    r2 = math.hypot(d2x, d2y)
                else:
                    r2 = v[r2i] if r2i >= 0 else c[1]
                rsum = r1 + r2
                r[row_i] = dx * dx + dy * dy - rsum * rsum
                if need_jacobian:
                    add_j(row_i, ax, 2.0 * dx)
                    add_j(row_i, ay, 2.0 * dy)
                    add_j(row_i, bx, -2.0 * dx)
                    add_j(row_i, by, -2.0 * dy)
                    if s1x >= 0:
                        if r1 > 0.0:
                            f1 = -2.0 * rsum / r1
                            add_j(row_i, s1x, f1 * d1x)
                            add_j(row_i, ax, -f1 * d1x)
                            add_j(row_i, s1y, f1 * d1y)
                            add_j(row_i, ay, -f1 * d1y)
                    elif r1i >= 0:
                        add_j(row_i, r1i, -2.0 * rsum)
                    if s2x >= 0:
                        if r2 > 0.0:
                            f2 = -2.0 * rsum / r2
                            add_j(row_i, s2x, f2 * d2x)
                            add_j(row_i, bx, -f2 * d2x)
                            add_j(row_i, s2y, f2 * d2y)
                            add_j(row_i, by, -f2 * d2y)
                    elif r2i >= 0:
                        add_j(row_i, r2i, -2.0 * rsum)
        return r, J

    def seed_rms(self) -> float:
        """Exact parity with ``hierarchical._seed_residual_rms``."""
        if not self._rows:
            return 0.0
        r = self.eval_residuals(None)
        acc = 0.0
        n = 0
        for val in r:
            fv = float(val)
            if not math.isfinite(fv):
                return math.inf
            if abs(fv) <= _TRIVIAL_TOL:
                continue
            acc += fv * fv
            n += 1
        return 0.0 if n == 0 else math.sqrt(acc / n)

    def pack_native_arrays(self) -> Optional[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
        """Pack rows and index maps into contiguous C-ABI arrays for ``solver_bridge``."""
        from kenforma._native.solver_bridge import pack_analytic_rows
        packed = pack_analytic_rows(self._rows)
        if packed is None:
            return None
        ops, idx, consts = packed
        return (
            ops,
            idx,
            consts,
            np.ascontiguousarray(self._base_values, dtype=np.float64),
            np.ascontiguousarray(self._free_to_all, dtype=np.int32),
            np.ascontiguousarray(self._all_to_free, dtype=np.int32),
        )

    def _solve_lm_numpy(
        self,
        x_init: np.ndarray,
        *,
        max_iter: int = 100,
        tol: float = 1e-10,
        damping_init: float = 1e-6,
    ) -> tuple[np.ndarray, float, int, bool]:
        """Pure-NumPy damped Levenberg-Marquardt fallback."""
        x = np.array(x_init, dtype=np.float64, copy=True)
        r, J = self.eval_residuals_and_jacobian(x, need_jacobian=True)
        m = r.size
        n = x.size
        cost = float(np.dot(r, r)) if m > 0 else 0.0
        rms = math.sqrt(cost / m) if m > 0 else 0.0
        lam = damping_init if damping_init > 0.0 else 1e-6
        iters = 0
        if n > 0 and m > 0 and math.isfinite(rms):
            for _ in range(max_iter):
                if rms <= tol:
                    break
                A = J.T @ J
                g = -(J.T @ r)
                diag = np.maximum(np.diag(A), 1e-8)
                accepted = False
                for _sub in range(12):
                    A_d = A.copy()
                    A_d[np.diag_indices(n)] += lam * diag
                    try:
                        dx = np.linalg.solve(A_d, g)
                    except np.linalg.LinAlgError:
                        lam = min(lam * 4.0, 1e12)
                        continue
                    if not np.isfinite(dx).all():
                        lam = min(lam * 4.0, 1e12)
                        continue
                    x_trial = x + dx
                    r_trial = self.eval_residuals(x_trial)
                    trial_cost = float(np.dot(r_trial, r_trial))
                    if math.isfinite(trial_cost) and trial_cost < cost:
                        x = x_trial
                        cost = trial_cost
                        rms = math.sqrt(cost / m)
                        lam = max(lam * 0.3, 1e-12)
                        accepted = True
                        r, J = self.eval_residuals_and_jacobian(x, need_jacobian=True)
                        iters += 1
                        if float(np.linalg.norm(dx)) <= 1e-14 * (1.0 + float(np.linalg.norm(x))):
                            return x, rms, iters, bool(math.isfinite(rms) and rms <= tol)
                        break
                    lam = min(lam * 4.0, 1e12)
                if not accepted:
                    break
        return x, rms, iters, bool(math.isfinite(rms) and rms <= tol)

    def solve_lm_fast(
        self,
        x_init: Optional[np.ndarray] = None,
        *,
        max_iter: int = 100,
        tol: float = 1e-10,
        damping_init: float = 1e-6,
        lib_path: Any = None,
    ) -> tuple[np.ndarray, float, int, bool]:
        """Solve via native C++20/OpenMP/Eigen LM kernel when available, else NumPy."""
        x0 = (
            np.asarray(x_init, dtype=np.float64)
            if x_init is not None
            else self._var_reg.initial_values()
        )
        from kenforma._native.solver_bridge import is_solver_native_available, solve_lm_native
        if is_solver_native_available(lib_path):
            packed = self.pack_native_arrays()
            if packed is not None:
                ops, idx, consts, bv, f2a, a2f = packed
                res = solve_lm_native(
                    ops, idx, consts, bv, f2a, a2f, x0,
                    max_iter=max_iter, tol=tol, damping_init=damping_init,
                    lib_path=lib_path,
                )
                if res is not None:
                    return res
        return self._solve_lm_numpy(
            x0, max_iter=max_iter, tol=tol, damping_init=damping_init,
        )

    def batch_solve_fast(
        self,
        x_init_batch: np.ndarray,
        consts_batch: Optional[np.ndarray] = None,
        *,
        max_iter: int = 100,
        tol: float = 1e-10,
        damping_init: float = 1e-6,
        lib_path: Any = None,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Solve a batch of initial guesses / parameter targets (OpenMP when available)."""
        x0_b = np.ascontiguousarray(x_init_batch, dtype=np.float64)
        n_batch = int(x0_b.shape[0])
        from kenforma._native.solver_bridge import batch_solve_lm_native, is_solver_native_available
        if is_solver_native_available(lib_path):
            packed = self.pack_native_arrays()
            if packed is not None:
                ops, idx, consts, bv, f2a, a2f = packed
                cb = consts if consts_batch is None else np.ascontiguousarray(consts_batch, dtype=np.float64)
                res = batch_solve_lm_native(
                    ops, idx, cb, bv, f2a, a2f, x0_b,
                    max_iter=max_iter, tol=tol, damping_init=damping_init,
                    lib_path=lib_path,
                )
                if res is not None:
                    return res
        # Pure-NumPy fallback
        out_x = np.empty_like(x0_b)
        out_rms = np.empty(n_batch, dtype=np.float64)
        out_iters = np.empty(n_batch, dtype=np.int32)
        out_conv = np.empty(n_batch, dtype=bool)
        orig_rows = self._rows
        try:
            for b in range(n_batch):
                if consts_batch is not None and consts_batch.ndim == 3:
                    self._rows = [
                        _AnalyticRow(r.op, r.idx, tuple(float(v) for v in consts_batch[b, k, :len(r.c)]))
                        for k, r in enumerate(orig_rows)
                    ]
                xb, rmsb, itb, cvb = self._solve_lm_numpy(
                    x0_b[b], max_iter=max_iter, tol=tol, damping_init=damping_init,
                )
                out_x[b] = xb
                out_rms[b] = rmsb
                out_iters[b] = itb
                out_conv[b] = cvb
        finally:
            self._rows = orig_rows
        return out_x, out_rms, out_iters, out_conv


class AnalyticVariationalSystem:
    """Drop-in replacement for ``VariationalSystem`` backed by analytic NumPy."""

    def __init__(
        self,
        analytic: AnalyticConstraintSystem,
        var_reg: Any,
        config: Any,
    ) -> None:
        self._analytic = analytic
        self._var_reg = var_reg
        self._config = config
        self._x0 = var_reg.initial_values()

    def analytic_residuals_and_jacobian(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return self._analytic.eval_residuals_and_jacobian(x, need_jacobian=True)

    def residual_vector(self, x: np.ndarray) -> np.ndarray:
        r = self._analytic.eval_residuals(x)
        if r.size == 0:
            return np.array([0.0], dtype=np.float64)
        return r

    def rms_residual(self, x: np.ndarray) -> float:
        r = self.residual_vector(x)
        return float(np.sqrt(np.mean(r * r))) if r.size > 0 else 0.0

    def energy(self, x: np.ndarray) -> float:
        r = self.residual_vector(x)
        e = float(np.dot(r, r))
        reg = float(self._config.regularization)
        if reg > 0.0:
            d = np.asarray(x, dtype=np.float64) - self._x0
            e += reg * float(np.dot(d, d))
        return e

    def gradient(self, x: np.ndarray) -> np.ndarray:
        x_arr = np.asarray(x, dtype=np.float64)
        r, J = self._analytic.eval_residuals_and_jacobian(x_arr, need_jacobian=True)
        if r.size == 0:
            g = np.zeros_like(x_arr)
        else:
            g = 2.0 * (J.T @ r)
        reg = float(self._config.regularization)
        if reg > 0.0:
            g = g + 2.0 * reg * (x_arr - self._x0)
        return g


def _is_derived_arc_end(sketch: Any, point: Any) -> bool:
    if sketch is None or not isinstance(point, SketchPoint):
        return False
    for arc in getattr(sketch, '_arcs', {}).values():
        if isinstance(arc, SketchArc) and not getattr(arc, 'ends_authored', False):
            if point is arc.start or point is arc.end:
                return True
    return False


def _collinear_share_an_endpoint(
    a0: SketchPoint, a1: SketchPoint, b0: SketchPoint, b1: SketchPoint,
    name_to_all: dict[str, int], sketch: Any,
) -> bool:
    a_keys = {(f'{a0.name}_x', f'{a0.name}_y'), (f'{a1.name}_x', f'{a1.name}_y')}
    if (f'{b0.name}_x', f'{b0.name}_y') in a_keys or (f'{b1.name}_x', f'{b1.name}_y') in a_keys:
        return True
    a_ends = (a0, a1)
    b_ends = (b0, b1)
    for expr in getattr(sketch, 'constraints', ()) if sketch is not None else ():
        if getattr(expr, 'kind', None) != 'coincident':
            continue
        lhs, rhs = _unwrap(expr.lhs), _unwrap(expr.rhs)
        for ap in a_ends:
            for bp in b_ends:
                if (lhs is ap and rhs is bp) or (lhs is bp and rhs is ap):
                    return True
    return False


def _arc_line_shared_end(circle: Any, line: Any, sketch: Any) -> Any:
    if not isinstance(circle, SketchArc):
        return None
    adj: dict[int, list] = {}
    for expr in getattr(sketch, 'constraints', ()) if sketch is not None else ():
        if getattr(expr, 'kind', None) in ('coincident', 'merge') and not getattr(expr, 'is_reference', False):
            a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
            if isinstance(a, SketchPoint) and isinstance(b, SketchPoint):
                adj.setdefault(id(a), []).append(b)
                adj.setdefault(id(b), []).append(a)
    line_ends = [p for p in (getattr(line, 'start', None), getattr(line, 'end', None)) if isinstance(p, SketchPoint)]
    for arc_end in (getattr(circle, 'start', None), getattr(circle, 'end', None)):
        if not isinstance(arc_end, SketchPoint):
            continue
        for lp in line_ends:
            if lp is arc_end or any(q is lp for q in adj.get(id(arc_end), ())):
                return arc_end
    return None


def _compile_expr_rows(
    expr: Any,
    name_to_all: dict[str, int],
    sketch: Any,
    emitted_derived: set[frozenset[int]],
    *,
    rank_rows: bool = False,
) -> Optional[list[_AnalyticRow]]:
    """Compile one ConstraintExpr into analytic rows, or return None if unsupported."""
    if getattr(expr, 'is_reference', False):
        return []
    if not hasattr(expr, 'lhs'):
        return None
    kind = getattr(expr, 'kind', None)

    def p_idx(pt: SketchPoint) -> Optional[tuple[int, int]]:
        xi = name_to_all.get(f'{pt.name}_x')
        yi = name_to_all.get(f'{pt.name}_y')
        if xi is None or yi is None:
            return None
        return xi, yi

    def r_idx(circ: SketchCircle) -> tuple[int, float]:
        ri = name_to_all.get(f'{circ.name}_r')
        if ri is not None:
            return ri, 0.0
        return -1, float(circ.radius)

    if kind == 'coincident' or kind == 'merge':
        if kind == 'merge':
            target = (getattr(expr, 'params', None) or {}).get('reference_xy')
            if target is not None:
                a = _unwrap(expr.lhs)
                if not isinstance(a, SketchPoint):
                    return []
                pa = p_idx(a)
                if pa is None:
                    return []
                return [
                    _AnalyticRow('linear', (pa[0],), (-float(target[0]), 1.0)),
                    _AnalyticRow('linear', (pa[1],), (-float(target[1]), 1.0)),
                ]
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        if _is_derived_arc_end(sketch, a) or _is_derived_arc_end(sketch, b):
            pair = frozenset((id(a), id(b)))
            if pair in emitted_derived:
                return []
            emitted_derived.add(pair)
        pa, pb = p_idx(a), p_idx(b)
        if pa is None or pb is None:
            return []
        return [
            _AnalyticRow('linear', (pa[0], pb[0]), (0.0, 1.0, -1.0)),
            _AnalyticRow('linear', (pa[1], pb[1]), (0.0, 1.0, -1.0)),
        ]

    if kind == 'fixed_point':
        pt = expr.lhs
        if not isinstance(pt, SketchPoint):
            return []
        pp = p_idx(pt)
        if pp is None:
            return []
        return [
            _AnalyticRow('linear', (pp[0],), (-float(pt.x), 1.0)),
            _AnalyticRow('linear', (pp[1],), (-float(pt.y), 1.0)),
        ]

    if kind == 'pierce':
        pt = _unwrap(expr.lhs)
        params = getattr(expr, 'params', None) or {}
        if not isinstance(pt, SketchPoint) or 'u' not in params or 'v' not in params:
            return []
        pp = p_idx(pt)
        if pp is None:
            return []
        return [
            _AnalyticRow('linear', (pp[0],), (-float(params['u']), 1.0)),
            _AnalyticRow('linear', (pp[1],), (-float(params['v']), 1.0)),
        ]

    if kind in ('horizontal', 'vertical'):
        line = _unwrap(expr.lhs)
        if not isinstance(line, SketchLine):
            return []
        s, e = measured_line_ends(line)
        ps, pe = p_idx(s), p_idx(e)
        if ps is None or pe is None:
            return []
        axis = 1 if kind == 'horizontal' else 0
        return [_AnalyticRow('linear', (ps[axis], pe[axis]), (0.0, 1.0, -1.0))]

    if kind == 'length':
        line = expr.lhs
        if not isinstance(line, SketchLine) or expr.rhs is None:
            return []
        target = _to_si_length(expr.rhs, sketch)
        if target is None:
            return None
        s, e = measured_line_ends(line)
        ps, pe = p_idx(s), p_idx(e)
        if ps is None or pe is None:
            return []
        return [_AnalyticRow('dist2', (ps[0], ps[1], pe[0], pe[1]), (target * target,))]

    if kind == 'distance':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)) or expr.value is None:
            return []
        target = _to_si_length(expr.value, sketch)
        if target is None:
            return None
        pa, pb = p_idx(a), p_idx(b)
        if pa is None or pb is None:
            return []
        return [_AnalyticRow('dist2', (pa[0], pa[1], pb[0], pb[1]), (target * target,))]

    if kind == 'radius':
        ent = _unwrap(expr.lhs)
        if expr.rhs is None or not _is_circle_like(ent):
            return []
        target = _to_si_length(expr.rhs, sketch)
        if target is None:
            return None
        if isinstance(ent, SketchArc):
            ps, pc = p_idx(ent.start), p_idx(ent.center)
            if ps is None or pc is None:
                return []
            return [_AnalyticRow('dist2', (pc[0], pc[1], ps[0], ps[1]), (target * target,))]
        ri, rval = r_idx(ent)
        if ri >= 0:
            return [_AnalyticRow('linear', (ri,), (-target, 1.0))]
        return [_AnalyticRow('linear', (), (rval - target,))]

    if kind == 'arc_equal_radius':
        ent = _unwrap(expr.lhs)
        if not isinstance(ent, SketchArc):
            return []
        ps, pe, pc = p_idx(ent.start), p_idx(ent.end), p_idx(ent.center)
        if ps is None or pe is None or pc is None:
            return []
        return [_AnalyticRow('dist2_diff', (pc[0], pc[1], ps[0], ps[1], pc[0], pc[1], pe[0], pe[1]), ())]

    if kind in ('arc_end_angle', 'start_angle', 'sweep_angle'):
        ent = _unwrap(expr.lhs)
        if not isinstance(ent, SketchArc):
            return []
        if kind == 'arc_end_angle':
            role = (getattr(expr, 'params', None) or {}).get('role', 'start')
            start_r = float(getattr(ent, '_start_rad', 0.0))
            sweep_r = float(getattr(ent, '_sweep_rad', 0.0))
            theta = start_r if role == 'start' else start_r + sweep_r
        elif kind == 'start_angle':
            if expr.rhs is None:
                return []
            role = 'start'
            theta = _to_si_angle(expr.rhs, sketch)
            if theta is None:
                return None
        else:
            if expr.rhs is None or sketch is None:
                return None
            role = 'end'
            start_r = float(getattr(ent, '_start_rad', 0.0))
            for item in getattr(sketch, 'constraints', ()):
                if not getattr(item, 'is_reference', False) and item.kind == 'start_angle' and item.rhs is not None and _unwrap(item.lhs) is ent:
                    sr = _to_si_angle(item.rhs, sketch)
                    if sr is None:
                        return None
                    start_r = sr
                    break
            sw = _to_si_angle(expr.rhs, sketch)
            if sw is None:
                return None
            theta = start_r + sw
        pt = ent.start if role == 'start' else ent.end
        pp, pc = p_idx(pt), p_idx(ent.center)
        if pp is None or pc is None:
            return []
        st, ct = math.sin(theta), math.cos(theta)
        return [_AnalyticRow('linear', (pp[0], pc[0], pp[1], pc[1]), (0.0, st, -st, -ct, ct))]

    if kind in ('parallel', 'perpendicular'):
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)):
            return []
        a0, a1 = measured_line_ends(a)
        b0, b1 = measured_line_ends(b)
        pa0, pa1, pb0, pb1 = p_idx(a0), p_idx(a1), p_idx(b0), p_idx(b1)
        if None in (pa0, pa1, pb0, pb1):
            return []
        op = 'cross' if kind == 'parallel' else 'dot'
        return [_AnalyticRow(op, (pa0[0], pa0[1], pa1[0], pa1[1], pb0[0], pb0[1], pb1[0], pb1[1]), (0.0,))]

    if kind == 'collinear':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)) or a is b:
            return []
        a0, a1 = measured_line_ends(a)
        b0, b1 = measured_line_ends(b)
        pa0, pa1, pb0, pb1 = p_idx(a0), p_idx(a1), p_idx(b0), p_idx(b1)
        if None in (pa0, pa1, pb0, pb1):
            return []
        dot_init = (float(a1.x) - float(a0.x)) * (float(b1.x) - float(b0.x)) + (float(a1.y) - float(a0.y)) * (float(b1.y) - float(b0.y))
        sgn = 1.0 if dot_init >= 0.0 else -1.0
        rows = [_AnalyticRow('collinear_dir', (pa0[0], pa0[1], pa1[0], pa1[1], pb0[0], pb0[1], pb1[0], pb1[1]), (sgn,))]
        if not _collinear_share_an_endpoint(a0, a1, b0, b1, name_to_all, sketch):
            rows.append(_AnalyticRow('collinear_dist', (pa0[0], pa0[1], pa1[0], pa1[1], pb0[0], pb0[1]), ()))
        return rows

    if kind == 'equal':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if isinstance(a, SketchLine) and isinstance(b, SketchLine):
            a0, a1 = measured_line_ends(a)
            b0, b1 = measured_line_ends(b)
            pa0, pa1, pb0, pb1 = p_idx(a0), p_idx(a1), p_idx(b0), p_idx(b1)
            if None in (pa0, pa1, pb0, pb1):
                return []
            return [_AnalyticRow('dist2_diff', (pa0[0], pa0[1], pa1[0], pa1[1], pb0[0], pb0[1], pb1[0], pb1[1]), ())]
        if _is_circle_like(a) and _is_circle_like(b):
            if isinstance(a, SketchArc) and isinstance(b, SketchArc):
                as_, ac, bs, bc = p_idx(a.start), p_idx(a.center), p_idx(b.start), p_idx(b.center)
                if None in (as_, ac, bs, bc):
                    return []
                return [_AnalyticRow('dist2_diff', (ac[0], ac[1], as_[0], as_[1], bc[0], bc[1], bs[0], bs[1]), ())]
            if isinstance(a, SketchArc):
                as_, ac = p_idx(a.start), p_idx(a.center)
                if as_ is None or ac is None:
                    return []
                ri, rv = r_idx(b)
                return [_AnalyticRow('dist2_minus_r2', (as_[0], as_[1], ac[0], ac[1], ri), (1.0, rv))]
            if isinstance(b, SketchArc):
                bs, bc = p_idx(b.start), p_idx(b.center)
                if bs is None or bc is None:
                    return []
                ri, rv = r_idx(a)
                return [_AnalyticRow('dist2_minus_r2', (bs[0], bs[1], bc[0], bc[1], ri), (-1.0, rv))]
            r1i, r1v = r_idx(a)
            r2i, r2v = r_idx(b)
            if r1i >= 0 and r2i >= 0:
                return [_AnalyticRow('linear', (r1i, r2i), (0.0, 1.0, -1.0))]
            if r1i >= 0:
                return [_AnalyticRow('linear', (r1i,), (-r2v, 1.0))]
            if r2i >= 0:
                return [_AnalyticRow('linear', (r2i,), (r1v, -1.0))]
            return [_AnalyticRow('linear', (), (r1v - r2v,))]
        return []

    if kind == 'midpoint':
        pt, line = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (isinstance(pt, SketchPoint) and isinstance(line, SketchLine)):
            return []
        s, e = measured_line_ends(line)
        pp, ps, pe = p_idx(pt), p_idx(s), p_idx(e)
        if None in (pp, ps, pe):
            return []
        return [
            _AnalyticRow('linear', (pp[0], ps[0], pe[0]), (0.0, 1.0, -0.5, -0.5)),
            _AnalyticRow('linear', (pp[1], ps[1], pe[1]), (0.0, 1.0, -0.5, -0.5)),
        ]

    if kind == 'concentric':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (_is_circle_like(a) and _is_circle_like(b)):
            return []
        pa, pb = p_idx(a.center), p_idx(b.center)
        if pa is None or pb is None:
            return []
        return [
            _AnalyticRow('linear', (pa[0], pb[0]), (0.0, 1.0, -1.0)),
            _AnalyticRow('linear', (pa[1], pb[1]), (0.0, 1.0, -1.0)),
        ]

    if kind == 'symmetric':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        line = _unwrap((getattr(expr, 'params', None) or {}).get('about'))
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint) and isinstance(line, SketchLine)):
            return []
        s, e = measured_line_ends(line)
        pa, pb, ps, pe = p_idx(a), p_idx(b), p_idx(s), p_idx(e)
        if None in (pa, pb, ps, pe):
            return []
        return [
            _AnalyticRow('sym_mid_on_line', (pa[0], pa[1], pb[0], pb[1], ps[0], ps[1], pe[0], pe[1]), ()),
            _AnalyticRow('dot', (pa[0], pa[1], pb[0], pb[1], ps[0], ps[1], pe[0], pe[1]), (0.0,)),
        ]

    if kind in ('horizontally_symmetric', 'vertically_symmetric'):
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        pa, pb = p_idx(a), p_idx(b)
        if pa is None or pb is None:
            return []
        if kind == 'horizontally_symmetric':
            return [
                _AnalyticRow('linear', (pa[0], pb[0]), (0.0, 1.0, 1.0)),
                _AnalyticRow('linear', (pa[1], pb[1]), (0.0, 1.0, -1.0)),
            ]
        return [
            _AnalyticRow('linear', (pa[1], pb[1]), (0.0, 1.0, 1.0)),
            _AnalyticRow('linear', (pa[0], pb[0]), (0.0, 1.0, -1.0)),
        ]

    if kind == 'on_curve':
        pt, curve = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if not isinstance(pt, SketchPoint):
            return []
        pp = p_idx(pt)
        if pp is None:
            return []
        if isinstance(curve, SketchLine):
            s, e = measured_line_ends(curve)
            ps, pe = p_idx(s), p_idx(e)
            if ps is None or pe is None:
                return []
            return [_AnalyticRow('cross', (ps[0], ps[1], pp[0], pp[1], ps[0], ps[1], pe[0], pe[1]), (0.0,))]
        if isinstance(curve, SketchCircle):
            pc = p_idx(curve.center)
            if pc is None:
                return []
            ri, rv = r_idx(curve)
            return [_AnalyticRow('dist2_minus_r2', (pp[0], pp[1], pc[0], pc[1], ri), (1.0, rv))]
        if isinstance(curve, SketchArc):
            pc, ps = p_idx(curve.center), p_idx(curve.start)
            if pc is None or ps is None:
                return []
            return [_AnalyticRow('dist2_diff', (pc[0], pc[1], pp[0], pp[1], pc[0], pc[1], ps[0], ps[1]), ())]
        return None  # SketchCurve / SketchParabola -> SymPy fallback

    if kind == 'tangent':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if _is_circle_like(a) and isinstance(b, SketchLine):
            circ, line = a, b
        elif isinstance(a, SketchLine) and _is_circle_like(b):
            circ, line = b, a
        elif _is_circle_like(a) and _is_circle_like(b):
            pa, pb = p_idx(a.center), p_idx(b.center)
            if pa is None or pb is None:
                return []
            if isinstance(a, SketchArc):
                sa = p_idx(a.start)
                if sa is None:
                    return []
                r1i, s1x, s1y, r1v = -1, sa[0], sa[1], 0.0
            else:
                r1i, r1v = r_idx(a)
                s1x, s1y = -1, -1
            if isinstance(b, SketchArc):
                sb = p_idx(b.start)
                if sb is None:
                    return []
                r2i, s2x, s2y, r2v = -1, sb[0], sb[1], 0.0
            else:
                r2i, r2v = r_idx(b)
                s2x, s2y = -1, -1
            return [_AnalyticRow('circle_circle_tan', (pa[0], pa[1], pb[0], pb[1], r1i, s1x, s1y, r2i, s2x, s2y), (r1v, r2v))]
        else:
            return None  # Conic / parabola / style spline -> SymPy fallback
        pc = p_idx(circ.center)
        s, e = measured_line_ends(line)
        ps, pe = p_idx(s), p_idx(e)
        if None in (pc, ps, pe):
            return []
        shared = _arc_line_shared_end(circ, line, sketch) if rank_rows else None
        if rank_rows and isinstance(circ, SketchArc) and shared is None and sketch is None:
            return None  # Cannot check coincident-based shared end without sketch
        if shared is not None:
            psh = p_idx(shared)
            if psh is None:
                return []
            return [_AnalyticRow('arc_line_tan_rank', (pc[0], pc[1], psh[0], psh[1], ps[0], ps[1], pe[0], pe[1]), ())]
        if isinstance(circ, SketchArc):
            sa = p_idx(circ.start)
            if sa is None:
                return []
            return [_AnalyticRow('circle_line_tan', (pc[0], pc[1], ps[0], ps[1], pe[0], pe[1], -1, sa[0], sa[1]), (0.0,))]
        ri, rv = r_idx(circ)
        return [_AnalyticRow('circle_line_tan', (pc[0], pc[1], ps[0], ps[1], pe[0], pe[1], ri, -1, -1), (rv,))]

    if kind == 'centered':
        a, b = _unwrap(expr.lhs), _unwrap(expr.rhs)
        if isinstance(a, SketchCircle) and isinstance(b, SketchCircle):
            pa, pb = p_idx(a.center), p_idx(b.center)
            if pa is None or pb is None:
                return []
            return [
                _AnalyticRow('linear', (pa[0], pb[0]), (0.0, 1.0, -1.0)),
                _AnalyticRow('linear', (pa[1], pb[1]), (0.0, 1.0, -1.0)),
            ]
        if isinstance(a, SketchLine) and isinstance(b, SketchLine):
            a0, a1 = measured_line_ends(a)
            b0, b1 = measured_line_ends(b)
            pa0, pa1, pb0, pb1 = p_idx(a0), p_idx(a1), p_idx(b0), p_idx(b1)
            if None in (pa0, pa1, pb0, pb1):
                return []
            return [
                _AnalyticRow('linear', (pa0[0], pa1[0], pb0[0], pb1[0]), (0.0, 0.5, 0.5, -0.5, -0.5)),
                _AnalyticRow('linear', (pa0[1], pa1[1], pb0[1], pb1[1]), (0.0, 0.5, 0.5, -0.5, -0.5)),
            ]
        return []

    if kind in ('block_along', 'block_across'):
        pt, org = _unwrap(expr.lhs), _unwrap(expr.rhs)
        params = getattr(expr, 'params', None) or {}
        axis = _unwrap(params.get('axis'))
        target = params.get('target')
        if not (isinstance(pt, SketchPoint) and isinstance(org, SketchPoint) and isinstance(axis, SketchPoint)) or target is None:
            return []
        pp, po, pa = p_idx(pt), p_idx(org), p_idx(axis)
        if None in (pp, po, pa):
            return []
        op = 'dot' if kind == 'block_along' else 'cross'
        return [_AnalyticRow(op, (po[0], po[1], pp[0], pp[1], po[0], po[1], pa[0], pa[1]), (float(target),))]

    return None


def try_build_analytic_system(
    constraints: Sequence[Any],
    var_reg: Any,
    sketch: Any = None,
    *,
    drop_trivial: bool = False,
    rank_rows: bool = False,
) -> Optional[AnalyticConstraintSystem]:
    """Build an :class:`AnalyticConstraintSystem` if all constraints are supported.

    Accepts ``ConstraintExpr`` objects or ``ConstraintItem`` objects (using
    ``item.expr``). Returns ``None`` if ``KENFORMA_ANALYTIC_SOLVER=0`` or if
    any constraint cannot be represented analytically (triggering seamless
    SymPy fallback).
    """
    if not analytic_solver_enabled():
        return None
    all_vars = list(var_reg.all_vars)
    name_to_all = {v.name: i for i, v in enumerate(all_vars)}
    rows: list[_AnalyticRow] = []
    emitted_derived: set[frozenset[int]] = set()
    for item in constraints:
        expr = getattr(item, 'expr', item)
        try:
            built = _compile_expr_rows(
                expr, name_to_all, sketch, emitted_derived,
                rank_rows=(rank_rows and getattr(expr, 'kind', None) == 'tangent'),
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        if built is None:
            return None
        rows.extend(built)
    sys = AnalyticConstraintSystem(rows, var_reg, name_to_all)
    if drop_trivial and rows:
        vals = sys.eval_residuals(None)
        kept = []
        for row, val in zip(rows, vals):
            all_fixed = all(all_vars[ai].fixed for ai in row.idx if ai >= 0)
            if all_fixed and math.isfinite(float(val)) and abs(float(val)) <= _TRIVIAL_TOL:
                continue
            kept.append(row)
        if len(kept) != len(rows):
            sys = AnalyticConstraintSystem(kept, var_reg, name_to_all)
    return sys


def try_evaluate_labeled_jacobian(
    pairs: Sequence[tuple],
    var_reg: Any,
    sketch: Any = None,
) -> Optional[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Fast-path for ``hierarchical._regularized_diagnosis_jacobian``.

    Groups consecutive rows sharing the same ``ConstraintExpr`` instance,
    compiles them analytically (with ``rank_rows=True`` for ``tangent``), and
    returns ``(jacobian, row_values, evaluated)`` iff the analytic row count
    matches ``len(pairs)`` and all values/derivatives are finite.
    """
    if not analytic_solver_enabled() or not pairs:
        return None
    unique_exprs: list[Any] = []
    prev_id = None
    for item in pairs:
        expr = item[0]
        eid = id(expr)
        if eid != prev_id:
            unique_exprs.append(expr)
            prev_id = eid
    sys = try_build_analytic_system(
        unique_exprs, var_reg, sketch, drop_trivial=True, rank_rows=True,
    )
    if sys is None or sys.n_rows != len(pairs):
        return None
    vals, jac = sys.eval_residuals_and_jacobian(None, need_jacobian=True)
    if not (np.isfinite(vals).all() and np.isfinite(jac).all()):
        return None
    return jac, vals, np.ones(len(pairs), dtype=bool)

