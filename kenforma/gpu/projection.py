"""
kenforma.gpu.projection
=======================
One camera projection for the sketch overlay and the pick ray.

The fragment shader, :func:`kenforma.gpu.face_pick.camera_ray` and
:func:`kenforma.gpu.culling.projected_radius_px` all use the same
ray::

    uv = (gl_FragCoord.xy - resolution * 0.5) / resolution.y
    rd = normalize(fwd + tan(fov/2) * (uv.x * right + uv.y * up))

``uv.y`` runs to ±0.5, so the visible vertical half-angle is
``atan(0.5 * tan(fov/2))``, not ``fov/2``. A classic perspective
matrix that maps NDC ±1 onto ``tan(fov/2)`` is twice as wide. The
sketch overlay used to be that matrix. Strokes were unprojected with
the shader ray and drawn with the matrix, so a line did not sit
under the cursor, and a view straight down on XZ (forward parallel
to world up) made the matrix look-at singular and the overlay paint
abort.

This module is the shader formula in both directions. Callers do not
scale the field of view. Pixel-centre and the Qt top-left flip live
here, the same flip ``pick_instance_host`` applies before
``camera_ray``.

``project_world_qt`` returns continuous Qt pixels (origin top-left,
y down), not truncated ones. ``ray_through_qt_pixel`` is the inverse.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.gpu.face_pick import camera_ray
from kenforma.gpu.view_basis import pole_safe_basis

__all__ = [
    'WorldProjector',
    'gl_pixel_from_qt',
    'gl_pixel_from_widget',
    'metres_per_pixel',
    'plane_point_from_qt',
    'project_world_qt',
    'qt_pixel_from_gl',
    'ray_through_qt_pixel',
]


def gl_pixel_from_qt(px: float, py: float, height: float) -> tuple[float, float]:
    """Qt widget pixel → GL framebuffer coordinate (origin bottom-left).

    ``gl_FragCoord`` sits on pixel centres. A Qt ``QPointF`` of ``px``
    is the same continuous coordinate the pick path turns into
    ``px + 0.5`` before calling :func:`camera_ray`.
    """
    return gl_pixel_from_widget(px, py, height, 1.0)


def gl_pixel_from_widget(px: float, py: float, widget_height: float,
                         dpr: float = 1.0) -> tuple[float, float]:
    """Qt logical pixel → GL framebuffer pixel.

    The shader's ``uResolution`` and ``gl_FragCoord`` are device
    pixels (``widget size × devicePixelRatio``). ``pick_instance_host``
    scales the mouse the same way: ``px * dpr + 0.5`` and
    ``(height - py - 1) * dpr + 0.5``. At ``dpr == 1`` that is
    :func:`gl_pixel_from_qt`.
    """
    scale = float(dpr) if dpr and float(dpr) > 0.0 else 1.0
    return (
        float(px) * scale + 0.5,
        (float(widget_height) - float(py) - 1.0) * scale + 0.5,
    )


def metres_per_pixel(depth_m: float, fov_deg: float, height_px: float) -> float:
    """Metres on a front-facing plane, per pixel of ``height_px``.

    The shader maps ``uv.y = ±0.5`` through ``tan(fov/2)``, so the
    visible height at ``depth_m`` is ``depth * tan(fov/2)`` metres,
    not ``2 * depth * tan(fov/2)``. The camera, the scene and sketch
    UV are SI metres. Millimetres in a ``.kenforma`` file are that
    length divided by 0.001, once.
    """
    height_px = float(height_px)
    if height_px <= 0.0:
        return 0.0
    return (abs(float(depth_m))
            * math.tan(math.radians(float(fov_deg) * 0.5))
            / height_px)


def qt_pixel_from_gl(gl_x: float, gl_y: float, height: float) -> tuple[float, float]:
    """Inverse of :func:`gl_pixel_from_qt`."""
    return (float(gl_x) - 0.5, float(height) - float(gl_y) - 0.5)


def ray_through_qt_pixel(px: float, py: float, width: float, height: float,
                         cam_pos, cam_target, fov_deg: float, up=None):
    """``(origin, direction)`` for a Qt widget pixel, or None.

    The direction is :func:`kenforma.gpu.face_pick.camera_ray` — the
    shader ray — after the Qt-to-GL flip.
    """
    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return None
    gl_x, gl_y = gl_pixel_from_qt(px, py, height)
    try:
        return camera_ray(gl_x, gl_y, width, height,
                          cam_pos, cam_target, float(fov_deg), up)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


class WorldProjector:
    """One shader-convention projector for a paint.

    ``pole_safe_basis``, the eye and ``tan(fov/2)`` are fixed for the
    viewport. :meth:`project` is one point. :meth:`project_many` is
    the same maths on an ``(N, 3)`` array, so a polyline is one call.
    Rows behind the camera are NaN.
    """

    def __init__(self, width: float, height: float,
                 cam_pos, cam_target, fov_deg: float, up=None):
        self.width = float(width)
        self.height = float(height)
        if self.width <= 0.0 or self.height <= 0.0:
            raise ValueError('viewport')
        if up is None:
            fwd, right, up = pole_safe_basis(cam_pos, cam_target)
        else:
            fwd, right, up = pole_safe_basis(cam_pos, cam_target, up)
        self.fwd = fwd
        self.right = right
        self.up = up
        self.eye = np.asarray(cam_pos, dtype=np.float64).reshape(3)
        self.scale = math.tan(math.radians(float(fov_deg) * 0.5))
        if not math.isfinite(self.scale) or self.scale <= 0.0:
            raise ValueError('fov')
        self._fwd = np.asarray(fwd, dtype=np.float64).reshape(3)
        self._right = np.asarray(right, dtype=np.float64).reshape(3)
        self._up = np.asarray(up, dtype=np.float64).reshape(3)

    def project_many(self, points) -> np.ndarray:
        """``(N, 2)`` continuous Qt pixels. NaN where the point is behind."""
        pts = np.asarray(points, dtype=np.float64)
        pts = pts.reshape(-1, 3) if pts.ndim != 1 else pts.reshape(1, 3)
        delta = pts - self.eye
        depth = delta @ self._fwd
        with np.errstate(divide='ignore', invalid='ignore'):
            denom = depth * self.scale
            uv_x = (delta @ self._right) / denom
            uv_y = (delta @ self._up) / denom
            gl_x = uv_x * self.height + self.width * 0.5
            gl_y = uv_y * self.height + self.height * 0.5
            out = np.column_stack((
                gl_x - 0.5,
                self.height - gl_y - 0.5,
            ))
        bad = (
            ~np.isfinite(depth) | (depth <= 1e-9)
            | ~np.isfinite(out).all(axis=1)
        )
        out = out.copy()
        out[bad] = np.nan
        return out

    def project(self, point):
        """Continuous Qt pixel, or None when the point is behind."""
        xy = self.project_many(point)[0]
        if not np.isfinite(xy).all():
            return None
        return (float(xy[0]), float(xy[1]))


def project_world_qt(point, width: float, height: float,
                     cam_pos, cam_target, fov_deg: float, up=None):
    """Continuous Qt pixel of a world point, or None when it is behind.

    Inverse of :func:`ray_through_qt_pixel` for a point on that ray.
    One :class:`WorldProjector`: the basis is
    :func:`kenforma.gpu.view_basis.pole_safe_basis`, the same one
    ``camera_ray`` builds the direction from, so a view along ±Y
    (normal to the XZ plane) still projects. A paint should build
    the projector once and call :meth:`WorldProjector.project_many`.
    """
    try:
        return WorldProjector(
            width, height, cam_pos, cam_target, fov_deg, up).project(point)
    except (TypeError, ValueError):
        return None


def plane_point_from_qt(px: float, py: float, width: float, height: float,
                        cam_pos, cam_target, fov_deg: float,
                        origin, normal, up=None):
    """World point where the Qt pixel's ray meets a plane, or None.

    None when the ray is parallel to the plane or the hit is behind
    the camera. ``origin`` and ``normal`` are world-space; lengths
    are SI metres, the same unit as the camera.
    """
    ray = ray_through_qt_pixel(px, py, width, height,
                               cam_pos, cam_target, fov_deg, up)
    if ray is None:
        return None
    ro, rd = ray
    try:
        n = (float(normal[0]), float(normal[1]), float(normal[2]))
        o = (float(origin[0]), float(origin[1]), float(origin[2]))
        direction = (float(rd[0]), float(rd[1]), float(rd[2]))
        eye = (float(ro[0]), float(ro[1]), float(ro[2]))
    except (TypeError, ValueError, IndexError):
        return None
    denom = (direction[0] * n[0] + direction[1] * n[1]
             + direction[2] * n[2])
    if abs(denom) < 1e-12:
        return None
    t = ((o[0] - eye[0]) * n[0]
         + (o[1] - eye[1]) * n[1]
         + (o[2] - eye[2]) * n[2]) / denom
    if t < 0.0 or not math.isfinite(t):
        return None
    return (eye[0] + t * direction[0],
            eye[1] + t * direction[1],
            eye[2] + t * direction[2])
