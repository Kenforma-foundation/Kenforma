"""
kenforma.ui.sketch_entity_feedback
==================================
Phase A of sketch entity feedback (#2921): always-on marks, pixel
hit-test with pick priority, hover status text, and the per-entity
menu snapshot.

No Qt. The overlay paints what this module names; the window
dispatches the menu keys that ``sketch_entity_entries`` already
returns. Phase B snap writes live in :mod:`kenforma.ui.sketch_snap`.
This module never writes a constraint.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, OverlayText, take_for,
)

DOT_ENDPOINT = 'endpoint'
DOT_MIDPOINT = 'midpoint'
DOT_CENTRE = 'centre'
DOT_POINT = 'point'

#: Logical-pixel hit radii. The viewport converts these with
#: pixels-per-metre so a zoomed stroke and a mark stay the same size
#: on screen. Six for a mark, four for a curve.
MARK_HIT_PX = 6.0
CURVE_HIT_PX = 4.0

#: Drawn size of a mark, logical pixels. Hover grows a mark to 7.
MARK_DRAW_PX = 5.0
MARK_HOVER_PX = 7.0
CENTRE_DRAW_PX = 7.0

#: Hover stroke — theme ``hover`` role. Width is unchanged (chunk 2).
from kenforma.ui.theme import EDGE_STROKE_PX
from kenforma.ui.theme import current_theme as _current_theme
HOVER_STROKE_RGBA = _current_theme().rgba8('hover')
HOVER_STROKE_WIDTH = 3.5

#: Construction geometry — theme ``construction`` role. Dash style
#: stays here (chunk 2); weight follows ``EDGE_STROKE_PX``.
CONSTRUCTION_STROKE_RGBA = _current_theme().rgba8('construction', 255)
CONSTRUCTION_STROKE_WIDTH = float(EDGE_STROKE_PX)
CONSTRUCTION_PEN_STYLE = 'dashdot'

#: Conflict / over-defined stroke (#3417). DashLine, not DashDot —
#: construction already owns DashDot. Selected stays Solid 2.5 px.
CONFLICT_PEN_STYLE = 'dash'

SELECTED_STROKE_WIDTH = 2.5
NORMAL_STROKE_WIDTH = float(EDGE_STROKE_PX)

#: Overlay kinds the Construction toggle writes. Spline has no overlay
#: type yet; the kernel wrap still accepts any ``SketchEntity``.
CONSTRUCTION_TOGGLE_KINDS = frozenset({'line', 'arc', 'circle', 'point'})

#: Cursor badge canvas. Hotspot is the arrow tip (1, 1).
CURSOR_BADGE_PX = 32

#: Overlay snap cue, offset from the locked mark the way Smart
#: Dimension's badge sits next to the pointer. Not a cursor swap —
#: draw tools keep CrossCursor (#3118).
SNAP_INDICATOR_OFFSET_PX = (14, 8)
SNAP_INDICATOR_PX = 10

#: Fallback scale when the camera cannot answer: 1 px per mm.
DEFAULT_PX_PER_M = 1000.0

#: Midpoint diamond uses 60% of the curve's colour.
MIDPOINT_COLOUR_SCALE = 0.60

RANK_POINT = 0
RANK_CENTRE = 1
RANK_MIDPOINT = 2
RANK_CURVE = 3

TIP_NOT_IN_BUILD = 'Not in this build yet'

#: A–Z. Distance and Symmetric write ``sk.distance`` / ``sk.symmetric``.
RELATION_LABELS = (
    ('coincident', 'Coincident'),
    ('collinear', 'Collinear'),
    ('concentric', 'Concentric'),
    ('distance', 'Distance'),
    ('equal', 'Equal'),
    ('fix', 'Fix'),
    ('horizontal', 'Horizontal'),
    ('midpoint', 'Midpoint'),
    ('parallel', 'Parallel'),
    ('perpendicular', 'Perpendicular'),
    ('symmetric', 'Symmetric'),
    ('tangent', 'Tangent'),
    ('vertical', 'Vertical'),
)

#: UI writers that already exist (sketch_on_plane.py:26–30 plus tangent,
#: collinear, Fix → ``sk.fixed_point``, distance, and symmetric).
WRITTEN_RELATIONS = frozenset({
    'coincident', 'collinear', 'concentric', 'distance', 'equal', 'fix',
    'horizontal', 'midpoint', 'parallel', 'perpendicular', 'symmetric',
    'tangent', 'vertical',
})

#: Relations the menu still shows on more kinds than the writer covers.
#: Fix covers every ``RELATION_FITS`` kind (point, line, arc, circle).
PARTIAL_WRITERS = {}

#: Geometric fitness: hide a row that can never apply to this kind.
RELATION_FITS = {
    'coincident': frozenset({'point'}),
    'collinear': frozenset({'line'}),
    'concentric': frozenset({'arc', 'circle'}),
    'distance': frozenset({'point'}),
    'equal': frozenset({'line', 'arc', 'circle'}),
    'fix': frozenset({'line', 'arc', 'circle', 'point'}),
    'horizontal': frozenset({'line'}),
    'midpoint': frozenset({'line', 'point'}),
    'parallel': frozenset({'line'}),
    'perpendicular': frozenset({'line'}),
    'symmetric': frozenset({'line', 'point'}),
    'tangent': frozenset({'line', 'arc', 'circle'}),
    'vertical': frozenset({'line'}),
}


@dataclass(frozen=True)
class FeedbackDot:
    """One painted mark on a sketch entity.

    ``kind`` is ``endpoint``, ``midpoint``, ``centre``, or ``point``.
    ``uv`` is sketch metres. ``role`` is only for tests and paint
    (start / end / mid / centre / origin).
    """

    kind: str
    uv: tuple
    role: str = ''
    entity_name: str = ''


@dataclass(frozen=True)
class EntityHover:
    """What the pointer is over on the sitting sketch.

    ``badge`` is the cursor-badge kind (line, arc, point, midpoint,
    centre) — an icon, not a letter. ``dot`` is set when the pointer
    is on a mark. ``status`` is the status-line sentence.
    """

    entity: object
    badge: str
    kind: str
    dot: Optional[FeedbackDot] = None
    uv: Optional[tuple] = None
    status: str = ''


def entity_kind_label(entity) -> str:
    """User-facing type word for ``entity``."""
    kind = overlay_kind(entity)
    if kind == 'line':
        return 'Line'
    if kind == 'point':
        return 'Point'
    if kind == 'arc':
        return 'Arc'
    if kind == 'circle':
        return 'Circle'
    return 'Entity'


def overlay_kind(entity) -> str:
    """``line`` / ``arc`` / ``circle`` / ``point`` / ``entity``."""
    if isinstance(entity, OverlayPoint):
        return 'point'
    if isinstance(entity, OverlayLine):
        return 'line'
    if isinstance(entity, OverlayCircle):
        return 'arc' if str(getattr(entity, 'kind', '') or '') == 'arc' else 'circle'
    if isinstance(entity, OverlayText):
        return 'text'
    kind = str(getattr(entity, 'kind', '') or '').lower()
    if kind in ('line', 'arc', 'circle', 'point'):
        return kind
    type_name = str(getattr(
        getattr(entity, 'entity_type', None), 'name', '') or '').lower()
    if type_name in ('line', 'arc', 'circle', 'point'):
        return type_name
    if getattr(entity, 'uv', None) is not None and getattr(
            entity, 'start_uv', None) is None:
        return 'point'
    if getattr(entity, 'center_uv', None) is not None or getattr(
            entity, 'center', None) is not None:
        return 'arc' if kind == 'arc' else 'circle'
    if getattr(entity, 'start_uv', None) is not None or getattr(
            entity, 'start', None) is not None:
        return 'line'
    return 'entity'


def _uv_pair(value) -> Optional[tuple]:
    if value is None:
        return None
    try:
        if len(value) < 2:
            return None
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return (x, y)


def _point_xy(point) -> Optional[tuple]:
    parsed = _uv_pair(point)
    if parsed is not None:
        return parsed
    if point is None:
        return None
    try:
        return (float(point.x), float(point.y))
    except (AttributeError, TypeError, ValueError):
        return None


def _mid(a: tuple, b: tuple) -> tuple:
    return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)


def _polar(center: tuple, radius: float, angle: float) -> tuple:
    return (
        center[0] + radius * math.cos(angle),
        center[1] + radius * math.sin(angle),
    )


def _line_ends(entity) -> Optional[tuple]:
    start = _uv_pair(getattr(entity, 'start_uv', None))
    end = _uv_pair(getattr(entity, 'end_uv', None))
    if start is not None and end is not None:
        return start, end
    start = _point_xy(getattr(entity, 'start', None))
    end = _point_xy(getattr(entity, 'end', None))
    if start is not None and end is not None:
        return start, end
    return None


def _circle_frame(entity) -> Optional[tuple]:
    center = _uv_pair(getattr(entity, 'center_uv', None))
    if center is None:
        center = _point_xy(getattr(entity, 'center', None))
    radius = getattr(entity, 'radius', None)
    try:
        radius = float(radius)
    except (TypeError, ValueError):
        return None
    if center is None or not math.isfinite(radius) or radius <= 0.0:
        return None
    return center, radius


def _entity_name(entity) -> str:
    """Kernel-resolved name. Overlay, Properties, status, and hover."""
    return str(
        getattr(entity, 'kernel_name', '')
        or getattr(entity, 'write_name', '')
        or getattr(entity, 'name', '')
        or '')


entity_display_name = _entity_name


def line_marks(start: tuple, end: tuple, *, name: str = '') -> tuple:
    """Two filled endpoints and the hollow midpoint of a segment."""
    return (
        FeedbackDot(DOT_ENDPOINT, start, 'start', name),
        FeedbackDot(DOT_ENDPOINT, end, 'end', name),
        FeedbackDot(DOT_MIDPOINT, _mid(start, end), 'mid', name),
    )


def arc_marks(center: tuple, radius: float, start: float, sweep: float,
              *, name: str = '') -> tuple:
    """Arc endpoints plus the centre plus-sign. No mid-sweep mark."""
    a0 = float(start)
    a1 = float(start) + float(sweep)
    return (
        FeedbackDot(DOT_ENDPOINT, _polar(center, radius, a0), 'start', name),
        FeedbackDot(DOT_ENDPOINT, _polar(center, radius, a1), 'end', name),
        FeedbackDot(DOT_CENTRE, center, 'centre', name),
    )


def circle_marks(center: tuple, *, name: str = '') -> tuple:
    """Circle centre plus-sign. No quadrant midpoints."""
    return (FeedbackDot(DOT_CENTRE, center, 'centre', name),)


def point_mark(uv: tuple, *, name: str = '', role: str = 'point') -> FeedbackDot:
    return FeedbackDot(DOT_POINT, uv, role, name)


def origin_mark() -> FeedbackDot:
    return FeedbackDot(DOT_POINT, (0.0, 0.0), 'origin', 'origin')


def entity_cue_uv(entity):
    """Sketch-metre anchor for a conflict / over / unsolvable glyph.

    Line midpoint, arc mid-sweep, circle +X rim (so the glyph is
    not on the centre plus-sign), or the point itself. None when
    the entity has no drawable frame.
    """
    if entity is None:
        return None
    kind = overlay_kind(entity)
    if kind == 'point':
        uv = _uv_pair(getattr(entity, 'uv', None))
        if uv is None:
            uv = _point_xy(entity)
        return uv
    if kind == 'circle':
        frame = _circle_frame(entity)
        if frame is None:
            return None
        center, radius = frame
        return (center[0] + radius, center[1])
    if kind == 'arc':
        frame = _circle_frame(entity)
        if frame is None:
            return None
        center, radius = frame
        start = getattr(entity, 'start_angle', None)
        sweep = getattr(entity, 'sweep_angle', None)
        try:
            mid_angle = float(start) + 0.5 * float(sweep)
        except (TypeError, ValueError):
            return (center[0] + radius, center[1])
        if not math.isfinite(mid_angle):
            return (center[0] + radius, center[1])
        return _polar(center, radius, mid_angle)
    ends = _line_ends(entity)
    if ends is None:
        return None
    return _mid(*ends)


def feedback_dots(entity) -> tuple:
    """Always-on marks for a line, arc, circle, or standalone point.

    A line: two endpoints and the segment midpoint. An arc: two
    endpoints and the centre. A circle: the centre. A point: itself.
    """
    if entity is None:
        return ()
    name = _entity_name(entity)
    kind = overlay_kind(entity)
    if kind == 'point':
        uv = _uv_pair(getattr(entity, 'uv', None))
        if uv is None:
            uv = _point_xy(entity)
        if uv is None:
            return ()
        role = 'origin' if name == 'origin' else 'point'
        return (point_mark(uv, name=name, role=role),)
    if kind in ('arc', 'circle'):
        frame = _circle_frame(entity)
        if frame is None:
            return ()
        center, radius = frame
        if kind == 'arc':
            start = getattr(entity, 'start_angle', None)
            sweep = getattr(entity, 'sweep_angle', None)
            try:
                start = float(start)
                sweep = float(sweep)
            except (TypeError, ValueError):
                return circle_marks(center, name=name)
            if not (math.isfinite(start) and math.isfinite(sweep)):
                return circle_marks(center, name=name)
            return arc_marks(center, radius, start, sweep, name=name)
        return circle_marks(center, name=name)
    ends = _line_ends(entity)
    if ends is None:
        return ()
    start, end = ends
    return line_marks(start, end, name=name)


def all_marks(entities: Sequence) -> list:
    """Every pickable mark, including the origin at (0, 0)."""
    marks = [origin_mark()]
    seen_origin = False
    for item in entities or ():
        for dot in feedback_dots(item):
            if dot.role == 'origin' or (
                    dot.kind == DOT_POINT and dot.uv == (0.0, 0.0)
                    and dot.entity_name == 'origin'):
                if seen_origin:
                    continue
                seen_origin = True
            marks.append(dot)
    return marks


def _mark_rank(dot: FeedbackDot) -> int:
    if dot.kind in (DOT_ENDPOINT, DOT_POINT):
        return RANK_POINT
    if dot.kind == DOT_CENTRE:
        return RANK_CENTRE
    if dot.kind == DOT_MIDPOINT:
        return RANK_MIDPOINT
    return RANK_CURVE


def _badge_for(kind: str, dot: Optional[FeedbackDot]) -> str:
    if dot is not None:
        if dot.kind == DOT_MIDPOINT:
            return 'midpoint'
        if dot.kind == DOT_CENTRE:
            return 'centre'
        if dot.kind in (DOT_ENDPOINT, DOT_POINT):
            return 'point'
    if kind == 'arc':
        return 'arc'
    if kind == 'circle':
        return 'arc'
    if kind == 'point':
        return 'point'
    return 'line'


def snap_indicator_kind(lock) -> str:
    """Glyph kind for a snap lock (``SnapTarget``) or a hover mark.

    Empty when there is no lock / no mark. Curve hover is not a snap
    cue. Endpoint, standalone point and origin share ``point``.
    Midpoint, centre, intersection and on-curve keep their own glyphs.
    """
    if lock is None:
        return ''
    dot = getattr(lock, 'dot', None)
    if dot is not None:
        kind = str(getattr(dot, 'kind', '') or '')
    else:
        kind = str(getattr(lock, 'kind', '') or '')
        if kind in ('line', 'arc', 'circle', 'entity'):
            return ''
    if kind == DOT_MIDPOINT:
        return 'midpoint'
    if kind == DOT_CENTRE:
        return 'centre'
    if kind in (DOT_ENDPOINT, DOT_POINT, 'origin'):
        return 'point'
    if kind == 'intersection':
        return 'intersection'
    if kind == 'on_curve':
        return 'on_curve'
    badge = str(getattr(lock, 'badge', '') or '')
    if badge in ('point', 'midpoint', 'centre', 'intersection', 'on_curve'):
        return badge
    return ''


def snap_indicator_anchor(sp) -> Optional[tuple]:
    """Lower-right pixel of the snap glyph, or None."""
    if sp is None:
        return None
    try:
        if len(sp) < 2:
            return None
        x, y = int(sp[0]), int(sp[1])
    except (TypeError, ValueError, IndexError):
        return None
    return (x + SNAP_INDICATOR_OFFSET_PX[0], y + SNAP_INDICATOR_OFFSET_PX[1])


def _format_mm(metres: float) -> str:
    # Below 1 mm a one-decimal mm readout loses the size (a 25 um
    # circle read 'R 0.0 mm'), so name it in \u00b5m, 3 significant digits.
    micro = float(metres) * 1e6
    if 0.0 < abs(micro) < 999.5:
        text = f'{micro:.3g}'
        if 'e' not in text:
            return f'{text} \u00b5m'
    return f'{metres * 1000.0:.1f} mm'


def hover_status(entity, kind: str, dot: Optional[FeedbackDot] = None) -> str:
    """Status-line sentence, or empty when there is nothing to name."""
    name = _entity_name(entity)
    if dot is not None and dot.role == 'origin':
        return 'Origin'
    if kind == 'line':
        ends = _line_ends(entity)
        length = ''
        if ends is not None:
            a, b = ends
            length = _format_mm(math.hypot(b[0] - a[0], b[1] - a[1]))
        label = name or 'line'
        if dot is not None and dot.kind == DOT_MIDPOINT:
            return f'Line {label} midpoint'
        if dot is not None and dot.kind == DOT_ENDPOINT:
            return f'Line {label} endpoint'
        if length:
            return f'Line {label}: {length}'
        return f'Line {label}'
    if kind in ('arc', 'circle'):
        word = 'Arc' if kind == 'arc' else 'Circle'
        label = name or kind
        radius = getattr(entity, 'radius', None)
        try:
            radius = float(radius)
        except (TypeError, ValueError):
            radius = None
        if dot is not None and dot.kind == DOT_CENTRE:
            if radius is not None:
                return f'{word} {label} centre'
            return f'{word} {label} centre'
        if dot is not None and dot.kind == DOT_ENDPOINT:
            return f'{word} {label} endpoint'
        if radius is not None:
            return f'{word} {label}: R {_format_mm(radius)}'
        return f'{word} {label}'
    if kind == 'point':
        return f'Point {name}' if name else 'Point'
    if kind == 'text':
        content = str(getattr(entity, 'content', '') or '')
        if name:
            return f'Text {name}'
        if content:
            shown = content if len(content) <= 16 else content[:13] + '...'
            return f'Text {shown!r}'
        return 'Text'
    return name or ''


def _curve_distance(uv: tuple, entity) -> Optional[float]:
    from kenforma.ui.sketch_constraint import _entity_distance

    return _entity_distance(uv[0], uv[1], entity)


def _owner_of_dot(dot: FeedbackDot, entities: Sequence):
    name = dot.entity_name
    if name:
        for item in entities or ():
            if _entity_name(item) == name:
                return item
    if dot.role == 'origin':
        return None
    return None


def entity_hover_at(uv, entities: Sequence, *,
                    px_per_m: float = DEFAULT_PX_PER_M) -> Optional[EntityHover]:
    """The overlay entity or mark under ``uv``, with pick priority.

    Priority is endpoint or point, then centre, then midpoint, then
    curve. Ties inside a rank go to the nearest. Mark hit is 6 px;
    curve hit is 4 px. ``px_per_m`` converts those radii to metres.
    """
    parsed = _uv_pair(uv)
    if parsed is None:
        return None
    scale = float(px_per_m) if px_per_m else DEFAULT_PX_PER_M
    if scale <= 0.0:
        scale = DEFAULT_PX_PER_M
    mark_tol = MARK_HIT_PX / scale
    curve_tol = CURVE_HIT_PX / scale

    best = None
    best_rank = 99
    best_d = float('inf')

    for item in entities or ():
        if overlay_kind(item) != 'point':
            continue
        for dot in feedback_dots(item):
            at = _uv_pair(dot.uv)
            if at is None:
                continue
            dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
            if dist > mark_tol:
                continue
            rank = RANK_POINT
            if dist < best_d - 1e-12 or (
                    abs(dist - best_d) <= 1e-12 and rank < best_rank):
                best = (item, dot, rank, dist)
                best_rank = rank
                best_d = dist

    for item in entities or ():
        if overlay_kind(item) == 'point':
            continue
        for dot in feedback_dots(item):
            at = _uv_pair(dot.uv)
            if at is None:
                continue
            dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
            if dist > mark_tol:
                continue
            rank = _mark_rank(dot)
            if rank < best_rank or (
                    rank == best_rank and dist < best_d - 1e-12):
                best = (item, dot, rank, dist)
                best_rank = rank
                best_d = dist

    origin = origin_mark()
    at = origin.uv
    dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
    if dist <= mark_tol:
        owned = _owner_of_dot(origin, entities)
        rank = RANK_POINT
        if rank < best_rank or (
                rank == best_rank and dist < best_d - 1e-12):
            if owned is None:
                owned = OverlayPoint(name='origin', uv=at)
            best = (owned, origin, rank, dist)
            best_rank = rank
            best_d = dist

    if best is not None and best_rank <= RANK_MIDPOINT:
        entity, dot, _rank, _dist = best
        kind = overlay_kind(entity)
        badge = _badge_for(kind, dot)
        return EntityHover(
            entity=entity, badge=badge, kind=dot.kind,
            dot=dot, uv=parsed,
            status=hover_status(entity, kind, dot),
        )

    curve_best = None
    curve_d = curve_tol
    for item in entities or ():
        if overlay_kind(item) == 'point':
            continue
        dist = _curve_distance(parsed, item)
        if dist is None or dist > curve_tol:
            continue
        if dist < curve_d - 1e-12:
            curve_best = item
            curve_d = dist
    if curve_best is None:
        return None
    kind = overlay_kind(curve_best)
    return EntityHover(
        entity=curve_best, badge=_badge_for(kind, None), kind=kind,
        dot=None, uv=parsed,
        status=hover_status(curve_best, kind, None),
    )


def is_mark_kind(kind: str) -> bool:
    return kind in (DOT_ENDPOINT, DOT_MIDPOINT, DOT_CENTRE, DOT_POINT)


def entity_match_names(entity) -> set:
    """Variable names that identify ``entity`` for hover, selection, paint.

    ``write_name`` only. ``kernel_name`` is display text, never identity.
    An overlay row with no write_name (a bare ``sk.line``) matches by
    assignment-line key so a DOF jump cannot land on a neighbour.
    """
    if entity is None:
        return set()
    write = str(getattr(entity, 'write_name', '') or '')
    if write:
        return {write}
    name = str(getattr(entity, 'name', '') or '')
    if name:
        return {name}
    key = str(getattr(entity, 'key', '') or '')
    return {key} if key else set()


def overlay_entity_for_kernel_name(entities, name: str):
    """The overlay entity whose kernel display name is ``name``, or None."""
    if not name:
        return None
    for item in entities or ():
        if str(getattr(item, 'kernel_name', '') or '') == name:
            return item
    return None


def write_name_for_kernel_name(entities, name: str) -> str:
    """Resolve a solver/DOF kernel name to that entity's match name.

    Incoming kernel names are resolved once here. Hover, selection, and
    paint then match ``entity_match_names`` only. An overlay row with
    no ``write_name`` resolves to its assignment-line key, never to
    another row's variable that happens to equal the kernel name.
    When no overlay row has that kernel name, ``name`` is returned
    unchanged (already a variable).
    """
    if not name:
        return ''
    item = overlay_entity_for_kernel_name(entities, name)
    if item is None:
        return name
    names = entity_match_names(item)
    if names:
        return next(iter(names))
    return ''


def write_names_for_kernel_names(entities, names) -> set:
    """Resolve a set of kernel/solver names to overlay ``write_name``s."""
    return {
        write_name_for_kernel_name(entities, str(name))
        for name in (names or ())
        if name
    }


def _hover_entity_name(hover) -> str:
    entity = getattr(hover, 'entity', None) if hover is not None else None
    return _entity_name(entity)


def _hover_entity_names(hover) -> set:
    entity = getattr(hover, 'entity', None) if hover is not None else None
    return entity_match_names(entity)


def hover_lights_mark(hover, *, name: str, role: str) -> bool:
    """True only for the exact mark under the cursor (entity + role)."""
    if hover is None or not name or not role:
        return False
    dot = getattr(hover, 'dot', None)
    if dot is None:
        return False
    return (
        name in _hover_entity_names(hover)
        and str(getattr(dot, 'role', '') or '') == role
    )


def hover_lights_curve(hover, *, name: str) -> bool:
    """True when the pointer is on the stroke, not a mark."""
    if hover is None or not name:
        return False
    if getattr(hover, 'dot', None) is not None:
        return False
    kind = str(getattr(hover, 'kind', '') or '')
    if is_mark_kind(kind):
        return False
    return name in _hover_entity_names(hover)


def construction_ids(sketch) -> set:
    """Object ids of entities wrapped by ``sk.construction``."""
    found = set()
    for item in (getattr(sketch, '_constructions', None) or {}).values():
        underlying = getattr(item, 'underlying', None)
        if underlying is None:
            underlying = getattr(item, '_entity', None)
        if underlying is not None:
            found.add(id(underlying))
    return found


def entity_is_construction(entity, sketch=None) -> bool:
    """True when ``entity`` is wrapped as construction geometry."""
    if bool(getattr(entity, 'construction_name', '') or ''):
        return True
    if isinstance(entity, OverlayText) and bool(
            getattr(entity, 'construction', False)):
        return True
    if type(entity).__name__ == 'SketchText' and bool(
            getattr(entity, 'construction', False)):
        return True
    if sketch is None or entity is None:
        return False
    if id(entity) in construction_ids(sketch):
        return True
    name = str(getattr(entity, 'name', '') or '')
    if not name:
        return False
    for item in (getattr(sketch, '_constructions', None) or {}).values():
        underlying = getattr(item, 'underlying', None)
        if underlying is None:
            underlying = getattr(item, '_entity', None)
        u_name = str(getattr(underlying, 'name', '') or '')
        w_name = str(getattr(item, 'name', '') or '')
        if name == u_name or name == w_name:
            return True
    return False


def is_construction_alias(entity) -> bool:
    """True for the extra overlay row whose name is the wrapper."""
    name = str(getattr(entity, 'name', '') or '')
    wrapped = str(getattr(entity, 'construction_name', '') or '')
    return bool(name and wrapped and name == wrapped)


def construction_toggle_targets(entities) -> list:
    """Selected overlay entities the Construction action can flip."""
    out = []
    seen = set()
    for item in entities or ():
        if item is None:
            continue
        kind = overlay_kind(item)
        if kind not in CONSTRUCTION_TOGGLE_KINDS:
            continue
        if str(getattr(item, 'name', '') or '') == 'origin':
            continue
        lineno = int(getattr(item, 'lineno', 0) or 0)
        start = str(getattr(item, 'start_name', '') or '')
        end = str(getattr(item, 'end_name', '') or '')
        center = str(getattr(item, 'center_name', '') or '')
        if start or end:
            key = (kind, lineno, start, end)
        elif center:
            key = (kind, lineno, center)
        else:
            key = (kind, lineno)
        prev = None
        for existing_key, existing in out:
            if existing_key == key:
                prev = existing
                break
        if prev is None:
            out.append((key, item))
            seen.add(key)
            continue
        if is_construction_alias(prev) and not is_construction_alias(item):
            out = [(k, v) if k != key else (k, item) for k, v in out]
    return [item for _key, item in out]


def construction_check_state(entities):
    """True / False / None (mixed) for the For construction checkbox."""
    items = construction_toggle_targets(entities)
    if not items:
        return False
    raw = [item for item in (entities or ()) if item is not None]
    flags = []
    for item in items:
        if entity_is_construction(item):
            flags.append(True)
            continue
        lineno = int(getattr(item, 'lineno', 0) or 0)
        if lineno and any(
            entity_is_construction(other)
            and int(getattr(other, 'lineno', 0) or 0) == lineno
            for other in raw
        ):
            flags.append(True)
            continue
        flags.append(False)
    if all(flags):
        return True
    if not any(flags):
        return False
    return None


def construction_checked(entities) -> bool:
    """True when every toggleable entity is already construction."""
    return construction_check_state(entities) is True


def hide_trim(*, entity=None, hit_kind: str = '') -> bool:
    """Trim here is hidden on points and on marks."""
    if is_mark_kind(hit_kind):
        return True
    return overlay_kind(entity) == 'point' if entity is not None else False


def _need_second_tip(needed: str, *, same: bool) -> str:
    article = 'an' if needed[:1] in 'aeiou' else 'a'
    if same:
        return f'Also select a second {needed} (Ctrl+click)'
    return f'Also select {article} {needed} (Ctrl+click)'


def _needed_kind_for(relation: str, entity_kind: str) -> tuple:
    """``(kind_word, same_kind)`` for the Also-select tip."""
    if relation == 'equal':
        if entity_kind == 'line':
            return 'line', True
        word = 'arc' if entity_kind == 'arc' else 'circle'
        return word, True
    if relation in ('parallel', 'perpendicular', 'collinear'):
        return 'line', True
    if relation == 'coincident':
        return 'point', True
    if relation == 'concentric':
        word = 'arc' if entity_kind == 'arc' else 'circle'
        return word, True
    if relation == 'distance':
        return 'point', True
    if relation == 'symmetric':
        if entity_kind == 'line':
            return 'point', False
        return 'line', False
    if relation == 'midpoint':
        if entity_kind == 'line':
            return 'point', False
        return 'line', False
    if relation == 'tangent':
        if entity_kind == 'line':
            return 'arc', False
        return 'line', False
    return 'entity', False


def relation_row_state(relation: str, entity_kind: str, selected) -> Optional[tuple]:
    """``(enabled, tooltip)`` or None when the row is hidden.

    Hidden when the relation cannot apply to ``entity_kind``. A
    relation the UI does not write yet is disabled with
    ``Not in this build yet``. A writer that still needs another
    entity is disabled with the Also-select tip.
    """
    fits = RELATION_FITS.get(relation)
    if fits is None or entity_kind not in fits:
        return None
    if relation == 'fix':
        from kenforma.ui.sketch_constraint import is_overlay_origin
        items = list(selected or ())
        if items and all(is_overlay_origin(item) for item in items):
            return None
    if relation not in WRITTEN_RELATIONS:
        return False, TIP_NOT_IN_BUILD
    partial = PARTIAL_WRITERS.get(relation)
    if partial is not None and entity_kind not in partial:
        return False, TIP_NOT_IN_BUILD
    taken = take_for(relation, selected)
    if isinstance(taken, tuple):
        return True, ''
    if taken is not None:
        return False, getattr(taken, 'message', '') or str(taken)
    needed, same = _needed_kind_for(relation, entity_kind)
    return False, _need_second_tip(needed, same=same)


def menu_label_snapshot(entries) -> tuple:
    """Visible labels, one nest deep. Group title, then indented children."""
    rows = []
    for entry in entries or ():
        nested = getattr(entry, 'entries', None)
        title = getattr(entry, 'title', None)
        if title is not None and nested is not None:
            rows.append(str(title))
            for child in nested:
                rows.append(f'  {getattr(child, "label", "")}')
        else:
            rows.append(str(getattr(entry, 'label', '')))
    return tuple(rows)


def menu_leaves(entries) -> list:
    """RadialItems in menu order, walking one submenu level."""
    leaves = []
    for entry in entries or ():
        nested = getattr(entry, 'entries', None)
        if getattr(entry, 'title', None) is not None and nested is not None:
            leaves.extend(nested)
            continue
        leaves.append(entry)
    return leaves
