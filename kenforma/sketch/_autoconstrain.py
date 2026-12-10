"""Existing-sketch auto-constrain.

``infer_relations`` is the public entry (re-exported from
``kenforma.sketch``). The engine (``_infer_relations``,
``_apply_relations``) stays private.

Priority: coincident > HV > tangent > concentric > parallel/perpendicular
> equal. Skip relations already present, structurally redundant, or
whose trial-apply leaves Jacobian rank / DOF unchanged. Apply through
the public Sketch factories. No UI import.

Equal is not proposed between two axis-aligned lines (unrelated H/V
segments stay free). Zero-length lines and zero-radius rounds are
skipped. ``HV_SNAP_ANGLE_DEG`` is the numeric copy of the UI snap
ceiling; inference still defaults to 1°.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

import pint

from kenforma.sketch._entities_curve import SketchCircle, SketchConstruction
from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint
from kenforma.units import meter

# Numeric copy of kenforma.ui.sketch_snap.HV_SNAP_ANGLE_DEG (do not import UI).
HV_SNAP_ANGLE_DEG = 3.0

_LIN_TOL_M = 1e-6  # 1 µm; public infer_relations default when tol is omitted
_REL_LIN = 1e-6  # dimensionless; scaled = max(lin_tol, rel × bbox diag)
_NON_LENGTH_TOL = (
    'infer_relations(tol=...) requires a length Quantity (e.g. 0.1 * mm).'
)
_NONPOSITIVE_TOL = 'infer_relations(tol=...) must be a positive length.'
_ANG_TOL_DEG = 1.0
_ZERO_LEN_M = 1e-15
_ANG_BOUND_EPS = 1e-9
_TWO_PI = 2.0 * math.pi

_KIND_RANK = {
    'coincident': 0,
    'horizontal': 1,
    'vertical': 2,
    'tangent': 3,
    'concentric': 4,
    'parallel': 5,
    'perpendicular': 6,
    'equal': 7,
}

_PAIR_KINDS = frozenset({
    'parallel', 'perpendicular', 'equal', 'tangent', 'concentric',
})

_WORLD_H = ('axis', 'H')
_WORLD_V = ('axis', 'V')


@dataclass(frozen=True)
class _Suggestion:
    """One inferred relation. ``entities`` are live sketch objects."""

    kind: str
    entities: tuple
    residual: float


class _UnionFind:
    def __init__(self):
        self._parent: dict = {}

    def _key(self, item):
        return item if isinstance(item, tuple) else ('ent', id(item))

    def find(self, item):
        key = self._key(item)
        parent = self._parent.setdefault(key, key)
        if parent != key:
            parent = self.find(parent)
            self._parent[key] = parent
        return parent

    def union(self, a, b) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[rb] = ra

    def same(self, a, b) -> bool:
        return self.find(a) == self.find(b)


class _DirClasses:
    """Direction classes with a perpendicular partner (parity)."""

    def __init__(self):
        self._uf = _UnionFind()
        self._ortho: dict = {}
        self._link_ortho(_WORLD_H, _WORLD_V)

    def _root(self, item):
        return self._uf.find(item)

    def _ortho_of(self, root):
        other = self._ortho.get(root)
        return None if other is None else self._uf.find(other)

    def _link_ortho(self, a, b) -> None:
        ra, rb = self._root(a), self._root(b)
        if ra != rb:
            self._ortho[ra] = rb
            self._ortho[rb] = ra

    def same(self, a, b) -> bool:
        return self._uf.same(a, b)

    def perp(self, a, b) -> bool:
        return self._ortho_of(self._root(a)) == self._root(b)

    def axis_of(self, line):
        if self.same(line, _WORLD_H):
            return 'H'
        if self.same(line, _WORLD_V):
            return 'V'
        return None

    def mark_parallel(self, a, b) -> None:
        ra, rb = self._root(a), self._root(b)
        if ra == rb:
            return
        oa, ob = self._ortho_of(ra), self._ortho_of(rb)
        self._uf.union(a, b)
        if oa is not None and ob is not None:
            self._uf.union(oa, ob)
        kept = oa or ob
        if kept is not None:
            ko = self._uf.find(kept)
            nr = self._root(a)
            self._ortho[nr] = ko
            self._ortho[ko] = nr

    def mark_perp(self, a, b) -> None:
        oa, ob = self._ortho_of(self._root(a)), self._ortho_of(self._root(b))
        if oa is not None:
            self.mark_parallel(b, oa)
        if ob is not None:
            self.mark_parallel(a, ob)
        self._link_ortho(a, b)

    def mark_h(self, line) -> None:
        self.mark_parallel(line, _WORLD_H)

    def mark_v(self, line) -> None:
        self.mark_parallel(line, _WORLD_V)


def _unwrap(entity):
    while isinstance(entity, SketchConstruction):
        nxt = entity.underlying
        if nxt is entity:
            break
        entity = nxt
    return entity


def _ordered_entities(sketch) -> list:
    """Registration order, then unregistered arc ends. Stable, not id()."""
    seen: set[int] = set()
    out = []
    for ent in sketch._entities:
        raw = _unwrap(ent)
        if id(raw) in seen:
            continue
        seen.add(id(raw))
        out.append(raw)
    for arc in sketch._arcs.values():
        for end in (arc.start, arc.end):
            if isinstance(end, SketchPoint) and id(end) not in seen:
                seen.add(id(end))
                out.append(end)
    return out


def _index_of(sketch) -> dict[int, int]:
    return {id(ent): i for i, ent in enumerate(_ordered_entities(sketch))}


def _entity_sort_key(entity, index_of: dict[int, int]) -> tuple:
    return (index_of.get(id(entity), 10**9), getattr(entity, 'name', '') or '')


def _ordered_pair(a, b, index_of: dict[int, int]) -> tuple:
    if _entity_sort_key(a, index_of) <= _entity_sort_key(b, index_of):
        return (a, b)
    return (b, a)


def _copy_sketch(sketch):
    """Deep, isolated trial. ``Sketch.__deepcopy__`` drops the solver token."""
    return copy.deepcopy(sketch)


def _bind_map(live, trial) -> dict[int, object]:
    return {
        id(a): b
        for a, b in zip(_ordered_entities(live), _ordered_entities(trial))
    }


def _ang_bound(ang_tol_deg: float) -> float:
    try:
        tol = abs(float(ang_tol_deg))
    except (TypeError, ValueError):
        tol = _ANG_TOL_DEG
    if tol <= 0.0:
        return 0.0
    return tol + _ANG_BOUND_EPS


def _bbox_diag(sketch) -> float:
    xs: list[float] = []
    ys: list[float] = []
    origin = getattr(sketch, '_origin', None)
    for ent in _ordered_entities(sketch):
        if isinstance(ent, SketchPoint):
            if ent is origin:
                continue
            xs.append(float(ent.x))
            ys.append(float(ent.y))
        elif isinstance(ent, SketchLine):
            xs.extend((float(ent.start.x), float(ent.end.x)))
            ys.extend((float(ent.start.y), float(ent.end.y)))
        elif isinstance(ent, (SketchCircle, SketchArc)):
            r = abs(float(ent.radius))
            xs.extend((float(ent.center.x) - r, float(ent.center.x) + r))
            ys.extend((float(ent.center.y) - r, float(ent.center.y) + r))
    if not xs:
        return 0.0
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _scaled_lin_tol(sketch, lin_tol: float) -> float:
    """``max(lin_tol, rel × bbox_diagonal)`` so km and µm sketches both match."""
    try:
        lin_tol = abs(float(lin_tol))
    except (TypeError, ValueError):
        lin_tol = _LIN_TOL_M
    return max(lin_tol, _REL_LIN * _bbox_diag(sketch))


def _line_hv_angles(line: SketchLine):
    dx = float(line.end.x) - float(line.start.x)
    dy = float(line.end.y) - float(line.start.y)
    if math.hypot(dx, dy) <= _ZERO_LEN_M:
        return None
    angle = abs(math.degrees(math.atan2(dy, dx)))
    if angle > 90.0:
        angle = 180.0 - angle
    return angle, 90.0 - angle


def _direction_delta_deg(a: SketchLine, b: SketchLine):
    if _line_hv_angles(a) is None or _line_hv_angles(b) is None:
        return None
    ax = math.atan2(float(a.end.y) - float(a.start.y),
                    float(a.end.x) - float(a.start.x))
    bx = math.atan2(float(b.end.y) - float(b.start.y),
                    float(b.end.x) - float(b.start.x))
    delta = abs(math.degrees(ax) - math.degrees(bx)) % 180.0
    if delta > 90.0:
        delta = 180.0 - delta
    return delta


def _user_points(sketch) -> list[SketchPoint]:
    origin = getattr(sketch, '_origin', None)
    points = [
        ent for ent in _ordered_entities(sketch)
        if isinstance(ent, SketchPoint) and ent is not origin
    ]
    return points


def _lines_of(sketch) -> list[SketchLine]:
    return [
        ent for ent in _ordered_entities(sketch)
        if isinstance(ent, SketchLine)
    ]


def _rounds_of(sketch) -> list:
    return [
        ent for ent in _ordered_entities(sketch)
        if isinstance(ent, (SketchCircle, SketchArc))
        and abs(float(ent.radius)) > _ZERO_LEN_M
    ]


def _nearby_point_pairs(points: Sequence[SketchPoint], lin_tol: float,
                        index_of: dict[int, int]):
    if lin_tol <= 0.0 or len(points) < 2:
        return []
    cell = lin_tol
    buckets: dict[tuple[int, int], list] = {}
    for point in points:
        key = (math.floor(point.x / cell), math.floor(point.y / cell))
        buckets.setdefault(key, []).append(point)
    pairs = []
    seen: set[tuple[int, int]] = set()
    for point in points:
        ix, iy = math.floor(point.x / cell), math.floor(point.y / cell)
        ia = index_of.get(id(point), 0)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in buckets.get((ix + dx, iy + dy), ()):
                    ib = index_of.get(id(other), 0)
                    if ia >= ib:
                        continue
                    dist = math.hypot(point.x - other.x, point.y - other.y)
                    if dist > lin_tol:
                        continue
                    key = (ia, ib)
                    if key in seen:
                        continue
                    seen.add(key)
                    pairs.append((point, other, dist))
    pairs.sort(key=lambda item: (
        _entity_sort_key(item[0], index_of),
        _entity_sort_key(item[1], index_of)))
    return pairs


def _operands(expr) -> tuple:
    found = []
    for raw in (getattr(expr, 'lhs', None), getattr(expr, 'rhs', None)):
        if raw is not None:
            found.append(_unwrap(raw))
    return tuple(found)


def _relation_key(kind: str, entities: Sequence, index_of: dict[int, int]) -> tuple:
    ids = tuple(sorted(index_of.get(id(_unwrap(item)), -1) for item in entities))
    return (kind, ids)


def _already_present(sketch, kind: str, entities: Sequence,
                     index_of: dict[int, int]) -> bool:
    want = _relation_key(kind, entities, index_of)
    for expr in sketch.constraints:
        if expr.kind != kind or expr.is_reference:
            continue
        if _relation_key(kind, _operands(expr), index_of) == want:
            return True
    return False


def _seed_clusters(sketch):
    points, equals = _UnionFind(), _UnionFind()
    directions = _DirClasses()
    for expr in sketch.constraints:
        if expr.is_reference:
            continue
        ents = _operands(expr)
        kind = expr.kind
        if kind == 'coincident' and len(ents) == 2:
            points.union(ents[0], ents[1])
        elif kind == 'horizontal' and ents:
            directions.mark_h(ents[0])
        elif kind == 'vertical' and ents:
            directions.mark_v(ents[0])
        elif kind == 'parallel' and len(ents) == 2:
            directions.mark_parallel(ents[0], ents[1])
        elif kind == 'perpendicular' and len(ents) == 2:
            directions.mark_perp(ents[0], ents[1])
        elif kind == 'equal' and len(ents) == 2:
            equals.union(ents[0], ents[1])
        elif kind == 'concentric' and len(ents) == 2:
            c0 = getattr(ents[0], 'center', None)
            c1 = getattr(ents[1], 'center', None)
            if c0 is not None and c1 is not None:
                points.union(c0, c1)
    return points, directions, equals


def _record_accepted(kind: str, entities, points, directions, equals) -> None:
    if kind == 'coincident':
        points.union(entities[0], entities[1])
    elif kind == 'horizontal':
        directions.mark_h(entities[0])
    elif kind == 'vertical':
        directions.mark_v(entities[0])
    elif kind == 'parallel':
        directions.mark_parallel(entities[0], entities[1])
    elif kind == 'perpendicular':
        directions.mark_perp(entities[0], entities[1])
    elif kind == 'equal':
        equals.union(entities[0], entities[1])
    elif kind == 'concentric':
        c0 = getattr(entities[0], 'center', None)
        c1 = getattr(entities[1], 'center', None)
        if c0 is not None and c1 is not None:
            points.union(c0, c1)


def _four_bar_implies_equal(a, b, lines, points, directions) -> bool:
    if not directions.same(a, b):
        return False
    corners = {
        points.find(a.start), points.find(a.end),
        points.find(b.start), points.find(b.end),
    }
    if len(corners) != 4:
        return False
    spanning = 0
    for line in lines:
        ends = {points.find(line.start), points.find(line.end)}
        if len(ends) == 2 and ends <= corners:
            spanning += 1
    return spanning >= 4


def _structurally_redundant(kind, entities, points, directions, equals,
                            lines) -> bool:
    if kind == 'coincident':
        return points.same(entities[0], entities[1])
    if kind in ('horizontal', 'vertical'):
        return directions.axis_of(entities[0]) is not None
    if kind == 'parallel':
        return directions.same(entities[0], entities[1])
    if kind == 'perpendicular':
        a, b = entities
        return directions.perp(a, b) or directions.same(a, b)
    if kind == 'concentric':
        c0 = getattr(entities[0], 'center', None)
        c1 = getattr(entities[1], 'center', None)
        if c0 is None or c1 is None:
            return False
        return c0 is c1 or points.same(c0, c1)
    if kind == 'equal':
        if equals.same(entities[0], entities[1]):
            return True
        if all(isinstance(_unwrap(item), SketchLine) for item in entities):
            return _four_bar_implies_equal(
                entities[0], entities[1], lines, points, directions)
        return False
    return False


def _angle_on_arc(px, py, cx, cy, start: float, sweep: float) -> bool:
    ang = math.atan2(py - cy, px - cx)
    lo, hi = start, start + sweep
    if hi < lo:
        lo, hi = hi, lo
    while ang < lo:
        ang += _TWO_PI
    while ang > hi + 1e-9 and ang - _TWO_PI >= lo - 1e-9:
        ang -= _TWO_PI
    return lo - 1e-9 <= ang <= hi + 1e-9


def _on_arc_span(point, arc: SketchArc, lin_tol: float) -> bool:
    cx, cy = float(arc.center.x), float(arc.center.y)
    px, py = float(point.x), float(point.y)
    if abs(math.hypot(px - cx, py - cy) - abs(float(arc.radius))) > lin_tol:
        return False
    return _angle_on_arc(px, py, cx, cy, float(arc.start_angle),
                         float(arc.sweep_angle))


def _on_circle(point, circle, lin_tol: float) -> bool:
    dist = math.hypot(float(point.x) - float(circle.center.x),
                      float(point.y) - float(circle.center.y))
    return abs(dist - abs(float(circle.radius))) <= lin_tol


def _tangent_residual(line: SketchLine, curve, lin_tol: float, bound: float):
    """Angle residual in degrees. Contact must sit on the segment and span."""
    if float(line.length) <= _ZERO_LEN_M:
        return False, 0.0
    if abs(float(curve.radius)) <= _ZERO_LEN_M:
        return False, 0.0
    contacts = []
    for point in (line.start, line.end):
        if isinstance(curve, SketchArc):
            if _on_arc_span(point, curve, lin_tol):
                contacts.append(point)
        elif _on_circle(point, curve, lin_tol):
            contacts.append(point)
    if not contacts:
        return False, 0.0
    dx = float(line.end.x) - float(line.start.x)
    dy = float(line.end.y) - float(line.start.y)
    length = math.hypot(dx, dy)
    best = 90.0
    for point in contacts:
        rx = float(point.x) - float(curve.center.x)
        ry = float(point.y) - float(curve.center.y)
        radial = math.hypot(rx, ry)
        if radial <= _ZERO_LEN_M:
            continue
        sin_theta = min(1.0, abs(dx * rx + dy * ry) / (length * radial))
        best = min(best, math.degrees(math.asin(sin_theta)))
    if best <= bound:
        return True, best
    return False, 0.0


def _circle_circle_tangent(a, b, lin_tol: float):
    if abs(float(a.radius)) <= _ZERO_LEN_M or abs(float(b.radius)) <= _ZERO_LEN_M:
        return False, 0.0
    d = math.hypot(float(a.center.x) - float(b.center.x),
                   float(a.center.y) - float(b.center.y))
    if d <= lin_tol:
        return False, 0.0
    r1, r2 = abs(float(a.radius)), abs(float(b.radius))
    residual = min(abs(d - (r1 + r2)), abs(d - abs(r1 - r2)))
    return residual <= lin_tol, residual


def _expr_from_suggestion(sketch, suggestion: _Suggestion):
    factory = getattr(sketch, suggestion.kind)
    entities = suggestion.entities
    if len(entities) == 1:
        return factory(entities[0])
    return factory(entities[0], entities[1])


def _rank_overconstrained(sketch) -> bool:
    """True when the residual Jacobian has a redundant or conflicting row."""
    from kenforma.solver import diagnose_sketch
    from kenforma.solver.config import ConstraintSystemStatus

    return diagnose_sketch(sketch) is ConstraintSystemStatus.OVERCONSTRAINED


def _accept_trial(trial, expr, kind: str) -> bool:
    """Apply ``expr`` on the isolated trial.

    Every candidate is gated on a DOF delta (estimator). Pair kinds
    also need a Jacobian-rank check: a redundant parallel / perpendicular
    / equal still drops the count-based DOF, so ``diagnose_sketch``
    OVERCONSTRAINED (``rank < n_residuals``) is the skip. Never only
    at DOF 0 — a still-underconstrained sketch can already be rank-deficient.
    """
    before_dof = trial.degrees_of_freedom()
    if before_dof <= 0:
        return False
    trial.constrain(expr)
    if trial.degrees_of_freedom() >= before_dof:
        trial._constraints.pop()
        return False
    if kind in _PAIR_KINDS and _rank_overconstrained(trial):
        trial._constraints.pop()
        return False
    return True


def _is_axis_line(line: SketchLine, bound: float) -> bool:
    hv = _line_hv_angles(line)
    return False if hv is None else (hv[0] <= bound or hv[1] <= bound)


def _collect_candidates(sketch, lin_tol: float, bound: float,
                        index_of: dict[int, int]) -> list[_Suggestion]:
    points = _user_points(sketch)
    lines = [ln for ln in _lines_of(sketch) if float(ln.length) > _ZERO_LEN_M]
    rounds = _rounds_of(sketch)
    centers = {id(entity.center) for entity in rounds if entity.center is not None}
    found: list[_Suggestion] = []

    for a, b, dist in _nearby_point_pairs(points, lin_tol, index_of):
        if id(a) in centers and id(b) in centers:
            continue
        found.append(_Suggestion(
            'coincident', _ordered_pair(a, b, index_of), float(dist)))

    for line in lines:
        hv = _line_hv_angles(line)
        if hv is None:
            continue
        from_h, from_v = hv
        if from_h <= bound and from_h <= from_v:
            found.append(_Suggestion('horizontal', (line,), float(from_h)))
        elif from_v <= bound:
            found.append(_Suggestion('vertical', (line,), float(from_v)))

    for line in lines:
        for curve in rounds:
            ok, residual = _tangent_residual(line, curve, lin_tol, bound)
            if ok:
                found.append(_Suggestion(
                    'tangent', _ordered_pair(line, curve, index_of),
                    float(residual)))
    for i, left in enumerate(rounds):
        for right in rounds[i + 1:]:
            ok, residual = _circle_circle_tangent(left, right, lin_tol)
            if ok:
                found.append(_Suggestion(
                    'tangent', _ordered_pair(left, right, index_of),
                    float(residual)))

    for i, left in enumerate(rounds):
        for right in rounds[i + 1:]:
            dist = math.hypot(
                float(left.center.x) - float(right.center.x),
                float(left.center.y) - float(right.center.y),
            )
            if dist <= lin_tol:
                found.append(_Suggestion(
                    'concentric', _ordered_pair(left, right, index_of),
                    float(dist)))

    free_lines = [line for line in lines if not _is_axis_line(line, bound)]
    for i, left in enumerate(free_lines):
        for right in free_lines[i + 1:]:
            delta = _direction_delta_deg(left, right)
            if delta is None:
                continue
            if delta <= bound and delta <= (90.0 - delta):
                found.append(_Suggestion(
                    'parallel', _ordered_pair(left, right, index_of),
                    float(delta)))
            elif (90.0 - delta) <= bound:
                found.append(_Suggestion(
                    'perpendicular', _ordered_pair(left, right, index_of),
                    float(90.0 - delta)))

    def _size(entity) -> Optional[float]:
        raw = _unwrap(entity)
        if isinstance(raw, SketchLine):
            length = float(raw.length)
            return None if length <= _ZERO_LEN_M else length
        if isinstance(raw, (SketchCircle, SketchArc)):
            radius = abs(float(raw.radius))
            return None if radius <= _ZERO_LEN_M else radius
        return None

    sized = [(entity, _size(entity)) for entity in (*lines, *rounds)]
    sized = [(entity, size) for entity, size in sized if size is not None]
    for i, (left, size_l) in enumerate(sized):
        for right, size_r in sized[i + 1:]:
            left_line = isinstance(_unwrap(left), SketchLine)
            if left_line != isinstance(_unwrap(right), SketchLine):
                continue
            if left_line and _is_axis_line(left, bound) and _is_axis_line(
                    right, bound):
                continue
            residual = abs(size_l - size_r)
            if residual <= lin_tol:
                found.append(_Suggestion(
                    'equal', _ordered_pair(left, right, index_of),
                    float(residual)))

    found.sort(key=lambda item: (
        _KIND_RANK.get(item.kind, 99),
        tuple(_entity_sort_key(ent, index_of) for ent in item.entities),
        item.residual,
    ))
    return found


def _map_entities(entities, bind: dict[int, object]) -> tuple:
    return tuple(bind.get(id(_unwrap(ent)), ent) for ent in entities)


def _tol_m(tol) -> float:
    """SI metres of a public ``tol``. Exact-string refusals, no silent wrap."""
    if not isinstance(tol, pint.Quantity):
        raise TypeError(_NON_LENGTH_TOL)
    try:
        value = float(tol.to(meter).magnitude)
    except (pint.DimensionalityError, TypeError, ValueError):
        raise TypeError(_NON_LENGTH_TOL) from None
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(_NONPOSITIVE_TOL)
    return value


def infer_relations(sketch, tol=None):
    """Propose relations on an existing sketch.

    ``tol`` is an optional length Quantity from ``kenforma.units``.
    When omitted, the linear threshold is 1 µm (``1e-6`` m), the
    historic engine floor — results then equal ``_infer_relations``.
    Relative bbox scaling still applies: the effective linear
    tolerance is ``max(tol, 1e-6 × bbox diagonal)``.
    """
    lin_tol = _LIN_TOL_M if tol is None else _tol_m(tol)
    return _infer_relations(sketch, lin_tol=lin_tol)


def _infer_relations(
    sketch,
    lin_tol: float = _LIN_TOL_M,
    ang_tol_deg: float = _ANG_TOL_DEG,
) -> tuple[_Suggestion, ...]:
    """Propose relations that do not over-define or leave DOF unchanged."""
    if sketch.degrees_of_freedom() <= 0:
        return ()
    lin_tol = _scaled_lin_tol(sketch, lin_tol)
    bound = _ang_bound(ang_tol_deg)
    if bound <= 0.0 and lin_tol <= 0.0:
        return ()

    index_of = _index_of(sketch)
    lines = [ln for ln in _lines_of(sketch) if float(ln.length) > _ZERO_LEN_M]
    points, directions, equals = _seed_clusters(sketch)
    accepted: list[_Suggestion] = []
    present = {
        _relation_key(expr.kind, _operands(expr), index_of)
        for expr in sketch.constraints
        if not expr.is_reference
    }
    trial = _copy_sketch(sketch)
    bind = _bind_map(sketch, trial)
    for item in _collect_candidates(sketch, lin_tol, bound, index_of):
        key = _relation_key(item.kind, item.entities, index_of)
        if key in present:
            continue
        if _structurally_redundant(
                item.kind, item.entities, points, directions, equals, lines):
            continue
        mapped = _map_entities(item.entities, bind)
        expr = _expr_from_suggestion(
            trial, _Suggestion(item.kind, mapped, item.residual))
        if not _accept_trial(trial, expr, item.kind):
            continue
        present.add(key)
        _record_accepted(item.kind, item.entities, points, directions, equals)
        accepted.append(item)
    return tuple(accepted)


def _apply_relations(
    sketch,
    suggestions: Optional[Iterable[_Suggestion]] = None,
    *,
    lin_tol: float = _LIN_TOL_M,
    ang_tol_deg: float = _ANG_TOL_DEG,
) -> int:
    """Register ``suggestions`` (or a fresh inference) on ``sketch``."""
    if suggestions is None:
        suggestions = _infer_relations(
            sketch, lin_tol=lin_tol, ang_tol_deg=ang_tol_deg)
    index_of = _index_of(sketch)
    applied = 0
    for item in suggestions:
        if _already_present(sketch, item.kind, item.entities, index_of):
            continue
        expr = _expr_from_suggestion(sketch, item)
        if not _accept_trial(sketch, expr, item.kind):
            continue
        applied += 1
    return applied
