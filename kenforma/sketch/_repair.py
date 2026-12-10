"""
kenforma.sketch._repair
=======================
Detect and repair sketch defects (SolidWorks Repair Sketch).

``Sketch.check`` reports endpoint gaps, collinear overlaps, zero-length
geometry, and duplicate entities. ``Sketch.repair`` applies those
fixes as existing ``sk.*`` operations: a gap becomes
``sk.coincident``, a duplicate or collinear overlap is merged through
``sk.replace_entity``, and a zero-length entity is removed. There is
no new feature kind and no save-format change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kenforma.sketch._entities_curve import SketchCircle, SketchConstruction
from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint
from kenforma.sketch._fates import mentions
from kenforma.sketch._replace import ReplaceError, _forget, _restore, _snapshot
from kenforma.sketch._trim import POINT_MATCH_M

_DEFAULT_TOL = 1e-5  # metres (0.01 mm)
_NONFINITE_TOL = 'Sketch.check(tol=...) must be finite.'
_KINDS = frozenset({'gap', 'overlap', 'zero_length', 'duplicate'})
_KIND_RANK = {
    'zero_length': 0,
    'duplicate': 1,
    'overlap': 2,
    'gap': 3,
}


@dataclass(frozen=True)
class SketchIssue:
    """One sketch defect. ``location`` is an SI ``(x, y)`` in metres."""

    kind: str
    entities: tuple[str, ...]
    location: tuple[float, float]


def check(sketch, tol: float = _DEFAULT_TOL) -> list[SketchIssue]:
    """Return defects on ``sketch``. ``tol`` is metres (default 0.01 mm)."""
    tol = abs(float(tol))
    if not math.isfinite(tol):
        raise ValueError(_NONFINITE_TOL)
    issues: list[SketchIssue] = []
    skip: set[int] = set()
    for issue, entity_ids in _zero_length_issues(sketch, tol):
        issues.append(issue)
        skip.update(entity_ids)
    for issue, entity_ids in _duplicate_issues(sketch, tol, skip):
        issues.append(issue)
        skip.update(entity_ids)
    for issue, entity_ids in _overlap_issues(sketch, tol, skip):
        issues.append(issue)
        skip.update(entity_ids)
    issues.extend(item[0] for item in _gap_issues(sketch, tol, skip))
    return issues


def repair(sketch, issues=None) -> list[SketchIssue]:
    """Fix ``issues`` (or ``check(sketch)``) in place. Return those fixed.

    A ``ReplaceError`` restores the sketch to its pre-repair state
    (entities, relations, and endpoint slots) and is re-raised.
    """
    pending = list(check(sketch) if issues is None else issues)
    pending.sort(key=lambda item: (_KIND_RANK.get(item.kind, 9), item.entities))
    snapshot = _snapshot(sketch)
    fixed: list[SketchIssue] = []
    try:
        for issue in pending:
            if _apply_issue(sketch, issue):
                fixed.append(issue)
    except ReplaceError:
        _restore(sketch, snapshot)
        raise
    return fixed


def _unwrap(entity):
    while isinstance(entity, SketchConstruction):
        nxt = entity.underlying
        if nxt is entity:
            break
        entity = nxt
    return entity


def _name_of(entity) -> str:
    return str(getattr(entity, 'name', '') or '')


def _xy(entity) -> tuple[float, float]:
    return (float(entity.x), float(entity.y))


def _mid(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)


def _close(p, q, tol: float) -> bool:
    return math.hypot(float(p.x) - float(q.x), float(p.y) - float(q.y)) <= tol


def _length(entity) -> float:
    geom = _unwrap(entity)
    if isinstance(geom, SketchLine):
        return float(geom.length)
    if isinstance(geom, SketchArc):
        return float(geom.arc_length)
    return 0.0


def _profile_entities(sketch):
    """Registered lines, arcs, and circles in sketch order."""
    found = []
    seen: set[int] = set()
    for ent in sketch._entities:
        raw = _unwrap(ent)
        if not isinstance(raw, (SketchLine, SketchArc, SketchCircle)):
            continue
        if id(raw) in seen:
            continue
        seen.add(id(raw))
        found.append(ent)
    return found


def _lines_of(sketch):
    return [ent for ent in _profile_entities(sketch)
            if isinstance(_unwrap(ent), SketchLine)]


def _zero_length_issues(sketch, tol: float):
    out = []
    for ent in _profile_entities(sketch):
        geom = _unwrap(ent)
        if isinstance(geom, SketchCircle):
            if abs(float(geom.radius)) > tol:
                continue
            loc = _xy(geom.center)
        elif isinstance(geom, (SketchLine, SketchArc)):
            if _length(geom) > tol:
                continue
            if isinstance(geom, SketchLine):
                loc = _mid(_xy(geom.start), _xy(geom.end))
            else:
                loc = _xy(geom.center)
        else:
            continue
        name = _name_of(ent)
        if not name:
            continue
        out.append((
            SketchIssue(kind='zero_length', entities=(name,), location=loc),
            (id(ent), id(geom)),
        ))
    return out


def _same_line(a, b, tol: float) -> bool:
    a, b = _unwrap(a), _unwrap(b)
    if not isinstance(a, SketchLine) or not isinstance(b, SketchLine):
        return False
    return (
        (_close(a.start, b.start, tol) and _close(a.end, b.end, tol))
        or (_close(a.start, b.end, tol) and _close(a.end, b.start, tol))
    )


def _arc_point(arc, t: float) -> tuple[float, float]:
    """SI ``(x, y)`` on ``arc`` at parameter ``t`` in ``[0, 1]``."""
    radius = float(arc.radius)
    angle = float(arc.start_angle) + t * float(arc.sweep_angle)
    return (
        float(arc.center.x) + radius * math.cos(angle),
        float(arc.center.y) + radius * math.sin(angle),
    )


def _same_arc(a, b, tol: float) -> bool:
    a, b = _unwrap(a), _unwrap(b)
    if not isinstance(a, SketchArc) or not isinstance(b, SketchArc):
        return False
    if not _close(a.center, b.center, tol):
        return False
    if abs(float(a.radius) - float(b.radius)) > tol:
        return False
    if not (
        (_close(a.start, b.start, tol) and _close(a.end, b.end, tol))
        or (_close(a.start, b.end, tol) and _close(a.end, b.start, tol))
    ):
        return False
    # Matching endpoints still admit two circular loci (minor vs major,
    # or the two semicircles). The mid-parameter point distinguishes
    # them; a reverse traversal of the same locus shares that point.
    mx, my = _arc_point(a, 0.5)
    nx, ny = _arc_point(b, 0.5)
    return math.hypot(mx - nx, my - ny) <= tol


def _same_circle(a, b, tol: float) -> bool:
    a, b = _unwrap(a), _unwrap(b)
    if not isinstance(a, SketchCircle) or not isinstance(b, SketchCircle):
        return False
    return (
        _close(a.center, b.center, tol)
        and abs(float(a.radius) - float(b.radius)) <= tol
    )


def _same_geometry(a, b, tol: float) -> bool:
    return (
        _same_line(a, b, tol)
        or _same_arc(a, b, tol)
        or _same_circle(a, b, tol)
    )


def _duplicate_issues(sketch, tol: float, skip: set[int]):
    out = []
    items = [ent for ent in _profile_entities(sketch) if id(ent) not in skip
             and id(_unwrap(ent)) not in skip]
    used: set[int] = set()
    for i, left in enumerate(items):
        if id(left) in used:
            continue
        for right in items[i + 1:]:
            if id(right) in used:
                continue
            if not _same_geometry(left, right, tol):
                continue
            geom = _unwrap(left)
            if isinstance(geom, SketchLine):
                loc = _mid(_xy(geom.start), _xy(geom.end))
            else:
                loc = _xy(geom.center)
            names = (_name_of(left), _name_of(right))
            if not names[0] or not names[1]:
                continue
            out.append((
                SketchIssue(kind='duplicate', entities=names, location=loc),
                (id(right), id(_unwrap(right))),
            ))
            used.add(id(right))
    return out


def _point_line_dist(point, line) -> float:
    ax, ay = float(line.start.x), float(line.start.y)
    dx = float(line.end.x) - ax
    dy = float(line.end.y) - ay
    n = math.hypot(dx, dy)
    if n <= POINT_MATCH_M:
        return math.hypot(float(point.x) - ax, float(point.y) - ay)
    return abs((float(point.x) - ax) * dy - (float(point.y) - ay) * dx) / n


def _collinear_overlap(a, b, tol: float) -> bool:
    a, b = _unwrap(a), _unwrap(b)
    if not isinstance(a, SketchLine) or not isinstance(b, SketchLine):
        return False
    if _length(a) <= tol or _length(b) <= tol:
        return False
    if _point_line_dist(b.start, a) > tol or _point_line_dist(b.end, a) > tol:
        return False
    ax, ay = float(a.start.x), float(a.start.y)
    dx = float(a.end.x) - ax
    dy = float(a.end.y) - ay
    n2 = dx * dx + dy * dy
    if n2 <= POINT_MATCH_M * POINT_MATCH_M:
        return False

    def param(point):
        return ((float(point.x) - ax) * dx + (float(point.y) - ay) * dy) / n2

    a0, a1 = sorted((param(a.start), param(a.end)))
    b0, b1 = sorted((param(b.start), param(b.end)))
    overlap = min(a1, b1) - max(a0, b0)
    span = math.sqrt(n2)
    return overlap * span > POINT_MATCH_M


def _overlap_issues(sketch, tol: float, skip: set[int]):
    out = []
    lines = [ent for ent in _lines_of(sketch)
             if id(ent) not in skip and id(_unwrap(ent)) not in skip]
    used: set[int] = set()
    for i, left in enumerate(lines):
        if id(left) in used:
            continue
        for right in lines[i + 1:]:
            if id(right) in used:
                continue
            if _same_line(left, right, tol):
                continue
            if not _collinear_overlap(left, right, tol):
                continue
            geom = _unwrap(left)
            loc = _mid(_xy(geom.start), _xy(geom.end))
            names = (_name_of(left), _name_of(right))
            if not names[0] or not names[1]:
                continue
            out.append((
                SketchIssue(kind='overlap', entities=names, location=loc),
                (id(right), id(_unwrap(right))),
            ))
            used.add(id(right))
    return out


def _seed_points(sketch):
    parent: dict[int, int] = {}

    def find(item) -> int:
        key = id(_unwrap(item))
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(a, b) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    def same(a, b) -> bool:
        return find(a) == find(b)

    for expr in sketch.constraints:
        if getattr(expr, 'is_reference', False):
            continue
        if expr.kind not in ('coincident', 'merge'):
            continue
        lhs, rhs = expr.lhs, expr.rhs
        if lhs is None or rhs is None:
            continue
        union(lhs, rhs)
    return same


def _endpoints(entity):
    geom = _unwrap(entity)
    if isinstance(geom, SketchLine):
        return (geom.start, geom.end)
    if isinstance(geom, SketchArc):
        return (geom.start, geom.end)
    return ()


def _gap_issues(sketch, tol: float, skip: set[int]):
    same = _seed_points(sketch)
    origin = getattr(sketch, '_origin', None)
    ends: list[tuple] = []
    for ent in _profile_entities(sketch):
        if id(ent) in skip or id(_unwrap(ent)) in skip:
            continue
        if _length(ent) <= tol and not isinstance(_unwrap(ent), SketchCircle):
            continue
        for point in _endpoints(ent):
            if not isinstance(point, SketchPoint) or point is origin:
                continue
            ends.append((point, ent))
    out = []
    seen: set[tuple[int, int]] = set()
    paired: set[int] = set()
    for i, (p, left) in enumerate(ends):
        if id(p) in paired:
            continue
        for q, right in ends[i + 1:]:
            if p is q or left is right:
                continue
            if same(p, q):
                continue
            dist = math.hypot(float(p.x) - float(q.x), float(p.y) - float(q.y))
            if dist >= tol or dist < 0.0:
                continue
            key = tuple(sorted((id(p), id(q))))
            if key in seen:
                continue
            names = (_name_of(p), _name_of(q))
            if not names[0] or not names[1]:
                continue
            seen.add(key)
            paired.add(id(p))
            paired.add(id(q))
            out.append((
                SketchIssue(
                    kind='gap', entities=names, location=_mid(_xy(p), _xy(q)),
                ),
                (id(p), id(q)),
            ))
            break
    return out


def _union_points(keep, drop):
    keep, drop = _unwrap(keep), _unwrap(drop)
    pts = [keep.start, keep.end, drop.start, drop.end]
    dx = float(keep.end.x) - float(keep.start.x)
    dy = float(keep.end.y) - float(keep.start.y)
    n = math.hypot(dx, dy)
    if n <= POINT_MATCH_M:
        dx = float(drop.end.x) - float(drop.start.x)
        dy = float(drop.end.y) - float(drop.start.y)
        n = math.hypot(dx, dy)
    if n <= POINT_MATCH_M:
        return keep.start, keep.end
    ux, uy = dx / n, dy / n
    ox, oy = float(keep.start.x), float(keep.start.y)

    def proj(point):
        return (float(point.x) - ox) * ux + (float(point.y) - oy) * uy

    return min(pts, key=proj), max(pts, key=proj)


def _extend_to_union(keep, drop) -> None:
    geom = _unwrap(keep)
    other = _unwrap(drop)
    if not isinstance(geom, SketchLine) or not isinstance(other, SketchLine):
        return
    start, end = _union_points(geom, other)
    if start is end:
        return
    geom._start = start
    geom._end = end


def _remove_entity(sketch, entity) -> None:
    geom = _unwrap(entity)
    sketch._constraints = [
        expr for expr in sketch._constraints if not mentions(expr, geom)
        and not mentions(expr, entity)
    ]
    _forget(sketch, entity)
    if geom is not entity:
        _forget(sketch, geom)


def _apply_issue(sketch, issue: SketchIssue) -> bool:
    kind = issue.kind
    if kind not in _KINDS:
        return False
    names = tuple(issue.entities)
    if kind == 'zero_length':
        if not names:
            return False
        ent = sketch.get_entity(names[0])
        if ent is None:
            return False
        _remove_entity(sketch, ent)
        return True
    if kind in ('duplicate', 'overlap'):
        if len(names) < 2:
            return False
        keep = sketch.get_entity(names[0])
        drop = sketch.get_entity(names[1])
        if keep is None or drop is None or keep is drop:
            return False
        sketch.replace_entity(drop, keep)
        if kind == 'overlap':
            _extend_to_union(keep, drop)
        return True
    if kind == 'gap':
        if len(names) < 2:
            return False
        a = sketch.get_entity(names[0])
        b = sketch.get_entity(names[1])
        if a is None or b is None or a is b:
            return False
        if hasattr(b, '_x_si') and hasattr(a, 'x'):
            b._x_si = float(a.x)
            b._y_si = float(a.y)
        sketch.constrain(sketch.coincident(a, b))
        return True
    return False
