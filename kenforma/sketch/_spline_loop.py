"""Closed-loop walk for a mixed spline and line profile.

``_chain_mixed_open_edges`` walks an open chain: it needs two degree-1
ends and returns ``None`` on a closed loop, and it keys endpoints by
grid rounding, which is not a ``1e-4 mm`` test. This walker is the
closed one.

Line ends attach to the spline edge's own end vertex. A line end
within :data:`JOIN_TOL_M` (``1e-4 mm``, ``1e-7 m``) is that vertex.
A gap of ``2e-4 mm`` is not. Line ends join each other only when they
are the same point. Joins are G0 corners: the phantom rule makes an
open spline's end tangent the end chord, so the corner angle is the
angle between that chord and the line.

A loop may hold more than one open spline (suction, pressure, and a
trailing-edge line) when they form one cycle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

#: ``1e-4 mm``. A ``5e-5 mm`` gap is inside this and joins. A
#: ``2e-4 mm`` gap is outside it and does not.
JOIN_TOL_M = 1e-7

#: Line-to-line contact. Spline snapping does not apply here.
_LINE_IDENTITY_M = 1e-15


@dataclass(frozen=True)
class ClosedSplineLoop:
    """One cycle. ``edge_names`` is the walk order.

    ``vertices`` maps ``(kind, name, 'start'|'end')`` to the canonical
    vertex the walker attached. A snapped line end is the spline
    vertex's coordinates, not the line's authored point.
    """

    edge_names: tuple
    vertices: dict


def construction_entity_ids(sketch) -> set:
    """Object ids of entities wrapped as construction geometry."""
    found = set()
    for cons in (getattr(sketch, '_constructions', None) or {}).values():
        underlying = getattr(cons, '_entity', None)
        if underlying is not None:
            found.add(id(underlying))
    return found


def profile_curves(sketch):
    """``(points_curves, callable_curves)``, construction omitted.

    Construction curves are not profile edges. They still hash.
    """
    skip = construction_entity_ids(sketch)
    points = []
    callables = []
    for curve in (getattr(sketch, '_curves', None) or {}).values():
        if id(curve) in skip:
            continue
        if getattr(curve, '_form', None) == 'points':
            points.append(curve)
        else:
            callables.append(curve)
    return points, callables


def lines_form_closed_cycle(sketch) -> bool:
    """True when ``sk.line`` entities form one cycle by point identity.

    Construction lines are not profile edges and are omitted.
    """
    skip = construction_entity_ids(sketch)
    lines = [
        line for line in (getattr(sketch, '_lines', None) or {}).values()
        if id(line) not in skip
    ]
    if len(lines) < 3:
        return False
    adjacency: dict[int, list[int]] = {}
    for line in lines:
        a = id(line._start)
        b = id(line._end)
        adjacency.setdefault(a, []).append(b)
        adjacency.setdefault(b, []).append(a)
    if any(len(neighbours) != 2 for neighbours in adjacency.values()):
        return False
    start = next(iter(adjacency))
    seen = {start}
    previous = start
    node = adjacency[start][0]
    while node not in seen:
        seen.add(node)
        nxt = [n for n in adjacency[node] if n != previous]
        if len(nxt) != 1:
            return False
        previous, node = node, nxt[0]
    return node == start and len(seen) == len(adjacency)


def lines_and_arcs_form_closed_cycle(sketch) -> bool:
    """True when ``sk.line`` / ``sk.arc`` edges form one closed chain.

    Ends join by coordinates within :data:`JOIN_TOL_M`, so a slot
    whose arc ends are derived points still closes. A lone full-turn
    arc (start on end, sweep a circle) is a loop. Construction
    entities are omitted.
    """
    skip = construction_entity_ids(sketch)
    ends: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for line in (getattr(sketch, '_lines', None) or {}).values():
        if id(line) in skip:
            continue
        start, end = line.start, line.end
        ends.append((
            (float(start.x), float(start.y)),
            (float(end.x), float(end.y)),
        ))
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        if id(arc) in skip:
            continue
        start, end = arc.start_point, arc.end_point
        pa = (float(start.x), float(start.y))
        pb = (float(end.x), float(end.y))
        sweep = abs(float(getattr(arc, 'sweep_angle', 0.0)))
        if sweep >= 2.0 * math.pi - 1e-9 and _dist(pa, pb) <= JOIN_TOL_M:
            if not ends:
                return True
        ends.append((pa, pb))
    if len(ends) < 2:
        return False

    clusters: list[tuple[float, float]] = []

    def _snap(point):
        for index, canonical in enumerate(clusters):
            if _dist(point, canonical) <= JOIN_TOL_M:
                return index
        clusters.append(point)
        return len(clusters) - 1

    pairs = [(_snap(a), _snap(b)) for a, b in ends]
    incident: dict[int, list[int]] = {}
    for index, (start_id, end_id) in enumerate(pairs):
        incident.setdefault(start_id, []).append(index)
        incident.setdefault(end_id, []).append(index)
    if any(len(edge_ids) != 2 for edge_ids in incident.values()):
        return False
    seen = {0}
    at = pairs[0][1]
    prev = 0
    for _ in range(len(pairs) - 1):
        nxts = [i for i in incident[at] if i != prev]
        if len(nxts) != 1 or nxts[0] in seen:
            return False
        prev = nxts[0]
        seen.add(prev)
        c0, c1 = pairs[prev]
        at = c1 if at == c0 else c0
    closing = [i for i in incident[at] if i != prev]
    return closing == [0] and len(seen) == len(pairs)


def profile_open_spline_line_edges(sketch, curves):
    """SI-metre ``(kind, name, start_xy, end_xy)`` edges for the walker.

    Closed points curves are omitted: they are already a loop. Spline
    ends are the authored nodes scaled from ambient units. Line ends
    are the sketch points, already in metres.
    """
    edges = []
    for curve in curves:
        if getattr(curve, '_closed', False):
            continue
        scale = float(curve._length_to_si(1.0))
        pts = curve._points
        start = pts[0]
        end = pts[-1]
        edges.append((
            'spline', curve._name,
            (float(start[0]) * scale, float(start[1]) * scale),
            (float(end[0]) * scale, float(end[1]) * scale),
        ))
    skip = construction_entity_ids(sketch)
    for line in (getattr(sketch, '_lines', None) or {}).values():
        if id(line) in skip:
            continue
        edges.append((
            'line', line.name,
            (float(line.start.x), float(line.start.y)),
            (float(line.end.x), float(line.end.y)),
        ))
    return edges


def has_closed_loop_besides_points_curves(sketch) -> bool:
    """A polyline, circle, ellipse, or closed line cycle.

    A points-form curve is not counted here. The caller treats a second
    closed points curve as the other loop itself. Construction
    entities are omitted.
    """
    skip = construction_entity_ids(sketch)
    for collection in ('_polylines', '_circles', '_ellipses', '_texts'):
        for entity in (getattr(sketch, collection, None) or {}).values():
            if id(entity) not in skip:
                if collection == '_texts' and getattr(entity, 'construction', False):
                    continue
                return True
    return lines_form_closed_cycle(sketch)


_BOUNDARY_COLLECTIONS = (
    '_lines', '_polylines', '_circles', '_ellipses', '_arcs',
    '_conics', '_parabolas', '_curves',
    '_style_splines',
    '_texts',
)
_OTHER_LOOP_COLLECTIONS = (
    '_polylines', '_circles', '_ellipses', '_arcs', '_conics', '_parabolas',
    '_texts',
)


def leftover_boundary_records(sketch, consumed_ids):
    """Non-construction boundary entities not in ``consumed_ids``.

    Each record is ``(collection, entity)``. Construction geometry is
    omitted: it is not a profile edge.
    """
    skip = construction_entity_ids(sketch)
    consumed = set(consumed_ids)
    leftover = []
    for collection in _BOUNDARY_COLLECTIONS:
        for entity in (getattr(sketch, collection, None) or {}).values():
            ident = id(entity)
            if ident in skip or ident in consumed:
                continue
            if collection == '_texts' and getattr(entity, 'construction', False):
                continue
            leftover.append((collection, entity))
    return leftover


def leftover_is_other_closed_loop(leftover) -> bool:
    """True when leftover entities are another closed loop or hole.

    Arcs, circles, ellipses, and polylines are the other-loop family
    ``has_closed_loop_besides_points_curves`` already named, plus the
    arc holes that guard missed. A leftover closed points curve is
    the same family.
    """
    for collection, entity in leftover:
        if collection in _OTHER_LOOP_COLLECTIONS:
            return True
        if collection == '_curves' and getattr(entity, '_closed', False):
            return True
    return False


def consumed_spline_profile_ids(sketch, *, closed_curve=None, walked=None):
    """Object ids of the spline loop the profile actually uses."""
    ids = set()
    if closed_curve is not None:
        ids.add(id(closed_curve))
    if walked is None:
        return ids
    lines = getattr(sketch, '_lines', None) or {}
    curves = getattr(sketch, '_curves', None) or {}
    for name in walked.edge_names:
        line = lines.get(name)
        if line is not None:
            ids.add(id(line))
        curve = curves.get(name)
        if curve is not None:
            ids.add(id(curve))
    return ids


def _dist(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def walk_closed_spline_loop(edges, *, tol_m: float = JOIN_TOL_M):
    """Return the cycle, or ``None`` when the edges are not one closed loop.

    ``edges`` is a sequence of ``(kind, name, start_xy, end_xy)``.
    ``kind`` is ``'spline'`` or ``'line'``. Spline endpoints are the
    canonical vertices and are matched to each other within ``tol_m``.
    A line endpoint snaps to a spline vertex within ``tol_m`` and
    otherwise keeps its own point, matching another line only at
    :data:`_LINE_IDENTITY_M`.
    """
    splines = []
    lines = []
    for edge in edges:
        kind, name, start, end = edge
        record = (kind, str(name),
                  (float(start[0]), float(start[1])),
                  (float(end[0]), float(end[1])))
        if kind == 'spline':
            splines.append(record)
        elif kind == 'line':
            lines.append(record)
        else:
            raise ValueError(
                f"walk_closed_spline_loop got edge kind {kind!r}, "
                f"expected 'spline' or 'line'."
            )

    clusters: list[tuple] = []

    def _adopt(point, *, tol: float):
        for index, canonical in enumerate(clusters):
            if _dist(point, canonical) <= tol:
                return index
        clusters.append(point)
        return len(clusters) - 1

    spline_ids = []
    for _kind, _name, start, end in splines:
        spline_ids.append((_adopt(start, tol=tol_m), _adopt(end, tol=tol_m)))

    def _line_end(point) -> int:
        for index, canonical in enumerate(clusters):
            if _dist(point, canonical) <= tol_m:
                return index
        return _adopt(point, tol=_LINE_IDENTITY_M)

    line_ids = []
    for _kind, _name, start, end in lines:
        line_ids.append((_line_end(start), _line_end(end)))

    ordered = splines + lines
    ends = spline_ids + line_ids
    if not ordered:
        return None

    incident: dict[int, list[int]] = {}
    for index, (start_id, end_id) in enumerate(ends):
        incident.setdefault(start_id, []).append(index)
        incident.setdefault(end_id, []).append(index)

    if any(len(edge_ids) != 2 for edge_ids in incident.values()):
        return None

    seen = {0}
    names = [ordered[0][1]]
    at = ends[0][1]
    prev = 0
    for _ in range(len(ordered) - 1):
        nxts = [i for i in incident[at] if i != prev]
        if len(nxts) != 1 or nxts[0] in seen:
            return None
        prev = nxts[0]
        seen.add(prev)
        names.append(ordered[prev][1])
        c0, c1 = ends[prev]
        at = c1 if at == c0 else c0
    closing = [i for i in incident[at] if i != prev]
    if closing != [0] or len(seen) != len(ordered):
        return None

    vertices = {}
    for (kind, name, _start, _end), (start_id, end_id) in zip(ordered, ends):
        vertices[(kind, name, 'start')] = clusters[start_id]
        vertices[(kind, name, 'end')] = clusters[end_id]
    return ClosedSplineLoop(edge_names=tuple(names), vertices=vertices)


def two_open_spline_loop(sketch):
    """Two open ``curve_points`` that form one cycle, or ``None``."""
    points, callables = profile_curves(sketch)
    if callables:
        return None
    closed = [curve for curve in points if curve._closed]
    opened = [curve for curve in points if not curve._closed]
    if closed or len(opened) != 2:
        return None
    walked = walk_closed_spline_loop(
        profile_open_spline_line_edges(sketch, opened))
    if walked is None:
        return None
    if leftover_boundary_records(
            sketch, consumed_spline_profile_ids(sketch, walked=walked)):
        return None
    if set(walked.edge_names) != {curve._name for curve in opened}:
        return None
    return opened, walked


def two_open_spline_nodes_si(sketch):
    """Walk-ordered interpolation nodes (SI metres, 2-D) per side."""
    from kenforma.sketch._catmull import points_to_si
    found = two_open_spline_loop(sketch)
    if found is None:
        return None
    opened, walked = found
    by_name = {curve._name: curve for curve in opened}
    sides = []
    for name in walked.edge_names:
        curve = by_name[name]
        rows = [tuple(float(c) for c in row) for row in points_to_si(
            curve._points, float(curve._length_to_si(1.0)))]
        start = walked.vertices[('spline', name, 'start')]
        if _dist(rows[-1], start) + 1e-15 < _dist(rows[0], start):
            rows = list(reversed(rows))
        sides.append(rows)
    return tuple(sides)
