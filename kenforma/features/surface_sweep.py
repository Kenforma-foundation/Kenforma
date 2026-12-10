"""
kenforma.features.surface_sweep
===============================
Self-registering plugin for ``kind='surface_sweep'``
(``Part.surface_sweep``).

Sweeps a 2D/3D profile wire along a 2D/3D path wire to build an open
swept surface sheet via lazy OCC ``BRepOffsetAPI_MakePipe``. Pure Python
at module load time — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def _to_si_point3(part, pt, arg_name: str) -> tuple[float, float, float]:
    """Convert a 2D or 3D tuple of Pint length Quantities to SI metres."""
    if isinstance(pt, (str, bytes)) or not hasattr(pt, '__iter__'):
        raise TypeError(
            f'Part.surface_sweep: {arg_name} entries must be 2D/3D point tuples, '
            f'got {type(pt).__name__}.'
        )
    coords = list(pt)
    if len(coords) == 2:
        x = part._to_si_length(coords[0], _method='Part.surface_sweep', _arg_name=f'{arg_name}.x')
        y = part._to_si_length(coords[1], _method='Part.surface_sweep', _arg_name=f'{arg_name}.y')
        z = 0.0
    elif len(coords) == 3:
        x = part._to_si_length(coords[0], _method='Part.surface_sweep', _arg_name=f'{arg_name}.x')
        y = part._to_si_length(coords[1], _method='Part.surface_sweep', _arg_name=f'{arg_name}.y')
        z = part._to_si_length(coords[2], _method='Part.surface_sweep', _arg_name=f'{arg_name}.z')
    else:
        raise ValueError(
            f'Part.surface_sweep: {arg_name} point must have 2 or 3 coordinates, '
            f'got {len(coords)}.'
        )
    vals = (float(x), float(y), float(z))
    if not all(math.isfinite(v) for v in vals):
        raise ValueError(f'Part.surface_sweep: {arg_name} coordinates must be finite.')
    return vals


def _normalize_curve_input(part, curve, arg_name: str) -> dict:
    """Accept a sketch function/name, FeatureNode, or sequence of Pint points."""
    if callable(curve):
        sk_name = getattr(curve, '_sketch_name', None) or getattr(curve, '__name__', None)
        if not sk_name:
            raise TypeError(
                f'Part.surface_sweep: {arg_name} callable must be a registered sketch.'
            )
        return {'kind': 'sketch', 'name': str(sk_name)}

    if isinstance(curve, str):
        if not curve.strip():
            raise ValueError(f'Part.surface_sweep: {arg_name} name cannot be empty.')
        return {'kind': 'sketch', 'name': curve.strip()}

    node_kind = getattr(curve, 'kind', None)
    node_name = getattr(curve, 'name', None)
    if isinstance(node_kind, str) and isinstance(node_name, str):
        return {'kind': 'feature', 'name': node_name}

    if isinstance(curve, (list, tuple)):
        if len(curve) < 2:
            raise ValueError(
                f'Part.surface_sweep: {arg_name} point sequence needs at least 2 points.'
            )
        pts_si = tuple(_to_si_point3(part, pt, arg_name) for pt in curve)
        return {'kind': 'points', 'points_si': pts_si}

    raise TypeError(
        f'Part.surface_sweep: {arg_name} must be a sketch, path FeatureNode, '
        f'or sequence of Pint length points, got {type(curve).__name__}.'
    )


def surface_sweep(
    self,
    profile,
    path,
    *,
    name: Optional[str] = None,
):
    """Sweep an open or closed profile wire along a 2D/3D path into a surface sheet.

    Parameters
    ----------
    profile : sketch, str, or sequence of Pint 2D/3D points
        Section wire to sweep.
    path : sketch, FeatureNode, str, or sequence of Pint 2D/3D points
        Spine wire along which ``profile`` is swept.
    name : str, optional
        Feature name. Auto-generated as ``SurfaceSweep1`` if omitted.
    """
    from kenforma.part import FeatureNode

    prof_spec = _normalize_curve_input(self, profile, 'profile')
    path_spec = _normalize_curve_input(self, path, 'path')

    feature_name = name or self._next_name('SurfaceSweep')
    node = FeatureNode(
        name=feature_name,
        kind='surface_sweep',
        params={
            'profile': prof_spec,
            'path': path_spec,
        },
    )
    return self._register_feature(node)


def propagate_surface_sweep(reg, node, part) -> None:
    """Surface sweep creates an open surface body with face ``<stem>.sheet``."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.sheet', node.name)


def _points_mm_to_wire(points_mm: list[tuple[float, float, float]], feat_name: str):
    """Build an OCC ``TopoDS_Wire`` polyline from 3D millimetre points."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.gp import gp_Pnt

    from kenforma.export._step.errors import FeatureBuildError

    if len(points_mm) < 2:
        raise FeatureBuildError(
            f"'{feat_name}': wire requires at least 2 distinct points."
        )
    mk_wire = BRepBuilderAPI_MakeWire()
    added = 0
    for i in range(len(points_mm) - 1):
        p0 = points_mm[i]
        p1 = points_mm[i + 1]
        if math.dist(p0, p1) <= 1e-9:
            continue
        edge = BRepBuilderAPI_MakeEdge(gp_Pnt(*p0), gp_Pnt(*p1)).Edge()
        mk_wire.Add(edge)
        added += 1
    if added == 0 or not mk_wire.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': failed to construct OCC wire from points."
        )
    return mk_wire.Wire()


def _plane_2d_to_3d_mm(plane, u_mm: float, v_mm: float) -> tuple[float, float, float]:
    """Map sketch-local ``(u, v)`` mm onto a ReferencePlane in world mm."""
    plane_enum = getattr(plane, 'plane', None)
    pname = getattr(plane_enum, 'name', str(plane_enum or 'XY')).upper()
    offset_mm = float(getattr(plane, 'offset', 0.0) or 0.0) * 1000.0
    if getattr(plane, 'flipped', False):
        offset_mm = -offset_mm
    if pname == 'XZ':
        return (u_mm, offset_mm, v_mm)
    if pname == 'YZ':
        return (offset_mm, u_mm, v_mm)
    return (u_mm, v_mm, offset_mm)


def _resolve_curve_to_wire(evaluator, spec: dict, feat_name: str):
    """Resolve a normalized curve spec into an OCC ``TopoDS_Wire`` in mm."""
    from kenforma.export._step.errors import FeatureBuildError

    kind = spec.get('kind')
    if kind == 'points':
        pts_mm = [
            (p[0] * 1000.0, p[1] * 1000.0, p[2] * 1000.0)
            for p in spec.get('points_si', ())
        ]
        return _points_mm_to_wire(pts_mm, feat_name)

    part = evaluator._part
    name = spec.get('name')
    if kind == 'feature':
        feat = part.get_feature(name)
        fparams = getattr(feat, 'params', {}) or {}
        pts_si = fparams.get('points_si') or fparams.get('points')
        if pts_si:
            pts_mm = [
                (float(p[0]) * 1000.0, float(p[1]) * 1000.0, float(p[2]) * 1000.0)
                for p in pts_si
            ]
            return _points_mm_to_wire(pts_mm, feat_name)
        raise FeatureBuildError(
            f"'{feat_name}': path feature {name!r} has no sweepable point table."
        )

    sketches = getattr(part, '_sketches', {}) or {}
    sk_entry = sketches.get(name)
    if sk_entry is None:
        raise FeatureBuildError(
            f"'{feat_name}': sketch {name!r} was not found on part."
        )
    sk_obj = sk_entry[0] if isinstance(sk_entry, tuple) else sk_entry
    plane = sk_entry[1] if isinstance(sk_entry, tuple) and len(sk_entry) > 1 else getattr(sk_obj, 'plane', None)

    polylines = getattr(sk_obj, 'polylines', None) or getattr(sk_obj, '_polylines', None) or []
    if polylines:
        poly = polylines[0]
        raw_pts = getattr(poly, 'points', poly)
        pts_mm = []
        for pt in raw_pts:
            u_m = float(pt[0].to('meter').magnitude) if hasattr(pt[0], 'to') else float(pt[0])
            v_m = float(pt[1].to('meter').magnitude) if hasattr(pt[1], 'to') else float(pt[1])
            pts_mm.append(_plane_2d_to_3d_mm(plane, u_m * 1000.0, v_m * 1000.0))
        closed = bool(getattr(poly, 'closed', False))
        if closed and len(pts_mm) >= 3 and math.dist(pts_mm[0], pts_mm[-1]) > 1e-9:
            pts_mm.append(pts_mm[0])
        return _points_mm_to_wire(pts_mm, feat_name)

    raise FeatureBuildError(
        f"'{feat_name}': sketch {name!r} has no polyline wire for surface_sweep."
    )


def eval_surface_sweep(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='surface_sweep'``."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipe
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'surface_sweep')
    prof_wire = _resolve_curve_to_wire(evaluator, params['profile'], feat_name)
    path_wire = _resolve_curve_to_wire(evaluator, params['path'], feat_name)

    pipe = BRepOffsetAPI_MakePipe(path_wire, prof_wire)
    pipe.Build()
    if not pipe.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': BRepOffsetAPI_MakePipe failed for surface_sweep."
        )
    sheet = pipe.Shape()
    if not BRepCheck_Analyzer(sheet).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': swept surface failed BRepCheck_Analyzer."
        )

    props = GProp_GProps()
    brepgprop.SurfaceProperties(sheet, props)
    params['_surface_sweep_area_m2'] = float(props.Mass()) * 1e-6

    if hasattr(evaluator, '_surface_bodies') and isinstance(
        evaluator._surface_bodies, dict
    ):
        evaluator._surface_bodies[node.name] = sheet
    return current_solid


SURFACE_SWEEP_SPEC = register_feature(
    FeatureSpec(
        kind='surface_sweep',
        part_method='surface_sweep',
        part_builder=surface_sweep,
        propagate=propagate_surface_sweep,
        occ_eval='kenforma.features.surface_sweep:eval_surface_sweep',
        format_spec_shipped=True,
        is_body_op=False,
        modifies_faces=True,
    )
)
