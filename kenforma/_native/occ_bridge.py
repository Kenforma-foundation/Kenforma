"""Optional C++20 + OpenMP OpenCASCADE bridge (``libkenforma_occ_native``).

Zero eager OCC, PyQt6, OpenGL, or SymPy imports at module load.
Set ``KENFORMA_OCC_NATIVE=0`` to force the pure-Python OCC fallback path.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np

_NATIVE_DIR = Path(__file__).resolve().parent
_CPP_SRC = _NATIVE_DIR / 'src' / 'occ_tessellate_bridge.cpp'
_LIB_BASENAME = 'kenforma_occ_native.dll' if sys.platform == 'win32' else 'libkenforma_occ_native.so'

_LIB_CACHE: dict[str, ctypes.CDLL] = {}
_DEFAULT_TRIED: bool = False
_DEFAULT_LIB: ctypes.CDLL | None = None


def _env_disabled() -> bool:
    return os.environ.get('KENFORMA_OCC_NATIVE', '1').strip() == '0'


def _configure_lib(lib: ctypes.CDLL) -> ctypes.CDLL:
    c_float_p = ctypes.POINTER(ctypes.c_float)
    c_uint32_p = ctypes.POINTER(ctypes.c_uint32)
    lib.kf_occ_tessellate_shape.argtypes = [
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.POINTER(c_float_p),
        ctypes.POINTER(c_float_p),
        ctypes.POINTER(c_uint32_p),
        c_uint32_p,
        c_uint32_p,
    ]
    lib.kf_occ_tessellate_shape.restype = ctypes.c_int32

    lib.kf_occ_shape_bbox_and_faces.argtypes = [
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
    ]
    lib.kf_occ_shape_bbox_and_faces.restype = ctypes.c_int32

    if hasattr(lib, 'kf_occ_extract_face_fingerprints'):
        c_int32_p = ctypes.POINTER(ctypes.c_int32)
        c_double_p = ctypes.POINTER(ctypes.c_double)
        lib.kf_occ_extract_face_fingerprints.argtypes = [
            ctypes.c_size_t,
            ctypes.POINTER(c_int32_p),
            ctypes.POINTER(c_double_p),
            ctypes.POINTER(c_int32_p),
            c_int32_p,
        ]
        lib.kf_occ_extract_face_fingerprints.restype = ctypes.c_int32

    if hasattr(lib, 'kf_occ_read_step_bbox_and_faces'):
        lib.kf_occ_read_step_bbox_and_faces.argtypes = [
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_double),
            ctypes.POINTER(ctypes.c_int32),
        ]
        lib.kf_occ_read_step_bbox_and_faces.restype = ctypes.c_int32

    lib.kf_occ_free_buffer.argtypes = [ctypes.c_void_p]
    lib.kf_occ_free_buffer.restype = None
    return lib


def _candidate_lib_paths() -> list[Path]:
    paths: list[Path] = []
    override = os.environ.get('KENFORMA_OCC_NATIVE_LIB', '').strip()
    if override:
        paths.append(Path(override))
    paths.append(_NATIVE_DIR / _LIB_BASENAME)
    return paths


def load_occ_native(lib_path: str | Path | None = None) -> ctypes.CDLL | None:
    """Load ``libkenforma_occ_native`` (or return ``None`` when unavailable/disabled)."""
    global _DEFAULT_TRIED, _DEFAULT_LIB
    if _env_disabled():
        return None
    if lib_path is not None:
        key = str(Path(lib_path).resolve())
        cached = _LIB_CACHE.get(key)
        if cached is not None:
            return cached
        try:
            lib = _configure_lib(ctypes.CDLL(key))
        except OSError:
            return None
        _LIB_CACHE[key] = lib
        return lib

    if _DEFAULT_TRIED:
        return _DEFAULT_LIB
    _DEFAULT_TRIED = True
    for candidate in _candidate_lib_paths():
        if candidate.is_file():
            try:
                _DEFAULT_LIB = _configure_lib(ctypes.CDLL(str(candidate)))
                return _DEFAULT_LIB
            except OSError:
                continue
    return None


def clear_occ_native_cache() -> None:
    """Reset cached loader state (used in tests after toggling env vars)."""
    global _DEFAULT_TRIED, _DEFAULT_LIB
    _DEFAULT_TRIED = False
    _DEFAULT_LIB = None
    _LIB_CACHE.clear()


def is_occ_native_available(lib_path: str | Path | None = None) -> bool:
    """Return True when the native C++ OCCT bridge is enabled and loadable."""
    return load_occ_native(lib_path=lib_path) is not None


def _candidate_occt_prefixes(prefix: str | Path | None = None) -> list[Path]:
    raw: list[str | Path] = []
    if prefix is not None:
        raw.append(prefix)
    raw.append(sys.prefix)
    base_prefix = getattr(sys, 'base_prefix', None)
    if base_prefix:
        raw.append(base_prefix)
    for env_var in ('KF_OCC_PREFIX', 'CONDA_PREFIX'):
        val = os.environ.get(env_var, '').strip()
        if val:
            raw.append(val)
    try:
        raw.append(Path(sys.executable).resolve().parent.parent)
    except OSError:
        pass
    try:
        import importlib.util

        spec = importlib.util.find_spec('OCC')
        if spec is not None and spec.origin:
            for parent in Path(spec.origin).resolve().parents:
                if (parent / 'include' / 'opencascade').is_dir() or (parent / 'Library' / 'include' / 'opencascade').is_dir():
                    raw.append(parent)
                    break
    except Exception:
        pass

    seen: set[str] = set()
    out: list[Path] = []
    for item in raw:
        p = Path(item)
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _discover_occt_dirs(prefix: str | Path | None = None) -> tuple[Path, Path]:
    roots = _candidate_occt_prefixes(prefix=prefix)
    for root in roots:
        inc_candidates = (
            root / 'include' / 'opencascade',
            root / 'Library' / 'include' / 'opencascade',
        )
        lib_candidates = (
            root / 'lib',
            root / 'Library' / 'lib',
        )
        inc_dir = next((p for p in inc_candidates if (p / 'BRepMesh_IncrementalMesh.hxx').is_file()), None)
        lib_dir = next(
            (p for p in lib_candidates if (p / 'libTKBRep.so').exists() or (p / 'TKBRep.lib').exists()),
            None,
        )
        if inc_dir is not None and lib_dir is not None:
            return inc_dir, lib_dir
    raise FileNotFoundError(f'OCCT headers/libraries not found under candidate prefixes: {[str(r) for r in roots]}')


_WIN32_OCCT_LIBS: tuple[str, ...] = (
    'TKBRep.lib', 'TKMesh.lib', 'TKTopAlgo.lib', 'TKGeomAlgo.lib',
    'TKGeomBase.lib', 'TKG3d.lib', 'TKG2d.lib', 'TKMath.lib',
    'TKernel.lib', 'TKXSBase.lib', 'TKHLR.lib',
)


def build_occ_native(
    out_dir: str | Path | None = None,
    *,
    prefix: str | Path | None = None,
    compiler: str | None = None,
) -> Path:
    """Compile ``occ_tessellate_bridge.cpp`` against the active OCCT installation."""
    inc_dir, lib_dir = _discover_occt_dirs(prefix=prefix)
    dest_dir = Path(out_dir) if out_dir is not None else _NATIVE_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    lib_name = 'kenforma_occ_native.dll' if sys.platform == 'win32' else 'libkenforma_occ_native.so'
    out_path = dest_dir / lib_name

    has_step_hdr = (inc_dir / 'STEPControl_Reader.hxx').is_file()
    if sys.platform == 'win32':
        cxx = compiler or shutil.which('cl')
        if not cxx:
            raise RuntimeError('MSVC cl.exe not found on PATH.')
        base_libs = [lib for lib in _WIN32_OCCT_LIBS if (lib_dir / lib).exists()]
        if not base_libs:
            base_libs = ['TKBRep.lib', 'TKMesh.lib', 'TKTopAlgo.lib', 'TKMath.lib', 'TKernel.lib']
        step_lib = 'TKDESTEP.lib' if (lib_dir / 'TKDESTEP.lib').exists() else ('TKSTEP.lib' if (lib_dir / 'TKSTEP.lib').exists() else None)
        step_defs = ['/DKENFORMA_OCC_HAS_STEP=1'] if (has_step_hdr and step_lib) else []
        extra_libs = [step_lib] if (has_step_hdr and step_lib) else []
        with tempfile.TemporaryDirectory(prefix='kf_msvc_') as obj_dir:
            cmd = [
                cxx, '/std:c++20', '/O2', '/openmp', '/LD', '/EHsc', '/DNOMINMAX', '/bigobj',
                f'/Fo:{obj_dir}{os.sep}', *step_defs, f'/I{inc_dir}', str(_CPP_SRC), f'/Fe:{out_path}',
                '/link', f'/LIBPATH:{lib_dir}', *base_libs, *extra_libs,
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    else:
        cxx = compiler or shutil.which('g++') or shutil.which('clang++')
        if not cxx:
            raise RuntimeError('No C++20 compiler (g++ or clang++) found on PATH.')
        step_flag = '-lTKDESTEP' if (lib_dir / 'libTKDESTEP.so').exists() else ('-lTKSTEP' if (lib_dir / 'libTKSTEP.so').exists() else None)
        step_defs = ['-DKENFORMA_OCC_HAS_STEP=1'] if (has_step_hdr and step_flag) else []
        extra_libs = [step_flag] if (has_step_hdr and step_flag) else []
        cmd = [
            cxx, '-std=c++20', '-O3', '-fopenmp', '-shared', '-fPIC', *step_defs,
            f'-I{inc_dir}', str(_CPP_SRC),
            f'-L{lib_dir}', f'-Wl,-rpath,{lib_dir}',
            '-lTKBRep', '-lTKMesh', '-lTKTopAlgo', '-lTKGeomBase', '-lTKG3d', '-lTKHLR', '-lTKMath', '-lTKernel', *extra_libs,
            '-o', str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        diag = '\n'.join(part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip())
        raise RuntimeError(f'Failed to compile {_CPP_SRC.name} (rc={proc.returncode}):\n{diag}')
    return out_path


def _shape_pointer(shape: Any) -> int | None:
    raw_this = getattr(shape, 'this', None)
    if raw_this is None:
        return None
    try:
        ptr = int(raw_this)
    except (TypeError, ValueError):
        return None
    return ptr if ptr != 0 else None


def shape_bbox_and_faces_native(
    shape: Any,
    *,
    lib_path: str | Path | None = None,
) -> tuple[tuple[tuple[float, float, float], tuple[float, float, float]], int] | None:
    """Compute SI-metre optimal bounding box and face count via C++ OCCT bridge."""
    lib = load_occ_native(lib_path=lib_path)
    if lib is None:
        return None
    ptr = _shape_pointer(shape)
    if ptr is None:
        return None

    bbox_buf = (ctypes.c_double * 6)()
    n_faces = ctypes.c_int32(0)
    rc = lib.kf_occ_shape_bbox_and_faces(
        ctypes.c_size_t(ptr), bbox_buf, ctypes.byref(n_faces),
    )
    if rc != 0:
        return None
    lo = (float(bbox_buf[0]), float(bbox_buf[1]), float(bbox_buf[2]))
    hi = (float(bbox_buf[3]), float(bbox_buf[4]), float(bbox_buf[5]))
    return (lo, hi), int(n_faces.value)


def tessellate_shape_native(
    shape: Any,
    *,
    linear_deflection: float = 0.1,
    angular_deflection: float = 0.5,
    lib_path: str | Path | None = None,
):
    """Tessellate an OCC ``TopoDS_Shape`` via C++20/OpenMP into a ``TessellationMesh``."""
    lib = load_occ_native(lib_path=lib_path)
    if lib is None:
        return None
    ptr = _shape_pointer(shape)
    if ptr is None:
        return None

    out_verts = ctypes.POINTER(ctypes.c_float)()
    out_normals = ctypes.POINTER(ctypes.c_float)()
    out_indices = ctypes.POINTER(ctypes.c_uint32)()
    n_verts = ctypes.c_uint32(0)
    n_tris = ctypes.c_uint32(0)

    rc = lib.kf_occ_tessellate_shape(
        ctypes.c_size_t(ptr),
        ctypes.c_double(float(linear_deflection)),
        ctypes.c_double(float(angular_deflection)),
        ctypes.byref(out_verts),
        ctypes.byref(out_normals),
        ctypes.byref(out_indices),
        ctypes.byref(n_verts),
        ctypes.byref(n_tris),
    )
    if rc != 0:
        return None

    try:
        nv = int(n_verts.value)
        nt = int(n_tris.value)
        if nv > 0 and nt > 0:
            v_arr = np.ctypeslib.as_array(out_verts, shape=(nv, 3)).copy()
            n_arr = np.ctypeslib.as_array(out_normals, shape=(nt, 3)).copy()
            i_arr = np.ctypeslib.as_array(out_indices, shape=(nt, 3)).astype(np.int32, copy=True)
        else:
            v_arr = np.empty((0, 3), dtype=np.float32)
            n_arr = np.empty((0, 3), dtype=np.float32)
            i_arr = np.empty((0, 3), dtype=np.int32)
    finally:
        if out_verts:
            lib.kf_occ_free_buffer(ctypes.cast(out_verts, ctypes.c_void_p))
        if out_normals:
            lib.kf_occ_free_buffer(ctypes.cast(out_normals, ctypes.c_void_p))
        if out_indices:
            lib.kf_occ_free_buffer(ctypes.cast(out_indices, ctypes.c_void_p))

    bbox_res = shape_bbox_and_faces_native(shape, lib_path=lib_path)
    bbox_si = bbox_res[0] if bbox_res is not None else None

    from kenforma.geometry.step_tessellate import TessellationMesh

    return TessellationMesh(
        feature_name='',
        positions=np.ascontiguousarray(v_arr, dtype=np.float32),
        indices=np.ascontiguousarray(i_arr, dtype=np.int32),
        normals=np.ascontiguousarray(n_arr, dtype=np.float32),
        bbox_si=bbox_si,
    )


def extract_face_fingerprints_native(
    shape: Any,
    *,
    lib_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Extract per-face ``(surf_type, area, centroid, bbox, n_edges)`` via C++20/OpenMP."""
    lib = load_occ_native(lib_path=lib_path)
    if lib is None or not hasattr(lib, 'kf_occ_extract_face_fingerprints'):
        return None
    ptr = _shape_pointer(shape)
    if ptr is None:
        return None

    out_types = ctypes.POINTER(ctypes.c_int32)()
    out_props = ctypes.POINTER(ctypes.c_double)()
    out_edges = ctypes.POINTER(ctypes.c_int32)()
    n_faces = ctypes.c_int32(0)
    rc = lib.kf_occ_extract_face_fingerprints(
        ctypes.c_size_t(ptr),
        ctypes.byref(out_types),
        ctypes.byref(out_props),
        ctypes.byref(out_edges),
        ctypes.byref(n_faces),
    )
    if rc != 0:
        return None
    try:
        nf = int(n_faces.value)
        if nf > 0:
            types_arr = np.ctypeslib.as_array(out_types, shape=(nf,)).copy()
            props_arr = np.ctypeslib.as_array(out_props, shape=(nf, 10)).copy()
            edges_arr = np.ctypeslib.as_array(out_edges, shape=(nf,)).copy()
        else:
            types_arr = np.empty((0,), dtype=np.int32)
            props_arr = np.empty((0, 10), dtype=np.float64)
            edges_arr = np.empty((0,), dtype=np.int32)
    finally:
        for buf in (out_types, out_props, out_edges):
            if buf:
                lib.kf_occ_free_buffer(ctypes.cast(buf, ctypes.c_void_p))
    return {'n_faces': nf, 'surf_types': types_arr, 'props': props_arr, 'n_edges': edges_arr}


def read_step_bbox_and_faces_native(
    step_path: str | Path,
    *,
    lib_path: str | Path | None = None,
) -> tuple[tuple[tuple[float, float, float], tuple[float, float, float]], int] | None:
    """Read a STEP file's SI bbox and unique face count directly in C++ OCCT."""
    lib = load_occ_native(lib_path=lib_path)
    if lib is None or not hasattr(lib, 'kf_occ_read_step_bbox_and_faces'):
        return None
    raw_path = os.fsencode(os.fspath(step_path))
    bbox_buf = (ctypes.c_double * 6)()
    n_faces = ctypes.c_int32(0)
    rc = lib.kf_occ_read_step_bbox_and_faces(raw_path, bbox_buf, ctypes.byref(n_faces))
    if rc != 0:
        return None
    lo = (float(bbox_buf[0]), float(bbox_buf[1]), float(bbox_buf[2]))
    hi = (float(bbox_buf[3]), float(bbox_buf[4]), float(bbox_buf[5]))
    return (lo, hi), int(n_faces.value)


from kenforma._native.occ_batch import (  # noqa: E402
    occ_mass_props_batch,
    occ_min_distance_batch,
)
from kenforma._native.occ_hlr import occ_hlr_project_views  # noqa: E402
