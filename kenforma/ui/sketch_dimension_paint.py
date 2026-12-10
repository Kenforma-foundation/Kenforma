"""
kenforma.ui.sketch_dimension_paint
===================================
What Smart Dimension puts on the viewport while the tool is running.

The session already knows the hover, the pending dimension, and the
in-memory geometry. This module paints those three things: the hovered
entity, the peach placement preview, and the 12 px cursor badge. The
value box is not drawn here; the window anchors that widget.
"""

from __future__ import annotations

import math

try:
    from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
    from PyQt6.QtGui import (
        QBrush, QColor, QFont, QPainterPath, QPen, QPolygonF, QStaticText,
    )
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")

from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint,
)
from kenforma.ui.sketch_dimension import (
    ARROW_ASPECT, ARROW_LENGTH_PX, HOVER_RGBA, LOCK_BADGE, MM_PER_METRE,
    SELECTED_RGBA, TEXT_CAP_PX, _ARC_LENGTH_PREFIX, committed_ink_rgba,
    dimension_caption, dimension_halo_rgba, preview_ink_rgba,
)

#: Overlay ``selected`` peach, and the same peach at 60% alpha.
#: Built at call time so a View → Theme switch recolours the preview.
def preview_peach():
    from kenforma.ui.sketch_dimension import SELECTED_RGBA as live
    return QColor(*live)


def preview_peach_hover():
    from kenforma.ui.sketch_dimension import SELECTED_RGBA as live
    return QColor(live[0], live[1], live[2], 138)


PEACH = preview_peach()
PEACH_HOVER = preview_peach_hover()
BADGE_PX = 12
#: Painted padlock sits at pointer +30/+8: the kind glyph is +14/+8,
#: and the lock is a second 12 px badge 16 px to its right.
LOCK_BADGE_DX_PX = 30
LOCK_BADGE_DY_PX = 8


def refresh_preview_colours() -> None:
    """Rebind the module aliases after ``set_current_theme``."""
    global PEACH, PEACH_HOVER
    PEACH = preview_peach()
    PEACH_HOVER = preview_peach_hover()

#: Lead S2. The DOF chip (#2696) is the top-left plate. Its hit target
#: is 24 px tall (WCAG 2.2 SC 2.5.8), which is the text drawn at
#: ``(12, 16)`` plus the plate's padding. The width covers
#: "12 DOF left · 12 unknown" at 8 pt (and "Fully constrained").
#: The value box never anchors inside it.
DOF_CHIP_HIT_HEIGHT_PX = 24
DOF_CHIP_HIT_WIDTH_PX = 220


def dof_chip_hit_rect():
    """``(x, y, width, height)`` of the DOF chip's 24 px hit plate."""
    return (0, 0, DOF_CHIP_HIT_WIDTH_PX, DOF_CHIP_HIT_HEIGHT_PX)


def _misses_chip(left, top, width, height) -> bool:
    chip_x, chip_y, chip_w, chip_h = dof_chip_hit_rect()
    return (
        left >= chip_x + chip_w
        or top >= chip_y + chip_h
        or left + width <= chip_x
        or top + height <= chip_y
    )


def place_value_box(anchor, *, prefix_width, field_width, field_height,
                    view_width, view_height):
    """Left edge of the field on ``anchor``, clamped inside the viewport.

    Returns ``(prefix_x, top, field_x)``. A prefix sits to the left of
    the field. The cluster stays inside the viewport, including when
    the placement point is on the far edge.

    The anchor is the placement click (or the double-clicked dimension
    text). If that rectangle would cover the DOF chip's 24 px hit
    plate, the cluster moves below the plate, or to its right when
    the viewport is too short to clear it downward.
    """
    x = int(anchor[0])
    y = int(anchor[1])
    prefix_width = max(0, int(prefix_width))
    field_width = max(1, int(field_width))
    field_height = max(1, int(field_height))
    view_width = max(1, int(view_width))
    view_height = max(1, int(view_height))
    cluster = prefix_width + field_width
    left = min(max(0, x - prefix_width), max(0, view_width - cluster))
    top = min(max(0, y), max(0, view_height - field_height))
    if _misses_chip(left, top, cluster, field_height):
        return left, top, left + prefix_width
    _chip_x, _chip_y, _chip_w, chip_h = dof_chip_hit_rect()
    below = chip_h
    if below + field_height <= view_height:
        top = below
        return left, top, left + prefix_width
    beside = min(DOF_CHIP_HIT_WIDTH_PX, max(0, view_width - cluster))
    if _misses_chip(beside, top, cluster, field_height):
        return beside, top, beside + prefix_width
    top = min(below, max(0, view_height - field_height))
    return beside, top, beside + prefix_width


def paint_dimension_preview(painter, preview, project, pointer_px=None) -> None:
    """Peach preview, hover highlight, and the cursor badge.

    ``project(u, v)`` returns screen ``(x, y)`` or None. ``pointer_px``
    is the pointer in the same screen space, lower-right of which the
    badge sits.
    """
    if preview is None or project is None:
        return
    geometry = getattr(preview, 'geometry', None) or {}
    hover = getattr(preview, 'hover', None)
    picks = tuple(getattr(preview, 'picks', ()) or ())
    painter.save()
    try:
        ink = QColor(*preview_ink_rgba(preview))
        for entity in picks:
            _stroke_entity(painter, entity, geometry, project, preview_peach(), 2.5)
        if hover is not None and not _same_entity(hover, picks):
            _stroke_entity(
                painter, hover, geometry, project, preview_peach_hover(), 2.5)
        _paint_pending(painter, preview, geometry, project, ink)
        badge = str(getattr(preview, 'badge', '') or '')
        point = pointer_px if pointer_px is not None else getattr(
            preview, 'pointer_px', None)
        if badge and point is not None:
            _paint_badge(painter, badge, point)
        if getattr(preview, 'locked', False) and point is not None:
            _paint_lock_badge(painter, point)
    finally:
        painter.restore()


def _same_entity(entity, picks) -> bool:
    key = getattr(entity, 'key', None)
    if not key:
        return False
    return any(getattr(item, 'key', None) == key for item in picks)


def _named_uv(name, fallback, geometry):
    points = (geometry or {}).get('points') or {}
    if name and name in points:
        xy = points[name]
        return (float(xy[0]), float(xy[1]))
    if fallback is None:
        return None
    return (float(fallback[0]), float(fallback[1]))


def _entity_uv(entity, geometry):
    if isinstance(entity, OverlayPoint):
        return _named_uv(entity.name, entity.uv, geometry)
    if isinstance(entity, OverlayCircle):
        return _named_uv(entity.center_name, entity.center_uv, geometry)
    if isinstance(entity, OverlayLine):
        return _named_uv(entity.start_name, entity.start_uv, geometry)
    return None


def _seg(painter, a, b) -> None:
    painter.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))


def _screen(project, uv):
    if uv is None:
        return None
    try:
        got = project(float(uv[0]), float(uv[1]))
    except (TypeError, ValueError):
        return None
    if got is None:
        return None
    return (float(got[0]), float(got[1]))


def _stroke_entity(painter, entity, geometry, project, color, width) -> None:
    pen = QPen(color, width, Qt.PenStyle.SolidLine)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if isinstance(entity, OverlayLine):
        a = _screen(project, _named_uv(
            entity.start_name, entity.start_uv, geometry))
        b = _screen(project, _named_uv(
            entity.end_name, entity.end_uv, geometry))
        if a and b:
            _seg(painter, a, b)
        return
    if isinstance(entity, OverlayPoint):
        point = _screen(project, _named_uv(entity.name, entity.uv, geometry))
        if point is None:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRect(int(point[0]) - 4, int(point[1]) - 4, 8, 8)
        return
    if isinstance(entity, OverlayCircle):
        _stroke_circle(painter, entity, geometry, project)


def _stroke_circle(painter, circle, geometry, project) -> None:
    centre = _named_uv(circle.center_name, circle.center_uv, geometry)
    radii = (geometry or {}).get('radii') or {}
    radius = radii.get(circle.name, circle.radius)
    if centre is None or radius is None:
        return
    try:
        radius = float(radius)
    except (TypeError, ValueError):
        return
    if radius <= 0.0:
        return
    points = []
    steps = 32
    for step in range(steps + 1):
        angle = 2.0 * math.pi * step / steps
        uv = (centre[0] + radius * math.cos(angle),
              centre[1] + radius * math.sin(angle))
        screen = _screen(project, uv)
        if screen is not None:
            points.append(screen)
    for index in range(len(points) - 1):
        _seg(painter, points[index], points[index + 1])


def _paint_pending(painter, preview, geometry, project, color=None) -> None:
    intent = getattr(preview, 'intent', None)
    if intent is None or getattr(intent, 'incomplete', False):
        return
    if getattr(intent, 'refusal', ''):
        return
    kind = getattr(intent, 'kind', '')
    anchor = getattr(preview, 'anchor_uv', None)
    ink = color if color is not None else preview_peach()
    if kind == 'radius':
        _paint_radius(painter, intent, geometry, project, anchor, preview, ink)
        return
    if kind == 'arc_length':
        _paint_arc_length(painter, intent, geometry, project, preview, ink)
        return
    if kind == 'angle' or getattr(intent, 'angle', False):
        _paint_angle(painter, intent, geometry, project, anchor, preview, ink)
        return
    if kind in ('length', 'distance'):
        _paint_linear(painter, intent, geometry, project, anchor, preview, ink)


def _segment(intent, geometry):
    picks = tuple(getattr(intent, 'picks', ()) or ())
    if getattr(intent, 'kind', '') == 'length' and picks:
        line = picks[0]
        if not isinstance(line, OverlayLine):
            return None, None
        return (
            _named_uv(line.start_name, line.start_uv, geometry),
            _named_uv(line.end_name, line.end_uv, geometry),
        )
    if len(picks) >= 2:
        return _entity_uv(picks[0], geometry), _entity_uv(picks[1], geometry)
    return None, None


def _paint_linear(painter, intent, geometry, project, anchor, preview, color=None) -> None:
    start, end = _segment(intent, geometry)
    a = _screen(project, start)
    b = _screen(project, end)
    if a is None or b is None:
        return
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = math.hypot(dx, dy)
    if span < 1.0:
        return
    px, py = -dy / span, dx / span
    cursor = _screen(project, anchor)
    if cursor is None:
        offset = 28.0
    else:
        offset = (cursor[0] - a[0]) * px + (cursor[1] - a[1]) * py
        if abs(offset) < 16.0:
            offset = 28.0 if offset >= 0.0 else -28.0
    da = (a[0] + px * offset, a[1] + py * offset)
    db = (b[0] + px * offset, b[1] + py * offset)
    ink = color if color is not None else preview_peach()
    pen = QPen(ink, 1.5, Qt.PenStyle.SolidLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _seg(painter, da, db)
    _arrow(painter, da, db, ink)
    _arrow(painter, db, da, ink)
    witness = QPen(ink, 1.0, Qt.PenStyle.DotLine)
    painter.setPen(witness)
    _extension(painter, a, da)
    _extension(painter, b, db)
    mid = ((da[0] + db[0]) / 2.0, (da[1] + db[1]) / 2.0)
    _label(painter, mid, getattr(preview, 'label', ''), ink)


def _extension(painter, origin, dim) -> None:
    dx, dy = dim[0] - origin[0], dim[1] - origin[1]
    span = math.hypot(dx, dy)
    if span < 1.0:
        return
    ux, uy = dx / span, dy / span
    start = (origin[0] + ux * 2.0, origin[1] + uy * 2.0)
    end = (dim[0] + ux * 3.0, dim[1] + uy * 3.0)
    _seg(painter, start, end)


def _arrow(painter, tip, tail, color=None, *, halo=False) -> None:
    dx, dy = tip[0] - tail[0], tip[1] - tail[1]
    span = math.hypot(dx, dy)
    if span < 1.0:
        return
    ux, uy = dx / span, dy / span
    length = ARROW_LENGTH_PX
    width = length / ARROW_ASPECT
    px, py = -uy, ux
    base_x = tip[0] - ux * length
    base_y = tip[1] - uy * length
    polygon = QPolygonF([
        QPointF(tip[0], tip[1]),
        QPointF(base_x + px * width / 2.0, base_y + py * width / 2.0),
        QPointF(base_x - px * width / 2.0, base_y - py * width / 2.0),
    ])
    ink = color if color is not None else preview_peach()
    painter.save()
    if halo:
        casing = _halo_color()
        painter.setPen(QPen(casing, CASING_EXTRA_PX))
        painter.setBrush(casing)
        painter.drawPolygon(polygon)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    painter.drawPolygon(polygon)
    painter.restore()


_HALO_OFFSETS = ((-1, 0), (1, 0), (0, -1), (0, 1))
#: 1 px casing each side of a stroke (UX #3477: pen width + 2).
CASING_EXTRA_PX = 2.0


def _halo_color():
    return QColor(*dimension_halo_rgba())


def _stroke_with_casing(painter, draw, color, width, style, *, halo=True) -> None:
    """Draw ``draw()`` in ``edges_shaded`` at ``width + 2``, then the ink."""
    if halo:
        casing = QPen(_halo_color(), float(width) + CASING_EXTRA_PX, style)
        casing.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(casing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        draw()
    ink = QPen(color, width, style)
    ink.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(ink)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    draw()


def _label(painter, origin, text, color=None, *, halo=False) -> None:
    if not text:
        return
    caption = str(text)
    if _ARC_LENGTH_PREFIX in caption:
        _arc_length_caption(painter, origin, caption, color, halo=halo)
        return
    font = QFont(painter.font())
    font.setPixelSize(TEXT_CAP_PX)
    painter.setFont(font)
    x = int(origin[0]) + 6
    y = int(origin[1]) - 6
    if halo:
        painter.setPen(QPen(QColor(*dimension_halo_rgba())))
        for dx, dy in _HALO_OFFSETS:
            painter.drawText(x + dx, y + dy, caption)
    painter.setPen(QPen(color if color is not None else preview_peach()))
    painter.drawText(x, y, caption)


def _stroke_arc_path(painter, rect, start_deg, sweep_deg) -> None:
    """Stroke an arc through ``QPainterPath`` (degrees, Qt's CCW convention)."""
    path = QPainterPath()
    path.arcMoveTo(rect, start_deg)
    path.arcTo(rect, start_deg, sweep_deg)
    painter.drawPath(path)


def _arc_length_caption(painter, origin, caption, color=None, *, halo=False) -> None:
    """Arc-length labels draw ⌒ as geometry so the glyph is not font-dependent.

    Reference captions are ``(⌒value)``: the opening parenthesis, then
    the mark, then the number and closing parenthesis.
    """
    rest = str(caption).replace(_ARC_LENGTH_PREFIX, '')
    font = QFont(painter.font())
    font.setPixelSize(TEXT_CAP_PX)
    painter.setFont(font)
    x = int(origin[0]) + 6
    y = int(origin[1]) - 6
    ink = color if color is not None else preview_peach()
    open_paren = ''
    if rest.startswith('('):
        open_paren = '('
        rest = rest[1:]
    metrics = painter.fontMetrics()
    paren_w = metrics.horizontalAdvance(open_paren) if open_paren else 0
    mark_x = x + paren_w
    mark = QRectF(mark_x, y - TEXT_CAP_PX + 1, TEXT_CAP_PX, TEXT_CAP_PX)
    text_x = mark_x + TEXT_CAP_PX + 1
    halo_ink = QColor(*dimension_halo_rgba())

    def _mark():
        painter.setBrush(Qt.BrushStyle.NoBrush)
        _stroke_arc_path(painter, mark, 30.0, 120.0)

    def _texts(pen, dx=0, dy=0):
        painter.setPen(pen)
        if open_paren:
            painter.drawText(x + dx, y + dy, open_paren)
        painter.drawText(text_x + dx, y + dy, rest)

    if halo:
        for dx, dy in _HALO_OFFSETS:
            _texts(QPen(halo_ink), dx, dy)
        painter.setPen(QPen(halo_ink, 1.6))
        _mark()
    _texts(QPen(ink))
    painter.setPen(QPen(ink, 1.6))
    _mark()


def _paint_arc_length(painter, intent, geometry, project, preview, color=None) -> None:
    """Peach arc along the measured sweep, plus the reference label."""
    picks = tuple(getattr(intent, 'picks', ()) or ())
    if not picks or not isinstance(picks[0], OverlayCircle):
        return
    circle = picks[0]
    centre_uv = _named_uv(circle.center_name, circle.center_uv, geometry)
    radii = (geometry or {}).get('radii') or {}
    radius = radii.get(circle.name, circle.radius)
    try:
        start = float(circle.start_angle)
        sweep = float(circle.sweep_angle)
        radius = float(radius)
    except (AttributeError, TypeError, ValueError):
        return
    if centre_uv is None or radius <= 0.0 or abs(sweep) <= 0.0:
        return
    steps = max(8, int(round(abs(sweep) / (math.pi / 16.0))))
    points = []
    for step in range(steps + 1):
        angle = start + sweep * step / steps
        uv = (centre_uv[0] + radius * math.cos(angle),
              centre_uv[1] + radius * math.sin(angle))
        screen = _screen(project, uv)
        if screen is not None:
            points.append(screen)
    if len(points) < 2:
        return
    ink = color if color is not None else preview_peach()
    painter.setPen(QPen(ink, 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for index in range(len(points) - 1):
        _seg(painter, points[index], points[index + 1])
    _arrow(painter, points[-1], points[-2], ink)
    _arrow(painter, points[0], points[1], ink)
    mid_i = len(points) // 2
    _label(painter, points[mid_i], getattr(preview, 'label', ''), ink)


def _paint_radius(painter, intent, geometry, project, anchor, preview, color=None) -> None:
    picks = tuple(getattr(intent, 'picks', ()) or ())
    if not picks or not isinstance(picks[0], OverlayCircle):
        return
    circle = picks[0]
    centre_uv = _named_uv(circle.center_name, circle.center_uv, geometry)
    radii = (geometry or {}).get('radii') or {}
    radius = radii.get(circle.name, circle.radius)
    centre = _screen(project, centre_uv)
    if centre is None or radius is None or centre_uv is None:
        return
    try:
        radius = float(radius)
    except (TypeError, ValueError):
        return
    if radius <= 0.0:
        return
    aim = anchor if anchor is not None else (
        centre_uv[0] + radius, centre_uv[1])
    dx, dy = float(aim[0]) - centre_uv[0], float(aim[1]) - centre_uv[1]
    span = math.hypot(dx, dy)
    if span < 1e-9:
        dx, dy, span = 1.0, 0.0, 1.0
    rim_uv = (centre_uv[0] + dx / span * radius,
              centre_uv[1] + dy / span * radius)
    rim = _screen(project, rim_uv)
    if rim is None:
        return
    ink = color if color is not None else preview_peach()
    painter.setPen(QPen(ink, 1.5))
    _seg(painter, centre, rim)
    _arrow(painter, rim, centre, ink)
    _label(painter, rim, getattr(preview, 'label', ''), ink)


def _paint_angle(painter, intent, geometry, project, anchor, preview, color=None) -> None:
    picks = tuple(getattr(intent, 'picks', ()) or ())
    lines = [item for item in picks if isinstance(item, OverlayLine)]
    if not lines:
        return
    first = _line_uv(lines[0], geometry)
    if first[0] is None:
        return
    origin_uv = _angle_origin(lines, geometry, first)
    origin = _screen(project, origin_uv)
    if origin is None:
        return
    cursor = _screen(project, anchor)
    if cursor is None:
        return
    radius = math.hypot(cursor[0] - origin[0], cursor[1] - origin[1])
    if radius < 8.0:
        radius = 28.0
    directions = []
    for line in lines:
        start, end = _line_uv(line, geometry)
        if start is None or end is None:
            continue
        far = _screen(project, end)
        near = _screen(project, start)
        if far is None or near is None:
            continue
        directions.append((far[0] - near[0], far[1] - near[1]))
    if len(directions) < 1:
        return
    if len(directions) == 1:
        directions.append((1.0, 0.0))
    a0 = _screen_deg(directions[0])
    a1 = _screen_deg(directions[1])
    cursor_deg = _screen_deg((cursor[0] - origin[0], cursor[1] - origin[1]))
    shown = abs(float(getattr(intent, 'shown_degrees', 0.0) or 0.0))
    sweep = _sweep(a0, a1, cursor_deg, shown)
    rect = QRectF(origin[0] - radius, origin[1] - radius,
                  radius * 2.0, radius * 2.0)
    ink = color if color is not None else preview_peach()
    painter.setPen(QPen(ink, 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(rect, int(a0 * 16), int(sweep * 16))
    _label(painter, cursor, getattr(preview, 'label', ''), ink)


def _line_uv(line, geometry):
    return (
        _named_uv(line.start_name, line.start_uv, geometry),
        _named_uv(line.end_name, line.end_uv, geometry),
    )


def _angle_origin(lines, geometry, first):
    start, end = first
    if len(lines) < 2:
        return start
    other = _line_uv(lines[1], geometry)
    if other[0] is None or other[1] is None or end is None:
        return start
    hit = _intersect(start, end, other[0], other[1])
    if hit is not None:
        return hit
    return ((start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0)


def _intersect(a0, a1, b0, b1):
    ax, ay = a0
    bx, by = a1
    cx, cy = b0
    dx, dy = b1
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((cx - ax) * sy - (cy - ay) * sx) / den
    return (ax + t * rx, ay + t * ry)


def _screen_deg(vector) -> float:
    """Qt arc angle: 0 at +X, counter-clockwise, Y up."""
    return math.degrees(math.atan2(-vector[1], vector[0]))


def _sweep(a0, a1, cursor, shown) -> float:
    forward = (a1 - a0) % 360.0
    back = -((a0 - a1) % 360.0)

    def contains(start, sweep, target) -> bool:
        if sweep >= 0.0:
            return (target - start) % 360.0 <= sweep + 1.0
        return (start - target) % 360.0 <= -sweep + 1.0

    chosen = None
    for sweep in (forward, back):
        if not contains(a0, sweep, cursor):
            continue
        error = abs(abs(sweep) - shown)
        if chosen is None or error < chosen[0]:
            chosen = (error, sweep)
    if chosen is not None:
        return chosen[1]
    return min((forward, back), key=lambda sweep: abs(abs(sweep) - shown))


def paint_committed_dimension(painter, box, project, ink=None,
                              hover=False, *, halo=True) -> None:
    """One sitting-sketch dimension, same callout as the live preview."""
    if box is None or project is None:
        return
    rgba = ink if ink is not None else committed_ink_rgba(box)
    color = QColor(*rgba)
    if hover:
        color = QColor(*HOVER_RGBA)
    kind = getattr(box, 'kind', 'linear')
    caption = dimension_caption(box)
    painter.save()
    try:
        if kind == 'angle' and getattr(box, 'arc_centre', None):
            _paint_committed_angle(
                painter, box, project, color, caption, halo=halo)
        elif kind == 'arc_length' and getattr(box, 'arc_centre', None):
            _paint_committed_arc_length(
                painter, box, project, color, caption, halo=halo)
        elif kind == 'radius':
            _paint_committed_radius(
                painter, box, project, color, caption, halo=halo)
        else:
            _paint_committed_linear(
                painter, box, project, color, caption, halo=halo)
    finally:
        painter.restore()


def _mm_screen(project, point):
    if point is None:
        return None
    return _screen(project, (float(point[0]) / MM_PER_METRE,
                             float(point[1]) / MM_PER_METRE))


def _paint_committed_linear(painter, box, project, color, caption,
                            *, halo=True) -> None:
    a = _mm_screen(project, box.a)
    b = _mm_screen(project, box.b)
    if a is None or b is None:
        return
    try:
        da_mm, db_mm = box.dim_line()
    except (AttributeError, TypeError, ValueError):
        da_mm, db_mm = box.a, box.b
    da = _mm_screen(project, da_mm)
    db = _mm_screen(project, db_mm)
    if da is None or db is None:
        return
    _stroke_with_casing(
        painter, lambda: _seg(painter, da, db),
        color, 1.5, Qt.PenStyle.SolidLine, halo=halo)
    _arrow(painter, da, db, color, halo=halo)
    _arrow(painter, db, da, color, halo=halo)
    # Witnesses often sit on sketch edges (L4, a stretch). A dotted
    # dark casing makes those edges look dashed (Andrew #3477).
    _stroke_with_casing(
        painter,
        lambda: (_extension(painter, a, da), _extension(painter, b, db)),
        color, 1.0, Qt.PenStyle.DotLine, halo=False)
    label = _mm_screen(project, getattr(box, 'text_pos', None)) or (
        (da[0] + db[0]) / 2.0, (da[1] + db[1]) / 2.0)
    _label(painter, label, caption, color, halo=halo)


def _paint_committed_radius(painter, box, project, color, caption,
                            *, halo=True) -> None:
    centre = _mm_screen(project, box.a)
    rim = _mm_screen(project, box.b)
    if centre is None or rim is None:
        return
    _stroke_with_casing(
        painter, lambda: _seg(painter, centre, rim),
        color, 1.5, Qt.PenStyle.SolidLine, halo=halo)
    _arrow(painter, rim, centre, color, halo=halo)
    _label(painter, rim, caption, color, halo=halo)


def _authored_half_turn_sign(box) -> float:
    """+1 or −1 from the sweep the user drew. +1 when that sign is missing."""
    try:
        authored = float(getattr(box, 'sweep_deg', None))
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(authored) or authored == 0.0:
        return 1.0
    return math.copysign(1.0, authored)


def _authored_arc_mid_mm(box):
    """Sketch-mm point at the authored mid-angle, or None."""
    centre = getattr(box, 'arc_centre', None)
    a_mm = getattr(box, 'a', None)
    if centre is None or a_mm is None:
        return None
    try:
        sweep = float(getattr(box, 'sweep_deg', None))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(sweep) or sweep == 0.0:
        return None
    vx = float(a_mm[0]) - float(centre[0])
    vy = float(a_mm[1]) - float(centre[1])
    radius = math.hypot(vx, vy)
    if radius <= 1e-9:
        return None
    mid = math.atan2(vy, vx) + math.radians(sweep) * 0.5
    return (
        float(centre[0]) + radius * math.cos(mid),
        float(centre[1]) + radius * math.sin(mid),
    )


def _half_turn_screen_sign(origin, start, mid):
    """+1 when ``mid`` is CCW of ``start`` about ``origin``, else −1.

    ``None`` when the interior point is missing or collinear with the
    start ray — callers then keep the authored sketch-space sign.
    """
    if mid is None or origin is None or start is None:
        return None
    vx = float(mid[0]) - float(origin[0])
    vy = float(mid[1]) - float(origin[1])
    if math.hypot(vx, vy) <= 1e-12:
        return None
    a0 = _screen_deg((float(start[0]) - float(origin[0]),
                      float(start[1]) - float(origin[1])))
    delta = (_screen_deg((vx, vy)) - a0 + 180.0) % 360.0 - 180.0
    if abs(delta) <= 1e-12:
        return None
    return math.copysign(1.0, delta)


def _measured_arc_sweep_deg(box, origin, start, end, mid=None) -> tuple:
    """``(qt_start_deg, qt_sweep_deg)`` matching the arc's signed sweep.

    Screen start/end give Qt orientation (``_screen_deg`` accounts for
    Y-down). The measured length over radius is the authored magnitude,
    including tiny and near-straight sweeps. A greater-than-semicircle
    length takes the long way. A genuine small sweep is not replaced
    with 90° — minimum on-screen radius is handled at paint time.

    The shortest-endpoint wrap maps an exact half-turn to −180°. At
    that diameter the start and end are the same two points for +180°
    and −180°. Non-half-turn arcs take direction from those projected
    endpoints, so a mirrored view flips them. A half-turn cannot: the
    projected interior (authored mid-angle) supplies the screen sign,
    else the sweep the user drew.
    """
    a0 = _screen_deg((start[0] - origin[0], start[1] - origin[1]))
    a1 = _screen_deg((end[0] - origin[0], end[1] - origin[1]))
    short = (a1 - a0 + 180.0) % 360.0 - 180.0
    centre = getattr(box, 'arc_centre', None)
    a_mm = getattr(box, 'a', None)
    if centre is None or a_mm is None:
        if abs(short) <= 1e-12:
            return a0, 0.0
        return a0, short
    radius_mm = math.hypot(
        float(a_mm[0]) - float(centre[0]),
        float(a_mm[1]) - float(centre[1]))
    length_mm = abs(float(getattr(box, 'length_mm', 0.0) or 0.0))
    if radius_mm <= 1e-9:
        if abs(short) <= 1e-12:
            return a0, 0.0
        return a0, short
    magnitude = math.degrees(length_mm / radius_mm)
    diameter = abs(abs(short) - 180.0) <= 1e-9
    half_turn = abs(magnitude - 180.0) <= 1e-6
    if diameter or half_turn:
        oriented = _half_turn_screen_sign(origin, start, mid)
        if oriented is None:
            oriented = _authored_half_turn_sign(box)
    elif magnitude > 180.0:
        oriented = short - 360.0 if short >= 0.0 else short + 360.0
    else:
        oriented = short
    if oriented == 0.0:
        return a0, magnitude
    return a0, math.copysign(magnitude, oriented)


def _paint_committed_arc_length(painter, box, project, color, caption,
                                *, halo=True) -> None:
    origin = _mm_screen(project, box.arc_centre)
    start = _mm_screen(project, box.a)
    end = _mm_screen(project, box.b)
    if origin is None or start is None or end is None:
        return
    radius = math.hypot(start[0] - origin[0], start[1] - origin[1])
    if radius < 8.0:
        radius = 28.0
    mid = _mm_screen(project, _authored_arc_mid_mm(box))
    a0, sweep = _measured_arc_sweep_deg(box, origin, start, end, mid)
    label = _mm_screen(project, getattr(box, 'text_pos', None)) or start
    _label(painter, label, caption, color, halo=halo)
    if abs(sweep) <= 1e-12:
        return
    rect = QRectF(origin[0] - radius, origin[1] - radius,
                  radius * 2.0, radius * 2.0)
    _stroke_with_casing(
        painter,
        lambda: _stroke_arc_path(painter, rect, a0, sweep),
        color, 1.5, Qt.PenStyle.SolidLine, halo=halo)


def _paint_committed_angle(painter, box, project, color, caption,
                           *, halo=True) -> None:
    origin = _mm_screen(project, box.arc_centre)
    start = _mm_screen(project, box.a)
    end = _mm_screen(project, box.b)
    if origin is None or start is None or end is None:
        return
    radius = math.hypot(start[0] - origin[0], start[1] - origin[1])
    if radius < 8.0:
        radius = 28.0
    a0 = _screen_deg((start[0] - origin[0], start[1] - origin[1]))
    a1 = _screen_deg((end[0] - origin[0], end[1] - origin[1]))
    sweep = (a1 - a0 + 180.0) % 360.0 - 180.0
    if abs(sweep) < 1.0:
        sweep = 90.0 if sweep >= 0.0 else -90.0
    rect = QRectF(origin[0] - radius, origin[1] - radius,
                  radius * 2.0, radius * 2.0)
    _stroke_with_casing(
        painter,
        lambda: painter.drawArc(rect, int(a0 * 16), int(sweep * 16)),
        color, 1.5, Qt.PenStyle.SolidLine, halo=halo)
    label = _mm_screen(project, getattr(box, 'text_pos', None)) or start
    _label(painter, label, caption, color, halo=halo)


def lock_badge_rect(pointer):
    """Screen ``(x, y, w, h)`` of the 12 px padlock at pointer +30/+8."""
    if pointer is None:
        return None
    try:
        x = int(pointer[0]) + LOCK_BADGE_DX_PX
        y = int(pointer[1]) + LOCK_BADGE_DY_PX
    except (TypeError, ValueError):
        return None
    return (x, y, BADGE_PX, BADGE_PX)


def lock_badge_contains(pointer, hover_px) -> bool:
    """True when ``hover_px`` is on the painted padlock."""
    rect = lock_badge_rect(pointer)
    if rect is None or hover_px is None:
        return False
    try:
        hx = int(hover_px[0])
        hy = int(hover_px[1])
    except (TypeError, ValueError):
        return False
    x, y, w, h = rect
    return x <= hx < x + w and y <= hy < y + h


def _paint_lock_badge(painter, pointer) -> None:
    """The 12 px peach padlock at pointer +30/+8."""
    rect = lock_badge_rect(pointer)
    if rect is None:
        return
    x, y, _w, _h = rect
    pen = QPen(preview_peach(), 1.6, Qt.PenStyle.SolidLine)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _badge_lock(painter, x, y)


def _paint_badge(painter, badge, pointer) -> None:
    """A 12 px glyph at the pointer's lower right."""
    x = int(pointer[0]) + 14
    y = int(pointer[1]) + 8
    pen = QPen(preview_peach(), 1.6, Qt.PenStyle.SolidLine)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if badge == LOCK_BADGE:
        _badge_lock(painter, x, y)
        return
    if badge in ('↔', '⟷'):
        _badge_horizontal(painter, x, y)
        return
    if badge == '↕':
        _badge_vertical(painter, x, y)
        return
    if badge == '⊘':
        painter.drawEllipse(x, y, BADGE_PX, BADGE_PX)
        _seg(painter, (x + 2, y + BADGE_PX - 2), (x + BADGE_PX - 2, y + 2))
        return
    if badge == '∠':
        _seg(painter, (x, y + BADGE_PX), (x + BADGE_PX, y + BADGE_PX))
        _seg(painter, (x, y + BADGE_PX), (x + BADGE_PX - 2, y))
        return
    if badge == _ARC_LENGTH_PREFIX:
        _stroke_arc_path(
            painter, QRectF(x, y + 1, BADGE_PX, BADGE_PX - 2), 30.0, 120.0)
        return
    font = QFont(painter.font())
    font.setPixelSize(BADGE_PX)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(x, y + BADGE_PX, badge)


def _badge_horizontal(painter, x, y) -> None:
    mid = y + BADGE_PX / 2.0
    end = x + BADGE_PX
    _seg(painter, (x, mid), (end, mid))
    _seg(painter, (x, mid), (x + 3, mid - 3))
    _seg(painter, (x, mid), (x + 3, mid + 3))
    _seg(painter, (end, mid), (end - 3, mid - 3))
    _seg(painter, (end, mid), (end - 3, mid + 3))


def _badge_vertical(painter, x, y) -> None:
    mid = x + BADGE_PX / 2.0
    end = y + BADGE_PX
    _seg(painter, (mid, y), (mid, end))
    _seg(painter, (mid, y), (mid - 3, y + 3))
    _seg(painter, (mid, y), (mid + 3, y + 3))
    _seg(painter, (mid, end), (mid - 3, end - 3))
    _seg(painter, (mid, end), (mid + 3, end - 3))


def _badge_lock(painter, x, y) -> None:
    """A 12 px padlock: shackle plus body."""
    body = QRectF(x + 2, y + 5, BADGE_PX - 4, BADGE_PX - 5)
    painter.drawRoundedRect(body, 1.5, 1.5)
    painter.drawArc(QRectF(x + 3, y, BADGE_PX - 6, 8), 0, 180 * 16)


# Reused across paints. QPen / QBrush / QStaticText construction was the
# 50-dim frame cost (all Python, ~5 ms median before this cache).
_PEN_CACHE: dict = {}
_BRUSH_CACHE: dict = {}
_STATIC_CACHE: dict = {}


def _cached_pen(rgba, width, style):
    key = (rgba, float(width), int(style.value if hasattr(style, 'value') else style))
    pen = _PEN_CACHE.get(key)
    if pen is None:
        pen = QPen(QColor(*rgba), width, style)
        _PEN_CACHE[key] = pen
    return pen


def _cached_brush(rgba):
    brush = _BRUSH_CACHE.get(rgba)
    if brush is None:
        brush = QBrush(QColor(*rgba))
        _BRUSH_CACHE[rgba] = brush
    return brush


def _cached_static(text: str) -> QStaticText:
    item = _STATIC_CACHE.get(text)
    if item is None:
        item = QStaticText(text)
        item.setTextFormat(Qt.TextFormat.PlainText)
        _STATIC_CACHE[text] = item
    return item


def _arrow_points(tip, tail):
    dx, dy = tip[0] - tail[0], tip[1] - tail[1]
    span = math.hypot(dx, dy)
    if span < 1.0:
        return None
    ux, uy = dx / span, dy / span
    length = ARROW_LENGTH_PX
    width = length / ARROW_ASPECT
    px, py = -uy, ux
    base_x = tip[0] - ux * length
    base_y = tip[1] - uy * length
    return (
        (tip[0], tip[1]),
        (base_x + px * width / 2.0, base_y + py * width / 2.0),
        (base_x - px * width / 2.0, base_y - py * width / 2.0),
    )


def _extension_seg(origin, dim):
    dx, dy = dim[0] - origin[0], dim[1] - origin[1]
    span = math.hypot(dx, dy)
    if span < 1.0:
        return None
    ux, uy = dx / span, dy / span
    return (
        (origin[0] + ux * 2.0, origin[1] + uy * 2.0),
        (dim[0] + ux * 3.0, dim[1] + uy * 3.0),
    )


class ProjectedDimension:
    """Screen-space strokes for one committed callout. Built once per camera."""

    __slots__ = (
        'index', 'kind', 'rgba', 'caption', 'lines', 'dotted', 'arrows',
        'label', 'arc',
    )

    def __init__(self, index, kind, rgba, caption, lines, dotted, arrows,
                 label, arc):
        self.index = index
        self.kind = kind
        self.rgba = rgba
        self.caption = caption
        self.lines = lines
        self.dotted = dotted
        self.arrows = arrows
        self.label = label
        self.arc = arc


def project_committed_dimension(box, project, ink=None):
    """Project ``box`` once. ``None`` when the callout is off-screen."""
    if box is None or project is None:
        return None
    rgba = ink if ink is not None else committed_ink_rgba(box)
    caption = dimension_caption(box)
    kind = getattr(box, 'kind', 'linear')
    index = getattr(box, 'index', None)
    if kind == 'angle' and getattr(box, 'arc_centre', None):
        return _project_angle(box, project, rgba, caption, index)
    if kind == 'arc_length' and getattr(box, 'arc_centre', None):
        return _project_arc_length(box, project, rgba, caption, index)
    if kind == 'radius':
        return _project_radius(box, project, rgba, caption, index)
    return _project_linear(box, project, rgba, caption, index)


def _project_linear(box, project, rgba, caption, index):
    a = _mm_screen(project, box.a)
    b = _mm_screen(project, box.b)
    if a is None or b is None:
        return None
    try:
        da_mm, db_mm = box.dim_line()
    except (AttributeError, TypeError, ValueError):
        da_mm, db_mm = box.a, box.b
    da = _mm_screen(project, da_mm)
    db = _mm_screen(project, db_mm)
    if da is None or db is None:
        return None
    dotted = []
    ext_a = _extension_seg(a, da)
    ext_b = _extension_seg(b, db)
    if ext_a is not None:
        dotted.append(ext_a)
    if ext_b is not None:
        dotted.append(ext_b)
    label = _mm_screen(project, getattr(box, 'text_pos', None)) or (
        (da[0] + db[0]) / 2.0, (da[1] + db[1]) / 2.0)
    return ProjectedDimension(
        index, 'linear', rgba, caption, ((da, db),), tuple(dotted),
        ((da, db), (db, da)), label, None)


def _project_radius(box, project, rgba, caption, index):
    centre = _mm_screen(project, box.a)
    rim = _mm_screen(project, box.b)
    if centre is None or rim is None:
        return None
    return ProjectedDimension(
        index, 'radius', rgba, caption, ((centre, rim),), (),
        ((rim, centre),), rim, None)


def _project_arc_length(box, project, rgba, caption, index):
    origin = _mm_screen(project, box.arc_centre)
    start = _mm_screen(project, box.a)
    end = _mm_screen(project, box.b)
    if origin is None or start is None or end is None:
        return None
    radius = math.hypot(start[0] - origin[0], start[1] - origin[1])
    if radius < 8.0:
        radius = 28.0
    mid = _mm_screen(project, _authored_arc_mid_mm(box))
    a0, sweep = _measured_arc_sweep_deg(box, origin, start, end, mid)
    label = _mm_screen(project, getattr(box, 'text_pos', None)) or start
    arc = None if abs(sweep) <= 1e-12 else (origin, radius, a0, sweep)
    return ProjectedDimension(
        index, 'arc_length', rgba, caption, (), (), (), label, arc)


def _project_angle(box, project, rgba, caption, index):
    origin = _mm_screen(project, box.arc_centre)
    start = _mm_screen(project, box.a)
    end = _mm_screen(project, box.b)
    if origin is None or start is None or end is None:
        return None
    radius = math.hypot(start[0] - origin[0], start[1] - origin[1])
    if radius < 8.0:
        radius = 28.0
    a0 = _screen_deg((start[0] - origin[0], start[1] - origin[1]))
    a1 = _screen_deg((end[0] - origin[0], end[1] - origin[1]))
    sweep = (a1 - a0 + 180.0) % 360.0 - 180.0
    if abs(sweep) < 1.0:
        sweep = 90.0 if sweep >= 0.0 else -90.0
    label = _mm_screen(project, getattr(box, 'text_pos', None)) or start
    return ProjectedDimension(
        index, 'angle', rgba, caption, (), (), (), label,
        (origin, radius, a0, sweep))


def _draw_line_batch(painter, segs) -> None:
    if not segs:
        return
    painter.drawLines([QLineF(a[0], a[1], b[0], b[1]) for a, b in segs])


def paint_committed_dimensions(painter, items, hover_index=None, *,
                               halo=True) -> None:
    """Batch the overlay's committed pass: lines, arrows, QStaticText labels."""
    if not items:
        return
    groups = {}
    for item in items:
        if item is None:
            continue
        rgba = (
            HOVER_RGBA
            if hover_index is not None and item.index == hover_index
            else item.rgba)
        bucket = groups.get(rgba)
        if bucket is None:
            bucket = {'lines': [], 'dotted': [], 'arrows': [],
                      'labels': [], 'arcs': []}
            groups[rgba] = bucket
        bucket['lines'].extend(item.lines)
        bucket['dotted'].extend(item.dotted)
        bucket['arrows'].extend(item.arrows)
        if item.label is not None and item.caption:
            bucket['labels'].append((item.label, item.caption))
        if item.arc is not None:
            bucket['arcs'].append(item.arc)
    font = QFont(painter.font())
    font.setPixelSize(TEXT_CAP_PX)
    halo_rgba = dimension_halo_rgba()
    painter.save()
    try:
        painter.setFont(font)
        for rgba, bucket in groups.items():
            path = QPainterPath()
            for tip, tail in bucket['arrows']:
                pts = _arrow_points(tip, tail)
                if pts is None:
                    continue
                path.addPolygon(QPolygonF([QPointF(*pt) for pt in pts]))

            def _arcs():
                for origin, radius, a0, sweep in bucket['arcs']:
                    rect = QRectF(origin[0] - radius, origin[1] - radius,
                                  radius * 2.0, radius * 2.0)
                    _stroke_arc_path(painter, rect, a0, sweep)

            if halo:
                painter.setPen(_cached_pen(
                    halo_rgba, 1.5 + CASING_EXTRA_PX, Qt.PenStyle.SolidLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                _draw_line_batch(painter, bucket['lines'])
                _arcs()
                # No dotted casing: witnesses sit on sketch edges.
                if not path.isEmpty():
                    painter.fillPath(path, _cached_brush(halo_rgba))
                    painter.strokePath(
                        path, _cached_pen(
                            halo_rgba, CASING_EXTRA_PX, Qt.PenStyle.SolidLine))
            painter.setPen(_cached_pen(rgba, 1.5, Qt.PenStyle.SolidLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            _draw_line_batch(painter, bucket['lines'])
            _arcs()
            painter.setPen(_cached_pen(rgba, 1.0, Qt.PenStyle.DotLine))
            _draw_line_batch(painter, bucket['dotted'])
            if not path.isEmpty():
                painter.fillPath(path, _cached_brush(rgba))
            label_halo = _cached_pen(halo_rgba, 1.0, Qt.PenStyle.SolidLine)
            ink_pen = _cached_pen(rgba, 1.0, Qt.PenStyle.SolidLine)
            for origin, caption in bucket['labels']:
                if _ARC_LENGTH_PREFIX in str(caption):
                    _arc_length_caption(
                        painter, origin, caption, QColor(*rgba), halo=halo)
                    continue
                item = _cached_static(caption)
                hx = int(origin[0]) + 6
                hy = int(origin[1]) - TEXT_CAP_PX - 2
                if halo:
                    painter.setPen(label_halo)
                    for dx, dy in _HALO_OFFSETS:
                        painter.drawStaticText(hx + dx, hy + dy, item)
                painter.setPen(ink_pen)
                painter.drawStaticText(hx, hy, item)
    finally:
        painter.restore()


__all__ = (
    'BADGE_PX', 'DOF_CHIP_HIT_HEIGHT_PX', 'DOF_CHIP_HIT_WIDTH_PX',
    'LOCK_BADGE_DX_PX', 'LOCK_BADGE_DY_PX',
    'PEACH', 'PEACH_HOVER', 'ProjectedDimension',
    'preview_peach', 'preview_peach_hover', 'refresh_preview_colours',
    'CASING_EXTRA_PX',
    'dof_chip_hit_rect', 'lock_badge_contains', 'lock_badge_rect',
    'paint_committed_dimension',
    'paint_committed_dimensions', 'paint_dimension_preview',
    'place_value_box', 'project_committed_dimension',
)
