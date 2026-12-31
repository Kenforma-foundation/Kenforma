"""
kenforma._native
================
Optional C++20 + OpenMP native accelerator loader.

Zero-breakage contract:
- Importing ``kenforma._native`` performs zero eager OCC, PyQt6, or SymPy imports.
- When the shared library is not compiled (or ``KENFORMA_NATIVE=0`` is set),
  :func:`is_native_available` returns ``False`` and accelerator functions
  return ``None`` so callers fall back seamlessly to pure-NumPy/Python paths.
- ``ctypes`` automatically releases the Python GIL on every native call.
"""

from __future__ import annotations

import ctypes
import os
import platform
import threading
from pathlib import Path
from typing import Any

_NATIVE_DIR = Path(__file__).resolve().parent
_LOCK = threading.Lock()
_LIB_LOADED = False
_LIB_HANDLE: ctypes.CDLL | None = None
_LIB_PATH: Path | None = None


def _is_disabled_by_env() -> bool:
    val = os.environ.get('KENFORMA_NATIVE', '').strip().lower()
    return val in ('0', 'false', 'no', 'off')


def _default_lib_path() -> Path:
    override = os.environ.get('KENFORMA_NATIVE_LIB', '').strip()
    if override:
        return Path(override)
    sys_name = platform.system()
    if sys_name == 'Windows':
        return _NATIVE_DIR / 'kenforma_native.dll'
    if sys_name == 'Darwin':
        return _NATIVE_DIR / 'libkenforma_native.dylib'
    return _NATIVE_DIR / 'libkenforma_native.so'


def _configure_signatures(lib: ctypes.CDLL) -> None:
    c_i32 = ctypes.c_int32
    c_i64 = ctypes.c_int64
    c_dbl = ctypes.c_double
    c_i32_p = ctypes.POINTER(c_i32)
    c_i64_p = ctypes.POINTER(c_i64)
    c_dbl_p = ctypes.POINTER(c_dbl)

    lib.kf_native_info.argtypes = [c_i32_p, c_i32_p, c_i32_p]
    lib.kf_native_info.restype = None

    lib.kf_aabb_overlap_pairs.argtypes = [
        c_dbl_p,
        c_dbl_p,
        c_i32,
        c_dbl,
        c_i32,
        ctypes.POINTER(c_i32_p),
        c_i64_p,
    ]
    lib.kf_aabb_overlap_pairs.restype = c_i32

    lib.kf_free_buffer.argtypes = [ctypes.c_void_p]
    lib.kf_free_buffer.restype = None


def reset_native_cache() -> None:
    """Clear the cached library handle (useful after compiling or env changes)."""
    global _LIB_LOADED, _LIB_HANDLE, _LIB_PATH
    with _LOCK:
        _LIB_LOADED = False
        _LIB_HANDLE = None
        _LIB_PATH = None


def _load_library() -> ctypes.CDLL | None:
    global _LIB_LOADED, _LIB_HANDLE, _LIB_PATH
    if _is_disabled_by_env():
        return None
    target = _default_lib_path()
    with _LOCK:
        if _LIB_LOADED and _LIB_PATH == target:
            return _LIB_HANDLE
        _LIB_LOADED = True
        _LIB_PATH = target
        _LIB_HANDLE = None
        if not target.is_file():
            return None
        try:
            lib = ctypes.CDLL(str(target))
            _configure_signatures(lib)
            _LIB_HANDLE = lib
        except (OSError, AttributeError):
            _LIB_HANDLE = None
        return _LIB_HANDLE


def is_native_available() -> bool:
    """Return ``True`` iff the C++20 native library is enabled and loaded."""
    return _load_library() is not None


def native_info() -> dict[str, Any]:
    """Return diagnostic metadata about the native accelerator state."""
    disabled = _is_disabled_by_env()
    lib = _load_library()
    if lib is None:
        return {
            'available': False,
            'disabled_by_env': disabled,
            'library_path': str(_default_lib_path()),
            'api_version': 0,
            'openmp_enabled': False,
            'max_threads': 1,
        }
    api_ver = ctypes.c_int32(0)
    omp_on = ctypes.c_int32(0)
    max_thr = ctypes.c_int32(1)
    lib.kf_native_info(ctypes.byref(api_ver), ctypes.byref(omp_on), ctypes.byref(max_thr))
    return {
        'available': True,
        'disabled_by_env': False,
        'library_path': str(_LIB_PATH),
        'api_version': int(api_ver.value),
        'openmp_enabled': bool(omp_on.value),
        'max_threads': int(max_thr.value),
    }


def aabb_overlap_pairs_native(
    mins: Any,
    maxs: Any,
    *,
    margin: float = 0.0,
    axis: int = -1,
) -> Any:
    """Find all overlapping ``(i, j)`` (``i < j``) AABB pairs via C++20 + OpenMP.

    Two boxes ``i`` and ``j`` overlap iff on every axis ``k in {0, 1, 2}``:
    ``mins[i, k] <= maxs[j, k] + margin`` and ``mins[j, k] <= maxs[i, k] + margin``.

    Returns a deterministic lexicographically sorted ``(M, 2)`` ``np.int32``
    array when the native library is available, or ``None`` when unavailable
    or disabled via ``KENFORMA_NATIVE=0``.
    """
    lib = _load_library()
    if lib is None:
        return None

    import numpy as np

    lo = np.ascontiguousarray(mins, dtype=np.float64)
    hi = np.ascontiguousarray(maxs, dtype=np.float64)
    if lo.ndim != 2 or lo.shape[1] != 3 or hi.shape != lo.shape:
        raise ValueError(f'Expected matching (N, 3) AABB arrays, got {lo.shape} and {hi.shape}')
    margin_f = float(margin)
    if margin_f < 0.0:
        raise ValueError(f'margin must be >= 0, got {margin_f}')
    axis_i = int(axis)
    if axis_i not in (-1, 0, 1, 2):
        raise ValueError(f'axis must be -1, 0, 1, or 2, got {axis_i}')

    n = int(lo.shape[0])
    if n < 2:
        return np.empty((0, 2), dtype=np.int32)

    out_ptr = ctypes.POINTER(ctypes.c_int32)()
    out_n = ctypes.c_int64(0)
    rc = lib.kf_aabb_overlap_pairs(
        lo.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        hi.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ctypes.c_int32(n),
        ctypes.c_double(margin_f),
        ctypes.c_int32(axis_i),
        ctypes.byref(out_ptr),
        ctypes.byref(out_n),
    )
    if rc != 0:
        raise RuntimeError(f'kf_aabb_overlap_pairs failed with error code {rc}')

    n_pairs = int(out_n.value)
    if n_pairs == 0 or not bool(out_ptr):
        return np.empty((0, 2), dtype=np.int32)

    try:
        flat = np.ctypeslib.as_array(out_ptr, shape=(n_pairs, 2))
        return np.array(flat, dtype=np.int32, copy=True)
    finally:
        lib.kf_free_buffer(ctypes.cast(out_ptr, ctypes.c_void_p))


__all__ = [
    'aabb_overlap_pairs_native',
    'is_native_available',
    'native_info',
    'reset_native_cache',
]
