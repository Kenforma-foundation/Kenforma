"""Place a Z-up orbit camera on a pose main's Y-up orbit already had.

Main's eye, for azimuth ``az`` and elevation ``el``, sits at

    target + distance * (cos(el) sin(az), sin(el), cos(el) cos(az))

and its fragment shader builds screen-up from ``cross(forward, +Y)``,
falling back to +Z and then +Y. These tests used to write those angles
straight onto ``OrbitCamera``. On this branch the same numbers put the
eye somewhere else, so each call here converts them into the Z-up
azimuth and elevation with that eye, and sets ``view_up`` to main's
screen-up. It does not read a named view and it does not move the
target or the distance.
"""

from __future__ import annotations

import math

import numpy as np


def aim_main_y_up(camera, azimuth: float, elevation: float) -> None:
    """Aim ``camera`` at main's world pose for these Y-up angles."""
    offset = _main_offset(azimuth, elevation)
    camera.azimuth, camera.elevation = _z_up_angles(offset)
    camera.view_up = _main_screen_up(offset)
    got = np.asarray(camera._eye_f64(), dtype=np.float64)
    want = _main_eye(camera.target, camera.distance, azimuth, elevation)
    err = float(np.max(np.abs(got - want)))
    if err > 1e-9:
        raise AssertionError(
            f'eye missed main by {err} '
            f'(azimuth={azimuth}, elevation={elevation})')


def _main_offset(azimuth: float, elevation: float) -> tuple[float, float, float]:
    az = math.radians(float(azimuth))
    el = math.radians(float(elevation))
    return (
        math.cos(el) * math.sin(az),
        math.sin(el),
        math.cos(el) * math.cos(az),
    )


def _main_eye(target, distance: float, azimuth: float, elevation: float):
    offset = _main_offset(azimuth, elevation)
    origin = np.asarray(target, dtype=np.float64).reshape(3)
    return origin + float(distance) * np.array(offset, dtype=np.float64)


def _z_up_angles(offset: tuple[float, float, float]) -> tuple[float, float]:
    """Azimuth and elevation whose Z-up eye offset is ``offset``."""
    length = _length(offset)
    ox, oy, oz = (offset[0] / length, offset[1] / length, offset[2] / length)
    elevation = math.degrees(math.asin(max(-1.0, min(1.0, oz))))
    if abs(math.cos(math.radians(elevation))) < 1e-12:
        return 0.0, elevation
    # The industry eye negates X and Y relative to the first Z-up
    # formula (a 180° turn about +Z). Elevation is still asin(oz).
    azimuth = math.degrees(math.atan2(-ox, -oy)) % 360.0
    return azimuth, elevation


def _main_screen_up(offset: tuple[float, float, float]) -> tuple[float, float, float]:
    """Screen up from main's shader at ``2f3a47eb`` for this eye offset."""
    fwd = _unit((-offset[0], -offset[1], -offset[2]))
    right = _cross(fwd, (0.0, 1.0, 0.0))
    if _length(right) < 1e-9:
        right = _cross(fwd, (0.0, 0.0, 1.0))
        if _length(right) < 1e-9:
            right = _cross(fwd, (0.0, 1.0, 0.0))
    right = _unit(right)
    return _unit(_cross(right, fwd))


def _cross(a, b) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _length(vector) -> float:
    return math.sqrt(vector[0] * vector[0] + vector[1] * vector[1] + vector[2] * vector[2])


def _unit(vector) -> tuple[float, float, float]:
    length = _length(vector)
    return (vector[0] / length, vector[1] / length, vector[2] / length)
