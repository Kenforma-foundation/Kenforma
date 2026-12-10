"""
kenforma.ui.sketch_snap
=======================
Sketch snapping (#2921): hit-test, source spans, and the over-define
check. Phase B covers endpoint / point / origin / centre / midpoint.
Phase C adds curve-curve intersection (line×line, line×arc,
line×circle, arc/circle×arc/circle) and nearest point-on-curve
(line / arc / circle) via ``sk.on_curve``. H/V inference snaps a line
end onto horizontal or vertical when the free end is within
:data:`SNAP_HIT_PX` of the H/V line through the fixed end, with
:data:`HV_SNAP_ANGLE_DEG` as an angle ceiling, then writes
``sk.horizontal`` / ``sk.vertical`` when the line is committed.
Tangent inference does the same when the line starts at an
arc or circle endpoint and the free end is within that angle of
the curve tangent: it projects onto the tangent ray and writes
``sk.tangent(line, curve)`` on commit.

No Qt. The overlay paints the mark the viewport already hovers; this
module names the target, builds the ``replace_spans`` batch, and
decides whether the relation would over-define the sketch. Phase A
marks stay visible when snap is off.
"""

from __future__ import annotations

import ast
import math
import time
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    KIND_HORIZONTAL, KIND_TANGENT, KIND_VERTICAL,
    OverlayCircle, OverlayLine, OverlayPoint, _angle_on_arc,
    _sitting_function,
)
from kenforma.ui.sketch_draw import (
    SketchStroke, can_author, face_handle, plane_name, plane_offset_si,
)
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _assignment_lineno,
    _body_indent,
    _body_key_after_write,
    _context_plane_expr,
    _ensure_length_unit,
    _fresh_function_name,
    _fresh_ident,
    _insert_new_sketch,
    _next_point_names,
    _parse,
    _part_name,
    _plane_expression,
    _point_text,
    _variable_for_auto_name,
    reserved_sketch_names,
)
from kenforma.ui.view_drag import _module_bindings
from kenforma.ui.sketch_entity_feedback import (
    DEFAULT_PX_PER_M, DOT_CENTRE, DOT_ENDPOINT, DOT_MIDPOINT, DOT_POINT,
    EntityHover, FeedbackDot, _circle_frame, _entity_name,
    _line_ends, _uv_pair, feedback_dots, hover_status, origin_mark,
    overlay_kind,
)
from kenforma.geometry.sketch_frame import SUPPORTED_SKETCH_PLANES

#: Logical-pixel snap radius. Hover pick stays 6 px (phase A).
SNAP_HIT_PX = 8.0

#: Angle from exact H or V that still snaps the free end (degrees).
#: A ceiling: the 8 px band is the hit, and a steeper stroke does
#: not snap even when that band is wider than 3° (short lines).
HV_SNAP_ANGLE_DEG = 3.0

#: Line length in pixels past which tangent uses the 3° cone alone.
#: ``SNAP_HIT_PX / tan(HV_SNAP_ANGLE_DEG)`` ≈ 153 px: shorter lines
#: still need the 8 px band so a short diagonal does not snap.
TANGENT_ANGLE_ONLY_PX = SNAP_HIT_PX / math.tan(math.radians(HV_SNAP_ANGLE_DEG))

#: QSettings key. Camel-case, like ``axisTriadVisible``.
SKETCH_SNAP_SETTING = 'sketchSnap'

SNAP_OFF_STATUS = 'Snap off (S)'
SNAP_OFF_CHIP = 'Snap off'
SNAP_OVERDEFINE_STATUS = (
    'Snap not linked: it would over-define the sketch'
)
SNAP_PENDING_CHIP = 'DOF pending'
UNBOUND_CURVE_STATUS = 'Snap relation not added — Run again (F5).'

#: Ctrl is free in draw tools (add-to-selection is select-mode only),
#: so one held Ctrl skips snap for that click. Alt is not the skip.
SNAP_SKIP_MODIFIER = 'Ctrl'

KIND_ENDPOINT = DOT_ENDPOINT
KIND_POINT = DOT_POINT
KIND_ORIGIN = 'origin'
KIND_CENTRE = DOT_CENTRE
KIND_MIDPOINT = DOT_MIDPOINT
KIND_INTERSECTION = 'intersection'
KIND_ON_CURVE = 'on_curve'

SNAP_KINDS = frozenset({
    KIND_ENDPOINT, KIND_POINT, KIND_ORIGIN, KIND_CENTRE, KIND_MIDPOINT,
    KIND_INTERSECTION, KIND_ON_CURVE,
})

#: Snap pick order. Points first, then a curve-curve crossing, then
#: centre, midpoint, then nearest-on-curve. Hover pick (§1) stays
#: endpoint / centre / midpoint / curve — intersection is snap-only.
SNAP_RANK_POINT = 0
SNAP_RANK_INTERSECTION = 1
SNAP_RANK_CENTRE = 2
SNAP_RANK_MIDPOINT = 3
SNAP_RANK_ON_CURVE = 4

HV_KINDS = frozenset({KIND_HORIZONTAL, KIND_VERTICAL})

LINK_BUDGET_S = 0.200


@dataclass(frozen=True)
class SnapTarget:
    """One snap under the pointer.

    ``kind`` is endpoint, point, origin, centre, midpoint,
    intersection, on_curve, horizontal, vertical, or tangent. ``uv``
    is the exact target in sketch metres. ``point_name`` is the file
    name to reuse (``D``, ``C``); empty when there is none.
    ``line_name`` is the line a midpoint or on-curve relation names,
    the first curve of an intersection, or the source arc/circle of
    a tangent inference. ``other_name`` is the second curve of an
    intersection.
    """

    kind: str
    uv: tuple
    role: str = ''
    entity: object = None
    point_name: str = ''
    line_name: str = ''
    entity_name: str = ''
    lineno: int = 0
    other_entity: object = None
    other_name: str = ''

    @property
    def badge(self) -> str:
        if self.kind == KIND_HORIZONTAL:
            return 'H'
        if self.kind == KIND_VERTICAL:
            return 'V'
        if self.kind == KIND_TANGENT:
            return 'T'
        if self.kind == KIND_MIDPOINT:
            return 'midpoint'
        if self.kind == KIND_CENTRE:
            return 'centre'
        if self.kind == KIND_INTERSECTION:
            return 'intersection'
        if self.kind == KIND_ON_CURVE:
            return 'on_curve'
        return 'point'


@dataclass(frozen=True)
class LinkCheck:
    """Whether the candidate relation should be written.

    ``linked`` is the write: True keeps reuse / the relation.
    ``pending`` means the check ran past the budget or the entity
    cap — the caller shows :data:`SNAP_PENDING_CHIP`. A finished
    over-define is never linked. ``error`` is a script failure,
    reported as an error, not as over-define.
    """

    linked: bool
    pending: bool = False
    overdefined: bool = False
    error: str = ''


@dataclass(frozen=True)
class EndpointDrag:
    """An existing endpoint dragged onto a snap target."""

    line: OverlayLine
    role: str
    point_name: str
    from_uv: tuple
    target: SnapTarget


_link_check = None


def set_link_check(fn) -> None:
    """Tests replace the diagnose_sketch check. ``None`` restores it."""
    global _link_check
    _link_check = fn


def _point_name_for(entity, role: str) -> str:
    if isinstance(entity, OverlayPoint):
        return entity.write_name
    if isinstance(entity, OverlayLine):
        if role == 'start':
            return entity.start_name
        if role == 'end':
            return entity.end_name
    if isinstance(entity, OverlayCircle):
        if role == 'centre':
            return entity.center_name
        # Circles have no endpoints; only an arc binds ``.start`` / ``.end``.
        if overlay_kind(entity) != 'arc':
            return ''
        write = str(getattr(entity, 'write_name', '') or '')
        if write and role in ('start', 'end'):
            return f'{write}.{role}'
        return ''
    return ''


def _line_name_for(entity) -> str:
    if isinstance(entity, OverlayLine):
        return entity.write_name
    return ''


def snap_target_from_dot(dot: FeedbackDot, entity) -> SnapTarget:
    """Build a :class:`SnapTarget` from a phase-A mark."""
    kind = dot.kind
    if dot.role == 'origin' or (
            kind == DOT_POINT and dot.entity_name == 'origin'):
        kind = KIND_ORIGIN
    return SnapTarget(
        kind=kind,
        uv=tuple(dot.uv),
        role=dot.role,
        entity=entity,
        point_name=_point_name_for(entity, dot.role),
        line_name=_line_name_for(entity),
        entity_name=_entity_name(entity) or dot.entity_name,
        lineno=int(getattr(entity, 'lineno', 0) or 0),
    )


def snap_status(target: Optional[SnapTarget]) -> str:
    """Status-line sentence for a live snap, or empty."""
    if target is None:
        return ''
    if target.kind == KIND_INTERSECTION:
        left = _entity_name(target.entity) or target.line_name or 'curve'
        right = (
            _entity_name(target.other_entity) or target.other_name or 'curve')
        return f'Intersection {left} × {right}'
    if target.kind == KIND_ON_CURVE:
        name = _entity_name(target.entity) or target.line_name or 'curve'
        return f'On {name}'
    if target.kind == KIND_TANGENT:
        name = _entity_name(target.entity) or target.line_name or 'curve'
        return f'Tangent to {name}'
    return ''


def snap_hover(target: Optional[SnapTarget]) -> Optional[EntityHover]:
    """Phase-A hover so the mark enlarges in the hover-accent token."""
    if target is None:
        return None
    entity = target.entity
    if entity is None and target.kind == KIND_ORIGIN:
        entity = OverlayPoint(name='origin', uv=target.uv)
    kind = overlay_kind(entity) if entity is not None else 'point'
    if target.kind in (KIND_INTERSECTION, KIND_ON_CURVE, KIND_TANGENT):
        dot = FeedbackDot(
            target.kind, target.uv, target.kind, target.entity_name)
        status = snap_status(target)
    else:
        dot = FeedbackDot(
            DOT_POINT if target.kind == KIND_ORIGIN else target.kind,
            target.uv,
            target.role or ('origin' if target.kind == KIND_ORIGIN else ''),
            target.entity_name,
        )
        status = (
            hover_status(entity, kind, dot) if entity is not None else 'Origin')
    return EntityHover(
        entity=entity,
        badge=target.badge,
        kind=target.kind,
        dot=dot,
        uv=target.uv,
        status=status,
    )


def _snap_mark_rank(dot: FeedbackDot) -> int:
    """Snap rank for a phase-A mark. Intersection sits between point and centre."""
    if dot.kind in (DOT_ENDPOINT, DOT_POINT):
        return SNAP_RANK_POINT
    if dot.kind == DOT_CENTRE:
        return SNAP_RANK_CENTRE
    if dot.kind == DOT_MIDPOINT:
        return SNAP_RANK_MIDPOINT
    return SNAP_RANK_ON_CURVE


def snap_target_at(uv, entities: Sequence, *,
                   px_per_m: float = DEFAULT_PX_PER_M,
                   allow_on_curve: bool = True
                   ) -> Optional[SnapTarget]:
    """The snap mark under ``uv``, or None.

    Radius is 8 logical pixels. Priority is endpoint or point (and
    the origin), then intersection, then centre, then midpoint, then
    on-curve. Ties go to the nearest. An intersection that coincides
    with an existing endpoint in range yields the endpoint (reuse).
    ``allow_on_curve`` is the placement gate: hover and idle select
    leave it off so a curve body stays a hover, not a snap.
    """
    parsed = _uv_pair(uv)
    if parsed is None:
        return None
    scale = float(px_per_m) if px_per_m else DEFAULT_PX_PER_M
    if scale <= 0.0:
        scale = DEFAULT_PX_PER_M
    tol = SNAP_HIT_PX / scale

    best = None
    best_rank = 99
    best_d = float('inf')

    def consider_target(target: SnapTarget, rank: int, dist: float) -> None:
        nonlocal best, best_rank, best_d
        if dist > tol:
            return
        if rank < best_rank or (
                rank == best_rank and dist < best_d - 1e-12):
            best = target
            best_rank = rank
            best_d = dist

    def consider_dot(entity, dot: FeedbackDot) -> None:
        at = _uv_pair(dot.uv)
        if at is None:
            return
        dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
        consider_target(
            snap_target_from_dot(dot, entity), _snap_mark_rank(dot), dist)

    for item in entities or ():
        if overlay_kind(item) != 'point':
            continue
        for dot in feedback_dots(item):
            consider_dot(item, dot)

    for item in entities or ():
        if overlay_kind(item) == 'point':
            continue
        for dot in feedback_dots(item):
            consider_dot(item, dot)

    origin = origin_mark()
    at = origin.uv
    dist = math.hypot(parsed[0] - at[0], parsed[1] - at[1])
    if dist <= tol:
        owned = None
        for item in entities or ():
            if overlay_kind(item) == 'point' and _entity_name(item) == 'origin':
                owned = item
                break
        if owned is None:
            owned = OverlayPoint(name='origin', uv=at)
        consider_target(
            snap_target_from_dot(origin, owned), SNAP_RANK_POINT, dist)

    if best_rank > SNAP_RANK_POINT:
        crossing = _nearest_intersection(parsed, entities, tol)
        if crossing is not None:
            target, dist = crossing
            consider_target(target, SNAP_RANK_INTERSECTION, dist)
    if allow_on_curve and best_rank > SNAP_RANK_MIDPOINT:
        on_curve = _nearest_on_curve(parsed, entities, tol)
        if on_curve is not None:
            target, dist = on_curve
            consider_target(target, SNAP_RANK_ON_CURVE, dist)

    return best


def _curve_name_for(entity) -> str:
    return str(
        getattr(entity, 'write_name', '')
        or getattr(entity, 'name', '')
        or '')


def _segment_crossing(a0, a1, b0, b1):
    """Proper segment crossing, or None. Shared endpoints do not count."""
    if (
            _same_uv(a0, b0) or _same_uv(a0, b1)
            or _same_uv(a1, b0) or _same_uv(a1, b1)):
        return None
    ax, ay = a0
    rx, ry = a1[0] - ax, a1[1] - ay
    cx, cy = b0
    sx, sy = b1[0] - cx, b1[1] - cy
    denom = rx * sy - ry * sx
    # Relative parallel guard (N1): |r × s| <= 1e-12 |r| |s| is
    # sinθ <= 1e-12. An absolute m² cut rejects real µm-scale
    # crossings a fraction of a degree off parallel.
    if abs(denom) <= 1e-12 * math.hypot(rx, ry) * math.hypot(sx, sy):
        return None
    t = ((cx - ax) * sy - (cy - ay) * sx) / denom
    u = ((cx - ax) * ry - (cy - ay) * rx) / denom
    if not (math.isfinite(t) and math.isfinite(u)):
        return None
    if t <= 1e-12 or t >= 1.0 - 1e-12 or u <= 1e-12 or u >= 1.0 - 1e-12:
        return None
    return (ax + t * rx, ay + t * ry)


def _intersection_target(left, right, uv) -> SnapTarget:
    first, second = left, right
    left_name = _curve_name_for(left)
    right_name = _curve_name_for(right)
    left_key = (int(getattr(left, 'lineno', 0) or 0), left_name)
    right_key = (int(getattr(right, 'lineno', 0) or 0), right_name)
    if right_key < left_key:
        first, second = right, left
        left_name, right_name = right_name, left_name
    return SnapTarget(
        kind=KIND_INTERSECTION,
        uv=tuple(uv),
        role='intersection',
        entity=first,
        line_name=left_name,
        entity_name=left_name or _entity_name(first),
        lineno=int(getattr(first, 'lineno', 0) or 0),
        other_entity=second,
        other_name=right_name,
    )


def _line_circle_points(a0, a1, center, radius: float):
    """Strict-interior line×circle hits. Shared endpoints do not count."""
    ax, ay = a0
    rx, ry = a1[0] - ax, a1[1] - ay
    span = math.hypot(rx, ry)
    if span < 1e-15:
        return []
    fx, fy = ax - center[0], ay - center[1]
    a = rx * rx + ry * ry
    b = 2.0 * (fx * rx + fy * ry)
    c = fx * fx + fy * fy - radius * radius
    disc = b * b - 4.0 * a * c
    # Relative graze: disc compared to a² (the |d|⁴ scale). An
    # absolute cut rejects a near-tangent on a short millimetre
    # segment the same way the line-line parallel guard used to.
    if disc < -1e-12 * a * a:
        return []
    if disc < 0.0:
        disc = 0.0
    root = math.sqrt(disc)
    found = []
    for t in ((-b - root) / (2.0 * a), (-b + root) / (2.0 * a)):
        if not math.isfinite(t):
            continue
        if t <= 1e-12 or t >= 1.0 - 1e-12:
            continue
        at = (ax + t * rx, ay + t * ry)
        if any(_same_uv(at, seen) for seen in found):
            continue
        found.append(at)
    return found


def _circle_circle_points(c0, r0: float, c1, r1: float):
    """Circle×circle crossings, including a graze. Concentric is empty."""
    dx = c1[0] - c0[0]
    dy = c1[1] - c0[1]
    dist = math.hypot(dx, dy)
    scale = max(r0, r1, dist, 1e-15)
    if dist <= 1e-12 * scale:
        return []
    if dist > r0 + r1 + 1e-12 * scale:
        return []
    if dist < abs(r0 - r1) - 1e-12 * scale:
        return []
    a = (r0 * r0 - r1 * r1 + dist * dist) / (2.0 * dist)
    h2 = r0 * r0 - a * a
    mx = c0[0] + a * dx / dist
    my = c0[1] + a * dy / dist
    if h2 <= 1e-12 * scale * scale:
        return [(mx, my)]
    h = math.sqrt(h2)
    rx = -dy / dist * h
    ry = dx / dist * h
    return [(mx + rx, my + ry), (mx - rx, my - ry)]


def _round_endpoints(entity, kind: str, frame):
    """Arc endpoints in UV, or empty for a full circle / unparsed sweep."""
    if kind != 'arc':
        return ()
    center, radius = frame
    start = getattr(entity, 'start_angle', None)
    sweep = getattr(entity, 'sweep_angle', None)
    try:
        start = float(start)
        sweep = float(sweep)
    except (TypeError, ValueError):
        return ()
    if not (math.isfinite(start) and math.isfinite(sweep)):
        return ()
    return (
        (center[0] + radius * math.cos(start),
         center[1] + radius * math.sin(start)),
        (center[0] + radius * math.cos(start + sweep),
         center[1] + radius * math.sin(start + sweep)),
    )


def _round_holds(entity, kind: str, frame, uv) -> bool:
    """True when ``uv`` is strictly interior to the circle or arc.

    A full circle has no endpoints. An arc rejects its own ends
    (shared with a line or another arc) the same way line-line
    rejects a shared vertex.
    """
    if kind != 'arc':
        return True
    center, _radius = frame
    start = getattr(entity, 'start_angle', None)
    sweep = getattr(entity, 'sweep_angle', None)
    try:
        start = float(start)
        sweep = float(sweep)
    except (TypeError, ValueError):
        return True
    if not (math.isfinite(start) and math.isfinite(sweep)):
        return True
    if not _angle_on_arc(
            uv[0], uv[1], center[0], center[1], start, sweep):
        return False
    return not any(
        _same_uv(uv, end) for end in _round_endpoints(entity, kind, frame))


def _nearest_intersection(uv, entities: Sequence, tol: float):
    """``(SnapTarget, dist)`` of the nearest curve-curve crossing in range."""
    lines = []
    rounds = []
    for item in entities or ():
        kind = overlay_kind(item)
        if kind == 'line':
            ends = _line_ends(item)
            if ends is not None:
                lines.append((item, ends))
        elif kind in ('arc', 'circle'):
            frame = _circle_frame(item)
            if frame is not None:
                rounds.append((item, kind, frame))
    best = None
    best_d = float('inf')

    def consider(left, right, at) -> None:
        nonlocal best, best_d
        if at is None:
            return
        dist = math.hypot(uv[0] - at[0], uv[1] - at[1])
        if dist > tol or dist >= best_d - 1e-12:
            return
        best = (_intersection_target(left, right, at), dist)
        best_d = dist

    for i, (left, left_ends) in enumerate(lines):
        for right, right_ends in lines[i + 1:]:
            consider(left, right, _segment_crossing(
                left_ends[0], left_ends[1], right_ends[0], right_ends[1]))
        for round_ent, rkind, frame in rounds:
            center, radius = frame
            for at in _line_circle_points(
                    left_ends[0], left_ends[1], center, radius):
                if _round_holds(round_ent, rkind, frame, at):
                    consider(left, round_ent, at)
    for i, (left, lkind, lframe) in enumerate(rounds):
        for right, rkind, rframe in rounds[i + 1:]:
            for at in _circle_circle_points(
                    lframe[0], lframe[1], rframe[0], rframe[1]):
                if (
                        _round_holds(left, lkind, lframe, at)
                        and _round_holds(right, rkind, rframe, at)):
                    consider(left, right, at)
    return best


def _nearest_on_segment(uv, start, end):
    ax, ay = start
    bx, by = end
    dx, dy = bx - ax, by - ay
    span2 = dx * dx + dy * dy
    if span2 < 1e-24:
        at = (ax, ay)
        return at, math.hypot(uv[0] - ax, uv[1] - ay)
    t = ((uv[0] - ax) * dx + (uv[1] - ay) * dy) / span2
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    at = (ax + t * dx, ay + t * dy)
    return at, math.hypot(uv[0] - at[0], uv[1] - at[1])


def _nearest_on_circle(uv, center, radius: float):
    dx = uv[0] - center[0]
    dy = uv[1] - center[1]
    radial = math.hypot(dx, dy)
    if radial < 1e-15:
        at = (center[0] + radius, center[1])
        return at, radius
    scale = radius / radial
    at = (center[0] + dx * scale, center[1] + dy * scale)
    return at, abs(radial - radius)


def _nearest_on_entity(uv, entity):
    kind = overlay_kind(entity)
    if kind == 'line':
        ends = _line_ends(entity)
        if ends is None:
            return None
        return _nearest_on_segment(uv, ends[0], ends[1])
    if kind in ('arc', 'circle'):
        frame = _circle_frame(entity)
        if frame is None:
            return None
        center, radius = frame
        at, dist = _nearest_on_circle(uv, center, radius)
        if kind == 'arc':
            start = getattr(entity, 'start_angle', None)
            sweep = getattr(entity, 'sweep_angle', None)
            try:
                start = float(start)
                sweep = float(sweep)
            except (TypeError, ValueError):
                return at, dist
            if not _angle_on_arc(
                    at[0], at[1], center[0], center[1], start, sweep):
                return None
        return at, dist
    return None


def _on_curve_target(entity, uv) -> SnapTarget:
    name = _curve_name_for(entity)
    return SnapTarget(
        kind=KIND_ON_CURVE,
        uv=tuple(uv),
        role='on_curve',
        entity=entity,
        line_name=name,
        entity_name=name or _entity_name(entity),
        lineno=int(getattr(entity, 'lineno', 0) or 0),
    )


def _nearest_on_curve(uv, entities: Sequence, tol: float):
    """``(SnapTarget, dist)`` of the nearest line / arc / circle in range."""
    best = None
    best_d = float('inf')
    for item in entities or ():
        if overlay_kind(item) == 'point':
            continue
        got = _nearest_on_entity(uv, item)
        if got is None:
            continue
        at, dist = got
        if dist > tol or dist >= best_d - 1e-12:
            continue
        best = (_on_curve_target(item, at), dist)
        best_d = dist
    return best


def hv_kind(target) -> Optional[str]:
    """``horizontal`` / ``vertical`` when ``target`` is an H/V snap."""
    kind = str(getattr(target, 'kind', '') or '') if target is not None else ''
    if kind in HV_KINDS:
        return kind
    return None


def tangent_kind(target) -> Optional[str]:
    """``tangent`` when ``target`` is a tangent-inference snap."""
    kind = str(getattr(target, 'kind', '') or '') if target is not None else ''
    if kind == KIND_TANGENT:
        return kind
    return None


def _linking_non_hv(target) -> bool:
    """True when ``target`` would write a non-H/V snap relation."""
    if target is None or hv_kind(target):
        return False
    kind = str(getattr(target, 'kind', '') or '')
    return kind in SNAP_KINDS


def link_not_added_status(summary: str, error: str, *targets) -> str:
    """``<summary> — H not added: <error>`` (or V, or T, or ``relation(s) not added``).

    The ``✗ `` prefix is applied by ``show_message(error=True)``.
    ``targets`` are snap targets in writer order (end, then start).
    H vs V comes from ``hv_kind``, T from ``tangent_kind``, not from
    parsing ``error``. A linking non-H/V snap plus H/V or T reads
    ``relations not added`` because ``link=False`` drops every
    relation.
    """
    letter = ''
    linking = False
    for target in targets:
        kind = hv_kind(target)
        if kind and not letter:
            letter = 'H' if kind == KIND_HORIZONTAL else 'V'
        elif tangent_kind(target) and not letter:
            letter = 'T'
        elif _linking_non_hv(target):
            linking = True
    if letter and linking:
        fragment = 'relations not added'
    elif letter:
        fragment = f'{letter} not added'
    else:
        fragment = 'relation not added'
    # Tangent summaries already end with a period; strip it so the
    # status is ``Drew a line on XY — T not added``, not ``XY. —``.
    if letter == 'T':
        trimmed = str(summary or '').rstrip()
        if trimmed.endswith('.'):
            summary = trimmed[:-1]
    return f'{summary} — {fragment}: {error}'


def _hv_scale(px_per_m) -> float:
    try:
        scale = float(px_per_m) if px_per_m else DEFAULT_PX_PER_M
    except (TypeError, ValueError):
        scale = DEFAULT_PX_PER_M
    if scale <= 0.0:
        return DEFAULT_PX_PER_M
    return scale


def hv_snap(start_uv, end_uv, *,
            angle_deg: float = HV_SNAP_ANGLE_DEG,
            px_per_m: float = DEFAULT_PX_PER_M) -> Optional[SnapTarget]:
    """Snap ``end_uv`` onto H or V through ``start_uv``, or None.

    The free end must sit within :data:`SNAP_HIT_PX` of the H or V
    line through the fixed end at ``px_per_m``, and the segment
    angle must stay within :data:`HV_SNAP_ANGLE_DEG` (a ceiling so
    a short diagonal does not snap). A zero-length segment does
    not snap. The snapped UV keeps the free coordinate (X on
    horizontal, Y on vertical) so the cursor still sets length.
    """
    start = _uv_pair(start_uv)
    end = _uv_pair(end_uv)
    if start is None or end is None:
        return None
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = math.hypot(dx, dy)
    if length <= 1e-15:
        return None
    try:
        tol = abs(float(angle_deg))
    except (TypeError, ValueError):
        tol = HV_SNAP_ANGLE_DEG
    if tol <= 0.0:
        return None
    hit_m = SNAP_HIT_PX / _hv_scale(px_per_m)
    angle = abs(math.degrees(math.atan2(dy, dx)))
    if angle > 90.0:
        angle = 180.0 - angle
    # A constructed 3° point can land a few ulps over the nominal
    # tolerance after atan2. Keep the advertised boundary inclusive.
    bound = tol + 1e-9
    if angle <= bound and abs(dy) <= hit_m + 1e-15:
        return SnapTarget(kind=KIND_HORIZONTAL, uv=(end[0], start[1]))
    if (90.0 - angle) <= bound and abs(dx) <= hit_m + 1e-15:
        return SnapTarget(kind=KIND_VERTICAL, uv=(start[0], end[1]))
    return None


def _start_curve(start_target, entities: Sequence = (),
                 *, px_per_m: float = DEFAULT_PX_PER_M):
    """The overlay arc/circle a start snap names, or None.

    The endpoint mark carries the curve. A chained start from a
    point that already sits on an arc end (or on a circle) is the
    cheap fallback — same UV, no constraint parse. On-circle uses
    the snap hit, not a 1e-9 m exact.
    """
    if start_target is None:
        return None
    entity = getattr(start_target, 'entity', None)
    if overlay_kind(entity) in ('arc', 'circle'):
        return entity
    contact = _uv_pair(getattr(start_target, 'uv', None))
    if contact is None:
        return None
    hit_m = SNAP_HIT_PX / _hv_scale(px_per_m)
    for item in entities or ():
        kind = overlay_kind(item)
        if kind == 'arc':
            frame = _circle_frame(item)
            if frame is None:
                continue
            if any(_same_uv(contact, end)
                   for end in _round_endpoints(item, kind, frame)):
                return item
        elif kind == 'circle':
            frame = _circle_frame(item)
            if frame is None:
                continue
            center, radius = frame
            dist = math.hypot(contact[0] - center[0], contact[1] - center[1])
            if abs(dist - radius) <= hit_m + 1e-15:
                return item
    return None


def _contact_role(curve, contact, start_target) -> str:
    """``start`` / ``end`` at the contact, or empty when both rays apply.

    Prefers the start-target role when that entity is this curve.
    Otherwise an exact 1e-12 match against the arc ends. A snap-hit
    nearest-end band is not used: ``_start_curve`` already requires
    that exact match before the pointer path reaches here.
    """
    kind = overlay_kind(curve)
    if kind != 'arc':
        return ''
    entity = getattr(start_target, 'entity', None) if start_target else None
    role = str(getattr(start_target, 'role', '') or '') if start_target else ''
    if entity is curve and role in ('start', 'end'):
        return role
    frame = _circle_frame(curve)
    if frame is None:
        return ''
    ends = _round_endpoints(curve, kind, frame)
    if len(ends) != 2 or contact is None:
        return ''
    d0 = math.hypot(contact[0] - ends[0][0], contact[1] - ends[0][1])
    d1 = math.hypot(contact[0] - ends[1][0], contact[1] - ends[1][1])
    if d0 <= 1e-12 and d0 <= d1:
        return 'start'
    if d1 <= 1e-12:
        return 'end'
    return ''


def _continuation_tangent(curve, ux: float, uy: float, role: str = ''):
    """Unit tangent in the G1-smooth direction, or None for both.

    At the end: ``sign(sweep) · (-uy, ux)``. At the start: the
    opposite, so the line leaves away from the arc instead of
    forming a 0° cusp. A circle (or an unparsed / mid-arc start)
    accepts both directions and returns None.
    """
    if overlay_kind(curve) != 'arc' or role not in ('start', 'end'):
        return None
    ccw = (-uy, ux)
    sweep = getattr(curve, 'sweep_angle', None)
    try:
        sweep = float(sweep)
    except (TypeError, ValueError):
        return None
    if sweep == 0.0 or not math.isfinite(sweep):
        return None
    sign = 1.0 if sweep > 0.0 else -1.0
    end_t = (sign * ccw[0], sign * ccw[1])
    if role == 'start':
        return (-end_t[0], -end_t[1])
    return end_t


def tangent_snap(start_target, start_uv, end_uv,
                 px_per_m: float = DEFAULT_PX_PER_M,
                 *,
                 angle_deg: float = HV_SNAP_ANGLE_DEG,
                 entities: Sequence = ()) -> Optional[SnapTarget]:
    """Snap ``end_uv`` onto the curve tangent at the start, or None.

    The start snap must name an arc or circle, or sit on one (a
    chained tangent-joined end). Only the G1-smooth ray snaps on
    an arc (start uses ``−sign(sweep)·(-uy, ux)``, end uses
    ``sign(sweep)·(-uy, ux)``). A circle or an unparsed sweep
    accepts both directions. Past about
    :data:`TANGENT_ANGLE_ONLY_PX` of line length the 3° cone is
    the only window; shorter lines also need the 8 px band. A
    zero-length segment, a start at the centre, or a start that
    is not on a curve does not snap. The snapped UV is the
    projection onto the tangent ray so the cursor still sets
    length.
    """
    curve = _start_curve(start_target, entities, px_per_m=px_per_m)
    if curve is None:
        return None
    frame = _circle_frame(curve)
    if frame is None:
        return None
    contact = _uv_pair(getattr(start_target, 'uv', None)) or _uv_pair(start_uv)
    end = _uv_pair(end_uv)
    if contact is None or end is None:
        return None
    center, _radius = frame
    rx = contact[0] - center[0]
    ry = contact[1] - center[1]
    radial = math.hypot(rx, ry)
    if radial <= 1e-15:
        return None
    ux, uy = rx / radial, ry / radial
    dx = end[0] - contact[0]
    dy = end[1] - contact[1]
    length = math.hypot(dx, dy)
    if length <= 1e-15:
        return None
    try:
        tol = abs(float(angle_deg))
    except (TypeError, ValueError):
        tol = HV_SNAP_ANGLE_DEG
    if tol <= 0.0:
        return None
    scale = _hv_scale(px_per_m)
    hit_m = SNAP_HIT_PX / scale
    # Angle from the tangent line: 0 when along the tangent, 90
    # when radial. |dir · radial| = |dir| sin(θ_from_tangent).
    offset = abs(dx * ux + dy * uy)
    length_px = length * scale
    if length_px + 1e-12 < TANGENT_ANGLE_ONLY_PX:
        if offset > hit_m + 1e-15:
            return None
    sin_theta = min(1.0, offset / length)
    angle = math.degrees(math.asin(sin_theta))
    bound = tol + 1e-9
    if angle > bound:
        return None
    role = _contact_role(curve, contact, start_target)
    direction = _continuation_tangent(curve, ux, uy, role)
    if direction is None:
        tx, ty = -uy, ux
        along = dx * tx + dy * ty
        if along < 0.0:
            tx, ty = -tx, -ty
            along = -along
    else:
        tx, ty = direction
        along = dx * tx + dy * ty
    if along <= 1e-15:
        return None
    projected = (contact[0] + along * tx, contact[1] + along * ty)
    name = _curve_name_for(curve)
    return SnapTarget(
        kind=KIND_TANGENT,
        uv=projected,
        role='tangent',
        entity=curve,
        line_name=name,
        entity_name=name or _entity_name(curve),
        lineno=int(getattr(curve, 'lineno', 0) or 0),
    )


def pointer_snap(uv, entities: Sequence, *,
                 start_uv=None, start_target=None,
                 skip: bool = False, snap_on: bool = True,
                 px_per_m: float = DEFAULT_PX_PER_M,
                 allow_on_curve: bool = True):
    """Point snap, then tangent, then H/V. Ctrl or snap-off returns ``(uv, None)``.

    ``start_uv`` is the fixed end of the in-progress line (press, or
    the un-dragged endpoint). ``start_target`` is the snap at that
    end; tangent inference needs the source arc or circle it
    carries (or a point already on that end). Without ``start_uv``,
    only point snap runs. Without a curve at the start, tangent
    does not run. ``allow_on_curve`` follows the viewport
    placement gate.
    """
    parsed = _uv_pair(uv)
    if parsed is None:
        return uv, None
    if skip or not snap_on:
        return parsed, None
    target = snap_target_at(
        parsed, entities, px_per_m=px_per_m,
        allow_on_curve=allow_on_curve)
    if target is not None:
        return target.uv, target
    tangent = tangent_snap(
        start_target, start_uv, parsed, px_per_m, entities=entities)
    if tangent is not None:
        return tangent.uv, tangent
    hv = hv_snap(start_uv, parsed, px_per_m=px_per_m)
    if hv is not None:
        return hv.uv, hv
    return parsed, None


def apply_spans(text: str, edits: Sequence) -> str:
    """Apply ``replace_spans`` tuples to a string, last span first."""
    parsed = list(edits or ())
    for start, end, expected, replacement in sorted(
            parsed, key=lambda edit: edit[0], reverse=True):
        if text[start:end] != expected:
            raise ValueError('span expected text does not match')
        text = text[:start] + replacement + text[end:]
    return text


def _has_hv_constraint(func_node, kind, line_name) -> bool:
    """True when ``sk.constrain(sk.{kind}({line_name}))`` is already written."""
    if func_node is None or not kind or not line_name:
        return False
    want = str(kind)
    name = str(line_name)
    for stmt in getattr(func_node, 'body', ()) or ():
        call = getattr(stmt, 'value', None)
        if not isinstance(call, ast.Call):
            continue
        outer = call.func
        if not (isinstance(outer, ast.Attribute) and outer.attr == 'constrain'):
            continue
        if not call.args:
            continue
        inner = call.args[0]
        if not isinstance(inner, ast.Call):
            continue
        inner_func = inner.func
        if not (
                isinstance(inner_func, ast.Attribute)
                and inner_func.attr == want):
            continue
        if not inner.args:
            continue
        arg = inner.args[0]
        if isinstance(arg, ast.Name) and arg.id == name:
            return True
        if isinstance(arg, ast.Constant) and arg.value == name:
            return True
    return False


def _has_tangent_constraint(func_node, line_name, curve_name) -> bool:
    """True when ``sk.constrain(sk.tangent({line_name}, {curve_name}))`` exists."""
    if func_node is None or not line_name or not curve_name:
        return False
    line = str(line_name)
    curve = str(curve_name)
    for stmt in getattr(func_node, 'body', ()) or ():
        call = getattr(stmt, 'value', None)
        if not isinstance(call, ast.Call):
            continue
        outer = call.func
        if not (isinstance(outer, ast.Attribute) and outer.attr == 'constrain'):
            continue
        for arg in call.args:
            if not isinstance(arg, ast.Call):
                continue
            inner = arg.func
            if not (isinstance(inner, ast.Attribute) and inner.attr == 'tangent'):
                continue
            if len(arg.args) < 2:
                continue
            left, right = _ast_name(arg.args[0]), _ast_name(arg.args[1])
            if {left, right} == {line, curve}:
                return True
    return False


def _ast_name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _has_on_curve_constraint(func_node, point_name, curve_name) -> bool:
    """True when ``sk.on_curve({point_name}, {curve_name})`` is already written."""
    if func_node is None or not point_name or not curve_name:
        return False
    point = str(point_name)
    curve = str(curve_name)
    for stmt in getattr(func_node, 'body', ()) or ():
        call = getattr(stmt, 'value', None)
        if not isinstance(call, ast.Call):
            continue
        outer = call.func
        if not (isinstance(outer, ast.Attribute) and outer.attr == 'constrain'):
            continue
        for arg in call.args:
            if not isinstance(arg, ast.Call):
                continue
            inner = arg.func
            if not (isinstance(inner, ast.Attribute) and inner.attr == 'on_curve'):
                continue
            if len(arg.args) < 2:
                continue
            if _ast_name(arg.args[0]) == point and _ast_name(arg.args[1]) == curve:
                return True
    return False


def _line_offset(source: str, lineno: int) -> int:
    """0-based character offset of the start of 1-based ``lineno``."""
    if lineno <= 1:
        return 0
    seen = 1
    for i, ch in enumerate(source):
        if ch == '\n':
            seen += 1
            if seen == lineno:
                return i + 1
    return len(source)


def _insert_span(source: str, offset: int, text: str) -> tuple:
    return (offset, offset, '', text)


def _naming_span(source: str, entity, name: str) -> Optional[tuple]:
    """Non-overlapping ``Name = `` prefix on a bare ``sk.*`` call."""
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    if lineno < 1:
        return None
    lines = source.splitlines()
    if lineno > len(lines):
        return None
    original = lines[lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    starters = ('sk.line(', 'sk.point(', 'sk.circle(', 'sk.arc(')
    if not stripped.startswith(starters):
        return None
    if stripped.startswith(f'{name} = '):
        return None
    start = _line_offset(source, lineno) + len(indent)
    return _insert_span(source, start, f'{name} = ')


def _block_insert_span(source: str, func_node, lines: Sequence[str]) -> tuple:
    indent = _body_indent(source, func_node)
    last = func_node.body[-1]
    if isinstance(last, ast.Return):
        lineno = last.lineno
    else:
        lineno = (last.end_lineno or last.lineno) + 1
    offset = _line_offset(source, lineno)
    block = ''.join(f'{indent}{line}\n' for line in lines)
    return _insert_span(source, offset, block)


def _same_uv(left, right) -> bool:
    """True when both ends resolve to the same sketch coordinate."""
    a = _uv_pair(left)
    b = _uv_pair(right)
    if a is None or b is None:
        return False
    return abs(a[0] - b[0]) <= 1e-12 and abs(a[1] - b[1]) <= 1e-12


def _resolved_end_uv(minted, target: Optional[SnapTarget], fallback):
    """Coordinate after resolve: minted point, else the snap, else the stroke."""
    if minted is not None:
        return minted
    if target is not None:
        at = _uv_pair(getattr(target, 'uv', None))
        if at is not None:
            return at
    return fallback


def _name_assign_lineno(func, name: str) -> int:
    """First ``Name =`` in ``func``, or 0 when the name is not assigned."""
    if func is None or not name:
        return 0
    for stmt in getattr(func, 'body', ()) or ():
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if isinstance(target, ast.Name) and target.id == name:
            return int(stmt.lineno or 0)
    return 0


def _resolve_end(target: Optional[SnapTarget], uv, *,
                 link: bool, used: set[str],
                 naming: list, relations: list,
                 func_node=None, dropped: list | None = None,
                 source: str = '', minted: dict | None = None
                 ) -> tuple[str, Optional[tuple]]:
    """``(write_name, new_point_uv_or_None)``.

    A reuse returns the existing name and no new point. Origin and
    midpoint mint a point at the exact target and, when ``link``, a
    relation. Unlinked writes still land on the snapped coordinate.
    """
    coord = tuple(target.uv) if target is not None else tuple(uv)
    if not link or target is None:
        name = _next_point_names(used, 1)[0]
        return name, coord

    if target.kind in (KIND_ENDPOINT, KIND_POINT) and target.point_name:
        return target.point_name, None
    if target.kind == KIND_CENTRE and target.point_name:
        return target.point_name, None
    if target.kind == KIND_ORIGIN:
        name = _next_point_names(used, 1)[0]
        relations.append(f'sk.constrain(sk.coincident({name}, sk.origin))')
        return name, coord
    if target.kind == KIND_MIDPOINT:
        name = _next_point_names(used, 1)[0]
        line_name = _ensure_curve_name(
            target.line_name, target.entity, used, naming, func_node,
            dropped=dropped, source=source, minted=minted)
        if line_name:
            relations.append(f'sk.constrain(sk.midpoint({name}, {line_name}))')
        return name, coord
    if target.kind == KIND_INTERSECTION:
        name = _next_point_names(used, 1)[0]
        first = _ensure_curve_name(
            target.line_name, target.entity, used, naming, func_node,
            dropped=dropped, source=source, minted=minted)
        second = _ensure_curve_name(
            target.other_name, target.other_entity, used, naming, func_node,
            dropped=dropped, source=source, minted=minted)
        if first and second:
            relations.append(
                f'sk.constrain(sk.on_curve({name}, {first}), '
                f'sk.on_curve({name}, {second}))')
        return name, coord
    if target.kind == KIND_ON_CURVE:
        name = _next_point_names(used, 1)[0]
        curve = _ensure_curve_name(
            target.line_name, target.entity, used, naming, func_node,
            dropped=dropped, source=source, minted=minted)
        if curve:
            relations.append(f'sk.constrain(sk.on_curve({name}, {curve}))')
        return name, coord

    name = _next_point_names(used, 1)[0]
    return name, coord


def _curve_cache_key(entity):
    """Stable key for one overlay entity within a single write (N5)."""
    if entity is None:
        return None
    key = str(getattr(entity, 'key', '') or '')
    if key:
        return ('key', key)
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    if lineno:
        return ('lineno', lineno, type(entity).__name__)
    return ('id', id(entity))


def _ident_in_source_text(name: str, text: str) -> bool:
    """True when ``name`` is a Python identifier in ``text``."""
    if not name or not text:
        return False
    n = len(name)
    i = 0
    while True:
        i = text.find(name, i)
        if i < 0:
            return False
        before = text[i - 1] if i else ''
        after = text[i + n] if i + n < len(text) else ''
        if (not before.isalnum() and before != '_') and (
                not after.isalnum() and after != '_'):
            return True
        i += n


def _curve_name_can_bind(name: str, entity, func_node, source: str,
                         naming: list) -> bool:
    """True when ``name`` is already assigned or a naming span can bind it."""
    if not name:
        return False
    if _name_assign_lineno(func_node, name):
        return True
    if any(bound == name for _entity, bound in naming):
        return True
    if entity is None or not source:
        return False
    return _naming_span(source, entity, name) is not None


def _naming_used_in(naming: list, texts: Sequence[str]) -> list:
    """Drop naming spans whose name never made it into a written relation.

    An intersection that binds one curve and not the other must not
    rename the first curve while the status says nothing was added.
    """
    blob = '\n'.join(str(text) for text in texts or () if text)
    if not blob:
        return []
    return [
        (entity, name) for entity, name in naming
        if _ident_in_source_text(name, blob)
    ]


def _ensure_curve_name(name: str, entity, used: set[str], naming: list,
                       func_node=None, dropped: list | None = None,
                       source: str = '', minted: dict | None = None) -> str:
    """Existing write name, or a form-A variable plus a naming span.

    Returns ``''`` and records ``dropped`` when no source span can bind
    the target (fillet arc, chamfer line, polyline edge). Caches the
    minted name per entity so one write names the same curve once (N5).
    """
    cache_key = _curve_cache_key(entity)
    if minted is not None and cache_key is not None and cache_key in minted:
        cached = minted[cache_key]
        if not cached and dropped is not None:
            dropped.append('unbound')
        return cached

    def drop() -> str:
        if dropped is not None:
            dropped.append('unbound')
        if minted is not None and cache_key is not None:
            minted[cache_key] = ''
        return ''

    def remember(bound: str) -> str:
        if minted is not None and cache_key is not None:
            minted[cache_key] = bound
        return bound

    if name:
        if _curve_name_can_bind(name, entity, func_node, source, naming):
            if (
                    entity is not None
                    and not _name_assign_lineno(func_node, name)
                    and not any(bound == name for _entity, bound in naming)
                    and source
                    and _naming_span(source, entity, name) is not None):
                naming.append((entity, name))
            return remember(name)
        return drop()
    if entity is None:
        return drop()
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    bound = _variable_for_auto_name(func_node, lineno, used)
    if not bound or not _curve_name_can_bind(
            bound, entity, func_node, source, naming):
        return drop()
    naming.append((entity, bound))
    return remember(bound)


def _is_endpoint_of(point_name: str, entity) -> bool:
    if not point_name or not isinstance(entity, OverlayLine):
        return False
    return point_name in (entity.start_name, entity.end_name)


def _drag_owns_curve(drag, entity, point_name: str) -> bool:
    """True when ``entity`` is the line whose endpoint is being dragged."""
    if entity is None:
        return False
    if _is_endpoint_of(point_name, entity):
        return True
    line = getattr(drag, 'line', None)
    if line is None:
        return False
    if entity is line:
        return True
    if not (isinstance(entity, OverlayLine) and isinstance(line, OverlayLine)):
        return False
    left = int(getattr(line, 'lineno', 0) or 0)
    right = int(getattr(entity, 'lineno', 0) or 0)
    if left and left == right:
        return True
    name = str(getattr(line, 'write_name', '') or '')
    other = str(getattr(entity, 'write_name', '') or '')
    return bool(name and name == other)


def _on_curve_constrain(point: str, names: Sequence[str]) -> str:
    args = ', '.join(f'sk.on_curve({point}, {name})' for name in names if name)
    return f'sk.constrain({args})'


def _collect_naming(source: str, items: Sequence) -> list:
    spans = []
    for entity, name in items:
        span = _naming_span(source, entity, name)
        if span is not None:
            spans.append(span)
    return spans


def _sitting(source: str, placed):
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree, None, None
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a sketch to.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.'), None, None
    target = _sitting_function(tree, part, placed)
    return tree, part, target


def apply_snapped_stroke(source: str, placed, stroke: SketchStroke,
                         start_target: Optional[SnapTarget] = None,
                         end_target: Optional[SnapTarget] = None,
                         *,
                         link: bool = True,
                         construction: bool = False
                         ) -> 'SourceEdit | Refusal':
    """Write ``stroke`` with optional snap reuse / relations.

    One :class:`SourceEdit` whose ``edits`` are the ``replace_spans``
    batch. Does not call :func:`apply_stroke` or
    :func:`apply_constraint`. A line, centerline, or construction
    stroke is bound by variable only (no ``name=``).
    """
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face (part.plane_from_face).')
    kind = getattr(stroke, 'kind', '') if stroke is not None else ''
    if kind == 'point':
        return _apply_snapped_point(
            source, placed, stroke, end_target or start_target, link=link)
    construction = bool(construction or kind == 'centerline')
    if stroke is None or kind not in ('line', 'centerline'):
        from kenforma.ui.sketch_emit import apply_stroke
        return apply_stroke(source, placed, stroke)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a sketch to.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    original = source
    unit, source, tree = _ensure_length_unit(source, tree)
    handle = face_handle(placed)
    if handle is not None:
        plane_expr = f'{part}.plane_from_face({handle!r})'
        where = handle
        func = _sitting_function(tree, part, placed)
    else:
        plane = plane_name(placed)
        if plane not in SUPPORTED_SKETCH_PLANES:
            return Refusal(
                f'{plane!r} is not a reference plane.',
                f'Use one of: {", ".join(SUPPORTED_SKETCH_PLANES)}.')
        offset = plane_offset_si(placed)
        plane_expr = _plane_expression(part, plane, offset, unit)
        where = plane
        func = _sitting_function(tree, part, placed)
    if func is None and int(getattr(placed, 'sketch_lineno', 0) or 0):
        from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
        return Refusal(SITTING_GONE, SITTING_GONE_FIX)
    context_expr = _context_plane_expr(part, placed)
    if context_expr:
        plane_expr = context_expr

    used = reserved_sketch_names(source, func) if func is not None else set()
    used |= _module_bindings(tree)
    naming: list = []
    relations: list = []
    dropped: list = []
    minted: dict = {}
    start_name, start_uv = _resolve_end(
        start_target, stroke.start, link=link, used=used,
        naming=naming, relations=relations, func_node=func,
        dropped=dropped, source=source, minted=minted)
    end_name, end_uv = _resolve_end(
        end_target, stroke.end, link=link, used=used,
        naming=naming, relations=relations, func_node=func,
        dropped=dropped, source=source, minted=minted)
    if start_name == end_name or _same_uv(
            _resolved_end_uv(start_uv, start_target, stroke.start),
            _resolved_end_uv(end_uv, end_target, stroke.end)):
        return Refusal(
            'That stroke has no length.',
            'Pick a second point, or hold Ctrl to skip the snap.')

    hv = hv_kind(end_target) or hv_kind(start_target) if link else None
    tangent = None
    if link:
        if tangent_kind(end_target):
            tangent = end_target
        elif tangent_kind(start_target):
            tangent = start_target

    body = []
    if start_uv is not None:
        body.append(_point_text(start_name, start_uv, unit))
    if end_uv is not None:
        body.append(_point_text(end_name, end_uv, unit))
    if construction:
        line_name = _fresh_ident(used, 'line')
        cl_name = _fresh_ident(used, 'cl')
        body.append(f'{line_name} = sk.line({start_name}, {end_name})')
        body.append(f'{cl_name} = sk.construction({line_name})')
    else:
        line_name = _fresh_ident(used, 'line')
        body.append(f'{line_name} = sk.line({start_name}, {end_name})')
    if link:
        body.extend(relations)
        if (hv and line_name
                and not _has_hv_constraint(func, hv, line_name)):
            body.append(f'sk.constrain(sk.{hv}({line_name}))')
        if tangent and line_name:
            curve = _ensure_curve_name(
                tangent.line_name, tangent.entity, used, naming, func,
                dropped=dropped, source=source, minted=minted)
            if curve and not _has_tangent_constraint(func, line_name, curve):
                body.append(f'sk.constrain(sk.tangent({line_name}, {curve}))')

    from kenforma.ui.sketch_plane_command import text_change_span

    tangent_name = ''
    if tangent is not None:
        tangent_name = (
            getattr(tangent, 'line_name', '')
            or getattr(tangent, 'entity_name', '')
            or _curve_name_for(getattr(tangent, 'entity', None)))
    summary = (
        UNBOUND_CURVE_STATUS if dropped else (
            f'Drew a centerline on {where}.' if construction
            else (
                f'Drew a line on {where} — tangent to {tangent_name}.'
                if tangent_name else f'Drew a line on {where}.')))

    if func is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part, plane_expr, fn, body)
        span = text_change_span(original, text)
        edits = (span,) if span is not None else ()
        return SourceEdit(
            text=text, call_line=call_line,
            summary=summary,
            edits=edits, base=original,
            created=(line_name,),
        )

    name_spans = _collect_naming(source, _naming_used_in(naming, body))
    insert = _block_insert_span(source, func, body)
    local = tuple(name_spans) + (insert,)
    text = apply_spans(source, local)
    if original != source:
        span = text_change_span(original, text)
        edits = (span,) if span is not None else ()
        base = original
    else:
        edits = local
        base = source
    call_line = func.body[-1].lineno + len(body) - 1
    lineno = _assignment_lineno(func)
    return SourceEdit(
        text=text, call_line=call_line,
        summary=summary,
        edits=edits, base=base,
        created=(line_name,),
        sketch_lineno=lineno,
        sketch_function=str(getattr(func, 'name', '') or ''),
        sketch_body_key=_body_key_after_write(text, lineno),
    )


def _apply_snapped_point(source: str, placed, stroke: SketchStroke,
                         target: Optional[SnapTarget], *,
                         link: bool) -> 'SourceEdit | Refusal':
    """One click, one ``sk.point``. Snap writes the same links Line uses."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a sketch to.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')
    original = source
    unit, source, tree = _ensure_length_unit(source, tree)
    handle = face_handle(placed)
    if handle is not None:
        plane_expr = f'{part}.plane_from_face({handle!r})'
        where = handle
        func = _sitting_function(tree, part, placed)
    else:
        plane = plane_name(placed)
        if plane not in SUPPORTED_SKETCH_PLANES:
            return Refusal(
                f'{plane!r} is not a reference plane.',
                f'Use one of: {", ".join(SUPPORTED_SKETCH_PLANES)}.')
        offset = plane_offset_si(placed)
        plane_expr = _plane_expression(part, plane, offset, unit)
        where = plane
        func = _sitting_function(tree, part, placed)
    if func is None and int(getattr(placed, 'sketch_lineno', 0) or 0):
        from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
        return Refusal(SITTING_GONE, SITTING_GONE_FIX)
    context_expr = _context_plane_expr(part, placed)
    if context_expr:
        plane_expr = context_expr

    used = reserved_sketch_names(source, func) if func is not None else set()
    used |= _module_bindings(tree)
    naming: list = []
    relations: list = []
    dropped: list = []
    minted: dict = {}
    coord = tuple(target.uv) if target is not None else tuple(stroke.start)
    name = _next_point_names(used, 1)[0]
    if link and target is not None:
        if target.kind in (KIND_ENDPOINT, KIND_POINT, KIND_CENTRE) and (
                target.point_name):
            relations.append(
                f'sk.constrain(sk.coincident({name}, {target.point_name}))')
        elif target.kind == KIND_ORIGIN:
            relations.append(f'sk.constrain(sk.coincident({name}, sk.origin))')
        elif target.kind == KIND_MIDPOINT:
            line_name = _ensure_curve_name(
                target.line_name, target.entity, used, naming, func,
                dropped=dropped, source=source, minted=minted)
            if line_name:
                relations.append(
                    f'sk.constrain(sk.midpoint({name}, {line_name}))')
        elif target.kind == KIND_INTERSECTION:
            first = _ensure_curve_name(
                target.line_name, target.entity, used, naming, func,
                dropped=dropped, source=source, minted=minted)
            second = _ensure_curve_name(
                target.other_name, target.other_entity, used, naming, func,
                dropped=dropped, source=source, minted=minted)
            if first and second:
                relations.append(_on_curve_constrain(name, (first, second)))
        elif target.kind == KIND_ON_CURVE:
            curve = _ensure_curve_name(
                target.line_name, target.entity, used, naming, func,
                dropped=dropped, source=source, minted=minted)
            if curve:
                relations.append(_on_curve_constrain(name, (curve,)))
    body = [_point_text(name, coord, unit)]
    if link:
        body.extend(relations)

    from kenforma.ui.sketch_plane_command import text_change_span

    summary = (
        UNBOUND_CURVE_STATUS if dropped
        else f'Placed a point on {where}.')

    if func is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part, plane_expr, fn, body)
        span = text_change_span(original, text)
        edits = (span,) if span is not None else ()
        return SourceEdit(
            text=text, call_line=call_line,
            summary=summary,
            edits=edits, base=original,
        )

    name_spans = _collect_naming(source, _naming_used_in(naming, body))
    insert = _block_insert_span(source, func, body)
    local = tuple(name_spans) + (insert,)
    text = apply_spans(source, local)
    if original != source:
        span = text_change_span(original, text)
        edits = (span,) if span is not None else ()
        base = original
    else:
        edits = local
        base = source
    call_line = func.body[-1].lineno + len(body) - 1
    return SourceEdit(
        text=text, call_line=call_line,
        summary=summary,
        edits=edits, base=base,
    )


def apply_endpoint_drag(source: str, placed, drag: EndpointDrag, *,
                        link: bool = True
                        ) -> 'SourceEdit | Refusal':
    """Rewrite one existing endpoint onto ``drag.target``."""
    point = str(getattr(drag, 'point_name', '') or '')
    if point in ('origin', 'sk.origin'):
        return Refusal(
            'The sketch origin cannot be moved.',
            'Drag a sketched endpoint, not the origin.')
    tree, part, func = _sitting(source, placed)
    if isinstance(tree, Refusal):
        return tree
    if func is None:
        return Refusal(
            'This plane has no sketch with geometry on it yet.',
            'Draw on the overlay first, then snap an endpoint.')
    unit, source, tree = _ensure_length_unit(source, tree)
    func = _sitting_function(tree, part, placed)
    if func is None:
        return Refusal(
            'This plane has no sketch with geometry on it yet.',
            'Draw on the overlay first, then snap an endpoint.')
    used = reserved_sketch_names(source, func)
    used |= _module_bindings(tree)
    target = drag.target
    line = drag.line
    body = []
    naming: list = []
    dropped: list = []
    minted: dict = {}
    lineno = int(getattr(line, 'lineno', 0) or 0)
    span = _line_call_span(source, lineno)
    if span is None:
        return Refusal(
            'That line has no source this can rewrite.',
            'Run again (F5) and drag the endpoint once more.')
    start, end, original = span
    start_name = line.start_name
    end_name = line.end_name
    kept_uv = line.end_uv if drag.role == 'start' else line.start_uv
    if _same_uv(kept_uv, getattr(target, 'uv', None)):
        return Refusal(
            'That stroke has no length.',
            'Drag the endpoint onto a different point.')
    if hv_kind(target):
        return _apply_hv_endpoint(
            source, func, drag, target, unit, used, link=link)
    reuse = ''
    if link and target.kind in (KIND_ENDPOINT, KIND_POINT, KIND_CENTRE):
        reuse = target.point_name
    forward = False
    if reuse:
        reuse_at = _name_assign_lineno(func, reuse)
        forward = bool(reuse_at and reuse_at > lineno)
        if not forward:
            if drag.role == 'start':
                start_name = reuse
            else:
                end_name = reuse
            if start_name == end_name:
                return Refusal(
                    'That stroke has no length.',
                    'Drag the endpoint onto a different point.')
            rewritten = _rewrite_line_call(original, start_name, end_name)
            if rewritten is None:
                return Refusal(
                    'That line has no source this can rewrite.',
                    'Give it a name and run again (F5).')
            edits = ((start, end, original, rewritten),)
            text = apply_spans(source, edits)
            return SourceEdit(
                text=text, call_line=lineno,
                summary='Snapped an endpoint.',
                edits=edits, base=source,
            )

    point = drag.point_name
    if not point:
        # N6: never mint a point name onto the dragged line.
        point = line.end_name if drag.role == 'end' else line.start_name
    if not point:
        return Refusal(
            'That endpoint has no point this can rewrite.',
            'Run again (F5) and drag the endpoint once more.')
    if link and forward:
        body.append(f'sk.constrain(sk.coincident({point}, {reuse}))')
    elif link and target.kind == KIND_ORIGIN:
        body.append(f'sk.constrain(sk.coincident({point}, sk.origin))')
    elif link and target.kind == KIND_MIDPOINT:
        line_name = _ensure_curve_name(
            target.line_name, target.entity, used, naming, func,
            dropped=dropped, source=source, minted=minted)
        if line_name:
            body.append(f'sk.constrain(sk.midpoint({point}, {line_name}))')
    elif link and target.kind == KIND_INTERSECTION:
        names = []
        for name, entity in (
                (target.line_name, target.entity),
                (target.other_name, target.other_entity)):
            if _drag_owns_curve(drag, entity, point):
                continue
            bound = _ensure_curve_name(
                name, entity, used, naming, func, dropped=dropped,
                source=source, minted=minted)
            if bound and not _has_on_curve_constraint(func, point, bound):
                names.append(bound)
        if names:
            body.append(_on_curve_constrain(point, names))
    elif link and target.kind == KIND_ON_CURVE:
        if not _drag_owns_curve(drag, target.entity, point):
            curve = _ensure_curve_name(
                target.line_name, target.entity, used, naming, func,
                dropped=dropped, source=source, minted=minted)
            if curve and not _has_on_curve_constraint(func, point, curve):
                body.append(_on_curve_constrain(point, (curve,)))
    else:
        # Unlinked: move the point literal to the snapped coordinate.
        return _rewrite_point_uv(source, func, point, target.uv, unit)

    name_spans = _collect_naming(source, _naming_used_in(naming, body))
    insert = _block_insert_span(source, func, body) if body else None
    edits = tuple(name_spans) + ((insert,) if insert is not None else ())
    summary = UNBOUND_CURVE_STATUS if dropped else 'Snapped an endpoint.'
    if not edits:
        result = _rewrite_point_uv(source, func, point, target.uv, unit)
        if dropped and isinstance(result, SourceEdit):
            return SourceEdit(
                text=result.text, call_line=result.call_line,
                summary=summary, edits=result.edits, base=result.base)
        return result
    text = apply_spans(source, edits)
    return SourceEdit(
        text=text, call_line=func.body[-1].lineno,
        summary=summary,
        edits=edits, base=source,
    )


def _apply_hv_endpoint(source: str, func_node, drag: EndpointDrag,
                       target: SnapTarget, unit: str, used: set[str], *,
                       link: bool) -> 'SourceEdit | Refusal':
    """Move the dragged point onto H/V and, when ``link``, write the relation."""
    point = drag.point_name
    if not point:
        return Refusal(
            'That endpoint has no point this can rewrite.',
            'Run again (F5) and drag the endpoint once more.')
    uv_edit = _rewrite_point_uv(source, func_node, point, target.uv, unit)
    if isinstance(uv_edit, Refusal) or not link:
        return uv_edit
    line_name = drag.line.write_name
    naming: list = []
    if not line_name:
        lineno = int(getattr(drag.line, 'lineno', 0) or 0)
        line_name = _variable_for_auto_name(func_node, lineno, used)
        if not line_name:
            return Refusal(
                'That line has no name this can constrain.',
                'Give it a name and run again (F5).')
        naming.append((drag.line, line_name))
    if _has_hv_constraint(func_node, target.kind, line_name):
        return uv_edit
    body = [f'sk.constrain(sk.{target.kind}({line_name}))']
    name_spans = _collect_naming(source, naming)
    insert = _block_insert_span(source, func_node, body)
    edits = tuple(uv_edit.edits) + tuple(name_spans) + (insert,)
    return SourceEdit(
        text=apply_spans(source, edits),
        call_line=func_node.body[-1].lineno,
        summary='Snapped an endpoint.',
        edits=edits, base=source,
    )


def _rewrite_point_uv(source: str, func_node, name: str, uv, unit: str
                      ) -> 'SourceEdit | Refusal':
    """Move an existing ``sk.point`` assignment to ``uv``."""
    if str(name or '') in ('origin', 'sk.origin'):
        return Refusal(
            'The sketch origin cannot be moved.',
            'Drag a sketched endpoint, not the origin.')
    for stmt in func_node.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if not (isinstance(target, ast.Name) and target.id == name):
            continue
        lineno = stmt.lineno
        lines = source.splitlines()
        if lineno < 1 or lineno > len(lines):
            break
        original = lines[lineno - 1]
        indent = original[:len(original) - len(original.lstrip())]
        replacement = indent + _point_text(name, uv, unit)
        start = _line_offset(source, lineno)
        end = start + len(original)
        edits = ((start, end, original, replacement),)
        return SourceEdit(
            text=apply_spans(source, edits),
            call_line=lineno,
            summary='Snapped an endpoint.',
            edits=edits, base=source,
        )
    return Refusal(
        f'Point {name!r} has no source this can rewrite.',
        'Run again (F5) and drag the endpoint once more.')


def _line_call_span(source: str, lineno: int):
    """Byte span of the ``sk.line`` call that starts on ``lineno``."""
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines):
        return None
    start = _line_offset(source, lineno)
    depth = 0
    seen = False
    for index in range(lineno - 1, len(lines)):
        text = lines[index]
        for char in text:
            if char == '(':
                depth += 1
                seen = True
            elif char == ')':
                depth -= 1
        if seen and depth <= 0:
            end = _line_offset(source, index + 1) + len(text)
            return start, end, source[start:end]
    return None


def _rewrite_line_call(original: str, start_name: str, end_name: str):
    """Replace the two positional point names; keep every keyword."""
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    assigned = ''
    rest = stripped
    if ' = ' in stripped:
        left, right = stripped.split(' = ', 1)
        if right.lstrip().startswith('sk.line('):
            assigned = left + ' = '
            rest = right.lstrip()
    if not rest.startswith('sk.line('):
        return None
    open_at = rest.find('(')
    close_at = rest.rfind(')')
    if open_at < 0 or close_at < 0:
        return None
    inner = rest[open_at + 1:close_at]
    parts = [part.strip() for part in inner.split(',') if part.strip()]
    positionals = [part for part in parts if '=' not in part]
    keywords = [part for part in parts if '=' in part]
    if len(positionals) < 2:
        return None
    positionals[0] = start_name
    positionals[1] = end_name
    rebuilt = ', '.join(positionals + keywords)
    return f'{indent}{assigned}sk.line({rebuilt}){rest[close_at + 1:]}'


def _dof_standin_context(placed):
    """A DOF-only stand-in so ``context`` is defined for the link check.

    Not the live host handle ``Assembly.insert`` resolves. The check
    only ranks 2-D constraints (L111: no edge or convert-entities
    references). A blank Part supplies ``XY_plane`` so a face bind
    and a custom datum id still evaluate. Injected only when
    ``placed.context_slot`` is set.
    """
    slot = getattr(placed, 'context_slot', '') or ''
    if not slot:
        return None
    from kenforma.assembly import ContextHandle
    from kenforma.part import Part

    instance = getattr(placed, 'instance_name', '') or 'host'
    host = Part(name=instance)
    handle = ContextHandle(
        instance_name=instance,
        stable_id='XY_plane',
        kind='plane',
        host=host,
        host_part_name=getattr(host, 'name', None),
    )
    return {slot: handle}


def _last_part_sketch_function(tree, part: str):
    """Last ``@part.sketch`` on ``part``, including the context form."""
    if tree is None or isinstance(tree, Refusal) or not part:
        return None
    found = None
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            func = dec.func
            if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
                continue
            if isinstance(func.value, ast.Name) and func.value.id == part:
                found = node
    return found


def _last_registered_sketch(part):
    last = None
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        sketch = (getattr(feat, 'params', None) or {}).get('sketch')
        if sketch is not None and not isinstance(sketch, str):
            last = sketch
    return last


def _default_link_check(source: str, placed, *,
                        budget_s: float = LINK_BUDGET_S) -> LinkCheck:
    from kenforma.solver import diagnose_sketch
    from kenforma.solver.config import ConstraintSystemStatus
    from kenforma.ui.sketch_dof import (
        DOF_AUTO_DIAGNOSIS_MAX_ENTITIES, drawn_entity_count, sitting_sketch)
    from kenforma.units import execute_kenforma_source

    deadline = time.perf_counter() + budget_s
    try:
        extra = {}
        context = _dof_standin_context(placed)
        if context is not None:
            extra['context'] = context
        namespace = execute_kenforma_source(
            source, extra_globals=extra or None)
        tree = _parse(source)
        name = None if isinstance(tree, Refusal) else _part_name(tree)
        part = namespace.get(name) if name else None
        sketch = sitting_sketch(part, placed)
        # File → New / Sketch on XY writes the function but never
        # calls it, so it is not in part.features. Invoke it once.
        # In-context children use ``context['slot']``; the face-id
        # matcher does not see that form. Stroke reuse and the
        # overlay now find that function via ``_sitting_function``.
        # These two fallbacks stay gated on the stand-in so an
        # ordinary unmatched sitting sketch stays unlinked.
        if sketch is None and not isinstance(tree, Refusal) and name:
            func = _sitting_function(tree, name, placed)
            if func is None and context is not None:
                func = _last_part_sketch_function(tree, name)
            fn = namespace.get(func.name) if func is not None else None
            if callable(fn):
                fn()
                sketch = sitting_sketch(part, placed)
                if sketch is None and context is not None:
                    sketch = _last_registered_sketch(part)
    except Exception as exc:
        return LinkCheck(linked=False, error=str(exc) or 'Sketch check failed')
    if sketch is None:
        return LinkCheck(linked=False, overdefined=True)
    if drawn_entity_count(sketch) > DOF_AUTO_DIAGNOSIS_MAX_ENTITIES:
        return LinkCheck(linked=True, pending=True)
    if time.perf_counter() > deadline:
        # Past the budget: do not write a relation we have not ranked.
        return LinkCheck(linked=False, pending=True)
    try:
        status = diagnose_sketch(sketch)
    except Exception:
        return LinkCheck(linked=False, overdefined=True)
    if status is ConstraintSystemStatus.OVERCONSTRAINED:
        return LinkCheck(linked=False, overdefined=True)
    return LinkCheck(linked=True)


def check_snap_link(source: str, placed, *,
                    budget_s: float = LINK_BUDGET_S) -> LinkCheck:
    """diagnose_sketch the candidate. The kernel never refuses a snap."""
    checker = _link_check
    if checker is not None:
        try:
            got = checker(source, placed, budget_s=budget_s)
        except TypeError:
            try:
                got = checker(source, placed)
            except Exception:
                return LinkCheck(linked=False, overdefined=True)
        except Exception:
            return LinkCheck(linked=False, overdefined=True)
        if isinstance(got, LinkCheck):
            return got
        return LinkCheck(linked=bool(got), pending=False, overdefined=not got)
    return _default_link_check(source, placed, budget_s=budget_s)


__all__ = (
    'HV_KINDS',
    'HV_SNAP_ANGLE_DEG',
    'KIND_CENTRE',
    'KIND_ENDPOINT',
    'KIND_HORIZONTAL',
    'KIND_INTERSECTION',
    'KIND_MIDPOINT',
    'KIND_ON_CURVE',
    'KIND_ORIGIN',
    'KIND_POINT',
    'KIND_TANGENT',
    'KIND_VERTICAL',
    'LINK_BUDGET_S',
    'SNAP_HIT_PX',
    'SNAP_KINDS',
    'SNAP_OFF_CHIP',
    'SNAP_OFF_STATUS',
    'SNAP_OVERDEFINE_STATUS',
    'SNAP_PENDING_CHIP',
    'SNAP_SKIP_MODIFIER',
    'SKETCH_SNAP_SETTING',
    'TANGENT_ANGLE_ONLY_PX',
    'EndpointDrag',
    'LinkCheck',
    'SnapTarget',
    'apply_endpoint_drag',
    'apply_snapped_stroke',
    'apply_spans',
    'check_snap_link',
    'hv_kind',
    'hv_snap',
    'link_not_added_status',
    'pointer_snap',
    'set_link_check',
    'snap_hover',
    'snap_status',
    'snap_target_at',
    'snap_target_from_dot',
    'tangent_kind',
    'tangent_snap',
)
