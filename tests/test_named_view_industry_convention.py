"""Pin the seven named views to the industry convention.

Andrew, 2026-09-27: Front is seen from −Y, with +X to the right and
+Z up. Expected vectors are written here as literals. They are not
built from ``PROJECTION_DIRECTIONS`` or from the viewport's
``NAMED_VIEWS``. The viewport and Drawings share one table.
Drawings follows it via #2718.

This is the 2026-09-07 sheet table rotated 180° about world +Z.
Look points from the viewer toward the part. Screen-right and
screen-up are the picture's axes:

    Front   look (0, +1, 0)   right (+1, 0, 0)   up (0, 0, +1)
    Back    look (0, −1, 0)   right (−1, 0, 0)   up (0, 0, +1)
    Right   look (−1, 0, 0)  right (0, +1, 0)   up (0, 0, +1)
    Left    look (+1, 0, 0)  right (0, −1, 0)   up (0, 0, +1)
    Top     look (0, 0, −1)  right (+1, 0, 0)   up (0, +1, 0)
    Bottom  look (0, 0, +1)  right (+1, 0, 0)   up (0, −1, 0)

Iso is the Front+Right+Top corner. The eye sits at ``(+1, −1, +1)``.
The look is ``(−1, +1, −1) / √3``. Screen-right is
``normalize(look × +Z) = (+1, +1, 0) / √2``. Screen-up is
``normalize(screen-right × look) = (−1, +1, +2) / √6``:

    Iso  look (−0.5773502691896258, 0.5773502691896258, −0.5773502691896258)
         right (0.7071067811865476, 0.7071067811865476, 0)
         up (−0.4082482904638631, 0.4082482904638631, 0.8164965809277261)

Named Top and Bottom are written 0.1° inside the pole so the shader
basis stays finite. That shifts look and screen-up by sin(0.1°) ≈
0.00175. The pin allows 2e-3 there, which still rejects a flipped
axis. The ViewCube face direction itself stays the exact industry look.

Flipping Front's eye back to +Y fails this pin.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.viewcube import (
    _FACE_NORMAL,
    _LABEL,
    _basis,
    apply_named_view,
    facing_name,
    target_named,
)

# One part: the orbit target the viewport starts on. Every named view
# below is that same target.
_PART_TARGET = (0.076, 0.05, 0.003)

# sin(0.1°), the named-pole clamp, with a little room. A sign flip is ~2.
_POLE_ABS = 2e-3
# ``position()`` is float32, the width the shader receives. Axis-aligned
# views are exact. Iso is not, and the float32 eye is a few ulps off
# the float64 literal. 1e-6 covers that and still rejects a flipped axis.
_CAMERA_ABS = 1e-6
_EXACT_ABS = 1e-9

# (snap name, face label, look, screen-right, screen-up, pole clamp)
_INDUSTRY = (
    (
        'front', 'Front',
        (0.0, 1.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0),
        False,
    ),
    (
        'back', 'Back',
        (0.0, -1.0, 0.0),
        (-1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0),
        False,
    ),
    (
        'right', 'Right',
        (-1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
        False,
    ),
    (
        'left', 'Left',
        (1.0, 0.0, 0.0),
        (0.0, -1.0, 0.0),
        (0.0, 0.0, 1.0),
        False,
    ),
    (
        'top', 'Top',
        (0.0, 0.0, -1.0),
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        True,
    ),
    (
        'bottom', 'Bottom',
        (0.0, 0.0, 1.0),
        (1.0, 0.0, 0.0),
        (0.0, -1.0, 0.0),
        True,
    ),
    (
        'front_top_right', 'Isometric',
        (-0.5773502691896258, 0.5773502691896258, -0.5773502691896258),
        (0.7071067811865476, 0.7071067811865476, 0.0),
        (-0.4082482904638631, 0.4082482904638631, 0.8164965809277261),
        False,
    ),
)


def _tuple(vector):
    return tuple(float(component) for component in vector)


def _matches(actual, expected, abs_tol):
    assert _tuple(actual) == pytest.approx(expected, abs=abs_tol)


def _snap(name: str) -> OrbitCamera:
    camera = OrbitCamera()
    camera.target = np.array(_PART_TARGET, dtype=np.float64)
    camera.distance = 0.35
    assert apply_named_view(camera, name) is True
    assert _tuple(camera.target) == pytest.approx(_PART_TARGET)
    return camera


def _picture(camera: OrbitCamera):
    """Look, screen-right, screen-up of the viewport camera."""
    from kenforma.gpu.view_basis import pole_safe_basis

    eye = np.asarray(camera.position(), dtype=np.float64)
    forward, right, up = pole_safe_basis(
        eye, camera.target, camera.derived_up())
    return forward, right, up


class TestIndustryLiteralPins:
    """Viewport camera and ViewCube faces against the industry literals."""

    def test_seven_named_views_match_the_industry_literals(self):
        assert len(_INDUSTRY) == 7
        for snap, label, look, right, up, pole in _INDUSTRY:
            tol = _POLE_ABS if pole else _EXACT_ABS
            cam_tol = _POLE_ABS if pole else _CAMERA_ABS
            camera = _snap(snap)
            cam_look, cam_right, cam_up = _picture(camera)
            _matches(cam_look, look, cam_tol)
            _matches(cam_right, right, cam_tol)
            _matches(cam_up, up, cam_tol)

            painted_look, painted_right, painted_up = _basis(
                camera.azimuth, camera.elevation)
            _matches(painted_look, look, tol)
            _matches(painted_right, right, tol)
            _matches(painted_up, up, tol)
            assert facing_name(camera.azimuth, camera.elevation) == snap

            item = target_named(snap)
            assert item is not None
            # The face (or the iso corner) stores the exact industry
            # look, including Top and Bottom. The 0.1° clamp is only
            # the camera pose.
            _matches(item.view_direction, look, _EXACT_ABS)
            if snap == 'front_top_right':
                assert item.kind == 'corner'
                assert item.faces == ('front', 'top', 'right')
                assert label == 'Isometric'
                continue
            assert item.kind == 'face'
            assert _LABEL[snap] == label
            _matches(_FACE_NORMAL[snap], tuple(-component for component in look),
                     _EXACT_ABS)


def test_isometric_viewcube_label_is_the_front_top_right_corner():
    """Numpad 0 and the cube corner are the industry iso, labelled Isometric."""
    pytest.importorskip('PyQt6')
    from PyQt6.QtCore import Qt

    from kenforma.ui.viewport_keys import NUMPAD_VIEWS, VIEW_LABEL

    assert VIEW_LABEL['front_top_right'] == 'Isometric'
    assert NUMPAD_VIEWS[int(Qt.Key.Key_1)] == 'front'
    assert NUMPAD_VIEWS[int(Qt.Key.Key_3)] == 'right'
    assert NUMPAD_VIEWS[int(Qt.Key.Key_7)] == 'top'
    assert NUMPAD_VIEWS[int(Qt.Key.Key_0)] == 'front_top_right'


class TestViewportMatchesDrawings:
    """The 3D view and the sheet use one frame for the same part.

    Drawings now uses the industry table. Front, right, and top
    cameras match the sheet projections.
    """

    def test_front_right_and_top_match_the_drawing_projection(self):
        from kenforma.drawing.view._hidden_line import VIEW_UP, screen_right
        from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS

        camera = OrbitCamera()
        camera.target = np.array(_PART_TARGET, dtype=np.float64)
        camera.distance = 0.35
        for name in ('front', 'right', 'top'):
            assert apply_named_view(camera, name) is True
            assert _tuple(camera.target) == pytest.approx(_PART_TARGET)
            look, right, up = _picture(camera)
            sheet_look = PROJECTION_DIRECTIONS[name]
            sheet_up = VIEW_UP[sheet_look]
            sheet_right = screen_right(sheet_look)
            tol = _POLE_ABS if name == 'top' else _EXACT_ABS
            _matches(look, sheet_look, tol)
            _matches(right, sheet_right, tol)
            _matches(up, sheet_up, tol)
