"""In-Context Edit-in-Place References & Product Envelopes (Sprint 9 Track 2).

Pure Python + NumPy (zero OCC imports) module providing:
- Cross-part references (``point``, ``axis``, ``plane``) projected into target
  local frames via exact SE(3) transforms ``T_target^{-1} @ T_source``,
  automatic post-``assembly.solve()`` refresh, and DAG cycle detection.
- Strict Pint ``BoxEnvelope`` & ``CylinderEnvelope`` packaging queries
  (``keep_in`` / ``keep_out``) classifying every component world AABB.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

VALID_REFERENCE_KINDS = ('point', 'axis', 'plane')
VALID_ENVELOPE_MODES = ('keep_in', 'keep_out')


def _req_len_m(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('meter').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite.')
    return out


def _req_point_m(pt: Sequence[Any], name: str) -> tuple[float, float, float]:
    if isinstance(pt, (str, bytes)) or not hasattr(pt, '__len__') or len(pt) != 3:
        raise ValueError(f'{name} must be a 3-element sequence of length Quantities.')
    return (_req_len_m(pt[0], f'{name}[0]'), _req_len_m(pt[1], f'{name}[1]'), _req_len_m(pt[2], f'{name}[2]'))


def _unit_vec(vec: Sequence[float], name: str) -> tuple[float, float, float]:
    arr = np.asarray(vec, dtype=np.float64)
    if arr.shape != (3,) or not np.isfinite(arr).all():
        raise ValueError(f'{name} must be a finite 3-element vector.')
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError(f'{name} cannot be the zero vector.')
    u = arr / norm
    return (float(u[0]), float(u[1]), float(u[2]))


def _se3_inverse(T: np.ndarray) -> np.ndarray:
    """Exact rigid-body SE(3) inverse ``[[R^T, -R^T t], [0, 1]]``."""
    M = np.asarray(T, dtype=np.float64)
    if M.shape != (4, 4) or not np.isfinite(M).all():
        raise ValueError('Transform must be a finite 4x4 matrix.')
    R, t = M[:3, :3], M[:3, 3]
    inv = np.eye(4, dtype=np.float64)
    inv[:3, :3] = R.T
    inv[:3, 3] = -(R.T @ t)
    return inv


def _assembly_instances(assembly: Any) -> list[Any]:
    insts = getattr(assembly, '_instances', None)
    if insts is None:
        insts = getattr(assembly, 'instances', ())
    return list(insts or ())


def _instance_world_aabb(inst: Any) -> tuple[np.ndarray, np.ndarray]:
    """Compute world-frame AABB ``(lo, hi)`` in SI metres for *inst*."""
    T = np.asarray(inst.transform, dtype=np.float64)
    lo_local: Any = None
    hi_local: Any = None
    local_bbox = getattr(inst, 'local_bbox_si', None)
    if local_bbox is not None:
        lo_local, hi_local = local_bbox() if callable(local_bbox) else local_bbox
    else:
        part = getattr(inst, 'part', None)
        bbox_fn = getattr(part, 'bbox_si', None) if part is not None else None
        if callable(bbox_fn):
            lo_local, hi_local = bbox_fn()
    if lo_local is None or hi_local is None:
        p = T[:3, 3].copy()
        return p, p
    lo = np.asarray(lo_local, dtype=np.float64)
    hi = np.asarray(hi_local, dtype=np.float64)
    if lo.shape != (3,) or hi.shape != (3,) or not (np.isfinite(lo).all() and np.isfinite(hi).all()):
        p = T[:3, 3].copy()
        return p, p
    corners = np.array(
        [[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
        dtype=np.float64,
    )
    world_pts = (T @ corners.T).T[:, :3]
    return world_pts.min(axis=0), world_pts.max(axis=0)


# ---------------------------------------------------------------------------
# 1. In-Context Cross-Part References
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InContextReference:
    """Cross-part geometric reference from ``source_instance`` into ``target_instance``."""

    name: str
    source_instance: str
    target_instance: str
    kind: str
    source_point_m: tuple[float, float, float]
    source_direction: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise ValueError('InContextReference.name must be a non-empty string.')
        if self.kind not in VALID_REFERENCE_KINDS:
            raise ValueError(f'InContextReference.kind must be one of {VALID_REFERENCE_KINDS}, got {self.kind!r}.')
        if self.source_instance == self.target_instance:
            raise ValueError(f'Circular in-context reference: instance {self.source_instance!r} cannot reference itself.')
        if self.kind in ('axis', 'plane') and self.source_direction is None:
            raise ValueError(f'InContextReference of kind {self.kind!r} requires source_direction.')

    @classmethod
    def point(cls, name: str, source_instance: str, target_instance: str, point: Sequence[Any]) -> InContextReference:
        return cls(name, source_instance, target_instance, 'point', _req_point_m(point, 'point'), None)

    @classmethod
    def axis(
        cls, name: str, source_instance: str, target_instance: str, origin: Sequence[Any], direction: Sequence[float]
    ) -> InContextReference:
        return cls(name, source_instance, target_instance, 'axis', _req_point_m(origin, 'origin'), _unit_vec(direction, 'direction'))

    @classmethod
    def plane(
        cls, name: str, source_instance: str, target_instance: str, origin: Sequence[Any], normal: Sequence[float]
    ) -> InContextReference:
        return cls(name, source_instance, target_instance, 'plane', _req_point_m(origin, 'origin'), _unit_vec(normal, 'normal'))


@dataclass(frozen=True)
class ResolvedInContextGeometry:
    """Resolved cross-part reference expressed in ``target_instance`` local frame."""

    reference_name: str
    source_instance: str
    target_instance: str
    kind: str
    point_target_m: tuple[float, float, float]
    direction_target: tuple[float, float, float] | None
    point_world_m: tuple[float, float, float]
    direction_world: tuple[float, float, float] | None
    relative_transform: tuple[tuple[float, ...], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'reference_name': self.reference_name,
            'source_instance': self.source_instance,
            'target_instance': self.target_instance,
            'kind': self.kind,
            'point_target_m': [round(v, 9) for v in self.point_target_m],
            'direction_target': [round(v, 9) for v in self.direction_target] if self.direction_target is not None else None,
            'point_world_m': [round(v, 9) for v in self.point_world_m],
            'direction_world': [round(v, 9) for v in self.direction_world] if self.direction_world is not None else None,
        }


class InContextGraph:
    """DAG of cross-part in-context references with automatic post-solve updates."""

    def __init__(self, assembly: Any | None = None) -> None:
        self._references: dict[str, InContextReference] = {}
        self._resolved: dict[str, ResolvedInContextGeometry] = {}
        self._assembly: Any | None = None
        self._update_count: int = 0
        if assembly is not None:
            self.attach(assembly)

    def attach(self, assembly: Any) -> InContextGraph:
        """Register this graph on *assembly* so ``assembly.solve()`` updates it."""
        self._assembly = assembly
        graphs = getattr(assembly, '_in_context_graphs', None)
        if graphs is None:
            graphs = []
            setattr(assembly, '_in_context_graphs', graphs)
        if self not in graphs:
            graphs.append(self)
        return self

    @property
    def references(self) -> dict[str, InContextReference]:
        return dict(self._references)

    @property
    def resolved(self) -> dict[str, ResolvedInContextGeometry]:
        return dict(self._resolved)

    @property
    def update_count(self) -> int:
        return self._update_count

    def _compute_topo_order(self, refs: dict[str, InContextReference]) -> list[str]:
        nodes: set[str] = set()
        adj: dict[str, set[str]] = {}
        indeg: dict[str, int] = {}
        for ref in refs.values():
            s, t = ref.source_instance, ref.target_instance
            if s == t:
                raise ValueError(f'Circular in-context reference cycle detected: {s} -> {s}')
            nodes.update((s, t))
            adj.setdefault(s, set())
            adj.setdefault(t, set())
            indeg.setdefault(s, 0)
            indeg.setdefault(t, 0)
            if t not in adj[s]:
                adj[s].add(t)
                indeg[t] += 1

        q = deque(sorted(n for n in nodes if indeg[n] == 0))
        order: list[str] = []
        while q:
            u = q.popleft()
            order.append(u)
            for v in sorted(adj[u]):
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)

        if len(order) != len(nodes):
            cycle_nodes = sorted(n for n in nodes if indeg[n] > 0)
            raise ValueError('Circular in-context reference cycle detected involving instances: ' + ', '.join(cycle_nodes))
        return order

    def add_reference(self, ref: InContextReference) -> InContextReference:
        """Add *ref* after verifying no duplicate name and no dependency cycle."""
        if ref.name in self._references:
            raise ValueError(f'In-context reference {ref.name!r} already exists.')
        candidate = dict(self._references)
        candidate[ref.name] = ref
        self._compute_topo_order(candidate)
        self._references[ref.name] = ref
        return ref

    def remove_reference(self, name: str) -> None:
        self._references.pop(name, None)
        self._resolved.pop(name, None)

    def topological_order(self) -> list[str]:
        """Return instance names in dependency order (sources before targets)."""
        return self._compute_topo_order(self._references)

    def update(self, assembly: Any | None = None) -> dict[str, ResolvedInContextGeometry]:
        """Resolve all references using current ``T_target^{-1} @ T_source`` poses."""
        asm = assembly if assembly is not None else self._assembly
        if asm is None:
            raise ValueError('InContextGraph.update requires an attached or passed Assembly.')
        order = self.topological_order()
        rank = {inst_name: idx for idx, inst_name in enumerate(order)}
        by_name = {inst.name: inst for inst in _assembly_instances(asm)}

        ordered_refs = sorted(
            self._references.values(),
            key=lambda r: (rank.get(r.source_instance, 0), rank.get(r.target_instance, 0), r.name),
        )
        resolved: dict[str, ResolvedInContextGeometry] = {}
        for ref in ordered_refs:
            if ref.source_instance not in by_name:
                raise KeyError(f'Source instance {ref.source_instance!r} not found in assembly.')
            if ref.target_instance not in by_name:
                raise KeyError(f'Target instance {ref.target_instance!r} not found in assembly.')
            T_src = np.asarray(by_name[ref.source_instance].transform, dtype=np.float64)
            T_tgt = np.asarray(by_name[ref.target_instance].transform, dtype=np.float64)
            T_rel = _se3_inverse(T_tgt) @ T_src

            p_src = np.array((*ref.source_point_m, 1.0), dtype=np.float64)
            p_tgt = (T_rel @ p_src)[:3]
            p_w = (T_src @ p_src)[:3]

            dir_tgt_t: tuple[float, float, float] | None = None
            dir_w_t: tuple[float, float, float] | None = None
            if ref.source_direction is not None:
                d_src = np.asarray(ref.source_direction, dtype=np.float64)
                d_tgt = T_rel[:3, :3] @ d_src
                d_tgt /= float(np.linalg.norm(d_tgt))
                d_w = T_src[:3, :3] @ d_src
                d_w /= float(np.linalg.norm(d_w))
                dir_tgt_t = (float(d_tgt[0]), float(d_tgt[1]), float(d_tgt[2]))
                dir_w_t = (float(d_w[0]), float(d_w[1]), float(d_w[2]))

            resolved[ref.name] = ResolvedInContextGeometry(
                reference_name=ref.name,
                source_instance=ref.source_instance,
                target_instance=ref.target_instance,
                kind=ref.kind,
                point_target_m=(float(p_tgt[0]), float(p_tgt[1]), float(p_tgt[2])),
                direction_target=dir_tgt_t,
                point_world_m=(float(p_w[0]), float(p_w[1]), float(p_w[2])),
                direction_world=dir_w_t,
                relative_transform=tuple(tuple(float(v) for v in row) for row in T_rel),
            )

        self._resolved = resolved
        self._update_count += 1
        return dict(self._resolved)

    resolve_all = update

    def get_resolved(self, name: str) -> ResolvedInContextGeometry:
        return self._resolved[name]

    def to_dict(self) -> dict[str, Any]:
        return {
            'topological_order': self.topological_order(),
            'update_count': self._update_count,
            'resolved': {k: v.to_dict() for k, v in self._resolved.items()},
        }


def update_in_context_graphs(assembly: Any) -> None:
    """Refresh every :class:`InContextGraph` attached to *assembly*."""
    for graph in list(getattr(assembly, '_in_context_graphs', ()) or ()):
        graph.update(assembly)


# ---------------------------------------------------------------------------
# 2. Product Envelopes (Box & Cylinder, keep_in / keep_out)
# ---------------------------------------------------------------------------


def _segment_to_aabb_distance(p0: np.ndarray, u: np.ndarray, length: float, lo: np.ndarray, hi: np.ndarray) -> float:
    """Exact minimum Euclidean distance between segment ``p0 + s*u (s in [0, length])`` and AABB."""
    cuts = {0.0, float(length)}
    for k in range(3):
        if abs(u[k]) > 1e-12:
            for bound in (lo[k], hi[k]):
                s = (bound - p0[k]) / u[k]
                if 0.0 < s < length:
                    cuts.add(float(s))
    pts = sorted(cuts)
    best_sq = math.inf

    def _dist_sq(s: float) -> float:
        p = p0 + s * u
        diff = p - np.clip(p, lo, hi)
        return float(np.dot(diff, diff))

    for i, a in enumerate(pts):
        best_sq = min(best_sq, _dist_sq(a))
        if i + 1 < len(pts):
            b = pts[i + 1]
            pm = p0 + 0.5 * (a + b) * u
            num = den = 0.0
            for k in range(3):
                if pm[k] < lo[k]:
                    num += (p0[k] - lo[k]) * u[k]
                    den += u[k] * u[k]
                elif pm[k] > hi[k]:
                    num += (p0[k] - hi[k]) * u[k]
                    den += u[k] * u[k]
            if den > 1e-15:
                s_star = -num / den
                if a < s_star < b:
                    best_sq = min(best_sq, _dist_sq(s_star))
    return math.sqrt(max(0.0, best_sq))


@dataclass(frozen=True)
class BoxEnvelope:
    """Axis-aligned box packaging envelope (SI metres internally)."""

    name: str
    min_corner_m: tuple[float, float, float]
    max_corner_m: tuple[float, float, float]

    def __post_init__(self) -> None:
        if any(lo >= hi for lo, hi in zip(self.min_corner_m, self.max_corner_m)):
            raise ValueError('BoxEnvelope requires min_corner < max_corner on all 3 axes.')

    @classmethod
    def from_quantities(cls, name: str, min_corner: Sequence[Any], max_corner: Sequence[Any]) -> BoxEnvelope:
        return cls(name, _req_point_m(min_corner, 'min_corner'), _req_point_m(max_corner, 'max_corner'))

    @classmethod
    def from_center_size(cls, name: str, center: Sequence[Any], size: Sequence[Any]) -> BoxEnvelope:
        c, s = _req_point_m(center, 'center'), _req_point_m(size, 'size')
        if any(v <= 0.0 for v in s):
            raise ValueError('BoxEnvelope size dimensions must be strictly positive.')
        lo = (c[0] - 0.5 * s[0], c[1] - 0.5 * s[1], c[2] - 0.5 * s[2])
        hi = (c[0] + 0.5 * s[0], c[1] + 0.5 * s[1], c[2] + 0.5 * s[2])
        return cls(name, lo, hi)

    def classify_aabb(self, lo: np.ndarray, hi: np.ndarray, *, tol: float = 1e-9) -> str:
        elo, ehi = np.asarray(self.min_corner_m, dtype=np.float64), np.asarray(self.max_corner_m, dtype=np.float64)
        if np.all(lo >= elo - tol) and np.all(hi <= ehi + tol):
            return 'inside'
        if np.any(hi < elo - tol) or np.any(lo > ehi + tol):
            return 'outside'
        return 'crossing'

    def to_dict(self) -> dict[str, Any]:
        return {'name': self.name, 'kind': 'box', 'min_corner_m': list(self.min_corner_m), 'max_corner_m': list(self.max_corner_m)}


@dataclass(frozen=True)
class CylinderEnvelope:
    """Finite right-circular cylinder packaging envelope (SI metres internally)."""

    name: str
    origin_m: tuple[float, float, float]
    axis: tuple[float, float, float]
    radius_m: float
    height_m: float

    def __post_init__(self) -> None:
        if self.radius_m <= 0.0 or self.height_m <= 0.0:
            raise ValueError('CylinderEnvelope radius and height must be > 0.')

    @classmethod
    def from_quantities(
        cls, name: str, origin: Sequence[Any], axis: Sequence[float], radius: Any, height: Any
    ) -> CylinderEnvelope:
        return cls(name, _req_point_m(origin, 'origin'), _unit_vec(axis, 'axis'), _req_len_m(radius, 'radius'), _req_len_m(height, 'height'))

    def classify_aabb(self, lo: np.ndarray, hi: np.ndarray, *, tol: float = 1e-9) -> str:
        p0, u = np.asarray(self.origin_m, dtype=np.float64), np.asarray(self.axis, dtype=np.float64)
        corners = np.array(
            [[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
            dtype=np.float64,
        )
        rel = corners - p0
        z_vals = rel @ u
        rad_dists = np.linalg.norm(rel - np.outer(z_vals, u), axis=1)
        if np.all(z_vals >= -tol) and np.all(z_vals <= self.height_m + tol) and np.all(rad_dists <= self.radius_m + tol):
            return 'inside'
        if float(z_vals.max()) < -tol or float(z_vals.min()) > self.height_m + tol:
            return 'outside'
        if _segment_to_aabb_distance(p0, u, self.height_m, lo, hi) > self.radius_m + tol:
            return 'outside'
        return 'crossing'

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name, 'kind': 'cylinder', 'origin_m': list(self.origin_m),
            'axis': list(self.axis), 'radius_m': self.radius_m, 'height_m': self.height_m,
        }


@dataclass(frozen=True)
class EnvelopeComponentStatus:
    """Classification of a single assembly instance against an envelope."""

    instance_name: str
    classification: str
    violates: bool
    aabb_min_m: tuple[float, float, float]
    aabb_max_m: tuple[float, float, float]


@dataclass(frozen=True)
class EnvelopeQueryResult:
    """Result of :func:`query_envelope` across an assembly."""

    envelope_name: str
    envelope_kind: str
    mode: str
    passed: bool
    components: tuple[EnvelopeComponentStatus, ...]
    inside: tuple[str, ...]
    outside: tuple[str, ...]
    crossing: tuple[str, ...]
    violations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'envelope_name': self.envelope_name, 'envelope_kind': self.envelope_kind,
            'mode': self.mode, 'passed': self.passed, 'inside': list(self.inside),
            'outside': list(self.outside), 'crossing': list(self.crossing),
            'violations': list(self.violations),
        }


def query_envelope(
    assembly: Any,
    envelope: BoxEnvelope | CylinderEnvelope,
    *,
    mode: str = 'keep_in',
    tol: float = 1e-9,
    include_suppressed: bool = False,
) -> EnvelopeQueryResult:
    """Classify every assembly component AABB against *envelope* for ``keep_in`` / ``keep_out``."""
    mode_l = str(mode).lower()
    if mode_l not in VALID_ENVELOPE_MODES:
        raise ValueError(f'mode must be one of {VALID_ENVELOPE_MODES}, got {mode!r}.')
    if not isinstance(envelope, (BoxEnvelope, CylinderEnvelope)):
        raise TypeError(f'envelope must be BoxEnvelope or CylinderEnvelope, got {type(envelope).__name__}.')
    kind = 'box' if isinstance(envelope, BoxEnvelope) else 'cylinder'

    statuses: list[EnvelopeComponentStatus] = []
    inside: list[str] = []
    outside: list[str] = []
    crossing: list[str] = []
    violations: list[str] = []

    for inst in _assembly_instances(assembly):
        if not include_suppressed and getattr(inst, 'suppressed', False):
            continue
        lo, hi = _instance_world_aabb(inst)
        cls = envelope.classify_aabb(lo, hi, tol=tol)
        (inside if cls == 'inside' else outside if cls == 'outside' else crossing).append(inst.name)
        violates = (cls != 'inside') if mode_l == 'keep_in' else (cls != 'outside')
        if violates:
            violations.append(inst.name)
        statuses.append(
            EnvelopeComponentStatus(
                inst.name, cls, violates,
                (float(lo[0]), float(lo[1]), float(lo[2])),
                (float(hi[0]), float(hi[1]), float(hi[2])),
            )
        )

    return EnvelopeQueryResult(
        envelope.name, kind, mode_l, len(violations) == 0,
        tuple(statuses), tuple(inside), tuple(outside), tuple(crossing), tuple(violations),
    )
