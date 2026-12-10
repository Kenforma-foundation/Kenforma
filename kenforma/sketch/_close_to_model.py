"""
kenforma.sketch._close_to_model
===============================
``sk.close_to_model(edges)`` — close an open profile with model edges
(SW 28.15.23).

Projected edges become ordinary ``sk.line`` / ``sk.arc`` / ``sk.circle``
entities so loop collection does not change. The edge identifiers are
stored on the sketch only when the call succeeds.

``Sketch.to_dict`` writes ``close_to_model_format`` / ``close_to_model``
only when those identifiers are present. A dump without those keys is
the pre-close-to-model form and loads unchanged. Loading restores the
identifier list. ``Sketch.from_dict`` has no part, so it keeps the
dumped projection. The Part pickle loader rebinds ``_part_ref`` on
every sketch feature. Attaching that sketch to a live Part
re-projects the stored edges and refuses :data:`MSG_STALE` if they
are missing or have changed. It never keeps a stale frozen copy.
"""

from __future__ import annotations

import math

from kenforma.geometry.registry import FaceNotActiveError
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.units import Q_, meter, radian


SKETCH_CLOSE_TO_MODEL_FORMAT = 1

MSG_EMPTY = 'sk.close_to_model() needs at least one model edge.'
MSG_ALREADY = 'sk.close_to_model() has already closed this sketch.'
MSG_UNRESOLVED = 'sk.close_to_model: edge reference {ident!r} cannot be resolved'
MSG_NOT_PLANAR = (
    "sk.close_to_model: cannot project '{ident}': the edge is not planar."
)
MSG_KIND = (
    "sk.close_to_model: cannot project '{ident}': "
    "the edge is not a line or circular arc."
)
MSG_NO_POSITION = (
    "sk.close_to_model: cannot project '{ident}': "
    "the edge has no position to project."
)
MSG_POINT = (
    "sk.close_to_model: cannot project '{ident}': the edge projects to a point."
)
MSG_DOES_NOT_CLOSE = 'sk.close_to_model: those edges do not close the sketch.'
MSG_AMBIGUOUS = (
    'sk.close_to_model: ambiguous join at a projected endpoint.'
)
MSG_STALE = (
    'sk.close_to_model: stored model edges are missing or have changed.'
)
MSG_FORMAT = (
    'this reader is close_to_model_format {reader}; '
    'the file requires close_to_model_format {needed}.'
)
MSG_FORMAT_INT = 'close_to_model_format {raw!r} is not an integer.'

_ALIGN_RAD = 1e-6
_JOIN_M = 1e-6
_MIN_LENGTH_M = 1e-12
_MIN_SWEEP_RAD = 1e-12
_TWO_PI = 2.0 * math.pi
_MM_TO_M = 1e-3
_CHAIN_TOL_M = 1e-9
_LOOKUP_ERRORS = (
    KeyError, ValueError, IndexError, RuntimeError, FaceNotActiveError,
)


class CloseToModelError(ValueError):
    """``sk.close_to_model`` was refused."""


def dump_close_to_model(sketch) -> dict:
    """Extra ``to_dict`` keys. Empty when the sketch was not closed."""
    edges = list(getattr(sketch, '_close_to_model_edges', None) or ())
    if not edges:
        return {}
    return {
        'close_to_model_format': SKETCH_CLOSE_TO_MODEL_FORMAT,
        'close_to_model': [str(item) for item in edges],
    }


def require_close_to_model_format(payload) -> None:
    raw = payload.get('close_to_model_format')
    if raw is None:
        return
    try:
        needed = int(raw)
    except (TypeError, ValueError) as exc:
        raise CloseToModelError(MSG_FORMAT_INT.format(raw=raw)) from exc
    if needed > SKETCH_CLOSE_TO_MODEL_FORMAT:
        raise CloseToModelError(MSG_FORMAT.format(
            reader=SKETCH_CLOSE_TO_MODEL_FORMAT, needed=needed,
        ))


def restore_close_to_model(sketch, payload) -> None:
    """Attach stored edge identifiers, then re-validate when a part is present.

    ``Sketch.from_dict`` has no part, so the dump's projected entities
    stay as loaded. After the Part loader rebinds ``_part_ref`` and
    the sketch is attached, :func:`rebuild_close_to_model` re-projects
    those identifiers; missing or changed edges raise
    :data:`MSG_STALE` so a stale frozen copy is never kept.
    """
    require_close_to_model_format(payload)
    edges = payload.get('close_to_model')
    if not edges:
        return
    sketch._close_to_model_edges = [str(item) for item in edges]
    rebuild_close_to_model(sketch)


def rebuild_close_to_model(sketch) -> None:
    """Re-project stored close-to-model edges, or refuse if they changed.

    No-op when the sketch has no stored identifiers or no owning part.
    With a part the identifiers are resolved and re-projected; missing
    or changed edges raise :data:`MSG_STALE`.
    """
    idents = [str(item) for item in (
        getattr(sketch, '_close_to_model_edges', None) or ())]
    if not idents or owning_part(sketch) is None:
        return
    try:
        sources = _normalize_edges(idents, sketch)
        if [item['identifier'] for item in sources] != idents:
            raise CloseToModelError(MSG_STALE)
        frame = _sketch_frame(sketch)
        projected = [_project_source(item, frame) for item in sources]
    except CloseToModelError as exc:
        if str(exc) == MSG_STALE:
            raise
        raise CloseToModelError(MSG_STALE) from exc
    if not _projected_matches_sketch(sketch, projected):
        raise CloseToModelError(MSG_STALE)
    sketch._close_to_model_validated = True


def owning_part(sketch):
    ref = getattr(sketch, '_part_ref', None)
    if callable(ref):
        return ref()
    return getattr(sketch, '_part', None)


def close_to_model(sketch, edges):
    """Project ``edges`` onto ``sketch`` and close the open profile."""
    if getattr(sketch, '_close_to_model_edges', None):
        raise CloseToModelError(MSG_ALREADY)
    dangling_before = _dangling_uvs(sketch)
    loops_before = _closed_loop_count(sketch)
    if not dangling_before and loops_before:
        raise CloseToModelError(MSG_ALREADY)
    sources = _normalize_edges(edges, sketch)
    if not sources:
        raise CloseToModelError(MSG_EMPTY)
    frame = _sketch_frame(sketch)
    projected = [_project_source(item, frame) for item in sources]
    if dangling_before and not _touches_open_chain(projected, dangling_before):
        raise CloseToModelError(MSG_DOES_NOT_CLOSE)
    added = []
    counters = dict(getattr(sketch, '_counters', {}) or {})
    try:
        for item in projected:
            added.extend(_add_projected(sketch, item))
        dangling_after = _dangling_uvs(sketch)
        loops_after = _closed_loop_count(sketch)
        if dangling_after:
            raise CloseToModelError(MSG_DOES_NOT_CLOSE)
        if any(_still_dangling(point, dangling_after) for point in dangling_before):
            raise CloseToModelError(MSG_DOES_NOT_CLOSE)
        if loops_after <= loops_before:
            raise CloseToModelError(MSG_DOES_NOT_CLOSE)
        if not _added_in_a_closed_loop(sketch, added):
            raise CloseToModelError(MSG_DOES_NOT_CLOSE)
    except Exception:
        _rollback(sketch, added, counters)
        raise
    sketch._close_to_model_edges = [item['identifier'] for item in sources]
    sketch._close_to_model_validated = True
    return tuple(added)


def _normalize_edges(edges, sketch) -> list:
    if edges is None:
        return []
    if isinstance(edges, (str, bytes)):
        edges = (edges,)
    try:
        items = list(edges)
    except TypeError:
        items = [edges]
    out = []
    seen = set()
    for item in items:
        for resolved in _expand_item(item, sketch):
            source = _as_source(resolved, sketch)
            ident = source['identifier']
            if ident in seen:
                continue
            seen.add(ident)
            out.append(source)
    return out


def _is_edge_identifier(ident: str) -> bool:
    face_name, separator, index_text = ident.rpartition('.edge_')
    return bool(separator and face_name and index_text.isdigit())


def _expand_item(item, sketch):
    if not isinstance(item, str):
        return [item]
    ident = item.strip()
    if not ident:
        raise CloseToModelError(MSG_UNRESOLVED.format(ident=item))
    part = owning_part(sketch)
    if part is None:
        raise CloseToModelError(MSG_UNRESOLVED.format(ident=ident))
    if _is_edge_identifier(ident):
        try:
            return [part.named_edge(ident)]
        except _LOOKUP_ERRORS as exc:
            raise CloseToModelError(MSG_UNRESOLVED.format(ident=ident)) from exc
    try:
        face = part.named_face(ident)
    except _LOOKUP_ERRORS as exc:
        raise CloseToModelError(MSG_UNRESOLVED.format(ident=ident)) from exc
    return list(face.edges)


def _as_source(item, sketch) -> dict:
    ident = str(getattr(item, 'identifier', '') or '').strip()
    if not ident:
        raise CloseToModelError(MSG_UNRESOLVED.format(ident=''))
    kind = str(getattr(item, 'kind', '') or '')
    frame = None
    getter = getattr(item, 'frame', None)
    if callable(getter):
        try:
            frame = getter()
        except CloseToModelError:
            raise
        except Exception as exc:
            raise CloseToModelError(MSG_NO_POSITION.format(ident=ident)) from exc
    named = type(item).__name__ == 'NamedEdge'
    if named and frame is not None:
        kind = str(getattr(frame, 'kind', '') or kind)
        center = _xyz(getattr(frame, 'point', None))
        axis = _xyz(getattr(frame, 'axis', None))
        radius = getattr(frame, 'radius', None)
    else:
        center = _xyz(getattr(item, 'center', None))
        axis = _xyz(getattr(item, 'axis', None))
        radius = getattr(item, 'radius', None)
        if frame is not None:
            kind = str(getattr(frame, 'kind', '') or kind)
            center = center or _xyz(getattr(frame, 'point', None))
            axis = axis or _xyz(getattr(frame, 'axis', None))
            if radius is None:
                radius = getattr(frame, 'radius', None)
    start, end, mid = _edge_points(item)
    planar = bool(getattr(item, 'planar', True))
    closed = bool(getattr(item, 'closed', False))
    if start is not None and end is not None and _span3(start, end) < _MIN_LENGTH_M:
        closed = True
    return {
        'identifier': ident,
        'kind': kind,
        'start': start,
        'end': end,
        'midpoint': mid,
        'center': center,
        'axis': axis,
        'radius': radius,
        'planar': planar,
        'closed': closed,
    }


def _edge_points(item):
    scale = _MM_TO_M if type(item).__name__ == 'NamedEdge' else 1.0
    return (
        _scaled_xyz(getattr(item, 'start', None), scale),
        _scaled_xyz(getattr(item, 'end', None), scale),
        _scaled_xyz(getattr(item, 'midpoint', None), scale),
    )


def _scaled_xyz(point, scale) -> tuple | None:
    triple = _xyz(point)
    if triple is None:
        return None
    return (triple[0] * scale, triple[1] * scale, triple[2] * scale)


def _xyz(point) -> tuple | None:
    if point is None:
        return None
    try:
        triple = (float(point[0]), float(point[1]), float(point[2]))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in triple):
        return None
    return triple


def _sketch_frame(sketch):
    plane_ref = getattr(sketch, '_plane_ref', None)
    frame = getattr(plane_ref, 'frame', None)
    if frame is not None:
        return frame
    return sketch_plane_frame(getattr(sketch, 'plane', None))


def _project_source(source, frame) -> dict:
    ident = source['identifier']
    if not source['planar']:
        raise CloseToModelError(MSG_NOT_PLANAR.format(ident=ident))
    kind = source['kind']
    if kind not in ('line', 'circle', 'arc'):
        raise CloseToModelError(MSG_KIND.format(ident=ident))
    if kind == 'line':
        start = _world_to_uv(frame, source['start'])
        end = _world_to_uv(frame, source['end'])
        if start is None or end is None:
            raise CloseToModelError(MSG_NO_POSITION.format(ident=ident))
        if _span(start, end) < _MIN_LENGTH_M:
            raise CloseToModelError(MSG_POINT.format(ident=ident))
        return {'kind': 'line', 'identifier': ident, 'points': (start, end)}
    return _project_circle(source, frame)


def _project_circle(source, frame) -> dict:
    ident = source['identifier']
    center = source['center']
    axis = source['axis']
    try:
        radius = float(source['radius'])
    except (TypeError, ValueError):
        radius = 0.0
    if center is None or axis is None or radius < _MIN_LENGTH_M:
        raise CloseToModelError(MSG_NO_POSITION.format(ident=ident))
    tilt = _axis_tilt_rad(axis, getattr(frame, 'normal', (0.0, 0.0, 1.0)))
    if tilt is None:
        raise CloseToModelError(MSG_NO_POSITION.format(ident=ident))
    if tilt > _ALIGN_RAD:
        raise CloseToModelError(MSG_KIND.format(ident=ident))
    cuv = _world_to_uv(frame, center)
    if cuv is None:
        raise CloseToModelError(MSG_NO_POSITION.format(ident=ident))
    if source['closed']:
        return {
            'kind': 'circle', 'identifier': ident,
            'points': (cuv,), 'radius': radius,
        }
    suv = _world_to_uv(frame, source['start'])
    euv = _world_to_uv(frame, source['end'])
    muv = _world_to_uv(frame, source['midpoint']) if source['midpoint'] else None
    if suv is None or euv is None:
        raise CloseToModelError(MSG_NO_POSITION.format(ident=ident))
    start_angle = math.atan2(suv[1] - cuv[1], suv[0] - cuv[0])
    end_angle = math.atan2(euv[1] - cuv[1], euv[0] - cuv[0])
    sweep = _sweep_through(start_angle, end_angle, cuv, muv)
    if sweep is None or abs(sweep) < _MIN_SWEEP_RAD:
        raise CloseToModelError(MSG_POINT.format(ident=ident))
    if abs(abs(sweep) - _TWO_PI) < _MIN_SWEEP_RAD:
        return {
            'kind': 'circle', 'identifier': ident,
            'points': (cuv,), 'radius': radius,
        }
    return {
        'kind': 'arc', 'identifier': ident, 'points': (cuv,),
        'radius': radius, 'start_angle': start_angle, 'sweep_angle': sweep,
    }


def _world_to_uv(frame, xyz):
    point = _xyz(xyz)
    if point is None:
        return None
    if frame is None:
        return (point[0], point[1])
    origin = getattr(frame, 'origin', (0.0, 0.0, 0.0))
    ax_x = getattr(frame, 'ax_x', (1.0, 0.0, 0.0))
    ax_y = getattr(frame, 'ax_y', (0.0, 1.0, 0.0))
    rel = (
        point[0] - float(origin[0]),
        point[1] - float(origin[1]),
        point[2] - float(origin[2]),
    )
    return (_dot(rel, ax_x), _dot(rel, ax_y))


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _unit3(vec):
    length = math.sqrt(
        float(vec[0]) ** 2 + float(vec[1]) ** 2 + float(vec[2]) ** 2)
    if length < _MIN_LENGTH_M:
        return None
    return (float(vec[0]) / length, float(vec[1]) / length, float(vec[2]) / length)


def _axis_tilt_rad(axis, normal):
    a = _unit3(axis)
    n = _unit3(normal)
    if a is None or n is None:
        return None
    align = min(1.0, abs(_dot(a, n)))
    return math.acos(align)


def _span(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def _span3(a, b) -> float:
    return math.sqrt(
        (float(a[0]) - float(b[0])) ** 2
        + (float(a[1]) - float(b[1])) ** 2
        + (float(a[2]) - float(b[2])) ** 2)


def _sweep_through(start, end, center, mid_uv):
    ccw = end - start
    while ccw <= 0.0:
        ccw += _TWO_PI
    while ccw > _TWO_PI:
        ccw -= _TWO_PI
    cw = ccw - _TWO_PI
    if mid_uv is None:
        return ccw if ccw <= math.pi else cw
    mid = math.atan2(mid_uv[1] - center[1], mid_uv[0] - center[0])
    delta = mid - start
    while delta < 0.0:
        delta += _TWO_PI
    while delta >= _TWO_PI:
        delta -= _TWO_PI
    return ccw if delta <= ccw + 1e-12 else cw


def _add_projected(sketch, item) -> list:
    added = []
    kind = item['kind']
    if kind == 'line':
        start, end = item['points']
        a, made_a = _point_at(sketch, start)
        b, made_b = _point_at(sketch, end)
        added.extend([p for p in (made_a, made_b) if p is not None])
        added.append(sketch.line(a, b))
        return added
    if kind == 'circle':
        center, made = _point_at(sketch, item['points'][0])
        if made is not None:
            added.append(made)
        added.append(sketch.circle(center, Q_(float(item['radius']), meter)))
        return added
    center, made = _point_at(sketch, item['points'][0])
    if made is not None:
        added.append(made)
    added.append(sketch.arc(
        center,
        Q_(float(item['radius']), meter),
        Q_(float(item['start_angle']), radian),
        Q_(float(item['sweep_angle']), radian),
    ))
    return added


def _point_at(sketch, uv):
    matches = []
    origin = None
    is_origin = getattr(sketch, 'is_origin', None)
    for point in (getattr(sketch, '_points', None) or {}).values():
        if _span((float(point.x), float(point.y)), uv) > _JOIN_M:
            continue
        if callable(is_origin) and is_origin(point):
            origin = point
            continue
        matches.append(point)
    if len(matches) > 1:
        raise CloseToModelError(MSG_AMBIGUOUS)
    if len(matches) == 1:
        return matches[0], None
    if origin is not None:
        return origin, None
    created = sketch.point(Q_(float(uv[0]), meter), Q_(float(uv[1]), meter))
    return created, created


def _closed_loop_count(sketch) -> int:
    from kenforma.export.sketch_loops import _collect_loops
    loops, _open, _branch, _zeros, _duplicates = _collect_loops(sketch)
    return len(loops)


def _dangling_uvs(sketch) -> list:
    skip = _construction_ids(sketch)
    ends = []
    for line in (getattr(sketch, '_lines', None) or {}).values():
        if id(line) in skip:
            continue
        start, end = line.start, line.end
        ends.append((float(start.x), float(start.y)))
        ends.append((float(end.x), float(end.y)))
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        if id(arc) in skip:
            continue
        start, end = arc.start_point, arc.end_point
        ends.append((float(start.x), float(start.y)))
        ends.append((float(end.x), float(end.y)))
    clusters = []
    for x, y in ends:
        for index, (cx, cy, count) in enumerate(clusters):
            if math.hypot(x - cx, y - cy) <= _CHAIN_TOL_M:
                clusters[index] = (cx, cy, count + 1)
                break
        else:
            clusters.append((x, y, 1))
    return [(x, y) for x, y, count in clusters if count == 1]


def _construction_ids(sketch) -> set:
    found = set()
    for item in (getattr(sketch, '_constructions', None) or {}).values():
        underlying = getattr(item, 'underlying', None)
        if underlying is not None:
            found.add(id(underlying))
    return found


def _still_dangling(point, after) -> bool:
    return any(_span(point, other) <= _CHAIN_TOL_M for other in after)


def _projected_endpoints(item) -> list:
    if item['kind'] == 'line':
        return list(item['points'])
    if item['kind'] == 'circle':
        return []
    center = item['points'][0]
    radius = float(item['radius'])
    start = float(item['start_angle'])
    end = start + float(item['sweep_angle'])
    return [
        (center[0] + radius * math.cos(start),
         center[1] + radius * math.sin(start)),
        (center[0] + radius * math.cos(end),
         center[1] + radius * math.sin(end)),
    ]


def _touches_open_chain(projected, dangling) -> bool:
    for item in projected:
        for uv in _projected_endpoints(item):
            if any(_span(uv, point) <= _JOIN_M for point in dangling):
                return True
    return False


def _added_in_a_closed_loop(sketch, added) -> bool:
    from kenforma.export.sketch_loops import _collect_loops
    names = set()
    for item in added:
        kind = type(item).__name__
        if kind not in ('SketchLine', 'SketchArc', 'SketchCircle'):
            continue
        name = getattr(item, 'name', None)
        if name:
            names.add(str(name))
    if not names:
        return False
    loops, _open, _branch, _zeros, _duplicates = _collect_loops(sketch)
    for loop in loops:
        loop_names = {
            part.strip() for part in str(loop.label).split(',') if part.strip()
        }
        if names <= loop_names:
            return True
    return False


def _projected_matches_sketch(sketch, projected) -> bool:
    for item in projected:
        if item['kind'] == 'line' and not _has_line(sketch, item['points']):
            return False
        if item['kind'] == 'circle' and not _has_circle(
                sketch, item['points'][0], item['radius']):
            return False
        if item['kind'] == 'arc' and not _has_arc(sketch, item):
            return False
    return True


def _has_line(sketch, points) -> bool:
    start, end = points
    for line in (getattr(sketch, '_lines', None) or {}).values():
        a = (float(line.start.x), float(line.start.y))
        b = (float(line.end.x), float(line.end.y))
        if ((_span(a, start) <= _JOIN_M and _span(b, end) <= _JOIN_M)
                or (_span(a, end) <= _JOIN_M and _span(b, start) <= _JOIN_M)):
            return True
    return False


def _has_circle(sketch, center, radius) -> bool:
    try:
        radius = float(radius)
    except (TypeError, ValueError):
        return False
    for circle in (getattr(sketch, '_circles', None) or {}).values():
        cuv = (float(circle.center.x), float(circle.center.y))
        if _span(cuv, center) <= _JOIN_M and abs(float(circle.radius) - radius) <= _JOIN_M:
            return True
    return False


def _has_arc(sketch, item) -> bool:
    center = item['points'][0]
    try:
        radius = float(item['radius'])
        start = float(item['start_angle'])
        sweep = float(item['sweep_angle'])
    except (TypeError, ValueError, KeyError):
        return False
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        cuv = (float(arc.center.x), float(arc.center.y))
        if _span(cuv, center) > _JOIN_M:
            continue
        if abs(float(arc.radius) - radius) > _JOIN_M:
            continue
        if abs(float(arc.start_angle) - start) > 1e-9:
            continue
        if abs(float(arc.sweep_angle) - sweep) > 1e-9:
            continue
        return True
    return False


def _rollback(sketch, added, counters=None) -> None:
    stores = (
        getattr(sketch, '_lines', None),
        getattr(sketch, '_arcs', None),
        getattr(sketch, '_circles', None),
        getattr(sketch, '_points', None),
    )
    entities = getattr(sketch, '_entities', None)
    for item in added:
        _release_registry(item)
        name = getattr(item, 'name', None)
        for store in stores:
            if store is not None and name in store:
                store.pop(name, None)
        if entities is not None:
            try:
                entities.remove(item)
            except ValueError:
                pass
    if counters is not None:
        sketch._counters = dict(counters)
    sketch._close_to_model_edges = []
    sketch._close_to_model_validated = False


def _release_registry(item) -> None:
    registry = getattr(item, '_registry', None)
    store = getattr(registry, '_registry', None)
    if not isinstance(store, dict):
        return
    name = getattr(item, 'name', None)
    ent_type = getattr(item, 'entity_type', None)
    if name is None or ent_type is None:
        return
    store.pop((name, ent_type), None)
