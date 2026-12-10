"""
kenforma.ui.sketch_dimension_infer
===================================
What a Smart Dimension pick is, before any file is written.

Hover radii are pixels. The pick table covers the S2a rows: line
length, point–point distance, two-line angle, line-to-axis angle, and
radius. A row that needs a factory this main does not have is a
refusal and writes nothing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, _dist_to_segment,
)
from kenforma.ui.sketch_dimension import _ARC_LENGTH_PREFIX
from kenforma.ui.sketch_dimension_value import ParsedValue, _UNIT_CANON

#: these do not.
POINT_HIT_PX = 8.0
CURVE_HIT_PX = 5.0
TIE_PX = 1.0

#: Re-solve on the keystroke when the last solve was at least this
#: quick. Otherwise wait until typing pauses (section 4.2).
RESOLVE_IMMEDIATE_MS = 30.0
RESOLVE_PAUSE_MS = 150.0

SELECT = 'select'
IDLE = 'idle'
HOVER = 'hover'
PICKED = 'picked'
PLACING = 'placing'
VALUE = 'value'

#: Value-box keys. They are not window chords, so the editor never
#: takes them (section 8).
VALUE_BOX_KEYS = (
    ('Alt+Enter', 'change the named constant everywhere'),
    ('Alt+R', 'toggle driving and reference'),
)

_RANK = {'point': 0, 'line': 1, 'arc': 2, 'circle': 3, 'axis': 4}
_CURVES = frozenset({'line', 'arc', 'circle', 'axis'})
_NOGO = frozenset({'spline', 'ellipse', 'polyline', 'curve'})

MSG_SPLINE = "Can't dimension a spline yet"
MSG_HV = 'Horizontal and vertical dimensions are not available yet.'
MSG_POINT_LINE = 'Point-to-line distance is not available yet.'
MSG_PARALLEL = 'Distance between parallel lines is not available yet.'
MSG_DIAMETER = (
    'Diameter is not available yet. A circle is dimensioned by radius.'
)
MSG_REFERENCE = (
    'Already set by the other dimensions. Added as reference.'
)
MSG_DELIBERATE_REFERENCE = 'Reference dimension.'
MSG_OVERDEFINE = 'Over-defines the sketch: added as reference'
MSG_MAKE_DRIVING = 'Make driving'
MSG_FORCE_DRIVING = (
    'Over-defines the sketch. Enter writes it; Ctrl+Z removes it.'
)
MSG_ENDPOINT = (
    'That point is on the line. Pick another point, or click the '
    'line alone for its length.'
)
MSG_COINCIDENT = 'Those points are in the same place.'
MSG_REACH = "Can't reach this value with the other constraints"
MSG_NUMBER = 'Not a number or a known name'
MSG_ANGLE = 'An angle must be between 0° and 180°'
MSG_ANGLE_PARALLEL = MSG_ANGLE + '. Use Parallel'
MSG_LENGTH = 'A length must be more than 0'
#: Reference-only Smart Dimension variant on an arc. Not in ``__all__``.
MSG_ARC_LENGTH = 'Reference arc length.'
MSG_ARC_LENGTH_DRIVING = 'Reference arc length cannot become driving.'
MSG_ARC_LENGTH_EDIT = 'Reference dimension: edit the arc to change it.'
MSG_ARC_LENGTH_MEASURED = (
    'Reference arc length is a measurement that updates when the '
    'geometry changes.'
)
MSG_TAB_ARC_LENGTH = 'Tab: Reference arc length'

_LINEAR_CYCLE = ('aligned', 'horizontal', 'vertical')
_ANGLE_CYCLE = ('q0', 'q1', 'q2', 'q3')
_CIRCLE_CYCLE = ('radius', 'diameter')
_ARC_CYCLE = ('radius', 'arc_length')

@dataclass(frozen=True)
class OverlayAxis:
    """A sketch axis drawn with the active frame. ``name`` is ``X`` or ``Y``."""

    name: str

    @property
    def key(self) -> str:
        return f'axis-{self.name}'

    @property
    def write_name(self) -> str:
        return self.name


@dataclass(frozen=True)
class OverlayRejected:
    """A spline, ellipse, polyline, or equation curve. Not pickable.

    ``samples`` are UV points in metres so hover can measure the
    curve. Without them the refusal cannot fire.
    """

    name: str
    kind: str
    samples: tuple = ()

    @property
    def key(self) -> str:
        return self.name or f'{self.kind}-rejected'

    @property
    def write_name(self) -> str:
        return self.name


@dataclass(frozen=True)
class HoverHit:
    """One entity under the pointer, already measured in pixels."""

    key: str
    kind: str
    distance_px: float
    entity: object = None
    centre_of: str = ''


@dataclass(frozen=True)
class HoverChoice:
    """What lights up, or why the pointer is a no-go."""

    hit: Optional[HoverHit] = None
    refusal: str = ''
    badge: str = ''


@dataclass(frozen=True)
class DimensionIntent:
    """The dimension the current picks and cursor would make."""

    kind: str = ''
    variant: str = 'aligned'
    factory: str = ''
    args: tuple = ()
    picks: tuple = ()
    refusal: str = ''
    badge: str = ''
    prefix: str = ''
    angle: bool = False
    y_axis: bool = False
    supplement: bool = False
    sign: int = 1
    shown_degrees: float = 0.0
    measured_si: float = 0.0
    incomplete: bool = False
    variants: tuple = ()
    # Live entities are filled when a sketch is attached. They are not
    # part of the pick-table equality tests.
    live: tuple = ()
    #: Status-bar hint while this intent is the current variant.
    hint: str = ''



def choose_hover(hits: Sequence[HoverHit], *,
                 picked_keys: Sequence[str] = ()) -> HoverChoice:
    """Section 2.2. A point inside 8 px beats a nearer curve.

    A centre is a point only while its circle or arc is inside the
    curve radius, or already picked. On a tie within 1 px the order
    is point, line, arc, circle, axis.
    """
    picked = {str(key) for key in picked_keys}
    points = []
    curves = []
    nogo = []
    by_key = {hit.key: hit for hit in hits}
    for hit in hits:
        if hit.kind == 'point':
            if hit.centre_of and hit.centre_of not in picked:
                parent = by_key.get(hit.centre_of)
                if parent is None or parent.distance_px > CURVE_HIT_PX:
                    continue
            if hit.distance_px <= POINT_HIT_PX:
                points.append(hit)
        elif hit.kind in _CURVES and hit.distance_px <= CURVE_HIT_PX:
            curves.append(hit)
        elif hit.kind in _NOGO and hit.distance_px <= CURVE_HIT_PX:
            nogo.append(hit)
    if points:
        chosen = _best(points)
        return HoverChoice(hit=chosen, badge=_hover_badge(chosen))
    if nogo:
        nearest = min(nogo, key=lambda hit: hit.distance_px)
        curve_near = min(curves, key=lambda hit: hit.distance_px) if curves else None
        if (curve_near is None
                or nearest.distance_px + TIE_PX < curve_near.distance_px):
            return HoverChoice(refusal=MSG_SPLINE, badge='⊘')
    if curves:
        chosen = _best(curves)
        return HoverChoice(hit=chosen, badge=_hover_badge(chosen))
    return HoverChoice()


def _best(hits: Sequence[HoverHit]) -> HoverHit:
    nearest = min(hit.distance_px for hit in hits)
    tied = [hit for hit in hits if hit.distance_px - nearest <= TIE_PX]
    return min(tied, key=lambda hit: (
        _RANK.get(hit.kind, 9), hit.distance_px, hit.key))


def _hover_badge(hit: HoverHit) -> str:
    if hit.kind in ('arc', 'circle'):
        return 'R'
    if hit.kind == 'axis':
        return '∠'
    return '↔'


def overlay_hits(entities, cursor_uv, px_per_m: float) -> list:
    """Pixel distances from ``cursor_uv`` for the hover table.

    ``px_per_m`` is the sketch scale at the pointer. Axes are the
    sketch X and Y through the origin. A circle centre is reported
    as a point whose ``centre_of`` is that circle.
    """
    if cursor_uv is None or not px_per_m or px_per_m <= 0.0:
        return []
    cx, cy = float(cursor_uv[0]), float(cursor_uv[1])
    hits = []
    for entity in entities or ():
        kind = _kind_of(entity)
        if isinstance(entity, OverlayPoint):
            uv = entity.uv
            if uv is None:
                continue
            dist = math.hypot(cx - uv[0], cy - uv[1]) * px_per_m
            hits.append(HoverHit(entity.key, 'point', dist, entity))
        elif isinstance(entity, OverlayLine):
            if entity.start_uv is None or entity.end_uv is None:
                continue
            dist = _dist_to_segment(
                cx, cy, entity.start_uv, entity.end_uv) * px_per_m
            hits.append(HoverHit(entity.key, 'line', dist, entity))
        elif isinstance(entity, OverlayCircle):
            centre = entity.center_uv
            if centre is None or entity.radius is None:
                continue
            radial = math.hypot(cx - centre[0], cy - centre[1])
            dist = abs(radial - float(entity.radius)) * px_per_m
            hits.append(HoverHit(
                entity.key, 'arc' if entity.kind == 'arc' else 'circle',
                dist, entity))
            hits.append(HoverHit(
                f'{entity.key}-centre', 'point', radial * px_per_m,
                OverlayPoint(entity.write_name or entity.key, uv=centre),
                centre_of=entity.key))
        elif isinstance(entity, OverlayRejected) or kind in _NOGO:
            dist = _chain_distance(
                cx, cy, getattr(entity, 'samples', ()) or ())
            if dist is None:
                continue
            hit_kind = kind if kind in _NOGO else 'spline'
            hits.append(HoverHit(
                getattr(entity, 'key', '') or hit_kind, hit_kind,
                dist * px_per_m, entity))
    hits.append(HoverHit('axis-X', 'axis', abs(cy) * px_per_m, OverlayAxis('X')))
    hits.append(HoverHit('axis-Y', 'axis', abs(cx) * px_per_m, OverlayAxis('Y')))
    return hits


def px_per_m_from_steps(step_x: float, step_y: float) -> float:
    """Pixels per metre. The smaller of the x and y metre-steps wins.

    One +1 px step in x is wrong on an oblique plane, where the scale
    differs by direction. The hit radius uses the finer step so a
    point outside 8 px on that axis is not accepted.
    """
    steps = []
    for step in (step_x, step_y):
        try:
            value = float(step)
        except (TypeError, ValueError):
            continue
        if value > 1e-12:
            steps.append(value)
    if not steps:
        return 0.0
    return 1.0 / min(steps)


def nogo_entities(sketch) -> list:
    """Splines, ellipses, and polylines hover must be able to refuse."""
    if sketch is None:
        return []
    found = []
    for name, curve in (getattr(sketch, '_curves', {}) or {}).items():
        found.append(OverlayRejected(
            str(name), 'spline', _curve_samples(curve)))
    for name, ell in (getattr(sketch, '_ellipses', {}) or {}).items():
        found.append(OverlayRejected(
            str(name), 'ellipse', _ellipse_samples(ell)))
    for name, poly in (getattr(sketch, '_polylines', {}) or {}).items():
        found.append(OverlayRejected(
            str(name), 'polyline',
            tuple(getattr(poly, '_points_si', ()) or ())))
    return found


def _curve_samples(curve) -> tuple:
    try:
        samples = curve.evaluate()
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return ()
    return _pairs(samples)


def _ellipse_samples(ell) -> tuple:
    try:
        from kenforma.ui.sketch_draw import ellipse_polyline
        centre = ell.center
        samples = ellipse_polyline(
            (centre.x, centre.y), ell.semi_major, ell.semi_minor,
            ell.angle_rad)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return ()
    return _pairs(samples)


def _pairs(samples) -> tuple:
    if samples is None:
        return ()
    try:
        iterator = iter(samples)
    except TypeError:
        return ()
    found = []
    for item in iterator:
        try:
            found.append((float(item[0]), float(item[1])))
        except (TypeError, ValueError, IndexError):
            continue
    return tuple(found)


def _chain_distance(cx: float, cy: float, samples) -> Optional[float]:
    pts = _pairs(samples)
    if not pts:
        return None
    if len(pts) == 1:
        return math.hypot(cx - pts[0][0], cy - pts[0][1])
    best = None
    for left, right in zip(pts, pts[1:]):
        dist = _dist_to_segment(cx, cy, left, right)
        best = dist if best is None else min(best, dist)
    return best


def resolve_wait_ms(last_solve_ms: float, idle_ms: float) -> float:
    """How long to wait before the next re-solve, in milliseconds."""
    if last_solve_ms <= RESOLVE_IMMEDIATE_MS:
        return 0.0
    remain = RESOLVE_PAUSE_MS - max(0.0, idle_ms)
    return 0.0 if remain <= 0.0 else remain


def infer(picks: Sequence, cursor=None, *, variant: str = '') -> DimensionIntent:
    """The pick table for the S2a rows, plus a refusal for the rest."""
    picks = tuple(picks)
    if not picks:
        return DimensionIntent(incomplete=True)
    if len(picks) == 1:
        return _infer_one(picks[0], cursor, variant)
    if len(picks) == 2:
        return _infer_two(picks[0], picks[1], cursor, variant)
    return DimensionIntent(picks=picks, refusal=MSG_POINT_LINE)


def _infer_one(entity, cursor, variant: str) -> DimensionIntent:
    if isinstance(entity, OverlayRejected) or _kind_of(entity) in _NOGO:
        return DimensionIntent(picks=(entity,), refusal=MSG_SPLINE, badge='⊘')
    if isinstance(entity, OverlayPoint):
        return DimensionIntent(
            picks=(entity,), incomplete=True, badge='↔')
    if isinstance(entity, OverlayAxis):
        return DimensionIntent(picks=(entity,), incomplete=True, badge='∠')
    if isinstance(entity, OverlayCircle):
        if variant == 'diameter' and entity.kind != 'arc':
            return DimensionIntent(
                picks=(entity,), refusal=MSG_DIAMETER, badge='⌀',
                variants=_CIRCLE_CYCLE, variant='diameter')
        radius = _circle_radius(entity)
        if entity.kind == 'arc':
            return _arc_dimension(entity, variant, radius)
        # Diameter is K3. Until then a circle has one variant, so Tab
        # and Shift+Tab stay put and do not announce a refusal.
        return DimensionIntent(
            kind='radius', variant='radius', factory='radius',
            args=(entity.write_name,), picks=(entity,),
            badge='R', prefix='R', measured_si=radius or 0.0,
            variants=('radius',))
    if isinstance(entity, OverlayLine):
        return _line_length(entity, cursor, variant)
    return DimensionIntent(picks=(entity,), refusal=MSG_SPLINE, badge='⊘')


def _arc_dimension(entity, variant: str, radius) -> DimensionIntent:
    """Radius (default) or reference arc length on one arc pick."""
    if variant == 'arc_length':
        length = _arc_length_si(entity)
        return DimensionIntent(
            kind='arc_length', variant='arc_length', factory='arc_length',
            args=(entity.write_name,), picks=(entity,),
            badge=_ARC_LENGTH_PREFIX, prefix=_ARC_LENGTH_PREFIX,
            measured_si=length or 0.0, variants=_ARC_CYCLE)
    return DimensionIntent(
        kind='radius', variant='radius', factory='radius',
        args=(entity.write_name,), picks=(entity,),
        badge='R', prefix='R', measured_si=radius or 0.0,
        variants=_ARC_CYCLE, hint=MSG_TAB_ARC_LENGTH)


def _arc_length_si(entity) -> Optional[float]:
    """``radius * abs(sweep)`` in SI metres. None when either is missing."""
    radius = _circle_radius(entity)
    try:
        sweep = float(entity.sweep_angle)
    except (AttributeError, TypeError, ValueError):
        return None
    if radius is None or not math.isfinite(sweep) or abs(sweep) <= 0.0:
        return None
    return radius * abs(sweep)


def _line_length(entity, cursor, variant: str) -> DimensionIntent:
    start, end = entity.start_uv, entity.end_uv
    if start is None or end is None:
        return DimensionIntent(
            picks=(entity,), refusal=MSG_NUMBER, incomplete=True)
    chosen = variant or _linear_variant(start, end, cursor)
    span = math.hypot(end[0] - start[0], end[1] - start[1])
    aligned_only = _axis_aligned(start, end)
    variants = ('aligned',) if aligned_only else _LINEAR_CYCLE
    if chosen in ('horizontal', 'vertical') and not aligned_only:
        return DimensionIntent(
            kind='length', variant=chosen, picks=(entity,),
            refusal=MSG_HV, badge='⟷' if chosen == 'horizontal' else '↕',
            measured_si=span, variants=variants)
    return DimensionIntent(
        kind='length', variant='aligned', factory='length',
        args=(entity.write_name,), picks=(entity,),
        badge='↔', measured_si=span, variants=variants)


def _infer_two(first, second, cursor, variant: str) -> DimensionIntent:
    if _same(first, second):
        return _infer_one(first, cursor, variant)
    if _is_point(first) and _is_point(second):
        return _two_points(first, second, cursor, variant)
    if isinstance(first, OverlayLine) and isinstance(second, OverlayLine):
        return _two_lines(first, second, cursor, variant)
    if isinstance(first, OverlayLine) and isinstance(second, OverlayAxis):
        return _line_axis(first, second, cursor, variant)
    if isinstance(second, OverlayLine) and isinstance(first, OverlayAxis):
        return _line_axis(second, first, cursor, variant)
    if _is_point(first) and isinstance(second, OverlayLine):
        return _point_and_line(first, second)
    if _is_point(second) and isinstance(first, OverlayLine):
        return _point_and_line(second, first)
    if isinstance(first, OverlayCircle) and isinstance(second, OverlayLine):
        return DimensionIntent(
            picks=(first, second), refusal=MSG_POINT_LINE, badge='⊘')
    if isinstance(second, OverlayCircle) and isinstance(first, OverlayLine):
        return DimensionIntent(
            picks=(first, second), refusal=MSG_POINT_LINE, badge='⊘')
    if _is_point(first) and isinstance(second, OverlayCircle):
        return _centre_and_point(second, first, cursor, variant)
    if _is_point(second) and isinstance(first, OverlayCircle):
        return _centre_and_point(first, second, cursor, variant)
    if isinstance(first, OverlayCircle) and isinstance(second, OverlayCircle):
        return _two_centres(first, second, cursor, variant)
    return DimensionIntent(
        picks=(first, second), refusal=MSG_SPLINE, badge='⊘')


def _two_points(first, second, cursor, variant: str) -> DimensionIntent:
    if _coincident(first, second):
        return DimensionIntent(
            picks=(first, second), refusal=MSG_COINCIDENT, badge='⊘')
    start, end = _uv_of(first), _uv_of(second)
    if start is None or end is None:
        return DimensionIntent(picks=(first, second), incomplete=True)
    chosen = variant or _linear_variant(start, end, cursor)
    span = math.hypot(end[0] - start[0], end[1] - start[1])
    aligned_only = _axis_aligned(start, end)
    variants = ('aligned',) if aligned_only else _LINEAR_CYCLE
    args = (_point_arg(first), _point_arg(second))
    if chosen in ('horizontal', 'vertical') and not aligned_only:
        return DimensionIntent(
            kind='distance', variant=chosen, picks=(first, second),
            refusal=MSG_HV, measured_si=span, variants=variants,
            badge='⟷' if chosen == 'horizontal' else '↕', args=args)
    return DimensionIntent(
        kind='distance', variant='aligned', factory='distance',
        args=args, picks=(first, second), badge='↔',
        measured_si=span, variants=variants)


def _centre_and_point(circle, point, cursor, variant: str) -> DimensionIntent:
    """Centre-to-point is a point–point distance. H and V still need K2."""
    if circle.center_uv is None or _uv_of(point) is None:
        return DimensionIntent(picks=(circle, point), incomplete=True)
    fake_start = OverlayPoint(
        circle.write_name or 'center', uv=circle.center_uv)
    # Reuse the two-point rule, then rewrite the circle operand.
    intent = _two_points(fake_start, point, cursor, variant)
    args = (f'{circle.write_name}.center', _point_arg(point))
    return DimensionIntent(
        kind=intent.kind, variant=intent.variant, factory=intent.factory,
        args=args, picks=(circle, point), refusal=intent.refusal,
        badge=intent.badge or '↔', measured_si=intent.measured_si,
        variants=intent.variants)


def _two_centres(first, second, cursor, variant: str) -> DimensionIntent:
    if first.center_uv is None or second.center_uv is None:
        return DimensionIntent(picks=(first, second), incomplete=True)
    a = OverlayPoint(first.write_name or 'c1', uv=first.center_uv)
    b = OverlayPoint(second.write_name or 'c2', uv=second.center_uv)
    intent = _two_points(a, b, cursor, variant)
    args = (f'{first.write_name}.center', f'{second.write_name}.center')
    return DimensionIntent(
        kind=intent.kind, variant=intent.variant, factory=intent.factory,
        args=args, picks=(first, second), refusal=intent.refusal,
        badge=intent.badge or '↔', measured_si=intent.measured_si,
        variants=intent.variants)


def _point_and_line(point, line) -> DimensionIntent:
    if _point_on_line(point, line):
        return DimensionIntent(
            picks=(point, line), refusal=MSG_ENDPOINT, badge='⊘')
    return DimensionIntent(
        picks=(point, line), refusal=MSG_POINT_LINE, badge='⊘')


def _two_lines(first, second, cursor, variant: str) -> DimensionIntent:
    if _parallel_lines(first, second):
        return DimensionIntent(
            picks=(first, second), refusal=MSG_PARALLEL, badge='⊘')
    return _angle_between(first, second, cursor, variant, y_axis=False)


def _line_axis(line, axis, cursor, variant: str) -> DimensionIntent:
    """Angle from the chosen sketch axis.

    Documented convention (``docs/ux/sketch-smart-dimension.md`` §2.3,
    §3.3): ``sk.angle(L)`` stores the unsigned angle from +X in
    (0°, 180°). The Y axis is written ``90° − v`` when that ``v`` is
    in (0°, 180°) and locks the same line; otherwise the file gets
    the +X angle, still positive. The value box opens on that same
    number. A supplementary cursor quadrant still picks the preview
    wedge; it does not change the number (issue #2935).
    """
    start, end = line.start_uv, line.end_uv
    if start is None or end is None:
        return DimensionIntent(picks=(line, axis), incomplete=True)
    direction = (end[0] - start[0], end[1] - start[1])
    other_dir = (0.0, 1.0) if axis.name == 'Y' else (1.0, 0.0)
    origin = _axis_origin(start, end, axis.name)
    args = (line.write_name,)
    picks = (line, axis)
    y_axis = axis.name == 'Y'
    alpha = abs(_signed_degrees(other_dir, direction))
    if alpha <= 0.5 or alpha >= 179.5:
        return DimensionIntent(
            picks=picks, refusal=MSG_ANGLE_PARALLEL, badge='⊘',
            angle=True)
    quadrant = _quadrant_index(
        origin,
        (0.0, 1.0) if y_axis else (1.0, 0.0),
        direction,
        cursor, variant)
    plus_x = _plus_x_unsigned(direction)
    if y_axis:
        shown, use_complement = _y_axis_box_value(plus_x)
    else:
        shown, use_complement = plus_x, False
    return DimensionIntent(
        kind='angle', variant=f'q{quadrant}', factory='angle',
        args=args, picks=picks, badge='∠', angle=True,
        y_axis=use_complement, supplement=False, sign=1,
        shown_degrees=shown, variants=_ANGLE_CYCLE)


def _angle_between(line, other, cursor, variant: str, *,
                   y_axis: bool) -> DimensionIntent:
    start, end = line.start_uv, line.end_uv
    if start is None or end is None:
        return DimensionIntent(picks=(line, other), incomplete=True)
    direction = (end[0] - start[0], end[1] - start[1])
    if isinstance(other, OverlayAxis):
        other_dir = (0.0, 1.0) if other.name == 'Y' else (1.0, 0.0)
        origin = _axis_origin(start, end, other.name)
        args = (line.write_name,)
        picks = (line, other)
    else:
        o0, o1 = other.start_uv, other.end_uv
        if o0 is None or o1 is None:
            return DimensionIntent(picks=(line, other), incomplete=True)
        other_dir = (o1[0] - o0[0], o1[1] - o0[1])
        origin = _segment_hit(start, end, o0, o1)
        if origin is None:
            origin = ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)
        args = (line.write_name, other.write_name)
        picks = (line, other)
    phi = _signed_degrees(direction, other_dir) if isinstance(other, OverlayAxis) \
        else _signed_degrees(direction, other_dir)
    if isinstance(other, OverlayAxis):
        # Angle of the line from +X is what ``sk.angle(L)`` stores.
        phi = _signed_degrees((1.0, 0.0), direction)
        alpha = abs(_signed_degrees(
            (0.0, 1.0) if y_axis else (1.0, 0.0), direction))
    else:
        alpha = abs(phi)
    if alpha <= 0.5 or alpha >= 179.5:
        if isinstance(other, OverlayAxis):
            return DimensionIntent(
                picks=picks, refusal=MSG_ANGLE_PARALLEL, badge='⊘',
                angle=True)
        return DimensionIntent(picks=picks, refusal=MSG_PARALLEL, badge='⊘')
    quadrant = _quadrant_index(origin, direction if not isinstance(other, OverlayAxis)
                               else ((1.0, 0.0) if not y_axis else (0.0, 1.0)),
                               other_dir if not isinstance(other, OverlayAxis) else direction,
                               cursor, variant)
    supplement = quadrant in (1, 3)
    shown = (180.0 - alpha) if supplement else alpha
    sign = 1 if phi >= 0.0 else -1
    if y_axis:
        # ``v`` in ``90° − v`` is the angle from +Y that locks today's
        # +X angle. The quadrant still changes what the box shows.
        locking = _y_shown(phi)
        if supplement:
            shown = 180.0 - locking if 0.0 < 180.0 - locking < 180.0 else locking
        else:
            shown = locking
    return DimensionIntent(
        kind='angle', variant=f'q{quadrant}', factory='angle',
        args=args, picks=picks, badge='∠', angle=True, y_axis=y_axis,
        supplement=supplement, sign=sign, shown_degrees=shown,
        variants=_ANGLE_CYCLE)


def _plus_x_unsigned(direction) -> float:
    """Angle from +X in (0°, 180°). A line and its reverse agree.

    ``sk.angle(L)`` stores this number. The residual is the same at
    θ and θ+180°, so the unsigned supporting-line angle is what the
    file can write without a sign.
    """
    ang = math.degrees(math.atan2(direction[1], direction[0]))
    if ang < 0.0:
        ang += 180.0
    if ang >= 180.0:
        ang -= 180.0
    return ang


def _y_axis_box_value(plus_x: float) -> tuple:
    """Box value and whether to write ``90° − v``.

    When ``90 − v`` equals the +X kernel with ``v`` in (0°, 180°),
    that is the documented Y-axis form. Otherwise the box and the
    file both use the +X angle (still positive, still locking).
    """
    shown = 90.0 - plus_x
    if 0.0 < shown < 180.0:
        return shown, True
    return plus_x, False


def _y_shown(phi_deg: float) -> float:
    """Degrees from +Y such that ``90 - v`` matches ``phi`` or ``phi±180``."""
    for candidate in (phi_deg, phi_deg - 180.0, phi_deg + 180.0):
        shown = 90.0 - candidate
        if 0.0 < shown < 180.0:
            return shown
    shown = 90.0 - phi_deg
    while shown <= 0.0:
        shown += 180.0
    while shown >= 180.0:
        shown -= 180.0
    return shown if shown > 0.0 else 90.0


def _quadrant_index(origin, base, toward, cursor, variant: str) -> int:
    if variant in _ANGLE_CYCLE:
        return int(variant[1])
    alpha = abs(_signed_degrees(base, toward))
    if cursor is None:
        return 0
    rel = _signed_degrees(base, (cursor[0] - origin[0], cursor[1] - origin[1]))
    if rel < 0.0:
        rel += 360.0
    if rel < alpha:
        return 0
    if rel < 180.0:
        return 1
    if rel < 180.0 + alpha:
        return 2
    return 3


def _signed_degrees(d1, d2) -> float:
    span1 = math.hypot(d1[0], d1[1])
    span2 = math.hypot(d2[0], d2[1])
    if span1 < 1e-15 or span2 < 1e-15:
        return 0.0
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    dot = d1[0] * d2[0] + d1[1] * d2[1]
    return math.degrees(math.atan2(cross, dot))


def _segment_hit(a0, a1, b0, b1):
    ax, ay = a0
    bx, by = a1
    cx, cy = b0
    dx, dy = b1
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    den = rx * sy - ry * sx
    if abs(den) < 1e-15:
        return None
    t = ((cx - ax) * sy - (cy - ay) * sx) / den
    return (ax + t * rx, ay + t * ry)


def _axis_origin(start, end, axis_name: str):
    if axis_name == 'Y':
        # Intersection with x = 0.
        dx = end[0] - start[0]
        if abs(dx) < 1e-15:
            return (0.0, start[1])
        t = (0.0 - start[0]) / dx
        return (0.0, start[1] + t * (end[1] - start[1]))
    dy = end[1] - start[1]
    if abs(dy) < 1e-15:
        return (start[0], 0.0)
    t = (0.0 - start[1]) / dy
    return (start[0] + t * (end[0] - start[0]), 0.0)


def _linear_variant(start, end, cursor) -> str:
    if cursor is None or _axis_aligned(start, end):
        return 'aligned'
    ax, ay = start
    bx, by = end
    mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
    pull = (cursor[0] - mx, cursor[1] - my)
    if math.hypot(pull[0], pull[1]) < 1e-12:
        return 'aligned'
    line = (bx - ax, by - ay)
    perp = (-line[1], line[0])
    d_aligned = abs(_signed_degrees(perp, pull))
    d_aligned = min(d_aligned, 180.0 - d_aligned)
    d_h = abs(_signed_degrees((0.0, 1.0), pull))
    d_h = min(d_h, 180.0 - d_h)
    d_v = abs(_signed_degrees((1.0, 0.0), pull))
    d_v = min(d_v, 180.0 - d_v)
    best = min((d_aligned, 'aligned'), (d_h, 'horizontal'), (d_v, 'vertical'))
    return best[1]


def _axis_aligned(start, end) -> bool:
    ang = abs(math.degrees(math.atan2(end[1] - start[1], end[0] - start[0])))
    ang = ang % 180.0
    return ang <= 0.5 or abs(ang - 90.0) <= 0.5 or abs(ang - 180.0) <= 0.5


def _parallel_lines(first, second) -> bool:
    if first.start_uv is None or second.start_uv is None:
        return False
    if first.end_uv is None or second.end_uv is None:
        return False
    d1 = (first.end_uv[0] - first.start_uv[0],
          first.end_uv[1] - first.start_uv[1])
    d2 = (second.end_uv[0] - second.start_uv[0],
          second.end_uv[1] - second.start_uv[1])
    ang = abs(_signed_degrees(d1, d2))
    return ang <= 0.5 or ang >= 179.5


def _point_on_line(point, line) -> bool:
    name = getattr(point, 'write_name', '') or getattr(point, 'name', '')
    if name and name in (line.start_name, line.end_name):
        return True
    uv = _uv_of(point)
    if uv is None or line.start_uv is None or line.end_uv is None:
        return False
    for end in (line.start_uv, line.end_uv):
        if math.hypot(uv[0] - end[0], uv[1] - end[1]) <= 1e-9:
            return True
    return False


def _coincident(first, second) -> bool:
    a, b = _uv_of(first), _uv_of(second)
    if a is None or b is None:
        return False
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= 1e-9


def _same(first, second) -> bool:
    return getattr(first, 'key', id(first)) == getattr(second, 'key', id(second))


def _is_point(entity) -> bool:
    return isinstance(entity, OverlayPoint)


def _kind_of(entity) -> str:
    return str(getattr(entity, 'kind', '') or '')


def _uv_of(entity):
    return getattr(entity, 'uv', None) or getattr(entity, 'center_uv', None)


def _point_arg(entity) -> str:
    from kenforma.ui.sketch_constraint import is_overlay_origin
    if is_overlay_origin(entity):
        return 'sk.origin'
    if isinstance(entity, OverlayCircle):
        return f'{entity.write_name}.center'
    return entity.write_name


def _circle_radius(entity) -> Optional[float]:
    try:
        radius = float(entity.radius)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(radius) or radius <= 0.0:
        return None
    return radius


def kernel_degrees(shown: float, intent: DimensionIntent) -> float:
    """Shown degrees → the signed angle ``sk.angle`` stores.

    Two-line angles still convert a supplementary quadrant reading
    back to the signed L1→L2 kernel so Enter on the pre-fill does
    not move the sketch. Line+axis never sets ``supplement``: the
    box already holds the locking number (from +X, or the ``v`` in
    ``90° − v`` for Y).
    """
    if intent.y_axis:
        if intent.supplement:
            locking = _y_shown(_kernel_phi_from_shown(intent))
            return 90.0 - (locking + (shown - intent.shown_degrees))
        return 90.0 - shown
    if intent.supplement:
        return intent.sign * (180.0 - shown)
    return intent.sign * shown


def _kernel_phi_from_shown(intent: DimensionIntent) -> float:
    """+X degrees implied by the value the Y-axis box opened with."""
    return 90.0 - intent.shown_degrees


def _has_user_name(written: str) -> bool:
    """A module constant, as opposed to a unit word."""
    units = set(_UNIT_CANON) | set(_UNIT_CANON.values())
    for name in re.findall(r'[A-Za-z_][A-Za-z0-9_]*', written or ''):
        if name not in units:
            return True
    return False


def commit_expression(parsed: ParsedValue, intent: DimensionIntent,
                      angle_unit: str) -> str:
    """The expression that goes to the right of ``==``.

    A name is written as the author typed it. A two-line angle
    converts the quadrant the box shows into the kernel angle that
    locks the same lines. Line+axis writes the number the box
    opened with: from +X, or ``90° − v`` for Y.
    """
    if _has_user_name(parsed.written):
        if intent.angle and intent.y_axis:
            return f'90 * {angle_unit} - ({parsed.written})'
        return parsed.written
    if not intent.angle:
        return parsed.written
    if intent.y_axis:
        shown = float(parsed.quantity.to('degree').magnitude)
        kernel = kernel_degrees(shown, intent)
        # ``90 − v`` with v the from-+Y number, which is ``90 - kernel``.
        v = 90.0 - kernel
        return f'90 * {angle_unit} - ({format_magnitude(v)} * {angle_unit})'
    shown = float(parsed.quantity.to('degree').magnitude)
    kernel = kernel_degrees(shown, intent)
    if angle_unit in ('radian', 'rad'):
        magnitude = kernel * math.pi / 180.0
    else:
        magnitude = kernel
    return f'{format_magnitude(magnitude)} * {angle_unit}'



__all__ = [
    'CURVE_HIT_PX', 'MSG_COINCIDENT', 'MSG_DIAMETER', 'MSG_ENDPOINT',
    'MSG_FORCE_DRIVING',
    'MSG_HV', 'MSG_MAKE_DRIVING', 'MSG_OVERDEFINE', 'MSG_PARALLEL',
    'MSG_POINT_LINE',
    'MSG_REACH', 'MSG_REFERENCE', 'MSG_DELIBERATE_REFERENCE', 'MSG_SPLINE',
    'POINT_HIT_PX', 'TIE_PX',
    'DimensionIntent', 'HoverChoice', 'HoverHit', 'OverlayAxis',
    'OverlayRejected', 'choose_hover', 'commit_expression', 'infer',
    'kernel_degrees', 'nogo_entities', 'overlay_hits',
    'px_per_m_from_steps', 'resolve_wait_ms',
]
