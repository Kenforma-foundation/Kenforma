"""Safe ctypes + zero-copy NumPy bridge to ``mesh_raycast.cpp``.

Exposes the C++20 + OpenMP flat binned-SAH Triangle-BVH raycaster and vertex
snap engine compiled into ``libkenforma_native``, with an exact pure-NumPy
Möller–Trumbore fallback when native is unavailable or disabled via
``KENFORMA_DISABLE_NATIVE=1`` / ``KENFORMA_NATIVE=0``.

Zero eager OCC, PyQt6, OpenGL, SymPy, or JAX imports at module load.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import math
import os
from pathlib import Path
import platform
from typing import Any, Optional

import numpy as np

NATIVE_ENV = 'KENFORMA_NATIVE'
DISABLE_NATIVE_ENV = 'KENFORMA_DISABLE_NATIVE'
NATIVE_LIB_ENV = 'KENFORMA_NATIVE_LIB'

_LIB_CACHE: dict[str, Any] = {'loaded': False, 'lib': None, 'path': None}
_C_INT32_P = ctypes.POINTER(ctypes.c_int32)
_C_FLOAT_P = ctypes.POINTER(ctypes.c_float)
_C_DOUBLE_P = ctypes.POINTER(ctypes.c_double)


@dataclass(frozen=True)
class RayHitResult:
    """Closest triangle raycast + vertex snap result."""

    hit: bool
    t: float
    tri_idx: int
    u: float
    v: float
    point: np.ndarray            # (3,) float64
    normal: np.ndarray           # (3,) float64
    nearest_vertex_idx: int
    nearest_vertex_dist: float
    instance_idx: int = -1


def _miss_result() -> RayHitResult:
    return RayHitResult(
        hit=False,
        t=math.inf,
        tri_idx=-1,
        u=0.0,
        v=0.0,
        point=np.zeros(3, dtype=np.float64),
        normal=np.array([0.0, 0.0, 1.0], dtype=np.float64),
        nearest_vertex_idx=-1,
        nearest_vertex_dist=math.inf,
        instance_idx=-1,
    )


def raycast_native_enabled() -> bool:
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
    required = (
        'kf_bvh_kernel_info',
        'kf_bvh_build',
        'kf_bvh_free',
        'kf_bvh_stats',
        'kf_bvh_raycast_batch',
        'kf_bvh_raycast_instances',
    )
    if not all(hasattr(lib, fn) for fn in required):
        return None

    lib.kf_bvh_kernel_info.argtypes = [_C_INT32_P, _C_INT32_P]
    lib.kf_bvh_kernel_info.restype = ctypes.c_int32

    lib.kf_bvh_build.argtypes = [
        ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32, _C_INT32_P, ctypes.c_int32,
    ]
    lib.kf_bvh_build.restype = ctypes.c_void_p

    lib.kf_bvh_free.argtypes = [ctypes.c_void_p]
    lib.kf_bvh_free.restype = None

    lib.kf_bvh_stats.argtypes = [ctypes.c_void_p, _C_INT32_P, _C_INT32_P, _C_FLOAT_P]
    lib.kf_bvh_stats.restype = ctypes.c_int32

    lib.kf_bvh_raycast_batch.argtypes = [
        ctypes.c_void_p, ctypes.c_int32,
        _C_DOUBLE_P, _C_DOUBLE_P,
        ctypes.c_double, ctypes.c_double,
        _C_INT32_P, _C_DOUBLE_P, _C_INT32_P, _C_DOUBLE_P, _C_DOUBLE_P,
        _C_DOUBLE_P, _C_DOUBLE_P, _C_INT32_P, _C_DOUBLE_P,
    ]
    lib.kf_bvh_raycast_batch.restype = ctypes.c_int32

    lib.kf_bvh_raycast_instances.argtypes = [
        ctypes.c_void_p, _C_DOUBLE_P, _C_DOUBLE_P,
        ctypes.c_double, ctypes.c_double,
        ctypes.c_int32, _C_DOUBLE_P,
        _C_INT32_P, _C_INT32_P, _C_DOUBLE_P, _C_INT32_P,
        _C_DOUBLE_P, _C_DOUBLE_P, _C_DOUBLE_P, _C_DOUBLE_P,
        _C_INT32_P, _C_DOUBLE_P,
    ]
    lib.kf_bvh_raycast_instances.restype = ctypes.c_int32
    return lib


def reset_raycast_native_cache() -> None:
    """Clear the cached ctypes handle (for tests and dynamic rebuilds)."""
    _LIB_CACHE['loaded'] = False
    _LIB_CACHE['lib'] = None
    _LIB_CACHE['path'] = None


def _load_lib(lib_path: Optional[Path] = None) -> Optional[ctypes.CDLL]:
    if not raycast_native_enabled():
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


def is_raycast_native_available(lib_path: Optional[Path] = None) -> bool:
    """Return True iff the native C++20/OpenMP Triangle-BVH raycaster is loadable."""
    return _load_lib(lib_path) is not None


def raycast_native_info(lib_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    """Return OpenMP/thread metadata from the native raycast kernel, or None."""
    lib = _load_lib(lib_path)
    if lib is None:
        return None
    omp_flag = ctypes.c_int32(0)
    max_threads = ctypes.c_int32(1)
    lib.kf_bvh_kernel_info(ctypes.byref(omp_flag), ctypes.byref(max_threads))
    return {
        'openmp': bool(omp_flag.value),
        'max_threads': int(max_threads.value),
        'path': str(lib_path or _LIB_CACHE.get('path') or ''),
    }


def _raycast_single_numpy(
    verts: np.ndarray,
    tris: np.ndarray,
    origin: np.ndarray,
    direction: np.ndarray,
    t_min: float,
    t_max: float,
) -> RayHitResult:
    """Exact pure-NumPy Möller–Trumbore fallback matching mesh_raycast.cpp."""
    if tris.shape[0] == 0 or verts.shape[0] == 0:
        return _miss_result()
    orig = np.asarray(origin, dtype=np.float64).reshape(3)
    d = np.asarray(direction, dtype=np.float64).reshape(3)

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    e1 = v1 - v0
    e2 = v2 - v0
    h = np.cross(d, e2)
    a = np.einsum('ij,ij->i', e1, h)
    valid = np.abs(a) > 1e-12
    if not np.any(valid):
        return _miss_result()

    idx_v = np.nonzero(valid)[0]
    f = 1.0 / a[idx_v]
    s = orig - v0[idx_v]
    u = f * np.einsum('ij,ij->i', s, h[idx_v])
    m1 = (u >= 0.0) & (u <= 1.0)
    if not np.any(m1):
        return _miss_result()

    idx_v = idx_v[m1]
    f = f[m1]
    s = s[m1]
    u = u[m1]
    q = np.cross(s, e1[idx_v])
    v = f * np.dot(q, d)
    m2 = (v >= 0.0) & (u + v <= 1.0)
    if not np.any(m2):
        return _miss_result()

    idx_v = idx_v[m2]
    f = f[m2]
    u = u[m2]
    v = v[m2]
    q = q[m2]
    t = f * np.einsum('ij,ij->i', e2[idx_v], q)
    m3 = (t >= float(t_min)) & (t < float(t_max))
    if not np.any(m3):
        return _miss_result()

    idx_v = idx_v[m3]
    t = t[m3]
    u = u[m3]
    v = v[m3]
    best_k = int(np.argmin(t))
    tri_idx = int(idx_v[best_k])
    best_t = float(t[best_k])
    best_u = float(u[best_k])
    best_v = float(v[best_k])

    hp = orig + best_t * d
    i0, i1, i2 = int(tris[tri_idx, 0]), int(tris[tri_idx, 1]), int(tris[tri_idx, 2])
    p0, p1, p2 = verts[i0], verts[i1], verts[i2]
    n = np.cross(p1 - p0, p2 - p0)
    nlen = float(np.linalg.norm(n))
    n = (n / nlen) if nlen > 1e-15 else np.array([0.0, 0.0, 1.0], dtype=np.float64)

    dists = [
        (float(np.linalg.norm(hp - p0)), i0),
        (float(np.linalg.norm(hp - p1)), i1),
        (float(np.linalg.norm(hp - p2)), i2),
    ]
    nv_dist, nv_idx = min(dists, key=lambda pair: pair[0])
    return RayHitResult(
        hit=True,
        t=best_t,
        tri_idx=tri_idx,
        u=best_u,
        v=best_v,
        point=hp,
        normal=n,
        nearest_vertex_idx=nv_idx,
        nearest_vertex_dist=nv_dist,
        instance_idx=-1,
    )


class TriangleBVH:
    """Flat SAH Triangle-BVH handle with automatic C++20/OpenMP & NumPy fallback."""

    def __init__(
        self,
        vertices: np.ndarray,
        indices: np.ndarray,
        *,
        lib_path: Optional[Path] = None,
    ) -> None:
        raw_v = np.asarray(vertices)
        if raw_v.dtype == np.float32:
            v_native = np.ascontiguousarray(raw_v, dtype=np.float32).reshape(-1, 3)
            is_f64 = 0
        else:
            v_native = np.ascontiguousarray(raw_v, dtype=np.float64).reshape(-1, 3)
            is_f64 = 1
        tris = np.ascontiguousarray(indices, dtype=np.int32).reshape(-1, 3)

        self._verts_f64 = np.ascontiguousarray(v_native, dtype=np.float64)
        self._tris = tris
        self._lib: Optional[ctypes.CDLL] = _load_lib(lib_path)
        self._handle: Optional[int] = None

        if self._lib is not None and v_native.shape[0] > 0 and tris.shape[0] > 0:
            ptr = self._lib.kf_bvh_build(
                ctypes.c_void_p(v_native.ctypes.data),
                int(v_native.shape[0]),
                is_f64,
                tris.ctypes.data_as(_C_INT32_P),
                int(tris.shape[0]),
            )
            if ptr:
                self._handle = int(ptr)

    @property
    def using_native(self) -> bool:
        return self._handle is not None and self._lib is not None

    @property
    def n_triangles(self) -> int:
        return int(self._tris.shape[0])

    def close(self) -> None:
        if self._handle is not None and self._lib is not None:
            self._lib.kf_bvh_free(ctypes.c_void_p(self._handle))
            self._handle = None

    def __enter__(self) -> 'TriangleBVH':
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def stats(self) -> dict[str, Any]:
        if self.using_native and self._lib is not None and self._handle is not None:
            n_nodes = ctypes.c_int32(0)
            n_tris = ctypes.c_int32(0)
            bbox = (ctypes.c_float * 6)()
            self._lib.kf_bvh_stats(
                ctypes.c_void_p(self._handle),
                ctypes.byref(n_nodes),
                ctypes.byref(n_tris),
                bbox,
            )
            return {
                'native': True,
                'n_nodes': int(n_nodes.value),
                'n_tris': int(n_tris.value),
                'bbox': tuple(float(bbox[i]) for i in range(6)),
            }
        if self._verts_f64.shape[0] > 0:
            lo = np.min(self._verts_f64, axis=0)
            hi = np.max(self._verts_f64, axis=0)
            bbox_t = (float(lo[0]), float(lo[1]), float(lo[2]), float(hi[0]), float(hi[1]), float(hi[2]))
        else:
            bbox_t = (math.inf, math.inf, math.inf, -math.inf, -math.inf, -math.inf)
        return {'native': False, 'n_nodes': 0, 'n_tris': int(self._tris.shape[0]), 'bbox': bbox_t}

    def raycast_batch(
        self,
        ray_origins: np.ndarray,
        ray_dirs: np.ndarray,
        *,
        t_min: float = 0.0,
        t_max: float = math.inf,
    ) -> dict[str, np.ndarray]:
        origins = np.ascontiguousarray(ray_origins, dtype=np.float64).reshape(-1, 3)
        dirs = np.ascontiguousarray(ray_dirs, dtype=np.float64).reshape(-1, 3)
        n_rays = int(origins.shape[0])
        if dirs.shape[0] != n_rays:
            raise ValueError(f'ray_origins ({n_rays}) and ray_dirs ({dirs.shape[0]}) count mismatch')

        out_hit = np.zeros(n_rays, dtype=np.int32)
        out_t = np.full(n_rays, math.inf, dtype=np.float64)
        out_tri = np.full(n_rays, -1, dtype=np.int32)
        out_u = np.zeros(n_rays, dtype=np.float64)
        out_v = np.zeros(n_rays, dtype=np.float64)
        out_pt = np.zeros((n_rays, 3), dtype=np.float64)
        out_n = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float64), (n_rays, 1))
        out_nv = np.full(n_rays, -1, dtype=np.int32)
        out_nvd = np.full(n_rays, math.inf, dtype=np.float64)

        if n_rays == 0:
            return {
                'hit': out_hit.astype(bool),
                't': out_t,
                'tri_idx': out_tri,
                'u': out_u,
                'v': out_v,
                'point': out_pt,
                'normal': out_n,
                'nearest_vertex_idx': out_nv,
                'nearest_vertex_dist': out_nvd,
            }

        if self.using_native and self._lib is not None and self._handle is not None:
            rc = self._lib.kf_bvh_raycast_batch(
                ctypes.c_void_p(self._handle),
                n_rays,
                origins.ctypes.data_as(_C_DOUBLE_P),
                dirs.ctypes.data_as(_C_DOUBLE_P),
                float(t_min),
                float(t_max),
                out_hit.ctypes.data_as(_C_INT32_P),
                out_t.ctypes.data_as(_C_DOUBLE_P),
                out_tri.ctypes.data_as(_C_INT32_P),
                out_u.ctypes.data_as(_C_DOUBLE_P),
                out_v.ctypes.data_as(_C_DOUBLE_P),
                out_pt.ctypes.data_as(_C_DOUBLE_P),
                out_n.ctypes.data_as(_C_DOUBLE_P),
                out_nv.ctypes.data_as(_C_INT32_P),
                out_nvd.ctypes.data_as(_C_DOUBLE_P),
            )
            if rc == 0:
                return {
                    'hit': out_hit.astype(bool),
                    't': out_t,
                    'tri_idx': out_tri,
                    'u': out_u,
                    'v': out_v,
                    'point': out_pt,
                    'normal': out_n,
                    'nearest_vertex_idx': out_nv,
                    'nearest_vertex_dist': out_nvd,
                }

        for r in range(n_rays):
            res = _raycast_single_numpy(self._verts_f64, self._tris, origins[r], dirs[r], t_min, t_max)
            out_hit[r] = 1 if res.hit else 0
            out_t[r] = res.t
            out_tri[r] = res.tri_idx
            out_u[r] = res.u
            out_v[r] = res.v
            out_pt[r] = res.point
            out_n[r] = res.normal
            out_nv[r] = res.nearest_vertex_idx
            out_nvd[r] = res.nearest_vertex_dist

        return {
            'hit': out_hit.astype(bool),
            't': out_t,
            'tri_idx': out_tri,
            'u': out_u,
            'v': out_v,
            'point': out_pt,
            'normal': out_n,
            'nearest_vertex_idx': out_nv,
            'nearest_vertex_dist': out_nvd,
        }

    def raycast(
        self,
        ray_origin: np.ndarray,
        ray_dir: np.ndarray,
        *,
        t_min: float = 0.0,
        t_max: float = math.inf,
    ) -> RayHitResult:
        batch = self.raycast_batch(
            np.asarray(ray_origin, dtype=np.float64).reshape(1, 3),
            np.asarray(ray_dir, dtype=np.float64).reshape(1, 3),
            t_min=t_min,
            t_max=t_max,
        )
        if not bool(batch['hit'][0]):
            return _miss_result()
        return RayHitResult(
            hit=True,
            t=float(batch['t'][0]),
            tri_idx=int(batch['tri_idx'][0]),
            u=float(batch['u'][0]),
            v=float(batch['v'][0]),
            point=batch['point'][0].copy(),
            normal=batch['normal'][0].copy(),
            nearest_vertex_idx=int(batch['nearest_vertex_idx'][0]),
            nearest_vertex_dist=float(batch['nearest_vertex_dist'][0]),
            instance_idx=-1,
        )

    def raycast_instances(
        self,
        ray_origin: np.ndarray,
        ray_dir: np.ndarray,
        inv_matrices: np.ndarray,
        *,
        t_min: float = 0.0,
        t_max: float = math.inf,
    ) -> RayHitResult:
        orig = np.ascontiguousarray(ray_origin, dtype=np.float64).reshape(3)
        d = np.ascontiguousarray(ray_dir, dtype=np.float64).reshape(3)
        invs = np.ascontiguousarray(inv_matrices, dtype=np.float64).reshape(-1, 4, 4)
        n_inst = int(invs.shape[0])
        if n_inst == 0:
            return _miss_result()

        if self.using_native and self._lib is not None and self._handle is not None:
            out_hit = ctypes.c_int32(0)
            out_inst = ctypes.c_int32(-1)
            out_t = ctypes.c_double(math.inf)
            out_tri = ctypes.c_int32(-1)
            out_u = ctypes.c_double(0.0)
            out_v = ctypes.c_double(0.0)
            out_pt = np.zeros(3, dtype=np.float64)
            out_n = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            out_nv = ctypes.c_int32(-1)
            out_nvd = ctypes.c_double(math.inf)

            rc = self._lib.kf_bvh_raycast_instances(
                ctypes.c_void_p(self._handle),
                orig.ctypes.data_as(_C_DOUBLE_P),
                d.ctypes.data_as(_C_DOUBLE_P),
                float(t_min),
                float(t_max),
                n_inst,
                invs.ctypes.data_as(_C_DOUBLE_P),
                ctypes.byref(out_hit),
                ctypes.byref(out_inst),
                ctypes.byref(out_t),
                ctypes.byref(out_tri),
                ctypes.byref(out_u),
                ctypes.byref(out_v),
                out_pt.ctypes.data_as(_C_DOUBLE_P),
                out_n.ctypes.data_as(_C_DOUBLE_P),
                ctypes.byref(out_nv),
                ctypes.byref(out_nvd),
            )
            if rc == 0:
                if not out_hit.value:
                    return _miss_result()
                return RayHitResult(
                    hit=True,
                    t=float(out_t.value),
                    tri_idx=int(out_tri.value),
                    u=float(out_u.value),
                    v=float(out_v.value),
                    point=out_pt,
                    normal=out_n,
                    nearest_vertex_idx=int(out_nv.value),
                    nearest_vertex_dist=float(out_nvd.value),
                    instance_idx=int(out_inst.value),
                )

        # Pure-NumPy fallback
        best: RayHitResult = _miss_result()
        best_t = float(t_max)
        for inst in range(n_inst):
            M = invs[inst]
            l_orig = M[:3, :3] @ orig + M[:3, 3]
            l_dir = M[:3, :3] @ d
            h = _raycast_single_numpy(self._verts_f64, self._tris, l_orig, l_dir, t_min, best_t)
            if h.hit and h.t < best_t:
                best_t = h.t
                wn = M[:3, :3].T @ h.normal
                wlen = float(np.linalg.norm(wn))
                wn = (wn / wlen) if wlen > 1e-15 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
                best = RayHitResult(
                    hit=True,
                    t=h.t,
                    tri_idx=h.tri_idx,
                    u=h.u,
                    v=h.v,
                    point=orig + h.t * d,
                    normal=wn,
                    nearest_vertex_idx=h.nearest_vertex_idx,
                    nearest_vertex_dist=h.nearest_vertex_dist,
                    instance_idx=inst,
                )
        return best
