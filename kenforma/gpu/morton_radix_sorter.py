"""Vectorized 30-bit Morton Z-order encoder and 8-bit LSD radix sorter.

Designed for sorting 1M+ 3D centroids / BVH primitives with zero Python loops
over elements and zero OCC/GPU driver dependencies at import time.
"""

from __future__ import annotations

from dataclasses import dataclass
import time

import numpy as np


@dataclass(frozen=True)
class MortonSortResult:
    """Deterministic output of 3D Morton encoding + LSD radix sort."""

    sorted_codes: np.ndarray
    sorted_indices: np.ndarray
    bbox_min: np.ndarray
    bbox_max: np.ndarray
    n_points: int
    radix_passes: int
    elapsed_ms: float


def expand_bits_10(values: np.ndarray) -> np.ndarray:
    """Spread 10-bit unsigned integers into 30-bit masks with 2-bit gaps."""
    v = np.asarray(values, dtype=np.uint32) & np.uint32(0x3FF)
    v = (v | (v << np.uint32(16))) & np.uint32(0x030000FF)
    v = (v | (v << np.uint32(8))) & np.uint32(0x0300F00F)
    v = (v | (v << np.uint32(4))) & np.uint32(0x030C30C3)
    v = (v | (v << np.uint32(2))) & np.uint32(0x09249249)
    return v


def encode_morton_3d(
    points: np.ndarray,
    *,
    bbox_min: np.ndarray | None = None,
    bbox_max: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Encode `(N, 3)` 3D coordinates into 30-bit `uint32` Morton codes.

    Returns `(codes, bbox_min, bbox_max)`.
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError(f"Expected (N, 3) points array, got shape {pts.shape}")
    n = pts.shape[0]
    if n == 0:
        z3 = np.zeros(3, dtype=np.float64)
        return np.empty(0, dtype=np.uint32), z3, z3

    lo = np.min(pts, axis=0) if bbox_min is None else np.asarray(bbox_min, dtype=np.float64)
    hi = np.max(pts, axis=0) if bbox_max is None else np.asarray(bbox_max, dtype=np.float64)
    span = np.where((hi - lo) > 1e-12, hi - lo, 1.0)
    norm = np.clip((pts - lo) / span, 0.0, 1.0)
    q = np.minimum((norm * 1023.0).astype(np.uint32), np.uint32(1023))

    codes = (
        (expand_bits_10(q[:, 0]) << np.uint32(2))
        | (expand_bits_10(q[:, 1]) << np.uint32(1))
        | expand_bits_10(q[:, 2])
    )
    return codes, lo, hi


def lsd_radix_sort_uint32(
    keys: np.ndarray,
    *,
    bits: int = 30,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Stable 8-bit LSD radix sort over `uint32` keys with zero element loops.

    Each 8-bit pass checks digit occupancy via a 256-bin histogram (`np.bincount`)
    and skips constant-digit passes, then applies a stable C-level 1-byte
    counting/radix permutation.
    """
    k = np.asarray(keys, dtype=np.uint32)
    if k.ndim != 1:
        raise ValueError(f"Expected 1D uint32 keys, got shape {k.shape}")
    if bits <= 0 or bits > 32:
        raise ValueError(f"bits must be in 1..32, got {bits}")

    n = k.shape[0]
    idx = np.arange(n, dtype=np.int32)
    if n <= 1:
        return k.copy(), idx, 0

    cur_keys = k.copy()
    passes = 0
    for shift in range(0, bits, 8):
        digits = ((cur_keys >> np.uint32(shift)) & np.uint32(0xFF)).astype(np.uint8)
        hist = np.bincount(digits, minlength=256)
        if np.count_nonzero(hist) <= 1:
            continue
        order = np.argsort(digits, kind="stable")
        cur_keys = cur_keys[order]
        idx = idx[order]
        passes += 1

    return cur_keys, idx, passes


def sort_points_morton(
    points: np.ndarray,
    *,
    bbox_min: np.ndarray | None = None,
    bbox_max: np.ndarray | None = None,
) -> MortonSortResult:
    """Encode `(N, 3)` 3D points to 30-bit Morton codes and LSD-radix sort them."""
    t0 = time.perf_counter()
    codes, lo, hi = encode_morton_3d(points, bbox_min=bbox_min, bbox_max=bbox_max)
    sorted_codes, sorted_indices, passes = lsd_radix_sort_uint32(codes, bits=30)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return MortonSortResult(
        sorted_codes=sorted_codes,
        sorted_indices=sorted_indices,
        bbox_min=lo,
        bbox_max=hi,
        n_points=int(codes.shape[0]),
        radix_passes=passes,
        elapsed_ms=elapsed_ms,
    )
