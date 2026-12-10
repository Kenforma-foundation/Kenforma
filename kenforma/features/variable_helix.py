"""
kenforma.features.variable_helix
================================
Self-registering plugin for ``Part.variable_helix`` — multi-segment
variable-pitch 3D helix and flat Archimedean spiral curve generator.

Pure Python at module load — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np
import pint

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import meter


def _require_length_si(value, *, arg_name: str, allow_zero: bool = False) -> float:
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f'Part.variable_helix({arg_name}) requires a length Quantity '
            f'(e.g. 5 * mm), got {type(value).__name__}'
        )
    try:
        si = float(value.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(
            f'Part.variable_helix({arg_name}) requires length dimensionality'
        ) from exc
    if not math.isfinite(si):
        raise ValueError(f'Part.variable_helix({arg_name}) must be finite')
    if allow_zero:
        if si < 0.0:
            raise ValueError(f'Part.variable_helix({arg_name}) must be >= 0')
    elif si <= 0.0:
        raise ValueError(f'Part.variable_helix({arg_name}) must be > 0')
    return si


def _norm_axis(axis: Sequence[float]) -> list[float]:
    arr = np.asarray(axis, dtype=np.float64).reshape(3)
    if not np.isfinite(arr).all():
        raise ValueError('Part.variable_helix(axis=...) must be finite')
    n = float(np.linalg.norm(arr))
    if n <= 1e-12:
        raise ValueError('Part.variable_helix(axis=...) must be non-zero')
    return (arr / n).tolist()


def sample_variable_helix_points(params: dict) -> np.ndarray:
    """Sample ``(M, 3)`` points in SI metres along a variable helix or spiral."""
    segs = params['segments']
    origin = np.asarray(params['origin_si'], dtype=np.float64)
    axis = np.asarray(params['axis'], dtype=np.float64)
    flat_spiral = bool(params.get('flat_spiral', False))
    spt = max(8, int(params.get('samples_per_turn', 32)))

    ref = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = ref - float(np.dot(ref, axis)) * axis
    u /= float(np.linalg.norm(u))
    v = np.cross(axis, u)

    pts: list[np.ndarray] = []
    theta_cur = 0.0
    z_cur = 0.0
    n_segs = len(segs)

    for idx, seg in enumerate(segs):
        turns = float(seg['turns'])
        pitch = float(seg['pitch_si'])
        r0 = float(seg['radius_si'])
        if idx + 1 < n_segs:
            r1 = float(segs[idx + 1]['radius_si'])
        elif flat_spiral and n_segs == 1:
            # Single-segment flat Archimedean spiral grows radially by pitch per turn
            r1 = r0 + pitch * turns
        else:
            r1 = r0

        n_steps = max(4, int(math.ceil(turns * spt)))
        start_k = 0 if idx == 0 else 1
        for k in range(start_k, n_steps + 1):
            frac = k / float(n_steps)
            th = theta_cur + frac * 2.0 * math.pi * turns
            r = r0 + (r1 - r0) * frac
            z = 0.0 if flat_spiral else (z_cur + frac * pitch * turns)
            p = origin + r * (math.cos(th) * u + math.sin(th) * v) + z * axis
            pts.append(p)
        theta_cur += 2.0 * math.pi * turns
        if not flat_spiral:
            z_cur += pitch * turns

    return np.vstack(pts)


def variable_helix(
    self,
    segments: Sequence,
    *,
    origin: Optional[Sequence] = None,
    axis: Sequence[float] = (0.0, 0.0, 1.0),
    flat_spiral: bool = False,
    samples_per_turn: int = 32,
    name: Optional[str] = None,
):
    """Add a variable-pitch 3D helix or flat Archimedean spiral curve.

    Parameters
    ----------
    segments : sequence of (turns, pitch, radius)
        Each entry gives ``turns`` (positive number), ``pitch`` (Pint
        length Quantity), and ``radius`` (Pint length Quantity).
    origin : 3-tuple of length Quantity, optional
        Start frame origin (defaults to ``(0, 0, 0)``).
    axis : 3-tuple of float
        Helix axis direction (defaults to ``+Z``).
    flat_spiral : bool
        When True, builds a planar Archimedean spiral in the plane normal
        to *axis* (radial growth = ``pitch`` per turn for a 1-segment
        spiral, or piecewise-linear across segment radii).
    samples_per_turn : int
        Interpolation samples per turn (default 32).
    name : str, optional
        Feature name (defaults to ``VariableHelix1``, ...).
    """
    from kenforma.part import FeatureNode

    seg_list = list(segments)
    if not seg_list:
        raise ValueError('Part.variable_helix requires at least one segment')

    parsed_segs: list[dict[str, float]] = []
    for i, item in enumerate(seg_list):
        if isinstance(item, dict):
            turns_raw = item['turns']
            pitch_raw = item['pitch']
            radius_raw = item['radius']
        else:
            if len(item) != 3:
                raise ValueError(
                    f'Part.variable_helix: segment[{i}] must be (turns, pitch, radius)'
                )
            turns_raw, pitch_raw, radius_raw = item
        if isinstance(turns_raw, bool) or not isinstance(turns_raw, (int, float)):
            raise TypeError(f'Part.variable_helix: segment[{i}].turns must be a number')
        turns = float(turns_raw)
        if not math.isfinite(turns) or turns <= 0.0:
            raise ValueError(f'Part.variable_helix: segment[{i}].turns must be > 0')
        pitch_si = _require_length_si(
            pitch_raw, arg_name=f'segments[{i}].pitch', allow_zero=bool(flat_spiral))
        radius_si = _require_length_si(
            radius_raw, arg_name=f'segments[{i}].radius', allow_zero=False)
        parsed_segs.append({
            'turns': turns,
            'pitch_si': pitch_si,
            'radius_si': radius_si,
        })

    if origin is None:
        origin_si = [0.0, 0.0, 0.0]
    else:
        oseq = tuple(origin)
        if len(oseq) != 3:
            raise ValueError('Part.variable_helix(origin=...) must have 3 coordinates')
        origin_si = [
            _require_length_si(c, arg_name=f'origin[{i}]', allow_zero=True)
            for i, c in enumerate(oseq)
        ]

    axis_unit = _norm_axis(axis)
    params = {
        'segments': parsed_segs,
        'origin_si': origin_si,
        'axis': axis_unit,
        'flat_spiral': bool(flat_spiral),
        'samples_per_turn': max(8, int(samples_per_turn)),
    }
    pts = sample_variable_helix_points(params)
    arc_len = float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))
    params['arc_length_si'] = arc_len

    if name is None:
        existing = sum(1 for f in self._features if f.kind == 'variable_helix')
        feature_name = f'VariableHelix{existing + 1}'
    else:
        feature_name = str(name)

    node = FeatureNode(name=feature_name, kind='variable_helix', params=params)
    return self._register_feature(node)


def propagate_variable_helix(reg, node, part) -> None:
    """3D curve feature — does not create solid faces."""
    pass


def eval_variable_helix(evaluator, node, params, current_solid):
    """Lazy-OCC evaluator building a smooth B-spline wire for ``variable_helix``."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.gp import gp_Pnt

    from kenforma.export._step.errors import FeatureBuildError

    pts_mm = sample_variable_helix_points(params) * 1000.0
    n_pts = int(pts_mm.shape[0])
    arr = TColgp_Array1OfPnt(1, n_pts)
    for i in range(n_pts):
        arr.SetValue(i + 1, gp_Pnt(
            float(pts_mm[i, 0]), float(pts_mm[i, 1]), float(pts_mm[i, 2])))

    interp = GeomAPI_PointsToBSpline(arr)
    if not interp.IsDone():
        raise FeatureBuildError(
            f"'{node.name}': GeomAPI_PointsToBSpline failed for variable_helix.",
            feature=node.name,
        )
    edge = BRepBuilderAPI_MakeEdge(interp.Curve()).Edge()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()

    curves = getattr(evaluator, '_curve_shapes', None)
    if curves is None:
        curves = {}
        evaluator._curve_shapes = curves
    curves[node.name] = wire
    return current_solid


VARIABLE_HELIX_SPEC = register_feature(FeatureSpec(
    kind='variable_helix',
    part_method='variable_helix',
    part_builder=variable_helix,
    propagate=propagate_variable_helix,
    occ_eval='kenforma.features.variable_helix:eval_variable_helix',
    format_spec_shipped=True,
))
