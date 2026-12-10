"""Pure-Python + NumPy mold & tooling engine (zero OCC imports).

Provides :func:`analyze_draft`, :func:`extract_parting_line`, and
:func:`compute_tooling_split` with strict Pint unit validation.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import degree

def _req_qty(val: Any, unit: str, kind: str, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a {kind} Quantity, got {type(val).__name__}.')
    try:
        mag = float(val.to(unit).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a {kind} Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag

def _req_len_vec3_mm(vec: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(vec, (tuple, list)) or len(vec) != 3:
        raise TypeError(f'{name} must be a 3-tuple of length Quantities, got {vec!r}.')
    return tuple(_req_qty(vec[i], 'mm', 'length', f'{name}[{i}]') for i in range(3))  # type: ignore[return-value]

def _unit_vec3(vec: Sequence[float], name: str = 'pull_direction') -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float64).reshape(-1)
    if arr.size != 3 or not np.all(np.isfinite(arr)):
        raise ValueError(f'{name} must be a finite 3-vector, got {vec!r}')
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError(f'{name} must be non-zero, got {vec!r}')
    return arr / norm

def _coerce_point_mm(pt: Any, name: str) -> tuple[float, float, float]:
    if isinstance(pt, np.ndarray):
        arr = pt.astype(np.float64).reshape(-1)
        if arr.size != 3 or not np.all(np.isfinite(arr)):
            raise ValueError(f'{name} must be a finite 3-point, got {pt!r}')
        return (float(arr[0]), float(arr[1]), float(arr[2]))
    if not isinstance(pt, (tuple, list)) or len(pt) != 3:
        raise TypeError(f'{name} must be a 3-point (mm floats or length Quantities), got {pt!r}.')
    vals = [_req_qty(c, 'mm', 'length', f'{name}[{i}]') if hasattr(c, 'to') else float(c) for i, c in enumerate(pt)]
    if not all(math.isfinite(v) for v in vals):
        raise ValueError(f'{name} contains non-finite coordinate: {pt!r}')
    return (vals[0], vals[1], vals[2])

def _rvec(vec: Sequence[float]) -> list[float]:
    return [round(float(c), 6) for c in vec]

class DraftClassification(str, Enum):
    """Per-face draft classification relative to mold pull direction."""
    POSITIVE_DRAFT = 'POSITIVE_DRAFT'
    NEGATIVE_DRAFT = 'NEGATIVE_DRAFT'
    STRADDLE = 'STRADDLE'
    NEUTRAL = 'NEUTRAL'

@dataclass(frozen=True)
class MoldFace:
    """Planar or triangulated face normal samples for mold analysis."""
    face_id: str
    normals: np.ndarray | Sequence[float] | Sequence[Sequence[float]]
    area_mm2: float = 0.0

@dataclass(frozen=True)
class MoldEdge:
    """Topological edge connecting two faces with 3D endpoint coordinates (mm)."""
    edge_id: str
    face_a: str
    face_b: str
    start: tuple[Any, Any, Any]
    end: tuple[Any, Any, Any]

@dataclass(frozen=True)
class FaceDraftReport:
    """Draft angle & undercut classification for a single face."""
    face_id: str
    classification: DraftClassification
    min_angle_deg: float
    max_angle_deg: float
    is_undercut: bool
    area_mm2: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            'face_id': self.face_id, 'classification': self.classification.value,
            'min_angle_deg': round(self.min_angle_deg, 6), 'max_angle_deg': round(self.max_angle_deg, 6),
            'is_undercut': self.is_undercut, 'area_mm2': round(self.area_mm2, 6),
        }

@dataclass(frozen=True)
class DraftAnalysisResult:
    """Summary of draft analysis across all faces of a part."""
    pull_direction: tuple[float, float, float]
    min_draft_angle_deg: float
    faces: tuple[FaceDraftReport, ...]
    positive_face_ids: tuple[str, ...]
    negative_face_ids: tuple[str, ...]
    straddle_face_ids: tuple[str, ...]
    neutral_face_ids: tuple[str, ...]
    undercut_face_ids: tuple[str, ...]
    min_draft_deg: float
    max_draft_deg: float

    @property
    def has_undercuts(self) -> bool:
        return bool(self.undercut_face_ids)

    def to_dict(self) -> dict[str, Any]:
        return {
            'pull_direction': _rvec(self.pull_direction), 'min_draft_angle_deg': round(self.min_draft_angle_deg, 6),
            'faces': [f.to_dict() for f in self.faces], 'positive_face_ids': list(self.positive_face_ids),
            'negative_face_ids': list(self.negative_face_ids), 'straddle_face_ids': list(self.straddle_face_ids),
            'neutral_face_ids': list(self.neutral_face_ids), 'undercut_face_ids': list(self.undercut_face_ids),
            'has_undercuts': self.has_undercuts, 'min_draft_deg': round(self.min_draft_deg, 6),
            'max_draft_deg': round(self.max_draft_deg, 6),
        }

@dataclass(frozen=True)
class PartingLineResult:
    """Extracted parting silhouette edges, loop topology, and closure audit."""
    pull_direction: tuple[float, float, float]
    cavity_face_ids: tuple[str, ...]
    core_face_ids: tuple[str, ...]
    parting_edge_ids: tuple[str, ...]
    loops: tuple[tuple[str, ...], ...]
    is_closed: bool
    open_endpoints: tuple[tuple[float, float, float], ...]
    open_gap_warnings: tuple[str, ...]
    total_length_mm: float
    draft_analysis: DraftAnalysisResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'pull_direction': _rvec(self.pull_direction), 'cavity_face_ids': list(self.cavity_face_ids),
            'core_face_ids': list(self.core_face_ids), 'parting_edge_ids': list(self.parting_edge_ids),
            'loops': [list(loop) for loop in self.loops], 'is_closed': self.is_closed,
            'open_endpoints': [_rvec(pt) for pt in self.open_endpoints],
            'open_gap_warnings': list(self.open_gap_warnings), 'total_length_mm': round(self.total_length_mm, 6),
            'draft_analysis': self.draft_analysis.to_dict(),
        }

@dataclass(frozen=True)
class MoldBlockSpec:
    """Axis-aligned mold insert block bounds (mm) and volume (mm^3)."""
    name: str
    bounds_min_mm: tuple[float, float, float]
    bounds_max_mm: tuple[float, float, float]
    size_mm: tuple[float, float, float]
    volume_mm3: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name, 'bounds_min_mm': _rvec(self.bounds_min_mm),
            'bounds_max_mm': _rvec(self.bounds_max_mm), 'size_mm': _rvec(self.size_mm),
            'volume_mm3': round(self.volume_mm3, 6),
        }

@dataclass(frozen=True)
class ToolingSplitResult:
    """Core & cavity mold insert split summary and volumetric envelopes."""
    pull_direction: tuple[float, float, float]
    parting_z_mm: float
    core_block: MoldBlockSpec
    cavity_block: MoldBlockSpec
    parting_plane_origin_mm: tuple[float, float, float]
    shutoff_area_mm2: float
    part_envelope_volume_mm3: float
    total_mold_volume_mm3: float
    shutoff_summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'pull_direction': _rvec(self.pull_direction), 'parting_z_mm': round(self.parting_z_mm, 6),
            'core_block': self.core_block.to_dict(), 'cavity_block': self.cavity_block.to_dict(),
            'parting_plane_origin_mm': _rvec(self.parting_plane_origin_mm),
            'shutoff_area_mm2': round(self.shutoff_area_mm2, 6),
            'part_envelope_volume_mm3': round(self.part_envelope_volume_mm3, 6),
            'total_mold_volume_mm3': round(self.total_mold_volume_mm3, 6), 'shutoff_summary': self.shutoff_summary,
        }

def _coerce_face(raw: Any) -> tuple[str, np.ndarray, float]:
    if isinstance(raw, MoldFace):
        face_id, normals_raw, area = raw.face_id, raw.normals, float(raw.area_mm2)
    elif isinstance(raw, dict):
        if 'face_id' not in raw:
            raise KeyError("Face dict must contain 'face_id'.")
        face_id = str(raw['face_id'])
        normals_raw = raw['normals'] if 'normals' in raw else raw['normal']
        area = float(raw.get('area_mm2', 0.0))
    else:
        raise TypeError(f'Expected MoldFace or dict, got {type(raw).__name__}.')

    arr = np.asarray(normals_raw, dtype=np.float64)
    if arr.ndim == 1 and arr.size == 3:
        arr = arr.reshape(1, 3)
    elif not (arr.ndim == 2 and arr.shape[1] == 3 and arr.shape[0] > 0):
        raise ValueError(f'Face {face_id!r} normals must have shape (3,) or (N, 3), got {arr.shape}.')
    if not np.all(np.isfinite(arr)):
        raise ValueError(f'Face {face_id!r} contains non-finite normals.')
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    if np.any(norms <= 1e-12):
        raise ValueError(f'Face {face_id!r} contains a zero-length normal.')
    return face_id, arr / norms, area

def analyze_draft(
    faces: Sequence[MoldFace | dict[str, Any]],
    pull_direction: Sequence[float] = (0.0, 0.0, 1.0),
    min_draft_angle: Any = 1.0 * degree,
) -> DraftAnalysisResult:
    """Classify planar or triangulated face normals against *pull_direction*."""
    pull = _unit_vec3(pull_direction, 'pull_direction')
    min_deg = _req_qty(min_draft_angle, 'degree', 'angle', 'min_draft_angle')
    if min_deg < 0.0 or min_deg >= 90.0:
        raise ValueError(f'min_draft_angle must be in [0, 90) degrees, got {min_deg}')
    if not faces:
        raise ValueError('faces must be non-empty.')

    reports: list[FaceDraftReport] = []
    pos_ids, neg_ids, straddle_ids, neutral_ids, undercut_ids = [], [], [], [], []
    global_min, global_max = float('inf'), float('-inf')

    for raw in faces:
        face_id, unit_normals, area = _coerce_face(raw)
        angles = np.degrees(np.arcsin(np.clip(unit_normals @ pull, -1.0, 1.0)))
        lo, hi = float(np.min(angles)), float(np.max(angles))
        global_min, global_max = min(global_min, lo), max(global_max, hi)

        if hi >= min_deg and lo <= -min_deg:
            cls, is_uc = DraftClassification.STRADDLE, True
            straddle_ids.append(face_id)
            undercut_ids.append(face_id)
        elif lo >= min_deg:
            cls, is_uc = DraftClassification.POSITIVE_DRAFT, False
            pos_ids.append(face_id)
        elif hi <= -min_deg:
            cls, is_uc = DraftClassification.NEGATIVE_DRAFT, True
            neg_ids.append(face_id)
            undercut_ids.append(face_id)
        else:
            cls, is_uc = DraftClassification.NEUTRAL, False
            neutral_ids.append(face_id)
        reports.append(FaceDraftReport(face_id, cls, lo, hi, is_uc, area))

    return DraftAnalysisResult(
        (float(pull[0]), float(pull[1]), float(pull[2])), min_deg, tuple(reports),
        tuple(pos_ids), tuple(neg_ids), tuple(straddle_ids), tuple(neutral_ids),
        tuple(undercut_ids), global_min, global_max,
    )

def _coerce_edge(raw: Any) -> tuple[str, str, str, tuple[float, float, float], tuple[float, float, float]]:
    if isinstance(raw, MoldEdge):
        return (
            raw.edge_id, raw.face_a, raw.face_b,
            _coerce_point_mm(raw.start, f'{raw.edge_id}.start'),
            _coerce_point_mm(raw.end, f'{raw.edge_id}.end'),
        )
    if isinstance(raw, dict):
        eid = str(raw['edge_id'])
        return (
            eid, str(raw['face_a']), str(raw['face_b']),
            _coerce_point_mm(raw['start'], f'{eid}.start'),
            _coerce_point_mm(raw['end'], f'{eid}.end'),
        )
    raise TypeError(f'Expected MoldEdge or dict, got {type(raw).__name__}.')

def _quantize_pt(pt: tuple[float, float, float], tol_mm: float) -> tuple[int, int, int]:
    return (int(round(pt[0] / tol_mm)), int(round(pt[1] / tol_mm)), int(round(pt[2] / tol_mm)))

def extract_parting_line(
    faces: Sequence[MoldFace | dict[str, Any]],
    edges: Sequence[MoldEdge | dict[str, Any]],
    pull_direction: Sequence[float] = (0.0, 0.0, 1.0),
    min_draft_angle: Any = 1.0 * degree,
    *,
    tol_mm: float = 1e-3,
) -> PartingLineResult:
    """Identify parting boundary edges separating cavity (``+pull``) and core (``-pull``) faces."""
    if tol_mm <= 0.0 or not math.isfinite(tol_mm):
        raise ValueError(f'tol_mm must be positive and finite, got {tol_mm!r}')

    draft = analyze_draft(faces, pull_direction=pull_direction, min_draft_angle=min_draft_angle)
    cavity_set, core_set = set(draft.positive_face_ids), set(draft.negative_face_ids)
    parting = [
        (eid, s, e) for raw in edges
        for eid, fa, fb, s, e in [_coerce_edge(raw)]
        if (fa in cavity_set and fb in core_set) or (fb in cavity_set and fa in core_set)
    ]

    warnings: list[str] = []
    if draft.straddle_face_ids:
        warnings.append(f'Straddle faces require splitting: {", ".join(draft.straddle_face_ids)}.')
    if draft.neutral_face_ids:
        warnings.append(f'Neutral (insufficient-draft) faces detected: {", ".join(draft.neutral_face_ids)}.')
    if not parting:
        warnings.append('No parting edges found separating cavity (+pull) and core (-pull) faces.')
        return PartingLineResult(
            draft.pull_direction, draft.positive_face_ids, draft.negative_face_ids,
            (), (), False, (), tuple(warnings), 0.0, draft,
        )

    adj: dict[tuple[int, int, int], list[tuple[str, tuple[int, int, int]]]] = defaultdict(list)
    key_to_pt: dict[tuple[int, int, int], tuple[float, float, float]] = {}
    total_len = 0.0
    for eid, start, end in parting:
        k0, k1 = _quantize_pt(start, tol_mm), _quantize_pt(end, tol_mm)
        key_to_pt.setdefault(k0, start)
        key_to_pt.setdefault(k1, end)
        adj[k0].append((eid, k1))
        adj[k1].append((eid, k0))
        total_len += math.dist(start, end)

    visited: set[str] = set()
    loops: list[tuple[str, ...]] = []
    for eid, start, end in parting:
        if eid in visited:
            continue
        k_start, cur = _quantize_pt(start, tol_mm), _quantize_pt(end, tol_mm)
        chain = [eid]
        visited.add(eid)
        while cur != k_start:
            step = next(((ne, nk) for ne, nk in adj[cur] if ne not in visited), None)
            if step is None:
                break
            visited.add(step[0])
            chain.append(step[0])
            cur = step[1]
        loops.append(tuple(chain))

    open_keys = sorted(k for k, nbrs in adj.items() if len(nbrs) != 2)
    open_pts = tuple(key_to_pt[k] for k in open_keys)
    is_closed = len(open_keys) == 0
    if not is_closed:
        dangling = [key_to_pt[k] for k in open_keys if len(adj[k]) == 1]
        if len(dangling) >= 2:
            gap = min(math.dist(dangling[i], dangling[j]) for i in range(len(dangling)) for j in range(i + 1, len(dangling)))
            warnings.append(f'Parting line is open ({len(dangling)} dangling endpoint(s), min gap {gap:.3f} mm).')
        else:
            warnings.append(f'Parting line is non-manifold or open ({len(open_keys)} vertex/vertices with degree != 2).')

    return PartingLineResult(
        draft.pull_direction, draft.positive_face_ids, draft.negative_face_ids,
        tuple(e[0] for e in parting), tuple(loops), is_closed, open_pts,
        tuple(warnings), total_len, draft,
    )

def compute_tooling_split(
    bounds_min: tuple[Any, Any, Any],
    bounds_max: tuple[Any, Any, Any],
    parting_z: Any,
    core_margin: Any,
    cavity_margin: Any,
    pull_direction: Sequence[float] = (0.0, 0.0, 1.0),
    *,
    lateral_margin: Any = None,
) -> ToolingSplitResult:
    """Compute core & cavity mold insert block dimensions and shut-off summary."""
    bmin, bmax = _req_len_vec3_mm(bounds_min, 'bounds_min'), _req_len_vec3_mm(bounds_max, 'bounds_max')
    for idx, axis in enumerate(('x', 'y', 'z')):
        if bmax[idx] <= bmin[idx]:
            raise ValueError(f'bounds_max.{axis} ({bmax[idx]} mm) must exceed bounds_min.{axis} ({bmin[idx]} mm).')

    pz = _req_qty(parting_z, 'mm', 'length', 'parting_z')
    c_margin = _req_qty(core_margin, 'mm', 'length', 'core_margin')
    v_margin = _req_qty(cavity_margin, 'mm', 'length', 'cavity_margin')
    if c_margin <= 0.0:
        raise ValueError(f'core_margin must be > 0 mm, got {c_margin}')
    if v_margin <= 0.0:
        raise ValueError(f'cavity_margin must be > 0 mm, got {v_margin}')
    lat = _req_qty(lateral_margin, 'mm', 'length', 'lateral_margin') if lateral_margin is not None else max(c_margin, v_margin)
    if lat < 0.0:
        raise ValueError(f'lateral_margin must be >= 0 mm, got {lat}')

    pull = _unit_vec3(pull_direction, 'pull_direction')
    pull_tuple = (float(pull[0]), float(pull[1]), float(pull[2]))
    corners = np.array(
        [[x, y, z] for x in (bmin[0], bmax[0]) for y in (bmin[1], bmax[1]) for z in (bmin[2], bmax[2])],
        dtype=np.float64,
    )
    proj = corners @ pull
    p_min, p_max = float(np.min(proj)), float(np.max(proj))
    if pz < p_min - 1e-9 or pz > p_max + 1e-9:
        raise ValueError(f'parting_z ({pz:.3f} mm) lies outside part pull-axis span [{p_min:.3f}, {p_max:.3f}] mm.')

    part_vol = (bmax[0] - bmin[0]) * (bmax[1] - bmin[1]) * (bmax[2] - bmin[2])
    if abs(abs(pull[2]) - 1.0) <= 1e-9:
        x0, x1, y0, y1 = bmin[0] - lat, bmax[0] + lat, bmin[1] - lat, bmax[1] + lat
        if pull[2] > 0.0:
            core_min, core_max = (x0, y0, bmin[2] - c_margin), (x1, y1, pz)
            cav_min, cav_max = (x0, y0, pz), (x1, y1, bmax[2] + v_margin)
        else:
            cav_min, cav_max = (x0, y0, bmin[2] - v_margin), (x1, y1, -pz)
            core_min, core_max = (x0, y0, -pz), (x1, y1, bmax[2] + c_margin)
        origin = (0.5 * (bmin[0] + bmax[0]), 0.5 * (bmin[1] + bmax[1]), pz if pull[2] > 0 else -pz)
        shutoff_area = (x1 - x0) * (y1 - y0)
    else:
        ref = np.array([1.0, 0.0, 0.0]) if abs(pull[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        u = np.cross(pull, ref)
        u /= np.linalg.norm(u)
        v = np.cross(pull, u)
        u_span = float(np.max(corners @ u) - np.min(corners @ u)) + 2.0 * lat
        v_span = float(np.max(corners @ v) - np.min(corners @ v)) + 2.0 * lat
        core_min, core_max = (-0.5 * u_span, -0.5 * v_span, p_min - c_margin), (0.5 * u_span, 0.5 * v_span, pz)
        cav_min, cav_max = (-0.5 * u_span, -0.5 * v_span, pz), (0.5 * u_span, 0.5 * v_span, p_max + v_margin)
        center = 0.5 * (np.asarray(bmin) + np.asarray(bmax))
        c_plane = center + (pz - float(center @ pull)) * pull
        origin = (float(c_plane[0]), float(c_plane[1]), float(c_plane[2]))
        shutoff_area = u_span * v_span

    core_sz = (core_max[0] - core_min[0], core_max[1] - core_min[1], core_max[2] - core_min[2])
    cav_sz = (cav_max[0] - cav_min[0], cav_max[1] - cav_min[1], cav_max[2] - cav_min[2])
    core_vol, cav_vol = core_sz[0] * core_sz[1] * core_sz[2], cav_sz[0] * cav_sz[1] * cav_sz[2]
    summary = (
        f'Parting plane at {pz:.2f} mm along pull {tuple(round(c, 3) for c in pull_tuple)}; '
        f'shut-off footprint {shutoff_area:.1f} mm^2; '
        f'core {core_sz[0]:.1f}x{core_sz[1]:.1f}x{core_sz[2]:.1f} mm, '
        f'cavity {cav_sz[0]:.1f}x{cav_sz[1]:.1f}x{cav_sz[2]:.1f} mm.'
    )
    return ToolingSplitResult(
        pull_tuple, pz,
        MoldBlockSpec('core', core_min, core_max, core_sz, core_vol),
        MoldBlockSpec('cavity', cav_min, cav_max, cav_sz, cav_vol),
        origin, shutoff_area, part_vol, core_vol + cav_vol, summary,
    )
