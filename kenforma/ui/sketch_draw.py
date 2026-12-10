"""
kenforma.ui.sketch_draw
=======================
U1 item 4, drawing half: turn a left-drag or a click-radius into a
stroke on a *writable plane*.

No Qt. The window feeds it UV on the sitting :class:`SketchOnPlane`
and, when a stroke finishes, hands that stroke to
:mod:`kenforma.ui.sketch_emit`. Everything decidable without a display
— whether the sitting frame can author, where a ray hits the plane,
what a press/move/release means, what Esc drops — is here.

What this slice does, and what it does not
------------------------------------------
It **authors geometry on a ReferencePlane**. XY / XZ / YZ, an
``offset_plane`` of those (the frame's origin along the same normal),
and a named planar face (``part.plane_from_face('Boss.top')``) are
writable. A cylinder is not: the kernel raises
``FeatureBuildError``, and guessing a plane from an axis is worse
than a named refusal. Placement already refuses the wall; this
module will not mark one drawable.

The default tool (``auto``) is #510: a left-drag past the click
tolerance is a line; a click that does not drag starts a circle at
that centre, and the next click (or a drag from it) sets the radius.

Pinned tools, each one gesture:

- **arc** — centre-radius-sweep, matching ``sk.arc(center, radius,
  start_angle, sweep_angle)``. Click-drag from the centre to the
  start of the arc, then click the end. Sweep follows the pointer
  (CCW positive, CW negative).
- **three_point_arc** — start, end, then a point on the arc. The
  UI computes the circumcircle and writes the same ``sk.arc``
  form. Type a radius after the first two clicks; hover picks
  the bulge side.
- **tangent_arc** — start on the endpoint of an existing line
  or arc. The new arc leaves along the source tangent
  (G1-smooth, not a cusp). The mouse picks the end and the
  bend side; a pointer behind the start still writes a smooth
  join. The second click is the end. Type a radius after the
  start (hover picks the bend side), the same way 3 Point Arc
  types a radius after its first two clicks. The write is one
  ``sk.arc`` plus coincident at the start and ``sk.tangent``
  to the source. Esc drops the draft; the action is one undo.
- **rectangle** — click-drag a corner to the opposite corner. The
  kernel has no ``sk.rectangle``; the emit half writes a closed
  ``sk.line`` loop with horizontal and vertical relations on the
  edges (SolidWorks Corner Rectangle).
- **polygon** — click vertices, then click the first again to
  close. N≥3 sides. The emit half writes a closed unnamed
  ``sk.line`` loop. Constraints are not picked from the overlay.
- **regular_polygon** — click the centre, then a vertex (inscribed)
  or a side (circumscribed). N defaults to 6; type 3–32 to change
  the count; Tab toggles inscribed / circumscribed. Construction
  circle, equal sides, and on-curve or tangent constraints.
- **slot** — centre-to-centre then width, the fastener / elongated-
  hole profile. Click-drag (or two clicks) the two arc centres,
  then click the half-width. Two ``sk.line`` and two semicircle
  ``sk.arc`` calls plus parallel / tangent / equal-radius
  constraints.
- **center_slot** — click the slot centre, then one arc centre,
  then the half-width. The same stadium as ``slot``, mirrored
  through the first click.
- **spline** — click interpolation points. Click the last point
  again to finish an open curve (N≥2); click the first again to
  close (N≥3). The emit half writes ``sk.curve_points``. The
  overlay strokes a centripetal Catmull–Rom through those
  nodes so the draft is a spline, not a polyline.
- **ellipse** — centre, then major-axis end, then the half-width
  off that axis. Matching ``sk.ellipse(center, semi_major,
  semi_minor, angle)``. Click-drag (or two clicks) from the
  centre to the end of the first axis, then click the
  perpendicular distance. The kernel already has the ellipse
  SDF; this writes a real ``SketchEllipse``, not a polyline.
- **jog_line** — pick a sketch line, click the jog start on it,
  then drag or type the width and depth. The emit half replaces
  that ``sk.line`` with five segments (see
  :mod:`kenforma.ui.sketch_jog`).

Esc cancels the in-progress entity and writes nothing — no empty
``@part.sketch``, no one-point line, no zero-sweep arc, no
two-sided polygon, no zero-width slot, no one-point spline,
no zero-axis ellipse.

The overlay from #497 still places. This module does not sit a frame;
it only says whether the one already sitting can be drawn on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional, Sequence, Tuple

from kenforma.geometry.sketch_frame import (
    SUPPORTED_SKETCH_PLANES, SketchPlaneFrame, sketch_plane_name,
)

Vec3 = Tuple[float, float, float]
Uv = Tuple[float, float]

#: Same click-vs-drag window the GL widget uses for box-select
#: (7 px, compared as a squared distance). A stroke that rewrites the
#: file must not fire because a trackpad clicked with a wobble.
CLICK_PX = 7
CLICK_PX_SQ = CLICK_PX * CLICK_PX

#: A committed line or radius shorter than this, in SI metres, is a
#: click that landed on itself. Nothing is written.
MIN_LENGTH_M = 1e-6

#: A committed arc whose |sweep| is smaller than this (radians) is a
#: click that landed on the start. Nothing is written.
MIN_SWEEP_RAD = 1e-3

#: 3 Point Arc third-click refusals. Shown on the status bar; the
#: session stays pending so the user can pick again.
THREE_POINT_ARC_COLLINEAR = (
    'The three points are in a line. Pick a point off the chord.')
THREE_POINT_ARC_COINCIDENT = (
    'The start and end are the same point. Pick a different end.')
THREE_POINT_ARC_ZERO_SWEEP = (
    'That arc has no sweep. Pick a point that bends the chord.')
THREE_POINT_ARC_SHORT_RADIUS = (
    'That radius is shorter than half the chord. Type a larger radius.')
PERIMETER_CIRCLE_COLLINEAR = (
    'The three points are in a line. Pick a point off the line.')
PERIMETER_CIRCLE_COINCIDENT = (
    'Two points are the same. Pick a different point.')
TANGENT_ARC_NOT_ENDPOINT = (
    'Tangent Arc starts on the endpoint of a line or arc.')
TANGENT_ARC_ON_TANGENT = (
    'That point is on the tangent. Move off the line to bend the arc.')
TANGENT_ARC_ON_POINT_TANGENT = (
    "A tangent arc can't end on {name}: it is on the start's tangent "
    'line, so only a line reaches it. Pick another point, or hold Ctrl '
    'to end the arc off the point.')
CHAIN_ARC_ON_NORMAL = (
    'That point is on the normal. Move off it to bend the arc.')
TANGENT_ARC_NEED_SIDE = (
    'Move the pointer off the start to pick a side, then type a radius.')
TANGENT_ARC_TYPED_RADIUS = (
    'That radius does not make an arc. Move the pointer off the '
    'tangent, or type a different radius.')
#: Signed G1: angle between leaving directions. A cusp is π, not 0.
TANGENT_ARC_G1_TOL_RAD = 1e-6
#: Same 8 px band snap uses for an endpoint hit.
TANGENT_ARC_HIT_PX = 8.0
#: Line-chain autotransition status (Decision 5). Tooltip is unchanged.
LINE_CHAIN_TRANSITION_HINT = (
    'Line: press A or return to the end point for a tangent arc.')
LINE_CHAIN_ARC_HINT = (
    'Line: arc mode. Click the end, or press A for a line.')
LINE_CHAIN_TANGENT_ARC_HINT = (
    'Line: tangent arc. Click the end, or press A for a line.')
LINE_CHAIN_NORMAL_ARC_HINT = (
    'Line: normal arc. Click the end, or press A for a line.')

TOOL_AUTO = 'auto'
TOOL_SELECT = 'select'
TOOL_LINE = 'line'
TOOL_POINT = 'point'
TOOL_CENTERLINE = 'centerline'
TOOL_INFINITE_LINE = 'infinite_line'
TOOL_MIDPOINT_LINE = 'midpoint_line'
TOOL_CIRCLE = 'circle'
TOOL_ARC = 'arc'
TOOL_TANGENT_ARC = 'tangent_arc'
TOOL_THREE_POINT_ARC = 'three_point_arc'
TOOL_RECTANGLE = 'rectangle'
TOOL_CENTER_RECTANGLE = 'center_rectangle'
TOOL_THREE_POINT_CORNER = 'three_point_corner_rectangle'
TOOL_THREE_POINT_CENTER = 'three_point_center_rectangle'
TOOL_PARALLELOGRAM = 'parallelogram'
TOOL_POLYGON = 'polygon'
TOOL_REGULAR_POLYGON = 'regular_polygon'
TOOL_SLOT = 'slot'
TOOL_CENTER_SLOT = 'center_slot'
TOOL_SPLINE = 'spline'
TOOL_ELLIPSE = 'ellipse'
TOOL_CONVERT_ENTITIES = 'convert_entities'
TOOL_CLOSE_TO_MODEL = 'close_to_model'
TOOL_PERIMETER_CIRCLE = 'perimeter_circle'
TOOL_MOVE = 'move'
TOOL_COPY = 'copy'
TOOL_ROTATE = 'rotate'
TOOL_SCALE = 'scale'
TOOL_STRETCH = 'stretch'
TOOL_DYNAMIC_MIRROR = 'dynamic_mirror'
TOOL_JOG_LINE = 'jog_line'
TOOL_TEXT = 'text'
SKETCH_TOOLS = (
    TOOL_AUTO, TOOL_SELECT, TOOL_LINE, TOOL_POINT, TOOL_CENTERLINE,
    TOOL_INFINITE_LINE,
    TOOL_MIDPOINT_LINE, TOOL_CIRCLE, TOOL_ARC, TOOL_TANGENT_ARC,
    TOOL_THREE_POINT_ARC,
    TOOL_RECTANGLE,
    TOOL_CENTER_RECTANGLE, TOOL_THREE_POINT_CORNER, TOOL_THREE_POINT_CENTER,
    TOOL_PARALLELOGRAM, TOOL_POLYGON, TOOL_REGULAR_POLYGON, TOOL_SLOT,
    TOOL_CENTER_SLOT,
    TOOL_SPLINE, TOOL_ELLIPSE, TOOL_CONVERT_ENTITIES,
    TOOL_CLOSE_TO_MODEL,
    TOOL_PERIMETER_CIRCLE,
    TOOL_MOVE, TOOL_COPY, TOOL_ROTATE, TOOL_SCALE, TOOL_STRETCH,
    TOOL_JOG_LINE, TOOL_DYNAMIC_MIRROR, TOOL_TEXT,
)
TRANSFORM_TOOLS = frozenset({
    TOOL_MOVE, TOOL_COPY, TOOL_ROTATE, TOOL_SCALE, TOOL_STRETCH,
})
LINE_CHAIN_TOOLS = frozenset({TOOL_LINE, TOOL_CENTERLINE, TOOL_INFINITE_LINE})
SHAPE3_TOOLS = frozenset({
    TOOL_THREE_POINT_CORNER, TOOL_THREE_POINT_CENTER, TOOL_PARALLELOGRAM,
})
CLICK3_TOOLS = SHAPE3_TOOLS | {TOOL_THREE_POINT_ARC, TOOL_PERIMETER_CIRCLE}
TYPED_LENGTH_TOOLS = frozenset({
    TOOL_CENTER_RECTANGLE, TOOL_REGULAR_POLYGON, TOOL_SLOT,
    TOOL_CENTER_SLOT, TOOL_LINE, TOOL_CENTERLINE, TOOL_MIDPOINT_LINE,
    TOOL_THREE_POINT_CORNER, TOOL_THREE_POINT_CENTER, TOOL_PARALLELOGRAM,
    TOOL_THREE_POINT_ARC, TOOL_TANGENT_ARC, TOOL_PERIMETER_CIRCLE,
    TOOL_MOVE, TOOL_COPY, TOOL_STRETCH,
    TOOL_JOG_LINE,
})
TYPED_TRANSFORM_TOOLS = frozenset({
    TOOL_MOVE, TOOL_COPY, TOOL_ROTATE, TOOL_SCALE, TOOL_STRETCH,
})
MIN_POLYGON_SIDES = 3
MAX_POLYGON_SIDES = 32
DEFAULT_POLYGON_SIDES = 6


def rectangle_corners(start: Uv, end: Uv) -> Tuple[Uv, Uv, Uv, Uv]:
    """Four corners of an axis-aligned rectangle, start → opposite.

    Order is start, +U, opposite, +V — a closed ``sk.line`` loop
    walks them in that order and back to start.
    """
    u0, v0 = float(start[0]), float(start[1])
    u1, v1 = float(end[0]), float(end[1])
    return ((u0, v0), (u1, v0), (u1, v1), (u0, v1))


def center_rectangle_corners(centre: Uv, corner: Uv
                             ) -> Tuple[Uv, Uv, Uv, Uv]:
    """Four corners of a centre rectangle: ``corner`` is one vertex."""
    cx, cy = float(centre[0]), float(centre[1])
    du = float(corner[0]) - cx
    dv = float(corner[1]) - cy
    return ((cx - du, cy - dv), (cx + du, cy - dv),
            (cx + du, cy + dv), (cx - du, cy + dv))


def _uv(a):
    return (float(a[0]), float(a[1]))
def _vsub(a, b):
    return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))
def _vadd(a, b):
    return (float(a[0]) + float(b[0]), float(a[1]) + float(b[1]))
def _vmul(a, s):
    return (float(a[0]) * s, float(a[1]) * s)
def _vdot(a, b):
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1])
def _vperp(a):
    return (-float(a[1]), float(a[0]))
def _vunit(a):
    span = math.hypot(float(a[0]), float(a[1]))
    return None if span < MIN_LENGTH_M else (a[0] / span, a[1] / span)


def midpoint_line_ends(mid, end):
    other = (2.0 * float(mid[0]) - float(end[0]),
             2.0 * float(mid[1]) - float(end[1]))
    if math.hypot(end[0] - other[0], end[1] - other[1]) < MIN_LENGTH_M:
        return None
    return (_uv(end), other)


def three_point_corner_corners(p1, p2, p3):
    normal = _vunit(_vperp(_vsub(p2, p1)))
    if normal is None:
        return None
    width = _vdot(_vsub(p3, p1), normal)
    if abs(width) < MIN_LENGTH_M:
        return None
    off = _vmul(normal, width)
    a, b = _uv(p1), _uv(p2)
    return (a, b, _vadd(b, off), _vadd(a, off))


def three_point_center_corners(centre, mid, width_pt):
    axis = _vsub(mid, centre)
    u = _vunit(axis)
    if u is None:
        return None
    width = _vdot(_vsub(width_pt, centre), _vperp(u))
    if abs(width) < MIN_LENGTH_M:
        return None
    c, hu, hv = _uv(centre), _vmul(u, math.hypot(*axis)), _vmul(_vperp(u), width)
    return (_vadd(c, _vadd(_vmul(hu, -1.0), _vmul(hv, -1.0))),
            _vadd(c, _vadd(hu, _vmul(hv, -1.0))),
            _vadd(c, _vadd(hu, hv)),
            _vadd(c, _vadd(_vmul(hu, -1.0), hv)))


def parallelogram_corners(p1, p2, p3):
    a, b, c = _uv(p1), _uv(p2), _uv(p3)
    e1, e2 = _vsub(b, a), _vsub(c, b)
    if (math.hypot(*e1) < MIN_LENGTH_M or math.hypot(*e2) < MIN_LENGTH_M
            or abs(e1[0] * e2[1] - e1[1] * e2[0]) < MIN_LENGTH_M ** 2):
        return None
    return (a, b, c, _vadd(a, e2))


def three_point_arc_locus(p1, p2, p3):
    """Circumcircle of start, end, on-arc point → centre, r, start, sweep.

    Sweep from ``p1`` to ``p2`` that passes through ``p3``. Collinear,
    coincident, or zero-sweep points return ``None``.
    """
    a, b, c = _uv(p1), _uv(p2), _uv(p3)
    chord = math.hypot(*_vsub(b, a))
    if chord < MIN_LENGTH_M:
        return None
    ax, ay = a
    bx, by = b
    cx, cy = c
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    # |d| / (2 * chord) is the sagitta of p3 off chord p1–p2.
    if abs(d) < 2.0 * chord * MIN_LENGTH_M:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    centre = (ux, uy)
    radius = math.hypot(ux - ax, uy - ay)
    if radius < MIN_LENGTH_M:
        return None
    start_angle = uv_angle(centre, a)
    end_angle = uv_angle(centre, b)
    mid_angle = uv_angle(centre, c)
    two_pi = 2.0 * math.pi
    ccw = (end_angle - start_angle) % two_pi
    mid_ccw = (mid_angle - start_angle) % two_pi
    if ccw < MIN_SWEEP_RAD:
        return None
    sweep = ccw if mid_ccw < ccw else ccw - two_pi
    if abs(sweep) < MIN_SWEEP_RAD:
        return None
    return (centre, radius, start_angle, sweep)


def three_point_arc_refusal(p1, p2, p3=None):
    """Why these clicks cannot make a 3 Point Arc, or ``None``.

    Coincident start/end is decidable from two points. Collinear and
    zero-sweep need the on-arc point. The status bar shows
    :func:`str` of the :class:`~kenforma.ui.picking.Refusal`.
    """
    from kenforma.ui.picking import Refusal

    a, b = _uv(p1), _uv(p2)
    chord = math.hypot(*_vsub(b, a))
    if chord < MIN_LENGTH_M:
        return Refusal(THREE_POINT_ARC_COINCIDENT)
    if p3 is None:
        return None
    if three_point_arc_locus(p1, p2, p3) is not None:
        return None
    c = _uv(p3)
    d = 2.0 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1])
               + c[0] * (a[1] - b[1]))
    if abs(d) < 2.0 * chord * MIN_LENGTH_M:
        return Refusal(THREE_POINT_ARC_COLLINEAR)
    return Refusal(THREE_POINT_ARC_ZERO_SWEEP)


def perimeter_circle_from_radius(p1, p2, radius, hover):
    """Two circumference points plus a typed radius; ``hover`` picks the side.

    Reuses :func:`three_point_arc_from_radius` for the two candidate
    centres, then keeps the centre on the pointer's side of the chord.
    """
    locus = three_point_arc_from_radius(p1, p2, radius, hover)
    if locus is None:
        return None
    centre, r, _start, _sweep = locus
    a, b = _uv(p1), _uv(p2)
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    other = (2.0 * mid[0] - centre[0], 2.0 * mid[1] - centre[1])
    if hover is None:
        return (centre, r)
    h = _uv(hover)

    def _side(pt):
        return (_vsub(pt, a)[0] * (b[1] - a[1])
                - _vsub(pt, a)[1] * (b[0] - a[0]))

    hs = _side(h)
    if hs * _side(centre) < 0 and hs * _side(other) >= 0:
        return (other, r)
    return (centre, r)


def perimeter_circle_refusal(p1, p2, p3=None):
    """Why these clicks cannot make a Perimeter Circle, or ``None``.

    Reuses :func:`three_point_arc_locus` for the circumcircle. The
    status strings are the Perimeter Circle pins, not the 3 Point
    Arc ones.
    """
    from kenforma.ui.picking import Refusal

    a, b = _uv(p1), _uv(p2)
    if math.hypot(*_vsub(b, a)) < MIN_LENGTH_M:
        return Refusal(PERIMETER_CIRCLE_COINCIDENT)
    if p3 is None:
        return None
    c = _uv(p3)
    if (math.hypot(*_vsub(c, a)) < MIN_LENGTH_M
            or math.hypot(*_vsub(c, b)) < MIN_LENGTH_M):
        return Refusal(PERIMETER_CIRCLE_COINCIDENT)
    if three_point_arc_locus(p1, p2, p3) is not None:
        return None
    return Refusal(PERIMETER_CIRCLE_COLLINEAR)


def three_point_arc_from_radius(p1, p2, radius, hover):
    """Two endpoints plus a typed radius; ``hover`` picks the bulge side."""
    a, b = _uv(p1), _uv(p2)
    chord = math.hypot(*_vsub(b, a))
    try:
        r = float(radius)
    except (TypeError, ValueError):
        return None
    if (not math.isfinite(r) or chord < MIN_LENGTH_M or r < MIN_LENGTH_M
            or r + 1e-15 < chord * 0.5):
        return None
    half = chord * 0.5
    h = math.sqrt(max(0.0, r * r - half * half))
    u = _vunit(_vsub(b, a))
    if u is None:
        return None
    n = _vperp(u)
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    side_pt = _uv(hover) if hover is not None else _vadd(mid, n)
    side = _vsub(side_pt, a)[0] * (b[1] - a[1]) - _vsub(side_pt, a)[1] * (
        b[0] - a[0])
    sign = 1.0 if side >= 0.0 else -1.0
    centre = _vadd(mid, _vmul(n, sign * h))
    start_angle = uv_angle(centre, a)
    end_angle = uv_angle(centre, b)
    two_pi = 2.0 * math.pi
    ccw = (end_angle - start_angle) % two_pi
    mid_angle = start_angle + 0.5 * ccw
    bulge = (
        centre[0] + r * math.cos(mid_angle) - a[0],
        centre[1] + r * math.sin(mid_angle) - a[1],
    )
    bulge_side = bulge[0] * (b[1] - a[1]) - bulge[1] * (b[0] - a[0])
    sweep = ccw if (bulge_side >= 0.0) == (side >= 0.0) else ccw - two_pi
    if abs(sweep) < MIN_SWEEP_RAD:
        return None
    return (centre, r, start_angle, sweep)


@dataclass(frozen=True)
class TangentArcAnchor:
    """Endpoint a Tangent Arc can start on.

    ``tangent`` is the unit leaving direction (G1-smooth). ``source_name``
    / ``point_name`` are the file names for ``sk.tangent`` and
    ``sk.coincident``. An unnamed source keeps ``source_lineno`` so
    emit can bind it.
    """

    uv: Uv
    tangent: Uv
    source_name: str = ''
    point_name: str = ''
    source_kind: str = ''
    source_lineno: int = 0
    source_role: str = ''


def _overlay_kind(entity) -> str:
    from kenforma.ui.sketch_entity_feedback import overlay_kind

    return overlay_kind(entity)


def _entity_endpoints(entity):
    """``(role, uv, unit_tangent)`` at each line or arc end, or empty."""
    from kenforma.ui.sketch_entity_feedback import _circle_frame, _line_ends

    kind = _overlay_kind(entity)
    if kind == 'line':
        ends = _line_ends(entity)
        if ends is None:
            return ()
        start, end = ends
        leave_start = _vunit(_vsub(start, end))
        leave_end = _vunit(_vsub(end, start))
        out = []
        if leave_start is not None:
            out.append(('start', start, leave_start))
        if leave_end is not None:
            out.append(('end', end, leave_end))
        return tuple(out)
    if kind != 'arc':
        return ()
    frame = _circle_frame(entity)
    if frame is None:
        return ()
    centre, radius = frame
    start_ang = getattr(entity, 'start_angle', None)
    sweep = getattr(entity, 'sweep_angle', None)
    try:
        start_ang = float(start_ang)
        sweep = float(sweep)
    except (TypeError, ValueError):
        return ()
    if not (math.isfinite(start_ang) and math.isfinite(sweep)
            and math.isfinite(radius) and radius > 0.0):
        return ()
    pts = (
        (centre[0] + radius * math.cos(start_ang),
         centre[1] + radius * math.sin(start_ang)),
        (centre[0] + radius * math.cos(start_ang + sweep),
         centre[1] + radius * math.sin(start_ang + sweep)),
    )
    sign = 1.0 if sweep >= 0.0 else -1.0
    out = []
    for role, pt in (('start', pts[0]), ('end', pts[1])):
        radial = _vunit(_vsub(pt, centre))
        if radial is None:
            continue
        ccw = _vperp(radial)
        end_t = (sign * ccw[0], sign * ccw[1])
        tangent = (-end_t[0], -end_t[1]) if role == 'start' else end_t
        out.append((role, pt, tangent))
    return tuple(out)


def _anchor_names(entity, role: str):
    kind = _overlay_kind(entity)
    write = str(
        getattr(entity, 'write_name', '')
        or getattr(entity, 'name', '')
        or '')
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    point = ''
    if kind == 'line':
        if role == 'start':
            point = str(
                getattr(entity, 'start_name', '')
                or getattr(getattr(entity, 'start', None), 'name', '')
                or '')
        else:
            point = str(
                getattr(entity, 'end_name', '')
                or getattr(getattr(entity, 'end', None), 'name', '')
                or '')
    if not point and write and role in ('start', 'end'):
        point = f'{write}.{role}'
    return write, point, kind, lineno, role


def tangent_arc_anchor_at(uv, entities, *, px_per_m=None):
    """Nearest line or arc endpoint under ``uv``, or ``None``.

    Equidistant hits keep the later entity in ``entities``, then the
    later role on that entity (end over start).
    """
    parsed = _uv(uv)
    try:
        scale = float(px_per_m) if px_per_m is not None else 0.0
    except (TypeError, ValueError):
        scale = 0.0
    tol = (TANGENT_ARC_HIT_PX / scale) if scale > 0.0 else 1e-4
    best = None
    best_d = tol
    for entity in entities or ():
        for role, point, tangent in _entity_endpoints(entity):
            if point is None or tangent is None:
                continue
            dist = math.hypot(parsed[0] - point[0], parsed[1] - point[1])
            if dist > best_d + 1e-15:
                continue
            source, pname, kind, lineno, src_role = _anchor_names(
                entity, role)
            best = TangentArcAnchor(
                point, tangent, source, pname, kind, lineno, src_role)
            best_d = dist
    return best


#: At a corner, the other end must head closer to the pointer by this
#: much before the arc switches ends, so a pointer on the bisector does
#: not flip between mirror arcs (#4627 FU).
TANGENT_ARC_SWITCH_RAD = math.radians(10.0)
# Screen floor for that switch (#4640 UXC FU): the pointer must also be
# this many pixels past the bisector, so at small radii, where 10 deg
# is under a pixel, a one-pixel wobble cannot flip the shown end. Within
# this many pixels of the start the shown end stays.
_TANGENT_ARC_SWITCH_PX = 3.0


def _tangent_arc_switch_rad(reach_px) -> float:
    """Angle the other end must win by at ``reach_px`` from the start.

    Past the bisector by ``(held - won) / 2``, the pointer sits
    ``reach * sin((held - won) / 2)`` off it, so ``_TANGENT_ARC_SWITCH_PX``
    of lateral travel needs ``2 * asin(px / reach)``. The angular margin
    still applies at any reach; without a screen scale only it applies.
    """
    if reach_px is None or not reach_px > 0.0:
        return TANGENT_ARC_SWITCH_RAD
    ratio = _TANGENT_ARC_SWITCH_PX / float(reach_px)
    if ratio >= 1.0:
        return math.inf
    return max(TANGENT_ARC_SWITCH_RAD, 2.0 * math.asin(ratio))


def _tangent_arc_tied_anchors(uv, entities, *, px_per_m=None):
    """Every anchor tied with the nearest one, in ``entities`` order.

    A corner where ``L1.end == L2.start`` gives two anchors with
    different leaving tangents. Empty when there is no anchor; one
    item when nothing ties.
    """
    best = tangent_arc_anchor_at(uv, entities, px_per_m=px_per_m)
    if best is None:
        return ()
    parsed = _uv(uv)
    best_d = math.hypot(parsed[0] - best.uv[0], parsed[1] - best.uv[1])
    tied = []
    for entity in entities or ():
        for role, point, tangent in _entity_endpoints(entity):
            if point is None or tangent is None:
                continue
            dist = math.hypot(parsed[0] - point[0], parsed[1] - point[1])
            if abs(dist - best_d) > 1e-15:
                continue
            source, pname, kind, lineno, src_role = _anchor_names(
                entity, role)
            tied.append(TangentArcAnchor(
                point, tangent, source, pname, kind, lineno, src_role))
    return tuple(tied)


def tangent_arc_locus(start, tangent, end):
    """Circle through ``start`` and ``end``, tangent to ``tangent`` at start.

    ``tangent`` is a unit (or non-zero) leaving direction. ``None`` when
    the end sits on the tangent line, the chord is empty, or the sweep
    is too small.
    """
    p, q = _uv(start), _uv(end)
    t = _vunit(tangent)
    if t is None:
        return None
    v = _vsub(q, p)
    chord = math.hypot(*v)
    if chord < MIN_LENGTH_M:
        return None
    n = _vperp(t)
    denom = 2.0 * _vdot(v, n)
    if abs(denom) < MIN_LENGTH_M * chord:
        return None
    radius_signed = _vdot(v, v) / denom
    centre = _vadd(p, _vmul(n, radius_signed))
    radius = abs(radius_signed)
    if radius < MIN_LENGTH_M:
        return None
    start_angle = uv_angle(centre, p)
    end_angle = uv_angle(centre, q)
    two_pi = 2.0 * math.pi
    ccw = (end_angle - start_angle) % two_pi
    if ccw < MIN_SWEEP_RAD or (two_pi - ccw) < MIN_SWEEP_RAD:
        return None
    sweep = ccw if radius_signed > 0.0 else ccw - two_pi
    if abs(sweep) < MIN_SWEEP_RAD:
        return None
    return (centre, radius, start_angle, sweep)


def tangent_arc_from_mouse(start, tangent, mouse):
    """Circle through ``mouse``, leaving along ``tangent`` (G1-smooth).

    The mouse picks the end and the bend side. The leaving
    direction stays ``tangent``; a pointer behind the start still
    writes a smooth join, not a cusp.
    """
    return tangent_arc_locus(start, tangent, mouse)


def tangent_arc_from_radius(start, tangent, radius, hover):
    """Typed radius; ``hover`` picks the bend side only.

    The leaving direction stays ``tangent`` so a backward hover is
    still G1-smooth. ``None`` when the hover sits on the start
    (no side) or the sweep is too small.
    """
    try:
        r = float(radius)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(r) or r < MIN_LENGTH_M:
        return None
    p = _uv(start)
    t = _vunit(tangent)
    if t is None:
        return None
    side_pt = _uv(hover) if hover is not None else _vadd(p, t)
    v = _vsub(side_pt, p)
    n = _vperp(t)
    side = _vdot(v, n)
    n_use = n if side >= 0.0 else (-n[0], -n[1])
    centre = _vadd(p, _vmul(n_use, r))
    hq = _vsub(side_pt, centre)
    hlen = math.hypot(*hq)
    if hlen < MIN_LENGTH_M:
        return None
    q = _vadd(centre, _vmul(hq, r / hlen))
    if math.hypot(*_vsub(q, p)) < MIN_LENGTH_M:
        return None
    start_angle = uv_angle(centre, p)
    end_angle = uv_angle(centre, q)
    two_pi = 2.0 * math.pi
    ccw = (end_angle - start_angle) % two_pi
    if ccw < MIN_SWEEP_RAD or (two_pi - ccw) < MIN_SWEEP_RAD:
        return None
    sweep = ccw if side >= 0.0 else ccw - two_pi
    if abs(sweep) < MIN_SWEEP_RAD:
        return None
    return (centre, r, start_angle, sweep)


CHAIN_ARC_NORMAL = 'normal'


def chain_arc_normal_leave(anchor, pointer):
    """SolidWorks zones: the normal leaving direction, or ``None``.

    After the return-to-end gesture, a pointer that leaves a line's
    end nearer its normal than its tangent (more than 45 degrees off
    the line) draws a normal arc: it leaves square to the line, on
    the pointer's side. Arc anchors and on-line pointers stay tangent.
    """
    if anchor is None or pointer is None:
        return None
    if getattr(anchor, 'source_kind', '') != 'line':
        return None
    t = _vunit(getattr(anchor, 'tangent', None) or (0.0, 0.0))
    if t is None:
        return None
    d = _vsub(_uv(pointer), _uv(anchor.uv))
    along = _vdot(d, t)
    n = _vperp(t)
    across = _vdot(d, n)
    # |along| < |across| is more than 45° off the line. Equality
    # (exactly 45°) stays tangent.
    if abs(along) < abs(across) and abs(across) >= MIN_LENGTH_M:
        return n if across > 0.0 else (-n[0], -n[1])
    return None


def tangent_arc_leave(locus):
    """Unit leaving direction of a locus at its start, or ``None``."""
    if locus is None:
        return None
    _centre, _radius, start_ang, sweep = locus
    sign = 1.0 if float(sweep) >= 0.0 else -1.0
    return _vunit((sign * -math.sin(start_ang), sign * math.cos(start_ang)))


def tangent_pair_angle(t0, t1) -> float:
    """Smallest unsigned angle between two directions, radians in ``[0, π/2]``.

    A cusp (opposite directions) reports 0. Use ``tangent_g1_angle``
    when the join must stay G1-smooth.
    """
    u, v = _vunit(t0), _vunit(t1)
    if u is None or v is None:
        return float('inf')
    cos = max(-1.0, min(1.0, abs(_vdot(u, v))))
    return math.acos(cos)


def tangent_g1_angle(t0, t1) -> float:
    """Angle between leaving directions, radians in ``[0, π]``.

    G1-smooth is near 0. A cusp (flipped tangent) is π. Tests compare
    this to ``TANGENT_ARC_G1_TOL_RAD``.
    """
    u, v = _vunit(t0), _vunit(t1)
    if u is None or v is None:
        return float('inf')
    cos = max(-1.0, min(1.0, _vdot(u, v)))
    return math.acos(cos)


def clamp_polygon_sides(n) -> int:
    """N sides for a regular polygon, 3–32."""
    try:
        value = int(n)
    except (TypeError, ValueError):
        return DEFAULT_POLYGON_SIDES
    return max(MIN_POLYGON_SIDES, min(MAX_POLYGON_SIDES, value))


def regular_polygon_vertices(center: Uv, pointer: Uv, n: int,
                             inscribed: bool = True) -> Tuple[Uv, ...]:
    """Regular N-gon vertices about ``center``.

    Inscribed: ``pointer`` is a vertex (circle through the vertices).
    Circumscribed: ``pointer`` is a side midpoint (circle tangent to
    the sides). Empty when the radius is too small.
    """
    n = clamp_polygon_sides(n)
    try:
        cx, cy = float(center[0]), float(center[1])
        px, py = float(pointer[0]), float(pointer[1])
    except (TypeError, ValueError, IndexError):
        return ()
    r = math.hypot(px - cx, py - cy)
    if not math.isfinite(r) or r < MIN_LENGTH_M:
        return ()
    ang0 = math.atan2(py - cy, px - cx)
    if not inscribed:
        r = r / math.cos(math.pi / n)
        ang0 -= math.pi / n
    return tuple(
        (cx + r * math.cos(ang0 + i * 2 * math.pi / n),
         cy + r * math.sin(ang0 + i * 2 * math.pi / n))
        for i in range(n)
    )


def center_slot_centres(center: Uv, end: Uv) -> Tuple[Uv, Uv]:
    """Arc centres of a centre-point slot: ``end`` and its reflection."""
    cx, cy = float(center[0]), float(center[1])
    ex, ey = float(end[0]), float(end[1])
    return ((2.0 * cx - ex, 2.0 * cy - ey), (ex, ey))


def polygon_signed_area(points: Sequence[Uv]) -> float:
    """Signed area of a closed polygon (CCW positive), SI m²."""
    n = len(points)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        try:
            x0, y0 = float(points[i][0]), float(points[i][1])
            x1, y1 = float(points[(i + 1) % n][0]), float(points[(i + 1) % n][1])
        except (TypeError, ValueError, IndexError):
            return 0.0
        acc += x0 * y1 - x1 * y0
    return 0.5 * acc


def polygon_is_writable(points: Sequence[Uv]) -> bool:
    """True when ``points`` is a closed N≥3 loop the kernel will take.

    Each side — including the close — must have length, and the loop
    must have area. A two-point out-and-back or three collinear
    vertices is a click that landed on itself.
    """
    if points is None or len(points) < 3:
        return False
    n = len(points)
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        try:
            length = math.hypot(float(b[0]) - float(a[0]),
                                float(b[1]) - float(a[1]))
        except (TypeError, ValueError, IndexError):
            return False
        if not math.isfinite(length) or length < MIN_LENGTH_M:
            return False
    area = polygon_signed_area(points)
    return math.isfinite(area) and abs(area) >= MIN_LENGTH_M * MIN_LENGTH_M


@dataclass(frozen=True)
class SlotProfile:
    """A stadium: two centres, four tangent points, two semicircles.

    Walk is CCW: line ``minus_1 → minus_2``, semicircle about ``c2``
    from −N to +N, line ``plus_2 → plus_1``, semicircle about ``c1``
    from +N to −N. Both sweeps are +π.
    """

    c1: Uv
    c2: Uv
    radius: float
    plus_1: Uv
    plus_2: Uv
    minus_2: Uv
    minus_1: Uv
    start_angle_1: float
    start_angle_2: float
    sweep: float


def slot_radius(c1: Uv, c2: Uv, pointer: Uv) -> float:
    """Half-width: perpendicular distance from ``pointer`` to ``c1→c2``."""
    try:
        x1, y1 = float(c1[0]), float(c1[1])
        x2, y2 = float(c2[0]), float(c2[1])
        px, py = float(pointer[0]), float(pointer[1])
    except (TypeError, ValueError, IndexError):
        return 0.0
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if not math.isfinite(length) or length < MIN_LENGTH_M:
        return 0.0
    return abs((px - x1) * dy - (py - y1) * dx) / length


def slot_is_writable(c1: Uv, c2: Uv, radius: float) -> bool:
    """True when the two centres and the half-width will write."""
    try:
        length = math.hypot(float(c2[0]) - float(c1[0]),
                            float(c2[1]) - float(c1[1]))
        r = float(radius)
    except (TypeError, ValueError, IndexError):
        return False
    return (math.isfinite(length) and math.isfinite(r)
            and length >= MIN_LENGTH_M and r >= MIN_LENGTH_M)


def slot_profile(c1: Uv, c2: Uv, radius: float) -> Optional[SlotProfile]:
    """The closed slot on ``c1`` / ``c2`` with half-width ``radius``.

    None when the centre-to-centre span or the radius is too small
    to write. N is 90° CCW of ``c2 − c1``.
    """
    if not slot_is_writable(c1, c2, radius):
        return None
    x1, y1 = float(c1[0]), float(c1[1])
    x2, y2 = float(c2[0]), float(c2[1])
    r = float(radius)
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    nx, ny = -dy / length, dx / length
    plus_1 = (x1 + r * nx, y1 + r * ny)
    plus_2 = (x2 + r * nx, y2 + r * ny)
    minus_1 = (x1 - r * nx, y1 - r * ny)
    minus_2 = (x2 - r * nx, y2 - r * ny)
    return SlotProfile(
        c1=(x1, y1), c2=(x2, y2), radius=r,
        plus_1=plus_1, plus_2=plus_2,
        minus_2=minus_2, minus_1=minus_1,
        start_angle_1=math.atan2(ny, nx),
        start_angle_2=math.atan2(-ny, -nx),
        sweep=math.pi,
    )


def slot_polylines(c1: Uv, c2: Uv, radius: float,
                   n: int = 16) -> list:
    """Two lines and two semicircles, as UV polylines for a draft."""
    geo = slot_profile(c1, c2, radius)
    if geo is None:
        return []
    return [
        [geo.minus_1, geo.minus_2],
        arc_polyline(geo.c2, geo.radius, geo.start_angle_2, geo.sweep, n),
        [geo.plus_2, geo.plus_1],
        arc_polyline(geo.c1, geo.radius, geo.start_angle_1, geo.sweep, n),
    ]


def spline_is_writable(points: Sequence[Uv], closed: bool = False) -> bool:
    """True when ``points`` is an interpolation spline the kernel will take.

    An open spline needs two or more nodes; a closed one needs three.
    Each span — including the close — must have length. Collinear
    nodes are allowed: a spline through three points on a line is
    still a curve.
    """
    if points is None:
        return False
    n = len(points)
    if closed:
        if n < 3:
            return False
        last = n
    else:
        if n < 2:
            return False
        last = n - 1
    for i in range(last):
        a, b = points[i], points[(i + 1) % n]
        try:
            length = math.hypot(float(b[0]) - float(a[0]),
                                float(b[1]) - float(a[1]))
        except (TypeError, ValueError, IndexError):
            return False
        if not math.isfinite(length) or length < MIN_LENGTH_M:
            return False
    return True


def _catmull_tj(ti: float, pi: Uv, pj: Uv, alpha: float = 0.5) -> float:
    """Knot parameter for a centripetal Catmull–Rom span."""
    try:
        dx = float(pj[0]) - float(pi[0])
        dy = float(pj[1]) - float(pi[1])
    except (TypeError, ValueError, IndexError):
        return ti
    dist = math.hypot(dx, dy)
    if not math.isfinite(dist) or dist < 1e-15:
        return ti
    return ti + dist ** alpha


def _catmull_lerp(a: Uv, b: Uv, t0: float, t1: float, t: float) -> Uv:
    if abs(t1 - t0) < 1e-15:
        return (float(a[0]), float(a[1]))
    s = (t - t0) / (t1 - t0)
    return (float(a[0]) + s * (float(b[0]) - float(a[0])),
            float(a[1]) + s * (float(b[1]) - float(a[1])))


def _catmull_span(p0: Uv, p1: Uv, p2: Uv, p3: Uv, n: int) -> list:
    """Samples from ``p1`` toward ``p2``, exclusive of ``p2``."""
    t0 = 0.0
    t1 = _catmull_tj(t0, p0, p1)
    t2 = _catmull_tj(t1, p1, p2)
    t3 = _catmull_tj(t2, p2, p3)
    if t2 - t1 < 1e-15:
        return [(float(p1[0]), float(p1[1]))]
    steps = max(1, int(n))
    out = []
    for k in range(steps):
        t = t1 + (t2 - t1) * (k / steps)
        a1 = _catmull_lerp(p0, p1, t0, t1, t)
        a2 = _catmull_lerp(p1, p2, t1, t2, t)
        a3 = _catmull_lerp(p2, p3, t2, t3, t)
        b1 = _catmull_lerp(a1, a2, t0, t2, t)
        b2 = _catmull_lerp(a2, a3, t1, t3, t)
        out.append(_catmull_lerp(b1, b2, t1, t2, t))
    return out


def spline_polyline(points: Sequence[Uv], closed: bool = False,
                    samples_per_span: int = 12) -> list:
    """UV samples of a centripetal Catmull–Rom through ``points``.

    Two nodes is a segment. The first and last samples sit on the
    interpolation nodes so a just-written ``sk.curve_points`` and
    the stroke that authored it agree at the clicks.
    """
    if points is None:
        return []
    try:
        pts = [(float(p[0]), float(p[1])) for p in points]
    except (TypeError, ValueError, IndexError):
        return []
    n = len(pts)
    if n < 2:
        return list(pts)
    if n == 2 and not closed:
        return [pts[0], pts[1]]
    if closed:
        if n < 3:
            return list(pts)
        ctrl = [pts[-1]] + pts + [pts[0], pts[1]]
        spans = n
    else:
        phantom0 = (2.0 * pts[0][0] - pts[1][0],
                    2.0 * pts[0][1] - pts[1][1])
        phantomn = (2.0 * pts[-1][0] - pts[-2][0],
                    2.0 * pts[-1][1] - pts[-2][1])
        ctrl = [phantom0] + pts + [phantomn]
        spans = n - 1
    out = []
    for i in range(spans):
        out.extend(_catmull_span(
            ctrl[i], ctrl[i + 1], ctrl[i + 2], ctrl[i + 3],
            samples_per_span))
    out.append(pts[0] if closed else pts[-1])
    return out


def ellipse_axes(center: Uv, major_end: Uv, pointer: Uv
                 ) -> Tuple[float, float, float]:
    """``(semi_major, semi_minor, angle_rad)`` of a centre-major-minor.

    ``semi_major`` is the length of ``major_end − center``. ``angle_rad``
    is that vector from +U, CCW. ``semi_minor`` is the absolute
    perpendicular distance of ``pointer`` from the major axis — the
    CAD half-width click, not the pointer's radial length.
    """
    du = float(major_end[0]) - float(center[0])
    dv = float(major_end[1]) - float(center[1])
    semi_major = math.hypot(du, dv)
    angle = math.atan2(dv, du)
    if not math.isfinite(semi_major) or semi_major < 1e-15:
        return 0.0, 0.0, 0.0
    pu = float(pointer[0]) - float(center[0])
    pv = float(pointer[1]) - float(center[1])
    semi_minor = abs(du * pv - dv * pu) / semi_major
    if not math.isfinite(semi_minor):
        return semi_major, 0.0, angle
    return semi_major, semi_minor, angle


def ellipse_is_writable(semi_major: float, semi_minor: float) -> bool:
    """True when both axes have length the kernel will take."""
    try:
        a = float(semi_major)
        b = float(semi_minor)
    except (TypeError, ValueError):
        return False
    return (math.isfinite(a) and math.isfinite(b)
            and a >= MIN_LENGTH_M and b >= MIN_LENGTH_M)


def ellipse_polyline(center: Uv, semi_major: float, semi_minor: float,
                     angle: float, n: int = 48) -> list:
    """UV samples of a full ellipse, for a draft or an overlay stroke."""
    try:
        a = float(semi_major)
        b = float(semi_minor)
        rot = float(angle)
    except (TypeError, ValueError):
        return []
    if a <= 0.0 or b <= 0.0 or not math.isfinite(a) or not math.isfinite(b):
        return []
    if not math.isfinite(rot):
        return []
    cx, cy = float(center[0]), float(center[1])
    cos_a, sin_a = math.cos(rot), math.sin(rot)
    steps = max(8, int(n))
    out = []
    for k in range(steps + 1):
        t = 2.0 * math.pi * k / steps
        x = a * math.cos(t)
        y = b * math.sin(t)
        out.append((cx + x * cos_a - y * sin_a,
                    cy + x * sin_a + y * cos_a))
    return out


def uv_angle(center: Uv, point: Uv) -> float:
    """Angle of ``point`` about ``center``, radians from +U, CCW."""
    return math.atan2(float(point[1]) - float(center[1]),
                      float(point[0]) - float(center[0]))


def unwrap_sweep(start_angle: float, current_angle: float,
                 previous: float) -> float:
    """Signed sweep from ``start_angle`` to ``current_angle``.

    Continues past ±π so a drag that goes three-quarters around stays
    three-quarters, rather than flipping to the short arc.
    """
    raw = current_angle - start_angle
    delta = raw - previous
    delta = (delta + math.pi) % (2.0 * math.pi) - math.pi
    return previous + delta


def arc_polyline(center: Uv, radius: float, start_angle: float,
                 sweep_angle: float, n: int = 32) -> list:
    """UV samples of an arc, for a draft or an overlay stroke."""
    if radius <= 0.0 or not math.isfinite(radius):
        return []
    if not math.isfinite(sweep_angle) or abs(sweep_angle) < 1e-15:
        return []
    steps = max(2, int(round(n * abs(sweep_angle) / (2.0 * math.pi))))
    cx, cy = float(center[0]), float(center[1])
    out = []
    for k in range(steps + 1):
        angle = start_angle + (k / steps) * sweep_angle
        out.append((cx + radius * math.cos(angle),
                    cy + radius * math.sin(angle)))
    return out


@dataclass(frozen=True)
class SketchDraft:
    """An in-progress stroke, in the sketch's own UV (SI metres).

    ``kind`` is ``'line'``, ``'centerline'``, ``'point'``,
    ``'circle'``, ``'arc'``, ``'rectangle'``,
    ``'polygon'``, ``'regular_polygon'``,
    ``'slot'``, ``'spline'`` or ``'ellipse'``. Circle / regular
    polygon: centre in ``start``, radius point in ``end``. Slot:
    first centre in ``start``, second in ``mid`` once locked.
    Regular polygon vertices live in ``points``.
    """

    kind:         str
    start:        Uv
    end:          Uv
    mid:          Optional[Uv] = None
    start_angle:  float = 0.0
    sweep_angle:  float = 0.0
    points:       Tuple[Uv, ...] = ()
    n_sides:      int = DEFAULT_POLYGON_SIDES
    inscribed:    bool = True

    @property
    def radius(self) -> float:
        if self.kind == 'slot':
            if self.mid is None:
                return 0.0
            return slot_radius(self.start, self.mid, self.end)
        if self.kind in ('arc', 'ellipse') and self.mid is not None:
            return math.hypot(self.mid[0] - self.start[0],
                              self.mid[1] - self.start[1])
        return math.hypot(self.end[0] - self.start[0],
                          self.end[1] - self.start[1])


@dataclass(frozen=True)
class SketchStroke:
    """A finished stroke, ready to write.

    ``kind`` is ``'line'``, ``'centerline'``, ``'point'``,
    ``'circle'``, ``'arc'``, ``'rectangle'``,
    ``'polygon'``, ``'regular_polygon'``,
    ``'slot'``, ``'spline'`` or ``'ellipse'``. A regular polygon
    stores the centre in ``start``, vertices in ``points``, and
    ``inscribed`` for vertex-on-circle vs side-tangent. A slot's
    ``start`` / ``end`` are the arc centres. A point stores the
    click in ``start``.
    """

    kind:         str
    start:        Uv
    end:          Uv = (0.0, 0.0)
    radius:       float = 0.0
    start_angle:  float = 0.0
    sweep_angle:  float = 0.0
    points:       Tuple[Uv, ...] = ()
    mid:          Optional[Uv] = None
    closed:       bool = False
    semi_minor:   float = 0.0
    n_sides:      int = DEFAULT_POLYGON_SIDES
    inscribed:    bool = True
    source_name:  str = ''
    point_name:   str = ''
    source_kind:  str = ''
    source_lineno: int = 0
    source_role:  str = ''
    transition:   str = ''
    snap_kinds:   Tuple[str, ...] = ()
    snap_names:   Tuple[str, ...] = ()


# ── Which frames can author ───────────────────────────────────────────────────

def can_author(placed) -> bool:
    """True when ``placed`` is a plane the kernel will take.

    A reference plane (``kind == 'plane'`` and XY / XZ / YZ) or a
    named planar face (``kind == 'face'`` with a handle). A cylinder
    never becomes a :class:`~kenforma.ui.sketch_on_plane.SketchOnPlane`
    — placement refuses it — so it cannot author here either.
    """
    if placed is None:
        return False
    kind = getattr(placed, 'kind', None)
    if kind == 'face':
        return bool(face_handle(placed))
    if kind != 'plane':
        return False
    if plane_name(placed) in SUPPORTED_SKETCH_PLANES:
        return True
    from kenforma.geometry.sketch_frame import placed_sketch_frame

    return placed_sketch_frame(placed) is not None


def face_handle(placed) -> Optional[str]:
    """The named-face handle to write, or None.

    The handle is ``placed.identifier`` — ``'Boss.top'``, not a
    guessed OCC id. Empty / missing is not a handle.
    """
    if placed is None or getattr(placed, 'kind', None) != 'face':
        return None
    identifier = getattr(placed, 'identifier', None)
    if not identifier or not isinstance(identifier, str):
        return None
    return identifier


def plane_name(placed) -> Optional[str]:
    """``'XY'`` / ``'XZ'`` / ``'YZ'`` for a placed reference plane."""
    if placed is None:
        return None
    identifier = getattr(placed, 'identifier', None)
    if identifier in SUPPORTED_SKETCH_PLANES:
        return identifier
    return sketch_plane_name(identifier)


def plane_offset_si(placed) -> float:
    """Distance along the plane normal from the world origin, SI metres.

    Zero for a standard XY / XZ / YZ at the origin. Non-zero is an
    ``offset_plane`` of that plane — the same number
    ``sketch_plane_frame`` stored on the origin.
    """
    frame = getattr(placed, 'frame', None) if placed is not None else None
    if frame is None:
        return 0.0
    origin = getattr(frame, 'origin', None)
    normal = getattr(frame, 'normal', None)
    if origin is None or normal is None:
        return 0.0
    try:
        offset = (float(origin[0]) * float(normal[0])
                  + float(origin[1]) * float(normal[1])
                  + float(origin[2]) * float(normal[2]))
    except (TypeError, ValueError, IndexError):
        return 0.0
    if not math.isfinite(offset):
        return 0.0
    return offset


def cannot_author_reason(placed) -> str:
    """Why ``placed`` will not write, for a status line."""
    if placed is None:
        return 'No sketch plane. Pick a reference plane to draw on.'
    if getattr(placed, 'kind', None) == 'face':
        where = getattr(placed, 'identifier', 'that face') or 'that face'
        return (f'{where} is not a planar face a sketch can sit on. '
                f'A cylinder has an axis, not a plane — '
                f'plane_from_face refuses it.')
    return 'That plane is not a reference plane a sketch can sit on.'


# ── Projection ────────────────────────────────────────────────────────────────

def hit_uv(origin: Sequence[float], direction: Sequence[float],
           frame: SketchPlaneFrame) -> Optional[Uv]:
    """Intersect a world ray with ``frame``; return sketch UV, or None.

    None when the ray is parallel to the plane or hits behind the
    camera. UV is in SI metres along ``frame.ax_x`` / ``ax_y``.
    """
    try:
        ro = (float(origin[0]), float(origin[1]), float(origin[2]))
        rd = (float(direction[0]), float(direction[1]), float(direction[2]))
    except (TypeError, ValueError, IndexError):
        return None
    n = frame.normal
    denom = rd[0] * n[0] + rd[1] * n[1] + rd[2] * n[2]
    if abs(denom) < 1e-12:
        return None
    o = frame.origin
    t = ((o[0] - ro[0]) * n[0]
         + (o[1] - ro[1]) * n[1]
         + (o[2] - ro[2]) * n[2]) / denom
    if t < 0.0 or not math.isfinite(t):
        return None
    hit = (ro[0] + t * rd[0], ro[1] + t * rd[1], ro[2] + t * rd[2])
    rel = (hit[0] - o[0], hit[1] - o[1], hit[2] - o[2])
    x, y = frame.ax_x, frame.ax_y
    return (rel[0] * x[0] + rel[1] * x[1] + rel[2] * x[2],
            rel[0] * y[0] + rel[1] * y[1] + rel[2] * y[2])


def qt_pixel_ray(px: float, py: float, width: float, height: float,
                 cam_pos, cam_target, fov_deg: float):
    """``(origin, direction)`` for a Qt widget pixel.

    Qt's origin is top-left; ``camera_ray`` speaks GL (bottom-left,
    pixel centres). The flip is the same one ``pick_at`` makes, so a
    click that named a face and a click that starts a line agree about
    where they hit.
    """
    from kenforma.gpu.face_pick import camera_ray

    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return None
    gl_px = float(px) + 0.5
    gl_py = height - float(py) - 1.0 + 0.5
    try:
        return camera_ray(gl_px, gl_py, width, height,
                          cam_pos, cam_target, float(fov_deg))
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def uv_at_pixel(px: float, py: float, width: float, height: float,
                cam_pos, cam_target, fov_deg: float,
                frame: SketchPlaneFrame) -> Optional[Uv]:
    """Sketch UV under a Qt pixel, or None when the ray misses the plane."""
    ray = qt_pixel_ray(px, py, width, height, cam_pos, cam_target, fov_deg)
    if ray is None:
        return None
    origin, direction = ray
    return hit_uv(origin, direction, frame)


def world_from_uv(frame: SketchPlaneFrame, u: float, v: float) -> Vec3:
    """World point of sketch ``(u, v)``."""
    o, x, y = frame.origin, frame.ax_x, frame.ax_y
    return (o[0] + u * x[0] + v * y[0],
            o[1] + u * x[1] + v * y[1],
            o[2] + u * x[2] + v * y[2])


# ── The gesture ───────────────────────────────────────────────────────────────

class SketchDrawSession:
    """One in-progress line, circle, arc, rectangle, polygon, slot, spline, or ellipse.

    The window (or the viewport filter) drives it: ``press`` /
    ``move`` / ``release`` with sketch UV and the matching widget
    pixel, ``cancel`` from Esc. A :class:`SketchStroke` comes back
    only when the gesture finished and is long enough to write.

    ``tool`` selects the gesture, including regular polygon
    (N sides, inscribed/circumscribed) and centre-point slot.
    """

    def __init__(self, tool: str = TOOL_AUTO):
        self._tool = tool if tool in SKETCH_TOOLS else TOOL_AUTO
        self._press_uv: Optional[Uv] = None
        self._press_px: Optional[Tuple[float, float]] = None
        self._dragging = False
        self._circle_center: Optional[Uv] = None
        self._arc_center: Optional[Uv] = None
        self._arc_start: Optional[Uv] = None
        self._arc_start_angle: float = 0.0
        self._arc_sweep: float = 0.0
        self._poly_points: list = []
        self._poly_first_px: Optional[Tuple[float, float]] = None
        self._slot_c1: Optional[Uv] = None
        self._slot_c2: Optional[Uv] = None
        self._crect_center: Optional[Uv] = None
        self._shape_pts: list = []
        self._shape_snaps: list = []
        self._cslot_center: Optional[Uv] = None
        self._cslot_end: Optional[Uv] = None
        self._ngon_center: Optional[Uv] = None
        self._n_sides = DEFAULT_POLYGON_SIDES
        self._inscribed = True
        self._side_typed: Optional[int] = None
        self._spline_points: list = []
        self._spline_first_px: Optional[Tuple[float, float]] = None
        self._spline_last_px: Optional[Tuple[float, float]] = None
        self._ellipse_center: Optional[Uv] = None
        self._ellipse_major: Optional[Uv] = None
        self._ellipse_angle: float = 0.0
        self._line_start: Optional[Uv] = None
        self._tan_start: Optional[Uv] = None
        self._tan_tangent: Optional[Uv] = None
        self._tan_anchor: Optional[TangentArcAnchor] = None
        self._tan_tied: Tuple[TangentArcAnchor, ...] = ()
        self._tan_picked = False
        self._tan_normal = False
        self._tan_zoned = False
        self._chain_committed = False
        self._chain_arc = False
        self._chain_end_armed = False
        self._chain_left_end = False
        self._chain_last_anchor: Optional[TangentArcAnchor] = None
        self._chain_last_from: Optional[Uv] = None
        self.entities: Sequence = ()
        self.selection: Sequence = ()
        self.px_per_m: Optional[float] = None
        self.sketch_snap = True
        self.snap_skip = False
        self._press_skip = False
        self._draft: Optional[SketchDraft] = None
        self._draw_refusal = None
        self._jog = None
        self.construction = self._tool == TOOL_CENTERLINE
        self._xform_base: Optional[Uv] = None
        self._xform_dest: Optional[Uv] = None
        self._xform_ref: Optional[Uv] = None
        self._xform_box_start: Optional[Uv] = None
        self._xform_box: Optional[Tuple[Uv, Uv]] = None
        self._xform_center_name = ''
        self.transform_preview: tuple = ()

    @property
    def n_sides(self) -> int:
        return self._n_sides

    @property
    def inscribed(self) -> bool:
        return self._inscribed

    @property
    def tool(self) -> str:
        return self._tool

    def set_tool(self, tool: str) -> None:
        """Switch tool and drop any in-progress entity."""
        self.cancel()
        self._tool = tool if tool in SKETCH_TOOLS else TOOL_AUTO
        self._jog = None
        self.construction = self._tool == TOOL_CENTERLINE

    @property
    def draft(self) -> Optional[SketchDraft]:
        return self._draft

    @property
    def pending(self) -> bool:
        """True when a stroke is in progress — Esc should drop it."""
        return (self._press_uv is not None
                or self._circle_center is not None
                or self._arc_center is not None
                or bool(self._poly_points)
                or self._slot_c1 is not None
                or self._crect_center is not None
                or bool(self._shape_pts)
                or self._cslot_center is not None
                or self._ngon_center is not None
                or bool(self._spline_points)
                or self._ellipse_center is not None
                or self._line_start is not None
                or self._tan_start is not None
                or self._xform_base is not None
                or self._xform_ref is not None
                or self._xform_box_start is not None
                or self._xform_box is not None
                or self._draft is not None
                or (self._tool == TOOL_JOG_LINE
                    and self._jog is not None
                    and getattr(self._jog, 'pending', False)))

    def line_chain_pending(self) -> bool:
        return self._tool in LINE_CHAIN_TOOLS and (
            self._line_start is not None
            or (self._draft is not None
                and self._draft.kind in ('line', 'centerline')))

    def set_construction(self, on: bool) -> None:
        self.construction = bool(on)

    def cancel(self) -> bool:
        """Drop the in-progress entity. True when there was one."""
        had = self.pending
        self._reset_press()
        self._circle_center = None
        self._reset_arc()
        self._reset_polygon()
        self._reset_slot()
        self._crect_center = None
        self._shape_pts = []
        self._shape_snaps = []
        self._reset_center_slot()
        self._ngon_center = None
        self._side_typed = None
        self._reset_spline()
        self._reset_ellipse()
        self._line_start = None
        self._reset_tangent_arc()
        self._reset_chain_transition()
        self._draft = None
        self._draw_refusal = None
        self._clear_transform()
        if self._jog is not None:
            self._jog.cancel()
        self.construction = self._tool == TOOL_CENTERLINE
        return had

    def end_chain(self) -> bool:
        """Double-click / End chain: drop a pending line start."""
        had = self._line_start is not None or self._chain_arc or (
            self._tool in LINE_CHAIN_TOOLS and self._draft is not None)
        self._line_start = None
        self._reset_press()
        self._reset_tangent_arc()
        self._reset_chain_transition()
        self._draft = None
        self.construction = self._tool == TOOL_CENTERLINE
        return had

    def _reset_press(self) -> None:
        self._press_uv = None
        self._press_px = None
        self._dragging = False

    def _reset_arc(self) -> None:
        self._arc_center = None
        self._arc_start = None
        self._arc_start_angle = 0.0
        self._arc_sweep = 0.0

    def _reset_tangent_arc(self) -> None:
        self._tan_start = None
        self._tan_tangent = None
        self._tan_anchor = None
        self._tan_tied = ()
        self._tan_picked = False
        self._tan_normal = False
        self._tan_zoned = False

    def _reset_chain_transition(self) -> None:
        self._chain_committed = False
        self._chain_arc = False
        self._chain_end_armed = False
        self._chain_left_end = False
        self._chain_last_anchor = None
        self._chain_last_from = None

    def _reset_polygon(self) -> None:
        self._poly_points = []
        self._poly_first_px = None

    def _reset_slot(self) -> None:
        self._slot_c1 = None
        self._slot_c2 = None

    def _reset_center_slot(self) -> None:
        self._cslot_center = None
        self._cslot_end = None

    def _reset_spline(self) -> None:
        self._spline_points = []
        self._spline_first_px = None
        self._spline_last_px = None

    def _reset_ellipse(self) -> None:
        self._ellipse_center = None
        self._ellipse_major = None
        self._ellipse_angle = 0.0

    def _jog_session(self):
        if self._jog is None:
            from kenforma.ui.sketch_jog import JogSession
            self._jog = JogSession()
        return self._jog

    def _hit_jog_line(self, uv):
        from kenforma.ui.sketch_jog import hit_jog_line
        return hit_jog_line(uv, self.entities or ())

    def _press_jog(self, uv, px) -> Optional[SketchDraft]:
        from kenforma.ui.picking import Refusal
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        jog = self._jog_session()
        if jog.line is None:
            result = jog.pick_line(self._hit_jog_line(uv))
            self._draw_refusal = result if isinstance(result, Refusal) else None
            self._draft = jog.draft()
            return self._draft
        if jog.s is None:
            result = jog.pick_start(uv)
            self._draw_refusal = result if isinstance(result, Refusal) else None
            self._draft = jog.draft()
            return self._draft
        result = jog.move_offset(uv)
        self._draw_refusal = result if isinstance(result, Refusal) else None
        self._draft = jog.draft()
        return self._draft

    def _move_jog(self, uv, px) -> Optional[SketchDraft]:
        from kenforma.ui.picking import Refusal
        self._mark_drag(px)
        jog = self._jog_session()
        if jog.line is None or jog.s is None:
            self._draft = jog.draft()
            return self._draft
        result = jog.move_offset(uv)
        self._draw_refusal = result if isinstance(result, Refusal) else None
        self._draft = jog.draft()
        return self._draft

    def _release_jog(self, uv, px) -> Optional[SketchStroke]:
        from kenforma.ui.picking import Refusal
        jog = self._jog_session()
        point = uv if uv is not None else self._press_uv
        dragged = self._was_drag(px)
        self._reset_press()
        if jog.line is None or jog.s is None:
            self._draft = jog.draft()
            return None
        if point is not None:
            jog.move_offset(point)
        if not dragged and (jog.w is None or jog.d is None):
            self._draft = jog.draft()
            return None
        planned = jog.commit()
        if isinstance(planned, Refusal):
            self._draw_refusal = planned
            self._draft = None
            return None
        self._draw_refusal = None
        self._draft = None
        return planned.to_stroke()

    def _apply_jog_number(self, value_m: float) -> Optional[SketchStroke]:
        from kenforma.ui.picking import Refusal
        jog = self._jog_session()
        planned = jog.apply_number(value_m)
        if planned is None:
            self._draft = jog.draft()
            self._draw_refusal = jog.notice if isinstance(
                jog.notice, Refusal) else None
            return None
        if isinstance(planned, Refusal):
            self._draw_refusal = planned
            self._draft = jog.draft()
            return None
        self._draw_refusal = None
        self._draft = None
        return planned.to_stroke()

    def _mark_drag(self, px: Optional[Tuple[float, float]]) -> None:
        if self._dragging or px is None or self._press_px is None:
            return
        dx = px[0] - self._press_px[0]
        dy = px[1] - self._press_px[1]
        if dx * dx + dy * dy > CLICK_PX_SQ:
            self._dragging = True

    def _was_drag(self, px: Optional[Tuple[float, float]]) -> bool:
        if self._dragging:
            return True
        if px is None or self._press_px is None:
            return False
        dx = px[0] - self._press_px[0]
        dy = px[1] - self._press_px[1]
        return dx * dx + dy * dy > CLICK_PX_SQ

    def press(self, uv: Optional[Uv],
              px: Optional[Tuple[float, float]] = None) -> Optional[SketchDraft]:
        """Left press. A miss (``uv is None``) is ignored."""
        if uv is None:
            return self._draft
        if self._tool in (TOOL_SELECT, TOOL_CONVERT_ENTITIES,
                          TOOL_CLOSE_TO_MODEL, TOOL_DYNAMIC_MIRROR):
            return None
        if self._tool in TRANSFORM_TOOLS:
            return self._press_transform(uv, px)
        if self._tool == TOOL_JOG_LINE:
            return self._press_jog(uv, px)
        if self._tool == TOOL_ARC:
            return self._press_arc(uv, px)
        if self._tool == TOOL_TANGENT_ARC:
            return self._press_tangent_arc(uv, px)
        if self._tool == TOOL_SPLINE:
            return self._press_spline(uv, px)
        if self._tool == TOOL_ELLIPSE:
            return self._press_ellipse(uv, px)
        if self._tool == TOOL_POLYGON:
            return self._press_polygon(uv, px)
        if self._tool == TOOL_REGULAR_POLYGON:
            return self._press_regular_polygon(uv, px)
        if self._tool in (TOOL_CENTER_RECTANGLE, TOOL_MIDPOINT_LINE):
            return self._press_center_rectangle(uv, px)
        if self._tool in CLICK3_TOOLS:
            return self._press_shape3(uv, px)
        if self._tool == TOOL_SLOT:
            return self._press_slot(uv, px)
        if self._tool == TOOL_CENTER_SLOT:
            return self._press_center_slot(uv, px)
        if self._tool == TOOL_RECTANGLE:
            self._press_uv = uv
            self._press_px = px
            self._dragging = False
            self._draft = None
            return None
        if self._tool in (TOOL_POINT, TOOL_TEXT):
            kind = 'text' if self._tool == TOOL_TEXT else 'point'
            self._press_uv = uv
            self._press_px = px
            self._dragging = False
            self._draft = SketchDraft(kind, uv, uv)
            return self._draft
        if self._tool in LINE_CHAIN_TOOLS:
            return self._press_line_chain(uv, px)
        if self._circle_center is not None:
            # Second click of click-radius: this press names the
            # radius point; release will commit.
            self._press_uv = uv
            self._press_px = px
            self._draft = SketchDraft('circle', self._circle_center, uv)
            return self._draft
        if self._tool == TOOL_CIRCLE and self._circle_center is None:
            self._press_uv = uv
            self._press_px = px
            self._dragging = False
            self._draft = None
            return None
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def move(self, uv: Optional[Uv],
             px: Optional[Tuple[float, float]] = None) -> Optional[SketchDraft]:
        """Pointer moved. Updates the draft; writes nothing."""
        if uv is None:
            return self._draft
        if self._tool in (TOOL_SELECT, TOOL_CONVERT_ENTITIES,
                          TOOL_CLOSE_TO_MODEL, TOOL_DYNAMIC_MIRROR):
            return None
        if self._tool in TRANSFORM_TOOLS:
            return self._move_transform(uv, px)
        if self._tool == TOOL_JOG_LINE:
            return self._move_jog(uv, px)
        if self._tool == TOOL_ARC:
            return self._move_arc(uv, px)
        if self._tool == TOOL_TANGENT_ARC:
            return self._move_tangent_arc(uv, px)
        if self._tool == TOOL_SPLINE:
            return self._move_spline(uv, px)
        if self._tool == TOOL_ELLIPSE:
            return self._move_ellipse(uv, px)
        if self._tool == TOOL_POLYGON:
            return self._move_polygon(uv, px)
        if self._tool == TOOL_REGULAR_POLYGON:
            return self._move_regular_polygon(uv, px)
        if self._tool in (TOOL_CENTER_RECTANGLE, TOOL_MIDPOINT_LINE):
            return self._move_center_rectangle(uv, px)
        if self._tool in CLICK3_TOOLS:
            return self._move_shape3(uv, px)
        if self._tool == TOOL_SLOT:
            return self._move_slot(uv, px)
        if self._tool == TOOL_CENTER_SLOT:
            return self._move_center_slot(uv, px)
        if self._tool == TOOL_RECTANGLE:
            return self._move_rectangle(uv, px)
        if self._tool in (TOOL_POINT, TOOL_TEXT):
            kind = 'text' if self._tool == TOOL_TEXT else 'point'
            self._draft = SketchDraft(kind, uv, uv)
            return self._draft
        if self._tool in LINE_CHAIN_TOOLS:
            return self._move_line_chain(uv, px)
        if self._circle_center is not None:
            self._draft = SketchDraft('circle', self._circle_center, uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            if self._tool == TOOL_CIRCLE:
                self._draft = SketchDraft('circle', self._press_uv, uv)
            else:
                self._draft = SketchDraft('line', self._press_uv, uv)
        return self._draft

    def release(self, uv: Optional[Uv],
                px: Optional[Tuple[float, float]] = None
                ) -> Optional[SketchStroke]:
        """Left release. A stroke, or None when this was a click / miss."""
        if self._tool in (TOOL_SELECT, TOOL_CONVERT_ENTITIES,
                          TOOL_CLOSE_TO_MODEL, TOOL_DYNAMIC_MIRROR):
            return None
        if self._tool in TRANSFORM_TOOLS:
            return self._release_transform(uv, px)
        if self._tool == TOOL_JOG_LINE:
            return self._release_jog(uv, px)
        if self._tool == TOOL_ARC:
            return self._release_arc(uv, px)
        if self._tool == TOOL_TANGENT_ARC:
            return self._release_tangent_arc(uv, px)
        if self._tool == TOOL_SPLINE:
            return self._release_spline(uv, px)
        if self._tool == TOOL_ELLIPSE:
            return self._release_ellipse(uv, px)
        if self._tool == TOOL_POLYGON:
            return self._release_polygon(uv, px)
        if self._tool == TOOL_REGULAR_POLYGON:
            return self._release_regular_polygon(uv, px)
        if self._tool in (TOOL_CENTER_RECTANGLE, TOOL_MIDPOINT_LINE):
            return self._release_center_rectangle(uv, px)
        if self._tool in CLICK3_TOOLS:
            return self._release_shape3(uv, px)
        if self._tool == TOOL_SLOT:
            return self._release_slot(uv, px)
        if self._tool == TOOL_CENTER_SLOT:
            return self._release_center_slot(uv, px)
        if self._tool == TOOL_RECTANGLE:
            return self._release_rectangle(uv, px)
        if self._tool in (TOOL_POINT, TOOL_TEXT):
            return self._release_point(uv)
        if self._tool in LINE_CHAIN_TOOLS:
            return self._release_line_chain(uv, px)
        point = uv if uv is not None else self._press_uv
        if self._circle_center is not None:
            centre = self._circle_center
            self._reset_press()
            if point is None:
                return None
            radius = math.hypot(point[0] - centre[0], point[1] - centre[1])
            if radius < MIN_LENGTH_M:
                # Still pending — they can keep moving and click again.
                self._draft = SketchDraft('circle', centre, point)
                return None
            self._circle_center = None
            self._draft = None
            return SketchStroke('circle', centre, point, radius)

        start = self._press_uv
        dragging = self._was_drag(px)
        self._reset_press()

        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            self._draft = None
            if length < MIN_LENGTH_M:
                return None
            if self._tool == TOOL_CIRCLE:
                return SketchStroke('circle', start, end, length)
            return SketchStroke('line', start, end)
        # A click: the circle's centre. Radius waits on the next click.
        self._circle_center = start
        self._draft = SketchDraft('circle', start, start)
        return None

    # ── Rectangle: opposite-corner click-drag ─────────────────────────────────

    def _move_rectangle(self, uv: Uv,
                        px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = SketchDraft('rectangle', self._press_uv, uv)
        return self._draft

    def _release_rectangle(self, uv: Optional[Uv],
                           px: Optional[Tuple[float, float]]
                           ) -> Optional[SketchStroke]:
        start = self._press_uv
        dragging = self._was_drag(px)
        point = uv if uv is not None else start
        self._reset_press()
        self._draft = None
        if start is None or not dragging or point is None:
            return None
        width = abs(point[0] - start[0])
        height = abs(point[1] - start[1])
        if width < MIN_LENGTH_M or height < MIN_LENGTH_M:
            return None
        return SketchStroke('rectangle', start, point)

    # ── Point: each click is one point. Line / Centerline: click-click chain ─

    def _line_kind(self) -> str:
        if self._tool == TOOL_INFINITE_LINE:
            return TOOL_INFINITE_LINE
        return 'centerline' if self.construction else 'line'

    def _press_line_chain(self, uv: Uv,
                          px: Optional[Tuple[float, float]]
                          ) -> Optional[SketchDraft]:
        self._press_uv, self._press_px, self._dragging = uv, px, False
        if self._chain_arc:
            self._draft = self._tangent_arc_draft(uv)
            return self._draft
        if self._line_start is not None:
            self._draft = SketchDraft(self._line_kind(), self._line_start, uv)
            return self._draft
        self._draft = None
        return None

    def _move_line_chain(self, uv: Uv,
                         px: Optional[Tuple[float, float]]
                         ) -> Optional[SketchDraft]:
        if self._chain_arc:
            return self._move_chain_arc(uv, px)
        kind = self._line_kind()
        if self._line_start is not None:
            if self._offer_chain_arc_gesture(uv):
                return self._draft
            self._draft = SketchDraft(kind, self._line_start, uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = SketchDraft(kind, self._press_uv, uv)
        return self._draft

    def _commit_line_chain(self, start: Uv, end: Uv, *,
                           chain: bool = True) -> Optional[SketchStroke]:
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        if length < MIN_LENGTH_M:
            return None
        self._line_start = end if chain else None
        self._draft = None
        if chain:
            self._chain_committed = True
            self._remember_chain_line(start, end)
            self._chain_end_armed = False
            self._chain_left_end = False
        else:
            self._reset_chain_transition()
        return SketchStroke(self._line_kind(), start, end)

    def _release_line_chain(self, uv: Optional[Uv],
                            px: Optional[Tuple[float, float]]
                            ) -> Optional[SketchStroke]:
        if self._chain_arc:
            return self._release_chain_arc(uv, px)
        point = uv if uv is not None else self._press_uv
        dragging = self._was_drag(px)
        start = self._line_start if self._line_start is not None else self._press_uv
        self._reset_press()
        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            # A drag is one segment (SolidWorks). The next drag
            # starts at its own press, not this end.
            stroke = self._commit_line_chain(start, end, chain=False)
            if stroke is None:
                self._draft = SketchDraft(self._line_kind(), start, end)
            return stroke
        if self._line_start is None:
            self._line_start = start
            self._draft = SketchDraft(self._line_kind(), start, start)
            return None
        if point is None:
            return None
        stroke = self._commit_line_chain(
            start, point, chain=self._tool != TOOL_INFINITE_LINE)
        if stroke is None:
            self._draft = SketchDraft(self._line_kind(), start, point)
        return stroke

    def toggle_chain_arc(self) -> bool:
        """A: next Line-chain segment is a tangent arc, or a line again.

        Line only, after at least one committed click-click segment.
        Centerline and Midpoint Line ignore it. True when consumed.
        """
        pointer = self._draft.end if self._draft is not None else self._line_start
        if self._chain_arc:
            self._exit_chain_arc(pointer)
            at_end = pointer is not None and self._near_chain_end(pointer)
            self._chain_end_armed = False
            self._chain_left_end = not at_end
            return True
        if not self._enter_chain_arc(pointer):
            return False
        return True

    def _can_chain_arc(self) -> bool:
        return (
            self._tool == TOOL_LINE
            and self._chain_committed
            and self._line_start is not None
        )

    def _near_chain_end(self, uv: Uv) -> bool:
        start = self._line_start
        if start is None:
            return False
        try:
            scale = float(self.px_per_m) if self.px_per_m is not None else 0.0
        except (TypeError, ValueError):
            scale = 0.0
        tol = (TANGENT_ARC_HIT_PX / scale) if scale > 0.0 else 1e-4
        return math.hypot(uv[0] - start[0], uv[1] - start[1]) <= tol + 1e-15

    def _chain_anchor(self) -> Optional[TangentArcAnchor]:
        stored = self._chain_last_anchor
        if stored is not None:
            named = self._named_last_segment(stored)
            return named if named is not None else stored
        start = self._line_start
        if start is None:
            return None
        if self.entities:
            return tangent_arc_anchor_at(
                start, self.entities, px_per_m=self.px_per_m)
        return None

    def _named_last_segment(self, stored: TangentArcAnchor
                            ) -> Optional[TangentArcAnchor]:
        """Overlay names for the last committed segment, not a neighbour.

        #3604 NIT-B: when several entities end here with a G1-equal
        tangent (a collinear neighbour), prefer the one whose other end
        is where the committed segment started; else the last match.
        """
        if not self.entities:
            return None
        try:
            scale = float(self.px_per_m) if self.px_per_m is not None else 0.0
        except (TypeError, ValueError):
            scale = 0.0
        tol = (TANGENT_ARC_HIT_PX / scale) if scale > 0.0 else 1e-4
        best = None
        own = None
        origin = self._chain_last_from
        for entity in self.entities:
            ends = _entity_endpoints(entity)
            for role, point, tangent in ends:
                if point is None or tangent is None:
                    continue
                if math.hypot(
                        point[0] - stored.uv[0],
                        point[1] - stored.uv[1]) > tol + 1e-15:
                    continue
                if tangent_g1_angle(tangent, stored.tangent) > (
                        TANGENT_ARC_G1_TOL_RAD):
                    continue
                source, pname, kind, lineno, src_role = _anchor_names(
                    entity, role)
                best = TangentArcAnchor(
                    stored.uv, stored.tangent, source, pname, kind, lineno,
                    src_role)
                if origin is not None and any(
                        other_role != role and other is not None
                        and math.hypot(
                            other[0] - origin[0],
                            other[1] - origin[1]) <= tol + 1e-15
                        for other_role, other, _t in ends):
                    own = best
        return own if own is not None else best

    def _remember_chain_line(self, start: Uv, end: Uv) -> None:
        tangent = _vunit(_vsub(end, start))
        if tangent is None:
            return
        self._chain_last_anchor = TangentArcAnchor(
            end, tangent, source_kind='line', source_role='end')
        self._chain_last_from = start

    def _remember_chain_arc(self, locus, end: Uv) -> None:
        _centre, _radius, start_ang, sweep = locus
        end_ang = float(start_ang) + float(sweep)
        sign = 1.0 if float(sweep) >= 0.0 else -1.0
        leave = _vunit((sign * -math.sin(end_ang), sign * math.cos(end_ang)))
        if leave is None:
            return
        self._chain_last_anchor = TangentArcAnchor(
            end, leave, source_kind='arc', source_role='end')
        centre, radius = _centre, float(locus[1])
        self._chain_last_from = (
            centre[0] + radius * math.cos(float(start_ang)),
            centre[1] + radius * math.sin(float(start_ang)))

    def _enter_chain_arc(self, pointer: Optional[Uv] = None,
                         zoned: bool = False) -> bool:
        if not self._can_chain_arc():
            return False
        anchor = self._chain_anchor()
        if anchor is None:
            return False
        self._chain_arc = True
        self._draw_refusal = None
        self._tan_start = anchor.uv
        self._tan_tangent = anchor.tangent
        self._tan_anchor = anchor
        self._tan_normal = False
        self._tan_zoned = bool(zoned)
        leave = chain_arc_normal_leave(anchor, pointer) if zoned else None
        if leave is not None:
            self._tan_tangent = leave
            self._tan_normal = True
        hover = pointer if pointer is not None else anchor.uv
        self._draft = self._tangent_arc_draft(hover)
        return True

    def _exit_chain_arc(self, pointer: Optional[Uv] = None) -> bool:
        if not self._chain_arc:
            return False
        self._chain_arc = False
        self._reset_tangent_arc()
        self._draw_refusal = None
        hover = pointer if pointer is not None else self._line_start
        if self._line_start is not None and hover is not None:
            self._draft = SketchDraft(self._line_kind(), self._line_start, hover)
        else:
            self._draft = None
        return True

    def _offer_chain_arc_gesture(self, uv: Uv) -> bool:
        """SW return-to-end then away. True when the draft became an arc."""
        if not self._can_chain_arc():
            return False
        at_end = self._near_chain_end(uv)
        if at_end:
            if self._chain_left_end:
                self._chain_end_armed = True
            return False
        self._chain_left_end = True
        if not self._chain_end_armed:
            return False
        if not self._enter_chain_arc(uv, zoned=True):
            return False
        self._chain_end_armed = False
        return True

    def _move_chain_arc(self, uv: Uv,
                        px: Optional[Tuple[float, float]]
                        ) -> Optional[SketchDraft]:
        self._mark_drag(px)
        if self._near_chain_end(uv):
            self._exit_chain_arc(uv)
            self._chain_end_armed = False
            self._chain_left_end = False
            return self._draft
        self._draw_refusal = None
        self._draft = self._tangent_arc_draft(uv)
        return self._draft

    def _release_chain_arc(self, uv: Optional[Uv],
                           px: Optional[Tuple[float, float]]
                           ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        self._reset_press()
        if point is None:
            return None
        return self._finish_transition_arc(self._commit_tangent_arc(point))

    def _finish_transition_arc(self, stroke: Optional[SketchStroke]
                               ) -> Optional[SketchStroke]:
        if stroke is None:
            return None
        end = stroke.end
        centre = stroke.start
        locus = (
            centre, stroke.radius, stroke.start_angle, stroke.sweep_angle)
        self._chain_arc = False
        self._line_start = end
        self._chain_committed = True
        self._chain_end_armed = False
        self._chain_left_end = False
        self._remember_chain_arc(locus, end)
        return stroke

    def _release_point(self, uv: Optional[Uv]) -> Optional[SketchStroke]:
        if self._press_uv is None:
            return None
        point = uv if uv is not None else self._press_uv
        self._reset_press()
        self._draft = None
        if point is None:
            return None
        kind = 'text' if self._tool == TOOL_TEXT else 'point'
        return SketchStroke(kind, point, point)

    # ── Regular polygon: centre, then radius; N sides ─────────────────────────

    def _regular_polygon_draft(self, pointer: Uv) -> SketchDraft:
        centre = self._ngon_center or self._press_uv or pointer
        pts = regular_polygon_vertices(
            centre, pointer, self._n_sides, self._inscribed)
        return SketchDraft(
            'regular_polygon', centre, pointer, points=pts,
            n_sides=self._n_sides, inscribed=self._inscribed)

    def _press_regular_polygon(self, uv: Uv,
                               px: Optional[Tuple[float, float]]
                               ) -> Optional[SketchDraft]:
        if self._ngon_center is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = self._regular_polygon_draft(uv)
            return self._draft
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def _move_regular_polygon(self, uv: Uv,
                              px: Optional[Tuple[float, float]]
                              ) -> Optional[SketchDraft]:
        if self._ngon_center is not None:
            self._draft = self._regular_polygon_draft(uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = self._regular_polygon_draft(uv)
        return self._draft

    def _commit_regular_polygon(self, centre: Uv, pointer: Uv
                                ) -> Optional[SketchStroke]:
        pts = regular_polygon_vertices(
            centre, pointer, self._n_sides, self._inscribed)
        if not polygon_is_writable(pts):
            return None
        radius = math.hypot(
            float(pointer[0]) - float(centre[0]),
            float(pointer[1]) - float(centre[1]))
        self._ngon_center = None
        self._side_typed = None
        self._draft = None
        return SketchStroke(
            'regular_polygon', centre, pointer, radius, points=pts,
            n_sides=self._n_sides, inscribed=self._inscribed)

    def _release_regular_polygon(self, uv: Optional[Uv],
                                 px: Optional[Tuple[float, float]]
                                 ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        if self._ngon_center is not None:
            self._reset_press()
            if point is None:
                return None
            stroke = self._commit_regular_polygon(self._ngon_center, point)
            if stroke is None:
                self._draft = self._regular_polygon_draft(point)
            return stroke
        start = self._press_uv
        dragging = self._was_drag(px)
        self._reset_press()
        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            stroke = self._commit_regular_polygon(start, end)
            if stroke is None:
                self._ngon_center = start
                self._draft = self._regular_polygon_draft(end)
            return stroke
        self._ngon_center = start
        self._draft = self._regular_polygon_draft(start)
        return None

    def _crect_writable(self, centre: Uv, corner: Uv) -> bool:
        return (abs(float(corner[0]) - float(centre[0])) >= MIN_LENGTH_M
                and abs(float(corner[1]) - float(centre[1])) >= MIN_LENGTH_M)

    def _anchor_draft(self, anchor: Uv, pointer: Uv) -> SketchDraft:
        if self._tool != TOOL_MIDPOINT_LINE:
            return SketchDraft('center_rectangle', anchor, pointer)
        ends = midpoint_line_ends(anchor, pointer)
        if ends is None:
            return SketchDraft(TOOL_MIDPOINT_LINE, anchor, pointer)
        return SketchDraft(TOOL_MIDPOINT_LINE, ends[0], ends[1], mid=anchor)

    def _press_center_rectangle(self, uv: Uv,
                                px: Optional[Tuple[float, float]]
                                ) -> Optional[SketchDraft]:
        if self._crect_center is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = self._anchor_draft(self._crect_center, uv)
            return self._draft
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def _move_center_rectangle(self, uv: Uv,
                               px: Optional[Tuple[float, float]]
                               ) -> Optional[SketchDraft]:
        if self._crect_center is not None:
            self._draft = self._anchor_draft(self._crect_center, uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = self._anchor_draft(self._press_uv, uv)
        return self._draft

    def _commit_center_rectangle(self, centre: Uv, corner: Uv
                                 ) -> Optional[SketchStroke]:
        if self._tool == TOOL_MIDPOINT_LINE:
            if midpoint_line_ends(centre, corner) is None:
                return None
            self._crect_center = None
            self._draft = None
            return SketchStroke(TOOL_MIDPOINT_LINE, centre, corner)
        if not self._crect_writable(centre, corner):
            return None
        self._crect_center = None
        self._draft = None
        return SketchStroke('center_rectangle', centre, corner)

    def _release_center_rectangle(self, uv: Optional[Uv],
                                  px: Optional[Tuple[float, float]]
                                  ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        if self._crect_center is not None:
            if point is None:
                return None
            stroke = self._commit_center_rectangle(self._crect_center, point)
            if stroke is None:
                self._draft = self._anchor_draft(self._crect_center, point)
            self._reset_press()
            return stroke
        start = self._press_uv
        dragging = self._was_drag(px)
        self._reset_press()
        if start is None or point is None:
            self._draft = None
            return None
        if dragging:
            stroke = self._commit_center_rectangle(start, point)
            if stroke is None:
                self._crect_center = start
                self._draft = self._anchor_draft(start, point)
            return stroke
        self._crect_center = start
        self._draft = self._anchor_draft(start, start)
        return None

    def _shape3_corners(self, p1: Uv, p2: Uv, p3: Uv):
        if self._tool == TOOL_THREE_POINT_CENTER:
            return three_point_center_corners(p1, p2, p3)
        if self._tool == TOOL_PARALLELOGRAM:
            return parallelogram_corners(p1, p2, p3)
        return three_point_corner_corners(p1, p2, p3)

    def _shape3_draft(self, pointer: Uv) -> Optional[SketchDraft]:
        live = list(self._shape_pts or ([self._press_uv] if self._press_uv else []))
        if pointer is not None and (not live or pointer != live[-1]):
            live.append(pointer)
        if self._tool == TOOL_THREE_POINT_ARC:
            if len(live) >= 3:
                locus = three_point_arc_locus(live[0], live[1], live[2])
                if locus is not None:
                    centre, _radius, start, sweep = locus
                    return SketchDraft(
                        'arc', centre, live[-1], mid=live[0],
                        start_angle=start, sweep_angle=sweep)
            if len(live) >= 2:
                return SketchDraft('arc', live[0], live[-1])
            return SketchDraft('arc', live[0], pointer) if live else None
        if self._tool == TOOL_PERIMETER_CIRCLE:
            if len(live) >= 3:
                locus = three_point_arc_locus(live[0], live[1], live[2])
                if locus is not None:
                    centre, _radius, _start, _sweep = locus
                    return SketchDraft('circle', centre, live[-1])
            if live:
                return SketchDraft('circle', live[0], live[0])
            return None
        if len(live) >= 3:
            corners = self._shape3_corners(live[0], live[1], live[2])
            if corners is not None:
                return SketchDraft(
                    self._tool, live[0], live[-1], mid=live[2], points=corners)
        if len(live) >= 2:
            return SketchDraft(self._tool, live[0], live[-1], points=tuple(live[:2]))
        return SketchDraft(self._tool, live[0], pointer, points=()) if live else None

    def _press_shape3(self, uv, px):
        self._press_uv, self._press_px, self._dragging = uv, px, False
        self._press_skip = bool(getattr(self, 'snap_skip', False))
        self._draft = self._shape3_draft(uv)
        return self._draft

    def _move_shape3(self, uv, px):
        self._mark_drag(px)
        self._draft = self._shape3_draft(uv)
        return self._draft

    def _shape3_click_refusal(self, p1, p2, p3=None):
        if self._tool == TOOL_THREE_POINT_ARC:
            return three_point_arc_refusal(p1, p2, p3)
        if self._tool == TOOL_PERIMETER_CIRCLE:
            return perimeter_circle_refusal(p1, p2, p3)
        return None

    def _snap_at(self, uv, *, skip=None):
        if not getattr(self, 'sketch_snap', True):
            return None
        if skip is None:
            skip = bool(getattr(self, 'snap_skip', False))
        if skip or not self.entities:
            return None
        from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M
        from kenforma.ui.sketch_snap import snap_target_at

        scale = self.px_per_m if self.px_per_m else DEFAULT_PX_PER_M
        return snap_target_at(uv, self.entities, px_per_m=scale)

    def _snap_click(self, uv, *, skip=None):
        target = self._snap_at(uv, skip=skip)
        if target is not None:
            return _uv(target.uv), target
        return _uv(uv), None

    def _snap_record(self, target) -> None:
        if target is None:
            self._shape_snaps.append(('', ''))
            return
        from kenforma.ui.sketch_entity_feedback import overlay_kind
        from kenforma.ui.sketch_snap import KIND_MIDPOINT, KIND_ON_CURVE

        kind = str(getattr(target, 'kind', '') or '')
        name = str(
            getattr(target, 'point_name', '')
            or getattr(target, 'line_name', '')
            or getattr(target, 'entity_name', '')
            or '')
        # sk.midpoint takes a line only; an arc/circle mid-sweep is on_curve.
        if kind == KIND_MIDPOINT and overlay_kind(
                getattr(target, 'entity', None)) != 'line':
            kind = KIND_ON_CURVE
        self._shape_snaps.append((kind, name))

    def _trim_shape3(self, n: int) -> None:
        self._shape_pts = self._shape_pts[:n]
        self._shape_snaps = self._shape_snaps[:n]

    def _perimeter_stroke(self, centre, radius, *pts):
        picks = tuple(_uv(p) for p in pts)
        kinds = tuple(k for k, _n in self._shape_snaps[:len(picks)])
        names = tuple(n for _k, n in self._shape_snaps[:len(picks)])
        self._shape_pts, self._shape_snaps, self._draft = [], [], None
        self._draw_refusal = None
        return SketchStroke(
            TOOL_PERIMETER_CIRCLE, centre, picks[0] if picks else (0.0, 0.0),
            radius, points=picks, snap_kinds=kinds, snap_names=names)

    def _commit_shape3(self, p1, p2, p3):
        if self._tool == TOOL_THREE_POINT_ARC:
            locus = three_point_arc_locus(p1, p2, p3)
            if locus is None:
                self._draw_refusal = three_point_arc_refusal(p1, p2, p3)
                return None
            self._draw_refusal = None
            centre, radius, start, sweep = locus
            self._shape_pts, self._draft = [], None
            return SketchStroke('arc', centre, p2, radius, start, sweep)
        if self._tool == TOOL_PERIMETER_CIRCLE:
            locus = three_point_arc_locus(p1, p2, p3)
            if locus is None:
                self._draw_refusal = perimeter_circle_refusal(p1, p2, p3)
                return None
            centre, radius, _start, _sweep = locus
            return self._perimeter_stroke(centre, radius, p1, p2, p3)
        corners = self._shape3_corners(p1, p2, p3)
        if corners is None:
            return None
        self._shape_pts, self._draft = [], None
        return SketchStroke(self._tool, p1, p2, points=corners, mid=p3)

    def _commit_shape3_length(self, value_m: float):
        p1, p2 = self._shape_pts[0], self._shape_pts[1]
        if self._tool == TOOL_PERIMETER_CIRCLE:
            hover = self._draft.end if self._draft is not None else p2
            locus = perimeter_circle_from_radius(p1, p2, value_m, hover)
            if locus is None:
                from kenforma.ui.picking import Refusal
                chord = math.hypot(*_vsub(_uv(p2), _uv(p1)))
                try:
                    r = float(value_m)
                except (TypeError, ValueError):
                    r = float('nan')
                if math.isfinite(r) and r + 1e-15 < chord * 0.5:
                    self._draw_refusal = Refusal(THREE_POINT_ARC_SHORT_RADIUS)
                return None
            centre, radius = locus
            while len(self._shape_snaps) < 2:
                self._shape_snaps.append(('', ''))
            self._shape_snaps = self._shape_snaps[:2]
            return self._perimeter_stroke(centre, radius, p1, p2)
        if self._tool == TOOL_THREE_POINT_ARC:
            hover = self._draft.end if self._draft is not None else p2
            locus = three_point_arc_from_radius(p1, p2, value_m, hover)
            if locus is None:
                from kenforma.ui.picking import Refusal
                chord = math.hypot(*_vsub(_uv(p2), _uv(p1)))
                try:
                    r = float(value_m)
                except (TypeError, ValueError):
                    r = float('nan')
                if math.isfinite(r) and r + 1e-15 < chord * 0.5:
                    self._draw_refusal = Refusal(THREE_POINT_ARC_SHORT_RADIUS)
                return None
            self._draw_refusal = None
            centre, radius, start, sweep = locus
            self._shape_pts, self._draft = [], None
            return SketchStroke('arc', centre, p2, radius, start, sweep)
        mid = getattr(self._draft, 'mid', None)
        if self._tool == TOOL_PARALLELOGRAM:
            pointer = self._draft.end if self._draft is not None else (
                p2[0] + value_m, p2[1])
            return self._commit_shape3(
                p1, p2, _vadd(p2, _vmul(_vunit(_vsub(pointer, p2)) or (1.0, 0.0), value_m)))
        axis = _vunit(_vsub(p2, p1) if self._tool == TOOL_THREE_POINT_CENTER else _vperp(_vsub(p2, p1)))
        if axis is None:
            return None
        normal = _vperp(axis) if self._tool == TOOL_THREE_POINT_CENTER else axis
        sign = -1.0 if mid is not None and _vdot(_vsub(mid, p1), normal) < 0 else 1.0
        scale = value_m * (0.5 if self._tool == TOOL_THREE_POINT_CENTER else 1.0)
        return self._commit_shape3(p1, p2, _vadd(p1, _vmul(normal, sign * scale)))

    def _release_shape3(self, uv, px):
        point, start, dragging = uv if uv is not None else self._press_uv, self._press_uv, self._was_drag(px)
        self._reset_press()
        if point is None:
            return None
        if self._tool == TOOL_PERIMETER_CIRCLE:
            point, snap = self._snap_click(point)
            start_snap = None
            if start is not None:
                start, start_snap = self._snap_click(
                    start, skip=bool(getattr(self, '_press_skip', False)))
        else:
            snap = None
            start_snap = None
        if dragging and not self._shape_pts and start is not None:
            refusal = self._shape3_click_refusal(start, point)
            if refusal is not None:
                self._draw_refusal = refusal
                self._shape_pts = [start]
                self._shape_snaps = []
                if self._tool == TOOL_PERIMETER_CIRCLE:
                    self._snap_record(start_snap)
                self._draft = self._shape3_draft(point)
                return None
            self._shape_pts = [start, point]
            self._shape_snaps = []
            if self._tool == TOOL_PERIMETER_CIRCLE:
                self._snap_record(start_snap)
                self._snap_record(snap)
            self._draft = self._shape3_draft(point)
            return None
        self._shape_pts.append(point)
        if self._tool == TOOL_PERIMETER_CIRCLE:
            self._snap_record(snap)
        if len(self._shape_pts) < 3:
            if self._tool in (
                    TOOL_THREE_POINT_ARC, TOOL_PERIMETER_CIRCLE
                    ) and len(self._shape_pts) == 2:
                refusal = self._shape3_click_refusal(
                    self._shape_pts[0], self._shape_pts[1])
                if refusal is not None:
                    self._draw_refusal = refusal
                    self._trim_shape3(1)
                else:
                    self._draw_refusal = None
            else:
                self._draw_refusal = None
            self._draft = self._shape3_draft(point)
            return None
        stroke = self._commit_shape3(*self._shape_pts[:3])
        if stroke is None:
            self._trim_shape3(2)
            self._draft = self._shape3_draft(point)
        return stroke

    @property
    def click_stage(self) -> int:
        if self._tool == TOOL_STRETCH:
            if self._xform_box is not None:
                return 3 if self._xform_base is not None else 2
            return 1 if self._xform_box_start is not None else 0
        if self._tool in (TOOL_ROTATE, TOOL_SCALE):
            if self._xform_base is None:
                return 0
            return 2 if self._xform_ref is not None else 1
        if self._tool in TRANSFORM_TOOLS:
            return 1 if self._xform_base is not None else 0
        if self._tool == TOOL_JOG_LINE:
            jog = self._jog
            return int(getattr(jog, 'stage', 0) or 0) if jog is not None else 0
        if self._tool in (TOOL_MIDPOINT_LINE, TOOL_CENTER_RECTANGLE):
            return 1 if self._crect_center is not None else 0
        if self._tool == TOOL_TANGENT_ARC:
            return 1 if self._tan_start is not None else 0
        return len(self._shape_pts) if self._tool in CLICK3_TOOLS else 0

    @property
    def status_hint(self) -> str:
        if self._draw_refusal is not None:
            return str(self._draw_refusal)
        if self._tool == TOOL_LINE and self._chain_committed:
            if not self._chain_arc:
                return LINE_CHAIN_TRANSITION_HINT
            if self._tan_normal:
                return LINE_CHAIN_NORMAL_ARC_HINT
            if self._tan_zoned:
                return LINE_CHAIN_TANGENT_ARC_HINT
            return LINE_CHAIN_ARC_HINT
        from kenforma.ui.sketch_flyouts import tool_status_hint
        return tool_status_hint(self._tool, self.click_stage)

    @property
    def length_stage(self) -> bool:
        """True when a typed length can set the current rubber-band."""
        if self._tool == TOOL_REGULAR_POLYGON:
            return self._ngon_center is not None
        if self._tool == TOOL_CENTER_RECTANGLE:
            return self._crect_center is not None
        if self._tool == TOOL_MIDPOINT_LINE:
            return self._crect_center is not None
        if self._tool in CLICK3_TOOLS:
            return len(self._shape_pts) >= 2
        if self._tool == TOOL_CENTER_SLOT:
            return self._cslot_center is not None
        if self._tool == TOOL_SLOT:
            return self._slot_c1 is not None and self._slot_c2 is not None
        if self._tool in LINE_CHAIN_TOOLS:
            return self._line_start is not None
        if self._tool == TOOL_TANGENT_ARC:
            return self._tan_start is not None
        if self._tool == TOOL_STRETCH:
            return self._xform_box is not None and self._xform_base is not None
        if self._tool in TYPED_TRANSFORM_TOOLS:
            return self._xform_base is not None
        if self._tool == TOOL_JOG_LINE:
            jog = self._jog
            return bool(jog is not None and getattr(jog, 'length_stage', False))
        return False

    def type_digit(self, digit: int) -> Optional[SketchDraft]:
        """Accumulate a typed side count (3–32) while a regular polygon sits.

        Append only when the two-digit result is ≤ 32 so 12 works and
        3 then 4 becomes 4, not 32.
        """
        try:
            d = int(digit)
        except (TypeError, ValueError):
            return self._draft
        if d < 0 or d > 9:
            return self._draft
        if self._side_typed is not None and 1 <= self._side_typed <= 9:
            combined = self._side_typed * 10 + d
            if combined <= MAX_POLYGON_SIDES:
                self._side_typed = combined
            else:
                self._side_typed = d
        else:
            self._side_typed = d
        n = self._side_typed
        if n >= MIN_POLYGON_SIDES:
            self._n_sides = clamp_polygon_sides(n)
        return self._refresh_shape_draft()

    def set_sides(self, n: int) -> Optional[SketchDraft]:
        """Pin the regular-polygon side count."""
        self._n_sides = clamp_polygon_sides(n)
        self._side_typed = None
        return self._refresh_shape_draft()

    def toggle_inscribed(self) -> Optional[SketchDraft]:
        """Tab: inscribed vertices ↔ circumscribed sides."""
        self._inscribed = not self._inscribed
        return self._refresh_shape_draft()

    def apply_number(self, value_m: float) -> Optional[SketchStroke]:
        """Typed length in SI metres for the current rubber-band stage."""
        try:
            v = float(value_m)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v) or v < MIN_LENGTH_M:
            if ((self._tool == TOOL_TANGENT_ARC and self._tan_start is not None)
                    or self._chain_arc):
                from kenforma.ui.picking import Refusal
                self._draw_refusal = Refusal(
                    TANGENT_ARC_TYPED_RADIUS,
                    error_code='tangent_arc_typed_radius')
            return None
        if self._tool == TOOL_CENTER_RECTANGLE and self._crect_center is not None:
            cx, cy = self._crect_center
            half = v * 0.5
            return self._commit_center_rectangle(
                (cx, cy), (cx + half, cy + half))
        if self._tool == TOOL_MIDPOINT_LINE and self._crect_center is not None:
            end = self._point_at_length(self._crect_center, v * 0.5)
            return self._commit_center_rectangle(self._crect_center, end)
        if self._tool in CLICK3_TOOLS and len(self._shape_pts) >= 2:
            return self._commit_shape3_length(v)
        if self._tool == TOOL_TANGENT_ARC and self._tan_start is not None:
            return self._commit_tangent_arc_radius(v)
        if self._chain_arc:
            return self._finish_transition_arc(
                self._commit_tangent_arc_radius(v))
        if self._tool == TOOL_REGULAR_POLYGON and self._ngon_center is not None:
            pointer = self._point_at_length(self._ngon_center, v)
            return self._commit_regular_polygon(self._ngon_center, pointer)
        if self._tool == TOOL_SLOT and self._slot_c1 is not None:
            if self._slot_c2 is None:
                end = (self._slot_c1[0] + v, self._slot_c1[1])
                return None if not self._lock_slot_c2(self._slot_c1, end) else None
            stroke = SketchStroke('slot', self._slot_c1, self._slot_c2, v)
            self._reset_slot()
            self._draft = None
            return stroke
        if self._tool == TOOL_CENTER_SLOT and self._cslot_center is not None:
            if self._cslot_end is None:
                self._cslot_end = (self._cslot_center[0] + v, self._cslot_center[1])
                self._draft = self._center_slot_draft(self._cslot_end)
                return None
            c1, c2 = center_slot_centres(self._cslot_center, self._cslot_end)
            if not slot_is_writable(c1, c2, v):
                return None
            self._reset_center_slot()
            self._draft = None
            return SketchStroke('slot', c1, c2, v)
        if self._tool in LINE_CHAIN_TOOLS and self._line_start is not None:
            end = self._point_at_length(self._line_start, v)
            return self._commit_line_chain(self._line_start, end)
        if self._tool in TRANSFORM_TOOLS and self._xform_base is not None:
            return self._commit_transform_typed(v)
        if self._tool == TOOL_JOG_LINE:
            return self._apply_jog_number(v)
        return None

    def _point_at_length(self, centre: Uv, length: float) -> Uv:
        pointer = self._draft.end if self._draft is not None else (
            centre[0] + length, centre[1])
        dx, dy = pointer[0] - centre[0], pointer[1] - centre[1]
        span = math.hypot(dx, dy)
        if span < MIN_LENGTH_M:
            return (centre[0] + length, centre[1])
        return (centre[0] + dx * length / span, centre[1] + dy * length / span)

    def _press_transform(self, uv: Uv,
                         px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        if self._tool == TOOL_STRETCH:
            if self._xform_box is None and self._xform_box_start is None:
                self._xform_box_start = uv
            elif self._xform_box is not None and self._xform_base is None:
                self._xform_base = uv
            return self._refresh_transform(uv)
        if self._xform_base is None:
            self._xform_base = uv
            if self._tool in (TOOL_ROTATE, TOOL_SCALE):
                from kenforma.ui.sketch_transform_tool import nearest_center_name
                pool = tuple(self.selection or ()) or tuple(self.entities or ())
                self._xform_center_name = nearest_center_name(pool, uv)
        return self._refresh_transform(uv)

    def _move_transform(self, uv: Uv,
                        px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if (self._xform_base is None and self._xform_box_start is None
                and self._xform_box is None):
            return None
        self._mark_drag(px)
        return self._refresh_transform(uv)

    def _release_transform(self, uv: Optional[Uv],
                           px: Optional[Tuple[float, float]]
                           ) -> Optional[SketchStroke]:
        dest = uv if uv is not None else self._xform_dest
        if dest is None:
            self._reset_press()
            return None
        if self._tool == TOOL_STRETCH:
            return self._release_stretch(dest)
        if self._tool in (TOOL_ROTATE, TOOL_SCALE):
            return self._release_rotate_scale(dest)
        if self._xform_base is None:
            self._reset_press()
            return None
        if self._same_click(self._xform_base, dest):
            self._reset_press()
            return None
        return self._finish_transform_stroke(dest)

    def _release_stretch(self, dest: Uv) -> Optional[SketchStroke]:
        if self._xform_box is None:
            start = self._xform_box_start
            if start is None:
                self._reset_press()
                return None
            if self._same_click(start, dest):
                self._reset_press()
                return None
            self._xform_box = (start, dest)
            self._reset_press()
            return self._refresh_transform(dest)
        if self._xform_base is None:
            self._xform_base = dest
            self._reset_press()
            return self._refresh_transform(dest)
        if self._same_click(self._xform_base, dest):
            self._reset_press()
            return None
        return self._finish_transform_stroke(dest)

    def _release_rotate_scale(self, dest: Uv) -> Optional[SketchStroke]:
        if self._xform_base is None:
            self._reset_press()
            return None
        if self._xform_ref is None:
            if self._same_click(self._xform_base, dest):
                self._reset_press()
                return None
            self._xform_ref = dest
            self._reset_press()
            return self._refresh_transform(dest)
        if self._same_click(self._xform_base, dest):
            self._reset_press()
            return None
        return self._finish_transform_stroke(dest)

    def _same_click(self, origin: Uv, dest: Uv) -> bool:
        if not self._dragging and dest == origin:
            return True
        return math.hypot(dest[0] - origin[0], dest[1] - origin[1]) < MIN_LENGTH_M

    def _refresh_transform(self, dest: Uv) -> Optional[SketchDraft]:
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_transform_tool import preview_polylines

        self._xform_dest = dest
        preview: tuple = ()
        ready = False
        if self._tool in (TOOL_MOVE, TOOL_COPY) and self._xform_base is not None:
            ready = True
            preview = preview_polylines(
                self.selection or self.entities, self._tool,
                self._xform_base, dest)
        elif (self._tool in (TOOL_ROTATE, TOOL_SCALE)
                and self._xform_base is not None
                and self._xform_ref is not None):
            ready = True
            preview = preview_polylines(
                self.selection or self.entities, self._tool,
                self._xform_base, dest, center_name=self._xform_center_name,
                reference=self._xform_ref)
        elif (self._tool == TOOL_STRETCH and self._xform_box is not None
                and self._xform_base is not None):
            ready = True
            preview = preview_polylines(
                self.selection or self.entities, self._tool,
                self._xform_base, dest, box=self._xform_box)
        if ready and isinstance(preview, Refusal):
            self.transform_preview = ()
            self._draw_refusal = preview
        else:
            self.transform_preview = preview if ready else ()
            self._draw_refusal = None
        start = self._xform_base or self._xform_box_start or dest
        self._draft = SketchDraft(
            self._tool, start, dest, mid=self._xform_ref,
            points=self._xform_box or ())
        return self._draft

    def _commit_transform_typed(self, value: float) -> Optional[SketchStroke]:
        if self._tool == TOOL_STRETCH and (
                self._xform_box is None or self._xform_base is None):
            return None
        dest = self._xform_dest
        if dest is None and self._xform_base is not None:
            dest = (self._xform_base[0] + value, self._xform_base[1])
        if self._xform_base is None or dest is None:
            return None
        if self._tool in (TOOL_MOVE, TOOL_COPY, TOOL_STRETCH):
            pointer = self._draft.end if self._draft is not None else None
            base = self._xform_base
            if pointer is None or math.hypot(
                    pointer[0] - base[0], pointer[1] - base[1]) < MIN_LENGTH_M:
                from kenforma.ui.picking import Refusal
                from kenforma.ui.sketch_transform_tool import (
                    MSG_TYPED_NO_DIRECTION,
                )
                self._draw_refusal = Refusal(MSG_TYPED_NO_DIRECTION)
                return None
            dest = self._point_at_length(base, value)
        return self._finish_transform_stroke(dest, typed=value)

    def _finish_transform_stroke(
            self, dest: Uv, *, typed: Optional[float] = None
            ) -> Optional[SketchStroke]:
        if self._xform_base is None:
            return None
        extra = {}
        if self._tool == TOOL_STRETCH and self._xform_box is not None:
            extra['points'] = self._xform_box
        if self._tool in (TOOL_ROTATE, TOOL_SCALE) and self._xform_ref is not None:
            extra['mid'] = self._xform_ref
        if typed is not None:
            extra['snap_kinds'] = ('typed',)
            if self._tool == TOOL_SCALE:
                extra['radius'] = typed
            if self._tool == TOOL_ROTATE:
                extra['start_angle'] = typed
        stroke = SketchStroke(
            self._tool, self._xform_base, dest,
            snap_names=(self._xform_center_name,) if self._xform_center_name
            else (),
            **extra)
        self._clear_transform()
        return stroke

    def _clear_transform(self) -> None:
        self._xform_base = None
        self._xform_dest = None
        self._xform_ref = None
        self._xform_box_start = None
        self._xform_box = None
        self._xform_center_name = ''
        self.transform_preview = ()
        self._draft = None
        self._draw_refusal = None
        self._reset_press()

    def _refresh_shape_draft(self) -> Optional[SketchDraft]:
        if self._tool == TOOL_REGULAR_POLYGON and self._draft is not None:
            pointer = self._draft.end
            self._draft = self._regular_polygon_draft(pointer)
        return self._draft

    # ── Polygon: click vertices, click the first again to close ───────────────

    def _polygon_draft(self, pointer: Uv) -> Optional[SketchDraft]:
        if self._poly_points:
            first = self._poly_points[0]
            return SketchDraft(
                'polygon', first, pointer, points=tuple(self._poly_points))
        if self._press_uv is None:
            return None
        return SketchDraft('polygon', self._press_uv, pointer, points=())

    def _near_first_vertex(
            self, uv: Uv, px: Optional[Tuple[float, float]]) -> bool:
        if not self._poly_points:
            return False
        if px is not None and self._poly_first_px is not None:
            dx = px[0] - self._poly_first_px[0]
            dy = px[1] - self._poly_first_px[1]
            return dx * dx + dy * dy <= CLICK_PX_SQ
        first = self._poly_points[0]
        return math.hypot(uv[0] - first[0], uv[1] - first[1]) < MIN_LENGTH_M

    def _press_polygon(self, uv: Uv,
                       px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = self._polygon_draft(uv)
        return self._draft

    def _move_polygon(self, uv: Uv,
                      px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        self._mark_drag(px)
        self._draft = self._polygon_draft(uv)
        return self._draft

    def _release_polygon(self, uv: Optional[Uv],
                         px: Optional[Tuple[float, float]]
                         ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        self._reset_press()
        if point is None:
            if self._poly_points:
                self._draft = self._polygon_draft(self._poly_points[-1])
            return None
        if self._near_first_vertex(point, px):
            if len(self._poly_points) >= 3:
                pts = tuple(self._poly_points)
                if polygon_is_writable(pts):
                    stroke = SketchStroke(
                        'polygon', pts[0], pts[-1], points=pts)
                    self._reset_polygon()
                    self._draft = None
                    return stroke
            self._draft = self._polygon_draft(point)
            return None
        if self._poly_points:
            last = self._poly_points[-1]
            if math.hypot(point[0] - last[0],
                          point[1] - last[1]) < MIN_LENGTH_M:
                self._draft = self._polygon_draft(point)
                return None
        else:
            self._poly_first_px = px
        self._poly_points.append(point)
        self._draft = self._polygon_draft(point)
        return None

    # ── Slot: centre-to-centre, then width ────────────────────────────────────

    def _slot_draft(self, pointer: Uv) -> SketchDraft:
        c1 = self._slot_c1
        if c1 is None:
            c1 = self._press_uv or pointer
        if self._slot_c2 is None:
            return SketchDraft('slot', c1, pointer)
        return SketchDraft('slot', c1, pointer, mid=self._slot_c2)

    def _lock_slot_c2(self, c1: Uv, point: Uv) -> bool:
        length = math.hypot(point[0] - c1[0], point[1] - c1[1])
        if length < MIN_LENGTH_M:
            return False
        self._slot_c1 = c1
        self._slot_c2 = point
        self._draft = self._slot_draft(point)
        return True

    def _press_slot(self, uv: Uv,
                    px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._slot_c1 is not None and self._slot_c2 is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = self._slot_draft(uv)
            return self._draft
        if self._slot_c1 is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = SketchDraft('slot', self._slot_c1, uv)
            return self._draft
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def _move_slot(self, uv: Uv,
                   px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._slot_c1 is not None and self._slot_c2 is not None:
            self._draft = self._slot_draft(uv)
            return self._draft
        if self._slot_c1 is not None:
            self._draft = SketchDraft('slot', self._slot_c1, uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = SketchDraft('slot', self._press_uv, uv)
        return self._draft

    def _release_slot(self, uv: Optional[Uv],
                      px: Optional[Tuple[float, float]]
                      ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        dragging = self._was_drag(px)

        if self._slot_c1 is not None and self._slot_c2 is not None:
            self._reset_press()
            if point is None:
                return None
            radius = slot_radius(self._slot_c1, self._slot_c2, point)
            if radius < MIN_LENGTH_M:
                self._draft = self._slot_draft(point)
                return None
            stroke = SketchStroke(
                'slot', self._slot_c1, self._slot_c2, radius)
            self._reset_slot()
            self._draft = None
            return stroke

        if self._slot_c1 is not None:
            self._reset_press()
            if point is None:
                return None
            if not self._lock_slot_c2(self._slot_c1, point):
                self._draft = SketchDraft('slot', self._slot_c1, point)
                return None
            return None

        start = self._press_uv
        self._reset_press()
        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            if self._lock_slot_c2(start, end):
                return None
            self._draft = None
            return None
        self._slot_c1 = start
        self._draft = SketchDraft('slot', start, start)
        return None

    # ── Centre-point slot: centre, one end, then width ────────────────────────

    def _center_slot_draft(self, pointer: Uv) -> SketchDraft:
        centre = self._cslot_center or self._press_uv or pointer
        if self._cslot_end is None:
            return SketchDraft('slot', centre, pointer)
        c1, c2 = center_slot_centres(centre, self._cslot_end)
        return SketchDraft('slot', c1, pointer, mid=c2)

    def _press_center_slot(self, uv: Uv,
                           px: Optional[Tuple[float, float]]
                           ) -> Optional[SketchDraft]:
        if self._cslot_center is not None and self._cslot_end is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = self._center_slot_draft(uv)
            return self._draft
        if self._cslot_center is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = SketchDraft('slot', self._cslot_center, uv)
            return self._draft
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def _move_center_slot(self, uv: Uv,
                          px: Optional[Tuple[float, float]]
                          ) -> Optional[SketchDraft]:
        if self._cslot_center is not None:
            self._draft = self._center_slot_draft(uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = SketchDraft('slot', self._press_uv, uv)
        return self._draft

    def _lock_center_slot_end(self, centre: Uv, end: Uv) -> bool:
        if math.hypot(end[0] - centre[0], end[1] - centre[1]) < MIN_LENGTH_M:
            return False
        self._cslot_center = centre
        self._cslot_end = end
        self._draft = self._center_slot_draft(end)
        return True

    def _release_center_slot(self, uv: Optional[Uv],
                             px: Optional[Tuple[float, float]]
                             ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        dragging = self._was_drag(px)
        if self._cslot_center is not None and self._cslot_end is not None:
            self._reset_press()
            if point is None:
                return None
            c1, c2 = center_slot_centres(self._cslot_center, self._cslot_end)
            radius = slot_radius(c1, c2, point)
            if not slot_is_writable(c1, c2, radius):
                self._draft = self._center_slot_draft(point)
                return None
            self._reset_center_slot()
            self._draft = None
            return SketchStroke('slot', c1, c2, radius)
        if self._cslot_center is not None:
            self._reset_press()
            if point is None:
                return None
            if not self._lock_center_slot_end(self._cslot_center, point):
                self._draft = SketchDraft('slot', self._cslot_center, point)
            return None
        start = self._press_uv
        self._reset_press()
        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            if self._lock_center_slot_end(start, end):
                return None
            self._draft = None
            return None
        self._cslot_center = start
        self._draft = SketchDraft('slot', start, start)
        return None

    # ── Spline: click interpolation points ────────────────────────────────────

    def _spline_draft(self, pointer: Uv) -> Optional[SketchDraft]:
        if self._spline_points:
            first = self._spline_points[0]
            return SketchDraft(
                'spline', first, pointer, points=tuple(self._spline_points))
        if self._press_uv is None:
            return None
        return SketchDraft('spline', self._press_uv, pointer, points=())

    def _near_spline_vertex(
            self, uv: Uv, px: Optional[Tuple[float, float]],
            which: str) -> bool:
        pts = self._spline_points
        if not pts:
            return False
        if which == 'first':
            target = pts[0]
            target_px = self._spline_first_px
        else:
            target = pts[-1]
            target_px = self._spline_last_px
        if px is not None and target_px is not None:
            dx = px[0] - target_px[0]
            dy = px[1] - target_px[1]
            return dx * dx + dy * dy <= CLICK_PX_SQ
        return math.hypot(uv[0] - target[0], uv[1] - target[1]) < MIN_LENGTH_M

    def _commit_spline(self, closed: bool) -> Optional[SketchStroke]:
        pts = tuple(self._spline_points)
        if not spline_is_writable(pts, closed):
            return None
        stroke = SketchStroke(
            'spline', pts[0], pts[-1], points=pts, closed=closed)
        self._reset_spline()
        self._draft = None
        return stroke

    def _press_spline(self, uv: Uv,
                      px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = self._spline_draft(uv)
        return self._draft

    def _move_spline(self, uv: Uv,
                     px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        self._mark_drag(px)
        self._draft = self._spline_draft(uv)
        return self._draft

    def _release_spline(self, uv: Optional[Uv],
                        px: Optional[Tuple[float, float]]
                        ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        self._reset_press()
        if point is None:
            if self._spline_points:
                self._draft = self._spline_draft(self._spline_points[-1])
            return None
        if self._near_spline_vertex(point, px, 'first'):
            stroke = self._commit_spline(closed=True)
            if stroke is not None:
                return stroke
            self._draft = self._spline_draft(point)
            return None
        if self._near_spline_vertex(point, px, 'last'):
            stroke = self._commit_spline(closed=False)
            if stroke is not None:
                return stroke
            self._draft = self._spline_draft(point)
            return None
        if self._spline_points:
            last = self._spline_points[-1]
            if math.hypot(point[0] - last[0],
                          point[1] - last[1]) < MIN_LENGTH_M:
                self._draft = self._spline_draft(point)
                return None
            self._spline_last_px = px
        else:
            self._spline_first_px = px
            self._spline_last_px = px
        self._spline_points.append(point)
        self._draft = self._spline_draft(point)
        return None

    # ── Ellipse: centre-major-minor ───────────────────────────────────────────

    def _ellipse_draft(self, pointer: Uv) -> SketchDraft:
        centre = self._ellipse_center
        if centre is None:
            centre = self._press_uv or pointer
        if self._ellipse_major is None:
            return SketchDraft('ellipse', centre, pointer)
        return SketchDraft(
            'ellipse', centre, pointer, mid=self._ellipse_major,
            start_angle=self._ellipse_angle)

    def _lock_ellipse_major(self, centre: Uv, point: Uv) -> bool:
        radius = math.hypot(point[0] - centre[0], point[1] - centre[1])
        if radius < MIN_LENGTH_M:
            return False
        self._ellipse_center = centre
        self._ellipse_major = point
        self._ellipse_angle = uv_angle(centre, point)
        self._draft = self._ellipse_draft(point)
        return True

    def _press_ellipse(self, uv: Uv,
                       px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._ellipse_center is not None and self._ellipse_major is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = self._ellipse_draft(uv)
            return self._draft
        if self._ellipse_center is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = SketchDraft('ellipse', self._ellipse_center, uv)
            return self._draft
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def _move_ellipse(self, uv: Uv,
                      px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._ellipse_center is not None and self._ellipse_major is not None:
            self._draft = self._ellipse_draft(uv)
            return self._draft
        if self._ellipse_center is not None:
            self._draft = SketchDraft('ellipse', self._ellipse_center, uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = SketchDraft('ellipse', self._press_uv, uv)
        return self._draft

    def _release_ellipse(self, uv: Optional[Uv],
                         px: Optional[Tuple[float, float]]
                         ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        dragging = self._was_drag(px)

        if self._ellipse_center is not None and self._ellipse_major is not None:
            self._reset_press()
            if point is None:
                return None
            major, minor, angle = ellipse_axes(
                self._ellipse_center, self._ellipse_major, point)
            if not ellipse_is_writable(major, minor):
                self._draft = self._ellipse_draft(point)
                return None
            stroke = SketchStroke(
                'ellipse', self._ellipse_center, self._ellipse_major,
                major, angle, semi_minor=minor)
            self._reset_ellipse()
            self._draft = None
            return stroke

        if self._ellipse_center is not None:
            self._reset_press()
            if point is None:
                return None
            if not self._lock_ellipse_major(self._ellipse_center, point):
                self._draft = SketchDraft('ellipse', self._ellipse_center, point)
                return None
            return None

        start = self._press_uv
        self._reset_press()
        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            if self._lock_ellipse_major(start, end):
                return None
            self._draft = None
            return None
        # A click: the centre. Major-axis end waits on the next click-drag.
        self._ellipse_center = start
        self._draft = SketchDraft('ellipse', start, start)
        return None

    # ── Arc: centre-radius-sweep ──────────────────────────────────────────────

    def _arc_draft(self, pointer: Uv) -> SketchDraft:
        centre = self._arc_center
        if centre is None:
            centre = self._press_uv or pointer
        if self._arc_start is None:
            return SketchDraft('arc', centre, pointer)
        return SketchDraft(
            'arc', centre, pointer, mid=self._arc_start,
            start_angle=self._arc_start_angle,
            sweep_angle=self._arc_sweep)

    def _lock_arc_start(self, centre: Uv, point: Uv) -> bool:
        radius = math.hypot(point[0] - centre[0], point[1] - centre[1])
        if radius < MIN_LENGTH_M:
            return False
        self._arc_center = centre
        self._arc_start = point
        self._arc_start_angle = uv_angle(centre, point)
        self._arc_sweep = 0.0
        self._draft = self._arc_draft(point)
        return True

    def _tangent_arc_draft(self, pointer: Uv) -> Optional[SketchDraft]:
        if self._tan_start is None or self._tan_tangent is None:
            return None
        end, end_snap = self._tangent_arc_end_snap(pointer)
        locus = tangent_arc_from_mouse(self._tan_start, self._tan_tangent, end)
        if locus is None:
            # Empty chord (still at the start) is not a collinear refuse.
            # A real collinear snap shows the rubber band plus the
            # refusal before release (#3590).
            chord = math.hypot(*_vsub(_uv(end), self._tan_start))
            if chord >= MIN_LENGTH_M:
                self._tangent_arc_collinear_refusal(end_snap)
            return SketchDraft('arc', self._tan_start, end)
        centre, _radius, start, sweep = locus
        return SketchDraft(
            'arc', centre, end, mid=self._tan_start,
            start_angle=start, sweep_angle=sweep)

    def _lock_tangent_arc(self, uv: Uv) -> bool:
        from kenforma.ui.picking import Refusal

        anchor = tangent_arc_anchor_at(
            uv, self.entities, px_per_m=self.px_per_m)
        if anchor is None:
            self._draw_refusal = Refusal(
                TANGENT_ARC_NOT_ENDPOINT,
                error_code='tangent_arc_not_endpoint')
            return False
        self._draw_refusal = None
        self._tan_start = anchor.uv
        self._tan_tangent = anchor.tangent
        self._tan_anchor = anchor
        self._tan_normal = False
        self._tan_zoned = False
        tied = _tangent_arc_tied_anchors(
            uv, self.entities, px_per_m=self.px_per_m)
        # A corner keeps both ends; the pointer picks one (#3591).
        self._tan_tied = tied if len(tied) > 1 else ()
        self._draft = SketchDraft('arc', anchor.uv, anchor.uv)
        return True

    def _pick_tied_anchor(self, pointer: Uv) -> None:
        """At a corner, leave along the end the pointer heads toward.

        The first pick takes the tangent with the largest dot with
        (pointer - start); an exact tie keeps the later end, as before.
        After that the picked end stays until another end's tangent is
        closer to the heading by TANGENT_ARC_SWITCH_RAD, so the arc
        does not flip while the pointer wobbles on the bisector. At small
        radii the switch also needs _TANGENT_ARC_SWITCH_PX of travel past
        the bisector on screen (#4640 FU).
        """
        if not self._tan_tied or self._tan_normal or self._tan_start is None:
            return
        offset = _vsub(_uv(pointer), self._tan_start)
        heading = _vunit(offset)
        if heading is None:
            return
        best = None
        best_dot = -math.inf
        for anchor in self._tan_tied:
            unit = _vunit(anchor.tangent)
            if unit is None:
                continue
            dot = _vdot(unit, heading)
            if dot >= best_dot - 1e-12:
                best, best_dot = anchor, max(dot, best_dot)
        if best is None:
            return
        current = self._tan_anchor if self._tan_picked else None
        if current is not None and current is not best:
            unit = _vunit(current.tangent)
            if unit is not None:
                held = math.acos(max(-1.0, min(1.0, _vdot(unit, heading))))
                won = math.acos(max(-1.0, min(1.0, best_dot)))
                reach_px = (math.hypot(*offset) * float(self.px_per_m)
                            if self.px_per_m else None)
                if held - won < _tangent_arc_switch_rad(reach_px):
                    return
        self._tan_anchor = best
        self._tan_tangent = best.tangent
        self._tan_picked = True

    def _pick_tied_anchor_from_end(self, pointer: Uv):
        """Snap the end, then pick the corner from that heading.

        Preview and release share this so a snap across the bisector
        cannot commit a different anchor than the draft showed (#3591).
        The snapped heading goes through ``_pick_tied_anchor``, so the
        TANGENT_ARC_SWITCH_RAD latch applies to a snap the same as to a
        free pointer: a heading inside the margin does not flip the
        shown end (#4627 FU).
        """
        end, end_snap = self._tangent_arc_end_snap(pointer)
        self._pick_tied_anchor(end)
        return end, end_snap

    def _tangent_arc_collinear_refusal(self, end_snap) -> None:
        from kenforma.ui.picking import Refusal

        if self._tan_normal:
            self._draw_refusal = Refusal(
                CHAIN_ARC_ON_NORMAL, error_code='chain_arc_on_normal')
            return
        name = ''
        if end_snap is not None:
            name = str(getattr(end_snap, 'point_name', '') or '')
        if name:
            self._draw_refusal = Refusal(
                TANGENT_ARC_ON_POINT_TANGENT.format(name=name),
                error_code='tangent_arc_on_tangent')
            return
        self._draw_refusal = Refusal(
            TANGENT_ARC_ON_TANGENT, error_code='tangent_arc_on_tangent')

    def _stroke_tangent_arc(self, locus, end: Uv) -> SketchStroke:
        centre, radius, start, sweep = locus
        anchor = self._tan_anchor
        normal = self._tan_normal
        self._reset_tangent_arc()
        self._draft = None
        self._draw_refusal = None
        return SketchStroke(
            TOOL_TANGENT_ARC, centre, end, radius, start, sweep,
            source_name=getattr(anchor, 'source_name', '') or '',
            point_name=getattr(anchor, 'point_name', '') or '',
            source_kind=getattr(anchor, 'source_kind', '') or '',
            source_lineno=int(getattr(anchor, 'source_lineno', 0) or 0),
            source_role=getattr(anchor, 'source_role', '') or '',
            transition=CHAIN_ARC_NORMAL if normal else '',
        )

    def _commit_tangent_arc(self, end: Uv) -> Optional[SketchStroke]:
        if self._tan_start is None or self._tan_tangent is None:
            return None
        end, end_snap = self._tangent_arc_end_snap(end)
        locus = tangent_arc_from_mouse(self._tan_start, self._tan_tangent, end)
        if locus is None:
            self._tangent_arc_collinear_refusal(end_snap)
            self._draft = SketchDraft('arc', self._tan_start, end)
            return None
        stroke = self._stroke_tangent_arc(locus, end)
        if end_snap is not None:
            # Ending on an existing point closes the profile (#3590).
            stroke = replace(
                stroke, snap_kinds=(end_snap.kind,),
                snap_names=(end_snap.point_name,))
        return stroke

    def _tangent_arc_end_snap(self, end: Uv):
        """Release on a named point: its exact uv and the snap, else as-is.

        Snap off, Ctrl (skip) and the start point itself leave the end
        free, as before.
        """
        from kenforma.ui.sketch_snap import KIND_ENDPOINT, KIND_POINT

        target = self._snap_at(end)
        if (target is None
                or target.kind not in (KIND_ENDPOINT, KIND_POINT)
                or not target.point_name):
            return end, None
        if math.hypot(*_vsub(_uv(target.uv), self._tan_start)) < MIN_LENGTH_M:
            return end, None
        return _uv(target.uv), target

    def _commit_tangent_arc_radius(self, value_m: float
                                   ) -> Optional[SketchStroke]:
        from kenforma.ui.picking import Refusal

        hover = self._draft.end if self._draft is not None else self._tan_start
        if self._tan_start is None or self._tan_tangent is None:
            return None
        if hover is not None and math.hypot(
                *_vsub(_uv(hover), self._tan_start)) < MIN_LENGTH_M:
            self._draw_refusal = Refusal(
                TANGENT_ARC_NEED_SIDE,
                error_code='tangent_arc_need_side')
            return None
        locus = tangent_arc_from_radius(
            self._tan_start, self._tan_tangent, value_m, hover)
        if locus is None:
            self._draw_refusal = Refusal(
                TANGENT_ARC_TYPED_RADIUS,
                error_code='tangent_arc_typed_radius')
            return None
        end = (
            locus[0][0] + locus[1] * math.cos(
                locus[2] + locus[3]),
            locus[0][1] + locus[1] * math.sin(
                locus[2] + locus[3]),
        )
        return self._stroke_tangent_arc(locus, end)

    def _press_tangent_arc(self, uv: Uv,
                           px: Optional[Tuple[float, float]]
                           ) -> Optional[SketchDraft]:
        from kenforma.ui.picking import Refusal

        self._press_uv, self._press_px, self._dragging = uv, px, False
        if self._tan_start is not None:
            self._draw_refusal = None
            self._pick_tied_anchor_from_end(uv)
            self._draft = self._tangent_arc_draft(uv)
            return self._draft
        if tangent_arc_anchor_at(
                uv, self.entities, px_per_m=self.px_per_m) is None:
            self._draw_refusal = Refusal(
                TANGENT_ARC_NOT_ENDPOINT,
                error_code='tangent_arc_not_endpoint')
            self._draft = None
            return None
        self._draw_refusal = None
        self._draft = SketchDraft('arc', uv, uv)
        return self._draft

    def _move_tangent_arc(self, uv: Uv,
                          px: Optional[Tuple[float, float]]
                          ) -> Optional[SketchDraft]:
        self._mark_drag(px)
        if self._tan_start is None:
            return self._draft
        self._draw_refusal = None
        self._pick_tied_anchor_from_end(uv)
        self._draft = self._tangent_arc_draft(uv)
        return self._draft

    def _release_tangent_arc(self, uv: Optional[Uv],
                             px: Optional[Tuple[float, float]]
                             ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        start = self._press_uv
        self._reset_press()
        if self._tan_start is None:
            probe = start if start is not None else point
            if probe is None or not self._lock_tangent_arc(probe):
                self._draft = None
            return None
        if point is None:
            return None
        self._pick_tied_anchor_from_end(point)
        return self._commit_tangent_arc(point)

    def _press_arc(self, uv: Uv,
                   px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._arc_center is not None and self._arc_start is not None:
            self._press_uv = uv
            self._press_px = px
            self._update_arc_sweep(uv)
            self._draft = self._arc_draft(uv)
            return self._draft
        if self._arc_center is not None:
            self._press_uv = uv
            self._press_px = px
            self._draft = SketchDraft('arc', self._arc_center, uv)
            return self._draft
        self._press_uv = uv
        self._press_px = px
        self._dragging = False
        self._draft = None
        return None

    def _move_arc(self, uv: Uv,
                  px: Optional[Tuple[float, float]]) -> Optional[SketchDraft]:
        if self._arc_center is not None and self._arc_start is not None:
            self._update_arc_sweep(uv)
            self._draft = self._arc_draft(uv)
            return self._draft
        if self._arc_center is not None:
            self._draft = SketchDraft('arc', self._arc_center, uv)
            return self._draft
        if self._press_uv is None:
            return None
        self._mark_drag(px)
        if self._dragging:
            self._draft = SketchDraft('arc', self._press_uv, uv)
        return self._draft

    def _update_arc_sweep(self, pointer: Uv) -> None:
        if self._arc_center is None:
            return
        current = uv_angle(self._arc_center, pointer)
        self._arc_sweep = unwrap_sweep(
            self._arc_start_angle, current, self._arc_sweep)

    def _release_arc(self, uv: Optional[Uv],
                     px: Optional[Tuple[float, float]]
                     ) -> Optional[SketchStroke]:
        point = uv if uv is not None else self._press_uv
        dragging = self._was_drag(px)

        if self._arc_center is not None and self._arc_start is not None:
            self._reset_press()
            if point is None:
                return None
            self._update_arc_sweep(point)
            if abs(self._arc_sweep) < MIN_SWEEP_RAD:
                self._draft = self._arc_draft(point)
                return None
            centre = self._arc_center
            start = self._arc_start
            radius = math.hypot(start[0] - centre[0], start[1] - centre[1])
            stroke = SketchStroke(
                'arc', centre, point, radius,
                self._arc_start_angle, self._arc_sweep)
            self._reset_arc()
            self._draft = None
            return stroke

        if self._arc_center is not None:
            self._reset_press()
            if point is None:
                return None
            if not self._lock_arc_start(self._arc_center, point):
                self._draft = SketchDraft('arc', self._arc_center, point)
                return None
            return None

        start = self._press_uv
        self._reset_press()
        if start is None:
            self._draft = None
            return None
        if dragging:
            end = point if point is not None else start
            if self._lock_arc_start(start, end):
                return None
            self._draft = None
            return None
        # A click: the centre. Start waits on the next click-drag.
        self._arc_center = start
        self._draft = SketchDraft('arc', start, start)
        return None
