"""Batch C++20/OpenMP OCCT mass-properties and minimum-distance bindings.

Zero eager OCC, PyQt6, or SymPy imports at module load. Uses
``libkenforma_occ_native`` (``kf_occ_mass_props_batch`` and
``kf_occ_min_distance_batch``) when available and enabled, with 100%
seamless fallback to PythonOCC ``BRepGProp`` / ``BRepExtrema_DistShapeShape``.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Any, Sequence

import numpy as np

DISABLE_NATIVE_ENV = 'KENFORMA_DISABLE_NATIVE'


def _batch_native_disabled() -> bool:
    raw = os.environ.get(DISABLE_NATIVE_ENV, '').strip().lower()
    if raw in {'1', 'true', 'yes', 'on'}:
        return True
    raw_occ = os.environ.get('KENFORMA_OCC_NATIVE', '1').strip().lower()
    return raw_occ in {'0', 'false', 'no', 'off'}


def _configure_batch_symbols(lib: ctypes.CDLL) -> None:
    if getattr(lib, '_kf_batch_configured', False):
        return
    c_i32 = ctypes.c_int32
    c_uptr_p = ctypes.POINTER(ctypes.c_size_t)
    c_dbl_p = ctypes.POINTER(ctypes.c_double)
    c_i32_p = ctypes.POINTER(c_i32)

    if hasattr(lib, 'kf_occ_mass_props_batch'):
        lib.kf_occ_mass_props_batch.argtypes = [
            c_i32, c_uptr_p, c_dbl_p, c_dbl_p, c_dbl_p, c_dbl_p, c_i32_p,
        ]
        lib.kf_occ_mass_props_batch.restype = c_i32

    if hasattr(lib, 'kf_occ_min_distance_batch'):
        lib.kf_occ_min_distance_batch.argtypes = [
            c_i32, c_uptr_p, c_uptr_p, c_dbl_p, c_dbl_p, c_dbl_p, c_i32_p,
        ]
        lib.kf_occ_min_distance_batch.restype = c_i32

    lib._kf_batch_configured = True  # type: ignore[attr-defined]


def _shape_ptr_value(shape: Any) -> int:
    raw_this = getattr(shape, 'this', None)
    if raw_this is None:
        return 0
    try:
        return int(raw_this)
    except (TypeError, ValueError):
        return 0


def _mass_props_python_fallback(shapes: Sequence[Any]) -> list[dict[str, Any]]:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    results: list[dict[str, Any]] = []
    for shape in shapes:
        if shape is None or (hasattr(shape, 'IsNull') and shape.IsNull()):
            results.append({
                'ok': False,
                'volume': 0.0,
                'area': 0.0,
                'cog': (0.0, 0.0, 0.0),
                'inertia': ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                'backend': 'python-occ',
            })
            continue
        try:
            vprops = GProp_GProps()
            brepgprop.VolumeProperties(shape, vprops)
            sprops = GProp_GProps()
            brepgprop.SurfaceProperties(shape, sprops)
            cog = vprops.CentreOfMass()
            mat = vprops.MatrixOfInertia()
            inertia = tuple(
                tuple(float(mat.Value(r + 1, c + 1)) for c in range(3))
                for r in range(3)
            )
            results.append({
                'ok': True,
                'volume': float(vprops.Mass()),
                'area': float(sprops.Mass()),
                'cog': (float(cog.X()), float(cog.Y()), float(cog.Z())),
                'inertia': inertia,
                'backend': 'python-occ',
            })
        except Exception:
            results.append({
                'ok': False,
                'volume': 0.0,
                'area': 0.0,
                'cog': (0.0, 0.0, 0.0),
                'inertia': ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                'backend': 'python-occ',
            })
    return results


def occ_mass_props_batch(
    shapes: Sequence[Any],
    *,
    lib_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Compute volume, surface area, COG, and 3x3 inertia tensor for a batch of shapes.

    Uses ``kf_occ_mass_props_batch`` (C++20 + OpenMP) when available and enabled,
    falling back seamlessly to PythonOCC ``BRepGProp``.
    """
    shape_list = list(shapes)
    n = len(shape_list)
    if n == 0:
        return []

    if not _batch_native_disabled():
        from kenforma._native.occ_bridge import load_occ_native

        lib = load_occ_native(lib_path=lib_path)
        if lib is not None and hasattr(lib, 'kf_occ_mass_props_batch'):
            _configure_batch_symbols(lib)
            ptrs = np.asarray(
                [_shape_ptr_value(s) for s in shape_list], dtype=np.uintp
            )
            out_vol = np.zeros(n, dtype=np.float64)
            out_area = np.zeros(n, dtype=np.float64)
            out_cog = np.zeros((n, 3), dtype=np.float64)
            out_inert = np.zeros((n, 3, 3), dtype=np.float64)
            out_status = np.full(n, -1, dtype=np.int32)
            rc = lib.kf_occ_mass_props_batch(
                ctypes.c_int32(n),
                ptrs.ctypes.data_as(ctypes.POINTER(ctypes.c_size_t)),
                out_vol.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_area.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_cog.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_inert.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_status.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
            )
            if rc == 0:
                return [
                    {
                        'ok': bool(out_status[i] == 0),
                        'volume': float(out_vol[i]),
                        'area': float(out_area[i]),
                        'cog': (
                            float(out_cog[i, 0]),
                            float(out_cog[i, 1]),
                            float(out_cog[i, 2]),
                        ),
                        'inertia': tuple(
                            tuple(float(out_inert[i, r, c]) for c in range(3))
                            for r in range(3)
                        ),
                        'backend': 'cpp-openmp',
                    }
                    for i in range(n)
                ]

    return _mass_props_python_fallback(shape_list)


def _min_distance_python_fallback(
    shape_pairs: Sequence[tuple[Any, Any]],
) -> list[dict[str, Any]]:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    results: list[dict[str, Any]] = []
    for shape_a, shape_b in shape_pairs:
        if (
            shape_a is None
            or shape_b is None
            or (hasattr(shape_a, 'IsNull') and shape_a.IsNull())
            or (hasattr(shape_b, 'IsNull') and shape_b.IsNull())
        ):
            results.append({
                'ok': False,
                'distance': 0.0,
                'point_a': (0.0, 0.0, 0.0),
                'point_b': (0.0, 0.0, 0.0),
                'backend': 'python-occ',
            })
            continue
        try:
            ext = BRepExtrema_DistShapeShape(shape_a, shape_b)
            ext.Perform()
            if not ext.IsDone() or ext.NbSolution() < 1:
                raise RuntimeError('BRepExtrema_DistShapeShape failed')
            pa = ext.PointOnShape1(1)
            pb = ext.PointOnShape2(1)
            results.append({
                'ok': True,
                'distance': float(ext.Value()),
                'point_a': (float(pa.X()), float(pa.Y()), float(pa.Z())),
                'point_b': (float(pb.X()), float(pb.Y()), float(pb.Z())),
                'backend': 'python-occ',
            })
        except Exception:
            results.append({
                'ok': False,
                'distance': 0.0,
                'point_a': (0.0, 0.0, 0.0),
                'point_b': (0.0, 0.0, 0.0),
                'backend': 'python-occ',
            })
    return results


def occ_min_distance_batch(
    shape_pairs: Sequence[tuple[Any, Any]],
    *,
    lib_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Compute exact minimum distance and closest points for a batch of shape pairs.

    Uses ``kf_occ_min_distance_batch`` (C++20 + OpenMP) when available and enabled,
    falling back seamlessly to PythonOCC ``BRepExtrema_DistShapeShape``.
    """
    pair_list = list(shape_pairs)
    n = len(pair_list)
    if n == 0:
        return []

    if not _batch_native_disabled():
        from kenforma._native.occ_bridge import load_occ_native

        lib = load_occ_native(lib_path=lib_path)
        if lib is not None and hasattr(lib, 'kf_occ_min_distance_batch'):
            _configure_batch_symbols(lib)
            ptrs_a = np.asarray(
                [_shape_ptr_value(a) for a, _b in pair_list], dtype=np.uintp
            )
            ptrs_b = np.asarray(
                [_shape_ptr_value(b) for _a, b in pair_list], dtype=np.uintp
            )
            out_dist = np.zeros(n, dtype=np.float64)
            out_pt_a = np.zeros((n, 3), dtype=np.float64)
            out_pt_b = np.zeros((n, 3), dtype=np.float64)
            out_status = np.full(n, -1, dtype=np.int32)
            rc = lib.kf_occ_min_distance_batch(
                ctypes.c_int32(n),
                ptrs_a.ctypes.data_as(ctypes.POINTER(ctypes.c_size_t)),
                ptrs_b.ctypes.data_as(ctypes.POINTER(ctypes.c_size_t)),
                out_dist.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_pt_a.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_pt_b.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                out_status.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
            )
            if rc == 0:
                return [
                    {
                        'ok': bool(out_status[i] == 0),
                        'distance': float(out_dist[i]),
                        'point_a': (
                            float(out_pt_a[i, 0]),
                            float(out_pt_a[i, 1]),
                            float(out_pt_a[i, 2]),
                        ),
                        'point_b': (
                            float(out_pt_b[i, 0]),
                            float(out_pt_b[i, 1]),
                            float(out_pt_b[i, 2]),
                        ),
                        'backend': 'cpp-openmp',
                    }
                    for i in range(n)
                ]

    return _min_distance_python_fallback(pair_list)


__all__ = [
    'DISABLE_NATIVE_ENV',
    'occ_mass_props_batch',
    'occ_min_distance_batch',
]
