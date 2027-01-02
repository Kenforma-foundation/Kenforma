"""Safe ctypes + zero-copy NumPy bridge to ``assembly_mate_kernel.cpp``.

Exposes the C++20 + Eigen + OpenMP SE(3) tangent-space Levenberg-Marquardt
assembly mate solver compiled into ``libkenforma_native``. Respects
``KENFORMA_DISABLE_NATIVE=1`` and ``KENFORMA_NATIVE=0`` opt-outs and returns
``None`` cleanly when unavailable or when an assembly contains unsupported
mate types. Zero eager OCC, PyQt6, SymPy, or JAX imports.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import math
import os
from pathlib import Path
import platform
from typing import Any, Optional, Sequence

import numpy as np

NATIVE_ENV = 'KENFORMA_NATIVE'
DISABLE_NATIVE_ENV = 'KENFORMA_DISABLE_NATIVE'
NATIVE_LIB_ENV = 'KENFORMA_NATIVE_LIB'

_MATE_KIND_CODES: dict[str, int] = {
    'COINCIDENT': 0,
    'OFFSET': 1,
    'ALIGNED': 2,
    'CONCENTRIC': 3,
    'ANGLE': 4,
    'PARALLEL': 5,
    'PERPENDICULAR': 6,
    'TANGENT': 7,
    'FRAME': 8,
}

SUPPORTED_NATIVE_MATE_KINDS: frozenset[str] = frozenset(_MATE_KIND_CODES) | {'FIXED'}

_LIB_CACHE: dict[str, Any] = {'loaded': False, 'lib': None, 'path': None}
_C_INT32_P = ctypes.POINTER(ctypes.c_int32)
_C_DOUBLE_P = ctypes.POINTER(ctypes.c_double)


@dataclass
class NativeMateSolveOutput:
    """Result returned by :func:`solve_assembly_mates_native`."""

    transforms: dict[str, np.ndarray]
    rms: float
    n_iter: int
    n_rows: int
    converged: bool


def native_mate_solver_enabled() -> bool:
    """Return False when ``KENFORMA_DISABLE_NATIVE=1`` or ``KENFORMA_NATIVE=0``."""
    disable = os.environ.get(DISABLE_NATIVE_ENV, '').strip().lower()
    if disable in ('1', 'true', 'yes', 'on'):
        return False
    enabled = os.environ.get(NATIVE_ENV, '1').strip().lower()
    return enabled not in ('0', 'false', 'no', 'off')


def _default_lib_name() -> str:
    sys_name = platform.system()
    if sys_name == 'Windows':
        return 'kenforma_native.dll'
    if sys_name == 'Darwin':
        return 'libkenforma_native.dylib'
    return 'libkenforma_native.so'


def _candidate_lib_paths() -> list[Path]:
    paths: list[Path] = []
    override = os.environ.get(NATIVE_LIB_ENV, '').strip()
    if override:
        paths.append(Path(override))
    here = Path(__file__).resolve().parent
    paths.append(here / _default_lib_name())
    paths.append(here / 'build' / _default_lib_name())
    return paths


def _configure_signatures(lib: ctypes.CDLL) -> Optional[ctypes.CDLL]:
    if not hasattr(lib, 'kf_mate_solve_se3') or not hasattr(lib, 'kf_mate_kernel_info'):
        return None
    lib.kf_mate_kernel_info.argtypes = [_C_INT32_P, _C_INT32_P, _C_INT32_P]
    lib.kf_mate_kernel_info.restype = ctypes.c_int32

    lib.kf_mate_solve_se3.argtypes = [
        ctypes.c_int32, ctypes.c_int32, _C_DOUBLE_P,
        ctypes.c_int32, _C_INT32_P, _C_INT32_P, _C_INT32_P,
        _C_DOUBLE_P, _C_DOUBLE_P,
        ctypes.c_int32, ctypes.c_double, ctypes.c_double,
        _C_DOUBLE_P, _C_INT32_P, _C_INT32_P,
    ]
    lib.kf_mate_solve_se3.restype = ctypes.c_int32
    return lib


def reset_mate_solver_native_cache() -> None:
    """Clear the cached ctypes handle (for tests and dynamic rebuilds)."""
    _LIB_CACHE['loaded'] = False
    _LIB_CACHE['lib'] = None
    _LIB_CACHE['path'] = None


def _load_lib(lib_path: Optional[Path] = None) -> Optional[ctypes.CDLL]:
    if not native_mate_solver_enabled():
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
                if lib is not None:
                    _LIB_CACHE['lib'] = lib
                    _LIB_CACHE['path'] = cand
                    return lib
            except OSError:
                continue
    return None


def is_mate_solver_native_available(lib_path: Optional[Path] = None) -> bool:
    """Return True iff the native C++20/Eigen/OpenMP SE(3) mate solver is loadable."""
    return _load_lib(lib_path) is not None


def mate_solver_native_info(lib_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    """Return OpenMP/Eigen/thread info from the native mate kernel, or None."""
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    omp_flag = ctypes.c_int32(0)
    eigen_flag = ctypes.c_int32(0)
    max_threads = ctypes.c_int32(1)
    lib.kf_mate_kernel_info(
        ctypes.byref(omp_flag), ctypes.byref(eigen_flag), ctypes.byref(max_threads),
    )
    return {
        'openmp': bool(omp_flag.value),
        'eigen': bool(eigen_flag.value),
        'max_threads': int(max_threads.value),
        'path': str(lib_path or _LIB_CACHE.get('path') or ''),
    }


def _kind_name(kind: Any) -> str:
    return kind.name if hasattr(kind, 'name') else str(kind)


def can_solve_mates_native(mates: Sequence[Any]) -> bool:
    """Return True iff every mate in ``mates`` is supported by the native SE(3) kernel."""
    if not mates:
        return False
    for mc in mates:
        name = _kind_name(getattr(mc, 'kind', ''))
        if name not in SUPPORTED_NATIVE_MATE_KINDS:
            return False
    return True


def _pack_mates(
    free_insts: Sequence[Any],
    all_transforms: dict[str, np.ndarray],
    mates: Sequence[Any],
    initial_transforms: Optional[dict[str, np.ndarray]] = None,
) -> Optional[tuple[list[str], int, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    from kenforma.assembly import (
        AxisRef,
        FaceRef,
        FrameRef,
        _angle_direction_local,
        angle_align_sense,
    )

    body_names: list[str] = [inst.name for inst in free_insts]
    name_to_idx: dict[str, int] = {name: idx for idx, name in enumerate(body_names)}
    n_free = len(body_names)

    for name in all_transforms:
        if name not in name_to_idx:
            name_to_idx[name] = len(body_names)
            body_names.append(name)

    src_transforms = initial_transforms if initial_transforms is not None else all_transforms
    n_bodies = len(body_names)
    body_T = np.empty((n_bodies, 12), dtype=np.float64)
    for idx, name in enumerate(body_names):
        T = np.asarray(src_transforms.get(name, all_transforms[name]), dtype=np.float64)
        body_T[idx, 0:4] = T[0, 0:4]
        body_T[idx, 4:8] = T[1, 0:4]
        body_T[idx, 8:12] = T[2, 0:4]

    kinds: list[int] = []
    ba_list: list[int] = []
    bb_list: list[int] = []
    geom_rows: list[np.ndarray] = []
    param_rows: list[tuple[float, float, float]] = []

    for mc in mates:
        kname = _kind_name(getattr(mc, 'kind', ''))
        if kname == 'FIXED':
            continue
        code = _MATE_KIND_CODES.get(kname)
        if code is None:
            return None
        ea, eb = getattr(mc, 'entity_a', None), getattr(mc, 'entity_b', None)
        if ea is None or eb is None:
            continue
        ia = name_to_idx.get(ea.instance.name)
        ib = name_to_idx.get(eb.instance.name)
        if ia is None or ib is None:
            return None

        g = np.zeros(18, dtype=np.float64)
        scalar = 0.0
        sense = 0.0
        cos_ang = 0.0

        if kname in ('COINCIDENT', 'OFFSET'):
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                return None
            g[0:3] = np.asarray(ea.point_local, dtype=np.float64)
            g[3:6] = np.asarray(ea.normal_local, dtype=np.float64)
            g[6:9] = np.asarray(eb.point_local, dtype=np.float64)
            g[9:12] = np.asarray(eb.normal_local, dtype=np.float64)
            if kname == 'OFFSET':
                scalar = float(getattr(mc, 'offset_si', 0.0))
            else:
                s = getattr(mc, 'sense', None)
                sense = 0.0 if s is None else float(s)

        elif kname == 'ALIGNED':
            if not (isinstance(ea, AxisRef) and isinstance(eb, AxisRef)):
                return None
            g[3:6] = np.asarray(ea.direction_local, dtype=np.float64)
            g[9:12] = np.asarray(eb.direction_local, dtype=np.float64)
            s = getattr(mc, 'sense', None)
            sense = 0.0 if s is None else float(s)

        elif kname == 'CONCENTRIC':
            if not (isinstance(ea, AxisRef) and isinstance(eb, AxisRef)):
                return None
            g[0:3] = np.asarray(ea.point_local, dtype=np.float64)
            g[3:6] = np.asarray(ea.direction_local, dtype=np.float64)
            g[6:9] = np.asarray(eb.point_local, dtype=np.float64)
            g[9:12] = np.asarray(eb.direction_local, dtype=np.float64)
            s = getattr(mc, 'sense', None)
            sense = 0.0 if s is None else float(s)

        elif kname == 'ANGLE':
            da = _angle_direction_local(ea)
            db = _angle_direction_local(eb)
            if da is None or db is None:
                return None
            g[3:6] = np.asarray(da, dtype=np.float64)
            g[9:12] = np.asarray(db, dtype=np.float64)
            ang = float(getattr(mc, 'angle_rad', 0.0))
            scalar = ang
            s = angle_align_sense(ang)
            sense = 0.0 if s is None else float(s)
            cos_ang = math.cos(ang)

        elif kname in ('PARALLEL', 'PERPENDICULAR'):
            if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
                return None
            g[3:6] = np.asarray(ea.normal_local, dtype=np.float64)
            g[9:12] = np.asarray(eb.normal_local, dtype=np.float64)

        elif kname == 'TANGENT':
            if not (isinstance(ea, FaceRef) and isinstance(eb, AxisRef)):
                return None
            g[0:3] = np.asarray(ea.point_local, dtype=np.float64)
            g[3:6] = np.asarray(ea.normal_local, dtype=np.float64)
            g[6:9] = np.asarray(eb.point_local, dtype=np.float64)
            g[9:12] = np.asarray(eb.direction_local, dtype=np.float64)
            scalar = float(getattr(mc, 'radius_si', 0.0))

        elif kname == 'FRAME':
            if not (isinstance(ea, FrameRef) and isinstance(eb, FrameRef)):
                return None
            g[0:3] = np.asarray(ea.origin_local, dtype=np.float64)
            g[3:6] = np.asarray(ea.x_dir_local, dtype=np.float64)
            g[6:9] = np.asarray(eb.origin_local, dtype=np.float64)
            g[9:12] = np.asarray(eb.x_dir_local, dtype=np.float64)
            g[12:15] = np.asarray(ea.y_dir_local, dtype=np.float64)
            g[15:18] = np.asarray(eb.y_dir_local, dtype=np.float64)
        else:
            return None

        kinds.append(code)
        ba_list.append(ia)
        bb_list.append(ib)
        geom_rows.append(g)
        param_rows.append((scalar, sense, cos_ang))

    n_packed = len(kinds)
    if n_packed == 0:
        return (
            body_names,
            n_free,
            np.ascontiguousarray(body_T, dtype=np.float64),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.int32),
            np.empty((0, 18), dtype=np.float64),
            np.empty((0, 3), dtype=np.float64),
        )

    return (
        body_names,
        n_free,
        np.ascontiguousarray(body_T, dtype=np.float64),
        np.ascontiguousarray(kinds, dtype=np.int32),
        np.ascontiguousarray(ba_list, dtype=np.int32),
        np.ascontiguousarray(bb_list, dtype=np.int32),
        np.ascontiguousarray(np.vstack(geom_rows), dtype=np.float64),
        np.ascontiguousarray(param_rows, dtype=np.float64),
    )


def solve_assembly_mates_native(
    free_insts: Sequence[Any],
    all_transforms: dict[str, np.ndarray],
    mates: Sequence[Any],
    *,
    initial_transforms: Optional[dict[str, np.ndarray]] = None,
    tol: float = 1e-8,
    max_iter: int = 200,
    damping_init: float = 1e-6,
    lib_path: Optional[Path] = None,
) -> Optional[NativeMateSolveOutput]:
    """Solve 6-DOF assembly mates via C++20/Eigen/OpenMP SE(3) Levenberg-Marquardt."""
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    packed = _pack_mates(free_insts, all_transforms, mates, initial_transforms=initial_transforms)
    if packed is None:
        return None
    body_names, n_free, body_T, kinds, ba, bb, geom, params = packed
    n_bodies = len(body_names)
    n_mates = int(kinds.shape[0])

    out_rms = ctypes.c_double(0.0)
    out_iters = ctypes.c_int32(0)
    out_n_rows = ctypes.c_int32(0)

    rc = lib.kf_mate_solve_se3(
        n_bodies,
        n_free,
        body_T.ctypes.data_as(_C_DOUBLE_P),
        n_mates,
        kinds.ctypes.data_as(_C_INT32_P) if n_mates > 0 else None,
        ba.ctypes.data_as(_C_INT32_P) if n_mates > 0 else None,
        bb.ctypes.data_as(_C_INT32_P) if n_mates > 0 else None,
        geom.ctypes.data_as(_C_DOUBLE_P) if n_mates > 0 else None,
        params.ctypes.data_as(_C_DOUBLE_P) if n_mates > 0 else None,
        int(max_iter),
        float(tol),
        float(damping_init),
        ctypes.byref(out_rms),
        ctypes.byref(out_iters),
        ctypes.byref(out_n_rows),
    )
    if rc < 0:
        return None

    solved_transforms: dict[str, np.ndarray] = {}
    for idx in range(n_free):
        T = np.eye(4, dtype=np.float64)
        T[0, 0:4] = body_T[idx, 0:4]
        T[1, 0:4] = body_T[idx, 4:8]
        T[2, 0:4] = body_T[idx, 8:12]
        solved_transforms[body_names[idx]] = T

    return NativeMateSolveOutput(
        transforms=solved_transforms,
        rms=float(out_rms.value),
        n_iter=int(out_iters.value),
        n_rows=int(out_n_rows.value),
        converged=bool(rc == 1),
    )
