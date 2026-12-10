"""
#2920 — camera math and the Ctrl+8 refusal. No Qt.

The window wiring is ``tests/test_ui_sketch_normal_to.py``. This file
pins the frame construction the entry look uses: a right-handed
``n = ax_x × ax_y`` for XY, XZ and YZ, an angled plane, a face,
exact ±90° elevation, and the kernel's left-handed XZ table.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from kenforma.geometry.face_frame import FaceFrame
from kenforma.geometry.sketch_frame import (
    SketchPlaneFrame,
    sketch_plane_frame,
)
from kenforma.ui.box_select import project_aabb
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.safe_camera import CameraPose, read_pose
from kenforma.ui.sketch_normal_to import (
    AUTO_NORMAL_TO_SETTING,
    EntrySession,
    VisibilitySnapshot,
    auto_normal_to_enabled,
    camera_frame_is_right_handed,
    coerce_auto_normal_to,
    ctrl_8_is_free,
    entry_plane_visibility,
    look_pose_for_plane,
    looks_along_plus_normal,
    note_user_camera_adjust,
    poses_equivalent,
    refit_exit_scene,
    restore_entry,
    right_handed_basis,
    scene_bounds_valid,
    session_owns_camera,
    should_refit_exit,
    sketch_aabb_on_screen,
    write_pose_with_up,
)
from kenforma.ui.sketch_on_plane import frame_from_face

_ATOL = 1e-6


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _look(frame, distance=0.42):
    cam = OrbitCamera()
    pose = look_pose_for_plane(frame, distance=distance)
    assert pose is not None
    assert write_pose_with_up(cam, pose)
    return cam


def test_ctrl_8_is_taken_by_open_recent():
    assert ctrl_8_is_free() is False


def test_xy_look_is_plus_z_and_right_handed():
    frame = sketch_plane_frame('XY')
    pose = look_pose_for_plane(frame, distance=0.42)
    assert pose is not None
    assert pose.elevation == pytest.approx(90.0, abs=_ATOL)
    cam = _look(frame)
    assert looks_along_plus_normal(cam, frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, frame, atol=_ATOL)


def test_xz_kernel_table_is_rewritten_right_handed():
    frame = sketch_plane_frame('XZ')
    crossed = _cross(frame.ax_x, frame.ax_y)
    assert crossed[1] < 0.0
    assert frame.normal[1] > 0.0
    basis = right_handed_basis(frame)
    assert basis is not None
    u, v, n = basis
    rebuilt = _cross(u, v)
    assert _dot(rebuilt, n) > 1.0 - _ATOL
    assert v == pytest.approx(frame.ax_y, abs=_ATOL)
    assert u == pytest.approx(frame.ax_x, abs=_ATOL)
    pose = look_pose_for_plane(frame, distance=0.42)
    assert pose is not None
    assert pose.up == pytest.approx(frame.ax_y, abs=_ATOL)
    cam = _look(frame)
    assert looks_along_plus_normal(cam, frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, frame, atol=_ATOL)
    assert cam.view_up == pytest.approx(frame.ax_y, abs=_ATOL)


def test_yz_look_is_right_handed():
    frame = sketch_plane_frame('YZ')
    basis = right_handed_basis(frame)
    assert basis is not None
    u, v, n = basis
    assert _dot(_cross(u, v), n) > 1.0 - _ATOL
    cam = _look(frame)
    assert looks_along_plus_normal(cam, frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, frame, atol=_ATOL)


def test_minus_z_look_puts_the_eye_on_the_minus_z_side():
    frame = SketchPlaneFrame(
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, -1.0, 0.0),
        (0.0, 0.0, -1.0),
    )
    pose = look_pose_for_plane(frame, distance=0.42)
    assert pose is not None
    assert pose.elevation == pytest.approx(-90.0, abs=_ATOL)
    cam = _look(frame)
    assert looks_along_plus_normal(cam, frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, frame, atol=_ATOL)
    eye = tuple(float(c) for c in cam.position())
    assert eye[2] < float(cam.target[2])


def test_offset_rotated_datum_looks_along_plus_normal():
    angle = math.radians(35.0)
    c, s = math.cos(angle), math.sin(angle)
    frame = SketchPlaneFrame(
        (0.012, 0.008, 0.020),
        (c, 0.0, -s),
        (0.0, 1.0, 0.0),
        (s, 0.0, c),
    )
    cam = _look(frame, distance=0.5)
    assert looks_along_plus_normal(cam, frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, frame, atol=_ATOL)
    assert tuple(float(x) for x in cam.target) == frame.origin
    assert float(cam.distance) == 0.5


def test_face_plane_look_is_right_handed():
    face = FaceFrame(
        'plane', (0.0, 0.0, 0.008), normal=(0.0, 0.0, 1.0))
    frame = frame_from_face(face)
    assert frame is not None
    pose = look_pose_for_plane(frame, distance=0.42)
    assert pose is not None
    assert pose.elevation == pytest.approx(90.0, abs=_ATOL)
    cam = _look(frame)
    assert looks_along_plus_normal(cam, frame, atol=_ATOL)
    assert camera_frame_is_right_handed(cam, frame, atol=_ATOL)


def _parked_camera():
    cam = OrbitCamera()
    cam.azimuth = 37.0
    cam.elevation = 21.0
    cam.distance = 0.42
    cam.target[0], cam.target[1], cam.target[2] = 0.01, 0.02, 0.03
    cam.view_up = (0.0, 0.1, 0.995)
    return cam


def test_camera_pose_save_and_restore():
    cam = _parked_camera()
    saved = read_pose(cam)
    assert saved is not None
    frame = sketch_plane_frame('XY')
    look = look_pose_for_plane(frame, distance=saved.distance)
    assert look is not None
    assert write_pose_with_up(cam, look)
    live = read_pose(cam)
    assert live is not None
    assert (live.azimuth, live.elevation) != (saved.azimuth, saved.elevation)
    assert write_pose_with_up(cam, saved)
    restored = read_pose(cam)
    assert restored is not None
    assert restored.azimuth == saved.azimuth
    assert restored.elevation == saved.elevation
    assert restored.distance == saved.distance
    assert tuple(restored.target) == tuple(saved.target)
    assert restored.up == pytest.approx(saved.up, abs=1e-12, rel=0)


def test_entry_plane_visibility_hides_other_planes():
    names = ('XY_plane', 'XZ_plane', 'YZ_plane', 'Lifted')
    xy = SimpleNamespace(identifier='XY')
    vis = entry_plane_visibility(names, xy)
    assert vis == {
        'XY_plane': True,
        'XZ_plane': False,
        'YZ_plane': False,
        'Lifted': False,
    }
    lifted = SimpleNamespace(identifier='Lifted')
    vis = entry_plane_visibility(names, lifted)
    assert vis['Lifted'] is True
    assert vis['XY_plane'] is False


def test_visibility_snapshot_roundtrip():
    snap = VisibilitySnapshot(
        planes={'XY_plane': True, 'XZ_plane': True, 'Lifted': False},
        sketches={'first': True, 'second': False},
        axis_triad=True,
        ghost_solids=False,
        dim_others=False,
    )
    restored = VisibilitySnapshot(
        planes=dict(snap.planes),
        sketches=dict(snap.sketches),
        axis_triad=snap.axis_triad,
        ghost_solids=snap.ghost_solids,
        dim_others=snap.dim_others,
        presentation=snap.presentation,
        dimensions=snap.dimensions,
        datum_axes=snap.datum_axes,
        datum_points=snap.datum_points,
        pmi=snap.pmi,
    )
    assert restored.planes == snap.planes
    assert restored.sketches == snap.sketches
    assert restored.axis_triad is True
    assert restored.ghost_solids is False


def test_auto_normal_to_pref_defaults_on():
    assert AUTO_NORMAL_TO_SETTING == 'autoNormalTo'
    assert coerce_auto_normal_to(None) is True
    assert coerce_auto_normal_to(True) is True
    assert coerce_auto_normal_to(False) is False
    assert coerce_auto_normal_to('true') is True
    assert coerce_auto_normal_to('false') is False
    assert coerce_auto_normal_to('0') is False
    assert coerce_auto_normal_to(1) is True
    assert coerce_auto_normal_to(0) is False
    assert auto_normal_to_enabled(None) is True

    class _Settings:
        def __init__(self, raw):
            self.raw = raw

        def value(self, key, default=True):
            assert key == 'autoNormalTo'
            return self.raw

    window = SimpleNamespace(_settings=lambda: _Settings('false'))
    assert auto_normal_to_enabled(window) is False
    window = SimpleNamespace(_settings=lambda: _Settings(None))
    assert auto_normal_to_enabled(window) is True


def test_session_owns_camera_only_when_auto_look_is_untouched():
    parked = CameraPose(37.0, 21.0, 0.42, (0.01, 0.02, 0.03))
    looked = CameraPose(0.0, 90.0, 0.42, (0.0, 0.0, 0.0))
    orbited = CameraPose(30.0, 90.0, 0.50, (0.0, 0.0, 0.0))
    assert poses_equivalent(looked, CameraPose(360.0, 90.0, 0.42, (0.0, 0.0, 0.0)))
    assert not poses_equivalent(looked, orbited)

    auto = EntrySession(camera=parked, end_pose=looked, moved_camera=True)
    assert session_owns_camera(auto, looked) is True
    assert session_owns_camera(auto, orbited) is False

    off = EntrySession(camera=parked, moved_camera=False)
    assert session_owns_camera(off, parked) is False
    assert session_owns_camera(off, orbited) is False

    note_user_camera_adjust(auto, orbited)
    assert auto.user_adjusted is True
    assert session_owns_camera(auto, looked) is False


def test_should_refit_exit_only_when_fitted_latched_during_sit():
    """#3189: refit only when the snapshot was unfitted and a solid latched."""
    sitting = EntrySession(fitted_at_entry=False)
    already = EntrySession(fitted_at_entry=True)
    viewport = SimpleNamespace(document_camera_fitted=True)
    empty = SimpleNamespace(document_camera_fitted=False)
    assert should_refit_exit(sitting, viewport) is True
    assert should_refit_exit(already, viewport) is False
    assert should_refit_exit(sitting, empty) is False
    assert should_refit_exit(sitting, None) is False
    assert should_refit_exit(None, viewport) is False


def _restore_window(entry, *, fitted_at_entry, now_fitted, end_pose=None,
                    moved_camera=True, user_adjusted=False, assembly=None,
                    bounds=None, exit_aabb=None, widget_size=None):
    cam = OrbitCamera()
    assert write_pose_with_up(cam, entry)

    class _GL:
        def __init__(self):
            self._camera = cam
            self.fit_calls = 0
            self._assembly = assembly
            self._bounds = bounds
            self._width, self._height = widget_size or (None, None)

        def width(self):
            return self._width

        def height(self):
            return self._height

        def scene_bounds(self):
            return self._bounds

        def fit_scene(self):
            self.fit_calls += 1
            self._camera.distance = 0.91
            self._camera.target[0] = 0.42
            self._camera.azimuth = float(self._camera.azimuth) + 12.0
            return True

        def fit_bounds(self, lo, hi):
            self.fit_calls += 1
            self._camera.distance = 0.91
            self._camera.target[0] = 0.42
            return True

    gl = _GL()
    homes = []
    viewport = SimpleNamespace(
        document_camera_fitted=now_fitted,
        remember_home_pose=lambda: homes.append(read_pose(cam)) or True,
        _gl_widget=gl,
        _refresh_viewcube=lambda: None,
        _assembly=assembly,
    )
    looked = end_pose or CameraPose(0.0, 90.0, 0.3, (0.0, 0.0, 0.0))
    live = entry if not moved_camera else looked
    assert write_pose_with_up(cam, live)
    window = SimpleNamespace(
        _sketch_entry_session=EntrySession(
            camera=entry,
            visibility=None,
            end_pose=looked if moved_camera else None,
            moved_camera=moved_camera,
            user_adjusted=user_adjusted,
            fitted_at_entry=fitted_at_entry,
            exit_sketch_aabb=exit_aabb,
        ),
        _viewport=viewport,
        _gl=lambda: gl,
        _last_part=None,
        _mate_result=SimpleNamespace(assembly=assembly, part=None),
    )
    return window, gl, homes, cam


def test_restore_entry_refits_when_solid_appeared_while_sitting():
    """#3189: Exit keeps snapshot angles and fit_scene frames the solid."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == pytest.approx(entry.azimuth)
    assert live.elevation == pytest.approx(entry.elevation)
    assert gl.fit_calls == 1
    assert live.distance == pytest.approx(0.91)
    assert tuple(live.target)[0] == pytest.approx(0.42)
    assert homes
    home = homes[-1]
    assert home.azimuth == pytest.approx(entry.azimuth)
    assert home.distance == pytest.approx(0.91)


def test_restore_entry_keeps_exact_pose_when_already_fitted():
    """#3189: a fitted entry still restores the snapshot exactly."""
    entry = CameraPose(37.0, 21.0, 0.47, (0.11, 0.02, 0.03))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=True, now_fitted=True)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == entry.azimuth
    assert live.elevation == entry.elevation
    assert live.distance == entry.distance
    assert tuple(live.target) == tuple(entry.target)
    assert gl.fit_calls == 0
    assert homes == []


def test_restore_entry_keeps_exact_pose_when_no_solid_appeared():
    """#3189: no fitted latch — Exit is still the empty-document snapshot."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=False)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == entry.azimuth
    assert live.elevation == entry.elevation
    assert live.distance == entry.distance
    assert tuple(live.target) == tuple(entry.target)
    assert gl.fit_calls == 0
    assert homes == []


def test_refit_exit_scene_is_fit_scene_then_home():
    """#3189: the go_home-without-Home path is fit_scene, then remember."""
    entry = CameraPose(12.0, 8.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True)
    assert write_pose_with_up(cam, entry)
    assert refit_exit_scene(window) is True
    assert gl.fit_calls == 1
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == pytest.approx(entry.azimuth)
    assert live.distance == pytest.approx(0.91)
    assert homes


def test_scene_bounds_valid_rejects_empty_and_non_finite():
    """#3196: assembly Exit refit needs a non-empty finite AABB."""
    box = ((0.0, 0.0, 0.0), (0.04, 0.04, 0.008))
    assert scene_bounds_valid(box) is True
    assert scene_bounds_valid(None) is False
    assert scene_bounds_valid(((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))) is False
    assert scene_bounds_valid(((0.0, 0.0), (0.04, 0.04))) is False
    nan = float('nan')
    inf = float('inf')
    assert scene_bounds_valid(((0.0, 0.0, 0.0), (nan, 0.04, 0.008))) is False
    assert scene_bounds_valid(((0.0, 0.0, 0.0), (inf, 0.04, 0.008))) is False


def test_restore_entry_refits_assembly_when_bounds_are_valid():
    """#3196: assembly latch + valid scene_bounds reuses the part refit."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    bounds = ((0.4, 0.0, 0.0), (0.44, 0.04, 0.008))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True,
        assembly=object(), bounds=bounds)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == pytest.approx(entry.azimuth)
    assert live.elevation == pytest.approx(entry.elevation)
    assert gl.fit_calls == 1
    assert live.distance == pytest.approx(0.91)
    assert homes


def test_restore_entry_skips_assembly_refit_when_bounds_invalid():
    """#3196: missing / non-finite assembly bounds stay restore-only."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True,
        assembly=object(), bounds=None)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == entry.azimuth
    assert live.elevation == entry.elevation
    assert live.distance == entry.distance
    assert tuple(live.target) == tuple(entry.target)
    assert gl.fit_calls == 0
    assert homes == []


def test_restore_entry_refits_when_auto_off_and_unmoved():
    """#3196 / GPU N1: Auto off, live pose is entry — still refit."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True, moved_camera=False)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == pytest.approx(entry.azimuth)
    assert live.elevation == pytest.approx(entry.elevation)
    assert gl.fit_calls == 1
    assert live.distance == pytest.approx(0.91)
    assert homes


def test_restore_entry_keeps_auto_off_orbit():
    """#3196 / #2920: Auto off plus a user orbit keeps the live view."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True, moved_camera=False)
    orbited = CameraPose(10.0, 15.0, 0.55, (0.1, 0.2, 0.0))
    assert write_pose_with_up(cam, orbited)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == orbited.azimuth
    assert live.elevation == orbited.elevation
    assert live.distance == orbited.distance
    assert tuple(live.target) == tuple(orbited.target)
    assert gl.fit_calls == 0
    assert homes == []


def _aabb_fully_framed(cam, lo, hi, width, height, *, slop=1.5) -> bool:
    box = project_aabb(
        lo, hi, cam.position(), cam.target, float(cam.fov),
        float(width), float(height), up=cam.derived_up())
    if box is None:
        return False
    x0, y0, x1, y1 = box
    return (x0 >= -slop and x1 <= float(width) + slop
            and y0 >= -slop and y1 <= float(height) + slop)


def test_restore_entry_frames_narrow_viewport_aspect():
    """#3284: Exit at 692×818 uses widget aspect; span×2.2 spills L/R."""
    entry = CameraPose(315.0, 35.26438968275466, 0.3, (0.05, 0.05, 0.02))
    bounds = ((0.40, 0.00, 0.00), (0.44, 0.04, 0.008))
    width, height = 692, 818
    cam = OrbitCamera()
    assert write_pose_with_up(cam, entry)

    class _GL:
        def __init__(self):
            self._camera = cam
            self.fit_calls = 0
            self._bounds = bounds

        def width(self):
            return width

        def height(self):
            return height

        def scene_bounds(self):
            return self._bounds

        def fit_scene(self):
            self.fit_calls += 1
            lo, hi = self._bounds
            self._camera.fit(lo, hi, margin=2.2, min_span=0.005)
            return True

    gl = _GL()
    homes = []
    viewport = SimpleNamespace(
        document_camera_fitted=True,
        remember_home_pose=lambda: homes.append(read_pose(cam)) or True,
        _gl_widget=gl,
        _refresh_viewcube=lambda: None,
        _assembly=None,
    )
    window = SimpleNamespace(
        _sketch_entry_session=EntrySession(
            camera=entry,
            visibility=None,
            end_pose=CameraPose(0.0, 90.0, 0.3, (0.0, 0.0, 0.0)),
            moved_camera=True,
            user_adjusted=False,
            fitted_at_entry=False,
        ),
        _viewport=viewport,
        _gl=lambda: gl,
        _last_part=None,
        _mate_result=SimpleNamespace(assembly=None, part=None),
    )
    looked = CameraPose(0.0, 90.0, 0.3, (0.0, 0.0, 0.0))
    assert write_pose_with_up(cam, looked)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == pytest.approx(entry.azimuth)
    assert live.elevation == pytest.approx(entry.elevation)
    assert gl.fit_calls == 1
    assert live.distance > 0.04 * 2.2
    assert _aabb_fully_framed(cam, *bounds, width, height) is True
    assert homes
    assert homes[-1].distance == pytest.approx(live.distance)


def test_restore_entry_user_orbit_skips_refit_even_when_latched():
    """#2920 / UI F1: a sitting orbit keeps the live view, no Exit refit."""
    entry = CameraPose(37.0, 21.0, 0.3, (0.05, 0.05, 0.02))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=False, now_fitted=True, user_adjusted=True)
    orbited = CameraPose(10.0, 15.0, 0.55, (0.1, 0.2, 0.0))
    assert write_pose_with_up(cam, orbited)
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == orbited.azimuth
    assert live.distance == orbited.distance
    assert gl.fit_calls == 0
    assert homes == []


UNCONSUMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

profile()
"""

CONSUMED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""


def _sketch_feat(part, name='profile'):
    for feat in part.features:
        if feat.kind == 'sketch' and feat.name == name:
            return feat
    raise AssertionError(f'no sketch {name!r}')


def test_unconsumed_sketch_is_not_consumed():
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    part = execute_kenforma_source(UNCONSUMED)['part']
    assert sketch_is_consumed(part, _sketch_feat(part)) is False


def test_extruded_sketch_is_consumed():
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    part = execute_kenforma_source(CONSUMED)['part']
    assert sketch_is_consumed(part, _sketch_feat(part)) is True


def test_idle_policy_shows_unconsumed_and_hides_consumed():
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import apply_idle_sketch_visibility

    shown = execute_kenforma_source(UNCONSUMED)['part']
    hidden = execute_kenforma_source(CONSUMED)['part']

    def _host(part):
        viewport = SimpleNamespace(
            _user_sketch_visibility={},
            _part=part,
            sketch_plane=None,
            set_idle_sketches=lambda items: None,
        )
        return SimpleNamespace(
            _viewport=viewport, _last_part=part, _sketch_run=None)

    apply_idle_sketch_visibility(_host(shown), shown)
    assert _sketch_feat(shown).visible is True
    apply_idle_sketch_visibility(_host(hidden), hidden)
    assert _sketch_feat(hidden).visible is False


def test_idle_policy_respects_user_hide_and_show():
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import apply_idle_sketch_visibility

    shown = execute_kenforma_source(UNCONSUMED)['part']
    hidden = execute_kenforma_source(CONSUMED)['part']

    def _host(part, overrides):
        viewport = SimpleNamespace(
            _user_sketch_visibility=dict(overrides),
            _part=part,
            sketch_plane=None,
            set_idle_sketches=lambda items: None,
        )
        return SimpleNamespace(
            _viewport=viewport, _last_part=part, _sketch_run=None)

    apply_idle_sketch_visibility(_host(shown, {'profile': False}), shown)
    assert _sketch_feat(shown).visible is False
    apply_idle_sketch_visibility(_host(hidden, {'profile': True}), hidden)
    assert _sketch_feat(hidden).visible is True


def test_frame_for_idle_xy_plane():
    from kenforma.ui.sketch_normal_to import frame_for_idle_plane

    frame = frame_for_idle_plane(('plane', 'XY', 0.0))
    assert frame is not None
    assert frame.origin == pytest.approx((0.0, 0.0, 0.0))
    assert frame.normal == pytest.approx((0.0, 0.0, 1.0))


def test_override_keys_by_identity_not_function_name():
    """B1: hide survives a rename of a peer on the same plane (#3378)."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import (
        apply_idle_sketch_visibility,
        remember_user_sketch_visibility,
        sketch_identity,
    )

    two = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk
keep()

@part.sketch(part.XY_plane)
def rename_me(sk):
    sk.polyline(
        [(zero, zero), (20*mm, zero), (20*mm, 20*mm), (zero, 20*mm)],
        name='other_outline',
    )
    return sk
rename_me()
"""
    ns = execute_kenforma_source(two)
    part = ns['part']
    keep = _sketch_feat(part, 'keep')
    renamed = _sketch_feat(part, 'rename_me')
    ident_keep = sketch_identity(keep, source=two, name='keep')
    ident_other = sketch_identity(renamed, source=two, name='rename_me')
    assert ident_keep != ident_other

    viewport = SimpleNamespace(
        _user_sketch_visibility={},
        _part=part,
        sketch_plane=None,
        set_idle_sketches=lambda items: None,
    )
    host = SimpleNamespace(
        _viewport=viewport, _last_part=part, _sketch_run=None,
        _editor=SimpleNamespace(text=lambda: two),
        _file_path=None, _settings=lambda: None,
    )
    remember_user_sketch_visibility(host, keep, False)
    assert ident_keep in viewport._user_sketch_visibility
    assert 'keep' not in viewport._user_sketch_visibility

    apply_idle_sketch_visibility(host, part)
    assert keep.visible is False
    assert renamed.visible is True

    rewritten = two.replace('def rename_me', 'def other').replace(
        'rename_me()', 'other()')
    after = execute_kenforma_source(rewritten)['part']
    host._last_part = after
    host._editor = SimpleNamespace(text=lambda: rewritten)
    apply_idle_sketch_visibility(host, after)
    assert _sketch_feat(after, 'keep').visible is False
    assert _sketch_feat(after, 'other').visible is True


def test_visibility_persists_per_document_key():
    """B2: hide, persist, switch document, reload — hide is still there."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import (
        apply_idle_sketch_visibility,
        load_user_sketch_visibility,
        persist_user_sketch_visibility,
        remember_user_sketch_visibility,
        sketch_identity,
        switch_document_visibility,
    )

    class _Settings:
        def __init__(self):
            self.d = {}

        def setValue(self, key, value):
            self.d[key] = value

        def value(self, key, default=''):
            return self.d.get(key, default)

        def sync(self):
            return None

    shown = execute_kenforma_source(UNCONSUMED)['part']
    feat = _sketch_feat(shown)
    settings = _Settings()
    viewport = SimpleNamespace(
        _user_sketch_visibility={},
        _part=shown,
        sketch_plane=None,
        _visibility_doc_key=None,
        set_idle_sketches=lambda items: None,
    )
    host = SimpleNamespace(
        _viewport=viewport,
        _last_part=shown,
        _sketch_run=None,
        _editor=SimpleNamespace(text=lambda: UNCONSUMED),
        _file_path='/tmp/doc-a.kenforma',
        _settings=lambda: settings,
        _warm_document_id='aaaa',
    )
    remember_user_sketch_visibility(host, feat, False)
    persist_user_sketch_visibility(host)
    ident = sketch_identity(feat, source=UNCONSUMED, name='profile')
    stored = load_user_sketch_visibility(host, key='/tmp/doc-a.kenforma')
    assert stored[ident] is False

    host._file_path = '/tmp/doc-b.kenforma'
    switch_document_visibility(host)
    assert viewport._user_sketch_visibility == {}

    host._file_path = '/tmp/doc-a.kenforma'
    switch_document_visibility(host)
    apply_idle_sketch_visibility(host, shown)
    assert _sketch_feat(shown).visible is False


@pytest.mark.parametrize('kind,key,value', [
    ('extrude', 'sketch', 'profile'),
    ('cut_extrude', 'sketch', 'profile'),
    ('revolve', 'sketch', 'profile'),
    ('revolve', 'axis', 'profile'),
    ('sweep', 'spine', 'profile'),
    ('sweep', 'path_feature', 'profile'),
    ('sweep', 'sketch_start', 'profile'),
    ('loft', 'sketches', ['profile']),
    ('loft', 'guides', ['profile']),
])
def test_consumer_key_hides_sketch(kind, key, value):
    """B3: graph keys plus loft / sweep / revolve axis / hole profile."""
    from kenforma.part import FeatureNode
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    part = execute_kenforma_source(UNCONSUMED)['part']
    feat = _sketch_feat(part)
    part._features.append(FeatureNode(
        name='Consumer', kind=kind, params={key: value}))
    assert sketch_is_consumed(part, feat) is True


@pytest.mark.parametrize('src,name', [
    (CONSUMED, 'profile'),
    (
        """\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='rev')
zero = 0.0 * mm
h = 10.0 * mm
r = 8.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (r, zero), (r, h), (zero, h)],
        name='meridional',
    )
    return sk

part.revolve(sketch=profile, angle=360 * degree, name='Body')
""",
        'profile',
    ),
])
def test_extrude_positional_and_keyword_consume(src, name):
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    part = execute_kenforma_source(src)['part']
    assert sketch_is_consumed(part, _sketch_feat(part, name)) is True


def test_revolve_and_hole_consume_their_profile():
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    revolve = """\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='rev')
zero = 0.0 * mm
h = 10.0 * mm
r = 8.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (r, zero), (r, h), (zero, h)],
        name='meridional',
    )
    return sk

part.revolve(profile, angle=360 * degree, name='Body')
"""
    part = execute_kenforma_source(revolve)['part']
    assert sketch_is_consumed(part, _sketch_feat(part, 'profile')) is True

    hole = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def block(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(block, depth=8.0 * mm, name='Pad')
part.hole(
    part.plane_from_face('Pad.top'),
    center=(20.0 * mm, 20.0 * mm),
    size=8.0 * mm,
    through=True,
    name='H',
)
"""
    holed = execute_kenforma_source(hole)['part']
    internal = _sketch_feat(holed, 'H_sk')
    assert sketch_is_consumed(holed, internal) is True


def test_sweep_spine_from_source_consumes_the_path():
    """T4: a real ``spine=`` sweep, not a synthetic FeatureNode."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    src = """\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='elbow')

@part.sketch(part.XY_plane)
def path(sk):
    o = sk.point(0 * mm, 0 * mm, name='C')
    sk.arc(o, radius=20 * mm, start_angle=0 * degree,
           sweep_angle=90 * degree, name='spine')
    return sk

@part.sketch(part.XZ_plane)
def profile(sk):
    o = sk.point(20 * mm, 0 * mm, name='O')
    sk.circle(o, radius=5 * mm, name='pipe')
    return sk

part.sweep(profile, spine=path, name='Elbow')
"""
    part = execute_kenforma_source(src)['part']
    assert sketch_is_consumed(part, _sketch_feat(part, 'path')) is True
    assert sketch_is_consumed(part, _sketch_feat(part, 'profile')) is True


def test_loft_guide_from_source_consumes_the_rail():
    """T4: a real ``guides=`` loft, not a synthetic FeatureNode."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import sketch_is_consumed

    src = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
zero = 0.0 * mm
side = 20.0 * mm
top = 10.0 * mm

@part.sketch(part.XY_plane)
def large(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outer',
    )
    return sk

lifted = part.offset_plane(part.XY_plane, offset=20 * mm)

@part.sketch(lifted)
def small(sk):
    sk.polyline(
        [(top, top), (side - top, top), (side - top, side - top),
         (top, side - top)],
        name='inner',
    )
    return sk

@part.sketch(part.XZ_plane)
def rail(sk):
    a = sk.point(side, zero, name='a')
    b = sk.point(side - top, 20 * mm, name='b')
    sk.line(a, b, name='g0')
    return sk

rail()
part.loft(large, small, guides='rail', name='Duct')
"""
    part = execute_kenforma_source(src)['part']
    assert sketch_is_consumed(part, _sketch_feat(part, 'rail')) is True
    assert sketch_is_consumed(part, _sketch_feat(part, 'large')) is True
    assert sketch_is_consumed(part, _sketch_feat(part, 'small')) is True


def test_hide_follows_the_body_when_a_sketch_is_inserted_above():
    """B4: lineno alone must not steal a hide after a line shift."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import (
        _idents_match,
        apply_idle_sketch_visibility,
        remember_user_sketch_visibility,
        sketch_identity,
    )

    before = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk
keep()
"""
    after = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def other(sk):
    sk.polyline(
        [(zero, zero), (20*mm, zero), (20*mm, 20*mm), (zero, 20*mm)],
        name='other_outline',
    )
    return sk
other()

@part.sketch(part.XY_plane)
def keep(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='keep_outline',
    )
    return sk
keep()
"""
    shown = execute_kenforma_source(before)['part']
    keep = _sketch_feat(shown, 'keep')
    ident_keep = sketch_identity(keep, source=before, name='keep')
    viewport = SimpleNamespace(
        _user_sketch_visibility={},
        _part=shown,
        sketch_plane=None,
        set_idle_sketches=lambda items: None,
    )
    host = SimpleNamespace(
        _viewport=viewport, _last_part=shown, _sketch_run=None,
        _editor=SimpleNamespace(text=lambda: before),
        _file_path=None, _settings=lambda: None,
    )
    remember_user_sketch_visibility(host, keep, False)
    assert ident_keep in viewport._user_sketch_visibility

    shifted = execute_kenforma_source(after)['part']
    keep_after = _sketch_feat(shifted, 'keep')
    other = _sketch_feat(shifted, 'other')
    ident_keep_after = sketch_identity(keep_after, source=after, name='keep')
    ident_other = sketch_identity(other, source=after, name='other')
    assert ident_keep[0] == ident_other[0]
    assert ident_keep[0] != ident_keep_after[0]
    assert _idents_match(ident_keep, ident_other) is False
    assert _idents_match(ident_keep, ident_keep_after) is True

    host._last_part = shifted
    host._editor = SimpleNamespace(text=lambda: after)
    apply_idle_sketch_visibility(host, shifted)
    assert keep_after.visible is False
    assert other.visible is True
    assert ident_keep_after in viewport._user_sketch_visibility
    assert ident_other not in viewport._user_sketch_visibility
    assert ident_keep not in viewport._user_sketch_visibility


def test_rebind_moves_override_onto_the_post_write_identity():
    """B5: a draw restamps the body; the stored eye must follow."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import (
        apply_idle_sketch_visibility,
        rebind_user_sketch_visibility,
        remember_user_sketch_visibility,
        sketch_identity,
    )

    before = UNCONSUMED
    after = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    line = sk.line(A, B)
    return sk

profile()
"""
    shown = execute_kenforma_source(before)['part']
    feat = _sketch_feat(shown)
    old_ident = sketch_identity(feat, source=before, name='profile')
    viewport = SimpleNamespace(
        _user_sketch_visibility={},
        _part=shown,
        sketch_plane=None,
        set_idle_sketches=lambda items: None,
    )
    host = SimpleNamespace(
        _viewport=viewport, _last_part=shown, _sketch_run=None,
        _editor=SimpleNamespace(text=lambda: before),
        _file_path=None, _settings=lambda: None,
    )
    remember_user_sketch_visibility(host, feat, False)
    assert old_ident in viewport._user_sketch_visibility

    edited = execute_kenforma_source(after)['part']
    new_feat = _sketch_feat(edited)
    new_ident = sketch_identity(new_feat, source=after, name='profile')
    assert new_ident != old_ident
    host._last_part = edited
    host._editor = SimpleNamespace(text=lambda: after)
    apply_idle_sketch_visibility(host, edited)
    assert new_feat.visible is True

    rebind_user_sketch_visibility(host, old_ident, new_ident)
    apply_idle_sketch_visibility(host, edited)
    assert _sketch_feat(edited).visible is False
    assert new_ident in viewport._user_sketch_visibility
    assert old_ident not in viewport._user_sketch_visibility


def _idle_host(overrides=None, *, sketch=None):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    poly = SimpleNamespace(bounding_box_si=lambda: (0.0, 0.0, 0.04, 0.04))
    sketch = sketch or SimpleNamespace(_polylines={'outline': poly})
    part = SimpleNamespace(features=())
    viewport = SimpleNamespace(
        _user_sketch_visibility=dict(overrides or {}),
        _part=part,
        sketch_plane=None,
        set_idle_sketches=lambda items: None,
        _feature_tree_widget=None,
    )
    run = SimpleNamespace(
        idle_sketches={('profile', ('plane', 'XY', 0.0)): sketch},
        namespace={},
        part=part,
    )
    return SimpleNamespace(
        _viewport=viewport,
        _last_part=part,
        _sketch_run=run,
        _editor=None,
        _file_path=None,
        _settings=lambda: None,
    ), sketch_plane_frame('XY')


def test_idle_tree_items_keep_a_hidden_row():
    """#3416: a hide must not drop the tree row, only the stroke."""
    from kenforma.ui.sketch_normal_to import (
        idle_sketch_draw_items,
        idle_sketch_tree_items,
    )

    host, _frame = _idle_host()
    rows = idle_sketch_tree_items(host)
    assert len(rows) == 1
    assert rows[0].name == 'profile'
    assert rows[0].visible is True
    assert idle_sketch_draw_items(host)

    host._viewport._user_sketch_visibility[rows[0].ident] = False
    hidden = idle_sketch_tree_items(host)
    assert len(hidden) == 1
    assert hidden[0].visible is False
    assert idle_sketch_draw_items(host) == ()


def test_visible_idle_sketch_aabb_covers_the_profile():
    from kenforma.ui.sketch_normal_to import (
        set_all_sketch_visibility,
        visible_sketch_aabb,
    )

    host, _frame = _idle_host()
    box = visible_sketch_aabb(host)
    assert box is not None
    lo, hi = box
    assert hi[0] - lo[0] >= 0.039
    assert hi[1] - lo[1] >= 0.039

    set_all_sketch_visibility(host, False)
    assert visible_sketch_aabb(host) is None
    set_all_sketch_visibility(host, True)
    shown = visible_sketch_aabb(host)
    assert shown is not None
    assert shown[1][0] - shown[0][0] >= 0.039


def test_restore_entry_fits_when_edited_sketch_is_off_screen():
    """A1: Exit fits when the restored camera leaves the sketch off-screen."""
    entry = CameraPose(37.0, 21.0, 0.3, (8.0, 8.0, 8.0))
    box = ((0.0, 0.0, 0.0), (0.04, 0.04, 0.001))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=True, now_fitted=True, moved_camera=False,
        exit_aabb=box, widget_size=(800.0, 600.0))
    assert sketch_aabb_on_screen(window, box) is False
    assert restore_entry(window) is True
    assert gl.fit_calls == 1


def test_restore_entry_keeps_view_when_edited_sketch_is_on_screen():
    """A1: Exit keeps the restored camera when the sketch is already visible."""
    entry = CameraPose(0.0, 90.0, 0.35, (0.02, 0.02, 0.0))
    box = ((0.0, 0.0, 0.0), (0.04, 0.04, 0.001))
    window, gl, homes, cam = _restore_window(
        entry, fitted_at_entry=True, now_fitted=True, moved_camera=False,
        exit_aabb=box, widget_size=(800.0, 600.0))
    assert write_pose_with_up(cam, entry)
    assert sketch_aabb_on_screen(window, box) is True
    assert restore_entry(window) is True
    live = read_pose(cam)
    assert live is not None
    assert live.azimuth == entry.azimuth
    assert live.elevation == entry.elevation
    assert live.distance == entry.distance
    assert tuple(live.target) == tuple(entry.target)
    assert gl.fit_calls == 0


def test_show_all_does_not_force_consumed_sketches_visible():
    """A3: Show All must not write overrides that un-hide consumed sketches."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import (
        apply_idle_sketch_visibility,
        override_for_sketch,
        set_all_sketch_visibility,
        user_sketch_visibility,
    )

    src = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')
zero = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""
    part = execute_kenforma_source(src)['part']
    feat = _sketch_feat(part)
    viewport = SimpleNamespace(
        _user_sketch_visibility={},
        _part=part,
        sketch_plane=None,
        set_idle_sketches=lambda items: None,
        _feature_tree_widget=None,
    )
    host = SimpleNamespace(
        _viewport=viewport,
        _last_part=part,
        _sketch_run=None,
        _editor=SimpleNamespace(text=lambda: src),
        _file_path=None,
        _settings=lambda: None,
    )
    apply_idle_sketch_visibility(host, part)
    assert feat.visible is False
    set_all_sketch_visibility(host, True)
    feat = _sketch_feat(part)
    assert feat.visible is False
    assert override_for_sketch(host, feat) is None
    assert user_sketch_visibility(host) == {}


def test_sketch_uv_bbox_includes_ellipse_spline_and_slot():
    """A2: Fit AABB covers ellipses, splines, and slot stadiums."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import _sketch_uv_bbox, _slot_centres

    src = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')

@part.sketch(part.XY_plane)
def profile(sk):
    c = sk.point(80.0 * mm, 80.0 * mm, name='C')
    sk.ellipse(c, 15.0 * mm, 6.0 * mm, 0.0)
    sk.curve_points([
        (0.0 * mm, 120.0 * mm),
        (10.0 * mm, 130.0 * mm),
        (20.0 * mm, 120.0 * mm),
    ])
    a = sk.point(40.0 * mm, 10.0 * mm, name='SA')
    b = sk.point(60.0 * mm, 10.0 * mm, name='SB')
    p1 = sk.point(40.0 * mm, 14.0 * mm, name='P1')
    p2 = sk.point(60.0 * mm, 14.0 * mm, name='P2')
    p3 = sk.point(60.0 * mm, 6.0 * mm, name='P3')
    p4 = sk.point(40.0 * mm, 6.0 * mm, name='P4')
    sk.line(p4, p3)
    sk.line(p2, p1)
    sk.arc(a, 4.0 * mm, 90.0, 180.0)
    sk.arc(b, 4.0 * mm, -90.0, 180.0)
    return sk

profile()
"""
    part = execute_kenforma_source(src)['part']
    feat = _sketch_feat(part)
    sketch = (feat.params or {}).get('sketch')
    assert _slot_centres(sketch)
    box = _sketch_uv_bbox(sketch)
    assert box is not None
    umin, umax, vmin, vmax = box
    assert umin <= 0.065
    assert umax >= 0.094
    assert vmin <= 0.006
    assert vmax >= 0.129


def test_unconnected_equal_radius_half_arcs_are_not_a_slot():
    """A3: two free semicircles must not invent a stadium."""
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_normal_to import _slot_centres

    src = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pad')

@part.sketch(part.XY_plane)
def profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(80.0 * mm, 80.0 * mm, name='B')
    sk.arc(a, 5.0 * mm, 0.0, 180.0)
    sk.arc(b, 5.0 * mm, 0.0, 180.0)
    return sk

profile()
"""
    part = execute_kenforma_source(src)['part']
    feat = _sketch_feat(part)
    sketch = (feat.params or {}).get('sketch')
    assert _slot_centres(sketch) == []
