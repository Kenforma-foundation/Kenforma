"""
kenforma.gpu._lbvh
==================
Two-tier 1M-instance LBVH builder and zero-loop RGBA32F texel packer:

* **Tier 1 (pure NumPy, zero build deps):** vectorized 30-bit Morton
  codes + radix sort + O(log N) level-wise AABB bubble + zero-loop
  reshaped RGBA32F texel packing.
* **Tier 2 (optional C++17 + OpenMP native drop-in):** ``libkf_lbvh.so``
  compiled from ``kenforma/gpu/_native/lbvh_pack.cpp`` via
  :func:`build_native` and loaded transparently via ``ctypes``. When the
  shared library is absent, every call falls back to Tier 1 NumPy with
  identical output layout.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Optional

import numpy as np


_NATIVE_SRC = Path(__file__).resolve().parent / '_native' / 'lbvh_pack.cpp'
_DEFAULT_CACHE_SO = Path(tempfile.gettempdir()) / 'kenforma_lbvh' / 'libkf_lbvh.so'
_NATIVE_LIB: Optional[ctypes.CDLL] = None
_NATIVE_PATH: Optional[Path] = None


@dataclass(frozen=True)
class SoABVH:
    """Structure-of-Arrays BVH matching :class:`FirstPaintGridPack` fields."""

    n_instances: int
    mins: np.ndarray      # (M, 3) float32, C-contiguous
    maxs: np.ndarray      # (M, 3) float32, C-contiguous
    left: np.ndarray      # (M,) int32, -1 for leaves
    right: np.ndarray     # (M,) int32, -1 for leaves
    part_idx: np.ndarray  # (M,) int32, -1 for internals

    @property
    def n_nodes(self) -> int:
        return int(self.left.size)

    def __len__(self) -> int:
        return int(self.left.size)

    @property
    def root_bbox(self) -> tuple[np.ndarray, np.ndarray]:
        return self.mins[0], self.maxs[0]


# ── Tier 1: Pure-NumPy vectorized Morton LBVH ────────────────────────────────

def _expand_bits_10(v: np.ndarray) -> np.ndarray:
    v = (v | (v << np.uint32(16))) & np.uint32(0x030000FF)
    v = (v | (v << np.uint32(8)))  & np.uint32(0x0300F00F)
    v = (v | (v << np.uint32(4)))  & np.uint32(0x030C30C3)
    v = (v | (v << np.uint32(2)))  & np.uint32(0x09249249)
    return v


def morton_codes_30bit(centroids: np.ndarray) -> np.ndarray:
    """Compute 30-bit Z-order Morton codes for ``(N, 3)`` float centroids."""
    c = np.asarray(centroids, dtype=np.float32)
    if len(c) == 0:
        return np.empty(0, dtype=np.uint32)
    cmin = c.min(axis=0)
    cmax = c.max(axis=0)
    span = cmax - cmin
    inv = np.where(span > 0.0, 1024.0 / np.where(span > 0.0, span, 1.0), 0.0)
    q = np.clip((c - cmin) * inv, 0.0, 1023.0).astype(np.uint32)
    return (
        (_expand_bits_10(q[:, 0]) << np.uint32(2))
        | (_expand_bits_10(q[:, 1]) << np.uint32(1))
        | _expand_bits_10(q[:, 2])
    )


def build_lbvh_numpy(
    inst_mins: np.ndarray,
    inst_maxs: np.ndarray,
    part_idx: Optional[np.ndarray] = None,
) -> SoABVH:
    """Build a Morton-sorted complete binary LBVH purely in vectorized NumPy."""
    mins_in = np.ascontiguousarray(inst_mins, dtype=np.float32)
    maxs_in = np.ascontiguousarray(inst_maxs, dtype=np.float32)
    n = int(mins_in.shape[0])
    if n == 0:
        return SoABVH(
            n_instances=0,
            mins=np.empty((0, 3), dtype=np.float32),
            maxs=np.empty((0, 3), dtype=np.float32),
            left=np.empty(0, dtype=np.int32),
            right=np.empty(0, dtype=np.int32),
            part_idx=np.empty(0, dtype=np.int32),
        )

    pidx_in = (
        np.arange(n, dtype=np.int32)
        if part_idx is None
        else np.ascontiguousarray(part_idx, dtype=np.int32)
    )
    if n == 1:
        return SoABVH(
            n_instances=1,
            mins=mins_in.copy(),
            maxs=maxs_in.copy(),
            left=np.array([-1], dtype=np.int32),
            right=np.array([-1], dtype=np.int32),
            part_idx=pidx_in.copy(),
        )

    centroids = 0.5 * (mins_in + maxs_in)
    codes = morton_codes_30bit(centroids)
    try:
        order = np.argsort(codes, kind='radixsort')
    except ValueError:
        order = np.argsort(codes, kind='quicksort')

    m = 2 * n - 1
    leaf_base = n - 1
    mins = np.empty((m, 3), dtype=np.float32)
    maxs = np.empty((m, 3), dtype=np.float32)
    left = np.empty(m, dtype=np.int32)
    right = np.empty(m, dtype=np.int32)
    pidx = np.empty(m, dtype=np.int32)

    mins[leaf_base:] = mins_in[order]
    maxs[leaf_base:] = maxs_in[order]
    left[leaf_base:] = -1
    right[leaf_base:] = -1
    pidx[leaf_base:] = pidx_in[order]

    internals = np.arange(leaf_base, dtype=np.int32)
    left[:leaf_base] = 2 * internals + 1
    right[:leaf_base] = 2 * internals + 2
    pidx[:leaf_base] = -1

    # O(log N) bottom-up level-wise AABB reduction (zero per-node Python loops).
    stop = leaf_base
    while stop > 0:
        start = stop // 2
        lc = left[start:stop]
        rc = right[start:stop]
        np.minimum(mins[lc], mins[rc], out=mins[start:stop])
        np.maximum(maxs[lc], maxs[rc], out=maxs[start:stop])
        stop = start

    return SoABVH(
        n_instances=n,
        mins=mins,
        maxs=maxs,
        left=left,
        right=right,
        part_idx=pidx,
    )


# ── Tier 2: Optional C++17/OpenMP native loader ──────────────────────────────

def _configure_ctypes(lib: ctypes.CDLL) -> ctypes.CDLL:
    f32_p = ctypes.POINTER(ctypes.c_float)
    i32_p = ctypes.POINTER(ctypes.c_int32)
    u8_p = ctypes.POINTER(ctypes.c_uint8)

    lib.kf_build_lbvh_f32.argtypes = [
        ctypes.c_int32, f32_p, f32_p, i32_p,
        f32_p, f32_p, i32_p, i32_p, i32_p,
    ]
    lib.kf_build_lbvh_f32.restype = ctypes.c_int

    lib.kf_pack_bvh_texels_f32.argtypes = [
        ctypes.c_int32, f32_p, f32_p, i32_p, i32_p, i32_p, u8_p,
        ctypes.c_int32, ctypes.c_int32, f32_p,
    ]
    lib.kf_pack_bvh_texels_f32.restype = ctypes.c_int
    return lib


def load_native(so_path: Optional[Path] = None) -> Optional[ctypes.CDLL]:
    """Load ``libkf_lbvh.so`` if present on disk; returns ``None`` if absent."""
    global _NATIVE_LIB, _NATIVE_PATH
    target = Path(so_path) if so_path is not None else _DEFAULT_CACHE_SO
    if _NATIVE_LIB is not None and _NATIVE_PATH == target and target.is_file():
        return _NATIVE_LIB
    if not target.is_file():
        return None
    try:
        lib = _configure_ctypes(ctypes.CDLL(str(target)))
    except OSError:
        return None
    _NATIVE_LIB = lib
    _NATIVE_PATH = target
    return lib


def build_native(
    out_path: Optional[Path] = None,
    *,
    force: bool = False,
) -> Path:
    """Compile ``kenforma/gpu/_native/lbvh_pack.cpp`` into a shared library."""
    target = Path(out_path) if out_path is not None else _DEFAULT_CACHE_SO
    target.parent.mkdir(parents=True, exist_ok=True)
    if not force and target.is_file() and target.stat().st_mtime >= _NATIVE_SRC.stat().st_mtime:
        load_native(target)
        return target
    compiler = shutil.which('g++')
    if compiler is None:
        raise RuntimeError('g++ is required to compile libkf_lbvh.so')
    cmd = [
        compiler, '-O3', '-std=c++17', '-fopenmp', '-shared', '-fPIC',
        str(_NATIVE_SRC), '-o', str(target),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f'Failed to build {target}: {proc.stderr}')
    load_native(target)
    return target


def build_lbvh_native(
    inst_mins: np.ndarray,
    inst_maxs: np.ndarray,
    part_idx: Optional[np.ndarray] = None,
    *,
    so_path: Optional[Path] = None,
) -> SoABVH:
    """Build a Karras (2012) parallel LBVH via ``libkf_lbvh.so`` (falls back to NumPy)."""
    lib = load_native(so_path)
    if lib is None:
        return build_lbvh_numpy(inst_mins, inst_maxs, part_idx)

    mins_in = np.ascontiguousarray(inst_mins, dtype=np.float32)
    maxs_in = np.ascontiguousarray(inst_maxs, dtype=np.float32)
    n = int(mins_in.shape[0])
    if n == 0:
        return build_lbvh_numpy(mins_in, maxs_in, part_idx)

    pidx_in = (
        None if part_idx is None
        else np.ascontiguousarray(part_idx, dtype=np.int32)
    )
    m = 2 * n - 1
    out_mins = np.empty((m, 3), dtype=np.float32)
    out_maxs = np.empty((m, 3), dtype=np.float32)
    out_left = np.empty(m, dtype=np.int32)
    out_right = np.empty(m, dtype=np.int32)
    out_pidx = np.empty(m, dtype=np.int32)

    f32_p = ctypes.POINTER(ctypes.c_float)
    i32_p = ctypes.POINTER(ctypes.c_int32)
    rc = lib.kf_build_lbvh_f32(
        n,
        mins_in.ctypes.data_as(f32_p),
        maxs_in.ctypes.data_as(f32_p),
        pidx_in.ctypes.data_as(i32_p) if pidx_in is not None else ctypes.cast(0, i32_p),
        out_mins.ctypes.data_as(f32_p),
        out_maxs.ctypes.data_as(f32_p),
        out_left.ctypes.data_as(i32_p),
        out_right.ctypes.data_as(i32_p),
        out_pidx.ctypes.data_as(i32_p),
    )
    if rc != 0:
        raise RuntimeError(f'kf_build_lbvh_f32 failed with code {rc}')
    return SoABVH(
        n_instances=n,
        mins=out_mins,
        maxs=out_maxs,
        left=out_left,
        right=out_right,
        part_idx=out_pidx,
    )


def build_lbvh(
    inst_mins: np.ndarray,
    inst_maxs: np.ndarray,
    part_idx: Optional[np.ndarray] = None,
    *,
    prefer_native: bool = True,
) -> SoABVH:
    """Build a :class:`SoABVH`, using Tier 2 native when available else Tier 1 NumPy."""
    if prefer_native and load_native() is not None:
        return build_lbvh_native(inst_mins, inst_maxs, part_idx)
    return build_lbvh_numpy(inst_mins, inst_maxs, part_idx)


# ── Zero-loop SoA RGBA32F texel packer ───────────────────────────────────────

def extract_soa_bvh(obj) -> Optional[SoABVH]:
    """Return a :class:`SoABVH` view from *obj* if it is SoA-backed, else ``None``."""
    if isinstance(obj, SoABVH):
        return obj
    pack = getattr(obj, 'grid_pack', None)
    if pack is not None:
        obj = pack
    if all(hasattr(obj, a) for a in ('mins', 'maxs', 'left', 'right', 'part_idx')):
        return SoABVH(
            n_instances=int(getattr(obj, 'n_instances', 0)),
            mins=np.ascontiguousarray(obj.mins, dtype=np.float32),
            maxs=np.ascontiguousarray(obj.maxs, dtype=np.float32),
            left=np.ascontiguousarray(obj.left, dtype=np.int32),
            right=np.ascontiguousarray(obj.right, dtype=np.int32),
            part_idx=np.ascontiguousarray(obj.part_idx, dtype=np.int32),
        )
    return None


def pack_bvh_soa(
    soa: SoABVH,
    culled: Optional[np.ndarray] = None,
    *,
    force_array: bool = False,
    use_native: bool = True,
    so_path: Optional[Path] = None,
) -> np.ndarray:
    """Pack a :class:`SoABVH` into the RGBA32F 2-D or tiled ``sampler2DArray`` layout.

    Bit-exact parity with :func:`kenforma.gpu.bvh_texture.pack_bvh_nodes`.
    """
    from kenforma.bvh import SUBTREE_CULLED
    from kenforma.gpu.bvh_texture import (
        MAX_TEXTURE_EDGE,
        MAX_TILED_INSTANCES,
        MAX_TILED_NODES,
        NODES_PER_ROW,
        NODES_PER_TILE,
        TEXELS_PER_NODE,
        tile_count,
    )

    n = int(soa.n_nodes)
    if n > MAX_TILED_NODES:
        raise ValueError(
            f'{n} BVH nodes exceeds the {MAX_TILED_NODES}-node tiled '
            f'ceiling ({MAX_TILED_INSTANCES} instances); child indices '
            f'travel as float32 texels and are exact only below 2^24'
        )

    tiles = tile_count(n)
    if tiles <= 1 and not force_array:
        rows = max(1, (n + NODES_PER_ROW - 1) // NODES_PER_ROW)
        out_shape = (rows, NODES_PER_ROW * TEXELS_PER_NODE, 4)
        total_slots = rows * NODES_PER_ROW
    elif tiles <= 1 and force_array:
        rows = max(1, (n + NODES_PER_ROW - 1) // NODES_PER_ROW)
        out_shape = (1, rows, NODES_PER_ROW * TEXELS_PER_NODE, 4)
        total_slots = rows * NODES_PER_ROW
    else:
        out_shape = (tiles, MAX_TEXTURE_EDGE, NODES_PER_ROW * TEXELS_PER_NODE, 4)
        total_slots = tiles * NODES_PER_TILE

    flat = np.zeros((total_slots, TEXELS_PER_NODE, 4), dtype=np.float32)
    if n == 0:
        return flat.reshape(out_shape)

    mins = np.ascontiguousarray(soa.mins, dtype=np.float32)
    maxs = np.ascontiguousarray(soa.maxs, dtype=np.float32)
    left = np.ascontiguousarray(soa.left, dtype=np.int32)
    right = np.ascontiguousarray(soa.right, dtype=np.int32)
    pidx = np.ascontiguousarray(soa.part_idx, dtype=np.int32)

    culled_u8: Optional[np.ndarray] = None
    if culled is not None:
        c_arr = np.asarray(culled, dtype=np.bool_)
        if len(c_arr) >= n:
            culled_u8 = np.ascontiguousarray(c_arr[:n], dtype=np.uint8)
        else:
            culled_u8 = np.zeros(n, dtype=np.uint8)
            culled_u8[:len(c_arr)] = c_arr

    lib = load_native(so_path) if use_native else None
    if lib is not None:
        f32_p = ctypes.POINTER(ctypes.c_float)
        i32_p = ctypes.POINTER(ctypes.c_int32)
        u8_p = ctypes.POINTER(ctypes.c_uint8)
        rc = lib.kf_pack_bvh_texels_f32(
            n,
            mins.ctypes.data_as(f32_p),
            maxs.ctypes.data_as(f32_p),
            left.ctypes.data_as(i32_p),
            right.ctypes.data_as(i32_p),
            pidx.ctypes.data_as(i32_p),
            culled_u8.ctypes.data_as(u8_p) if culled_u8 is not None else ctypes.cast(0, u8_p),
            NODES_PER_TILE,
            NODES_PER_ROW,
            flat.ctypes.data_as(f32_p),
        )
        if rc != 0:
            raise RuntimeError(f'kf_pack_bvh_texels_f32 failed with code {rc}')
        return flat.reshape(out_shape)

    # Tier 1: pure-NumPy zero-loop vectorized pack
    diff = maxs - mins
    radius = np.sqrt(np.float32(0.25) * np.einsum('ij,ij->i', diff, diff))
    pidx_out = pidx.astype(np.float32, copy=True)
    if culled_u8 is not None:
        mask = culled_u8.astype(np.bool_) & (pidx < 0)
        pidx_out[mask] = np.float32(SUBTREE_CULLED)

    flat[:n, 0, 0:3] = mins
    flat[:n, 0, 3] = radius
    flat[:n, 1, 0:3] = maxs
    flat[:n, 1, 3] = pidx_out
    flat[:n, 2, 0] = left
    flat[:n, 2, 1] = right
    return flat.reshape(out_shape)


def build_and_pack_tlas_fast(
    inst_mins: np.ndarray,
    inst_maxs: np.ndarray,
    part_idx: Optional[np.ndarray] = None,
    *,
    culled: Optional[np.ndarray] = None,
    prefer_native: bool = True,
    force_array: bool = False,
    so_path: Optional[Path] = None,
) -> tuple[SoABVH, np.ndarray, str]:
    """Build an LBVH and pack it straight into RGBA32F texels in one fast path.

    Uses Tier 2 C++17/OpenMP (``'native'``) when ``prefer_native=True`` and
    ``libkf_lbvh.so`` is available, with transparent fallback to Tier 1
    vectorized NumPy (``'numpy'``). Output texels are bit-exact with
    :func:`kenforma.gpu.bvh_texture.pack_bvh_nodes`.
    """
    use_native = bool(prefer_native and load_native(so_path) is not None)
    if use_native:
        soa = build_lbvh_native(inst_mins, inst_maxs, part_idx, so_path=so_path)
        backend = 'native'
    else:
        soa = build_lbvh_numpy(inst_mins, inst_maxs, part_idx)
        backend = 'numpy'

    texels = pack_bvh_soa(
        soa,
        culled=culled,
        force_array=force_array,
        use_native=use_native,
        so_path=so_path,
    )
    return soa, texels, backend
