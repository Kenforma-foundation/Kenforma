"""Vectorized 3-axis Sweep-and-Prune + SIMD AABB overlap broadphase.

Finds all overlapping axis-aligned bounding box pairs among 100k+ moving boxes
using vectorized variance-axis selection, binary-search interval end bounds,
and branchless 2-axis NumPy overlap filtering (zero Python loops over boxes).
"""

from __future__ import annotations

from dataclasses import dataclass
import time

import numpy as np


@dataclass(frozen=True)
class AabbOverlapReport:
    """Deterministic broadphase AABB overlap report."""

    pairs: np.ndarray
    n_boxes: int
    sweep_axis: int
    candidate_checks: int
    overlap_count: int
    elapsed_ms: float


def choose_best_sweep_axis(aabb_min: np.ndarray, aabb_max: np.ndarray) -> int:
    """Select the coordinate axis (0=X, 1=Y, 2=Z) with maximum centroid variance."""
    lo = np.asarray(aabb_min, dtype=np.float64)
    hi = np.asarray(aabb_max, dtype=np.float64)
    if lo.shape[0] <= 1:
        return 0
    centers = 0.5 * (lo + hi)
    variances = np.var(centers, axis=0)
    return int(np.argmax(variances))


def sweep_and_prune_aabb_overlaps(
    aabb_min: np.ndarray,
    aabb_max: np.ndarray,
    *,
    axis: int | None = None,
    padding: float = 0.0,
) -> AabbOverlapReport:
    """Compute all overlapping `(i, j)` (`i < j`) box pairs via 3-axis SAP."""
    t0 = time.perf_counter()
    lo_raw = np.asarray(aabb_min, dtype=np.float64)
    hi_raw = np.asarray(aabb_max, dtype=np.float64)
    if lo_raw.ndim != 2 or lo_raw.shape[1] != 3 or hi_raw.shape != lo_raw.shape:
        raise ValueError(f"Expected matching (N, 3) AABB arrays, got {lo_raw.shape} and {hi_raw.shape}")
    if padding < 0.0:
        raise ValueError(f"padding must be >= 0, got {padding}")

    n = int(lo_raw.shape[0])
    sweep_axis = choose_best_sweep_axis(lo_raw, hi_raw) if axis is None else int(axis)
    if sweep_axis not in (0, 1, 2):
        raise ValueError(f"axis must be 0, 1, or 2, got {sweep_axis}")

    if n < 2:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return AabbOverlapReport(
            pairs=np.empty((0, 2), dtype=np.int32),
            n_boxes=n,
            sweep_axis=sweep_axis,
            candidate_checks=0,
            overlap_count=0,
            elapsed_ms=elapsed_ms,
        )

    from kenforma._native import aabb_overlap_pairs_native

    native_pairs = aabb_overlap_pairs_native(
        lo_raw, hi_raw, margin=2.0 * float(padding), axis=sweep_axis,
    )
    if native_pairs is not None:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return AabbOverlapReport(
            pairs=native_pairs,
            n_boxes=n,
            sweep_axis=sweep_axis,
            candidate_checks=int(native_pairs.shape[0]),
            overlap_count=int(native_pairs.shape[0]),
            elapsed_ms=elapsed_ms,
        )

    lo = lo_raw - padding if padding > 0.0 else lo_raw
    hi = hi_raw + padding if padding > 0.0 else hi_raw

    order = np.argsort(lo[:, sweep_axis], kind="mergesort")
    lo_s = lo[order]
    hi_s = hi[order]

    # For each sorted box i, all boxes j in (i, end[i]) overlap on sweep_axis.
    starts = np.arange(n, dtype=np.int64)
    ends = np.searchsorted(lo_s[:, sweep_axis], hi_s[:, sweep_axis], side="right")
    counts = np.maximum(ends - (starts + 1), 0)
    total_candidates = int(np.sum(counts))

    if total_candidates == 0:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return AabbOverlapReport(
            pairs=np.empty((0, 2), dtype=np.int32),
            n_boxes=n,
            sweep_axis=sweep_axis,
            candidate_checks=0,
            overlap_count=0,
            elapsed_ms=elapsed_ms,
        )

    # Vectorized expansion of all candidate (i_s, j_s) pairs without Python loops.
    i_s = np.repeat(starts, counts)
    cum_counts = np.cumsum(counts)
    offsets = np.repeat(cum_counts - counts, counts)
    local_k = np.arange(total_candidates, dtype=np.int64) - offsets
    j_s = i_s + 1 + local_k

    # SIMD-style branchless overlap filter on the remaining two axes.
    ax1, ax2 = (ax for ax in (0, 1, 2) if ax != sweep_axis)
    mask = (
        (lo_s[i_s, ax1] <= hi_s[j_s, ax1])
        & (hi_s[i_s, ax1] >= lo_s[j_s, ax1])
        & (lo_s[i_s, ax2] <= hi_s[j_s, ax2])
        & (hi_s[i_s, ax2] >= lo_s[j_s, ax2])
    )

    hit_i = order[i_s[mask]].astype(np.int32)
    hit_j = order[j_s[mask]].astype(np.int32)
    u = np.minimum(hit_i, hit_j)
    v = np.maximum(hit_i, hit_j)
    if u.size > 0:
        lex = np.lexsort((v, u))
        pairs = np.column_stack((u[lex], v[lex])).astype(np.int32)
    else:
        pairs = np.empty((0, 2), dtype=np.int32)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return AabbOverlapReport(
        pairs=pairs,
        n_boxes=n,
        sweep_axis=sweep_axis,
        candidate_checks=total_candidates,
        overlap_count=int(pairs.shape[0]),
        elapsed_ms=elapsed_ms,
    )
