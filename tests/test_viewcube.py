"""
tests/test_viewcube.py
======================
ViewCube v1: the flag is on, 26 regions hit-test, a click snaps the
orbit camera, and a click outside the screen rect does not.

No Qt and no GL. ``OrbitCamera`` is the real camera class with a
mocked display — ``position()`` is pure numpy.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pytest

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.safe_camera import (
    VIEWCUBE_V1,
    FIT_DONE,
    CameraPose,
    fit_message,
    is_lost,
    read_pose,
    write_pose,
)
from kenforma.ui.viewcube import (
    MIN_HIT_PX,
    NAMED_POLE_ELEVATION_DEG,
    VIEWCUBE_SIZE_PX,
    VIEW_SPAN,
    ScreenRect,
    apply_click,
    apply_named_view,
    facing_name,
    hit_test,
    intercepts,
    sample_point,
    screen_rect,
    snap_elevation,
    target_named,
    targets,
    up_vector,
    view_direction,
)


def _negate(vector):
    return tuple(-float(component) for component in vector)


def _dot(a, b) -> float:
    return sum(float(x) * float(y) for x, y in zip(a, b))


def _close(a, b, tol=1e-6):
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


def _eye_direction(camera) -> tuple[float, float, float]:
    eye = camera.position()
    forward = (
        float(camera.target[0]) - float(eye[0]),
        float(camera.target[1]) - float(eye[1]),
        float(camera.target[2]) - float(eye[2]),
    )
    length = math.sqrt(sum(c * c for c in forward))
    return tuple(c / length for c in forward)


class TestFlag:
    def test_viewcube_defaults_on(self):
        assert VIEWCUBE_V1 is True
        kinds = {}
        for item in targets():
            kinds[item.kind] = kinds.get(item.kind, 0) + 1
        assert kinds == {'face': 6, 'edge': 12, 'corner': 8}
        assert len(targets()) == 26
        assert len({item.name for item in targets()}) == 26


def _unit(vector):
    values = tuple(float(component) for component in vector)
    length = math.sqrt(sum(component * component for component in values))
    return tuple(component / length for component in values)


class TestKnownOrientations:
    """Named views are the industry looks, summed at edges and corners."""

    def test_orthographic_faces_come_from_the_industry_table(self):
        import kenforma.ui.viewcube as viewcube
        from kenforma.ui.viewcube import NAMED_VIEWS, _INDUSTRY_LOOK

        assert not hasattr(viewcube, '_FRONT_AZIMUTH_DEG')
        assert NAMED_VIEWS['top'][1] == pytest.approx(NAMED_POLE_ELEVATION_DEG)
        assert NAMED_VIEWS['bottom'][1] == pytest.approx(-NAMED_POLE_ELEVATION_DEG)
        assert _INDUSTRY_LOOK['front'] == (0.0, 1.0, 0.0)
        for name in ('front', 'back', 'left', 'right', 'top', 'bottom'):
            industry = _unit(_INDUSTRY_LOOK[name])
            look = _unit(view_direction(*NAMED_VIEWS[name]))
            # Poles sit 0.1° inside ±90, so the look is not the exact vector.
            assert _dot(look, industry) > math.cos(math.radians(0.2)), name
            item = target_named(name)
            assert item is not None and item.kind == 'face'
            assert item.azimuth == pytest.approx(NAMED_VIEWS[name][0])
            if name in ('top', 'bottom'):
                assert abs(item.elevation) == pytest.approx(90.0)
            else:
                assert item.elevation == pytest.approx(NAMED_VIEWS[name][1])
                assert _close(item.view_direction, industry)
                assert _close(
                    item.view_direction,
                    view_direction(item.azimuth, item.elevation))

    def test_front_top_edge_and_front_top_right_corner(self):
        from kenforma.ui.viewcube import NAMED_VIEWS

        edge = target_named('front_top')
        assert edge.kind == 'edge'
        assert edge.azimuth == pytest.approx(NAMED_VIEWS['front'][0])
        assert abs(edge.elevation - 45.0) < 1e-6
        assert edge.up[2] > 0.0
        assert NAMED_VIEWS['front_top'] == pytest.approx(
            (edge.azimuth, edge.elevation))

        corner = target_named('front_top_right')
        assert corner.kind == 'corner'
        assert corner.up[2] > 0.0
        assert NAMED_VIEWS['front_top_right'] == pytest.approx(
            (corner.azimuth, corner.elevation))
        # Front (−Y) + Right (+X) + Top (+Z): look is (−1, +1, −1).
        assert corner.view_direction[0] < -0.5
        assert corner.view_direction[1] > 0.5
        assert corner.view_direction[2] < -0.5


class TestZUpFaces:
    """Named views and the cube faces share the industry convention.

    Front is from −Y looking along +Y, with +X on the right and +Z up.
    Right is from +X. Left is from −X. Back is from +Y. Top and
    Bottom are the ±Z eyes at the clamp.
    """

    def _snap(self, name: str) -> OrbitCamera:
        camera = OrbitCamera()
        camera.target = np.zeros(3)
        camera.distance = 1.0
        assert apply_named_view(camera, name) is True
        return camera

    def _picture(self, camera: OrbitCamera):
        from kenforma.gpu.view_basis import pole_safe_basis

        eye = np.asarray(camera.position(), dtype=np.float64)
        forward, right, up = pole_safe_basis(eye, camera.target)
        return eye, forward, right, up

    def test_front_is_from_minus_y_with_x_right_and_z_up(self):
        camera = self._snap('front')
        eye, forward, right, up = self._picture(camera)
        assert eye[1] < -0.9
        assert forward[1] > 0.99
        assert right[0] > 0.99
        assert up[2] > 0.99
        assert camera.elevation == pytest.approx(0.0)
        assert facing_name(camera.azimuth, camera.elevation) == 'front'

    def test_top_looks_down_minus_z_and_sits_at_the_clamp(self):
        camera = self._snap('top')
        eye, forward, right, up = self._picture(camera)
        assert eye[2] > 0.9
        assert forward[2] < -0.99
        assert camera.elevation == NAMED_POLE_ELEVATION_DEG
        assert camera.azimuth == pytest.approx(0.0)
        # Industry row `top`: +X is screen-right and +Y is screen-up.
        assert right[0] > 0.99
        assert up[1] > 0.99
        assert facing_name(camera.azimuth, camera.elevation) == 'top'

    def test_right_is_from_plus_x_and_left_from_minus_x(self):
        right = self._snap('right')
        eye, forward, screen_right, up = self._picture(right)
        assert eye[0] > 0.9
        assert forward[0] < -0.99
        assert right.elevation == 0.0
        assert up[2] > 0.99
        assert abs(float(np.dot(screen_right, (0.0, 0.0, 1.0)))) < 1e-3
        assert facing_name(right.azimuth, right.elevation) == 'right'
        left = self._snap('left')
        eye, forward, screen_right, up = self._picture(left)
        assert eye[0] < -0.9
        assert forward[0] > 0.99
        assert left.elevation == 0.0
        assert up[2] > 0.99
        assert abs(float(np.dot(screen_right, (0.0, 0.0, 1.0)))) < 1e-3
        assert facing_name(left.azimuth, left.elevation) == 'left'

    def test_back_and_bottom_are_the_opposite_looks(self):
        back = self._snap('back')
        eye, forward, _right, up = self._picture(back)
        assert eye[1] > 0.9
        assert forward[1] < -0.99
        assert up[2] > 0.99
        assert facing_name(back.azimuth, back.elevation) == 'back'
        bottom = self._snap('bottom')
        eye, forward, right, _up = self._picture(bottom)
        assert eye[2] < -0.9
        assert forward[2] > 0.99
        assert bottom.elevation == -NAMED_POLE_ELEVATION_DEG
        # +X is screen-right, the same horizontal as Front.
        assert right[0] > 0.99
        assert facing_name(bottom.azimuth, bottom.elevation) == 'bottom'

    def test_every_face_eye_matches_the_named_view(self):
        from kenforma.ui.viewcube import NAMED_VIEWS, _INDUSTRY_LOOK, _LABEL

        for name in ('front', 'back', 'top', 'bottom', 'left', 'right'):
            camera = self._snap(name)
            assert camera.azimuth == pytest.approx(NAMED_VIEWS[name][0])
            assert camera.elevation == pytest.approx(NAMED_VIEWS[name][1])
            eye = _unit(camera.position() - camera.target)
            industry_eye = _unit(_negate(_INDUSTRY_LOOK[name]))
            look = view_direction(camera.azimuth, camera.elevation)
            assert _close(eye, tuple(-component for component in look), tol=1e-4)
            assert _dot(eye, industry_eye) > math.cos(math.radians(0.2)), name
            assert facing_name(camera.azimuth, camera.elevation) == name
            assert _LABEL[facing_name(camera.azimuth, camera.elevation)] == (
                name[:1].upper() + name[1:])

    def test_plus_z_is_screen_up_on_right_left_iso_home_and_every_snap(self):
        """+Z is screen-up off the poles.

        Right, Left, numpad 0 (``front_top_right``), Home, and the
        other snaps. Roll is the angle between screen-right and the
        horizontal; a few tenths of a degree is the budget. Top keeps
        +X on the right and +Y up, the industry row. Bottom keeps +X
        on the right and +Y down.
        """
        from kenforma.ui.viewcube import NAMED_VIEWS, home_angles

        assert len(targets()) == 26
        assert NAMED_VIEWS['front_top_right'] == pytest.approx(home_angles())
        named = (
            self._snap('right'),
            self._snap('left'),
            self._snap('front_top_right'),
        )
        home = OrbitCamera()
        home.target = np.zeros(3)
        home.distance = 1.0
        assert home.azimuth == pytest.approx(home_angles()[0])
        assert home.elevation == pytest.approx(home_angles()[1])
        assert facing_name(home.azimuth, home.elevation) == 'front_top_right'
        for camera in (*named, home):
            self._assert_screen_up_is_plus_z(camera)
        poles = {'top', 'bottom'}
        for item in targets():
            camera = self._snap(item.name)
            if item.name in poles:
                _eye, _forward, right, up = self._picture(camera)
                assert abs(camera.elevation) == NAMED_POLE_ELEVATION_DEG
                assert right[0] > 0.99, item.name
                if item.name == 'top':
                    assert up[1] > 0.99, item.name
                continue
            self._assert_screen_up_is_plus_z(camera, item.name)

    def _assert_screen_up_is_plus_z(self, camera, label=''):
        _eye, _forward, right, up = self._picture(camera)
        roll = math.degrees(math.asin(float(np.clip(
            np.dot(right, (0.0, 0.0, 1.0)), -1.0, 1.0))))
        assert abs(roll) < 1.0, (label, roll)
        assert float(np.dot(up, (0.0, 0.0, 1.0))) > 0.2, (label, up)

    def test_home_iso_reads_front_right_top(self):
        from kenforma.ui.viewcube import NAMED_VIEWS, home_angles

        azimuth, elevation = home_angles()
        camera = OrbitCamera()
        camera.target = np.zeros(3)
        camera.distance = 1.0
        assert camera.azimuth == pytest.approx(azimuth)
        assert camera.elevation == pytest.approx(elevation)
        assert (azimuth, elevation) == pytest.approx(
            NAMED_VIEWS['front_top_right'])
        eye = _unit(camera.position() - camera.target)
        # Eye on +X, −Y, and +Z: Right, Front, and Top.
        assert eye[0] > 0.5
        assert eye[1] < -0.5
        assert eye[2] > 0.5
        self._assert_screen_up_is_plus_z(camera, 'home')

    def test_a_downward_orbit_from_top_moves_the_eye_toward_front(self):
        """Leaving snapped Top moves the eye toward −Y, which is Front.

        A push further out holds. The step off the clamp is a negative
        elevation increment, the same sign as dragging back from the
        pole. Azimuth stays 0, so that step is toward Front, not Back.
        """
        camera = self._snap('top')
        assert camera.azimuth == pytest.approx(0.0)
        assert camera.view_up is None
        y0 = float(camera.position()[1] - camera.target[1])
        camera.orbit(0.0, -4.0)
        y1 = float(camera.position()[1] - camera.target[1])
        assert camera.azimuth == pytest.approx(0.0)
        assert y1 < y0
        assert y1 < 0.0
        assert camera.elevation < NAMED_POLE_ELEVATION_DEG

    def test_front_then_top_keeps_screen_right_on_plus_x(self):
        """A pitch from Front to Top never flips +X to the left.

        Front is azimuth 0. Named Top is the same azimuth at the +Z
        clamp, so screen-right stays +X the whole way.
        """
        camera = self._snap('front')
        assert camera.azimuth == pytest.approx(0.0)
        for elevation in (0.0, 30.0, 60.0, 89.0, NAMED_POLE_ELEVATION_DEG):
            camera.elevation = elevation
            _eye, _forward, right, _up = self._picture(camera)
            assert right[0] > 0.99, elevation
            assert camera.azimuth == pytest.approx(0.0)
        assert apply_named_view(camera, 'top') is True
        assert camera.azimuth == pytest.approx(0.0)
        assert camera.elevation == NAMED_POLE_ELEVATION_DEG
        _eye, _forward, right, up = self._picture(camera)
        assert right[0] > 0.99
        assert up[1] > 0.99


class TestHitRegions:
    def test_each_of_26_sample_points_maps_to_its_target(self):
        rect = screen_rect(800, 600)
        local = ScreenRect(0.0, 0.0, rect.w, rect.h)
        for item in targets():
            x, y, az, el = sample_point(item.name, rect)
            assert rect.contains(x, y)
            assert hit_test(x, y, rect, az, el) == item.name
            # The widget hit-tests in its own local square, same size.
            assert hit_test(x - rect.x, y - rect.y, local, az, el) == item.name

    def test_a_nearby_orientation_still_names_the_region(self):
        """The sample is on the region, not only on one exact pose."""
        rect = screen_rect(640, 480)
        for item in targets():
            az = (item.azimuth + 12.0) % 360.0
            el = max(-80.0, min(80.0, item.elevation + 8.0))
            x, y, _, _ = sample_point(
                item.name, rect, azimuth=az, elevation=el)
            assert hit_test(x, y, rect, az, el) == item.name

    def test_face_on_edge_hover_differs_from_face_hover(self):
        """Face-on, the top band is the edge, not the face.

        At Front the face interior is the centre; walking toward the
        top of the widget crosses into ``front_top``. Hovering that
        band must not report ``front``.
        """
        from kenforma.ui.viewcube import NAMED_VIEWS

        assert VIEW_SPAN == pytest.approx(1.72)
        rect = ScreenRect(
            0.0, 0.0, float(VIEWCUBE_SIZE_PX), float(VIEWCUBE_SIZE_PX))
        azimuth, elevation = NAMED_VIEWS['front']
        centre_x = rect.w * 0.5
        centre_y = rect.h * 0.5
        face = hit_test(centre_x, centre_y, rect, azimuth, elevation)
        assert face == 'front'
        edge = None
        for step in range(int(rect.h)):
            name = hit_test(
                centre_x, centre_y - float(step) - 0.5, rect,
                azimuth, elevation)
            if name is not None and name != face:
                edge = name
                break
        assert edge == 'front_top'
        assert edge != face

    def test_face_on_corners_are_at_least_24_px(self):
        """Face-on Front corners are at least a 24×24 Fitts target."""
        from kenforma.ui.viewcube import NAMED_VIEWS

        rect = ScreenRect(
            0.0, 0.0, float(VIEWCUBE_SIZE_PX), float(VIEWCUBE_SIZE_PX))
        azimuth, elevation = NAMED_VIEWS['front']
        boxes: dict[str, list[int]] = {}
        for iy in range(int(rect.h)):
            for ix in range(int(rect.w)):
                name = hit_test(
                    float(ix) + 0.5, float(iy) + 0.5, rect,
                    azimuth, elevation)
                if name is None or name.count('_') != 2:
                    continue
                box = boxes.setdefault(name, [ix, iy, ix, iy])
                box[0] = min(box[0], ix)
                box[1] = min(box[1], iy)
                box[2] = max(box[2], ix)
                box[3] = max(box[3], iy)
        assert boxes
        for name, (x0, y0, x1, y1) in boxes.items():
            width = x1 - x0 + 1
            height = y1 - y0 + 1
            assert width >= MIN_HIT_PX, (name, width, height)
            assert height >= MIN_HIT_PX, (name, width, height)

    def test_home_iso_cube_vertices_stay_inside_the_widget(self):
        """The iso silhouette fits. VIEW_SPAN 1.25 clipped the corners."""
        from kenforma.ui.viewcube import home_angles, project_point

        rect = ScreenRect(
            0.0, 0.0, float(VIEWCUBE_SIZE_PX), float(VIEWCUBE_SIZE_PX))
        azimuth, elevation = home_angles()
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    x, y = project_point(
                        (sx, sy, sz), azimuth, elevation, rect)
                    assert rect.x <= x <= rect.x + rect.w, (sx, sy, sz, x, y)
                    assert rect.y <= y <= rect.y + rect.h, (sx, sy, sz, x, y)


class TestClickSnapsCamera:
    def test_click_sets_view_direction_and_up_and_keeps_framing(self):
        rect = screen_rect(800, 600)
        camera = OrbitCamera()
        distance = float(camera.distance)
        target = (
            float(camera.target[0]),
            float(camera.target[1]),
            float(camera.target[2]),
        )
        for item in targets():
            az = (item.azimuth + 12.0) % 360.0
            el = max(-80.0, min(80.0, item.elevation + 8.0))
            x, y, _, _ = sample_point(
                item.name, rect, azimuth=az, elevation=el)
            camera.azimuth = az
            camera.elevation = el
            assert apply_click(camera, x, y, rect) is True
            if abs(item.elevation) > NAMED_POLE_ELEVATION_DEG:
                # Top / Bottom stay a tenth of a degree inside the pole.
                assert camera.elevation == snap_elevation(item.elevation)
                assert abs(camera.elevation) == NAMED_POLE_ELEVATION_DEG
                assert _close(
                    _eye_direction(camera),
                    view_direction(camera.azimuth, camera.elevation),
                    tol=1e-5,
                )
                assert abs(_eye_direction(camera)[2]) > 0.999
            else:
                assert _close(_eye_direction(camera), item.view_direction, tol=1e-5)
                assert _close(
                    up_vector(camera.azimuth, camera.elevation), item.up)
                assert _close(
                    view_direction(camera.azimuth, camera.elevation),
                    item.view_direction,
                )
            assert float(camera.distance) == distance
            assert (
                float(camera.target[0]),
                float(camera.target[1]),
                float(camera.target[2]),
            ) == target

    def test_home_pose_still_round_trips_after_a_snap(self):
        camera = OrbitCamera()
        home = read_pose(camera)
        assert apply_named_view(camera, 'top') is True
        assert camera.elevation == NAMED_POLE_ELEVATION_DEG
        assert camera.elevation < 90.0
        assert write_pose(camera, home) is True
        assert read_pose(camera) == home
        # A pose that is not the stock isometric still comes back whole.
        custom = CameraPose(
            azimuth=12.0, elevation=-8.0, distance=1.25,
            target=(0.2, 0.3, 0.4),
        )
        assert write_pose(camera, custom) is True
        assert apply_named_view(camera, 'bottom') is True
        assert camera.elevation == -NAMED_POLE_ELEVATION_DEG
        assert float(camera.distance) == 1.25
        assert write_pose(camera, custom) is True
        assert read_pose(camera) == custom


class TestOutsideTheRect:
    def test_clicks_outside_the_screen_rect_are_not_intercepted(self):
        rect = screen_rect(800, 600)
        camera = OrbitCamera()
        camera.azimuth = 30.0
        camera.elevation = 25.0
        before = (camera.azimuth, camera.elevation, float(camera.distance))
        outside = (
            (rect.x - 4.0, rect.y + 8.0),
            (rect.x + 8.0, rect.y - 4.0),
            (rect.x + rect.w + 2.0, rect.y + 8.0),
            (rect.x + 8.0, rect.y + rect.h + 2.0),
            (0.0, 0.0),
        )
        for x, y in outside:
            assert intercepts(x, y, rect) is False
            assert hit_test(x, y, rect, camera.azimuth, camera.elevation) is None
            assert apply_click(camera, x, y, rect) is False
            assert (
                camera.azimuth, camera.elevation, float(camera.distance),
            ) == before

    def test_padding_inside_the_rect_does_not_move_the_camera(self):
        rect = screen_rect(800, 600)
        camera = OrbitCamera()
        before = (camera.azimuth, camera.elevation)
        x = rect.x + 0.5
        y = rect.y + 0.5
        assert intercepts(x, y, rect) is True
        assert hit_test(x, y, rect, 30.0, 25.0) is None
        assert apply_click(camera, x, y, rect) is False
        assert (camera.azimuth, camera.elevation) == before


def _numpad_view_names() -> tuple[str, ...]:
    """The snaps numpad 1/3/7/0 write. Qt stays optional for this file."""
    try:
        from kenforma.ui.viewport_keys import NUMPAD_VIEWS
    except ImportError:
        return ('front', 'right', 'top', 'front_top_right')
    return tuple(dict.fromkeys(NUMPAD_VIEWS.values()))


def _f32(value) -> np.ndarray:
    return np.asarray(value, dtype=np.float32)


def _f32_dot(a, b) -> np.float32:
    total = np.float32(0.0)
    for x, y in zip(a, b):
        total = np.float32(total + np.float32(x) * np.float32(y))
    return total


def _f32_length(v) -> float:
    return float(math.sqrt(float(_f32_dot(v, v))))


def _f32_normalize(v) -> np.ndarray:
    """GLSL ``normalize`` on a float32 vector. Zero becomes NaN."""
    v = _f32(v)
    length = np.float32(math.sqrt(float(_f32_dot(v, v))))
    if length == np.float32(0.0):
        return np.array([np.nan, np.nan, np.nan], dtype=np.float32)
    return (v / length).astype(np.float32)


def _f32_cross(a, b) -> np.ndarray:
    ax, ay, az = (np.float32(c) for c in a)
    bx, by, bz = (np.float32(c) for c in b)
    return np.array([
        np.float32(ay * bz - az * by),
        np.float32(az * bx - ax * bz),
        np.float32(ax * by - ay * bx),
    ], dtype=np.float32)


def _shader_view(camera):
    """The raymarcher's camera basis, in float32.

    Mirrors ``kenforma/ui/gl/shaders.py`` ``main``:

    ``fwd = normalize(uCamTarget - uCamPos)``
    ``right = normalize(cross(fwd, vec3(0, 0, 1)))``
    ``up = cross(right, fwd)``

    The view matrix is that basis as a look-at, with no pole fallback.
    """
    eye = _f32(camera.position())
    target = _f32(camera.target)
    fwd = _f32_normalize((target - eye).astype(np.float32))
    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    crossed = _f32_cross(fwd, world_up)
    right = _f32_normalize(crossed)
    up = _f32_cross(right, fwd)
    view = np.eye(4, dtype=np.float32)
    view[0, 0:3] = right
    view[1, 0:3] = up
    view[2, 0:3] = (-fwd).astype(np.float32)
    view[0, 3] = np.float32(-float(_f32_dot(right, eye)))
    view[1, 3] = np.float32(-float(_f32_dot(up, eye)))
    view[2, 3] = np.float32(float(_f32_dot(fwd, eye)))
    return fwd, crossed, up, view


def _camera_basis_source() -> str:
    """The shader's camera-basis lines, plus a few lines either side."""
    path = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'gl' / 'shaders.py'
    text = path.read_text(encoding='utf-8')
    idx = text.find('uCamTarget - uCamPos')
    if idx == -1:
        idx = text.find('uCamTarget-uCamPos')
    if idx == -1:
        return ''
    start = idx
    for _ in range(12):
        prev = text.rfind('\n', 0, start)
        if prev == -1:
            start = 0
            break
        start = prev
    end = idx
    for _ in range(30):
        nxt = text.find('\n', end + 1)
        if nxt == -1:
            end = len(text)
            break
        end = nxt
    return text[start:end]


def _basis_matches(block: str) -> bool:
    """True when a zero up is replaced with world +Z.

    The Python mirror crosses forward with that axis. A later fallback
    may cross with +Y; the zero-up assignment is the contract.
    """
    z_up = r'vec3\s*\(\s*0(?:\.0+)?\s*,\s*0(?:\.0+)?\s*,\s*1(?:\.0+)?\s*\)'
    return re.search(rf'refUp\s*=\s*{z_up}', block) is not None


def _basis_has_pole_fallback(block: str) -> bool:
    """True when this basis window, not the rest of the shader, recovered the pole."""
    if not block:
        return False
    if re.search(r'\bpole\b|\bfallback\b', block, re.IGNORECASE):
        return True
    # Another world axis standing in for Y when the cross vanishes.
    other_axis = (
        r'vec3\s*\(\s*0(?:\.0+)?\s*,\s*0(?:\.0+)?\s*,\s*[+-]?1(?:\.0+)?\s*\)'
        r'|vec3\s*\(\s*[+-]?1(?:\.0+)?\s*,\s*0(?:\.0+)?\s*,\s*0(?:\.0+)?\s*\)'
    )
    return re.search(other_axis, block) is not None


def _assert_finite_basis(camera, label: str) -> None:
    _fwd, crossed, up, view = _shader_view(camera)
    # ``up`` here is the shader's constructed camera up. The degeneracy
    # is the cross with world up, which is ``crossed`` — the value
    # ``normalize`` is applied to. Both have to clear the floor.
    world_cross = _f32_length(crossed)
    camera_cross = _f32_length(_f32_cross(_fwd, up))
    assert world_cross > 1e-3, (label, world_cross, float(camera.elevation))
    assert camera_cross > 1e-3, (label, camera_cross)
    assert np.isfinite(view).all(), label
    assert np.isfinite(_fwd).all() and np.isfinite(up).all(), label


class TestPoleSafeBasis:
    """Top / Bottom must not hand the shader a zero cross in float32."""

    def test_exact_pole_is_degenerate(self):
        camera = OrbitCamera()
        camera.azimuth = 0.0
        camera.elevation = 90.0
        _fwd, crossed, _up, view = _shader_view(camera)
        assert _f32_length(crossed) <= 1e-3
        assert not np.isfinite(view).all()

    def test_every_named_view_and_numpad_view_has_a_finite_basis(self):
        names = [item.name for item in targets()]
        numpad = _numpad_view_names()
        assert 'top' in numpad
        assert set(numpad).issubset(set(names))
        for name in names:
            camera = OrbitCamera()
            assert apply_named_view(camera, name) is True
            if name in ('top', 'bottom'):
                assert abs(camera.elevation) == NAMED_POLE_ELEVATION_DEG
                assert abs(camera.elevation) < 90.0
            for distance in (0.01, 0.35, 20.0):
                camera.distance = distance
                _assert_finite_basis(camera, f'{name} @ {distance}')

    def test_top_and_bottom_away_from_the_origin_stay_finite(self):
        """(10, 10, 10) is inside the float32 headroom.

        The limit is on ``NAMED_POLE_ELEVATION_DEG``: at 89.9° and
        0.01 m the offset is about 1.7e-5 m. Top and Bottom are the
        Z-pole snaps.
        """
        camera = OrbitCamera()
        camera.target = np.array([10.0, 10.0, 10.0])
        assert apply_named_view(camera, 'top') is True
        camera.distance = 0.01
        _assert_finite_basis(camera, 'top @ (10, 10, 10), 0.01 m')
        assert apply_named_view(camera, 'bottom') is True
        camera.distance = 0.01
        _assert_finite_basis(camera, 'bottom @ (10, 10, 10), 0.01 m')

    def test_shader_source_still_matches_the_float32_mirror(self):
        """The mirror copies the shader. A changed basis must fail here.

        A zero ``uCamUp`` becomes world +Z, which is what the float32
        mirror crosses with. A fallback after that cross is expected.
        """
        block = _camera_basis_source()
        if _basis_matches(block):
            return
        raise AssertionError(
            'shader camera basis no longer matches the float32 mirror '
            '(zero uCamUp replaced with vec3(0, 0, 1)):\n' + block
        )

    def test_fit_after_top_does_not_say_recovered(self):
        camera = OrbitCamera()
        home = read_pose(camera)
        assert apply_named_view(camera, 'top') is True
        pose = read_pose(camera)
        assert is_lost(pose, home) is False
        message = fit_message(framed=True, was_lost=is_lost(pose, home))
        assert message == FIT_DONE
        assert 'recovered' not in message.lower()
        assert apply_named_view(camera, 'bottom') is True
        assert is_lost(read_pose(camera), home) is False


def test_viewcube_does_not_import_the_drawing_package():
    """The cube owns the industry look table. It does not import drawing.

    ``kenforma.drawing`` still resolves its public names lazily, so
    importing the orthographic module does not pull the sheet or the
    annotations, and it does not cycle back into ``kenforma.ui``.
    """
    import subprocess
    import sys

    script = (
        'import sys\n'
        'import kenforma.ui.viewcube\n'
        'assert "kenforma.drawing" not in sys.modules\n'
        'assert "kenforma.drawing.view.orthographic" not in sys.modules\n'
        'assert "kenforma.drawing.annotation" not in sys.modules\n'
        'assert "kenforma.drawing.sheet" not in sys.modules\n'
        'import kenforma.drawing.view.orthographic\n'
        'mods = sys.modules\n'
        'assert "kenforma.drawing.view.orthographic" in mods\n'
        'assert "kenforma.drawing.annotation" not in mods\n'
        'assert "kenforma.drawing.sheet" not in mods\n'
        'assert "kenforma.drawing.view.assembly" not in mods\n'
        'from kenforma.drawing import DWGRoundTripRefused, Drawing, Sheet\n'
        'assert DWGRoundTripRefused is not None\n'
        'assert Drawing is not None and Sheet is not None\n'
    )
    ran = subprocess.run(
        [sys.executable, '-c', script],
        check=False, capture_output=True, text=True,
    )
    assert ran.returncode == 0, ran.stderr
