"""
tests/test_axis_triad.py
========================
Axis triad projection and placement. No QApplication.

Z is up, the same convention as the ViewCube. Azimuth 0, elevation 0
is named Front: the eye on −Y looking along +Y, so +X is right and +Z
is up. Screen y grows downward.
"""

from __future__ import annotations

import math
import random

import pytest

from kenforma.ui.axis_triad import (
    AXIS_COLORS,
    AXIS_LABELS,
    AXIS_TRIAD_MENU_LABEL,
    TRIAD_SIZE_PX,
    draw_order,
    label_points,
    project_axes,
    triad_rect,
)
from kenforma.ui.viewcube import (
    VIEW_SPAN,
    ScreenRect,
    intercepts,
    project_point,
    screen_rect,
)


def _hypot(dx, dy) -> float:
    return math.hypot(dx, dy)


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


class TestFront:
    def test_front_points_x_right_z_up_and_y_into_the_scene(self):
        """Azimuth 0, elevation 0 is named Front.

        The camera sits on −Y looking along +Y, and +X is right. On
        screen, y grows downward, so +Z projects to a negative dy.
        +Y points into the scene, so its screen length is 0 and it
        is drawn first.
        """
        axes = project_axes(0.0, 0.0)
        xx, xy, _xz = axes['X']
        yx, yy, _yz = axes['Y']
        zx, zy, _zz = axes['Z']
        assert xx > 0.0
        assert abs(xy) < 1e-9
        assert abs(xx - 1.0) < 1e-9
        assert _hypot(yx, yy) < 1e-9
        assert zy < 0.0
        assert abs(zx) < 1e-9
        assert abs(zy + 1.0) < 1e-9
        assert draw_order(0.0, 0.0)[0] == 'Y'

    def test_named_front_points_x_right_and_z_up(self):
        """Named Front is azimuth 0. +X is right and +Z is up."""
        from kenforma.ui.viewcube import NAMED_VIEWS

        azimuth, elevation = NAMED_VIEWS['front']
        assert azimuth == pytest.approx(0.0)
        assert elevation == pytest.approx(0.0)
        axes = project_axes(azimuth, elevation)
        xx, xy, _xz = axes['X']
        yx, yy, _yz = axes['Y']
        zx, zy, _zz = axes['Z']
        assert xx > 0.0
        assert abs(xy) < 1e-9
        assert abs(xx - 1.0) < 1e-9
        assert _hypot(yx, yy) < 1e-9
        assert zy < 0.0
        assert abs(zx) < 1e-9
        assert abs(zy + 1.0) < 1e-9


class TestOrbit:
    def test_positive_azimuth_90_makes_x_the_depth_axis(self):
        """A +90° azimuth is the orbit sign ``OrbitCamera`` uses.

        Azimuth 90, elevation 0 is named Left: the camera sits on −X.
        X becomes the depth axis (screen length 0, pointing into the
        scene). Screen right is −Y and screen up is +Z.
        """
        axes = project_axes(90.0, 0.0)
        assert _hypot(axes['X'][0], axes['X'][1]) < 1e-6
        assert axes['Y'][0] < -0.99
        assert abs(axes['Y'][1]) < 1e-6
        assert abs(axes['Z'][0]) < 1e-6
        assert axes['Z'][1] < -0.99
        assert draw_order(90.0, 0.0)[0] == 'X'

    def test_top_pole_falls_back_when_the_look_is_exactly_z(self):
        """Elevation 90 at azimuth 0 looks straight down −Z.

        The shared basis falls back to +Y, so +Y is screen-up and
        +Z points at the viewer. Named Top stops at 89.9°, short of
        this exact pole.
        """
        axes = project_axes(0.0, 90.0)
        assert _hypot(axes['Z'][0], axes['Z'][1]) < 1e-9
        assert abs(axes['Y'][0]) < 1e-9
        assert axes['Y'][1] < -0.99
        assert axes['X'][0] > 0.99
        assert abs(axes['X'][1]) < 1e-9
        assert draw_order(0.0, 90.0)[-1] == 'Z'


class TestSharedViewBasis:
    def test_projected_axes_match_project_point_off_the_pole(self):
        """Off the exact pole the shared basis matches the cube.

        ``project_point`` of a unit axis, minus the origin, is the
        same screen vector up to the cube's view scale. The shared
        basis rounds eye and target to float32 before the look, so
        the match is within a few millionths of a pixel, not bit
        exact.         Top's snap is 89.9° and Bottom's is −89.9°, and 89.9°
        is in this set. Exact elevation 90 is not: that one is the
        shared ``+Y`` fallback, covered below.
        """
        rect = ScreenRect(0.0, 0.0, 200.0, 200.0)
        scale = 0.5 * rect.w / VIEW_SPAN
        cases = [
            (0.0, 0.0), (90.0, 0.0), (0.0, 89.9), (0.0, -90.0),
            (45.0, 35.0), (180.0, -20.0),
        ]
        rng = random.Random(7)
        for _ in range(8):
            cases.append((rng.uniform(0.0, 360.0), rng.uniform(-89.0, 89.0)))
        worlds = {
            'X': (1.0, 0.0, 0.0),
            'Y': (0.0, 1.0, 0.0),
            'Z': (0.0, 0.0, 1.0),
        }
        for azimuth, elevation in cases:
            origin = project_point((0.0, 0.0, 0.0), azimuth, elevation, rect)
            axes = project_axes(azimuth, elevation)
            for label, world in worlds.items():
                tip = project_point(world, azimuth, elevation, rect)
                sx = tip[0] - origin[0]
                sy = tip[1] - origin[1]
                dx, dy, _depth = axes[label]
                assert sx == pytest.approx(dx * scale, abs=1e-5)
                assert sy == pytest.approx(dy * scale, abs=1e-5)

    def test_eye_and_target_are_the_shared_basis(self):
        """A supplied look is ``pole_safe_basis``, not the orbit angles.

        Front's angles (azimuth 0, elevation 0) put +X to the right.
        An eye/target that looks straight along ``+Y`` is not the
        Z pole. The triad follows that frame: +Y shrinks onto the
        view axis and screen up is ``+Z``.
        """
        from kenforma.gpu.view_basis import pole_safe_basis

        eye = (0.0, 0.0, 0.0)
        target = (0.0, 1.0, 0.0)
        axes = project_axes(0.0, 0.0, eye=eye, target=target)
        _forward, right, up = pole_safe_basis(eye, target)
        worlds = {
            'X': (1.0, 0.0, 0.0),
            'Y': (0.0, 1.0, 0.0),
            'Z': (0.0, 0.0, 1.0),
        }
        for label, world in worlds.items():
            dx, dy, depth = axes[label]
            assert dx == pytest.approx(_dot(world, right), abs=1e-9)
            assert dy == pytest.approx(-_dot(world, up), abs=1e-9)
            assert depth == pytest.approx(_dot(world, _forward), abs=1e-9)
        assert _hypot(axes['Y'][0], axes['Y'][1]) < 1e-9
        front = project_axes(0.0, 0.0)
        assert front['X'][0] > 0.99


class TestLabelsStayApart:
    def test_a_viewer_axis_label_does_not_sit_on_the_others(self):
        for azimuth, elevation in ((0.0, 0.0), (90.0, 0.0), (0.0, 90.0)):
            points = label_points(azimuth, elevation)
            labels = list(AXIS_LABELS)
            for index, left in enumerate(labels):
                for right in labels[index + 1:]:
                    distance = _hypot(
                        points[left][0] - points[right][0],
                        points[left][1] - points[right][1],
                    )
                    assert distance > 0.7


class TestPlacement:
    @pytest.mark.parametrize('width,height', [
        (1400, 900),
        (800, 600),
        (200, 150),
    ])
    def test_triad_misses_the_cube_and_stays_inside(self, width, height):
        cube = screen_rect(width, height)
        triad = triad_rect(width, height, 1.0)
        assert triad_rect(width, height, 2.0) == triad
        assert triad.x >= -1e-9
        assert triad.y >= -1e-9
        assert triad.x + triad.w <= width + 1e-9
        assert triad.y + triad.h <= height + 1e-9
        assert triad.x + triad.w == pytest.approx(cube.x)
        assert triad.y == pytest.approx(cube.y + cube.h)
        assert not _areas_overlap(triad, cube)
        if width >= 800:
            assert triad.w == TRIAD_SIZE_PX
            assert triad.h == TRIAD_SIZE_PX
        if triad.w <= 0.0 or triad.h <= 0.0:
            return
        steps = 7
        for i in range(steps):
            for j in range(steps):
                x = triad.x + (i + 0.5) * triad.w / steps
                y = triad.y + (j + 0.5) * triad.h / steps
                assert intercepts(x, y, cube) is False


def _areas_overlap(a, b) -> bool:
    return not (
        a.x + a.w <= b.x or b.x + b.w <= a.x
        or a.y + a.h <= b.y or b.y + b.h <= a.y
    )


class TestPinnedStrings:
    def test_labels_colours_and_menu_caption(self):
        assert AXIS_LABELS == ('X', 'Y', 'Z')
        assert AXIS_COLORS == {
            'X': '#E53935',
            'Y': '#43A047',
            'Z': '#1E88E5',
        }
        assert AXIS_COLORS['X'] == '#E53935'
        assert AXIS_COLORS['Y'] == '#43A047'
        assert AXIS_COLORS['Z'] == '#1E88E5'
        assert AXIS_TRIAD_MENU_LABEL == 'Show Axis &Triad'
