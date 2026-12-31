"""Safe ctypes + zero-copy NumPy bridge to ``sketch_lm_kernel.cpp``.

Releases the Python GIL on every C++20/OpenMP/Eigen call. Respects
``KENFORMA_NATIVE=0`` opt-out and returns ``None`` cleanly when the native
shared library is not compiled. Zero eager OCC, PyQt6, or SymPy imports.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

import numpy as np

NATIVE_ENV = 'KENFORMA_NATIVE'
SOLVER_LIB_ENV = 'KENFORMA_SOLVER_NATIVE_LIB'

_OP_CODE_MAP: dict[str, int] = {
    'linear': 0,
    'dist2': 1,
    'dist2_diff': 2,
    'dist2_minus_r2': 3,
    'cross': 4,
    'dot': 5,
    'sym_mid_on_line': 6,
    'collinear_dir': 7,
    'collinear_dist': 8,
    'circle_line_tan': 9,
    'arc_line_tan_rank': 10,
    'circle_circle_tan': 11,
}
IDX_STRIDE = 10
CONST_STRIDE = 6

_LIB_CACHE: dict[str, Any] = {'loaded': False, 'lib': None, 'path': None}

_C_INT32_P = ctypes.POINTER(ctypes.c_int32)
_C_DOUBLE_P = ctypes.POINTER(ctypes.c_double)


def native_enabled() -> bool:
    """Return False when ``KENFORMA_NATIVE=0`` disables native acceleration."""
    raw = os.environ.get(NATIVE_ENV, '1').strip().lower()
    return raw not in ('0', 'false', 'no', 'off')


def _default_lib_name() -> str:
    sys_name = platform.system()
    if sys_name == 'Windows':
        return 'kenforma_solver_native.dll'
    if sys_name == 'Darwin':
        return 'libkenforma_solver_native.dylib'
    return 'libkenforma_solver_native.so'


def _source_path() -> Path:
    return Path(__file__).resolve().parent / 'src' / 'sketch_lm_kernel.cpp'


def _candidate_lib_paths() -> list[Path]:
    paths: list[Path] = []
    override = os.environ.get(SOLVER_LIB_ENV, '').strip()
    if override:
        paths.append(Path(override))
    here = Path(__file__).resolve().parent
    paths.append(here / _default_lib_name())
    paths.append(here / 'build' / _default_lib_name())
    return paths


def _configure_signatures(lib: ctypes.CDLL) -> ctypes.CDLL:
    lib.kf_sketch_kernel_info.argtypes = [_C_INT32_P, _C_INT32_P, _C_INT32_P]
    lib.kf_sketch_kernel_info.restype = ctypes.c_int32

    lib.kf_sketch_eval_rj.argtypes = [
        ctypes.c_int32, _C_INT32_P, _C_INT32_P, _C_DOUBLE_P,
        ctypes.c_int32, _C_DOUBLE_P,
        ctypes.c_int32, _C_INT32_P, _C_INT32_P, _C_DOUBLE_P,
        _C_DOUBLE_P, _C_DOUBLE_P,
    ]
    lib.kf_sketch_eval_rj.restype = ctypes.c_int32

    lib.kf_sketch_solve_lm.argtypes = [
        ctypes.c_int32, _C_INT32_P, _C_INT32_P, _C_DOUBLE_P,
        ctypes.c_int32, _C_DOUBLE_P,
        ctypes.c_int32, _C_INT32_P, _C_INT32_P, _C_DOUBLE_P,
        ctypes.c_int32, ctypes.c_double, ctypes.c_double,
        _C_DOUBLE_P, _C_DOUBLE_P, _C_INT32_P,
    ]
    lib.kf_sketch_solve_lm.restype = ctypes.c_int32

    lib.kf_sketch_batch_solve_lm.argtypes = [
        ctypes.c_int32, ctypes.c_int32, _C_INT32_P, _C_INT32_P,
        ctypes.c_int32, _C_DOUBLE_P,
        ctypes.c_int32, _C_DOUBLE_P,
        ctypes.c_int32, _C_INT32_P, _C_INT32_P, _C_DOUBLE_P,
        ctypes.c_int32, ctypes.c_double, ctypes.c_double,
        _C_DOUBLE_P, _C_DOUBLE_P, _C_INT32_P, _C_INT32_P,
    ]
    lib.kf_sketch_batch_solve_lm.restype = ctypes.c_int32
    return lib


def reset_solver_native_cache() -> None:
    """Clear the cached ctypes handle (for tests and dynamic rebuilds)."""
    _LIB_CACHE['loaded'] = False
    _LIB_CACHE['lib'] = None
    _LIB_CACHE['path'] = None


def _load_lib(lib_path: Optional[Path] = None) -> Optional[ctypes.CDLL]:
    if not native_enabled():
        return None
    if lib_path is not None:
        if not lib_path.is_file():
            return None
        try:
            return _configure_signatures(ctypes.CDLL(str(lib_path)))
        except OSError:
            return None
    if _LIB_CACHE['loaded']:
        return _LIB_CACHE['lib']
    _LIB_CACHE['loaded'] = True
    for cand in _candidate_lib_paths():
        if cand.is_file():
            try:
                lib = _configure_signatures(ctypes.CDLL(str(cand)))
                _LIB_CACHE['lib'] = lib
                _LIB_CACHE['path'] = cand
                return lib
            except OSError:
                continue
    return None


def is_solver_native_available(lib_path: Optional[Path] = None) -> bool:
    """Return True iff the native C++20/OpenMP sketch solver library is loaded."""
    return _load_lib(lib_path) is not None


def solver_native_info(lib_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    """Return OpenMP/Eigen/thread info from the native library, or None."""
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    omp_flag = ctypes.c_int32(0)
    eigen_flag = ctypes.c_int32(0)
    max_threads = ctypes.c_int32(1)
    lib.kf_sketch_kernel_info(
        ctypes.byref(omp_flag), ctypes.byref(eigen_flag), ctypes.byref(max_threads),
    )
    return {
        'openmp': bool(omp_flag.value),
        'eigen': bool(eigen_flag.value),
        'max_threads': int(max_threads.value),
        'path': str(lib_path or _LIB_CACHE.get('path') or ''),
    }


def _find_eigen_include() -> Optional[Path]:
    for cand in (
        Path(sys.prefix) / 'include' / 'eigen3',
        Path('/usr/include/eigen3'),
        Path('/usr/local/include/eigen3'),
    ):
        if (cand / 'Eigen' / 'Core').is_file():
            return cand
    return None


def compile_solver_native(
    out_dir: Optional[Path] = None,
    *,
    use_eigen: Optional[bool] = None,
) -> Path:
    """Compile ``sketch_lm_kernel.cpp`` into a shared library using g++/clang++/cl."""
    src = _source_path()
    if not src.is_file():
        raise FileNotFoundError(f'Missing native solver source: {src}')
    target_dir = Path(out_dir) if out_dir is not None else src.parent.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / _default_lib_name()

    eigen_inc = _find_eigen_include() if use_eigen is not False else None
    if use_eigen is True and eigen_inc is None:
        raise FileNotFoundError('Eigen3 headers not found')

    sys_name = platform.system()
    if sys_name == 'Windows' and shutil.which('cl'):
        cmd = ['cl', '/std:c++20', '/O2', '/openmp', '/LD', '/EHsc', str(src), f'/Fe:{out_path}']
        if eigen_inc is not None:
            cmd.extend([f'/I{eigen_inc}', '/DKENFORMA_USE_EIGEN'])
    else:
        cxx = shutil.which('g++') or shutil.which('clang++')
        if not cxx:
            raise RuntimeError('No C++20 compiler (g++/clang++/cl) found on PATH')
        cmd = [cxx, '-std=c++20', '-O3', '-shared', '-fPIC']
        if sys_name != 'Darwin':
            cmd.append('-fopenmp')
        if eigen_inc is not None:
            cmd.extend([f'-I{eigen_inc}', '-DKENFORMA_USE_EIGEN'])
        cmd.extend([str(src), '-o', str(out_path)])

    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out_path


def pack_analytic_rows(
    rows: list[Any],
) -> Optional[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Pack ``AnalyticConstraintSystem._rows`` into contiguous C-ABI arrays."""
    m = len(rows)
    ops = np.empty(m, dtype=np.int32)
    idx = np.full((m, IDX_STRIDE), -1, dtype=np.int32)
    consts = np.zeros((m, CONST_STRIDE), dtype=np.float64)
    for i, row in enumerate(rows):
        code = _OP_CODE_MAP.get(row.op)
        if code is None:
            return None
        ops[i] = code
        if row.op == 'linear':
            n_terms = len(row.idx)
            if n_terms > 4 or len(row.c) > CONST_STRIDE:
                return None
            for k, ai in enumerate(row.idx):
                idx[i, k] = int(ai)
            idx[i, 4] = int(n_terms)
            for k, cv in enumerate(row.c):
                consts[i, k] = float(cv)
        else:
            if len(row.idx) > IDX_STRIDE or len(row.c) > CONST_STRIDE:
                return None
            for k, ai in enumerate(row.idx):
                idx[i, k] = int(ai)
            for k, cv in enumerate(row.c):
                consts[i, k] = float(cv)
    return (
        np.ascontiguousarray(ops, dtype=np.int32),
        np.ascontiguousarray(idx, dtype=np.int32),
        np.ascontiguousarray(consts, dtype=np.float64),
    )


def eval_rj_native(
    ops: np.ndarray,
    idx: np.ndarray,
    consts: np.ndarray,
    base_values: np.ndarray,
    free_to_all: np.ndarray,
    all_to_free: np.ndarray,
    x_free: np.ndarray,
    *,
    need_jacobian: bool = True,
    lib_path: Optional[Path] = None,
) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """Evaluate ``(r, J)`` via C++20 native kernel (GIL released)."""
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    ops_c = np.ascontiguousarray(ops, dtype=np.int32)
    idx_c = np.ascontiguousarray(idx, dtype=np.int32)
    c_c = np.ascontiguousarray(consts, dtype=np.float64)
    bv_c = np.ascontiguousarray(base_values, dtype=np.float64)
    f2a_c = np.ascontiguousarray(free_to_all, dtype=np.int32)
    a2f_c = np.ascontiguousarray(all_to_free, dtype=np.int32)
    x_c = np.ascontiguousarray(x_free, dtype=np.float64)

    n_rows = int(ops_c.shape[0])
    n_all = int(bv_c.shape[0])
    n_free = int(f2a_c.shape[0])
    out_r = np.empty(n_rows, dtype=np.float64)
    out_j = np.empty((n_rows, n_free), dtype=np.float64) if need_jacobian else np.empty((0, 0), dtype=np.float64)

    rc = lib.kf_sketch_eval_rj(
        n_rows,
        ops_c.ctypes.data_as(_C_INT32_P),
        idx_c.ctypes.data_as(_C_INT32_P),
        c_c.ctypes.data_as(_C_DOUBLE_P),
        n_all,
        bv_c.ctypes.data_as(_C_DOUBLE_P),
        n_free,
        f2a_c.ctypes.data_as(_C_INT32_P),
        a2f_c.ctypes.data_as(_C_INT32_P),
        x_c.ctypes.data_as(_C_DOUBLE_P) if n_free > 0 else None,
        out_r.ctypes.data_as(_C_DOUBLE_P),
        out_j.ctypes.data_as(_C_DOUBLE_P) if (need_jacobian and n_free > 0) else None,
    )
    if rc != 0:
        return None
    return out_r, out_j


def solve_lm_native(
    ops: np.ndarray,
    idx: np.ndarray,
    consts: np.ndarray,
    base_values: np.ndarray,
    free_to_all: np.ndarray,
    all_to_free: np.ndarray,
    x_init: np.ndarray,
    *,
    max_iter: int = 100,
    tol: float = 1e-10,
    damping_init: float = 1e-6,
    lib_path: Optional[Path] = None,
) -> Optional[tuple[np.ndarray, float, int, bool]]:
    """Run damped Levenberg-Marquardt in C++20 (GIL released)."""
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    ops_c = np.ascontiguousarray(ops, dtype=np.int32)
    idx_c = np.ascontiguousarray(idx, dtype=np.int32)
    c_c = np.ascontiguousarray(consts, dtype=np.float64)
    bv_c = np.ascontiguousarray(base_values, dtype=np.float64)
    f2a_c = np.ascontiguousarray(free_to_all, dtype=np.int32)
    a2f_c = np.ascontiguousarray(all_to_free, dtype=np.int32)
    x0_c = np.ascontiguousarray(x_init, dtype=np.float64)

    n_rows = int(ops_c.shape[0])
    n_all = int(bv_c.shape[0])
    n_free = int(f2a_c.shape[0])
    out_x = np.empty(n_free, dtype=np.float64)
    out_rms = ctypes.c_double(0.0)
    out_iters = ctypes.c_int32(0)

    rc = lib.kf_sketch_solve_lm(
        n_rows,
        ops_c.ctypes.data_as(_C_INT32_P),
        idx_c.ctypes.data_as(_C_INT32_P),
        c_c.ctypes.data_as(_C_DOUBLE_P),
        n_all,
        bv_c.ctypes.data_as(_C_DOUBLE_P),
        n_free,
        f2a_c.ctypes.data_as(_C_INT32_P),
        a2f_c.ctypes.data_as(_C_INT32_P),
        x0_c.ctypes.data_as(_C_DOUBLE_P) if n_free > 0 else None,
        int(max_iter),
        float(tol),
        float(damping_init),
        out_x.ctypes.data_as(_C_DOUBLE_P) if n_free > 0 else None,
        ctypes.byref(out_rms),
        ctypes.byref(out_iters),
    )
    if rc < 0:
        return None
    return out_x, float(out_rms.value), int(out_iters.value), bool(rc == 1)


def batch_solve_lm_native(
    ops: np.ndarray,
    idx: np.ndarray,
    consts_batch: np.ndarray,
    base_values: np.ndarray,
    free_to_all: np.ndarray,
    all_to_free: np.ndarray,
    x_init_batch: np.ndarray,
    *,
    max_iter: int = 100,
    tol: float = 1e-10,
    damping_init: float = 1e-6,
    lib_path: Optional[Path] = None,
) -> Optional[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """Run OpenMP multi-core batch Levenberg-Marquardt in C++20 (GIL released).

    ``consts_batch`` may be either shape ``(n_rows, 6)`` (shared across batch)
    or ``(n_batch, n_rows, 6)`` (per-target parametric sweep).
    """
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    ops_c = np.ascontiguousarray(ops, dtype=np.int32)
    idx_c = np.ascontiguousarray(idx, dtype=np.int32)
    cb_c = np.ascontiguousarray(consts_batch, dtype=np.float64)
    bv_c = np.ascontiguousarray(base_values, dtype=np.float64)
    f2a_c = np.ascontiguousarray(free_to_all, dtype=np.int32)
    a2f_c = np.ascontiguousarray(all_to_free, dtype=np.int32)
    x0_c = np.ascontiguousarray(x_init_batch, dtype=np.float64)

    n_batch = int(x0_c.shape[0])
    n_rows = int(ops_c.shape[0])
    n_all = int(bv_c.shape[0])
    n_free = int(f2a_c.shape[0])
    c_per_batch = 1 if cb_c.ndim == 3 else 0

    out_x = np.empty((n_batch, n_free), dtype=np.float64)
    out_rms = np.empty(n_batch, dtype=np.float64)
    out_iters = np.empty(n_batch, dtype=np.int32)
    out_conv = np.empty(n_batch, dtype=np.int32)

    rc = lib.kf_sketch_batch_solve_lm(
        n_batch,
        n_rows,
        ops_c.ctypes.data_as(_C_INT32_P),
        idx_c.ctypes.data_as(_C_INT32_P),
        c_per_batch,
        cb_c.ctypes.data_as(_C_DOUBLE_P),
        n_all,
        bv_c.ctypes.data_as(_C_DOUBLE_P),
        n_free,
        f2a_c.ctypes.data_as(_C_INT32_P),
        a2f_c.ctypes.data_as(_C_INT32_P),
        x0_c.ctypes.data_as(_C_DOUBLE_P) if (n_batch > 0 and n_free > 0) else None,
        int(max_iter),
        float(tol),
        float(damping_init),
        out_x.ctypes.data_as(_C_DOUBLE_P) if (n_batch > 0 and n_free > 0) else None,
        out_rms.ctypes.data_as(_C_DOUBLE_P),
        out_iters.ctypes.data_as(_C_INT32_P),
        out_conv.ctypes.data_as(_C_INT32_P),
    )
    if rc != 0:
        return None
    return out_x, out_rms, out_iters, out_conv.astype(bool)
