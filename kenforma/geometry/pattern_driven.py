"""
kenforma.geometry.pattern_driven
================================
Curve-driven, sketch-driven, and fill-pattern stations.

One definition of instance count and placement so authoring, face
naming, and the STEP evaluator cannot disagree about how many copies
there are or where they sit. Units are SI metres. No OpenCASCADE.

Instance 0 is the identity (the seed stays). Remaining instances are
translated by ``P_i − P_0``. ``align='tangent'`` on a curve pattern
also rotates about ``P_0`` so ``T_0`` maps onto ``T_i``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.sweep_path import POINT_GAP_M, helix_length, helix_point


# ── Exact refusals ────────────────────────────────────────────────────────────

COUNT_LT_2 = 'Part.pattern_curve(count=...) needs count >= 2.'
NOT_A_CURVE = 'Part.pattern_curve(curve=...) is not a curve.'
CURVE_TOO_SHORT = 'Part.pattern_curve(curve=...) is too short.'
NO_SKETCH_POINTS = 'Part.pattern_sketch: no sketch points.'
NO_FILL_POINTS = 'Part.pattern_fill: no fill points.'
FILL_SPACING = 'Part.pattern_fill(spacing=...) must be a positive length.'
ALIGN_VALUE = (
    "Part.pattern_curve(align=...) must be 'none' or 'tangent', "
    "got {value!r}."
)

DRIVEN_PATTERN_KINDS = frozenset({
    'pattern_curve', 'pattern_sketch', 'pattern_fill',
})

PATTERN_CHAIN_KINDS = frozenset({
    'pattern_linear', 'pattern_circular',
    'pattern_curve', 'pattern_sketch', 'pattern_fill',
})

_ALIGN = frozenset({'none', 'tangent'})


def unknown_feature(method: str, name: object) -> str:
    return f'Part.{method}: feature {name!r} was not found.'


def align_refusal(value) -> str:
    return ALIGN_VALUE.format(value=value)


# ── Stations ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class PatternStation:
    """One instance station in world SI metres."""

    point: tuple[float, float, float]
    tangent: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class PatternPlacement:
    """Rigid copy of the seed: translate by ``translation_si``.

    When ``axis`` is set, rotate about ``origin_si`` by ``angle``
    radians first so a tangent-aligned copy follows the curve.
    """

    translation_si: tuple[float, float, float]
    origin_si: tuple[float, float, float]
    axis: Optional[tuple[float, float, float]]
    angle: float


def require_count(count) -> int:
    """``count >= 2``. Exact ``COUNT_LT_2`` otherwise."""
    if isinstance(count, bool) or not isinstance(count, (int, float)):
        raise ValueError(COUNT_LT_2)
    try:
        n = int(count)
    except (TypeError, ValueError):
        raise ValueError(COUNT_LT_2) from None
    if n != count or n < 2:
        raise ValueError(COUNT_LT_2)
    return n


def require_align(align) -> str:
    text = 'none' if align is None else str(align)
    if text not in _ALIGN:
        raise ValueError(align_refusal(align))
    return text


def require_spacing_si(spacing_si) -> float:
    try:
        value = float(spacing_si)
    except (TypeError, ValueError):
        raise ValueError(FILL_SPACING) from None
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(FILL_SPACING)
    return value


def driven_pattern_count(node) -> int:
    """Instance count stored on the node (authoring writes it)."""
    raw = (getattr(node, 'params', None) or {}).get('count')
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def driven_pattern_stations(part, node) -> list[PatternStation]:
    """Live stations for a driven-pattern node."""
    params = getattr(node, 'params', None) or {}
    kind = getattr(node, 'kind', None)
    if kind == 'pattern_curve':
        return curve_stations(
            part,
            params.get('curve'),
            require_count(params.get('count')),
            entity=params.get('entity'),
        )
    if kind == 'pattern_sketch':
        stored = params.get('points_si')
        if stored:
            points = [_as_point3(row) for row in stored]
            if len(points) < 2:
                raise ValueError(NO_SKETCH_POINTS)
            return [PatternStation(p) for p in points]
        return sketch_point_stations(
            part,
            params.get('sketch'),
            params.get('points'),
        )
    if kind == 'pattern_fill':
        return fill_stations(
            part,
            params.get('sketch'),
            require_spacing_si(params.get('spacing_si')),
        )
    raise ValueError(NOT_A_CURVE)


def driven_pattern_placements(part, node) -> list[PatternPlacement]:
    """Identity first, then one placement per remaining station."""
    stations = driven_pattern_stations(part, node)
    if len(stations) < 2:
        if getattr(node, 'kind', None) == 'pattern_curve':
            raise ValueError(COUNT_LT_2)
        if getattr(node, 'kind', None) == 'pattern_fill':
            raise ValueError(NO_FILL_POINTS)
        raise ValueError(NO_SKETCH_POINTS)
    align = 'none'
    if getattr(node, 'kind', None) == 'pattern_curve':
        align = require_align((node.params or {}).get('align') or 'none')
    return placements_from_stations(stations, align=align)


def placements_from_stations(stations, *, align: str = 'none'
                             ) -> list[PatternPlacement]:
    origin = stations[0].point
    t0 = stations[0].tangent
    out = []
    for i, station in enumerate(stations):
        translation = (
            station.point[0] - origin[0],
            station.point[1] - origin[1],
            station.point[2] - origin[2],
        )
        axis = None
        angle = 0.0
        if align == 'tangent' and i:
            axis, angle = rotation_from_to(t0, station.tangent)
        out.append(PatternPlacement(
            translation_si=translation,
            origin_si=origin,
            axis=axis,
            angle=angle,
        ))
    return out


def rotation_from_to(a, b):
    """Axis and radian angle taking unit ``a`` onto unit ``b``.

    Parallel vectors return ``(None, 0)``. Anti-parallel returns a
    perpendicular axis and ``π``.
    """
    ua = _unit(a)
    ub = _unit(b)
    if ua is None or ub is None:
        return None, 0.0
    cross = (
        ua[1] * ub[2] - ua[2] * ub[1],
        ua[2] * ub[0] - ua[0] * ub[2],
        ua[0] * ub[1] - ua[1] * ub[0],
    )
    mag = math.sqrt(cross[0] ** 2 + cross[1] ** 2 + cross[2] ** 2)
    dot = ua[0] * ub[0] + ua[1] * ub[1] + ua[2] * ub[2]
    if mag <= 1e-12:
        if dot >= 0.0:
            return None, 0.0
        axis = _perpendicular(ua)
        return axis, math.pi
    return (cross[0] / mag, cross[1] / mag, cross[2] / mag), math.atan2(mag, dot)


# ── Curve ─────────────────────────────────────────────────────────────────────

def curve_stations(part, curve, count: int, *, entity=None
                   ) -> list[PatternStation]:
    """Equal-arc-length stations along ``curve``.

    Open curves include both ends (``count − 1`` steps). A closed
    curve divides by ``count`` so the last instance does not land on
    the seed.
    """
    count = require_count(count)
    resolved = resolve_curve(part, curve, entity=entity)
    stations = resolved.sample(count)
    _refuse_short(stations, count, resolved.closed)
    return stations


def resolve_curve(part, curve, *, entity=None):
    """A :class:`_ResolvedCurve` or an exact refusal."""
    if curve is None and entity is None:
        raise ValueError(NOT_A_CURVE)
    feature = _as_feature(part, curve)
    if feature is not None:
        kind = getattr(feature, 'kind', None)
        if kind == 'helix':
            return _HelixCurve(feature)
        if kind == 'polyline_path':
            return _PolylinePathCurve(feature)
        if kind == 'sketch':
            sketch = _unwrap_sketch((feature.params or {}).get('sketch'))
            geom = _sketch_curve_entity(sketch, entity)
            if geom is None:
                raise ValueError(NOT_A_CURVE)
            return _SketchGeomCurve(part, feature, sketch, geom)
        raise ValueError(NOT_A_CURVE)

    sketch = _as_sketch(part, curve)
    if sketch is not None:
        node = _sketch_node(part, sketch)
        geom = _sketch_curve_entity(sketch, entity)
        if geom is None:
            raise ValueError(NOT_A_CURVE)
        return _SketchGeomCurve(part, node, sketch, geom)

    home = find_entity_home(part, curve)
    if home is not None:
        node, sketch, _name, geom = home
        if geom is sketch:
            geom = _sketch_curve_entity(sketch, entity)
        if geom is not None and _is_curve_entity(geom):
            return _SketchGeomCurve(part, node, sketch, geom)
        raise ValueError(NOT_A_CURVE)

    if isinstance(curve, str):
        home = find_named_entity(part, curve)
        if home is not None:
            node, sketch, _name, geom = home
            if _is_curve_entity(geom):
                return _SketchGeomCurve(part, node, sketch, geom)
        node = _lookup_feature(part, curve)
        if node is None:
            raise ValueError(unknown_feature('pattern_curve', curve))
        return resolve_curve(part, node, entity=entity)

    raise ValueError(NOT_A_CURVE)


class _ResolvedCurve:
    closed = False

    def sample(self, count: int) -> list[PatternStation]:
        raise NotImplementedError


class _HelixCurve(_ResolvedCurve):
    """+Z helix at the origin. ``Part.helix`` stores no placement or axis."""

    def __init__(self, node):
        params = node.params or {}
        self.radius = float(params.get('radius_si') or 0.0)
        self.pitch = float(params.get('pitch_si') or 0.0)
        self.turns = float(params.get('turns') or 0.0)
        self.hand = params.get('hand') or 'right'
        self.end_radius = params.get('end_radius_si')

    def sample(self, count: int) -> list[PatternStation]:
        if self.end_radius is None:
            length = helix_length(self.radius, self.pitch, self.turns)
            if length <= POINT_GAP_M:
                raise ValueError(CURVE_TOO_SHORT)
            return self._sample_at_us([
                0.0 if count == 1 else i / (count - 1)
                for i in range(count)
            ])
        return self._sample_tapered(count)

    def _point_at(self, u: float) -> tuple[float, float, float]:
        theta = 2.0 * math.pi * self.turns * u
        if self.end_radius is None:
            return helix_point(self.radius, self.pitch, self.hand, theta)
        radius = self.radius + (float(self.end_radius) - self.radius) * u
        sign = 1.0 if self.hand == 'right' else -1.0
        return (
            radius * math.cos(theta),
            sign * radius * math.sin(theta),
            self.pitch * self.turns * u,
        )

    def _sample_at_us(self, us) -> list[PatternStation]:
        stations = []
        for u in us:
            theta = 2.0 * math.pi * self.turns * u
            stations.append(PatternStation(
                self._point_at(u),
                _helix_tangent(
                    self.radius, self.pitch, self.hand, theta,
                    end_radius=self.end_radius, turns=self.turns, u=u),
            ))
        return stations

    def _sample_tapered(self, count: int) -> list[PatternStation]:
        samples = max(256, int(abs(self.turns) * 64) + 1)
        us = [i / samples for i in range(samples + 1)]
        lengths = [0.0]
        prev = self._point_at(0.0)
        for u in us[1:]:
            point = self._point_at(u)
            lengths.append(lengths[-1] + math.dist(prev, point))
            prev = point
        total = lengths[-1]
        if total <= POINT_GAP_M:
            raise ValueError(CURVE_TOO_SHORT)
        last = count - 1
        targets = [
            0.0 if last == 0 else total * i / last
            for i in range(count)
        ]
        return self._sample_at_us(
            [_invert_arc_table(us, lengths, target) for target in targets])


class _PolylinePathCurve(_ResolvedCurve):
    def __init__(self, node):
        self.points = [
            _as_point3(row) for row in ((node.params or {}).get('points_si') or ())
        ]

    def sample(self, count: int) -> list[PatternStation]:
        return sample_polyline(self.points, count, closed=False)


class _SketchGeomCurve(_ResolvedCurve):
    def __init__(self, part, node, sketch, geom):
        self.part = part
        self.node = node
        self.sketch = sketch
        self.geom = geom
        self.plane = _sketch_plane(part, sketch, node)
        self.closed = _geom_is_closed(geom)

    def sample(self, count: int) -> list[PatternStation]:
        analytic = _analytic_circle_arc_uv(self.geom, count)
        if analytic is not None:
            return [
                PatternStation(
                    self._lift(u, v),
                    _lift_direction(self.plane, du, dv),
                )
                for u, v, du, dv in analytic
            ]
        uv_poly, closed = _geom_polyline_uv(self.geom)
        if not uv_poly:
            raise ValueError(NOT_A_CURVE)
        world = [self._lift(u, v) for u, v in uv_poly]
        return sample_polyline(world, count, closed=closed)

    def _lift(self, u, v):
        return _lift_uv(self.plane, u, v)


# ── Sketch points ─────────────────────────────────────────────────────────────

def sketch_point_stations(part, sketch_ref, point_names=None
                          ) -> list[PatternStation]:
    """World-SI stations at the named (or every user) sketch points."""
    sketch, plane = _resolve_sketch_and_plane(part, sketch_ref)
    if sketch is None:
        if isinstance(sketch_ref, str):
            node = _lookup_feature(part, sketch_ref)
            if node is None:
                raise ValueError(unknown_feature('pattern_sketch', sketch_ref))
        raise ValueError(NO_SKETCH_POINTS)
    names = list(point_names) if point_names else None
    points_uv = _collect_sketch_points(sketch, names)
    if len(points_uv) < 2:
        raise ValueError(NO_SKETCH_POINTS)
    return [PatternStation(_lift_uv(plane, u, v)) for u, v in points_uv]


def collect_author_points(part, sk_points):
    """``(sketch_name, point_names, points_si)`` for authoring storage."""
    if sk_points is None:
        raise ValueError(NO_SKETCH_POINTS)
    if _is_sequence(sk_points) and not _is_sketch_like(sk_points):
        return _author_point_sequence(part, sk_points)
    sketch, plane = _resolve_sketch_and_plane(part, sk_points)
    if sketch is None:
        if isinstance(sk_points, str):
            node = _lookup_feature(part, sk_points)
            if node is None:
                raise ValueError(unknown_feature('pattern_sketch', sk_points))
        raise ValueError(NO_SKETCH_POINTS)
    names, uv = _user_point_names_and_uv(sketch)
    if len(uv) < 2:
        raise ValueError(NO_SKETCH_POINTS)
    world = [_lift_uv(plane, u, v) for u, v in uv]
    return getattr(sketch, 'name', None), names, tuple(world)


# ── Fill ──────────────────────────────────────────────────────────────────────

def fill_stations(part, sketch_ref, spacing_si: float) -> list[PatternStation]:
    """Square grid of in-region points covering a closed sketch."""
    spacing_si = require_spacing_si(spacing_si)
    sketch, plane = _resolve_sketch_and_plane(part, sketch_ref)
    if sketch is None:
        if isinstance(sketch_ref, str):
            node = _lookup_feature(part, sketch_ref)
            if node is None:
                raise ValueError(unknown_feature('pattern_fill', sketch_ref))
        raise ValueError(NO_FILL_POINTS)
    loops = _fill_loops_uv(sketch)
    if not loops:
        raise ValueError(NO_FILL_POINTS)
    outer = max(loops, key=_polygon_area)
    if _polygon_area(outer) <= 0.0:
        raise ValueError(NO_FILL_POINTS)
    holes = [
        loop for loop in loops
        if loop is not outer and _loop_inside(loop, outer)
    ]
    xs = [p[0] for p in outer]
    ys = [p[1] for p in outer]
    lo_x, hi_x = min(xs), max(xs)
    lo_y, hi_y = min(ys), max(ys)
    grid = []
    for x in _grid_1d(lo_x, hi_x, spacing_si):
        for y in _grid_1d(lo_y, hi_y, spacing_si):
            if _point_in_fill(x, y, outer, holes):
                grid.append((x, y))
    if len(grid) < 2:
        raise ValueError(NO_FILL_POINTS)
    return [PatternStation(_lift_uv(plane, u, v)) for u, v in grid]


# ── Polyline sampling ─────────────────────────────────────────────────────────

def sample_polyline(points, count: int, *, closed: bool
                    ) -> list[PatternStation]:
    count = require_count(count)
    ring = [tuple(float(c) for c in p) for p in points]
    if len(ring) < 2:
        raise ValueError(NOT_A_CURVE)
    if closed and math.dist(ring[0], ring[-1]) > POINT_GAP_M:
        ring = ring + [ring[0]]
    elif closed:
        closed = True
    else:
        closed = False
    legs = []
    for start, end in zip(ring, ring[1:]):
        direction = (end[0] - start[0], end[1] - start[1], end[2] - start[2])
        length = math.dist(start, end)
        if length <= POINT_GAP_M:
            continue
        legs.append((start, direction, length))
    total = sum(leg[2] for leg in legs)
    if total <= POINT_GAP_M:
        raise ValueError(CURVE_TOO_SHORT)
    step = total / count if closed else total / (count - 1)
    if step <= POINT_GAP_M:
        raise ValueError(CURVE_TOO_SHORT)
    stations = []
    for i in range(count):
        target = (i * total / count) if closed else (i * total / (count - 1))
        if not closed and i == count - 1:
            target = total
        point, tangent = _walk_polyline(legs, target)
        stations.append(PatternStation(point, tangent))
    return stations


def _walk_polyline(legs, target: float):
    walked = 0.0
    last = legs[-1]
    for start, direction, length in legs:
        if walked + length >= target or (start, direction, length) is last:
            remain = max(0.0, min(length, target - walked))
            t = remain / length if length else 0.0
            point = (
                start[0] + direction[0] * t,
                start[1] + direction[1] * t,
                start[2] + direction[2] * t,
            )
            tangent = _unit(direction) or (1.0, 0.0, 0.0)
            return point, tangent
        walked += length
    start, direction, _length = last
    end = (start[0] + direction[0], start[1] + direction[1], start[2] + direction[2])
    return end, _unit(direction) or (1.0, 0.0, 0.0)


def _refuse_short(stations, count: int, closed: bool) -> None:
    if len(stations) < 2:
        raise ValueError(CURVE_TOO_SHORT)
    span = math.dist(stations[0].point, stations[-1].point)
    if not closed and span <= POINT_GAP_M and count > 2:
        # A closed-looking open sample still has length in the polyline
        # walk; a collapsed open curve does not.
        if all(math.dist(stations[0].point, s.point) <= POINT_GAP_M
               for s in stations):
            raise ValueError(CURVE_TOO_SHORT)


# ── Entity / sketch lookup ────────────────────────────────────────────────────

def find_entity_home(part, entity):
    """``(node, sketch, name, entity)`` when ``entity`` lives on a sketch."""
    if entity is None:
        return None
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = _unwrap_sketch((node.params or {}).get('sketch'))
        if sketch is None:
            continue
        if entity is sketch:
            return node, sketch, None, sketch
        found = _entity_in_sketch(sketch, entity)
        if found is not None:
            return node, sketch, found[0], found[1]
    return None


def find_named_entity(part, name: str):
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) != 'sketch':
            continue
        sketch = _unwrap_sketch((node.params or {}).get('sketch'))
        if sketch is None:
            continue
        found = _named_in_sketch(sketch, name)
        if found is not None:
            return node, sketch, found[0], found[1]
    return None


def _entity_in_sketch(sketch, entity):
    for store in _sketch_stores(sketch):
        for name, obj in store.items():
            if obj is entity:
                return name, obj
    return None


def _named_in_sketch(sketch, name: str):
    for store in _sketch_stores(sketch):
        if name in store:
            return name, store[name]
    return None


def _sketch_stores(sketch):
    return (
        getattr(sketch, '_lines', None) or {},
        getattr(sketch, '_arcs', None) or {},
        getattr(sketch, '_circles', None) or {},
        getattr(sketch, '_ellipses', None) or {},
        getattr(sketch, '_polylines', None) or {},
        getattr(sketch, '_curves', None) or {},
        getattr(sketch, '_constructions', None) or {},
        getattr(sketch, '_points', None) or {},
    )


def _is_curve_entity(geom) -> bool:
    if geom is None:
        return False
    cls = type(geom).__name__
    return cls in {
        'SketchLine', 'SketchArc', 'SketchCircle', 'SketchEllipse',
        'SketchPolyline', 'SketchCurve',
    }


def resolved_entity_name(resolved) -> Optional[str]:
    """Sketch-store name of the resolved curve, even when ``.name`` is empty."""
    entity = getattr(resolved, 'geom', None)
    if entity is None:
        return None
    name = getattr(entity, 'name', None)
    if name:
        return name
    sketch = getattr(resolved, 'sketch', None)
    if sketch is None:
        return None
    found = _entity_in_sketch(sketch, entity)
    return found[0] if found else None


def _sketch_curve_entity(sketch, entity_name=None):
    if sketch is None:
        return None
    if entity_name is not None and _is_curve_entity(entity_name):
        found = _entity_in_sketch(sketch, entity_name)
        return found[1] if found is not None else entity_name
    if entity_name:
        found = _named_in_sketch(sketch, entity_name)
        if found is not None and _is_curve_entity(found[1]):
            return found[1]
        return None
    for store in (
        getattr(sketch, '_lines', None) or {},
        getattr(sketch, '_arcs', None) or {},
        getattr(sketch, '_circles', None) or {},
        getattr(sketch, '_polylines', None) or {},
        getattr(sketch, '_ellipses', None) or {},
        getattr(sketch, '_curves', None) or {},
    ):
        for geom in store.values():
            if _is_curve_entity(geom):
                return geom
    return None


def _geom_is_closed(geom) -> bool:
    cls = type(geom).__name__
    if cls in ('SketchCircle', 'SketchEllipse'):
        return True
    if cls == 'SketchArc':
        return abs(abs(float(geom.sweep_angle)) - 2.0 * math.pi) <= 1e-9
    if cls == 'SketchPolyline':
        return bool(getattr(geom, 'closed', False))
    if cls == 'SketchCurve':
        return bool(getattr(geom, 'closed', False))
    return False


def _geom_polyline_uv(geom) -> tuple[list[tuple[float, float]], bool]:
    cls = type(geom).__name__
    if cls == 'SketchLine':
        return (
            [(float(geom.start.x), float(geom.start.y)),
             (float(geom.end.x), float(geom.end.y))],
            False,
        )
    if cls == 'SketchArc':
        start = float(geom.start_angle)
        sweep = float(geom.sweep_angle)
        radius = float(geom.radius)
        cx, cy = float(geom.center.x), float(geom.center.y)
        n = max(24, int(abs(sweep) / (math.pi / 12.0)) + 1)
        pts = []
        for i in range(n + 1):
            ang = start + sweep * (i / n)
            pts.append((cx + radius * math.cos(ang),
                        cy + radius * math.sin(ang)))
        return pts, abs(abs(sweep) - 2.0 * math.pi) <= 1e-9
    if cls == 'SketchCircle':
        radius = float(geom.radius)
        cx, cy = float(geom.center.x), float(geom.center.y)
        pts = []
        for i in range(64):
            ang = 2.0 * math.pi * (i / 64)
            pts.append((cx + radius * math.cos(ang),
                        cy + radius * math.sin(ang)))
        return pts, True
    if cls == 'SketchPolyline':
        pts = [(float(x), float(y)) for x, y in geom.points_si]
        return pts, bool(getattr(geom, 'closed', False))
    if cls == 'SketchEllipse':
        poly = geom.to_polyline(64) if hasattr(geom, 'to_polyline') else None
        if poly is None:
            return [], True
        return [(float(row[0]), float(row[1])) for row in poly], True
    if cls == 'SketchCurve' and hasattr(geom, 'evaluate'):
        poly = geom.evaluate()
        closed = bool(getattr(geom, 'closed', False))
        return [(float(row[0]), float(row[1])) for row in poly], closed
    return [], False


def _analytic_circle_arc_uv(geom, count: int):
    """Exact circle / arc stations in UV. ``None`` for other geometry."""
    cls = type(geom).__name__
    if cls == 'SketchCircle':
        radius = float(geom.radius)
        if radius <= POINT_GAP_M:
            raise ValueError(CURVE_TOO_SHORT)
        cx, cy = float(geom.center.x), float(geom.center.y)
        return [
            _circle_station_uv(cx, cy, radius, 2.0 * math.pi * i / count)
            for i in range(count)
        ]
    if cls == 'SketchArc':
        start = float(geom.start_angle)
        sweep = float(geom.sweep_angle)
        radius = float(geom.radius)
        if radius <= POINT_GAP_M or abs(sweep) * radius <= POINT_GAP_M:
            raise ValueError(CURVE_TOO_SHORT)
        cx, cy = float(geom.center.x), float(geom.center.y)
        closed = abs(abs(sweep) - 2.0 * math.pi) <= 1e-9
        denom = count if closed else (count - 1)
        sign = math.copysign(1.0, sweep) if sweep else 1.0
        out = []
        for i in range(count):
            t = 0.0 if denom == 0 else i / denom
            out.append(_circle_station_uv(
                cx, cy, radius, start + sweep * t, sign))
        return out
    return None


def _circle_station_uv(cx, cy, radius, ang, sweep_sign=1.0):
    c, s = math.cos(ang), math.sin(ang)
    return (
        cx + radius * c,
        cy + radius * s,
        -radius * s * sweep_sign,
        radius * c * sweep_sign,
    )


def _fill_loops_uv(sketch) -> list[list[tuple[float, float]]]:
    """Closed outer / hole loops. Open polylines are ignored."""
    loops = []
    for geom in (getattr(sketch, '_polylines', None) or {}).values():
        if not bool(getattr(geom, 'closed', False)):
            continue
        pts = [(float(x), float(y)) for x, y in geom.points_si]
        if len(pts) >= 3:
            loops.append(pts)
    for geom in (getattr(sketch, '_circles', None) or {}).values():
        pts, closed = _geom_polyline_uv(geom)
        if closed and len(pts) >= 3:
            loops.append(pts)
    lines = list((getattr(sketch, '_lines', None) or {}).values())
    if len(lines) >= 3:
        pts = _lines_to_polygon(lines)
        if len(pts) >= 3:
            loops.append(pts)
    for geom in (getattr(sketch, '_curves', None) or {}).values():
        pts, closed = _geom_polyline_uv(geom)
        if closed and len(pts) >= 3:
            loops.append(pts)
    return loops


def _polygon_area(polygon) -> float:
    if len(polygon) < 3:
        return 0.0
    acc = 0.0
    x0, y0 = polygon[-1]
    for x1, y1 in polygon:
        acc += x0 * y1 - x1 * y0
        x0, y0 = x1, y1
    return abs(acc) * 0.5


def _loop_inside(inner, outer) -> bool:
    if not inner:
        return False
    cx = sum(p[0] for p in inner) / len(inner)
    cy = sum(p[1] for p in inner) / len(inner)
    return _point_in_polygon(cx, cy, outer)


def _point_in_fill(x, y, outer, holes) -> bool:
    if not _point_in_polygon(x, y, outer):
        return False
    return not any(_point_in_polygon(x, y, hole) for hole in holes)


def _lines_to_polygon(lines) -> list[tuple[float, float]]:
    pts = []
    for line in lines:
        start = (float(line.start.x), float(line.start.y))
        end = (float(line.end.x), float(line.end.y))
        if not pts:
            pts.append(start)
        if math.hypot(pts[-1][0] - start[0], pts[-1][1] - start[1]) <= POINT_GAP_M:
            pts.append(end)
        elif math.hypot(pts[-1][0] - end[0], pts[-1][1] - end[1]) <= POINT_GAP_M:
            pts.append(start)
        else:
            pts.append(start)
            pts.append(end)
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0],
                                    pts[0][1] - pts[-1][1]) <= POINT_GAP_M:
        pts = pts[:-1]
    return pts


def _collect_sketch_points(sketch, names):
    if names:
        store = getattr(sketch, '_points', None) or {}
        out = []
        for name in names:
            pt = store.get(name)
            if pt is None:
                raise ValueError(NO_SKETCH_POINTS)
            out.append((float(pt.x), float(pt.y)))
        return out
    _names, uv = _user_point_names_and_uv(sketch)
    return uv


def _user_point_names_and_uv(sketch):
    store = getattr(sketch, '_points', None) or {}
    names = []
    uv = []
    for name, pt in store.items():
        if name == 'origin':
            continue
        names.append(name)
        uv.append((float(pt.x), float(pt.y)))
    return names, uv


def _author_point_sequence(part, items):
    if len(items) < 2:
        raise ValueError(NO_SKETCH_POINTS)
    first = items[0]
    if _is_sketch_point(first):
        home = find_entity_home(part, first)
        if home is None:
            raise ValueError(NO_SKETCH_POINTS)
        _node, sketch, _name, _geom = home
        plane = _sketch_plane(part, sketch, _node)
        sketch_name = getattr(sketch, 'name', None)
        names = []
        world = []
        for item in items:
            if not _is_sketch_point(item):
                raise ValueError(NO_SKETCH_POINTS)
            names.append(getattr(item, 'name', None))
            world.append(_lift_uv(plane, float(item.x), float(item.y)))
        return sketch_name, names, tuple(world)
    world = []
    for item in items:
        world.append(_coerce_point3(part, item))
    return None, None, tuple(world)


# ── Feature / sketch resolution ───────────────────────────────────────────────

def _as_feature(part, value):
    if type(value).__name__ == 'FeatureNode':
        return value
    return None


def _lookup_feature(part, name):
    getter = getattr(part, 'get_feature', None)
    if callable(getter) and isinstance(name, str):
        return getter(name)
    return None


def _unwrap_sketch(value):
    """The Sketch object, including a decorator that returned ``(sk, ...)``."""
    if type(value).__name__ == 'Sketch':
        return value
    if isinstance(value, (list, tuple)):
        for item in value:
            if type(item).__name__ == 'Sketch':
                return item
    return None


def _as_sketch(part, value):
    sketch = _unwrap_sketch(value)
    if sketch is not None:
        return sketch
    resolve = getattr(part, '_resolve_sketch', None)
    if callable(resolve):
        try:
            sketch = _unwrap_sketch(resolve(value))
        except LookupError:
            # A miss only (#3727): a kernel bug in the resolver
            # (TypeError, RuntimeError, ...) must reach the caller,
            # not turn into a not-found refusal.
            sketch = None
        if sketch is not None:
            return sketch
    feature = _as_feature(part, value) or (
        _lookup_feature(part, value) if isinstance(value, str) else None)
    if feature is not None and getattr(feature, 'kind', None) == 'sketch':
        return _unwrap_sketch((feature.params or {}).get('sketch'))
    return None


def _is_sketch_like(value) -> bool:
    if type(value).__name__ == 'Sketch':
        return True
    if getattr(value, 'kind', None) == 'sketch':
        return True
    return False


def _resolve_sketch_and_plane(part, ref):
    sketch = _as_sketch(part, ref)
    if sketch is None:
        return None, None
    node = _sketch_node(part, sketch)
    return sketch, _sketch_plane(part, sketch, node)


def _sketch_node(part, sketch):
    for node in getattr(part, '_features', ()) or ():
        if getattr(node, 'kind', None) != 'sketch':
            continue
        stored = _unwrap_sketch((node.params or {}).get('sketch'))
        if stored is sketch or node.name == getattr(sketch, 'name', None):
            return node
    return None


def _sketch_plane(part, sketch, node):
    if node is not None:
        return (node.params or {}).get('plane_obj')
    getter = getattr(part, '_sketch_plane_obj', None)
    if callable(getter):
        return getter(sketch)
    return None


def _lift_uv(plane_obj, u, v) -> tuple[float, float, float]:
    origin, ax_x, ax_y = _plane_axes(plane_obj)
    return (
        origin[0] + u * ax_x[0] + v * ax_y[0],
        origin[1] + u * ax_x[1] + v * ax_y[1],
        origin[2] + u * ax_x[2] + v * ax_y[2],
    )


def _lift_direction(plane_obj, du, dv) -> tuple[float, float, float]:
    _origin, ax_x, ax_y = _plane_axes(plane_obj)
    return _unit((
        du * ax_x[0] + dv * ax_y[0],
        du * ax_x[1] + dv * ax_y[1],
        du * ax_x[2] + dv * ax_y[2],
    )) or (1.0, 0.0, 0.0)


def _plane_axes(plane_obj):
    from kenforma.geometry.sketch_frame import (
        sketch_plane_frame, sketch_plane_name,
    )

    frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
    if frame is not None:
        return frame.origin, frame.ax_x, frame.ax_y
    offset = float(getattr(plane_obj, 'offset', 0.0) or 0.0)
    name = sketch_plane_name(plane_obj) or 'XY'
    if name == 'XZ':
        return (0.0, offset, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
    if name == 'YZ':
        return (offset, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    return (0.0, 0.0, offset), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)


def _helix_tangent(radius, pitch, hand, theta, *, end_radius=None,
                   turns=1.0, u=0.0):
    sign = 1.0 if hand == 'right' else -1.0
    if end_radius is None:
        return _unit((
            -float(radius) * math.sin(theta),
            sign * float(radius) * math.cos(theta),
            float(pitch) / (2.0 * math.pi),
        )) or (0.0, 0.0, 1.0)
    radius0 = float(radius)
    radius1 = float(end_radius)
    radius_u = radius0 + (radius1 - radius0) * float(u)
    d_radius = (radius1 - radius0) / (2.0 * math.pi * float(turns) or 1.0)
    return _unit((
        d_radius * math.cos(theta) - radius_u * math.sin(theta),
        sign * (d_radius * math.sin(theta) + radius_u * math.cos(theta)),
        float(pitch) / (2.0 * math.pi),
    )) or (0.0, 0.0, 1.0)


def _unit(vec):
    mag = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    if mag <= 1e-15:
        return None
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _perpendicular(vec):
    if abs(vec[0]) < 0.9:
        return _unit((0.0, -vec[2], vec[1])) or (0.0, 1.0, 0.0)
    return _unit((-vec[1], vec[0], 0.0)) or (0.0, 1.0, 0.0)


def _as_point3(row) -> tuple[float, float, float]:
    return (float(row[0]), float(row[1]), float(row[2]))


def _invert_arc_table(us, lengths, target: float) -> float:
    if target <= 0.0:
        return us[0]
    total = lengths[-1]
    if target >= total:
        return us[-1]
    lo, hi = 0, len(lengths) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if lengths[mid] <= target:
            lo = mid
        else:
            hi = mid
    span = lengths[hi] - lengths[lo]
    frac = 0.0 if span <= 0.0 else (target - lengths[lo]) / span
    return us[lo] + frac * (us[hi] - us[lo])


def _coerce_point3(part, item) -> tuple[float, float, float]:
    if _is_sketch_point(item):
        raise ValueError(NO_SKETCH_POINTS)
    if isinstance(item, (list, tuple)) and len(item) == 3:
        to_si = getattr(part, '_to_si_length', None)
        if callable(to_si):
            return tuple(float(to_si(
                c, _method='Part.pattern_sketch', _arg_name='sk_points',
            )) for c in item)
        return _as_point3(item)
    if isinstance(item, (list, tuple)) and len(item) == 2:
        to_si = getattr(part, '_to_si_length', None)
        if callable(to_si):
            x = float(to_si(item[0], _method='Part.pattern_sketch',
                            _arg_name='sk_points'))
            y = float(to_si(item[1], _method='Part.pattern_sketch',
                            _arg_name='sk_points'))
            return (x, y, 0.0)
        return (float(item[0]), float(item[1]), 0.0)
    raise ValueError(NO_SKETCH_POINTS)


def _is_sketch_point(value) -> bool:
    return type(value).__name__ == 'SketchPoint'


def _is_sequence(value) -> bool:
    return isinstance(value, (list, tuple)) and not isinstance(value, (str, bytes))


def _grid_1d(lo: float, hi: float, step: float) -> list[float]:
    if step <= 0.0 or hi < lo:
        return []
    n = int(math.floor((hi - lo) / step + 1e-12)) + 1
    return [lo + i * step for i in range(n) if lo + i * step <= hi + 1e-12]


def _point_in_polygon(x: float, y: float, polygon) -> bool:
    """Inclusive even-odd test. A vertex or edge counts as inside."""
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    x0, y0 = polygon[-1]
    for x1, y1 in polygon:
        if _on_segment(x, y, x0, y0, x1, y1):
            return True
        crosses = ((y0 > y) != (y1 > y))
        if crosses:
            at = (x1 - x0) * (y - y0) / (y1 - y0) + x0
            if at >= x:
                inside = not inside
        x0, y0 = x1, y1
    return inside


def _on_segment(x, y, x0, y0, x1, y1) -> bool:
    dx, dy = x1 - x0, y1 - y0
    span = dx * dx + dy * dy
    if span <= 0.0:
        return math.hypot(x - x0, y - y0) <= 1e-12
    t = ((x - x0) * dx + (y - y0) * dy) / span
    if t < -1e-12 or t > 1.0 + 1e-12:
        return False
    px, py = x0 + t * dx, y0 + t * dy
    return math.hypot(x - px, y - py) <= 1e-12
