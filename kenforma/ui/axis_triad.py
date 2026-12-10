"""
kenforma.ui.axis_triad
======================
Corner axis triad for the orbit camera.

A red X, green Y, and blue Z sit at the ViewCube's lower-left and
turn with the same camera. Z is up. Azimuth 0, elevation 0 is named
Front: the eye on −Y looking along +Y, with +X to the right and +Z
up. Top is the view from +Z. Screen y grows downward.

No Qt at import time beyond the optional widget, and no OpenGL. The
projection is :func:`kenforma.gpu.view_basis.pole_safe_basis`, the
look-at frame the raymarcher uses, so the triad cannot drift from
the 3D view. Away from the pole that frame matches the ViewCube.
The widget paints with ``QPainter`` in logical pixels.

What this is not
----------------
* A world-origin marker in the 3D scene. That is drawn on the GPU
  side, not by this QPainter widget.
* A move manipulator. Dragging an axis does not edit geometry.
* A click target. The widget is mouse-transparent, stacked above the
  3D view as a sibling of the overlay, and its rectangle is not part
  of the overlay mask. It does not meet the cube's click rect.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.viewcube import ScreenRect, screen_rect


#: Saturated primaries. They stay readable on the dark 3D background.
AXIS_COLORS = {
    'X': '#E53935',
    'Y': '#43A047',
    'Z': '#1E88E5',
}

AXIS_LABELS = ('X', 'Y', 'Z')

#: View menu caption. The ampersand is the mnemonic, Decision 5.
AXIS_TRIAD_MENU_LABEL = 'Show Axis &Triad'

#: QSettings key. Camel-case, like ``presentationVisible``.
AXIS_TRIAD_VISIBLE_KEY = 'axisTriadVisible'

#: Logical pixels. Fusion-sized, and it does not grow with the view.
TRIAD_SIZE_PX = 56

# Screen length of a unit axis below this means it points at the viewer.
_AIMED_AT_VIEWER = 0.18

# Tip and letter, in a square whose half-extent is 1 (see label_points).
_ARM = 0.62
_LABEL_GAP = 0.28
_VIEWER_LABEL_RADIUS = 0.36

_WORLD = {
    'X': (1.0, 0.0, 0.0),
    'Y': (0.0, 1.0, 0.0),
    'Z': (0.0, 0.0, 1.0),
}


def coerce_visible(value, default: bool = True) -> bool:
    """QSettings may hand back a bool, 0/1, or the ini strings.

    ``bool('false')`` is True, so a closed triad would come back on
    the next launch if the string were cast directly.
    """
    if value is None:
        return bool(default)
    if isinstance(value, str):
        return value.strip().lower() not in ('false', '0', '')
    return bool(value)


def _orbit_look(azimuth: float, elevation: float):
    """Eye and target for this orbit, matching ``OrbitCamera.position``.

    Target is the origin and distance is 1, so the look is the same
    direction the camera would use and it is exact in float32. The
    widget passes the live eye and target instead when it has them.
    """
    az = math.radians(float(azimuth))
    el = math.radians(float(elevation))
    eye = (
        -math.cos(el) * math.sin(az),
        -math.cos(el) * math.cos(az),
        math.sin(el),
    )
    return eye, (0.0, 0.0, 0.0)


def _frame(eye, target, up=None):
    """``(forward, right, up)`` from the shared pole-safe basis.

    A coincident eye and target is the same ``-Z`` look
    :func:`kenforma.gpu.culling._basis` uses, so a paint does not
    raise. Any other ``ValueError`` (a vector that is not 3 numbers)
    still propagates. ``up`` None is world +Z. A sketch passes
    ``view_up`` so the triad matches the rolled picture.
    """
    reference = (0.0, 0.0, 1.0) if up is None else up
    try:
        return pole_safe_basis(eye, target, reference)
    except ValueError as exc:
        if 'coincide' not in str(exc):
            raise
        return pole_safe_basis((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), reference)


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def project_axes(azimuth: float, elevation: float, *,
                 eye=None, target=None, up=None
                 ) -> dict[str, tuple[float, float, float]]:
    """Screen vectors for the three positive axes, plus depth.

    Each value is ``(dx, dy, depth)``. ``dx`` / ``dy`` are the unit
    axis in :func:`kenforma.gpu.view_basis.pole_safe_basis` (not
    re-normalised, so an axis aimed at the viewer shrinks toward 0).
    ``dy`` is screen-down. ``depth`` is the dot with the view
    direction, which points from the eye into the scene: a larger
    depth is farther and is drawn first.

    ``eye`` and ``target`` are the camera look. When either is
    missing, both are rebuilt from ``azimuth`` and ``elevation`` with
    :func:`_orbit_look`. Passing both uses that look and ignores the
    angles, which is how a far target that only becomes a pole in
    float32 stays on the same frame as the shader.
    """
    if eye is None or target is None:
        eye, target = _orbit_look(azimuth, elevation)
    forward, right, up = _frame(eye, target, up)
    out = {}
    for label in AXIS_LABELS:
        axis = _WORLD[label]
        dx = _dot(axis, right)
        dy = -_dot(axis, up)
        depth = _dot(axis, forward)
        out[label] = (dx, dy, depth)
    return out


def draw_order(azimuth: float, elevation: float, *,
               eye=None, target=None, up=None) -> tuple[str, ...]:
    """Far axes first, so a nearer axis paints over the origin."""
    projected = project_axes(
        azimuth, elevation, eye=eye, target=target, up=up)
    return tuple(sorted(
        AXIS_LABELS,
        key=lambda label: projected[label][2],
        reverse=True,
    ))


def aimed_at_viewer(dx: float, dy: float) -> bool:
    """True when the axis is nearly straight at the camera."""
    return math.hypot(dx, dy) < _AIMED_AT_VIEWER


def label_points(azimuth: float, elevation: float, *,
                 eye=None, target=None, up=None
                 ) -> dict[str, tuple[float, float]]:
    """Letter centres. Origin is the widget centre, y grows downward.

    An in-plane axis puts its letter just past the tip. An axis aimed
    at the viewer parks its letter on a short ring, clear of the others.
    ``eye`` and ``target`` are forwarded to :func:`project_axes`.
    """
    projected = project_axes(
        azimuth, elevation, eye=eye, target=target, up=up)
    points: dict[str, Optional[tuple[float, float]]] = {}
    for label in AXIS_LABELS:
        dx, dy, _depth = projected[label]
        if aimed_at_viewer(dx, dy):
            points[label] = None
            continue
        length = math.hypot(dx, dy)
        reach = _ARM + _LABEL_GAP
        points[label] = (dx / length * reach, dy / length * reach)
    placed = [point for point in points.values() if point is not None]
    for label in AXIS_LABELS:
        if points[label] is not None:
            continue
        parked = _park_viewer_label(placed)
        points[label] = parked
        placed.append(parked)
    return {label: points[label] for label in AXIS_LABELS}  # type: ignore[misc]


def _park_viewer_label(placed: list[tuple[float, float]]
                       ) -> tuple[float, float]:
    radius = _VIEWER_LABEL_RADIUS
    best = (-radius * 0.65, radius * 0.75)
    best_score = -1.0e9
    for step in range(16):
        angle = math.tau * step / 16.0
        cand = (math.cos(angle) * radius, math.sin(angle) * radius)
        if placed:
            clearance = min(
                math.hypot(cand[0] - point[0], cand[1] - point[1])
                for point in placed
            )
        else:
            clearance = radius
        # +y is down, -x is left. Down-left wins a near tie.
        score = clearance + 0.02 * (cand[1] - cand[0])
        if score > best_score:
            best_score = score
            best = cand
    return best


def _ratio(dpr: float) -> float:
    try:
        ratio = float(dpr)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(ratio) or ratio <= 0.0:
        return 1.0
    return ratio


def triad_rect(width: float, height: float, dpr: float) -> ScreenRect:
    """Square whose top-right touches the ViewCube's bottom-left.

    Logical pixels, the same space as :func:`kenforma.ui.viewcube.screen_rect`.
    ``dpr`` is the view's device pixel ratio. It snaps the square onto
    the device pixel grid and does not change the logical size: Qt
    scales the painter. The square is :data:`TRIAD_SIZE_PX` when the
    corner has room, and it shrinks so it stays inside the view and
    never overlaps the cube's click rect.
    """
    ratio = _ratio(dpr)
    width = max(0.0, float(width))
    height = max(0.0, float(height))
    cube = screen_rect(width, height)
    room_left = max(0.0, cube.x)
    room_below = max(0.0, height - (cube.y + cube.h))
    side = min(float(TRIAD_SIZE_PX), room_left, room_below)
    side = max(0.0, side)
    side = math.floor(side * ratio + 1e-9) / ratio
    if side > room_left:
        side = math.floor(room_left * ratio + 1e-9) / ratio
    if side > room_below:
        side = math.floor(room_below * ratio + 1e-9) / ratio
    side = max(0.0, side)
    return ScreenRect(
        x=cube.x - side,
        y=cube.y + cube.h,
        w=side,
        h=side,
    )


def _qt_modules():
    try:
        from PyQt6 import QtCore, QtGui, QtWidgets
    except ImportError:
        return None
    return QtCore, QtGui, QtWidgets


_QT = _qt_modules()

if _QT is not None:
    _QtCore, _QtGui, _QtWidgets = _QT

    class AxisTriadWidget(_QtWidgets.QWidget):
        """X/Y/Z triad. Paints with the camera. Does not take clicks.

        Logical pixels throughout. Stroke width and the letter size
        follow the widget, so devicePixelRatio scaling stays Qt's job.
        """

        def __init__(self, parent=None, viewport=None):
            super().__init__(parent)
            self._viewport = viewport
            self.setObjectName('axisTriad')
            self.setFocusPolicy(_QtCore.Qt.FocusPolicy.NoFocus)
            self.setAttribute(
                _QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(
                _QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                True)
            self.setAttribute(
                _QtCore.Qt.WidgetAttribute.WA_AlwaysStackOnTop, True)
            self.setAutoFillBackground(False)

        def _orientation(self) -> tuple[float, float]:
            camera = self._camera()
            if camera is None:
                return 30.0, 25.0
            try:
                return float(camera.azimuth), float(camera.elevation)
            except (AttributeError, TypeError, ValueError):
                return 30.0, 25.0

        def _look(self):
            """Eye and target for the shared basis.

            The live camera when it can report both. Otherwise the
            orbit angles, which :func:`_orbit_look` turns into the
            same eye ``OrbitCamera.position`` would use at distance 1
            around the origin.
            """
            camera = self._camera()
            if camera is not None:
                position = getattr(camera, 'position', None)
                target = getattr(camera, 'target', None)
                if callable(position) and target is not None:
                    try:
                        return position(), target
                    except (AttributeError, TypeError, ValueError):
                        pass
            azimuth, elevation = self._orientation()
            return _orbit_look(azimuth, elevation)

        def _camera(self):
            """The camera on the viewport passed in, not a parent walk."""
            viewport = self._viewport
            if viewport is None:
                return None
            gl = getattr(viewport, '_gl_widget', None)
            if gl is None:
                return None
            return getattr(gl, '_camera', None)

        def paintEvent(self, _event):
            painter = _QtGui.QPainter(self)
            try:
                self._paint(painter)
            finally:
                painter.end()

        def _paint(self, painter) -> None:
            painter.setRenderHint(
                _QtGui.QPainter.RenderHint.Antialiasing, True)
            width = float(self.width())
            height = float(self.height())
            side = min(width, height)
            if side < 8.0:
                return
            azimuth, elevation = self._orientation()
            eye, target = self._look()
            camera = self._camera()
            from kenforma.ui.gl.camera import screen_up
            roll = screen_up(camera) if camera is not None else None
            projected = project_axes(
                azimuth, elevation, eye=eye, target=target, up=roll)
            order = draw_order(
                azimuth, elevation, eye=eye, target=target, up=roll)
            centre_x = width * 0.5
            centre_y = height * 0.5
            scale = side * 0.40
            stroke = max(1.0, side * 0.055)
            halo = max(1.0, side * 0.02)
            for label in order:
                dx, dy, _depth = projected[label]
                color = _QtGui.QColor(AXIS_COLORS[label])
                if aimed_at_viewer(dx, dy):
                    radius = max(1.5, side * 0.045)
                    self._draw_dot(
                        painter, centre_x, centre_y, radius, color, halo)
                    continue
                length = math.hypot(dx, dy)
                arm = _ARM * scale
                tip_x = centre_x + dx / length * arm
                tip_y = centre_y + dy / length * arm
                self._draw_line(
                    painter, centre_x, centre_y, tip_x, tip_y,
                    color, stroke, halo)
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(max(8, int(round(side * 0.20))))
            painter.setFont(font)
            letters = label_points(
                azimuth, elevation, eye=eye, target=target, up=roll)
            for label in order:
                lx, ly = letters[label]
                self._draw_letter(
                    painter, label,
                    centre_x + lx * scale,
                    centre_y + ly * scale,
                    _QtGui.QColor(AXIS_COLORS[label]),
                    halo,
                    max(8, int(round(side * 0.20))),
                )

        def _draw_line(self, painter, x1, y1, x2, y2, color, stroke, halo):
            start = _QtCore.QPointF(x1, y1)
            end = _QtCore.QPointF(x2, y2)
            style = _QtCore.Qt.PenStyle.SolidLine
            cap = _QtCore.Qt.PenCapStyle.RoundCap
            painter.setPen(_QtGui.QPen(
                _QtGui.QColor('#11111b'), stroke + halo, style, cap))
            painter.drawLine(start, end)
            painter.setPen(_QtGui.QPen(color, stroke, style, cap))
            painter.drawLine(start, end)

        def _draw_dot(self, painter, x, y, radius, color, halo):
            painter.setPen(_QtGui.QPen(
                _QtGui.QColor('#11111b'), max(1.0, halo)))
            painter.setBrush(color)
            painter.drawEllipse(_QtCore.QPointF(x, y), radius, radius)

        def _draw_letter(self, painter, text, x, y, color, halo, font_px):
            rect = _QtCore.QRectF(
                x - font_px, y - font_px * 0.7, font_px * 2.0, font_px * 1.4)
            flags = int(_QtCore.Qt.AlignmentFlag.AlignCenter)
            painter.setPen(_QtGui.QColor('#11111b'))
            spread = max(1.0, halo)
            for ox in (-spread, 0.0, spread):
                for oy in (-spread, 0.0, spread):
                    if ox == 0.0 and oy == 0.0:
                        continue
                    painter.drawText(rect.translated(ox, oy), flags, text)
            painter.setPen(color)
            painter.drawText(rect, flags, text)

else:  # pragma: no cover - the sandbox and the app both have PyQt6
    class AxisTriadWidget:  # type: ignore[no-redef]
        def __init__(self, *_args, **_kwargs):
            raise ImportError(
                'PyQt6 is required to show the axis triad')


__all__ = (
    'AXIS_COLORS',
    'AXIS_LABELS',
    'AXIS_TRIAD_MENU_LABEL',
    'AXIS_TRIAD_VISIBLE_KEY',
    'TRIAD_SIZE_PX',
    'AxisTriadWidget',
    'aimed_at_viewer',
    'coerce_visible',
    'draw_order',
    'label_points',
    'project_axes',
    'triad_rect',
)
