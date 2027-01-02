"""Batch C++20/OpenMP OCCT Hidden-Line Removal (HLR) view projection bridge.

Zero eager OCC, PyQt6, OpenGL, or SymPy imports at module load. Uses
``libkenforma_occ_native`` (``kf_occ_hlr_project_views`` / ``kf_occ_hlr_free``)
when available and enabled, with 100% seamless fallback to PythonOCC
``HLRBRep_Algo`` + ``HLRBRep_HLRToShape``.
"""

from __future__ import annotations

import ctypes
import math
import os
from pathlib import Path
from typing import Any, Sequence

import numpy as np

DISABLE_NATIVE_ENV = 'KENFORMA_DISABLE_NATIVE'

HLR_CATEGORY_NAMES: tuple[str, ...] = (
    'visible_sharp',
    'visible_outline',
    'visible_smooth',
    'hidden_sharp',
    'hidden_outline',
    'hidden_smooth',
)


class _KfOccHlrResult(ctypes.Structure):
    _fields_ = [
        ('n_views', ctypes.c_int32),
        ('total_polylines', ctypes.c_int32),
        ('total_points', ctypes.c_int32),
        ('view_poly_offsets', ctypes.POINTER(ctypes.c_int32)),
        ('poly_point_offsets', ctypes.POINTER(ctypes.c_int32)),
        ('poly_categories', ctypes.POINTER(ctypes.c_int32)),
        ('points_xy', ctypes.POINTER(ctypes.c_double)),
        ('view_status', ctypes.POINTER(ctypes.c_int32)),
    ]


def _hlr_native_disabled() -> bool:
    raw = os.environ.get(DISABLE_NATIVE_ENV, '').strip().lower()
    if raw in {'1', 'true', 'yes', 'on'}:
        return True
    raw_occ = os.environ.get('KENFORMA_OCC_NATIVE', '1').strip().lower()
    return raw_occ in {'0', 'false', 'no', 'off'}


def _configure_hlr_symbols(lib: ctypes.CDLL) -> None:
    if getattr(lib, '_kf_hlr_configured', False):
        return
    c_dbl_p = ctypes.POINTER(ctypes.c_double)
    c_res_p = ctypes.POINTER(_KfOccHlrResult)
    if hasattr(lib, 'kf_occ_hlr_project_views'):
        lib.kf_occ_hlr_project_views.argtypes = [
            ctypes.c_size_t,
            ctypes.c_int32,
            c_dbl_p,
            c_dbl_p,
            c_dbl_p,
            ctypes.c_double,
            ctypes.c_int32,
            ctypes.POINTER(c_res_p),
        ]
        lib.kf_occ_hlr_project_views.restype = ctypes.c_int32
    if hasattr(lib, 'kf_occ_hlr_free'):
        lib.kf_occ_hlr_free.argtypes = [c_res_p]
        lib.kf_occ_hlr_free.restype = None
    lib._kf_hlr_configured = True  # type: ignore[attr-defined]


def _shape_ptr_value(shape: Any) -> int:
    raw_this = getattr(shape, 'this', None)
    if raw_this is None:
        return 0
    try:
        return int(raw_this)
    except (TypeError, ValueError):
        return 0


def _orthogonal_xdir(
    direction: tuple[float, float, float],
    up_hint: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> tuple[float, float, float]:
    dx, dy, dz = direction
    dnorm = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dnorm <= 1e-12:
        return (1.0, 0.0, 0.0)
    ndx, ndy, ndz = dx / dnorm, dy / dnorm, dz / dnorm
    ux, uy, uz = up_hint
    unorm = math.sqrt(ux * ux + uy * uy + uz * uz)
    if unorm <= 1e-12 or abs((ux * ndx + uy * ndy + uz * ndz) / unorm) > 0.999:
        if abs(ndy) < 0.9:
            ux, uy, uz = 0.0, 1.0, 0.0
        else:
            ux, uy, uz = 1.0, 0.0, 0.0
    # u = cross(up, dir)
    cx = uy * ndz - uz * ndy
    cy = uz * ndx - ux * ndz
    cz = ux * ndy - uy * ndx
    cnorm = math.sqrt(cx * cx + cy * cy + cz * cz)
    if cnorm <= 1e-12:
        return (1.0, 0.0, 0.0)
    return (cx / cnorm, cy / cnorm, cz / cnorm)


def _normalize_view_specs(
    views: Sequence[Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = len(views)
    origins = np.zeros((n, 3), dtype=np.float64)
    dirs = np.zeros((n, 3), dtype=np.float64)
    xdirs = np.zeros((n, 3), dtype=np.float64)
    for i, spec in enumerate(views):
        if isinstance(spec, dict):
            org = spec.get('origin', (0.0, 0.0, 0.0))
            d = spec.get('dir', spec.get('direction'))
            if d is None:
                raise ValueError(f'View dict at index {i} missing "dir"/"direction"')
            xd = spec.get('xdir', spec.get('x_direction'))
            if xd is None:
                up = spec.get('up_hint', (0.0, 0.0, 1.0))
                xd = _orthogonal_xdir((float(d[0]), float(d[1]), float(d[2])), (float(up[0]), float(up[1]), float(up[2])))
        elif hasattr(spec, 'direction'):
            org = getattr(spec, 'origin', (0.0, 0.0, 0.0))
            d = spec.direction
            xd = getattr(spec, 'xdir', None)
            if xd is None:
                up = getattr(spec, 'up_hint', (0.0, 0.0, 1.0))
                xd = _orthogonal_xdir((float(d[0]), float(d[1]), float(d[2])), (float(up[0]), float(up[1]), float(up[2])))
        elif isinstance(spec, (tuple, list)) and len(spec) == 3:
            org, d, xd = spec
        else:
            raise TypeError(f'Unsupported view specification at index {i}: {type(spec).__name__}')
        origins[i] = (float(org[0]), float(org[1]), float(org[2]))
        dirs[i] = (float(d[0]), float(d[1]), float(d[2]))
        xdirs[i] = (float(xd[0]), float(xd[1]), float(xd[2]))
    return (
        np.ascontiguousarray(origins, dtype=np.float64),
        np.ascontiguousarray(dirs, dtype=np.float64),
        np.ascontiguousarray(xdirs, dtype=np.float64),
    )


def _compute_bbox_2d(polylines: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    min_x = math.inf
    min_y = math.inf
    max_x = -math.inf
    max_y = -math.inf
    for pl in polylines:
        for x, y in pl['points']:
            if x < min_x:
                min_x = x
            if y < min_y:
                min_y = y
            if x > max_x:
                max_x = x
            if y > max_y:
                max_y = y
    if not math.isfinite(min_x):
        return (0.0, 0.0, 0.0, 0.0)
    return (min_x, min_y, max_x, max_y)


def _hlr_python_fallback(
    shape: Any,
    origins: np.ndarray,
    dirs: np.ndarray,
    xdirs: np.ndarray,
    deflection: float,
    include_hidden: bool,
) -> list[dict[str, Any]]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepLib import breplib
    from OCC.Core.GCPnts import GCPnts_QuasiUniformDeflection
    from OCC.Core.GeomAbs import GeomAbs_Line
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.HLRAlgo import HLRAlgo_Projector
    from OCC.Core.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    clamped_def = float(deflection) if (math.isfinite(deflection) and deflection > 1e-4) else 0.05
    n_views = origins.shape[0]
    results: list[dict[str, Any]] = []

    if shape is None or (hasattr(shape, 'IsNull') and shape.IsNull()):
        return [
            {
                'ok': False,
                'polylines': [],
                'bbox_2d': (0.0, 0.0, 0.0, 0.0),
                'visible_count': 0,
                'hidden_count': 0,
                'backend': 'python-occ',
            }
            for _ in range(n_views)
        ]

    cat_methods: list[tuple[int, str]] = [
        (0, 'VCompound'),
        (1, 'OutLineVCompound'),
        (2, 'Rg1LineVCompound'),
    ]
    if include_hidden:
        cat_methods.extend([
            (3, 'HCompound'),
            (4, 'OutLineHCompound'),
            (5, 'Rg1LineHCompound'),
        ])

    for v in range(n_views):
        try:
            ox, oy, oz = float(origins[v, 0]), float(origins[v, 1]), float(origins[v, 2])
            dx, dy, dz = float(dirs[v, 0]), float(dirs[v, 1]), float(dirs[v, 2])
            dnorm = math.sqrt(dx * dx + dy * dy + dz * dz)
            if dnorm <= 1e-12:
                raise ValueError('Zero view direction')
            ndx, ndy, ndz = dx / dnorm, dy / dnorm, dz / dnorm

            xx, xy, xz = float(xdirs[v, 0]), float(xdirs[v, 1]), float(xdirs[v, 2])
            dot_xd = xx * ndx + xy * ndy + xz * ndz
            xx -= dot_xd * ndx
            xy -= dot_xd * ndy
            xz -= dot_xd * ndz
            xnorm = math.sqrt(xx * xx + xy * xy + xz * xz)
            if xnorm <= 1e-9:
                xx, xy, xz = _orthogonal_xdir((ndx, ndy, ndz))
                xnorm = math.sqrt(xx * xx + xy * xy + xz * xz)

            ax2 = gp_Ax2(
                gp_Pnt(ox, oy, oz),
                gp_Dir(ndx, ndy, ndz),
                gp_Dir(xx / xnorm, xy / xnorm, xz / xnorm),
            )
            projector = HLRAlgo_Projector(ax2)
            algo = HLRBRep_Algo()
            algo.Add(shape)
            algo.Projector(projector)
            algo.Update()
            algo.Hide()

            hlr_shapes = HLRBRep_HLRToShape(algo)
            polylines: list[dict[str, Any]] = []
            vis_count = 0
            hid_count = 0

            for cat_id, method_name in cat_methods:
                comp = getattr(hlr_shapes, method_name)()
                if comp is None or comp.IsNull():
                    continue
                cat_name = HLR_CATEGORY_NAMES[cat_id]
                is_vis = cat_id < 3
                exp = TopExp_Explorer(comp, TopAbs_EDGE)
                while exp.More():
                    try:
                        edge = topods.Edge(exp.Current())
                        if not edge.IsNull():
                            breplib.BuildCurve3d(edge)
                            adaptor = BRepAdaptor_Curve(edge)
                            first = float(adaptor.FirstParameter())
                            last = float(adaptor.LastParameter())
                            if math.isfinite(first) and math.isfinite(last) and last > first + 1e-12:
                                pts: list[tuple[float, float]] = []
                                if adaptor.GetType() == GeomAbs_Line:
                                    p0 = adaptor.Value(first)
                                    p1 = adaptor.Value(last)
                                    pts = [(float(p0.X()), float(p0.Y())), (float(p1.X()), float(p1.Y()))]
                                else:
                                    qdef = GCPnts_QuasiUniformDeflection(adaptor, clamped_def)
                                    if qdef.IsDone() and qdef.NbPoints() >= 2:
                                        for k in range(1, qdef.NbPoints() + 1):
                                            p = adaptor.Value(qdef.Parameter(k))
                                            pts.append((float(p.X()), float(p.Y())))
                                    else:
                                        for k in range(16):
                                            u = first + (last - first) * (k / 15.0)
                                            p = adaptor.Value(u)
                                            pts.append((float(p.X()), float(p.Y())))
                                if len(pts) >= 2:
                                    polylines.append({
                                        'category': cat_name,
                                        'visible': is_vis,
                                        'points': pts,
                                    })
                                    if is_vis:
                                        vis_count += 1
                                    else:
                                        hid_count += 1
                    except Exception:
                        pass
                    exp.Next()

            results.append({
                'ok': True,
                'polylines': polylines,
                'bbox_2d': _compute_bbox_2d(polylines),
                'visible_count': vis_count,
                'hidden_count': hid_count,
                'backend': 'python-occ',
            })
        except Exception:
            results.append({
                'ok': False,
                'polylines': [],
                'bbox_2d': (0.0, 0.0, 0.0, 0.0),
                'visible_count': 0,
                'hidden_count': 0,
                'backend': 'python-occ',
            })

    return results


def occ_hlr_project_views(
    shape: Any,
    views: Sequence[Any],
    *,
    deflection: float = 0.05,
    include_hidden: bool = True,
    lib_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Project an OCCT ``TopoDS_Shape`` into 2D HLR polylines across multiple views.

    Uses ``kf_occ_hlr_project_views`` (C++20 + OpenMP) when available and
    enabled, falling back seamlessly to PythonOCC ``HLRBRep_Algo``.
    """
    view_list = list(views)
    n_views = len(view_list)
    if n_views == 0:
        return []

    origins, dirs, xdirs = _normalize_view_specs(view_list)

    if not _hlr_native_disabled():
        ptr = _shape_ptr_value(shape)
        if ptr != 0:
            from kenforma._native.occ_bridge import load_occ_native

            lib = load_occ_native(lib_path=lib_path)
            if (
                lib is not None
                and hasattr(lib, 'kf_occ_hlr_project_views')
                and hasattr(lib, 'kf_occ_hlr_free')
            ):
                _configure_hlr_symbols(lib)
                res_ptr = ctypes.POINTER(_KfOccHlrResult)()
                rc = lib.kf_occ_hlr_project_views(
                    ctypes.c_size_t(ptr),
                    ctypes.c_int32(n_views),
                    origins.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                    dirs.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                    xdirs.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                    ctypes.c_double(float(deflection)),
                    ctypes.c_int32(1 if include_hidden else 0),
                    ctypes.byref(res_ptr),
                )
                if rc == 0 and bool(res_ptr):
                    try:
                        res = res_ptr.contents
                        view_offsets = np.ctypeslib.as_array(
                            res.view_poly_offsets, shape=(res.n_views + 1,)
                        )
                        poly_offsets = np.ctypeslib.as_array(
                            res.poly_point_offsets, shape=(res.total_polylines + 1,)
                        )
                        view_status = np.ctypeslib.as_array(
                            res.view_status, shape=(res.n_views,)
                        )
                        poly_cats = (
                            np.ctypeslib.as_array(
                                res.poly_categories, shape=(res.total_polylines,)
                            )
                            if res.total_polylines > 0
                            else np.empty(0, dtype=np.int32)
                        )
                        pts_xy = (
                            np.ctypeslib.as_array(
                                res.points_xy, shape=(res.total_points, 2)
                            )
                            if res.total_points > 0
                            else np.empty((0, 2), dtype=np.float64)
                        )

                        out: list[dict[str, Any]] = []
                        for v in range(res.n_views):
                            ok = bool(view_status[v] == 0)
                            p_start = int(view_offsets[v])
                            p_end = int(view_offsets[v + 1])
                            polylines: list[dict[str, Any]] = []
                            vis_count = 0
                            hid_count = 0
                            for p in range(p_start, p_end):
                                cat_id = int(poly_cats[p])
                                cat_name = (
                                    HLR_CATEGORY_NAMES[cat_id]
                                    if 0 <= cat_id < len(HLR_CATEGORY_NAMES)
                                    else 'visible_sharp'
                                )
                                is_vis = cat_id < 3
                                pt_s = int(poly_offsets[p])
                                pt_e = int(poly_offsets[p + 1])
                                seg_pts = [
                                    (float(pts_xy[k, 0]), float(pts_xy[k, 1]))
                                    for k in range(pt_s, pt_e)
                                ]
                                if len(seg_pts) >= 2:
                                    polylines.append({
                                        'category': cat_name,
                                        'visible': is_vis,
                                        'points': seg_pts,
                                    })
                                    if is_vis:
                                        vis_count += 1
                                    else:
                                        hid_count += 1
                            out.append({
                                'ok': ok,
                                'polylines': polylines,
                                'bbox_2d': _compute_bbox_2d(polylines),
                                'visible_count': vis_count,
                                'hidden_count': hid_count,
                                'backend': 'cpp-openmp',
                            })
                        return out
                    finally:
                        lib.kf_occ_hlr_free(res_ptr)

    return _hlr_python_fallback(
        shape,
        origins,
        dirs,
        xdirs,
        deflection=deflection,
        include_hidden=include_hidden,
    )
