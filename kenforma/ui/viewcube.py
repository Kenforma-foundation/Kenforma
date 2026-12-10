"""
kenforma.ui.viewcube
====================
ViewCube — clickable orientation widget for the orbit camera.

Khan et al.: a cube in the viewport corner. Six faces are the
orthographic views, twelve edges the views between two faces, eight
corners the isometric-style views between three. A click snaps
:class:`~kenforma.ui.gl.camera.OrbitCamera` azimuth and elevation.
Distance and target stay, so Home and Fit keep the framing they
already had.

``apply_named_view`` writes the end pose; the viewport tweens it.

No OpenGL. Hit-testing is a ray against a cube in the corner rect, so
tests run with a mocked camera and no display. The widget paints with
``QPainter`` when PyQt6 is present.

What this is not
----------------
* A GPU named pad, a nest/wrap increment, or a DualBrep / CADFS path.
* A rewrite of ``ui/gl/``. It writes the camera's public azimuth and
  elevation only.
* A second Home. Home still restores the load-time pose.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from itertools import combinations
from typing import Optional, Sequence

# Square in the top-right of the 3D view, in pixels.
VIEWCUBE_SIZE_PX = 128
VIEWCUBE_MARGIN_PX = 12

# Half-extent of the orthographic view around the unit cube. The cube
# spans [-1, 1]. At the home iso the silhouette reaches
# |X|+|Y|+|Z| of screen-up, √(8/3) ≈ 1.633. 1.72 is that extent plus
# a 5% margin, the smallest span that keeps every iso vertex inside
# the widget; face-on the cube then fills 1/1.72 ≈ 58% of the square.
# A click in the remaining margin still belongs to the widget and
# does not move the camera.
VIEW_SPAN = 1.72

# Edge bands and corner patches are at least this many pixels, face-on,
# so a Fitts target is not a 12×12 sliver.
MIN_HIT_PX = 24.0


def _band_for_size(size_px: float) -> float:
    """Cube-space |coord| at which a point leaves the face interior.

    ``1 - band`` is the edge/corner width in cube units. Sized so that
    width is at least :data:`MIN_HIT_PX` on a square of ``size_px``.
    """
    size = float(size_px)
    if size <= 1e-9:
        return 0.15
    return max(0.15, 1.0 - (2.0 * MIN_HIT_PX * VIEW_SPAN / size))


def _band_for_rect(rect: 'ScreenRect') -> float:
    return _band_for_size(min(float(rect.w), float(rect.h)))


# Default widget. Face samples stay under it; edge and corner samples
# stay over it.
_BAND = _band_for_size(VIEWCUBE_SIZE_PX)

# Name order only. front_top_right reads as the front-top-right corner.
_FACE_ORDER = ('front', 'back', 'top', 'bottom', 'left', 'right')

# ``OrbitCamera.orbit`` clips elevation to ±89°. Exactly ±90° puts the
# eye on the Z axis. The raymarcher then does
# ``right = normalize(cross(fwd, +Z))``, and that cross is 0 in
# float32, so the frame is NaN. 89.9° is still a straight-on Top or
# Bottom (|cos(89.9°)| ≈ 1.75e-3, above the 1e-3 basis floor) and
# closer to the pole than the orbit clamp, so the snap uses 89.9°
# rather than 89°.
#
# Headroom depends on where the target is. At 89.9° and the 0.01 m zoom
# floor the horizontal eye offset is about 1.7e-5 m. float32 keeps that
# against a target at the origin and at (10, 10, 10). It rounds to zero
# once a target component on the offset axis reaches 512 m. Top and
# Bottom sit on Z, so that offset is in X and Y.
NAMED_POLE_ELEVATION_DEG = 89.9

#: Cube, numpad, View menu, and Ctrl+K snap duration. The viewport
#: reads this as ``KenformaViewport.NAMED_VIEW_ANIMATION_MS``.
NAMED_VIEW_ANIMATION_MS = 200

#: ``0`` disables the named-view tween (instant snap). The display
#: tier sets this so a leftover 16 ms QTimer cannot fire after a
#: test tears the window down (cpu-1 xvfb abort 134 / segv 139).
VIEW_ANIM_MS_ENV = 'KENFORMA_VIEW_ANIM_MS'

# Industry named views (Andrew, 2026-09-27). Look points from the eye
# toward the part. This is the 2026-09-07 sheet table rotated 180°
# about world +Z, so the screen basis stays right-handed.
# The viewport and Drawings share one table. Drawings follows it via #2718.
# The viewport does not read it.
_INDUSTRY_LOOK = {
    'front': (0.0, 1.0, 0.0),
    'back': (0.0, -1.0, 0.0),
    'right': (-1.0, 0.0, 0.0),
    'left': (1.0, 0.0, 0.0),
    'top': (0.0, 0.0, -1.0),
    'bottom': (0.0, 0.0, 1.0),
}


def _negate(vector) -> tuple[float, float, float]:
    return tuple(-float(component) for component in vector)


def _dominant_axis(normal) -> tuple[int, int]:
    axis = max(range(3), key=lambda index: abs(float(normal[index])))
    sign = 1 if float(normal[axis]) > 0.0 else -1
    return axis, sign


_LABEL = {
    'front': 'Front',
    'back': 'Back',
    'left': 'Left',
    'right': 'Right',
    'top': 'Top',
    'bottom': 'Bottom',
}

#: The six faces plus the Front-Right-Top corner. Menu, palette,
#: numpad status, and the cube all read this; there is no second
#: hand table. Home is not a snap name — it restores load-time
#: framing. The user-facing iso word is ``Isometric``, never Iso.
ISO_SNAP = 'front_top_right'
ISO_LABEL = 'Isometric'
VIEW_LABEL: dict[str, str] = {**_LABEL, ISO_SNAP: ISO_LABEL}

#: View menu / Ctrl+K order (Lead: Front, Back, Left, Right, Top,
#: Bottom, Isometric). Not ``_FACE_ORDER`` (that is cube construction).
NAMED_VIEW_SNAPS: tuple[str, ...] = (
    'front', 'back', 'left', 'right', 'top', 'bottom', ISO_SNAP,
)

#: Display-only. Numpad 1/3/7/0 stay the live bindings in
#: :mod:`kenforma.ui.viewport_keys`; these strings are what the menu
#: tooltip and Ctrl+K row show. Back / Left / Bottom have no key.
NAMED_VIEW_NUMPAD: dict[str, str] = {
    'front': 'Num 1',
    'right': 'Num 3',
    'top': 'Num 7',
    ISO_SNAP: 'Num 0',
}

#: Isometric snaps direction only. Home (``HOME_HINT``) restores
#: load-time framing. Decision 5: tests pin this wording.
ISO_HINT = (
    'Snap the camera to the Isometric direction only. '
    'Distance and target stay. Home restores the load-time framing.'
)


def named_view_action_attr(name: str) -> str:
    """Window attribute for the QAction that snaps ``name``."""
    return f'_named_view_{name}_action'


def named_view_palette_key(name: str) -> str:
    """Ctrl+K id. Isometric is ``isometric``, not ``front_top_right``."""
    return 'isometric' if name == ISO_SNAP else name


def named_view_tooltip(name: str) -> str:
    """Menu / action tooltip. Numpad chords are display-only."""
    chord = NAMED_VIEW_NUMPAD.get(name)
    if name == ISO_SNAP:
        tip = ISO_HINT
    else:
        tip = f'Snap the camera to the {VIEW_LABEL[name]} view.'
    if chord:
        return f'{tip} ({chord})'
    return tip


@dataclass(frozen=True)
class ScreenRect:
    """Pixel rectangle of the cube widget inside the 3D view."""

    x: float
    y: float
    w: float
    h: float

    def contains(self, x: float, y: float) -> bool:
        if self.w <= 0.0 or self.h <= 0.0:
            return False
        return (self.x <= x < self.x + self.w
                and self.y <= y < self.y + self.h)


@dataclass(frozen=True)
class ViewTarget:
    """One of the 26 snaps: face, edge, or corner."""

    name: str
    kind: str
    faces: tuple[str, ...]
    view_direction: tuple[float, float, float]
    up: tuple[float, float, float]
    azimuth: float
    elevation: float
    anchor: tuple[float, float, float]


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    )


def _length(v: Sequence[float]) -> float:
    return math.sqrt(_dot(v, v))


def _unit(v: Sequence[float]) -> tuple[float, float, float]:
    n = _length(v)
    if n < 1e-12:
        return (0.0, 0.0, -1.0)
    return (float(v[0]) / n, float(v[1]) / n, float(v[2]) / n)


def view_direction(azimuth: float, elevation: float) -> tuple[float, float, float]:
    """Unit direction from the eye toward the target.

    Azimuth is about world +Z. Elevation is about the screen
    horizontal, positive toward +Z. The eye is
    ``target + distance * -view_direction``. Azimuth 0, elevation 0
    is named Front: the eye on −Y, looking along +Y, with +X to
    the right.
    """
    az = math.radians(float(azimuth))
    el = math.radians(float(elevation))
    return (
        math.cos(el) * math.sin(az),
        math.cos(el) * math.cos(az),
        -math.sin(el),
    )


def up_vector(azimuth: float, elevation: float) -> tuple[float, float, float]:
    """Screen up for this azimuth and elevation.

    Off the Z poles the reference is +Z, so an unrolled view has +Z
    up. At the poles that axis is parallel to the view, and the
    fallback is +Y then +X, the same order as
    :func:`kenforma.gpu.view_basis.pole_safe_basis`.
    """
    forward = view_direction(azimuth, elevation)
    right = _cross(forward, (0.0, 0.0, 1.0))
    if _length(right) < 1e-6:
        right = _cross(forward, (0.0, 1.0, 0.0))
        if _length(right) < 1e-6:
            right = _cross(forward, (1.0, 0.0, 0.0))
    right = _unit(right)
    return _unit(_cross(right, forward))


def _basis(azimuth: float, elevation: float, up=None):
    """Screen basis. ``up`` None is derived from azimuth and elevation.

    A sketch passes ``view_up`` so the cube is drawn in the same
    roll as the picture. A reference parallel to the look falls
    back to the derived up.
    """
    forward = view_direction(azimuth, elevation)
    if up is None:
        screen_up = up_vector(azimuth, elevation)
    else:
        screen_up = _unit(up)
        if _length(_cross(forward, screen_up)) < 1e-6:
            screen_up = up_vector(azimuth, elevation)
    right = _unit(_cross(forward, screen_up))
    screen_up = _unit(_cross(right, forward))
    return forward, right, screen_up


def azimuth_elevation(direction: Sequence[float]) -> tuple[float, float]:
    """Azimuth and elevation whose :func:`view_direction` is ``direction``.

    Top and Bottom, the ±Z looks, come back as exactly ±90°. That is
    the cube's direction. :func:`snap_elevation` is what gets written
    onto the camera, a tenth of a degree inside the pole.
    """
    vx, vy, vz = _unit(direction)
    el = math.degrees(math.asin(max(-1.0, min(1.0, -vz))))
    cos_el = math.cos(math.radians(el))
    if abs(cos_el) < 1e-8:
        return 0.0, el
    az = math.degrees(math.atan2(vx / cos_el, vy / cos_el)) % 360.0
    return az, el


def home_angles() -> tuple[float, float]:
    """Launch, File → New, and Home: the Front-Right-Top corner.

    The pair is :data:`NAMED_VIEWS` ``front_top_right``, the sum of
    the industry looks for front, right, and top. The eye sits on
    the Front-Right-Top corner, ``(+1, −1, +1)``. That look is
    ``(−1, +1, −1) / √3``.
    """
    return NAMED_VIEWS['front_top_right']


def snap_elevation(elevation: float) -> float:
    """Elevation written onto the orbit camera for a named snap.

    Faces, edges, and corners other than Top and Bottom are unchanged.
    Top and Bottom are ±90° on the cube. Writing that puts ``fwd``
    parallel to the Z axis, and the shader's ``cross(fwd, +Z)`` is
    zero in float32. The snap stops at ±:data:`NAMED_POLE_ELEVATION_DEG`.
    """
    el = float(elevation)
    limit = float(NAMED_POLE_ELEVATION_DEG)
    if el > limit:
        return limit
    if el < -limit:
        return -limit
    return el


def is_named_pole_elevation(elevation: float) -> bool:
    """True for the elevation a Top or Bottom snap writes.

    Free orbit still stops at ±89° and is not this. An exact ±90°
    pose is not this either — that one is the degenerate pole.
    """
    try:
        el = abs(float(elevation))
    except (TypeError, ValueError):
        return False
    return abs(el - float(NAMED_POLE_ELEVATION_DEG)) <= 1e-4


def _industry_look(name: str) -> tuple[float, float, float]:
    """Look from the viewer toward the part, from the industry table."""
    return _INDUSTRY_LOOK[name]


def _face_eye(name: str) -> tuple[float, float, float]:
    """Where the eye sits: the opposite of the industry look."""
    return _negate(_industry_look(name))


# Cube faces point at the eye. That is the opposite of the industry
# look, so Front is −Y, Right is +X, and Top is +Z. Edges and
# corners sum these directions. Poles are the exact industry looks,
# not the 89.9° camera pose.
_FACE_NORMAL = {
    name: _unit(_face_eye(name)) for name in _FACE_ORDER
}

_AXIS_FACE = {
    _dominant_axis(normal): name for name, normal in _FACE_NORMAL.items()
}


def _rank_key(name: str) -> int:
    return _FACE_ORDER.index(name)


def _join(faces: Sequence[str]) -> str:
    return '_'.join(sorted(faces, key=_rank_key))


def _adjacent(a: str, b: str) -> bool:
    return abs(_dot(_FACE_NORMAL[a], _FACE_NORMAL[b])) < 1e-9


def _anchor(faces: Sequence[str], kind: str) -> tuple[float, float, float]:
    total = [0.0, 0.0, 0.0]
    for name in faces:
        normal = _FACE_NORMAL[name]
        for i in range(3):
            total[i] += normal[i]
    if kind == 'face':
        axis = max(range(3), key=lambda i: abs(total[i]))
        free = [i for i in range(3) if i != axis]
        total[free[0]] = 0.22
        total[free[1]] = -0.18
    elif kind == 'edge':
        for i in range(3):
            if abs(total[i]) < 0.5:
                total[i] = 0.28
    return (float(total[0]), float(total[1]), float(total[2]))


def _build_targets() -> tuple[ViewTarget, ...]:
    groups: list[tuple[str, tuple[str, ...]]] = [
        ('face', (name,)) for name in _FACE_ORDER
    ]
    groups.extend(
        ('edge', pair)
        for pair in combinations(_FACE_ORDER, 2)
        if _adjacent(*pair)
    )
    groups.extend(
        ('corner', trio)
        for trio in combinations(_FACE_ORDER, 3)
        if all(_adjacent(a, b) for a, b in combinations(trio, 2))
    )
    out = []
    for kind, faces in groups:
        outward = [0.0, 0.0, 0.0]
        for name in faces:
            normal = _FACE_NORMAL[name]
            for i in range(3):
                outward[i] += normal[i]
        direction = _unit((-outward[0], -outward[1], -outward[2]))
        az, el = azimuth_elevation(direction)
        # An exact ±Z look has no azimuth. The inverse returns 0,
        # and that is the industry row: +X on the right. Top and
        # Bottom both keep it, so Front and Top share a horizontal
        # and a pitch from Front reaches Top without a 180° spin.
        # The XY sketch's roll is its own view_up, not this snap.
        out.append(ViewTarget(
            name=_join(faces),
            kind=kind,
            faces=tuple(sorted(faces, key=_rank_key)),
            view_direction=direction,
            up=up_vector(az, el),
            azimuth=az,
            elevation=el,
            anchor=_anchor(faces, kind),
        ))
    return tuple(out)


_TARGETS: tuple[ViewTarget, ...] = _build_targets()
_BY_NAME = {item.name: item for item in _TARGETS}

#: Every snap's azimuth and elevation. Faces are the industry
#: looks; edges and corners are the sum of those faces. Top and
#: Bottom store the clamp, not ±90°.
NAMED_VIEWS: dict[str, tuple[float, float]] = {
    item.name: (float(item.azimuth), snap_elevation(item.elevation))
    for item in _TARGETS
}


def targets() -> tuple[ViewTarget, ...]:
    """The 26 snaps, faces then edges then corners."""
    return _TARGETS


def target_named(name: str) -> Optional[ViewTarget]:
    return _BY_NAME.get(name)


def screen_rect(width: float, height: float) -> ScreenRect:
    """Top-right square inside a 3D view of ``width`` × ``height``."""
    side = float(VIEWCUBE_SIZE_PX)
    margin = float(VIEWCUBE_MARGIN_PX)
    side = min(side, max(0.0, float(width) - margin), max(0.0, float(height) - margin))
    return ScreenRect(
        x=max(0.0, float(width) - side - margin),
        y=min(margin, max(0.0, float(height) - side)),
        w=side,
        h=side,
    )


def intercepts(x: float, y: float, rect: ScreenRect) -> bool:
    """True when the click is inside the cube's screen rect.

    Outside that rect the cube does not take the event. Inside, it
    does — a miss on the padding still belongs to the widget, and it
    does not move the camera.
    """
    return rect.contains(float(x), float(y))


def project_point(point: Sequence[float], azimuth: float, elevation: float,
                  rect: ScreenRect, up=None) -> tuple[float, float]:
    """Project a cube-space point into ``rect`` (y grows downward)."""
    _forward, right, up = _basis(azimuth, elevation, up)
    vx = _dot(point, right) / VIEW_SPAN
    vy = _dot(point, up) / VIEW_SPAN
    x = rect.x + (vx * 0.5 + 0.5) * rect.w
    y = rect.y + (0.5 - vy * 0.5) * rect.h
    return x, y


def _ray(x: float, y: float, azimuth: float, elevation: float,
         rect: ScreenRect, up=None):
    nx = ((float(x) - rect.x) / rect.w) * 2.0 - 1.0
    ny = 1.0 - ((float(y) - rect.y) / rect.h) * 2.0
    vx = nx * VIEW_SPAN
    vy = ny * VIEW_SPAN
    forward, right, up = _basis(azimuth, elevation, up)
    origin = (
        -forward[0] * 6.0 + right[0] * vx + up[0] * vy,
        -forward[1] * 6.0 + right[1] * vx + up[1] * vy,
        -forward[2] * 6.0 + right[2] * vx + up[2] * vy,
    )
    return origin, forward


def _ray_cube(origin: Sequence[float], direction: Sequence[float]
              ) -> Optional[tuple[float, float, float]]:
    """First hit of a ray with the cube ``[-1, 1]³``, or None."""
    tmin = -1e30
    tmax = 1e30
    for i in range(3):
        orig = float(origin[i])
        direc = float(direction[i])
        if abs(direc) < 1e-12:
            if orig < -1.0 or orig > 1.0:
                return None
            continue
        inv = 1.0 / direc
        t1 = (-1.0 - orig) * inv
        t2 = (1.0 - orig) * inv
        if t1 > t2:
            t1, t2 = t2, t1
        tmin = max(tmin, t1)
        tmax = min(tmax, t2)
        if tmin > tmax:
            return None
    if tmax < 0.0:
        return None
    t_hit = tmin if tmin >= 0.0 else tmax
    if t_hit < 0.0:
        return None
    hit = []
    for i in range(3):
        value = float(origin[i]) + t_hit * float(direction[i])
        if abs(abs(value) - 1.0) < 1e-4:
            value = 1.0 if value >= 0.0 else -1.0
        value = max(-1.0, min(1.0, value))
        hit.append(value)
    return (hit[0], hit[1], hit[2])


def _classify(point: Sequence[float], band: Optional[float] = None
              ) -> Optional[str]:
    threshold = _BAND if band is None else float(band)
    extreme = []
    for i in range(3):
        if abs(float(point[i])) >= threshold:
            sign = 1 if float(point[i]) >= 0.0 else -1
            extreme.append((i, sign))
    if len(extreme) >= 3:
        faces = tuple(_AXIS_FACE[(i, sign)] for i, sign in extreme[:3])
        return _join(faces)
    if len(extreme) == 2:
        faces = tuple(_AXIS_FACE[(i, sign)] for i, sign in extreme)
        return _join(faces)
    if not extreme:
        return None
    i, sign = max(extreme, key=lambda item: abs(float(point[item[0]])))
    return _AXIS_FACE[(i, sign)]


def hit_test(x: float, y: float, rect: ScreenRect,
             azimuth: float, elevation: float, up=None) -> Optional[str]:
    """Region under ``(x, y)``, or None when the ray misses the cube.

    ``azimuth`` / ``elevation`` are the orientation the cube is drawn
    in — the camera's, in the running app. ``up`` is the sketch roll
    when one is set. Points outside ``rect`` are not hits.
    """
    if not rect.contains(x, y):
        return None
    origin, direction = _ray(x, y, azimuth, elevation, rect, up)
    hit = _ray_cube(origin, direction)
    if hit is None:
        return None
    return _classify(hit, _band_for_rect(rect))


def facing_name(azimuth: float, elevation: float, up=None) -> Optional[str]:
    """The region at the centre of the cube for this camera.

    A named face view lands on that face. XZ sketch entry puts the
    eye on −Y (Front). ``up`` is the sketch roll when one is set.
    """
    rect = ScreenRect(0.0, 0.0, float(VIEWCUBE_SIZE_PX), float(VIEWCUBE_SIZE_PX))
    return hit_test(
        rect.w * 0.5, rect.h * 0.5, rect,
        float(azimuth), float(elevation), up)


def sample_point(name: str, rect: ScreenRect, *,
                 azimuth: Optional[float] = None,
                 elevation: Optional[float] = None,
                 ) -> tuple[float, float, float, float]:
    """A pixel on ``name`` plus the orientation that presents it.

    The default orientation looks straight at that region, so the
    anchor is the front-most surface along the pick ray.
    """
    item = _BY_NAME[name]
    az = item.azimuth if azimuth is None else float(azimuth)
    el = item.elevation if elevation is None else float(elevation)
    x, y = project_point(item.anchor, az, el, rect)
    return x, y, az, el


def _shortest_azimuth_delta(start_az: float, end_az: float) -> float:
    """Signed shortest turn from ``start_az`` to ``end_az``, in [−180, 180)."""
    return (float(end_az) - float(start_az) + 180.0) % 360.0 - 180.0


def _smoothstep(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def _rotate_about(vec, axis, radians: float) -> tuple[float, float, float]:
    axis = _unit(axis)
    cosine = math.cos(radians)
    sine = math.sin(radians)
    along = _dot(axis, vec)
    crossed = _cross(axis, vec)
    return _unit((
        vec[0] * cosine + crossed[0] * sine + axis[0] * along * (1.0 - cosine),
        vec[1] * cosine + crossed[1] * sine + axis[1] * along * (1.0 - cosine),
        vec[2] * cosine + crossed[2] * sine + axis[2] * along * (1.0 - cosine),
    ))


def _perp_axis(vec) -> tuple[float, float, float]:
    if abs(float(vec[0])) < 0.9:
        return _unit(_cross(vec, (1.0, 0.0, 0.0)))
    return _unit(_cross(vec, (0.0, 1.0, 0.0)))


def _view_dir_perp_axis(a, view_dir):
    """Unit axis: ``view_dir``'s component perpendicular to ``a``."""
    raw = _unit(view_dir)
    axis = (
        raw[0] - a[0] * _dot(raw, a),
        raw[1] - a[1] * _dot(raw, a),
        raw[2] - a[2] * _dot(raw, a),
    )
    if _length(axis) < 1e-6:
        return _perp_axis(a)
    return _unit(axis)


def _slerp(start, end, s: float, view_dir=None) -> tuple[float, float, float]:
    a = _unit(start)
    b = _unit(end)
    cosine = max(-1.0, min(1.0, _dot(a, b)))
    if cosine < -0.9995:
        omega = math.acos(cosine)
        axis = (
            _view_dir_perp_axis(a, view_dir)
            if view_dir is not None else _perp_axis(a)
        )
        if _dot(_cross(a, b), axis) < 0.0:
            axis = (-axis[0], -axis[1], -axis[2])
        return _rotate_about(a, axis, omega * s)
    if cosine > 0.9995:
        return _unit((
            a[0] + (b[0] - a[0]) * s,
            a[1] + (b[1] - a[1]) * s,
            a[2] + (b[2] - a[2]) * s,
        ))
    omega = math.acos(cosine)
    so = math.sin(omega)
    w0 = math.sin((1.0 - s) * omega) / so
    w1 = math.sin(s * omega) / so
    return _unit((
        w0 * a[0] + w1 * b[0],
        w0 * a[1] + w1 * b[1],
        w0 * a[2] + w1 * b[2],
    ))


def named_view_tween(start_az, start_el, end_az, end_el, t):
    """Interpolate one named-view snap.

    Shortest signed azimuth (wrap to [−180, 180)), linear elevation,
    smoothstep on ``t`` clamped to [0, 1]. ``t == 0`` is the start
    pose; ``t == 1`` returns ``end_az``, ``end_el`` exactly — the
    :data:`NAMED_VIEWS` pair when those were passed. Elevation is
    clamped to ±:data:`NAMED_POLE_ELEVATION_DEG`. Screen-up is
    :func:`named_view_up_slerp`; this pair is azimuth and elevation
    only.
    """
    t = float(t)
    start_az = float(start_az)
    start_el = float(start_el)
    end_az = float(end_az)
    end_el = float(end_el)
    if t <= 0.0:
        return start_az, snap_elevation(start_el)
    if t >= 1.0:
        return end_az, end_el
    s = _smoothstep(t)
    az = start_az + _shortest_azimuth_delta(start_az, end_az) * s
    el = snap_elevation(start_el + (end_el - start_el) * s)
    return az, el


def named_view_up_slerp(start_up, end_up, t, view_dir=None):
    """Slerp screen-up with the same smoothstep as :func:`named_view_tween`.

    ``t == 0`` is ``start_up``; ``t == 1`` is ``end_up`` exactly.
    The viewport slarps from the live ``derived_up`` toward the
    named view's world up and clears ``view_up`` only at finish.
    ``view_dir`` is the look used when the ups are exactly opposite.
    """
    t = float(t)
    start = _unit(start_up)
    end = _unit(end_up)
    if t <= 0.0:
        return start
    if t >= 1.0:
        return end
    return _slerp(start, end, _smoothstep(t), view_dir=view_dir)


def named_view_angle_deg(start_az, start_el, end_az, end_el) -> float:
    """Angle between two orbit looks, in degrees."""
    a = view_direction(start_az, start_el)
    b = view_direction(end_az, end_el)
    cosine = max(-1.0, min(1.0, _dot(a, b)))
    return math.degrees(math.acos(cosine))


#: 90° of look or roll change uses :data:`NAMED_VIEW_ANIMATION_MS`.
#: Smaller snaps floor at this; larger ones cap here. ≤1° is instant.
NAMED_VIEW_ANIMATION_MIN_MS = 80
NAMED_VIEW_ANIMATION_MAX_MS = 250
NAMED_VIEW_ANIMATION_REF_DEG = 90.0
NAMED_VIEW_INSTANT_DEG = 1.0


def named_view_roll_deg(start_up, end_up) -> float:
    """Angle between two screen-up vectors, in degrees."""
    a = _unit(start_up)
    b = _unit(end_up)
    cosine = max(-1.0, min(1.0, _dot(a, b)))
    return math.degrees(math.acos(cosine))


def named_view_ref_ms(default_ms=None) -> float:
    """90° duration used by the viewport tween.

    ``KENFORMA_VIEW_ANIM_MS`` overrides *default_ms* (the viewcube
    constant, or a viewport that patched ``NAMED_VIEW_ANIMATION_MS``).
    ``0`` is instant. A missing or non-numeric env value falls through.
    """
    raw = os.environ.get(VIEW_ANIM_MS_ENV)
    if raw is not None and str(raw).strip() != '':
        try:
            return float(raw)
        except (TypeError, ValueError):
            pass
    if default_ms is None:
        default_ms = NAMED_VIEW_ANIMATION_MS
    try:
        return float(default_ms)
    except (TypeError, ValueError):
        return 0.0


def named_view_duration_ms(angle_deg, ref_ms=None, roll_deg=0.0) -> float:
    """Tween length for a look (and optional roll) change.

    Uses ``max(|look|, |roll|)`` so a large up-roll is not a 47°/frame
    rush on a tiny look. ``ref_ms`` is the 90° duration (default
    :data:`NAMED_VIEW_ANIMATION_MS`). ≤1° or a non-positive ref is
    instant (0). Otherwise the result is clamped to 80–250 ms.
    """
    if ref_ms is None:
        ref_ms = NAMED_VIEW_ANIMATION_MS
    try:
        ref = float(ref_ms)
    except (TypeError, ValueError):
        return 0.0
    if ref <= 0.0:
        return 0.0
    try:
        look = abs(float(angle_deg))
    except (TypeError, ValueError):
        look = 0.0
    try:
        roll = abs(float(roll_deg)) if roll_deg is not None else 0.0
    except (TypeError, ValueError):
        roll = 0.0
    angle = max(look, roll)
    if angle <= NAMED_VIEW_INSTANT_DEG:
        return 0.0
    raw = ref * (angle / NAMED_VIEW_ANIMATION_REF_DEG)
    return max(
        float(NAMED_VIEW_ANIMATION_MIN_MS),
        min(float(NAMED_VIEW_ANIMATION_MAX_MS), raw),
    )


def apply_named_view(camera, name: str) -> bool:
    """Write the end pose; animation is the viewport's.

    Distance and target stay put. Top and Bottom write
    :func:`snap_elevation`, not ±90°, so the shader basis stays
    finite. ``view_up`` returns to the unrolled reference — the
    tween slarps up and only this write clears it. A sketch roll
    must not survive the finished snap. Returns whether the write
    landed.
    """
    item = NAMED_VIEWS.get(name)
    if camera is None or item is None:
        return False
    try:
        camera.azimuth = float(item[0])
        camera.elevation = float(item[1])
    except (AttributeError, TypeError, ValueError):
        return False
    # A sketch roll must not survive the jump. Leftover view_up
    # parallel to the new look flips the basis at the pole.
    if hasattr(camera, 'view_up'):
        try:
            camera.view_up = None
        except (AttributeError, TypeError):
            pass
    return True


def apply_click(camera, x: float, y: float, rect: ScreenRect, *,
                azimuth: Optional[float] = None,
                elevation: Optional[float] = None) -> bool:
    """Hit-test and snap. False leaves the camera untouched.

    Outside ``rect`` this returns False and does not read the view
    as a hit. ``azimuth`` / ``elevation`` default to the camera's
    current orientation, which is the orientation the cube is drawn in.
    """
    if not rect.contains(x, y) or camera is None:
        return False
    try:
        az = float(camera.azimuth if azimuth is None else azimuth)
        el = float(camera.elevation if elevation is None else elevation)
    except (AttributeError, TypeError, ValueError):
        return False
    name = hit_test(
        x, y, rect, az, el, getattr(camera, 'view_up', None))
    if name is None:
        return False
    return apply_named_view(camera, name)


def _face_quad(normal: Sequence[float]) -> tuple[tuple[float, float, float], ...]:
    axis = max(range(3), key=lambda i: abs(float(normal[i])))
    others = [i for i in range(3) if i != axis]

    def pt(u: float, v: float) -> tuple[float, float, float]:
        p = [0.0, 0.0, 0.0]
        p[axis] = float(normal[axis])
        p[others[0]] = u
        p[others[1]] = v
        return (p[0], p[1], p[2])

    return (pt(-1.0, -1.0), pt(1.0, -1.0), pt(1.0, 1.0), pt(-1.0, 1.0))


def _slot_span(slot: int, band: float) -> tuple[float, float]:
    if slot < 0:
        return -1.0, -band
    if slot > 0:
        return band, 1.0
    return -band, band


def _face_patch_quads(
    face_name: str, band: float,
) -> tuple[tuple[str, tuple[tuple[float, float, float], ...]], ...]:
    """Nine regions of one face: interior, four edge bands, four corners."""
    normal = _FACE_NORMAL[face_name]
    axis = max(range(3), key=lambda i: abs(float(normal[i])))
    u_axis, v_axis = (i for i in range(3) if i != axis)
    axis_value = float(normal[axis])

    def pt(u: float, v: float) -> tuple[float, float, float]:
        p = [0.0, 0.0, 0.0]
        p[axis] = axis_value
        p[u_axis] = u
        p[v_axis] = v
        return (p[0], p[1], p[2])

    patches = []
    for u_slot in (-1, 0, 1):
        for v_slot in (-1, 0, 1):
            faces = [face_name]
            if u_slot:
                faces.append(_AXIS_FACE[(u_axis, u_slot)])
            if v_slot:
                faces.append(_AXIS_FACE[(v_axis, v_slot)])
            u0, u1 = _slot_span(u_slot, band)
            v0, v1 = _slot_span(v_slot, band)
            patches.append((
                _join(faces),
                (pt(u0, v0), pt(u1, v0), pt(u1, v1), pt(u0, v1)),
            ))
    return tuple(patches)


def _qt_modules():
    try:
        from PyQt6 import QtCore, QtGui, QtWidgets
    except ImportError:
        return None
    return QtCore, QtGui, QtWidgets


_QT = _qt_modules()

if _QT is not None:
    _QtCore, _QtGui, _QtWidgets = _QT

    class ViewCubeWidget(_QtWidgets.QWidget):
        """Corner cube. Left-click a region to request that snap.

        Painted with ``QPainter``. No GL context. The viewport overlay
        owns the widget; geometry is the tool rect on that layer.
        """

        view_requested = _QtCore.pyqtSignal(str)

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setObjectName('viewCube')
            self.setFocusPolicy(_QtCore.Qt.FocusPolicy.NoFocus)
            self.setMouseTracking(True)
            self.setToolTip(
                'Click a face, edge, or corner to snap the view.')
            self.setAttribute(
                _QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAutoFillBackground(False)
            self._hover: Optional[str] = None
            # Last pointer position over the cube, so a camera move
            # (snap, orbit, numpad view) re-reads what is under it.
            self._hover_pos: Optional[tuple[float, float]] = None

        def _orientation(self) -> tuple[float, float]:
            camera = self._camera()
            if camera is None:
                return home_angles()
            try:
                return float(camera.azimuth), float(camera.elevation)
            except (AttributeError, TypeError, ValueError):
                return home_angles()

        def _camera(self):
            """The viewport's camera, walking up from the overlay."""
            widget = self.parent()
            seen = 0
            while widget is not None and seen < 8:
                gl = getattr(widget, '_gl_widget', None)
                if gl is not None:
                    return getattr(gl, '_camera', None)
                parent = getattr(widget, 'parent', None)
                widget = parent() if callable(parent) else None
                seen += 1
            return None

        def _local_rect(self) -> ScreenRect:
            return ScreenRect(0.0, 0.0, float(self.width()), float(self.height()))

        def _view_up(self):
            camera = self._camera()
            if camera is None:
                return None
            return getattr(camera, 'view_up', None)

        def _hit(self, x: float, y: float) -> Optional[str]:
            az, el = self._orientation()
            return hit_test(x, y, self._local_rect(), az, el, self._view_up())

        def mouseMoveEvent(self, event):
            try:
                x = float(event.position().x())
                y = float(event.position().y())
                self._hover_pos = (x, y)
                name = self._hit(x, y)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                name = None
            if name != self._hover:
                self._hover = name
                self.update()
            self._show_cursor_for(name)

        def _show_cursor_for(self, name) -> None:
            """Pointing hand over a face, edge or corner; arrow elsewhere."""
            cursor = (_QtCore.Qt.CursorShape.PointingHandCursor if name
                      else _QtCore.Qt.CursorShape.ArrowCursor)
            if self.cursor().shape() != cursor:
                self.setCursor(cursor)

        def _clear_hover(self) -> None:
            self._hover = None
            self._hover_pos = None
            self.unsetCursor()

        def leaveEvent(self, _event):
            self._clear_hover()
            self.update()

        def hideEvent(self, event):
            # A hide without a Leave (offscreen, or a programmatic hide)
            # must not let a later paint re-highlight the old spot.
            self._clear_hover()
            super().hideEvent(event)

        def changeEvent(self, event):
            super().changeEvent(event)
            try:
                disabled = (event.type() == _QtCore.QEvent.Type.EnabledChange
                            and not self.isEnabled())
            except RuntimeError:
                return
            if disabled:
                self._clear_hover()
                self.update()

        def mousePressEvent(self, event):
            try:
                button = event.button()
                x = float(event.position().x())
                y = float(event.position().y())
            except (AttributeError, RuntimeError, TypeError, ValueError):
                return
            if button != _QtCore.Qt.MouseButton.LeftButton:
                return
            name = self._hit(x, y)
            if name is not None:
                self.view_requested.emit(name)
            event.accept()

        def _sync_hover(self) -> None:
            """Highlight what is under the pointer for the cube as drawn now."""
            if self._hover_pos is None:
                return
            try:
                self._hover = self._hit(*self._hover_pos)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                self._hover = None
            # A snap can move the cube out from under a resting pointer;
            # the cursor follows the highlight, as on a mouse move.
            self._show_cursor_for(self._hover)

        def paintEvent(self, _event):
            self._sync_hover()
            painter = _QtGui.QPainter(self)
            painter.setRenderHint(
                _QtGui.QPainter.RenderHint.Antialiasing, True)
            rect = self._local_rect()
            if rect.w < 8.0 or rect.h < 8.0:
                painter.end()
                return
            painter.setPen(_QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(_QtGui.QColor(24, 24, 37, 170))
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
            az, el = self._orientation()
            roll = self._view_up()
            forward, _right, _up = _basis(az, el, roll)
            faces = []
            for name, normal in _FACE_NORMAL.items():
                quad = _face_quad(normal)
                faces.append((
                    _dot(normal, forward),
                    name,
                    normal,
                    quad,
                ))
            faces.sort(key=lambda item: item[0], reverse=True)
            hover = self._hover
            band = _band_for_rect(rect)
            label_font = painter.font()
            label_font.setPixelSize(max(9, int(rect.w * 0.09)))
            painter.setFont(label_font)
            for depth, name, normal, quad in faces:
                polygon = _QtGui.QPolygonF([
                    _QtCore.QPointF(*project_point(p, az, el, rect, roll))
                    for p in quad
                ])
                facing = depth < -0.05
                if facing:
                    color = _QtGui.QColor('#45475a')
                else:
                    color = _QtGui.QColor('#181825')
                painter.setPen(_QtGui.QPen(_QtGui.QColor('#cdd6f4'), 1.0))
                painter.setBrush(color)
                painter.drawPolygon(polygon)
                if facing and hover:
                    for patch_name, patch in _face_patch_quads(name, band):
                        if patch_name != hover:
                            continue
                        highlight = _QtGui.QPolygonF([
                            _QtCore.QPointF(
                                *project_point(p, az, el, rect, roll))
                            for p in patch
                        ])
                        painter.setPen(_QtCore.Qt.PenStyle.NoPen)
                        painter.setBrush(_QtGui.QColor('#89b4fa'))
                        painter.drawPolygon(highlight)
                if facing and depth < -0.35:
                    cx, cy = project_point(normal, az, el, rect, roll)
                    painter.setPen(_QtGui.QColor('#cdd6f4'))
                    painter.drawText(
                        _QtCore.QRectF(cx - 28, cy - 8, 56, 16),
                        int(_QtCore.Qt.AlignmentFlag.AlignCenter),
                        _LABEL[name],
                    )
            painter.end()

else:  # pragma: no cover - the sandbox and the app both have PyQt6
    class ViewCubeWidget:  # type: ignore[no-redef]
        def __init__(self, *_args, **_kwargs):
            raise ImportError(
                'PyQt6 is required to show the ViewCube widget')


__all__ = (
    'ISO_HINT',
    'ISO_LABEL',
    'ISO_SNAP',
    'MIN_HIT_PX',
    'NAMED_POLE_ELEVATION_DEG',
    'NAMED_VIEW_ANIMATION_MS',
    'NAMED_VIEW_ANIMATION_MIN_MS',
    'NAMED_VIEW_ANIMATION_MAX_MS',
    'VIEW_ANIM_MS_ENV',
    'NAMED_VIEWS',
    'NAMED_VIEW_NUMPAD',
    'NAMED_VIEW_SNAPS',
    'ScreenRect',
    'VIEWCUBE_MARGIN_PX',
    'VIEWCUBE_SIZE_PX',
    'VIEW_LABEL',
    'VIEW_SPAN',
    'ViewCubeWidget',
    'ViewTarget',
    'apply_click',
    'apply_named_view',
    'facing_name',
    'hit_test',
    'home_angles',
    'is_named_pole_elevation',
    'intercepts',
    'named_view_action_attr',
    'named_view_palette_key',
    'named_view_angle_deg',
    'named_view_duration_ms',
    'named_view_ref_ms',
    'named_view_roll_deg',
    'named_view_tooltip',
    'named_view_tween',
    'named_view_up_slerp',
    'project_point',
    'sample_point',
    'screen_rect',
    'snap_elevation',
    'target_named',
    'targets',
    'up_vector',
    'view_direction',
)
