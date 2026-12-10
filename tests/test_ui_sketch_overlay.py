"""
tests/test_ui_sketch_overlay.py
===============================
Tests for the sketch overlay — the translucent layer drawn on top of the
3D viewport showing reference planes, sketches and the rollback bar.

The module reported 0% coverage: nothing imported it. Two halves are
tested here, and the split matters:

- ``_build_projection`` and ``_project`` are numpy only. They are tested
  without Qt, so they run on every tier including the cloud jobs.
- The widget needs Qt, and those tests are display-marked.

Importing this module without PyQt6 used to raise NameError — its colour
table called ``QColor`` at module scope, outside the ``try/except`` that
sets ``_QT``. Fixed alongside these tests; the first test class pins it.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.ui.sketch_overlay import (
    HV_INFERENCE_GLYPH_AHEAD_PX, HV_INFERENCE_GLYPH_UP_PX,
    HV_INFERENCE_GLYPH_W_PX, _SKETCH_RGBA, _active_frame_size,
    _build_projection, _drawn_plane_size, _project,
    hv_inference_glyph_offset, hv_inference_guide_uv,
)


#: Projected pixel tolerance.
#:
#: ``_project`` truncates with ``int()`` rather than rounding, so a point
#: that lands exactly on a pixel boundary — as the camera target does,
#: at the centre — resolves to N or N-1 depending on whether a ~1e-16
#: term in the view matrix comes out just positive or just negative.
#: That sign differs between numpy builds and CPUs: this sandbox gives
#: 540, the CI runners give 539, from identical inputs.
#:
#: The property worth asserting is that the target lands at the centre,
#: not which side of a floating-point hair it falls on. One pixel.
CENTRE_TOLERANCE = 1


def assert_near(actual, expected, tolerance: int = CENTRE_TOLERANCE):
    """Assert two pixel coordinates agree to within ``tolerance``."""
    ax, ay = actual
    ex, ey = expected
    assert abs(ax - ex) <= tolerance and abs(ay - ey) <= tolerance, (
        f'{actual} is more than {tolerance}px from {expected}')


class _Camera:
    """The three attributes ``_build_projection`` reads off an OrbitCamera."""

    def __init__(self, pos=(0.0, 0.0, 5.0), target=(0.0, 0.0, 0.0), fov=45.0):
        self._pos = np.array(pos, dtype=np.float64)
        self.target = np.array(target, dtype=np.float64)
        self.fov = fov

    def position(self):
        return self._pos


# ── The Qt guard ──────────────────────────────────────────────────────────────

class TestImportsWithoutQt:
    """The module declares a Qt guard; it has to actually work.

    Regression: the colour table was built by calling QColor at import
    time, so a machine without PyQt6 got NameError from the first entry
    rather than ``_QT = False``.
    """

    def test_the_palette_is_plain_data(self):
        for key, value in _SKETCH_RGBA.items():
            assert isinstance(value, tuple), key
            assert len(value) == 4, key
            assert all(isinstance(c, int) and 0 <= c <= 255 for c in value), key
        assert 'selected' in _SKETCH_RGBA
        assert 'inference' in _SKETCH_RGBA
        assert _SKETCH_RGBA['inference'] != _SKETCH_RGBA['active']
        assert _SKETCH_RGBA['inference'] != _SKETCH_RGBA['underconstrained']
        assert _SKETCH_RGBA['inference'] != _SKETCH_RGBA['selected']
        assert _SKETCH_RGBA['inference'] != _SKETCH_RGBA['hover']

    def test_no_qt_object_is_built_at_import_time(self):
        import ast
        import inspect
        import kenforma.ui.sketch_overlay as module
        tree = ast.parse(inspect.getsource(module))
        # Only statements that run on import matter. A def or a class is
        # not executed at import time, so calls inside their bodies are
        # fine — that is where QColor belongs.
        executed_at_import = [
            node for node in tree.body
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef))
        ]
        for node in executed_at_import:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                    assert sub.func.id not in ('QColor', 'QPen', 'QFont'), (
                        f'{sub.func.id} called at module scope defeats the '
                        f'Qt import guard')

    def test_every_colour_key_the_drawing_code_uses_exists(self):
        import inspect
        import kenforma.ui.sketch_overlay as module
        source = inspect.getsource(module)
        for key in ('active', 'inactive', 'plane_xy', 'plane_xz', 'plane_yz',
                    'plane_line', 'rollback', 'on_plane', 'axis_x', 'axis_y',
                    'underconstrained', 'well_constrained', 'overconstrained',
                    'mate_distance', 'mate_distance_selected',
                    'hover', 'construction', 'inference'):
            assert f"'{key}'" in source, key

    def test_dof_chrome_keys_are_in_the_palette(self):
        for key in (
            'underconstrained', 'well_constrained', 'overconstrained',
            'conflict', 'unsolvable', 'dangling', 'driven',
        ):
            assert key in _SKETCH_RGBA

    def test_inference_token_is_amber_not_teal(self):
        r, g, b, a = _SKETCH_RGBA['inference']
        assert r > g > b
        assert a >= 200
        teal = _SKETCH_RGBA['underconstrained']
        assert teal[2] > teal[0]


# ── Projection maths ──────────────────────────────────────────────────────────

class TestBuildProjection:

    def test_it_returns_a_four_by_four(self):
        mvp = _build_projection(_Camera(), 800, 600)
        assert mvp.shape == (4, 4)
        assert np.isfinite(mvp).all()

    def test_the_camera_target_lands_at_the_screen_centre(self):
        """The point the camera looks at must project to the middle."""
        mvp = _build_projection(_Camera(pos=(0, 0, 5)), 800, 600)
        assert_near(_project(np.array([0.0, 0.0, 0.0]), mvp, 800, 600),
                    (400, 300))

    def test_an_off_axis_camera_still_centres_its_target(self):
        cam = _Camera(pos=(3.0, 4.0, 5.0), target=(1.0, 0.0, -1.0))
        mvp = _build_projection(cam, 640, 480)
        assert_near(_project(cam.target, mvp, 640, 480), (320, 240))

    def test_a_wider_field_of_view_shrinks_the_projected_size(self):
        """Same point, more field of view, closer to the centre."""
        near = np.array([0.5, 0.0, 0.0])
        narrow = _project(near, _build_projection(_Camera(fov=20.0), 800, 600),
                          800, 600)
        wide = _project(near, _build_projection(_Camera(fov=90.0), 800, 600),
                        800, 600)
        assert abs(wide[0] - 400) < abs(narrow[0] - 400)

    def test_aspect_ratio_is_honoured(self):
        """A square offset in x and y projects further in y on a wide view."""
        p = np.array([0.5, 0.5, 0.0])
        mvp = _build_projection(_Camera(), 800, 400)
        x, y = _project(p, mvp, 800, 400)
        assert abs(x - 400) / 400 < abs(y - 200) / 200

    def test_a_zero_height_viewport_does_not_divide_by_zero(self):
        """max(height, 1) guards it; a widget can be laid out at 0 px."""
        mvp = _build_projection(_Camera(), 800, 0)
        assert np.isfinite(mvp).all()


class TestPixelTolerance:
    """Why the centring assertions allow a pixel."""

    def test_the_projection_truncates_rather_than_rounds(self):
        """``int()``, not ``round()`` — which is why a point exactly on a
        boundary can resolve either side of it. Production behaviour is
        left alone: changing it would shift every overlay drawing by up
        to a pixel, which is not this PR's business."""
        import inspect
        import kenforma.ui.sketch_overlay as module
        source = inspect.getsource(module._project)
        assert 'int(' in source
        assert 'round(' not in source

    def test_the_centre_is_exact_in_ndc_before_truncation(self):
        """The maths is right to floating-point precision; only the cast
        to pixels is ambiguous. Asserted in NDC, where there is no
        truncation to argue about."""
        cam = _Camera(pos=(2.0, 3.0, 4.0), target=(0.5, -0.5, 0.25))
        mvp = _build_projection(cam, 1920, 1080)
        p4 = mvp @ np.array([*cam.target, 1.0])
        ndc = p4[:3] / p4[3]
        assert abs(ndc[0]) < 1e-9
        assert abs(ndc[1]) < 1e-9


class TestProject:

    @pytest.fixture
    def mvp(self):
        return _build_projection(_Camera(pos=(0, 0, 5)), 800, 600)

    def test_a_point_in_front_projects(self, mvp):
        assert _project(np.array([0.0, 0.0, 0.0]), mvp, 800, 600) is not None

    def test_a_point_behind_the_camera_is_dropped(self, mvp):
        assert _project(np.array([0.0, 0.0, 60.0]), mvp, 800, 600) is None

    def test_a_point_beyond_the_far_plane_is_dropped(self, mvp):
        assert _project(np.array([0.0, 0.0, -100.0]), mvp, 800, 600) is None

    def test_the_result_is_integer_pixels(self, mvp):
        x, y = _project(np.array([0.3, 0.2, 0.0]), mvp, 800, 600)
        assert isinstance(x, int) and isinstance(y, int)

    def test_up_in_the_world_is_up_on_screen(self, mvp):
        """Screen y grows downward, so a higher point has a smaller y."""
        _, high = _project(np.array([0.0, 1.0, 0.0]), mvp, 800, 600)
        _, low = _project(np.array([0.0, -1.0, 0.0]), mvp, 800, 600)
        assert high < low

    def test_right_in_the_world_is_right_on_screen(self, mvp):
        right, _ = _project(np.array([1.0, 0.0, 0.0]), mvp, 800, 600)
        left, _ = _project(np.array([-1.0, 0.0, 0.0]), mvp, 800, 600)
        assert right > left

    def test_nearer_points_project_further_from_the_centre(self, mvp):
        near, _ = _project(np.array([1.0, 0.0, 2.0]), mvp, 800, 600)
        far, _ = _project(np.array([1.0, 0.0, -2.0]), mvp, 800, 600)
        assert abs(near - 400) > abs(far - 400)

    def test_a_degenerate_w_is_dropped_rather_than_dividing(self):
        """A point on the camera plane makes w ~ 0; the guard catches it
        instead of raising or producing infinities."""
        mvp = np.zeros((4, 4))
        assert _project(np.array([1.0, 1.0, 1.0]), mvp, 800, 600) is None


class TestProjectionGeometry:
    """Properties that should hold for any camera, not just one setup."""

    @pytest.mark.parametrize('fov', [20.0, 45.0, 75.0])
    @pytest.mark.parametrize('size', [(800, 600), (1920, 1080), (400, 400)])
    def test_the_target_is_always_centred(self, fov, size):
        w, h = size
        cam = _Camera(pos=(2.0, 3.0, 4.0), target=(0.5, -0.5, 0.25), fov=fov)
        assert_near(_project(cam.target, _build_projection(cam, w, h), w, h),
                    (w // 2, h // 2))

    def test_moving_the_camera_back_shrinks_the_view(self):
        p = np.array([1.0, 0.0, 0.0])
        close = _project(p, _build_projection(_Camera(pos=(0, 0, 3)), 800, 600),
                         800, 600)
        away = _project(p, _build_projection(_Camera(pos=(0, 0, 12)), 800, 600),
                        800, 600)
        assert abs(away[0] - 400) < abs(close[0] - 400)

    def test_the_maths_matches_a_hand_computed_perspective(self):
        """One value checked against the formula rather than against the
        implementation, so a sign flip cannot pass unnoticed."""
        cam = _Camera(pos=(0, 0, 5), target=(0, 0, 0), fov=90.0)
        mvp = _build_projection(cam, 800, 800)
        # Shader convention: uv.y ∈ ±0.5, so the visible half-width
        # at depth 5 with fov 90° is 5 * 0.5 * tan(45°) = 2.5.
        # One metre right → x_ndc = 1 / 2.5 = 0.4.
        # A classic tan(fov/2)→NDC±1 matrix gave 0.2 and painted
        # at half the solid's screen radius (#3037).
        x, _ = _project(np.array([1.0, 0.0, 0.0]), mvp, 800, 800)
        expected = int((0.4 * 0.5 + 0.5) * 800)
        assert abs(x - expected) <= CENTRE_TOLERANCE
        assert math.isclose(cam.fov, 90.0)
        assert expected == 560

    def test_overlay_project_matches_the_shader_world_projector(self):
        """``_project`` and ``project_world_qt`` agree within one pixel.

        #3037: the overlay used a frustum twice as wide as the SDF
        shader. This pin fails on that matrix (classic x=480 vs
        shader x≈559.5 at this pose).
        """
        from kenforma.gpu.projection import project_world_qt

        cam = _Camera(pos=(0, 0, 5), target=(0, 0, 0), fov=90.0)
        point = np.array([1.0, 0.0, 0.0])
        overlay = _project(point, _build_projection(cam, 800, 800), 800, 800)
        solid = project_world_qt(
            point, 800, 800, cam.position(), cam.target, cam.fov)
        assert overlay is not None and solid is not None
        assert abs(overlay[0] - solid[0]) <= CENTRE_TOLERANCE
        assert abs(overlay[1] - solid[1]) <= CENTRE_TOLERANCE


class _SizedCamera:
    """``distance`` only — what the chrome-size helpers read."""

    def __init__(self, distance):
        self.distance = distance


class TestChromeSize:
    """#3037: origin / datum / active-frame quads keep the old screen
    footprint after the shader frustum. QA A2 mutants: floor back to
    0.08, active-frame back to 0.45 / 0.06, datum size inlined at 0.6.
    """

    def test_origin_plane_is_three_tenths_of_distance(self):
        assert _drawn_plane_size(_SizedCamera(1.0)) == pytest.approx(0.3)
        assert _drawn_plane_size(_SizedCamera(1.0)) != pytest.approx(0.6)

    def test_origin_plane_floor_is_four_centimetres(self):
        # 0.1 * 0.3 = 0.03, so the floor wins. The old 0.08 floor
        # would pass a 0.08 assertion here.
        assert _drawn_plane_size(_SizedCamera(0.1)) == pytest.approx(0.04)
        assert _drawn_plane_size(_SizedCamera(0.1)) != pytest.approx(0.08)

    def test_a_camera_without_distance_falls_back(self):
        assert _drawn_plane_size(_Camera()) == pytest.approx(0.12)
        assert _drawn_plane_size(None) == pytest.approx(0.12)

    def test_active_frame_is_half_the_old_heuristic(self):
        assert _active_frame_size(_SizedCamera(1.0)) == pytest.approx(0.225)
        assert _active_frame_size(_SizedCamera(1.0)) != pytest.approx(0.45)
        assert _active_frame_size(_SizedCamera(0.1)) == pytest.approx(0.03)
        assert _active_frame_size(_SizedCamera(0.1)) != pytest.approx(0.06)

    def test_datum_and_active_frame_use_the_helpers(self):
        import inspect
        import kenforma.ui.sketch_overlay as module

        datum = inspect.getsource(module.SketchOverlay._draw_datum_planes)
        assert '_drawn_plane_size' in datum
        assert '0.6' not in datum
        active = inspect.getsource(module.SketchOverlay._draw_active_frame)
        assert '_active_frame_size' in active
        assert '0.45' not in active
        assert '0.06' not in active


class TestHvInferenceLayout:
    """#3144 item 3: glyph flip at the right edge, dashed guide UV."""

    def test_default_offset_stays_ahead(self):
        dx, dy = hv_inference_glyph_offset(100.0, 627.0)
        assert dx == HV_INFERENCE_GLYPH_AHEAD_PX
        assert dy == HV_INFERENCE_GLYPH_UP_PX

    def test_right_edge_flips_the_offset(self):
        # UX critique: tip at x=620 of 627 put the "V" fully off-screen.
        tip_x, width = 620.0, 627.0
        assert tip_x + HV_INFERENCE_GLYPH_AHEAD_PX + HV_INFERENCE_GLYPH_W_PX > width
        dx, dy = hv_inference_glyph_offset(tip_x, width)
        assert dx == -HV_INFERENCE_GLYPH_AHEAD_PX
        assert dy == HV_INFERENCE_GLYPH_UP_PX
        assert 0.0 <= tip_x + dx <= width
        assert tip_x + dx + HV_INFERENCE_GLYPH_W_PX <= width

    def test_horizontal_guide_is_through_the_fixed_end(self):
        a, b = hv_inference_guide_uv((0.010, 0.020), 'H', span=1.0)
        assert a == (-0.990, 0.020)
        assert b == (1.010, 0.020)

    def test_vertical_guide_is_through_the_fixed_end(self):
        a, b = hv_inference_guide_uv((0.010, 0.020), 'V', span=1.0)
        assert a == (0.010, -0.980)
        assert b == (0.010, 1.020)
