"""Assembly pairwise interference, contact & clearance audit matrix.

Pure-Python + NumPy AABB broadphase with optional lazy OCC B-Rep narrowphase
(``BRepExtrema_DistShapeShape`` + ``BRepAlgoAPI_Common`` volume).
Zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping

import numpy as np


def _req_nonneg_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a non-negative number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval < 0.0:
        raise ValueError(f'{name} must be finite and >= 0, got {val!r}.')
    return fval


def _parse_bbox_mm(name: str, raw: Any) -> tuple[np.ndarray, np.ndarray]:
    """Normalize a 6-tuple or ((xmin,ymin,zmin),(xmax,ymax,zmax)) bbox to (lo, hi)."""
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        lo_arr = np.asarray(raw[0], dtype=np.float64).reshape(-1)
        hi_arr = np.asarray(raw[1], dtype=np.float64).reshape(-1)
    elif isinstance(raw, (list, tuple, np.ndarray)):
        flat = np.asarray(raw, dtype=np.float64).reshape(-1)
        if flat.size != 6:
            raise ValueError(
                f'bbox for {name!r} must have 6 floats or ((xmin,ymin,zmin),(xmax,ymax,zmax)), '
                f'got length {flat.size}.'
            )
        lo_arr, hi_arr = flat[:3], flat[3:]
    else:
        raise TypeError(f'bbox for {name!r} must be a sequence, got {type(raw).__name__}.')

    if lo_arr.size != 3 or hi_arr.size != 3:
        raise ValueError(f'bbox for {name!r} corners must each have 3 coordinates.')
    if not (np.all(np.isfinite(lo_arr)) and np.all(np.isfinite(hi_arr))):
        raise ValueError(f'bbox for {name!r} contains non-finite coordinates.')
    if np.any(lo_arr > hi_arr):
        raise ValueError(f'bbox for {name!r} has min > max: {lo_arr.tolist()} vs {hi_arr.tolist()}.')
    return lo_arr, hi_arr


def _aabb_pair_metrics(
    lo_a: np.ndarray,
    hi_a: np.ndarray,
    lo_b: np.ndarray,
    hi_b: np.ndarray,
) -> tuple[float, float]:
    """Return exact (min_distance_mm, overlap_volume_mm3) for two AABBs."""
    gap = np.maximum(0.0, np.maximum(lo_a - hi_b, lo_b - hi_a))
    dist = float(np.linalg.norm(gap))
    ov = np.maximum(0.0, np.minimum(hi_a, hi_b) - np.maximum(lo_a, lo_b))
    ov_vol = float(ov[0] * ov[1] * ov[2])
    return dist, ov_vol


def _refine_pair_occ(
    shape_a: Any,
    shape_b: Any,
    contact_tol_mm: float,
) -> tuple[float, float]:
    """Lazy OCC narrowphase: BRepExtrema distance + BRepAlgoAPI_Common overlap volume."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    ext = BRepExtrema_DistShapeShape(shape_a, shape_b)
    ext.Perform()
    if not ext.IsDone():
        raise RuntimeError('BRepExtrema_DistShapeShape failed to converge.')
    dist = max(0.0, float(ext.Value()))

    ov_vol = 0.0
    if dist <= contact_tol_mm:
        common = BRepAlgoAPI_Common(shape_a, shape_b)
        common.Build()
        if common.IsDone():
            props = GProp_GProps()
            brepgprop.VolumeProperties(common.Shape(), props)
            ov_vol = max(0.0, float(props.Mass()))
    return dist, ov_vol


@dataclass(frozen=True)
class PairAuditEntry:
    """Pairwise interference, contact, or clearance audit result."""

    pair: tuple[str, str]
    status: str
    min_distance_mm: float
    overlap_volume_mm3: float
    meets_clearance: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'pair': list(self.pair),
            'status': self.status,
            'min_distance_mm': round(self.min_distance_mm, 6),
            'overlap_volume_mm3': round(self.overlap_volume_mm3, 6),
            'meets_clearance': self.meets_clearance,
        }


@dataclass(frozen=True)
class InterferenceAuditReport:
    """Full pairwise assembly interference, contact, and clearance report."""

    entries: tuple[PairAuditEntry, ...]
    n_interferences: int
    n_contacts: int
    n_clearances: int
    min_clearance_mm: float
    min_required_clearance_mm: float
    passed: bool

    def to_markdown(self) -> str:
        lines = [
            '| Pair | Status | Min Distance (mm) | Overlap Volume (mm^3) | Meets Clearance |',
            '| --- | --- | ---: | ---: | :---: |',
        ]
        for entry in self.entries:
            pair_str = f'{entry.pair[0]} <-> {entry.pair[1]}'
            ok_str = 'PASS' if entry.meets_clearance else 'FAIL'
            lines.append(
                f'| {pair_str} | {entry.status} | {entry.min_distance_mm:.4f} | '
                f'{entry.overlap_volume_mm3:.4f} | {ok_str} |'
            )
        summary = (
            f'\nSummary: {self.n_interferences} interference(s), '
            f'{self.n_contacts} contact(s), {self.n_clearances} clearance(s) — '
            f'{"PASS" if self.passed else "FAIL"}.'
        )
        lines.append(summary)
        return '\n'.join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_interferences': self.n_interferences,
            'n_contacts': self.n_contacts,
            'n_clearances': self.n_clearances,
            'min_clearance_mm': (
                round(self.min_clearance_mm, 6)
                if math.isfinite(self.min_clearance_mm)
                else None
            ),
            'min_required_clearance_mm': round(self.min_required_clearance_mm, 6),
            'passed': self.passed,
            'entries': [e.to_dict() for e in self.entries],
        }


def audit_assembly_clearances(
    bboxes_mm: Mapping[str, Any],
    min_required_clearance_mm: float = 0.0,
    contact_tol_mm: float = 1e-3,
    occ_shapes: Mapping[str, Any] | None = None,
) -> InterferenceAuditReport:
    """Run pairwise AABB broadphase + optional exact OCC B-Rep narrowphase audit."""
    if not isinstance(bboxes_mm, Mapping) or len(bboxes_mm) < 2:
        raise ValueError('bboxes_mm must be a mapping with at least 2 instances.')
    min_req = _req_nonneg_float(min_required_clearance_mm, 'min_required_clearance_mm')
    tol = _req_nonneg_float(contact_tol_mm, 'contact_tol_mm')

    names = sorted(str(k) for k in bboxes_mm)
    parsed = {n: _parse_bbox_mm(n, bboxes_mm[n]) for n in names}

    if occ_shapes is not None:
        if not isinstance(occ_shapes, Mapping):
            raise TypeError('occ_shapes must be a mapping of instance name -> TopoDS_Shape.')
        missing = [n for n in names if n not in occ_shapes or occ_shapes[n] is None]
        if missing:
            raise ValueError(f'occ_shapes missing shape(s) for: {", ".join(missing)}.')

    entries: list[PairAuditEntry] = []
    n_int = 0
    n_con = 0
    n_clr = 0

    pair_names = [
        (names[i], names[j])
        for i in range(len(names))
        for j in range(i + 1, len(names))
    ]
    batched_dists: list[dict[str, Any]] | None = None
    if occ_shapes is not None and len(pair_names) >= 2:
        from kenforma._native.occ_bridge import occ_min_distance_batch
        batched_dists = occ_min_distance_batch(
            [(occ_shapes[na], occ_shapes[nb]) for na, nb in pair_names]
        )

    for pair_idx, (na, nb) in enumerate(pair_names):
        lo_a, hi_a = parsed[na]
        lo_b, hi_b = parsed[nb]
        aabb_dist, aabb_ov = _aabb_pair_metrics(lo_a, hi_a, lo_b, hi_b)

        if occ_shapes is not None:
            if batched_dists is not None and batched_dists[pair_idx].get('ok'):
                dist = max(0.0, float(batched_dists[pair_idx]['distance']))
                if dist <= tol:
                    dist, ov_vol = _refine_pair_occ(occ_shapes[na], occ_shapes[nb], tol)
                else:
                    ov_vol = 0.0
            else:
                dist, ov_vol = _refine_pair_occ(occ_shapes[na], occ_shapes[nb], tol)
        else:
            dist, ov_vol = aabb_dist, aabb_ov

        if ov_vol > 1e-6:
            status = 'interference'
            dist_out = 0.0
            n_int += 1
        elif dist <= tol:
            status = 'contact'
            dist_out = 0.0 if dist <= tol else dist
            ov_vol = 0.0
            n_con += 1
        else:
            status = 'clearance'
            dist_out = dist
            ov_vol = 0.0
            n_clr += 1

        meets = (status != 'interference') and (dist_out + 1e-9 >= min_req)
        entries.append(PairAuditEntry(
            pair=(na, nb),
            status=status,
            min_distance_mm=dist_out,
            overlap_volume_mm3=ov_vol,
            meets_clearance=meets,
        ))

    min_clr = min((e.min_distance_mm for e in entries), default=math.inf)
    passed = all(e.meets_clearance for e in entries)
    return InterferenceAuditReport(
        entries=tuple(entries),
        n_interferences=n_int,
        n_contacts=n_con,
        n_clearances=n_clr,
        min_clearance_mm=min_clr,
        min_required_clearance_mm=min_req,
        passed=passed,
    )


__all__ = [
    'PairAuditEntry',
    'InterferenceAuditReport',
    'audit_assembly_clearances',
]
