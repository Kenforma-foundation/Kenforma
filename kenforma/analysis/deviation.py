"""
kenforma.analysis.deviation
===========================
3D point-cloud-to-B-Rep / analytical-surface deviation analysis (RMS, mean,
max, p95, and out-of-tolerance violation counts). Pure Python + NumPy at module
load; OCC ``BRepExtrema_DistShapeShape`` / ``BRepClass3d_SolidClassifier`` are
imported lazily only when analyzing a Kenforma ``Part`` or ``TopoDS_Shape``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Optional, Sequence

import numpy as np


def _require_length_mm(val: Any, arg_name: str, *, positive: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint length Quantity, got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('millimeter').magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be convertible to millimeter, got {val!r}.') from exc
    if not math.isfinite(mag) or (positive and mag <= 0.0):
        raise ValueError(f'{arg_name} invalid value {val!r}.')
    return mag


def _coerce_points_mm(points_mm: Sequence[Any]) -> np.ndarray:
    pts_list: list[tuple[float, float, float]] = []
    for i, pt in enumerate(points_mm):
        if len(pt) != 3:
            raise ValueError(f'points_mm[{i}] must have 3 coordinates.')
        coords = []
        for c in pt:
            coords.append(float(c.to('millimeter').magnitude) if hasattr(c, 'to') else float(c))
        pts_list.append((coords[0], coords[1], coords[2]))
    if not pts_list:
        raise ValueError('points_mm must contain at least one 3D point.')
    return np.asarray(pts_list, dtype=float)


@dataclass(frozen=True)
class DeviationSample:
    """Single point-cloud deviation measurement against reference geometry."""

    index: int
    point_mm: tuple[float, float, float]
    closest_point_mm: tuple[float, float, float]
    unsigned_distance_mm: float
    signed_distance_mm: float
    within_tolerance: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            'index': self.index,
            'point_mm': [round(c, 6) for c in self.point_mm],
            'closest_point_mm': [round(c, 6) for c in self.closest_point_mm],
            'unsigned_distance_mm': round(self.unsigned_distance_mm, 6),
            'signed_distance_mm': round(self.signed_distance_mm, 6),
            'within_tolerance': self.within_tolerance,
        }


@dataclass(frozen=True)
class DeviationReport:
    """Summary statistics and per-point samples for 3D deviation analysis."""

    backend: str
    n_points: int
    tolerance_mm: Optional[float]
    rms_mm: float
    mean_mm: float
    max_mm: float
    p95_mm: float
    out_of_tolerance_count: int
    samples: tuple[DeviationSample, ...]

    @property
    def ok(self) -> bool:
        return self.out_of_tolerance_count == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            'backend': self.backend,
            'n_points': self.n_points,
            'tolerance_mm': None if self.tolerance_mm is None else round(self.tolerance_mm, 6),
            'rms_mm': round(self.rms_mm, 6),
            'mean_mm': round(self.mean_mm, 6),
            'max_mm': round(self.max_mm, 6),
            'p95_mm': round(self.p95_mm, 6),
            'out_of_tolerance_count': self.out_of_tolerance_count,
            'ok': self.ok,
            'samples': [s.as_dict() for s in self.samples],
        }


def _eval_numpy_reference(ref: dict[str, Any], pts: np.ndarray, *, signed: bool) -> list[tuple[np.ndarray, float, float]]:
    kind = str(ref.get('kind', '')).strip().lower()
    results: list[tuple[np.ndarray, float, float]] = []
    if kind == 'box':
        bmin = np.asarray(ref['min'], dtype=float)
        bmax = np.asarray(ref['max'], dtype=float)
        for p in pts:
            clamped = np.clip(p, bmin, bmax)
            outside = np.any((p < bmin) | (p > bmax))
            if outside:
                d = float(np.linalg.norm(p - clamped))
                results.append((clamped, d, d))
            else:
                dists_min = p - bmin
                dists_max = bmax - p
                face_dists = np.concatenate([dists_min, dists_max])
                idx = int(np.argmin(face_dists))
                d = float(face_dists[idx])
                closest = p.copy()
                if idx < 3:
                    closest[idx] = bmin[idx]
                else:
                    closest[idx - 3] = bmax[idx - 3]
                results.append((closest, d, -d if signed else d))
    elif kind == 'sphere':
        center = np.asarray(ref['center'], dtype=float)
        radius = float(ref['radius'])
        for p in pts:
            v = p - center
            norm = float(np.linalg.norm(v))
            sdist = norm - radius
            closest = center + (v / norm) * radius if norm > 1e-12 else center + np.array([radius, 0.0, 0.0])
            results.append((closest, abs(sdist), sdist if signed else abs(sdist)))
    elif kind == 'points':
        cloud = np.asarray(ref['points'], dtype=float)
        for p in pts:
            dists = np.linalg.norm(cloud - p, axis=1)
            j = int(np.argmin(dists))
            d = float(dists[j])
            results.append((cloud[j], d, d))
    else:
        raise ValueError(f"Unsupported analytical reference kind {kind!r}; expected 'box', 'sphere', or 'points'.")
    return results


def _eval_occ_shape(part_or_shape: Any, pts: np.ndarray, *, signed: bool) -> list[tuple[np.ndarray, float, float]]:
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_IN
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt

    shape = part_or_shape
    if hasattr(part_or_shape, 'features') and not hasattr(part_or_shape, 'ShapeType'):
        from kenforma.export._step.evaluator import FeatureEvaluator
        shape = FeatureEvaluator().evaluate(part_or_shape).shape

    # Measure distance to the boundary faces (not the solid interior) so interior
    # points report their exact negative distance to the nearest surface.
    boundary = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(boundary)
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    has_faces = False
    while exp.More():
        builder.Add(boundary, exp.Current())
        has_faces = True
        exp.Next()
    dist_target = boundary if has_faces else shape

    classifier = BRepClass3d_SolidClassifier(shape) if signed else None
    results: list[tuple[np.ndarray, float, float]] = []
    for p in pts:
        gp_p = gp_Pnt(float(p[0]), float(p[1]), float(p[2]))
        vtx = BRepBuilderAPI_MakeVertex(gp_p).Vertex()
        ext = BRepExtrema_DistShapeShape(vtx, dist_target)
        ext.Perform()
        if not ext.IsDone() or ext.NbSolution() < 1:
            raise RuntimeError('BRepExtrema_DistShapeShape failed to find closest point.')
        udist = float(ext.Value())
        cp = ext.PointOnShape2(1)
        closest = np.array([cp.X(), cp.Y(), cp.Z()], dtype=float)
        sdist = udist
        if classifier is not None and udist > 1e-9:
            classifier.Perform(gp_p, 1e-6)
            if classifier.State() == TopAbs_IN:
                sdist = -udist
        results.append((closest, udist, sdist))
    return results


def analyze_deviation(
    part_or_shape: Any,
    points_mm: Sequence[Any],
    *,
    tolerance: Any = None,
    signed: bool = True,
) -> DeviationReport:
    """Compute point-cloud-to-B-Rep (or analytical reference) 3D deviation metrics."""
    tol_mm = None if tolerance is None else _require_length_mm(tolerance, 'tolerance', positive=True)
    pts = _coerce_points_mm(points_mm)

    if isinstance(part_or_shape, dict):
        backend = 'numpy'
        raw = _eval_numpy_reference(part_or_shape, pts, signed=signed)
    else:
        backend = 'occ'
        raw = _eval_occ_shape(part_or_shape, pts, signed=signed)

    samples: list[DeviationSample] = []
    unsigned_arr: list[float] = []
    out_of_tol = 0
    for idx, (p, (closest, udist, sdist)) in enumerate(zip(pts, raw)):
        ok = True if tol_mm is None else (udist <= tol_mm)
        if not ok:
            out_of_tol += 1
        unsigned_arr.append(udist)
        samples.append(DeviationSample(
            index=idx,
            point_mm=(float(p[0]), float(p[1]), float(p[2])),
            closest_point_mm=(float(closest[0]), float(closest[1]), float(closest[2])),
            unsigned_distance_mm=udist,
            signed_distance_mm=sdist,
            within_tolerance=ok,
        ))

    arr = np.asarray(unsigned_arr, dtype=float)
    return DeviationReport(
        backend=backend,
        n_points=len(samples),
        tolerance_mm=tol_mm,
        rms_mm=float(np.sqrt(np.mean(arr ** 2))),
        mean_mm=float(np.mean(arr)),
        max_mm=float(np.max(arr)),
        p95_mm=float(np.percentile(arr, 95)),
        out_of_tolerance_count=out_of_tol,
        samples=tuple(samples),
    )
