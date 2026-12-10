"""
kenforma.sketch._convert
========================
Project a model edge into a sketch (Convert Entities).

``sk.convert(source, live=False)`` (the default) writes fixed
geometry — the same line / arc / circle a hand-built sketch would
carry. ``to_dict`` and the geometry hash stay byte-identical to that
form.

``sk.convert(source, live=True)`` also persists the source identifier.
``Sketch.to_dict`` then writes ``convert_format`` and each live entity
gains ``convert_source`` / ``live``. Old dumps omit those keys and
load unchanged. On rebuild a live entity re-derives from the current
source edge; a missing source raises :class:`ConvertError` with
:data:`LIVE_CONVERT_SOURCE_MISSING` rather than keeping stale
geometry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.units import meter


#: Written on :meth:`kenforma.sketch.Sketch.to_dict` only when the
#: dump carries a live convert. Missing is the pre-live form.
SKETCH_CONVERT_FORMAT = 1

#: Exact refusal when a live convert cannot re-derive its source.
LIVE_CONVERT_SOURCE_MISSING = (
    "Cannot convert '{ident}': the source edge is missing."
)

#: Max tilt from parallel or from edge-on, matching the UI convert.
_ALIGN_RAD = 1e-6
_MIN_LENGTH_M = 1e-12
_MIN_SWEEP_RAD = 1e-12
_TWO_PI = 2.0 * math.pi
_MM_TO_M = 1e-3


class ConvertError(ValueError):
    """A convert source could not be projected or re-derived."""


@dataclass(frozen=True)
class ConvertSource:
    """A model edge the kernel can project, in SI metres.

    Tests construct these without OCC. A :class:`NamedEdge` is
    reduced to the same fields when a bound curve is available.
    """

    identifier: str
    kind: str
    start: tuple
    end: tuple
    midpoint: Optional[tuple] = None
    center: Optional[tuple] = None
    axis: Optional[tuple] = None
    radius: Optional[float] = None
    planar: bool = True
    closed: bool = False


def convert_fields(entity) -> dict:
    """Optional live-convert keys. Empty when ``live`` is not set."""
    if not getattr(entity, 'convert_live', False):
        return {}
    source = getattr(entity, 'convert_source', None)
    if not source:
        return {}
    return {'convert_source': str(source), 'live': True}


def mark_live_convert(entity, identifier: str) -> None:
    entity.convert_source = str(identifier)
    entity.convert_live = True


def apply_convert_fields(entity, payload) -> None:
    if not isinstance(payload, dict):
        return
    if payload.get('live') and payload.get('convert_source'):
        mark_live_convert(entity, payload['convert_source'])


def live_convert_entities(sketch) -> list:
    return [
        entity for entity in getattr(sketch, '_entities', ()) or ()
        if getattr(entity, 'convert_live', False)
        and getattr(entity, 'convert_source', None)
    ]


def source_identifier(source) -> str:
    if isinstance(source, str):
        ident = source.strip()
    else:
        ident = str(getattr(source, 'identifier', '') or '').strip()
    if not ident:
        raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=''))
    return ident


def as_convert_source(source) -> ConvertSource:
    """Normalize a NamedEdge, ConvertSource, or curve-like object."""
    if isinstance(source, ConvertSource):
        return source
    if isinstance(source, str):
        raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=source))
    ident = source_identifier(source)
    kind = str(getattr(source, 'kind', '') or '')
    start = _xyz(getattr(source, 'start', None))
    end = _xyz(getattr(source, 'end', None))
    if kind in ('line', 'circle', 'arc') and start is not None and end is not None:
        return ConvertSource(
            identifier=ident,
            kind=kind,
            start=start,
            end=end,
            midpoint=_xyz(getattr(source, 'midpoint', None)),
            center=_xyz(getattr(source, 'center', None)),
            axis=_xyz(getattr(source, 'axis', None)),
            radius=_as_float(getattr(source, 'radius', None)),
            planar=bool(getattr(source, 'planar', True)),
            closed=bool(getattr(source, 'closed', False)),
        )
    frame = _edge_frame(source)
    if frame is not None:
        return _source_from_named_edge(source, ident, frame)
    raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident))


def resolve_convert_source(part, ident: str) -> ConvertSource:
    """Re-derive a live source. Missing is the exact refusal."""
    ident = str(ident or '')
    hook = getattr(part, 'resolve_convert_source', None) if part is not None else None
    if callable(hook):
        found = hook(ident)
        if found is None:
            raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident))
        if isinstance(found, ConvertSource):
            return found
        return as_convert_source(found)
    if part is None:
        raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident))
    try:
        edge = part.named_edge(ident)
    except Exception:
        raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident)) from None
    if edge is None:
        raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident))
    try:
        return as_convert_source(edge)
    except ConvertError:
        raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident)) from None


def project_source(source: ConvertSource, sketch) -> dict:
    """Project ``source`` onto ``sketch``'s plane. Values are SI metres."""
    if not bool(getattr(source, 'planar', True)):
        raise ConvertError(
            f"Cannot convert '{source.identifier}': the edge is not planar.")
    frame = _sketch_frame(sketch)
    if frame is None:
        raise ConvertError(
            f"Cannot convert '{source.identifier}': "
            'the sketch plane is not available.')
    kind = str(source.kind or '')
    if kind == 'line':
        return _project_line(source, frame)
    if kind in ('circle', 'arc'):
        return _project_circle(source, frame)
    raise ConvertError(
        f"Cannot convert '{source.identifier}': "
        'the edge is not a line or circular arc.')


def apply_projected(entity, projected: dict) -> None:
    """Move an existing converted entity onto ``projected`` (SI metres)."""
    kind = projected['kind']
    if kind == 'line':
        start, end = projected['points']
        _set_xy(entity.start, start)
        _set_xy(entity.end, end)
        return
    center = projected['points'][0]
    _set_xy(entity.center, center)
    entity._radius_si = float(projected['radius'])
    if kind == 'arc' and hasattr(entity, '_set_angles'):
        entity._set_angles(
            float(projected['start_angle']),
            float(projected['sweep_angle']),
        )


def owning_part(sketch, part=None):
    """The part a sketch convert can resolve against, if any."""
    if part is not None:
        return part
    direct = getattr(sketch, '_part', None)
    if direct is not None:
        return direct
    ref = getattr(sketch, '_part_ref', None)
    if callable(ref):
        return ref()
    return None


def rebuild_live_converts(sketch, part=None) -> None:
    """Re-derive every live converted entity. Missing source refuses."""
    host = owning_part(sketch, part)
    for entity in live_convert_entities(sketch):
        ident = str(entity.convert_source)
        source = resolve_convert_source(host, ident)
        apply_projected(entity, project_source(source, sketch))


def convert_into_sketch(sketch, source, *, live: bool = False, name=None):
    """Create the projected entity on ``sketch``. Returns that entity."""
    ident = source_identifier(source)
    if isinstance(source, str):
        curve = resolve_convert_source(owning_part(sketch), ident)
    else:
        try:
            curve = as_convert_source(source)
        except ConvertError:
            curve = resolve_convert_source(owning_part(sketch), ident)
    projected = project_source(curve, sketch)
    entity = _mint_entity(sketch, projected, name)
    if live:
        mark_live_convert(entity, ident)
    return entity


def _require_convert_format(payload) -> None:
    """Refuse a dump whose ``convert_format`` is newer than this reader."""
    raw_format = payload.get('convert_format')
    if raw_format is None:
        return
    try:
        needed = int(raw_format)
    except (TypeError, ValueError) as exc:
        raise ConvertError(
            f'convert_format {raw_format!r} is not an integer.') from exc
    if needed > SKETCH_CONVERT_FORMAT:
        raise ConvertError(
            f'this reader is convert_format {SKETCH_CONVERT_FORMAT}; '
            f'the file requires convert_format {needed}.')


def _apply_convert_fields_from_payload(sketch, payload) -> None:
    by_name = {
        entity.name: entity
        for entity in getattr(sketch, '_entities', ()) or ()
    }
    for rec in payload.get('entities') or ():
        if not isinstance(rec, dict):
            continue
        entity = by_name.get(rec.get('name'))
        if entity is not None:
            apply_convert_fields(entity, rec)


def sketch_from_dict(payload, *, units=None, registry=None, part=None, root=None):
    """Rebuild a :class:`Sketch` from :meth:`Sketch.to_dict`.

    A dump without ``convert_format`` / ``live`` is the pre-live form
    and loads as fixed geometry. ``convert_format`` newer than
    :data:`SKETCH_CONVERT_FORMAT` is refused. Geometry, blocks, and
    pictures load through the main sketch dump path.
    """
    from kenforma.sketch._blocks import sketch_from_dict as _load_sketch

    if isinstance(payload, dict):
        _require_convert_format(payload)
    sketch = _load_sketch(payload, units=units, registry=registry, root=root)
    if part is not None:
        sketch._part = part
    if isinstance(payload, dict):
        _apply_convert_fields_from_payload(sketch, payload)
    return sketch


def _mint_entity(sketch, projected, name):
    from kenforma.units import Q_, radian

    kind = projected['kind']
    if kind == 'line':
        start_uv, end_uv = projected['points']
        start = sketch.point(
            Q_(start_uv[0], meter), Q_(start_uv[1], meter))
        end = sketch.point(
            Q_(end_uv[0], meter), Q_(end_uv[1], meter))
        entity = sketch.line(start, end, name=name)
        sketch.constrain(sketch.fixed_point(start), sketch.fixed_point(end))
        return entity
    center_uv = projected['points'][0]
    center = sketch.point(
        Q_(center_uv[0], meter), Q_(center_uv[1], meter))
    radius = Q_(float(projected['radius']), meter)
    sketch.constrain(sketch.fixed_point(center))
    if kind == 'circle':
        entity = sketch.circle(center, radius, name=name)
        sketch.constrain(sketch.radius(entity) == radius)
        return entity
    entity = sketch.arc(
        center, radius,
        Q_(float(projected['start_angle']), radian),
        Q_(float(projected['sweep_angle']), radian),
        name=name,
    )
    sketch.constrain(
        sketch.radius(entity) == radius,
        sketch.start_angle(entity) == Q_(
            float(projected['start_angle']), radian),
        sketch.sweep_angle(entity) == Q_(
            float(projected['sweep_angle']), radian),
    )
    return entity


def _sketch_frame(sketch):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    plane = getattr(sketch, '_plane_obj', None) or getattr(sketch, '_plane', None)
    return sketch_plane_frame(plane)


def _edge_frame(edge):
    getter = getattr(edge, 'frame', None)
    if callable(getter):
        try:
            return getter()
        except Exception:
            return None
    return None


def _source_from_named_edge(edge, ident: str, frame) -> ConvertSource:
    kind = str(getattr(frame, 'kind', '') or '')
    start = _mm_to_m(getattr(edge, 'start', None))
    end = _mm_to_m(getattr(edge, 'end', None))
    if kind == 'line':
        if start is None or end is None:
            raise ConvertError(LIVE_CONVERT_SOURCE_MISSING.format(ident=ident))
        return ConvertSource(ident, 'line', start, end, planar=True)
    if kind == 'circle':
        mid = _mm_to_m(getattr(edge, 'midpoint', None))
        center = _xyz(getattr(frame, 'point', None))
        axis = _xyz(getattr(frame, 'axis', None))
        radius = _as_float(getattr(frame, 'radius', None))
        closed = (
            start is not None and end is not None
            and _span3(start, end) < _MIN_LENGTH_M)
        return ConvertSource(
            ident, 'circle', start or center, end or center,
            midpoint=mid, center=center, axis=axis, radius=radius,
            planar=True, closed=closed)
    raise ConvertError(
        f"Cannot convert '{ident}': the edge is not a line or circular arc.")


def _project_line(source: ConvertSource, frame) -> dict:
    start = _world_to_uv(frame, source.start)
    end = _world_to_uv(frame, source.end)
    ident = source.identifier
    if start is None or end is None:
        raise ConvertError(
            f"Cannot convert '{ident}': the edge has no position to project.")
    if _span(start, end) < _MIN_LENGTH_M:
        raise ConvertError(
            f"Cannot convert '{ident}': the edge projects to a point.")
    return {'kind': 'line', 'identifier': ident, 'points': (start, end)}


def _project_circle(source: ConvertSource, frame) -> dict:
    ident = source.identifier
    center = _xyz(source.center)
    axis = _xyz(source.axis)
    radius = _as_float(source.radius) or 0.0
    if center is None or axis is None or radius < _MIN_LENGTH_M:
        raise ConvertError(
            f"Cannot convert '{ident}': "
            'the circular edge has no centre or radius.')
    tilt = _axis_tilt_rad(axis, frame.normal)
    if tilt is None:
        raise ConvertError(
            f"Cannot convert '{ident}': "
            'the circular edge has no centre or radius.')
    if tilt > _ALIGN_RAD:
        raise ConvertError(
            f"Cannot convert '{ident}': "
            'the circular edge projects to an ellipse, not a circle.')
    cuv = _world_to_uv(frame, center)
    if cuv is None:
        raise ConvertError(
            f"Cannot convert '{ident}': the edge has no position to project.")
    closed = bool(source.closed)
    start = _xyz(source.start)
    end = _xyz(source.end)
    if start is not None and end is not None and not closed:
        if _span3(start, end) < _MIN_LENGTH_M:
            closed = True
    if closed:
        return {
            'kind': 'circle', 'identifier': ident,
            'points': (cuv,), 'radius': radius,
        }
    suv = _world_to_uv(frame, source.start)
    euv = _world_to_uv(frame, source.end)
    muv = _world_to_uv(frame, source.midpoint) if source.midpoint else None
    if suv is None or euv is None or muv is None:
        raise ConvertError(
            f"Cannot convert '{ident}': the arc has no position to project.")
    start_angle = math.atan2(suv[1] - cuv[1], suv[0] - cuv[0])
    end_angle = math.atan2(euv[1] - cuv[1], euv[0] - cuv[0])
    sweep = _sweep_through(start_angle, end_angle, cuv, muv)
    if sweep is None or abs(sweep) < _MIN_SWEEP_RAD:
        raise ConvertError(
            f"Cannot convert '{ident}': the arc projects to a point.")
    return {
        'kind': 'arc', 'identifier': ident,
        'points': (cuv,), 'radius': radius,
        'start_angle': start_angle, 'sweep_angle': sweep,
    }


def _sweep_through(start: float, end: float, center, mid_uv):
    ccw = end - start
    while ccw <= 0.0:
        ccw += _TWO_PI
    while ccw > _TWO_PI:
        ccw -= _TWO_PI
    cw = ccw - _TWO_PI
    if mid_uv is None:
        return None
    mid = math.atan2(mid_uv[1] - center[1], mid_uv[0] - center[0])
    delta = mid - start
    while delta < 0.0:
        delta += _TWO_PI
    while delta >= _TWO_PI:
        delta -= _TWO_PI
    return ccw if delta <= ccw + 1e-12 else cw


def _axis_tilt_rad(axis, normal):
    a = _unit3(axis)
    n = _unit3(normal)
    if a is None or n is None:
        return None
    align = min(1.0, abs(_dot(a, n)))
    return math.acos(align)


def _world_to_uv(frame, xyz):
    point = _xyz(xyz)
    if point is None:
        return None
    rel = (
        point[0] - float(frame.origin[0]),
        point[1] - float(frame.origin[1]),
        point[2] - float(frame.origin[2]),
    )
    return (_dot(rel, frame.ax_x), _dot(rel, frame.ax_y))


def _set_xy(point, uv) -> None:
    point._x_si = float(uv[0])
    point._y_si = float(uv[1])


def _xyz(point):
    if point is None:
        return None
    try:
        triple = (float(point[0]), float(point[1]), float(point[2]))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in triple):
        return None
    return triple


def _mm_to_m(point):
    triple = _xyz(point)
    if triple is None:
        return None
    return (triple[0] * _MM_TO_M, triple[1] * _MM_TO_M, triple[2] * _MM_TO_M)


def _as_float(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _unit3(vec):
    length = math.sqrt(
        float(vec[0]) ** 2 + float(vec[1]) ** 2 + float(vec[2]) ** 2)
    if length < _MIN_LENGTH_M:
        return None
    return (float(vec[0]) / length, float(vec[1]) / length, float(vec[2]) / length)


def _span(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def _span3(a, b) -> float:
    return math.sqrt(
        (float(a[0]) - float(b[0])) ** 2
        + (float(a[1]) - float(b[1])) ** 2
        + (float(a[2]) - float(b[2])) ** 2)
