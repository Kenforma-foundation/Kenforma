"""Batched SoA NumPy Jacobian & Residual Evaluator for 10,000+ Constraint Sketches.

Zero-Python-inner-loop Structure-of-Arrays (SoA) vectorized evaluator for 2D
parametric sketch constraints (`fix_x`, `fix_y`, `horizontal`, `vertical`,
`coincident`, `distance`, `midpoint`), emitting flat residual vectors and COO
Jacobian triplet arrays (`rows`, `cols`, `vals`) in pure vectorized NumPy.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Tuple
import numpy as np


def _empty_i32() -> np.ndarray:
    return np.zeros((0,), dtype=np.int32)


def _empty_f64() -> np.ndarray:
    return np.zeros((0,), dtype=np.float64)


@dataclass(frozen=True)
class VectorizedSketchBatch:
    """Structure-of-Arrays (SoA) packed 2D sketch constraint batch."""

    n_points: int
    fix_x_p: np.ndarray = field(default_factory=_empty_i32)
    fix_x_val: np.ndarray = field(default_factory=_empty_f64)
    fix_y_p: np.ndarray = field(default_factory=_empty_i32)
    fix_y_val: np.ndarray = field(default_factory=_empty_f64)
    horiz_p1: np.ndarray = field(default_factory=_empty_i32)
    horiz_p2: np.ndarray = field(default_factory=_empty_i32)
    vert_p1: np.ndarray = field(default_factory=_empty_i32)
    vert_p2: np.ndarray = field(default_factory=_empty_i32)
    coinc_p1: np.ndarray = field(default_factory=_empty_i32)
    coinc_p2: np.ndarray = field(default_factory=_empty_i32)
    dist_p1: np.ndarray = field(default_factory=_empty_i32)
    dist_p2: np.ndarray = field(default_factory=_empty_i32)
    dist_val: np.ndarray = field(default_factory=_empty_f64)
    mid_pm: np.ndarray = field(default_factory=_empty_i32)
    mid_p1: np.ndarray = field(default_factory=_empty_i32)
    mid_p2: np.ndarray = field(default_factory=_empty_i32)

    @property
    def total_equations(self) -> int:
        return int(
            self.fix_x_p.size
            + self.fix_y_p.size
            + self.horiz_p1.size
            + self.vert_p1.size
            + 2 * self.coinc_p1.size
            + self.dist_p1.size
            + 2 * self.mid_pm.size
        )


@dataclass(frozen=True)
class BatchEvalResult:
    residuals: np.ndarray  # (M,) float64
    rows: np.ndarray       # (NNZ,) int32
    cols: np.ndarray       # (NNZ,) int32
    vals: np.ndarray       # (NNZ,) float64
    num_equations: int
    num_vars: int

    @property
    def residual_norm(self) -> float:
        return float(np.linalg.norm(self.residuals))

    @property
    def max_error(self) -> float:
        return float(np.max(np.abs(self.residuals))) if self.residuals.size > 0 else 0.0


def evaluate_sketch_batch(batch: VectorizedSketchBatch, positions: np.ndarray) -> BatchEvalResult:
    """Evaluate all residuals & sparse COO Jacobian triplets with zero Python loops."""
    pts = np.asarray(positions, dtype=np.float64)
    if pts.shape != (batch.n_points, 2):
        raise ValueError(f"positions must have shape ({batch.n_points}, 2), got {pts.shape}")

    x = pts[:, 0]
    y = pts[:, 1]
    res_chunks: List[np.ndarray] = []
    row_chunks: List[np.ndarray] = []
    col_chunks: List[np.ndarray] = []
    val_chunks: List[np.ndarray] = []
    r_off = 0

    def _push(res_c: np.ndarray, r_c: np.ndarray, c_c: np.ndarray, v_c: np.ndarray) -> None:
        nonlocal r_off
        res_chunks.append(res_c)
        row_chunks.append(r_c)
        col_chunks.append(c_c)
        val_chunks.append(v_c)
        r_off += int(res_c.size)

    # 1. fix_x: x[p] - val = 0
    if batch.fix_x_p.size > 0:
        n = batch.fix_x_p.size
        r_ids = np.arange(r_off, r_off + n, dtype=np.int32)
        _push(x[batch.fix_x_p] - batch.fix_x_val, r_ids, 2 * batch.fix_x_p, np.ones(n, dtype=np.float64))

    # 2. fix_y: y[p] - val = 0
    if batch.fix_y_p.size > 0:
        n = batch.fix_y_p.size
        r_ids = np.arange(r_off, r_off + n, dtype=np.int32)
        _push(y[batch.fix_y_p] - batch.fix_y_val, r_ids, 2 * batch.fix_y_p + 1, np.ones(n, dtype=np.float64))

    # 3. horizontal: y[p2] - y[p1] = 0
    if batch.horiz_p1.size > 0:
        n = batch.horiz_p1.size
        r_ids = np.arange(r_off, r_off + n, dtype=np.int32)
        _push(
            y[batch.horiz_p2] - y[batch.horiz_p1],
            np.concatenate((r_ids, r_ids)),
            np.concatenate((2 * batch.horiz_p1 + 1, 2 * batch.horiz_p2 + 1)),
            np.concatenate((-np.ones(n), np.ones(n))),
        )

    # 4. vertical: x[p2] - x[p1] = 0
    if batch.vert_p1.size > 0:
        n = batch.vert_p1.size
        r_ids = np.arange(r_off, r_off + n, dtype=np.int32)
        _push(
            x[batch.vert_p2] - x[batch.vert_p1],
            np.concatenate((r_ids, r_ids)),
            np.concatenate((2 * batch.vert_p1, 2 * batch.vert_p2)),
            np.concatenate((-np.ones(n), np.ones(n))),
        )

    # 5. coincident: x[p2]-x[p1]=0, y[p2]-y[p1]=0
    if batch.coinc_p1.size > 0:
        n = batch.coinc_p1.size
        rx = np.arange(r_off, r_off + n, dtype=np.int32)
        ry = np.arange(r_off + n, r_off + 2 * n, dtype=np.int32)
        _push(
            np.concatenate((x[batch.coinc_p2] - x[batch.coinc_p1], y[batch.coinc_p2] - y[batch.coinc_p1])),
            np.concatenate((rx, rx, ry, ry)),
            np.concatenate((2 * batch.coinc_p1, 2 * batch.coinc_p2, 2 * batch.coinc_p1 + 1, 2 * batch.coinc_p2 + 1)),
            np.concatenate((-np.ones(n), np.ones(n), -np.ones(n), np.ones(n))),
        )

    # 6. distance: hypot(x2-x1, y2-y1) - d = 0
    if batch.dist_p1.size > 0:
        n = batch.dist_p1.size
        r_ids = np.arange(r_off, r_off + n, dtype=np.int32)
        dx = x[batch.dist_p2] - x[batch.dist_p1]
        dy = y[batch.dist_p2] - y[batch.dist_p1]
        d = np.hypot(dx, dy)
        safe_d = np.where(d > 1e-12, d, 1e-12)
        gx = dx / safe_d
        gy = dy / safe_d
        _push(
            d - batch.dist_val,
            np.concatenate((r_ids, r_ids, r_ids, r_ids)),
            np.concatenate((2 * batch.dist_p1, 2 * batch.dist_p1 + 1, 2 * batch.dist_p2, 2 * batch.dist_p2 + 1)),
            np.concatenate((-gx, -gy, gx, gy)),
        )

    # 7. midpoint: pm - 0.5*(p1 + p2) = 0
    if batch.mid_pm.size > 0:
        n = batch.mid_pm.size
        rx = np.arange(r_off, r_off + n, dtype=np.int32)
        ry = np.arange(r_off + n, r_off + 2 * n, dtype=np.int32)
        ones = np.ones(n, dtype=np.float64)
        half = np.full(n, -0.5, dtype=np.float64)
        _push(
            np.concatenate((x[batch.mid_pm] - 0.5 * (x[batch.mid_p1] + x[batch.mid_p2]), y[batch.mid_pm] - 0.5 * (y[batch.mid_p1] + y[batch.mid_p2]))),
            np.concatenate((rx, rx, rx, ry, ry, ry)),
            np.concatenate((2 * batch.mid_pm, 2 * batch.mid_p1, 2 * batch.mid_p2, 2 * batch.mid_pm + 1, 2 * batch.mid_p1 + 1, 2 * batch.mid_p2 + 1)),
            np.concatenate((ones, half, half, ones, half, half)),
        )

    if not res_chunks:
        empty_f = np.zeros((0,), dtype=np.float64)
        empty_i = np.zeros((0,), dtype=np.int32)
        return BatchEvalResult(empty_f, empty_i, empty_i, empty_f, 0, 2 * batch.n_points)

    return BatchEvalResult(
        residuals=np.concatenate(res_chunks),
        rows=np.concatenate(row_chunks).astype(np.int32),
        cols=np.concatenate(col_chunks).astype(np.int32),
        vals=np.concatenate(val_chunks),
        num_equations=r_off,
        num_vars=2 * batch.n_points,
    )


def compute_jtj_diagonal_and_gradient(ev: BatchEvalResult) -> Tuple[np.ndarray, np.ndarray]:
    """Compute diagonal of J^T J and negative gradient -J^T r via vectorized add.at."""
    diag = np.zeros((ev.num_vars,), dtype=np.float64)
    grad = np.zeros((ev.num_vars,), dtype=np.float64)
    if ev.rows.size > 0:
        np.add.at(diag, ev.cols, ev.vals * ev.vals)
        np.add.at(grad, ev.cols, -ev.vals * ev.residuals[ev.rows])
    return diag, grad
