"""Drag math and snapping for the assembly triad. Plain tier."""

from __future__ import annotations

import math

import numpy as np

from kenforma.gpu.face_pick import camera_ray
from kenforma.gpu.projection import (
    metres_per_pixel,
    project_world_qt,
    ray_through_qt_pixel,
)
from kenforma.ui.gl.triad_draw import (
    ARROW_LOGICAL_PX,
    anchor_world,
    screen_primitives,
)
from kenforma.ui.triad_math import (
    arrow_delta_mm,
    parse_numeric,
    readout,
    snap_rotation_deg,
    snap_translation_mm,
)


def test_snap_millimetres_and_degrees():
    assert snap_translation_mm(12.4, enabled=True) == 12.0
    assert snap_translation_mm(12.6, enabled=True) == 13.0
    assert snap_translation_mm(12.4, enabled=False) == 12.4
    assert snap_rotation_deg(7.0, enabled=True) == 5.0
    assert snap_rotation_deg(7.0, enabled=False) == 7.0


def test_numeric_accepts_sign_and_dot():
    assert parse_numeric('12') == 12.0
    assert parse_numeric('15') == 15.0
    assert parse_numeric('-12.5') == -12.5
    assert parse_numeric('15.5') == 15.5
    assert parse_numeric('-') is None
    assert parse_numeric('12.') == 12.0


def test_readout_strings():
    assert readout('x', 12.0) == 'Move X: 12.0 mm'
    assert readout('rz', 15.0) == 'Rotate Z: 15.0°'
    assert readout('xy', 12.0, 0.0) == 'Move XY: 12.0 mm, 0.0 mm'


def _plus_x_camera():
    """Eye on +Y, up -Z, so world +X is +screen x."""
    eye = (0.0, 2.0, 0.0)
    target = (0.0, 0.0, 0.0)
    up = (0.0, 0.0, -1.0)
    return eye, target, up


def test_fifty_pixel_drag_along_projected_x_is_exact():
    eye, target, up = _plus_x_camera()
    width, height, fov = 800.0, 600.0, 45.0
    origin = (0.0, 0.0, 0.0)
    primitives = screen_primitives(
        origin=origin, eye=eye, target=target, fov_deg=fov,
        width=width, height=height, up=up, dpr=1.0)
    arrow = next(item for item in primitives if item.key == 'x')
    start, tip = arrow.screen
    direction = np.array((tip[0] - start[0], tip[1] - start[1]), dtype=np.float64)
    direction /= np.linalg.norm(direction)
    assert direction[0] > 0.0
    grabbed = ray_through_qt_pixel(
        start[0], start[1], width, height, eye, target, fov, up)
    moved = ray_through_qt_pixel(
        start[0] + direction[0] * 50.0, start[1] + direction[1] * 50.0,
        width, height, eye, target, fov, up)
    start_m = 0.0
    delta = arrow_delta_mm(
        origin, 'x', grabbed[0], grabbed[1], start_m, snap=False)
    # Recompute the start parameter from the grab ray, then the move.
    from kenforma.ui.triad_math import axis_parameter
    start_m = axis_parameter(origin, (1, 0, 0), grabbed[0], grabbed[1])
    delta = arrow_delta_mm(
        origin, 'x', moved[0], moved[1], start_m, snap=True)
    assert delta[0] > 0.0
    assert delta[1] == 0.0 and delta[2] == 0.0
    assert delta[0] == round(delta[0])


def test_handle_anchors_lie_on_the_camera_ray():
    width, height, fov = 800.0, 600.0, 45.0
    cameras = [
        _plus_x_camera(),
        # Pole: looking along world up.
        ((0.0, 0.0, 3.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        # Non-default view up.
        ((1.2, 1.4, 0.8), (0.0, 0.0, 0.0), (1.0, 0.0, 0.2)),
    ]
    origin = (0.05, -0.02, 0.03)
    for eye, target, up in cameras:
        fwd, _right, _screen = __import__(
            'kenforma.gpu.view_basis', fromlist=['pole_safe_basis']
        ).pole_safe_basis(eye, target, up)
        depth = float(np.dot(
            np.asarray(origin) - np.asarray(eye), np.asarray(fwd)))
        world_len = ARROW_LOGICAL_PX * metres_per_pixel(depth, fov, height)
        primitives = screen_primitives(
            origin=origin, eye=eye, target=target, fov_deg=fov,
            width=width, height=height, up=up, dpr=1.0)
        for primitive in primitives:
            if not primitive.hittable or not primitive.screen:
                continue
            px, py = primitive.screen[0]
            if primitive.key in ('x', 'y', 'z'):
                point = anchor_world(origin, primitive.key, world_len)
                # The tip is the second screen point. Test the tip.
                px, py = primitive.screen[1]
            else:
                point = anchor_world(origin, primitive.key, world_len)
                projected = project_world_qt(
                    point, width, height, eye, target, fov, up)
                if projected is None:
                    continue
                px, py = projected
            ray = ray_through_qt_pixel(
                px, py, width, height, eye, target, fov, up)
            assert ray is not None
            eye_r, direction = ray
            offset = np.asarray(point, dtype=np.float64) - np.asarray(eye_r)
            cross = np.cross(offset, np.asarray(direction, dtype=np.float64))
            distance = float(np.linalg.norm(cross))
            assert distance < 1e-6, (primitive.key, distance)


def test_arrow_constraint_changes_only_one_axis():
    origin = (0.0, 0.0, 0.0)
    delta = arrow_delta_mm(
        origin, 'y',
        ray_origin=(0.0, 0.0, 1.0),
        ray_dir=(0.0, 0.2, -1.0),
        start_m=0.0,
        snap=False)
    assert delta[0] == 0.0 and delta[2] == 0.0
    assert delta[1] != 0.0
