"""
kenforma.ui.gl.camera
=====================
Orbit camera used by the GL viewport.

A Z-up turntable. Azimuth turns about world +Z and elevation about
the screen horizontal, positive toward +Z, clamped just short of
±90°. Distance controls dolly; target is the focus point. The
viewport calls position() each frame to compute the eye. Screen-up
comes from those two angles. A sketch may set ``view_up`` to its
entry v; free orbit does not keep a stored roll.

Kept as a standalone module so it can be reused by other viewers (e.g.
the sketch overlay) without dragging in PyOpenGL or PyQt.
"""

from __future__ import annotations

import math

import numpy as np


#: File → New, and an empty assembly. Not the sample-bracket target
#: the constructor still starts on — that leftover is only the pose
#: before a document has loaded.
EMPTY_DOCUMENT_TARGET = (0.05, 0.05, 0.02)
EMPTY_DOCUMENT_DISTANCE = 0.3

#: Far clip, metres. Fit and zoom-out share it, so framing a large
#: assembly cannot leave the camera where the next scroll snaps it.
DISTANCE_MAX_M = 20.0

#: Fit's near clip, metres. A home pose a fraction of a millimetre
#: from the part is not a useful reset, so Fit keeps the historical
#: 10 mm floor. Zoom does not: see ``ZOOM_DISTANCE_MIN_M``.
FIT_DISTANCE_MIN_M = 0.01

#: Zoom's near clip, metres (0.1 mm). The old floor was the Fit clip
#: above. Once a surface sat between that floor and the orbit target,
#: the next notch parked the eye inside the solid. 0.1 mm is close
#: enough to read sub-millimetre detail, and it is the same order as
#: the march near distance unit R adds.
ZOOM_DISTANCE_MIN_M = 1e-4

#: One wheel notch scales the remaining gap by ``1 - this``. A
#: trackpad or pixel-delta event uses the same base raised to its
#: fractional delta, so eight 1/8-notch events match one full notch.
#: Empty space (no hit) applies that factor to the target distance,
#: which is one notch of the historical ``distance * 0.9``.
ZOOM_NOTCH_FRACTION = 0.1

#: Historical per-event cap: close at most half the remaining gap.
#: The step is now ``(1 - ZOOM_NOTCH_FRACTION) ** delta`` of that gap,
#: and ``delta`` is clamped to three notches, so one event closes at
#: most 27%. The name stays so #2598's source pins still find it.
ZOOM_GAP_FRACTION = 0.5

#: Largest |delta| ``OrbitCamera.zoom`` will honour in one call.
#: A single ``angleDelta`` of 1200 used to be ten notches and halved
#: the remaining gap. Three notches is 1.37×, still a fast flick.
_ZOOM_DELTA_CLAMP = 3.0

#: Orbit collision (temporary standoff). The stored radius is never
#: written; the eye starts this fraction of it past the target.
_ORBIT_RAY_START_EPS_REL = 1e-4
#: Clearance in front of a true-surface hit: 2% of t, floor 0.1 mm.
_ORBIT_CLEARANCE_REL = 0.02
#: One orbit() call shortens the displayed radius by at most half.
_ORBIT_MAX_SHRINK = 0.5
#: Each clear orbit() call closes this fraction of the gap back to
#: the stored radius.
_ORBIT_EASE_OUT = 0.25
#: Gap below this fraction of the stored radius snaps exactly to it.
_ORBIT_SNAP_REL = 1e-4


def _look_basis(camera):
    """(forward, right, up) for the picture — same handedness as box-select.

    Forward is eye → target. Up is :meth:`OrbitCamera.derived_up` when
    that is usable, otherwise world +Z, then +Y, then +X. Distance
    does not change the axes, only the eye along the look.
    """
    try:
        eye = camera._eye_f64()
        target = np.asarray(camera.target, dtype=np.float64)
    except (AttributeError, TypeError, ValueError):
        return None
    fwd = np.asarray(target, dtype=np.float64) - np.asarray(eye, dtype=np.float64)
    n = float(np.linalg.norm(fwd))
    if n <= 1e-12 or not math.isfinite(n):
        return None
    fwd = fwd / n
    try:
        reference = np.asarray(camera.derived_up(), dtype=np.float64)
    except (AttributeError, TypeError, ValueError):
        reference = None
    if (reference is None or reference.size != 3
            or not np.all(np.isfinite(reference))
            or float(np.linalg.norm(reference)) < 1e-12):
        reference = np.array((0.0, 0.0, 1.0), dtype=np.float64)
    right = np.cross(fwd, reference)
    rn = float(np.linalg.norm(right))
    if rn < 1e-9:
        right = np.cross(fwd, np.array((0.0, 1.0, 0.0), dtype=np.float64))
        rn = float(np.linalg.norm(right))
        if rn < 1e-9:
            right = np.cross(fwd, np.array((1.0, 0.0, 0.0), dtype=np.float64))
            rn = float(np.linalg.norm(right))
    if rn < 1e-9 or not math.isfinite(rn):
        return None
    right = right / rn
    up_axis = np.cross(right, fwd)
    return fwd, right, up_axis


def fit_distance_for_viewport(
        camera, bbox_min, bbox_max, width, height) -> float | None:
    """Metres from the box centre that keep every corner on screen.

    The historical ``span * margin`` fit ignores widget size. A
    portrait viewport (QA1 #3284: 692×818 with the editor open) then
    lets a pad spill left and right: vertical FOV is 45°, so a
    narrower width is a tighter horizontal frustum.

    ``width`` / ``height`` are the live widget pixels — after the
    editor pane has taken its space, not the window. None when the
    size or box is unusable. The orbit and FOV stay; only distance
    is returned. GPU reviews this camera math.
    """
    try:
        w = float(width)
        h = float(height)
        lo = np.asarray(bbox_min, dtype=np.float64).reshape(3)
        hi = np.asarray(bbox_max, dtype=np.float64).reshape(3)
        fov = float(getattr(camera, 'fov', 45.0))
    except (AttributeError, TypeError, ValueError):
        return None
    if w <= 0.0 or h <= 0.0 or not math.isfinite(w) or not math.isfinite(h):
        return None
    if not np.all(np.isfinite(lo)) or not np.all(np.isfinite(hi)):
        return None
    k = math.tan(math.radians(fov) / 2.0)
    if k <= 0.0 or not math.isfinite(k):
        return None
    basis = _look_basis(camera)
    if basis is None:
        return None
    fwd, right, up_axis = basis
    centre = (lo + hi) * 0.5
    aspect = w / h
    needed = 0.0
    for ix in (float(lo[0]), float(hi[0])):
        for iy in (float(lo[1]), float(hi[1])):
            for iz in (float(lo[2]), float(hi[2])):
                offset = np.array((ix, iy, iz), dtype=np.float64) - centre
                x = abs(float(np.dot(offset, right)))
                y = abs(float(np.dot(offset, up_axis)))
                z_along = float(np.dot(offset, fwd))
                horiz = 2.0 * x / (aspect * k) - z_along
                vert = 2.0 * y / k - z_along
                if math.isfinite(horiz):
                    needed = max(needed, horiz)
                if math.isfinite(vert):
                    needed = max(needed, vert)
    if not math.isfinite(needed) or needed <= 0.0:
        return None
    return float(needed)


def frame_in_viewport(camera, bbox_min, bbox_max, width, height) -> bool:
    """Raise ``camera.distance`` so the AABB projects inside width×height.

    Target and orbit stay. Returns True when a larger distance was
    written. A span-margin fit that already frames is left alone.
    """
    if camera is None:
        return False
    needed = fit_distance_for_viewport(
        camera, bbox_min, bbox_max, width, height)
    if needed is None:
        return False
    try:
        current = float(camera.distance)
    except (AttributeError, TypeError, ValueError):
        return False
    raised = max(current, needed)
    clipped = float(np.clip(raised, FIT_DISTANCE_MIN_M, DISTANCE_MAX_M))
    if not math.isfinite(clipped):
        return False
    if clipped <= current:
        return False
    camera.distance = clipped
    return True


def _free_elevation(current: float, delta: float) -> float:
    """Elevation after one free-orbit step.

    The turntable stops just short of ±90°. Inside ±89° a step that
    would pass the clamp lands on it and holds. Named Top and Bottom
    already sit at ±89.9°, past that clamp: a further push outward,
    and a pure yaw, leave the elevation where it is. A step back
    toward the equator is applied in full, including the tenth of a
    degree between 89.9° and 89°, so that gap is not a dead zone.
    """
    if not math.isfinite(current):
        return 0.0
    if not math.isfinite(delta):
        return float(current)
    limit = 89.0
    proposed = float(current) + float(delta)
    if current >= limit and delta >= 0.0:
        return float(current)
    if current <= -limit and delta <= 0.0:
        return float(current)
    if current > limit:
        return max(proposed, -limit)
    if current < -limit:
        return min(proposed, limit)
    return float(np.clip(proposed, -limit, limit))


def _pitch_before_pole(look, screen_up, pole_axis, requested_deg: float) -> float:
    """Largest share of ``requested_deg`` that stays 89° off ``pole_axis``.

    Pitch rotates the look about screen-right. With ``screen_up`` equal
    to that right crossed with the look, the component along the pole
    is ``s cos θ + c sin θ``. Yaw is not passed through here. A step
    that would pass ±89° from the plane perpendicular to the pole stops
    on that plane and holds; a step back toward the plane is applied.
    """
    if not math.isfinite(requested_deg) or abs(requested_deg) < 1e-12:
        return 0.0
    pole = np.asarray(pole_axis, dtype=np.float64).reshape(3)
    length = float(np.linalg.norm(pole))
    if length < 1e-12 or not np.all(np.isfinite(pole)):
        return float(requested_deg)
    pole = pole / length
    s = float(np.dot(look, pole))
    c = float(np.dot(screen_up, pole))
    if not math.isfinite(s) or not math.isfinite(c):
        return 0.0
    sine_limit = math.sin(math.radians(89.0))
    radius = math.hypot(s, c)
    if radius <= sine_limit + 1e-12:
        return float(requested_deg)
    arc = math.asin(max(-1.0, min(1.0, sine_limit / radius)))
    phi0 = math.atan2(s, c)
    theta = math.radians(float(requested_deg))
    k = int(round(phi0 / math.pi))
    lo = k * math.pi - arc
    hi = k * math.pi + arc
    if phi0 < lo - 1e-8 or phi0 > hi + 1e-8:
        if theta > 0.0 and phi0 < lo:
            delta = lo - phi0
        elif theta < 0.0 and phi0 > hi:
            delta = hi - phi0
        else:
            return 0.0
    elif theta > 0.0:
        delta = hi - phi0
    else:
        delta = lo - phi0
    if abs(delta) <= 1e-12:
        return 0.0
    if abs(theta) <= abs(delta) + 1e-12:
        return float(requested_deg)
    return math.degrees(delta)


def _rodrigues(vector, axis, radians: float) -> np.ndarray:
    """Rotate ``vector`` about ``axis`` by ``radians``."""
    axis = np.asarray(axis, dtype=np.float64)
    length = float(np.linalg.norm(axis))
    if length < 1e-12 or not math.isfinite(radians):
        return np.asarray(vector, dtype=np.float64)
    axis = axis / length
    vector = np.asarray(vector, dtype=np.float64)
    cosine = math.cos(radians)
    sine = math.sin(radians)
    return (vector * cosine
            + np.cross(axis, vector) * sine
            + axis * float(np.dot(axis, vector)) * (1.0 - cosine))


def screen_up(camera):
    """Screen up for the picture, the pick, and the Move triad.

    A real orbit camera returns :meth:`OrbitCamera.derived_up`.
    Anything else returns its ``view_up``, or None so the basis
    default (world +Z) applies. The manipulator projection reads
    this same value. This does not change how the orbit camera
    itself turns.
    """
    derived = getattr(camera, 'derived_up', None)
    if callable(derived):
        try:
            return derived()
        except (AttributeError, TypeError, ValueError):
            return None
    return getattr(camera, 'view_up', None)


class OrbitCamera:
    """Spherical-coordinate orbit camera."""

    def __init__(self):
        from kenforma.ui.viewcube import home_angles

        azimuth, elevation = home_angles()
        self.azimuth = float(azimuth)
        self.elevation = float(elevation)
        self.collision_scene = None
        self._standoff = None
        self._standoff_overrides = 0
        self._distance = 0.35    # metres from target
        self.target = np.array([0.076, 0.05, 0.003])  # bracket centre
        self.fov = 45.0
        # None derives screen-up from azimuth and elevation (world +Z).
        # A sketch sets this to the frame's entry v. Pitch turns the
        # stored vector and leaves ``_roll_axis`` on that entry v.
        self._view_up = None
        self._roll_axis = None
        self._pre_park_target = None
        self._pre_park_distance = None

    @property
    def distance(self) -> float:
        return self._distance

    @distance.setter
    def distance(self, value) -> None:
        self._distance = float(value)
        self._standoff = None

    def displayed_distance(self) -> float:
        """Radius used to place the eye. The stored orbit radius is
        ``distance``; a temporary standoff, when set, is in front of
        the first true surface and is never written back to it."""
        if self._standoff is not None:
            return float(self._standoff)
        return float(self._distance)

    @property
    def view_up(self):
        return self._view_up

    @view_up.setter
    def view_up(self, value):
        if value is None:
            self._view_up = None
            self._roll_axis = None
            return
        vector = np.asarray(value, dtype=np.float64).reshape(-1)
        if vector.size != 3 or not np.all(np.isfinite(vector)):
            self._view_up = None
            self._roll_axis = None
            return
        length = float(np.linalg.norm(vector))
        if length < 1e-12:
            self._view_up = None
            self._roll_axis = None
            return
        unit = vector / length
        stored = (float(unit[0]), float(unit[1]), float(unit[2]))
        self._view_up = stored
        self._roll_axis = stored

    def derived_up(self) -> tuple[float, float, float]:
        """Screen up the picture, the cube, and the shader share.

        A sketch roll is ``view_up``. Free orbit derives it from
        azimuth and elevation with world +Z as the reference.
        """
        if self._view_up is not None:
            return self._view_up
        from kenforma.ui.viewcube import up_vector

        return up_vector(self.azimuth, self.elevation)

    def frame_empty_document(self):
        """Look near the origin on the Z-up iso, far enough for the grid.

        The numbers are the ones ``load_part`` already used when a
        part's box is below the fit floor (File → New). An empty
        assembly used to leave the sample-bracket target above.
        Launch, File → New, and Home share the iso angles.

        The distance sits inside zoom's near and far clips, and
        the eye is not the target, so the shader's
        ``normalize(uCamTarget - uCamPos)`` is not NaN.
        """
        from kenforma.ui.viewcube import home_angles

        azimuth, elevation = home_angles()
        self.azimuth = float(azimuth)
        self.elevation = float(elevation)
        self.view_up = None
        self.target = np.array(EMPTY_DOCUMENT_TARGET, dtype=np.float64)
        self.distance = float(EMPTY_DOCUMENT_DISTANCE)
        self._clear_pre_park()
        return self

    def _eye_f64(self) -> np.ndarray:
        """Eye in float64. ``position`` narrows this for the shader.

        One formula: zoom reconstructs the eye from azimuth, elevation
        and distance, and a second copy would drift off the ray.
        Azimuth 0, elevation 0 sits on −Y. That pose is named Front
        (industry view: seen from −Y, +X to the right, +Z up). The
        horizontal is the 2026-09-07 sheet eye rotated 180° about +Z.
        """
        az = math.radians(self.azimuth)
        el = math.radians(self.elevation)
        dist = float(self.displayed_distance())
        return np.array([
            self.target[0] - dist * math.cos(el) * math.sin(az),
            self.target[1] - dist * math.cos(el) * math.cos(az),
            self.target[2] + dist * math.sin(el),
        ], dtype=np.float64)

    def position(self) -> np.ndarray:
        return self._eye_f64().astype(np.float32)

    def _eye_dir_f64(self) -> np.ndarray:
        """Unit target → eye at the current azimuth / elevation."""
        az = math.radians(self.azimuth)
        el = math.radians(self.elevation)
        u = np.array([
            -math.cos(el) * math.sin(az),
            -math.cos(el) * math.cos(az),
            math.sin(el),
        ], dtype=np.float64)
        n = float(np.linalg.norm(u))
        if n < 1e-15 or not math.isfinite(n):
            return u
        return u / n

    def orbit(self, daz: float, del_: float, *, scene=None):
        """Turn about world +Z, including when a sketch roll is set.

        ``view_up`` None adds the increments. Azimuth is unlimited.
        Elevation clamps to ±89° and holds there: a further drag
        toward the pole does not move, and a drag back toward the
        equator does. A named Top or Bottom already past that clamp
        is not pulled back by a yaw or by a push further out.
        A sketch roll yaws about world +Z with no clamp, and pitches
        about screen-right, stopping 89° from the plane perpendicular
        to the entry v. The stored ``view_up`` and ``_roll_axis`` yaw
        with the eye: they are world-space vectors, so a +Z turn
        that left them fixed would put look parallel to up at a
        rolled Front. Screen-up yaw at a rolled Top would tumble
        the eye onto the horizon.

        ``scene`` (or ``collision_scene``) is an optional world-space
        SDF. The stored radius is never written; a temporary standoff
        holds the eye in front of the first true surface.
        """
        saved_az = self.azimuth
        saved_el = self.elevation
        saved_up = self._view_up
        saved_roll = self._roll_axis
        if self._view_up is None:
            self.azimuth = (self.azimuth + daz) % 360.0
            self.elevation = _free_elevation(self.elevation, del_)
        else:
            self._orbit_about_view_up(daz, del_)
        scene = scene or self.collision_scene
        if scene is None:
            return
        self._update_standoff(
            scene, saved_az, saved_el, saved_up, saved_roll)

    def _orbit_clearance(self, t: float) -> float:
        return max(float(ZOOM_DISTANCE_MIN_M),
                   float(_ORBIT_CLEARANCE_REL) * float(t))

    def _update_standoff(self, scene, saved_az, saved_el,
                         saved_up, saved_roll) -> None:
        """Temporary displayed radius. Never writes the stored distance."""
        stored = float(self.distance)
        if not math.isfinite(stored) or stored <= 0.0:
            return
        u = self._eye_dir_f64()
        n = float(np.linalg.norm(u))
        if n < 1e-15 or not math.isfinite(n):
            return
        target = np.asarray(self.target, dtype=np.float64).reshape(3)
        t_start = max(1e-6, float(_ORBIT_RAY_START_EPS_REL) * stored)
        hit = scene.cast(
            target, u, t_max=DISTANCE_MAX_M, t_start=t_start)

        if hit.start_inside and (hit.t_exit is None or stored <= hit.t_exit):
            if hit.exhausted or hit.t_exit is None:
                required = stored
            else:
                required = hit.t_exit + self._orbit_clearance(hit.t_exit)
        elif (hit.t_entry is not None
              and hit.t_entry < stored + self._orbit_clearance(stored)):
            t_exit = 0.0 if hit.t_exit is None else float(hit.t_exit)
            required = hit.t_entry - self._orbit_clearance(hit.t_entry)
            if required <= t_exit + float(ZOOM_DISTANCE_MIN_M):
                required = 0.5 * (t_exit + float(hit.t_entry))
        elif getattr(hit, 'capped', False):
            # Cap is not a clear ray. Hold the previous standoff rather
            # than easing toward stored through an unresolved solid.
            if hit.start_inside and hit.t_exit is None:
                self.azimuth = saved_az
                self.elevation = saved_el
                self._view_up = saved_up
                self._roll_axis = saved_roll
            return
        else:
            required = stored

        if required < float(ZOOM_DISTANCE_MIN_M):
            self.azimuth = saved_az
            self.elevation = saved_el
            self._view_up = saved_up
            self._roll_axis = saved_roll
            return

        prev = float(self.displayed_distance())
        if required < prev:
            cand = max(required, prev * (1.0 - float(_ORBIT_MAX_SHRINK)))
        elif required == stored:
            cand = prev + float(_ORBIT_EASE_OUT) * (stored - prev)
            if abs(stored - cand) < float(_ORBIT_SNAP_REL) * stored:
                cand = stored
        else:
            cand = required

        eye = target + cand * u
        d_eye = scene.field(eye.reshape(1, 3)).reshape(-1)
        if float(d_eye[0]) <= 0.0:
            cand = required
            self._standoff_overrides += 1

        if cand == stored:
            self._standoff = None
        else:
            self._standoff = float(cand)

    def _orbit_about_view_up(self, daz: float, del_: float) -> None:
        from kenforma.gpu.view_basis import pole_safe_basis
        from kenforma.ui.viewcube import NAMED_POLE_ELEVATION_DEG, azimuth_elevation

        if abs(float(daz)) < 1e-15 and abs(float(del_)) < 1e-15:
            return
        eye = self._eye_f64()
        target = np.asarray(self.target, dtype=np.float64)
        # Yaw about world +Z so a rolled orbit stays Z-up. Positive
        # azimuth moves the unrolled eye toward −X. A right-handed
        # turn about +Z moves it toward +X, so yaw uses -daz. Yaw
        # is never clamped. view_up and _roll_axis are world-space,
        # so they take the same turn; otherwise look and up go
        # parallel at a rolled Front and a rolled Top does not spin.
        world_z = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        yaw = math.radians(-float(daz))
        offset = _rodrigues(eye - target, world_z, yaw)
        yawed_eye = target + offset
        view_up = _rodrigues(
            np.asarray(self._view_up, dtype=np.float64), world_z, yaw)
        if self._roll_axis is not None:
            roll_axis = _rodrigues(
                np.asarray(self._roll_axis, dtype=np.float64), world_z, yaw)
        else:
            roll_axis = view_up
        _forward, right, screen_up = pole_safe_basis(
            yawed_eye, target, view_up)
        axis = np.asarray(right, dtype=np.float64)
        look = target - yawed_eye
        look_length = float(np.linalg.norm(look))
        if look_length < 1e-12:
            return
        look = look / look_length
        # A positive ``del_`` is a downward drag and moves the eye
        # toward screen-up. Right-handed pitch about screen-right
        # moves it the other way, so the angle is -del_.
        requested = -float(del_)
        applied = _pitch_before_pole(look, screen_up, roll_axis, requested)
        offset = _rodrigues(offset, axis, math.radians(applied))
        new_up = _rodrigues(view_up, axis, math.radians(applied))
        direction = -offset
        az, el = azimuth_elevation(direction)
        limit = float(NAMED_POLE_ELEVATION_DEG)
        if el > limit:
            el = limit
        elif el < -limit:
            el = -limit
        self.azimuth = float(az) % 360.0
        self.elevation = float(el)
        length = float(np.linalg.norm(new_up))
        if length > 1e-12 and np.all(np.isfinite(new_up)):
            new_up = new_up / length
            # Pitch turns the picture. It must not move the entry pole.
            # The pole already yawed above; store that world-space axis.
            self._view_up = (
                float(new_up[0]), float(new_up[1]), float(new_up[2]))
            roll_length = float(np.linalg.norm(roll_axis))
            if roll_length > 1e-12 and np.all(np.isfinite(roll_axis)):
                roll_axis = roll_axis / roll_length
                self._roll_axis = (
                    float(roll_axis[0]),
                    float(roll_axis[1]),
                    float(roll_axis[2]),
                )

    def pan(self, dx: float, dy: float):
        """Slide the target in the screen plane.

        Right and up are the rendered screen axes, including at named
        Top, where world +Z is the look. A vertical drag moves the
        target and does not change the distance. A sketch roll uses
        the same screen right and screen up as the picture.
        """
        right, up = self._pan_axes()
        scale = self.displayed_distance() * 0.001
        self.target += right * (dx * scale) + up * (-dy * scale)

    def _pan_axes(self):
        from kenforma.gpu.view_basis import pole_safe_basis

        _forward, right, up = pole_safe_basis(
            self._eye_f64(),
            np.asarray(self.target, dtype=np.float64),
            self.derived_up(),
        )
        return right.astype(np.float32), up.astype(np.float32)

    def _usable_anchor(self, anchor, eye: np.ndarray):
        """A hit in front of the eye, or None.

        None is the empty-space dolly: zoom toward the current target.
        A hit behind the eye, on the eye, or non-finite is the same
        miss — the wheel must not pull the camera backwards.
        """
        if anchor is None:
            return None
        try:
            point = np.asarray(anchor, dtype=np.float64).reshape(3)
        except (TypeError, ValueError):
            return None
        if not np.all(np.isfinite(point)):
            return None
        rel = point - eye
        gap = float(np.linalg.norm(rel))
        # A hit on the eye is not a surface to approach.
        if not math.isfinite(gap) or gap <= 1e-12:
            return None
        forward = np.asarray(self.target, dtype=np.float64) - eye
        if float(np.dot(rel, forward)) <= 0.0:
            return None
        return point

    def _dolly_about(self, anchor, factor: float) -> None:
        """Scale the eye and the target about ``anchor`` by ``factor``.

        ``factor < 1`` moves toward the anchor, ``factor > 1`` away.
        The view direction is unchanged, so a world point at the
        anchor stays on the same pixel. ``anchor`` None is the target,
        which then does not move — the historical empty-space dolly.
        Orbit angles are left alone; the next ``position()`` rebuilds
        the eye from them.
        """
        factor = float(factor)
        if not math.isfinite(factor) or factor <= 0.0:
            return
        # No hit: scale the radius and leave the target. A vector
        # rebuild is not bit-identical to ``distance * factor``, and
        # the historical notch is that multiply.
        if anchor is None:
            self.distance = float(self.distance) * factor
            return
        eye = self._eye_f64()
        target = np.asarray(self.target, dtype=np.float64)
        anchor = np.asarray(anchor, dtype=np.float64).reshape(3)
        new_target = anchor + (target - anchor) * factor
        new_eye = anchor + (eye - anchor) * factor
        dist = float(np.linalg.norm(new_eye - new_target))
        if not math.isfinite(dist) or dist <= 0.0:
            return
        if not np.all(np.isfinite(new_target)):
            return
        try:
            self.target[...] = new_target
        except (TypeError, ValueError):
            self.target = np.array(new_target, dtype=np.float64)
        self.distance = dist

    def _keep_pivot_in_front_of_hit(self, hit) -> bool:
        """Slide the target along the look so it is no deeper than ``hit``.

        The eye and the view direction stay; only the orbit pivot
        moves. A target already at or in front of the hit is left
        alone. The first zoom onto a near surface therefore parks the
        pivot at that surface's depth — standard CAD behaviour — so
        a later orbit cannot start from inside the solid.

        Returns True when the pivot moved.
        """
        try:
            hit = np.asarray(hit, dtype=np.float64).reshape(3)
        except (TypeError, ValueError):
            return False
        if not np.all(np.isfinite(hit)):
            return False
        eye = self._eye_f64()
        target = np.asarray(self.target, dtype=np.float64)
        fwd = target - eye
        dist = float(np.linalg.norm(fwd))
        if dist <= 1e-12 or not math.isfinite(dist):
            return False
        fwd = fwd / dist
        hit_depth = float(np.dot(hit - eye, fwd))
        if not math.isfinite(hit_depth) or hit_depth <= 0.0:
            return False
        if dist <= hit_depth:
            return False
        new_target = eye + fwd * hit_depth
        if not np.all(np.isfinite(new_target)):
            return False
        try:
            self.target[...] = new_target
        except (TypeError, ValueError):
            self.target = np.array(new_target, dtype=np.float64)
        self.distance = float(hit_depth)
        return True

    def _store_pre_park(self, target, distance) -> None:
        """Remember the pivot from before the first park, once."""
        if getattr(self, '_pre_park_target', None) is not None:
            return
        try:
            stored = np.asarray(target, dtype=np.float64).reshape(3)
        except (TypeError, ValueError):
            return
        if not np.all(np.isfinite(stored)):
            return
        try:
            dist = float(distance)
        except (TypeError, ValueError):
            return
        if not math.isfinite(dist) or dist <= 0.0:
            return
        self._pre_park_target = stored.copy()
        self._pre_park_distance = dist

    def _clear_pre_park(self) -> None:
        self._pre_park_target = None
        self._pre_park_distance = None

    def _restore_pre_park_pivot(self) -> None:
        """Put the pre-park pivot back once zoom-out has passed park distance.

        The eye and the view direction stay; only the target slides
        along the look to the stored point's depth, so the picture
        does not jump.
        """
        stored = getattr(self, '_pre_park_target', None)
        park_d = getattr(self, '_pre_park_distance', None)
        if stored is None or park_d is None:
            return
        try:
            park_d = float(park_d)
            distance = float(self.distance)
        except (TypeError, ValueError):
            return
        if not math.isfinite(park_d) or not math.isfinite(distance):
            return
        if distance < park_d:
            return
        try:
            stored = np.asarray(stored, dtype=np.float64).reshape(3)
        except (TypeError, ValueError):
            return
        if not np.all(np.isfinite(stored)):
            return
        eye = self._eye_f64()
        target = np.asarray(self.target, dtype=np.float64)
        fwd = target - eye
        dist = float(np.linalg.norm(fwd))
        if dist <= 1e-12 or not math.isfinite(dist):
            return
        fwd = fwd / dist
        depth = float(np.dot(stored - eye, fwd))
        if not math.isfinite(depth) or depth <= 0.0:
            return
        new_target = eye + fwd * depth
        if not np.all(np.isfinite(new_target)):
            return
        try:
            self.target[...] = new_target
        except (TypeError, ValueError):
            self.target = np.array(new_target, dtype=np.float64)
        self.distance = float(depth)
        if self.distance > DISTANCE_MAX_M:
            self.distance = float(DISTANCE_MAX_M)
        self._clear_pre_park()

    def _dolly_toward_target(self, delta: float, distance: float,
                             surface_gap) -> None:
        """Zoom in along the view axis. The target stays put.

        ``surface_gap`` None is far empty space: one notch is exactly
        ``distance * (1 - ZOOM_NOTCH_FRACTION)``. A finite gap is the
        centre-pixel hit. The factor ``(1 - ZOOM_NOTCH_FRACTION) **
        delta`` is applied to ``min(distance, gap)``, so a surface
        closer than the target scales the remaining gap, not the
        (larger) orbit radius. The eye never crosses that surface.
        """
        gap = None
        if surface_gap is not None:
            try:
                gap = float(surface_gap)
            except (TypeError, ValueError):
                gap = None
            if gap is None or not math.isfinite(gap) or gap <= 1e-12:
                gap = None
        factor = (1.0 - ZOOM_NOTCH_FRACTION) ** delta
        floor = ZOOM_DISTANCE_MIN_M / distance
        if floor >= 1.0:
            return
        if factor < floor:
            factor = floor
        if not math.isfinite(factor) or factor <= 0.0 or factor >= 1.0:
            return
        if gap is None or gap >= distance:
            self._dolly_about(None, factor)
        else:
            new_distance = distance - gap * (1.0 - factor)
            if new_distance < ZOOM_DISTANCE_MIN_M:
                new_distance = float(ZOOM_DISTANCE_MIN_M)
            if (not math.isfinite(new_distance)
                    or new_distance <= 0.0 or new_distance >= distance):
                return
            self.distance = float(new_distance)
        if self.distance < ZOOM_DISTANCE_MIN_M:
            self.distance = float(ZOOM_DISTANCE_MIN_M)

    def zoom(self, delta: float, *, anchor=None, surface_gap=None):
        """Dolly by one wheel delta.

        ``delta > 0`` zooms in. One notch is ``1`` (the viewport passes
        ``dy / 120``, so a trackpad event is a fraction of a notch and
        uses this same path). One event is clamped to three notches.

        On the way in, ``anchor`` is the world point under the cursor.
        The eye moves along the ray from the eye through that point,
        and the remaining gap to that point scales by
        ``(1 - ZOOM_NOTCH_FRACTION) ** delta`` so the point stays
        under the cursor and one notch is 1.11× at every distance.
        After the dolly, the orbit pivot is kept no deeper than the
        hit along the view axis; the eye and the view direction do
        not move for that clamp, so the picture does not jump.

        No cursor anchor: dolly toward the current target and leave
        the direction alone. ``surface_gap`` is the eye-to-hit distance
        of the centre pixel (the viewport picks that pixel only when
        the cursor misses). The same factor applies to
        ``min(distance, gap)``, so the eye cannot walk through the
        front face on its way to a target inside the solid. No centre
        hit either — far empty space — and the gap is the target
        distance: one notch is the historical ``distance * 0.9``.

        Zooming out (``delta < 0``) is not capped by the gap. It uses
        the inverse of the zoom-in factor,
        ``(1 - ZOOM_NOTCH_FRACTION) ** delta`` so one notch in then
        one notch out returns the distance, and only the far clip.
        Once the radius passes the distance at which the pivot was
        parked, the pre-park pivot is restored along the look.

        The near clip is ``ZOOM_DISTANCE_MIN_M``, not Fit's 10 mm, so
        repeated notches can reach sub-millimetre detail. Orbit is
        unchanged and still circles the target at that distance.
        """
        if self._standoff is not None:
            self.distance = self.displayed_distance()
        delta = float(delta)
        if not math.isfinite(delta) or delta == 0.0:
            return
        if delta > _ZOOM_DELTA_CLAMP:
            delta = _ZOOM_DELTA_CLAMP
        elif delta < -_ZOOM_DELTA_CLAMP:
            delta = -_ZOOM_DELTA_CLAMP
        distance = float(self.distance)
        if not math.isfinite(distance) or distance <= 0.0:
            return

        if delta < 0.0:
            factor = (1.0 - ZOOM_NOTCH_FRACTION) ** delta
            far = DISTANCE_MAX_M / distance
            if factor > far:
                factor = far
            eye = self._eye_f64()
            self._dolly_about(self._usable_anchor(anchor, eye), factor)
            if self.distance > DISTANCE_MAX_M:
                self.distance = float(DISTANCE_MAX_M)
            self._restore_pre_park_pivot()
            return

        saved_target = np.array(self.target, dtype=np.float64)
        saved_distance = distance
        eye = self._eye_f64()
        point = self._usable_anchor(anchor, eye)
        if point is None:
            self._dolly_toward_target(delta, distance, surface_gap)
            return

        gap = float(np.linalg.norm(point - eye))
        if gap <= 0.0 or not math.isfinite(gap):
            return
        factor = (1.0 - ZOOM_NOTCH_FRACTION) ** delta
        floor = ZOOM_DISTANCE_MIN_M / distance
        if floor >= 1.0:
            return
        if factor < floor:
            factor = floor
        if not math.isfinite(factor) or factor <= 0.0 or factor >= 1.0:
            return
        self._dolly_about(point, factor)
        if self._keep_pivot_in_front_of_hit(point):
            self._store_pre_park(saved_target, saved_distance)
        if self.distance < ZOOM_DISTANCE_MIN_M:
            self.distance = float(ZOOM_DISTANCE_MIN_M)

    def fit(self, bbox_min, bbox_max, *,
            margin: float = 2.2,
            min_span: float = 0.0,
            min_distance: float = 0.0,
            width=None,
            height=None):
        """
        Frame a bounding box: look at its centre from far enough to see it.

        Parameters
        ----------
        bbox_min, bbox_max : sequence of 3 floats
            Opposite corners of the box, in metres, in world space.
        margin : float
            Distance as a multiple of the box's longest side. 2.2 shows the
            whole box with room around it at the default 45 degree fov.
        min_span : float
            Floor on the longest side before the margin is applied, so a
            nearly-flat part is not framed from 2 mm away.
        min_distance : float
            Floor on the resulting distance.
        width, height : float, optional
            Live widget pixels. When both are a positive size, the
            distance is at least :func:`fit_distance_for_viewport` so
            the box is framed in both directions (#3284). Omitted,
            the historical ``span * margin`` stands.

        Notes
        -----
        This used to take a single ``bbox_size`` float and place the target
        at ``(size/2, size/4, size/4)`` — which assumes the model sits in the
        positive octant with one corner at the origin. That is true of
        ``bracket.kenforma`` and of nothing else in general: a part modelled
        about the origin, or one extruded downward from Z=0, was framed with
        the camera pointing at empty space beside it. The signature changed
        rather than gaining an overload because nothing called it; the two
        places in the viewport that needed it had each hand-rolled the
        correct version inline instead.

        The distance is clamped to ``[FIT_DISTANCE_MIN_M, DISTANCE_MAX_M]``
        (10 mm to 20 m). That near floor is Fit's, not zoom's: zoom may
        approach a surface closer than 10 mm, and Fit must still frame
        exactly as it did before that change. The far clip is shared, so
        framing a very large assembly cannot leave the camera somewhere
        the first scroll-wheel event would snap it away from.
        """
        lo = np.asarray(bbox_min, dtype=np.float64)
        hi = np.asarray(bbox_max, dtype=np.float64)

        self.target = (lo + hi) / 2.0
        span = max(float(np.max(hi - lo)), min_span)
        distance = max(span * margin, min_distance)
        if width is not None and height is not None:
            needed = fit_distance_for_viewport(self, lo, hi, width, height)
            if needed is not None:
                distance = max(distance, needed)
        self.distance = float(np.clip(distance,
                                      FIT_DISTANCE_MIN_M, DISTANCE_MAX_M))
        self._clear_pre_park()
        return self
