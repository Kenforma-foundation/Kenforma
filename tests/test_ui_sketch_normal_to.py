"""
#2920 — entering a sketch looks normal to its plane.

Through the real window wiring, offscreen. Most tests stub the GL
widget with an OrbitCamera. ``test_real_gl_solid_pass_honours_ghost_flag``
constructs ``KenformaGLViewport()`` so the xvfb hardware step runs
this file. Entry, Exit Sketch, and unconsumed Enter are the same
keyPressEvent / _apply_sketch_plane / _exit_sketch paths the app uses.
Esc stays in the sketch (#2724); Exit Sketch and unconsumed Enter leave
and restore the pre-entry view (#2920 / #3110).
"""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._qt import release_current_gl_context_after_test  # noqa: F401
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QSettings, Qt               # noqa: E402
from PyQt6.QtGui import QKeyEvent                            # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.geometry.sketch_frame import SketchPlaneFrame  # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.color import ColorRegistry                     # noqa: E402
from kenforma.ui.gl.camera import OrbitCamera                # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.safe_camera import read_pose                # noqa: E402
from kenforma.geometry.face_frame import FaceFrame           # noqa: E402
from kenforma.ui.sketch_normal_to import (                   # noqa: E402
    AUTO_NORMAL_TO_SETTING,
    camera_frame_is_right_handed,
    coerce_auto_normal_to,
    ctrl_8_is_free,
    look_pose_for_plane,
    looks_along_plus_normal,
    write_pose_with_up,
)
from kenforma.ui.sketch_on_plane import (                    # noqa: E402
    SketchOnPlane,
    frame_from_face,
)
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    plane_is_visible,
    reset_plane_visibility,
    set_plane_visible,
)
from kenforma.units import UnitSystem, mm                    # noqa: E402

pytestmark = pytest.mark.display


class StubOverlay:
    def __init__(self):
        self.frames = []
        self.cleared = 0
        self.selected = []
        self._dim_other_sketches = False

    def set_sketch_frame(self, frame, label='', feature=None):
        self.frames.append((frame, label))
        self._active_label = label or ''
        self._sitting_feature = feature

    def clear_sketch_frame(self):
        self.cleared += 1
        self.frames.append(None)
        self.selected = []

    def set_selected_names(self, names):
        self.selected = list(names)

    def set_dynamic_mirror_axis(self, axis):
        return None

    def update(self):
        return None


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = StubOverlay()
        self._camera = OrbitCamera()
        self._sketch_ghost_solids = False

    def set_highlight_face(self, instance_idx, face=None):
        return True

    def clear_highlight_face(self):
        return None


def _live_part():
    part = Part(
        name='plate',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane)
    def first(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='first_outline',
        )
        return sk

    @part.sketch(part.XZ_plane)
    def second(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='second_outline',
        )
        return sk

    first()
    second()
    lifted = part.offset_plane(part.XY_plane, offset=12.0 * mm, name='Lifted')
    part._datum_planes['Lifted'] = lifted
    for feat in part.features:
        if getattr(feat, 'kind', '') == 'sketch':
            feat.visible = True
    return part


def _rotated_offset_frame():
    """Offset origin, normal rotated about +Y — not a principal plane."""
    angle = math.radians(35.0)
    c, s = math.cos(angle), math.sin(angle)
    ax_x = (c, 0.0, -s)
    ax_y = (0.0, 1.0, 0.0)
    normal = (s, 0.0, c)
    origin = (0.012, 0.008, 0.020)
    return SketchPlaneFrame(origin, ax_x, ax_y, normal)


def _minus_z_frame():
    return SketchPlaneFrame(
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, -1.0, 0.0),
        (0.0, 0.0, -1.0),
    )


def _key(window, key):
    window.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


def _assert_pose_restored(after, before):
    """Azimuth / elevation / distance / target match; up within ULP."""
    assert after is not None and before is not None
    assert after.azimuth == before.azimuth
    assert after.elevation == before.elevation
    assert after.distance == before.distance
    assert tuple(after.target) == tuple(before.target)
    if before.up is None:
        assert after.up is None
        return
    assert after.up is not None
    assert after.up == pytest.approx(before.up, abs=1e-12, rel=0)


def _undo_picture(window, part):
    chrome = window._chrome_undo_stack()
    source = getattr(window, '_source_undo', None)
    return (
        list(getattr(part, '_undo_stack', []) or []),
        list(getattr(chrome, '_undo_stack', []) or []) if chrome else [],
        list(getattr(chrome, '_redo_stack', []) or []) if chrome else [],
        getattr(source, 'can_undo', False) if source is not None else False,
        getattr(window, '_sketch_undo_depth', 0),
    )


def _seed_visibility(part):
    set_plane_visible(part.XY_plane, True)
    set_plane_visible(part.XZ_plane, True)
    set_plane_visible(part.YZ_plane, True)
    lifted = part._datum_planes['Lifted']
    set_plane_visible(lifted, True)
    return {
        'XY_plane': True,
        'XZ_plane': True,
        'YZ_plane': True,
        'Lifted': True,
    }


def _visibility_of(part):
    lifted = part._datum_planes['Lifted']
    return {
        'XY_plane': plane_is_visible(part.XY_plane),
        'XZ_plane': plane_is_visible(part.XZ_plane),
        'YZ_plane': plane_is_visible(part.YZ_plane),
        'Lifted': plane_is_visible(lifted),
    }


def _park_camera(window):
    cam = window._gl()._camera
    cam.azimuth = 37.0
    cam.elevation = 21.0
    cam.distance = 0.42
    cam.target[0], cam.target[1], cam.target[2] = 0.01, 0.02, 0.03
    cam.view_up = (0.0, 0.1, 0.995)
    return read_pose(cam)


def _finish(window):
    window._finish_sketch_entry_camera()


def _sit_standard(window, key):
    window._sketch_on_standard(key)
    _finish(window)
    return window._viewport.sketch_plane


def _sit_frame(window, identifier, frame):
    placed = SketchOnPlane(identifier, frame, 'plane')
    window._sketch_on_plane.start()
    window._apply_sketch_plane(placed)
    _finish(window)
    return window._viewport.sketch_plane


def _arm_esc_last_rung(window):
    window._enter_sketch_select()
    setter = getattr(window._viewport, 'set_selected_overlay_lines', None)
    if callable(setter):
        setter(())


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    reset_plane_visibility()
    settings_file = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    w = KenformaMainWindow()
    part = _live_part()
    w._last_part = part
    w._mate_result = SimpleNamespace(part=part, assembly=None)
    stub = StubGL()
    w._viewport._gl_widget = stub
    w._viewport._axis_triad_pref = True
    yield w
    reset_plane_visibility()
    closing(w, destroy=True)


@pytest.fixture
def part(window):
    return window._last_part


class TestEntryLooksAlongPlusNormal:

    def test_xy_plane_looks_from_plus_z(self, window, part):
        _park_camera(window)
        placed = _sit_standard(window, 'xy')
        cam = window._gl()._camera
        assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)
        assert camera_frame_is_right_handed(cam, placed.frame, atol=1e-6)
        assert float(cam.elevation) == pytest.approx(90.0, abs=1e-6)
        assert float(cam.distance) == pytest.approx(0.42)

    def test_xz_kernel_frame_is_rewritten_right_handed(self, window):
        placed = _sit_standard(window, 'xz')
        cam = window._gl()._camera
        assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)
        assert camera_frame_is_right_handed(cam, placed.frame, atol=1e-6)
        # Kernel XZ: ax_x × ax_y is −Y, stored normal is +Y.
        ax_x = placed.frame.ax_x
        ax_y = placed.frame.ax_y
        crossed = (
            ax_x[1] * ax_y[2] - ax_x[2] * ax_y[1],
            ax_x[2] * ax_y[0] - ax_x[0] * ax_y[2],
            ax_x[0] * ax_y[1] - ax_x[1] * ax_y[0],
        )
        assert crossed[1] < 0.0
        assert placed.frame.normal[1] > 0.0
        from kenforma.ui.sketch_normal_to import right_handed_basis
        basis = right_handed_basis(placed.frame)
        assert basis is not None
        _u, vertical, _n = basis
        assert vertical == pytest.approx(ax_y, abs=1e-6)
        assert cam.view_up == pytest.approx(ax_y, abs=1e-6)

    def test_minus_z_plane_looks_from_minus_z(self, window):
        frame = _minus_z_frame()
        placed = _sit_frame(window, 'bottom', frame)
        cam = window._gl()._camera
        assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)
        assert camera_frame_is_right_handed(cam, placed.frame, atol=1e-6)
        assert float(cam.elevation) == pytest.approx(-90.0, abs=1e-6)
        eye = tuple(float(c) for c in cam.position())
        assert eye[2] < float(cam.target[2])

    def test_yz_look_is_right_handed(self, window):
        placed = _sit_standard(window, 'yz')
        cam = window._gl()._camera
        assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)
        assert camera_frame_is_right_handed(cam, placed.frame, atol=1e-6)

    def test_face_plane_look_is_right_handed(self, window):
        face = FaceFrame(
            'plane', (0.0, 0.0, 0.008), normal=(0.0, 0.0, 1.0))
        frame = frame_from_face(face)
        placed = _sit_frame(window, 'Pad.top', frame)
        cam = window._gl()._camera
        assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)
        assert camera_frame_is_right_handed(cam, placed.frame, atol=1e-6)
        assert float(cam.elevation) == pytest.approx(90.0, abs=1e-6)

    def test_offset_rotated_datum_looks_along_its_normal(self, window, part):
        frame = _rotated_offset_frame()
        part._datum_planes['Tilted'] = SimpleNamespace(
            name='Tilted', plane=part.XY_plane.plane, offset=0.02,
            frame=frame)
        placed = _sit_frame(window, 'Tilted', frame)
        cam = window._gl()._camera
        assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)
        assert camera_frame_is_right_handed(cam, placed.frame, atol=1e-6)
        assert tuple(float(c) for c in cam.target) == pytest.approx(frame.origin)


class TestEntryHidesDimsAndGhosts:

    def test_other_planes_datums_and_axes_hide(self, window, part):
        seeded = _seed_visibility(part)
        window._viewport.set_axis_triad_visible(True)
        _sit_standard(window, 'xy')
        vis = _visibility_of(part)
        assert vis['XY_plane'] is True
        assert vis['XZ_plane'] is False
        assert vis['YZ_plane'] is False
        assert vis['Lifted'] is False
        assert window._viewport._axis_triad_pref is True
        assert window._viewport._axis_triad_session_hidden is True
        assert window._viewport._axis_triad_should_show() is False
        assert seeded['XZ_plane'] is True

    def test_other_sketches_dim_and_solids_ghost(self, window, part):
        _sit_standard(window, 'xy')
        assert window._viewport.sketch_others_dimmed is True
        assert window._viewport.sketch_solids_ghosted is True
        overlay = window._gl()._overlay
        assert overlay._dim_other_sketches is True
        assert window._gl()._sketch_ghost_solids is True
        names = {
            f.name: f.visible
            for f in part.features if getattr(f, 'kind', '') == 'sketch'
        }
        assert names
        assert all(names.values())


class TestRestoreOnEnterAndEsc:

    def test_enter_restores_camera_and_visibility_exactly(self, window, part):
        seeded = _seed_visibility(part)
        window._viewport.set_axis_triad_visible(True)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        live = read_pose(window._gl()._camera)
        assert (live.azimuth, live.elevation) != (before.azimuth, before.elevation)
        _key(window, Qt.Key.Key_Return)
        assert window._viewport.sketch_plane is None
        after = read_pose(window._gl()._camera)
        _assert_pose_restored(after, before)
        assert _visibility_of(part) == seeded
        assert window._viewport._axis_triad_pref is True
        assert window._viewport.sketch_others_dimmed is False
        assert window._viewport.sketch_solids_ghosted is False
        assert window._gl()._overlay._dim_other_sketches is False
        assert window._gl()._sketch_ghost_solids is False

    def test_esc_stays_and_exit_sketch_restores_view(self, window, part):
        seeded = _seed_visibility(part)
        window._viewport.set_axis_triad_visible(True)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        _arm_esc_last_rung(window)
        said = []
        window._statusbar.show_message = said.append
        _key(window, Qt.Key.Key_Escape)
        assert window._viewport.sketch_plane is not None
        assert window._sketch_on_plane.active is True
        assert said[-1] == "Esc doesn't leave the sketch. Use Exit Sketch."
        live = read_pose(window._gl()._camera)
        assert (live.azimuth, live.elevation) != (
            before.azimuth, before.elevation)
        window._sketch_clear_action.trigger()
        assert window._viewport.sketch_plane is None
        assert window._sketch_on_plane.active is False
        after = read_pose(window._gl()._camera)
        _assert_pose_restored(after, before)
        assert _visibility_of(part) == seeded
        assert window._viewport._axis_triad_pref is True
        assert window._viewport.sketch_others_dimmed is False
        assert window._viewport.sketch_solids_ghosted is False


class TestUndoStackUnchanged:

    def test_entry_exit_and_esc_push_nothing(self, window, part):
        _seed_visibility(part)
        before = _undo_picture(window, part)
        _park_camera(window)
        _sit_standard(window, 'xy')
        assert _undo_picture(window, part) == before
        _arm_esc_last_rung(window)
        _key(window, Qt.Key.Key_Escape)
        assert window._viewport.sketch_plane is not None
        assert _undo_picture(window, part) == before
        _key(window, Qt.Key.Key_Return)
        assert window._viewport.sketch_plane is None
        assert _undo_picture(window, part) == before
        _sit_standard(window, 'xy')
        _key(window, Qt.Key.Key_Return)
        assert _undo_picture(window, part) == before


class TestNormalToChord:

    def test_ctrl_8_is_not_assigned(self, window):
        from kenforma.ui.primary_chrome import CHORD_NORMAL_TO, command_by_key

        assert ctrl_8_is_free() is False
        action = window._normal_to_action
        assert action.shortcut().toString() == 'Ctrl+Shift+8'
        assert CHORD_NORMAL_TO == 'Ctrl+Shift+8'
        spec = command_by_key('normal_to')
        assert spec is not None
        assert spec.shortcut == 'Ctrl+Shift+8'
        from kenforma.ui.primary_chrome import HELP_CHORDS
        assert any(row.chord == 'Ctrl+Shift+8' for row in HELP_CHORDS)
        assert not any(row.chord == 'Ctrl+8' for row in HELP_CHORDS)

    def test_normal_to_looks_again_without_a_new_snapshot(self, window):
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        cam = window._gl()._camera
        cam.azimuth = 12.0
        cam.elevation = 8.0
        window._normal_to_action.trigger()
        _finish(window)
        assert looks_along_plus_normal(
            cam, window._viewport.sketch_plane.frame, atol=1e-6)
        oriented = read_pose(cam)
        _key(window, Qt.Key.Key_Return)
        _assert_pose_restored(read_pose(cam), oriented)
        assert (oriented.azimuth, oriented.elevation) != (
            before.azimuth, before.elevation)


class TestSittingSketchIsNotDimmed:

    def test_sitting_sketch_is_not_dimmed(self, window, part):
        from kenforma.ui.sketch_overlay import SketchOverlay

        _sit_standard(window, 'xy')
        overlay = SketchOverlay()
        overlay._active_label = 'XY'
        overlay._dim_other_sketches = True
        sketches = [
            feat for feat in part.features
            if getattr(feat, 'kind', '') == 'sketch'
        ]
        sitting = next(feat for feat in sketches if feat.name == 'first')
        other = next(feat for feat in sketches if feat.name == 'second')
        overlay._sitting_feature = sitting
        assert overlay._sketch_is_sitting(sitting) is True
        assert overlay._sketch_is_sitting(other) is False
        assert not (overlay._dim_other_sketches
                    and not overlay._sketch_is_sitting(sitting))
        assert (overlay._dim_other_sketches
                and not overlay._sketch_is_sitting(other))
        overlay.deleteLater()


class TestEnterGoesToActiveToolFirst:

    def test_enter_goes_to_active_tool_first(self, window):
        _sit_standard(window, 'xy')
        session = window._viewport._draw_session
        if session is None:
            from kenforma.ui.sketch_draw import SketchDrawSession
            session = SketchDrawSession(tool='line')
            window._viewport._draw_session = session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.04, 0.0), (20.0, 0.0))
        assert session.pending
        _key(window, Qt.Key.Key_Return)
        assert window._viewport.sketch_plane is not None
        assert window._viewport._draw_session.pending is True

        window._viewport._draw_session = None
        committed = []
        window._viewport.set_smart_dimension(True)
        window._smart_dimension_commit = lambda: committed.append('dim')
        _key(window, Qt.Key.Key_Return)
        assert committed == ['dim']
        assert window._viewport.sketch_plane is not None

        window._viewport.set_smart_dimension(False)
        window._gl()._triad_session = SimpleNamespace(active=True)
        window._commit_triad = lambda: committed.append('triad')
        _key(window, Qt.Key.Key_Return)
        assert committed == ['dim', 'triad']
        assert window._viewport.sketch_plane is not None

        window._gl()._triad_session = None
        _key(window, Qt.Key.Key_Return)
        assert window._viewport.sketch_plane is None


class TestIsolationSurvivesRerun:

    def test_isolation_survives_mid_sketch_rerun(self, window, part):
        _seed_visibility(part)
        _sit_standard(window, 'xy')
        assert window._viewport.sketch_solids_ghosted is True
        window._viewport.set_presentation_visible(True)
        window._viewport.set_sketch_session_display(
            dim_others=False, ghost_solids=False)
        window._viewport.set_axis_triad_session_hidden(False)
        assert window._reapply_sketch_entry_isolation() is True
        assert window._viewport.sketch_solids_ghosted is True
        assert window._viewport.sketch_others_dimmed is True
        assert window._viewport._presentation_visible is False
        assert window._viewport._axis_triad_session_hidden is True
        vis = _visibility_of(part)
        assert vis['XY_plane'] is True
        assert vis['XZ_plane'] is False


class TestNewOrOpenClearsSnapshot:

    def test_new_or_open_while_sitting_clears_snapshot(self, window, tmp_path):
        _sit_standard(window, 'xy')
        assert getattr(window, '_sketch_entry_session', None) is not None
        window._dirty = False
        window.new_document()
        assert getattr(window, '_sketch_entry_session', None) is None

        _sit_standard(window, 'xy')
        assert getattr(window, '_sketch_entry_session', None) is not None
        other = tmp_path / 'other.kenforma'
        other.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.part import Part\n'
            "part = Part(name='other')\n",
            encoding='utf-8',
        )
        window._run_now = lambda: None
        window._add_to_recent = lambda path: None
        window._load_file(other)
        assert getattr(window, '_sketch_entry_session', None) is None


class TestAxisTriadPrefUntouched:

    def test_axis_triad_hidden_without_touching_user_pref(self, window):
        window._viewport.set_axis_triad_visible(True)
        _sit_standard(window, 'xy')
        assert window._viewport._axis_triad_pref is True
        assert window._viewport._axis_triad_session_hidden is True
        assert window._viewport._axis_triad_should_show() is False
        _key(window, Qt.Key.Key_Return)
        assert window._viewport._axis_triad_pref is True
        assert window._viewport._axis_triad_session_hidden is False
        assert window._viewport._axis_triad_should_show() is True


class TestNormalToDisabled:

    def test_normal_to_disabled_without_sitting_plane(self, window):
        window._refresh_sketch_on_plane_actions()
        assert window._normal_to_action.isEnabled() is False
        _sit_standard(window, 'xy')
        assert window._normal_to_action.isEnabled() is True
        _key(window, Qt.Key.Key_Return)
        assert window._normal_to_action.isEnabled() is False


class TestAutoNormalToPreference:

    def test_pref_defaults_on_and_menu_label(self, window):
        action = window._auto_normal_to_action
        assert action.isCheckable() is True
        assert action.isChecked() is True
        assert action.text() == '&Auto Normal To'
        assert action.toolTip() == (
            'On sketch entry, look straight at the sketch plane '
            '(+X right, +Y up). Normal To still works when this is off.')
        view = None
        for top in window.menuBar().actions():
            menu = top.menu()
            if menu is not None and menu.title().replace('&', '') == 'View':
                view = menu
                break
        assert view is not None
        assert action in view.actions()
        assert window._normal_to_action in view.actions()
        assert coerce_auto_normal_to(
            window._settings().value(AUTO_NORMAL_TO_SETTING, True),
            default=True,
        ) is True

    def test_auto_normal_to_checked_by_default_on_an_empty_store(self, window):
        settings = window._settings()
        assert settings.contains(AUTO_NORMAL_TO_SETTING) is False
        assert window._auto_normal_to_action.isChecked() is True

    def test_off_keeps_camera_and_still_hides_planes(self, window, part):
        window._auto_normal_to_action.setChecked(False)
        seeded = _seed_visibility(part)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        _assert_pose_restored(read_pose(window._gl()._camera), before)
        vis = _visibility_of(part)
        assert vis['XY_plane'] is True
        assert vis['XZ_plane'] is False
        assert vis['YZ_plane'] is False
        assert vis['Lifted'] is False
        _key(window, Qt.Key.Key_Return)
        _assert_pose_restored(read_pose(window._gl()._camera), before)
        assert _visibility_of(part) == seeded

    def test_off_normal_to_action_still_orients(self, window):
        window._auto_normal_to_action.setChecked(False)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        cam = window._gl()._camera
        assert not looks_along_plus_normal(
            cam, window._viewport.sketch_plane.frame, atol=1e-3)
        window._normal_to_action.trigger()
        _finish(window)
        assert looks_along_plus_normal(
            cam, window._viewport.sketch_plane.frame, atol=1e-6)
        oriented = read_pose(cam)
        _key(window, Qt.Key.Key_Return)
        _assert_pose_restored(read_pose(cam), oriented)
        assert (oriented.azimuth, oriented.elevation) != (
            before.azimuth, before.elevation)

    def test_pref_persists_in_qsettings(self, window):
        window._auto_normal_to_action.setChecked(False)
        raw = window._settings().value(AUTO_NORMAL_TO_SETTING, True)
        assert coerce_auto_normal_to(raw, default=True) is False
        window._auto_normal_to_action.setChecked(True)
        raw = window._settings().value(AUTO_NORMAL_TO_SETTING, True)
        assert coerce_auto_normal_to(raw, default=True) is True

    def test_off_exit_keeps_an_orbit_made_during_the_sketch(self, window, part):
        window._auto_normal_to_action.setChecked(False)
        seeded = _seed_visibility(part)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        cam = window._gl()._camera
        cam.azimuth = float(before.azimuth) + 30.0
        cam.elevation = float(before.elevation)
        cam.distance = float(before.distance) + 0.08
        orbited = read_pose(cam)
        assert orbited is not None
        assert (orbited.azimuth, orbited.distance) != (
            before.azimuth, before.distance)
        _key(window, Qt.Key.Key_Return)
        after = read_pose(cam)
        assert after is not None
        assert after.azimuth == pytest.approx(orbited.azimuth, abs=1e-6)
        assert after.elevation == pytest.approx(orbited.elevation, abs=1e-6)
        assert after.distance == pytest.approx(orbited.distance, abs=1e-6)
        assert (after.azimuth, after.distance) != (
            before.azimuth, before.distance)
        assert _visibility_of(part) == seeded

    def test_on_exit_keeps_an_orbit_made_during_the_sketch(self, window, part):
        seeded = _seed_visibility(part)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        cam = window._gl()._camera
        live = read_pose(cam)
        assert live is not None
        assert (live.azimuth, live.elevation) != (
            before.azimuth, before.elevation)
        cam.azimuth = float(live.azimuth) + 30.0
        cam.elevation = float(live.elevation)
        cam.distance = float(live.distance) + 0.08
        orbited = read_pose(cam)
        _key(window, Qt.Key.Key_Return)
        after = read_pose(cam)
        assert after is not None
        assert after.azimuth == pytest.approx(orbited.azimuth, abs=1e-6)
        assert after.elevation == pytest.approx(orbited.elevation, abs=1e-6)
        assert after.distance == pytest.approx(orbited.distance, abs=1e-6)
        assert (after.azimuth, after.distance) != (
            before.azimuth, before.distance)
        assert _visibility_of(part) == seeded

    def test_off_normal_to_then_exit_keeps_the_oriented_camera(self, window):
        window._auto_normal_to_action.setChecked(False)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        window._normal_to_action.trigger()
        _finish(window)
        live = read_pose(window._gl()._camera)
        assert live is not None
        assert (live.azimuth, live.elevation) != (
            before.azimuth, before.elevation)
        _key(window, Qt.Key.Key_Return)
        _assert_pose_restored(read_pose(window._gl()._camera), live)


class TestPmiAndDatumsHide:

    def test_datum_axes_points_and_pmi_hide_and_restore(self, window, part):
        from kenforma.ui.sketch_overlay import SketchOverlay

        overlay = SketchOverlay()
        overlay.set_camera(window._gl()._camera)
        overlay.load_part(part)
        window._gl()._overlay = overlay

        overlay.set_presentation_visible(True)
        overlay.set_presentation_callouts((
            SimpleNamespace(kind='tolerance', label='FLATNESS'),
        ))
        window._viewport.set_presentation_visible(True)
        window._viewport.set_presentation_callouts(
            overlay._presentation_callouts)
        pmi_pref = window._settings().value('pmiVisible', True)

        def _layer(ov):
            return (
                ov.committed_dimensions_visible(),
                ov.pmi_visible(),
                tuple(ov.pmi_callouts()),
                bool(getattr(ov, '_hide_dimensions', False)),
            )

        before = _layer(overlay)
        assert before[0] is False
        assert before[3] is False
        assert before[1] is True and before[2]

        _sit_standard(window, 'xy')
        during = _layer(overlay)
        assert during[0] is True
        assert during[3] is True
        assert during[1] is False and during[2] == ()
        if hasattr(window, '_pmi_dock'):
            assert window._pmi_dock.isVisible() is False
        assert window._settings().value('pmiVisible', True) == pmi_pref

        _key(window, Qt.Key.Key_Return)
        after = _layer(overlay)
        assert after[0] is False
        assert after[3] is False
        assert after[1] is True and after[2] == before[2]
        assert window._settings().value('pmiVisible', True) == pmi_pref
        overlay.deleteLater()


class TestSnapAndReduceMotion:

    def test_snap_when_already_within_one_degree(self, window):
        from kenforma.geometry.sketch_frame import sketch_plane_frame

        cam = window._gl()._camera
        pose = look_pose_for_plane(sketch_plane_frame('XZ'), distance=0.42)
        assert pose is not None
        write_pose_with_up(cam, pose)
        cam.azimuth = (float(pose.azimuth) + 0.5) % 360.0
        window._sketch_on_standard('xz')
        session = window._sketch_entry_session
        assert session is not None
        assert session.anim is None
        assert looks_along_plus_normal(
            cam, window._viewport.sketch_plane.frame, atol=1e-6)

    def test_reduce_motion_skips_entry_animation(self, window, monkeypatch):
        monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
        _park_camera(window)
        window._sketch_on_standard('xy')
        session = window._sketch_entry_session
        assert session is not None
        assert session.anim is None
        assert looks_along_plus_normal(
            window._gl()._camera, window._viewport.sketch_plane.frame,
            atol=1e-6)

    def test_close_mid_entry_animation_does_not_crash(
            self, qapp, tmp_path, monkeypatch):
        """Hardware quick 37162799603: lerp after teardown must not abort."""
        reset_plane_visibility()
        settings_file = tmp_path / 'close-mid-anim.ini'

        def _settings(self):
            return QSettings(str(settings_file), QSettings.Format.IniFormat)

        monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
        monkeypatch.delenv('KENFORMA_REDUCE_MOTION', raising=False)
        w = KenformaMainWindow()
        part = _live_part()
        w._last_part = part
        w._mate_result = SimpleNamespace(part=part, assembly=None)
        w._viewport._gl_widget = StubGL()
        try:
            _park_camera(w)
            w._sketch_on_standard('xy')
            session = w._sketch_entry_session
            assert session is not None
            assert session.anim is not None
            closing(w, destroy=True)
            QApplication.processEvents()
        finally:
            reset_plane_visibility()

    def test_reduce_motion_setting_is_instant(self, window, monkeypatch):
        monkeypatch.delenv('KENFORMA_REDUCE_MOTION', raising=False)
        settings = window._settings()
        settings.setValue('reduceMotion', True)
        try:
            _park_camera(window)
            window._sketch_on_standard('yz')
            session = window._sketch_entry_session
            assert session is not None
            assert session.anim is None
            assert looks_along_plus_normal(
                window._gl()._camera, window._viewport.sketch_plane.frame,
                atol=1e-6)
        finally:
            settings.setValue('reduceMotion', False)


class TestRealGlGhost:

    def test_real_gl_solid_pass_honours_ghost_flag(self, qapp):
        pytest.importorskip('OpenGL.GL', reason='no OpenGL display')
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        from kenforma.ui.gl.viewport import KenformaGLViewport

        assert 'uniform float uSolidGhost' in _FRAG_TEMPLATE
        assert 'uSolidAlpha' not in _FRAG_TEMPLATE
        gl = KenformaGLViewport()
        try:
            assert gl.solid_draw_alpha() == pytest.approx(1.0)
            gl._sketch_ghost_solids = True
            assert gl.solid_draw_alpha() == pytest.approx(
                KenformaGLViewport.SKETCH_GHOST_ALPHA)
            gl._pick_mode = True
            assert gl.solid_draw_alpha() == pytest.approx(1.0)
            gl._pick_mode = False
            gl._sketch_ghost_solids = False
            assert gl.solid_draw_alpha() == pytest.approx(1.0)
        finally:
            try:
                gl.doneCurrent()
            except Exception:
                pass
            gl.hide()
            gl.deleteLater()
            QApplication.processEvents()

    def test_pick_at_hits_ghosted_solid_same_as_opaque(self, qapp):
        pytest.importorskip('OpenGL.GL', reason='no OpenGL display')
        from kenforma.gpu.face_pick import encode_instance_id
        from kenforma.ui.gl.viewport import KenformaGLViewport

        gl = KenformaGLViewport()
        try:
            gl._assembly_instances = [SimpleNamespace(name='block')]
            red, high = encode_instance_id(0)
            hit = (red, 0, 0, high)

            def fake_read(mx, my):
                gl._pick_mode = True
                try:
                    assert gl.solid_draw_alpha() == pytest.approx(1.0)
                    return hit
                finally:
                    gl._pick_mode = False

            gl._read_pick_pixel = fake_read
            gl._sketch_ghost_solids = True
            ghosted = gl.pick_at(40, 30)
            gl._sketch_ghost_solids = False
            opaque = gl.pick_at(40, 30)
            assert ghosted == opaque == 0
        finally:
            try:
                gl.doneCurrent()
            except Exception:
                pass
            gl.hide()
            gl.deleteLater()
            QApplication.processEvents()


class TestOffscreenCaptures:

    def test_offscreen_captures_xy_xz_yz_angled_and_face(
            self, window, part, tmp_path):
        shots = tmp_path / 'captures'
        shots.mkdir()
        # Hardware xvfb cannot write /opt/cursor; copy is best-effort.
        artifact_root = Path('/opt/cursor/artifacts/screenshots')
        try:
            artifact_root.mkdir(parents=True, exist_ok=True)
        except OSError:
            artifact_root = None
        window.resize(720, 480)
        window.show()
        QApplication.processEvents()

        cases = (
            ('xy', lambda: _sit_standard(window, 'xy')),
            ('xz', lambda: _sit_standard(window, 'xz')),
            ('yz', lambda: _sit_standard(window, 'yz')),
            ('angled', lambda: _sit_frame(
                window, 'Tilted', _rotated_offset_frame())),
            ('face', lambda: _sit_frame(
                window, 'Pad.top',
                frame_from_face(FaceFrame(
                    'plane', (0.0, 0.0, 0.008),
                    normal=(0.0, 0.0, 1.0))))),
        )
        written = []
        for name, sit in cases:
            if name == 'angled':
                part._datum_planes['Tilted'] = SimpleNamespace(
                    name='Tilted', plane=part.XY_plane.plane, offset=0.02,
                    frame=_rotated_offset_frame())
            _park_camera(window)
            QApplication.processEvents()
            before = shots / f'sketch_normal_to_{name}_before.png'
            during = shots / f'sketch_normal_to_{name}_during.png'
            after = shots / f'sketch_normal_to_{name}_after.png'
            assert window.grab().save(str(before))
            sit()
            QApplication.processEvents()
            assert window.grab().save(str(during))
            _key(window, Qt.Key.Key_Return)
            QApplication.processEvents()
            assert window.grab().save(str(after))
            for path in (before, during, after):
                assert path.is_file()
                assert path.stat().st_size > 0
                written.append(path)
                if artifact_root is not None:
                    dest = artifact_root / path.name
                    try:
                        dest.write_bytes(path.read_bytes())
                    except OSError:
                        pass
        assert len(written) == 15
