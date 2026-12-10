"""
tests/test_ui_rollback_camera.py
================================
The rollback bar, a later Run, suppress, and Edit ▸ Undo
re-upload geometry and must not move the camera. A part and an
assembly are the same rule.

Qt6, so the file carries the ``display`` marker. The cloud selection
deselects it. The GL widget is not constructed: ``load_part`` runs
unbound on a ``QWidget`` that holds a real ``OrbitCamera``, which is
why this file is excluded from the xvfb widget list.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                    # noqa: E402
from PyQt6.QtCore import QSettings                              # noqa: E402
from PyQt6.QtWidgets import QWidget                             # noqa: E402

from kenforma.assembly.clash import Clash                  # noqa: E402
from kenforma.ui.interference import ClashReport           # noqa: E402
from kenforma.ui.gl.camera import (                            # noqa: E402
    DISTANCE_MAX_M, EMPTY_DOCUMENT_DISTANCE, EMPTY_DOCUMENT_TARGET,
    FIT_DISTANCE_MIN_M, OrbitCamera,
)
from kenforma.ui.safe_camera import read_pose                 # noqa: E402
from kenforma.ui.gl.compiler import GlslSdfCompiler            # noqa: E402
from kenforma.ui.gl.viewport import KenformaGLViewport         # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow          # noqa: E402
from kenforma.ui.viewcube import home_angles, up_vector        # noqa: E402
from ._ui_window import closing, without_gl                    # noqa: E402

pytestmark = pytest.mark.display


# Two solids. The bar can park between them, so a step back drops
# geometry and a step forward puts it back. First open uses
# home_angles() (Front-Right-Top), not the constructor's azimuth 30.
_SOURCE = """\
# Classification: UNCONTROLLED

from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
reg = ColorRegistry()

part = Part(
    name='rollback_cam',
    units=units,
    material=Material.aluminum(),
    registry=reg,
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (40.0 * mm, 0.0 * mm),
        (40.0 * mm, 10.0 * mm),
        (0.0 * mm, 10.0 * mm),
    ])
    return sk

part.extrude(profile, depth=8.0 * mm, name='Boss')

@part.sketch(part.XY_plane, name='rib_profile')
def rib_profile(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (10.0 * mm, 0.0 * mm),
        (10.0 * mm, 30.0 * mm),
        (0.0 * mm, 30.0 * mm),
    ])
    return sk

part.extrude(rib_profile, depth=20.0 * mm, name='Rib')
"""

# A different solid: longest axis is Z, so its fit is not A's.
_SOURCE_TALL = """\
# Classification: UNCONTROLLED

from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
reg = ColorRegistry()

part = Part(
    name='tall_cam',
    units=units,
    material=Material.aluminum(),
    registry=reg,
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (10.0 * mm, 0.0 * mm),
        (10.0 * mm, 10.0 * mm),
        (0.0 * mm, 10.0 * mm),
    ])
    return sk

part.extrude(profile, depth=80.0 * mm, name='Column')
"""


class _CameraGL(QWidget):
    """Real ``load_part`` camera path, no OpenGL context.

    ``KenformaGLViewport.load_part`` is the method that frames on
    first load. Calling it unbound keeps that code under the test
    without constructing a ``QOpenGLWidget``.
    """

    scene_bounds = KenformaGLViewport.scene_bounds
    fit_bounds = KenformaGLViewport.fit_bounds
    fit_scene = KenformaGLViewport.fit_scene
    MIN_FITTABLE_SPAN_M = KenformaGLViewport.MIN_FITTABLE_SPAN_M
    _would_refit = KenformaGLViewport._would_refit
    _first_paint_lod_wanted = KenformaGLViewport._first_paint_lod_wanted
    begin_interactive_lod = KenformaGLViewport.begin_interactive_lod
    _frame_assembly_camera = KenformaGLViewport._frame_assembly_camera
    note_tlas_changed = KenformaGLViewport.note_tlas_changed
    note_visibility_changed = KenformaGLViewport.note_visibility_changed
    sync_product_hide = KenformaGLViewport.sync_product_hide
    _show_undrawn_notice = KenformaGLViewport._show_undrawn_notice

    def __init__(self):
        super().__init__()
        self._camera = OrbitCamera()
        self._compiler = GlslSdfCompiler()
        self._overlay = None
        self._assembly_materials = []
        self._assembly_instances = []
        self._part_ref = None
        self._sdf_glsl = ''
        self.keep_flags = []
        self.framed = []

    def load_part(self, part, *, keep_camera: bool = False):
        self.keep_flags.append(bool(keep_camera))
        framed = bool(KenformaGLViewport.load_part(
            self, part, keep_camera=keep_camera))
        self.framed.append(framed)
        return framed

    def load_assembly(self, assembly, *, keep_camera: bool = False):
        self.keep_flags.append(bool(keep_camera))
        framed = bool(KenformaGLViewport.load_assembly(
            self, assembly, keep_camera=keep_camera))
        self.framed.append(framed)
        return framed

    def context(self):
        # No QOpenGLWidget. A leftover current context from an earlier
        # real-GL test on a process-lifetime QApplication (L31) would
        # otherwise AttributeError in _release_scale_target_if_unused.
        return None

    def _rebuild_shader(self):
        return None


def _view(camera):
    """Position, target, up and fov as exact floats."""
    position = tuple(float(v) for v in camera.position())
    target = tuple(float(v) for v in camera.target)
    up = tuple(float(v) for v in up_vector(camera.azimuth, camera.elevation))
    return position, target, up, float(camera.fov)


def _assert_same(camera, pose):
    position, target, up, fov = _view(camera)
    assert position == pose[0]
    assert target == pose[1]
    assert up == pose[2]
    assert fov == pose[3]


def _pose(camera):
    position, target, up, fov = _view(camera)
    return position, target, up, fov, float(camera.distance)


def _assert_held(camera, pose):
    """Eye, target, up, fov and distance, exact.

    The keep path does not write the camera. The part tests use the
    same ``==`` on eye, target, up and fov.
    """
    eye, target, up, fov, distance = _pose(camera)
    assert eye == pose[0]
    assert target == pose[1]
    assert up == pose[2]
    assert fov == pose[3]
    assert distance == pose[4]


def _leave_default(camera):
    """Orbit, pan and a non-default fov. Not the load-time framing."""
    camera.orbit(80.0, -30.0)
    camera.pan(80.0, -40.0)
    camera.fov = 33.0


def _open_window(tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    store.setValue('projectsDir', str(projects))
    store.sync()
    with without_gl():
        return KenformaMainWindow()


def _install_camera(window):
    gl = _CameraGL()
    window._viewport._gl_widget = gl
    window._viewport._get_or_create_gl = lambda: gl
    return gl


def _load(window, tmp_path):
    path = tmp_path / 'rollback_cam.kenforma'
    path.write_text(_SOURCE, encoding='utf-8')
    window._load_file(path)
    window._run_timer.stop()
    recovery = getattr(window, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()
    part = window._last_part
    assert part is not None, 'the runner did not produce a part'
    names = tuple(f.name for f in part.features)
    assert names == ('profile', 'Boss', 'rib_profile', 'Rib'), names
    return part


def _active(window):
    return tuple(f.name for f in window._last_part.active_features)


def _click(qtbot, window, button):
    window.resize(1280, 800)
    window.show()
    tree = _tree(window)
    tree.show()
    tree._rollback_chrome.show()
    button.show()
    qtbot.waitUntil(
        lambda: button.isVisible() and button.isEnabled(), timeout=5000)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def _tree(window):
    return window._viewport._feature_tree_widget


def _expected_fit(part):
    """Target and distance ``OrbitCamera.fit`` writes for this part."""
    (xmin, ymin, zmin), (xmax, ymax, zmax) = part.bbox_si()
    lo = np.asarray((xmin, ymin, zmin), dtype=np.float64)
    hi = np.asarray((xmax, ymax, zmax), dtype=np.float64)
    probe = OrbitCamera()
    probe.fit(lo, hi, margin=2.2, min_span=0.005)
    azimuth, elevation = home_angles()
    return probe, float(azimuth), float(elevation)


def _assert_frames(camera, part):
    probe, azimuth, elevation = _expected_fit(part)
    assert tuple(float(v) for v in camera.target) == tuple(
        float(v) for v in probe.target)
    assert float(camera.distance) == float(probe.distance)
    assert float(camera.azimuth) == azimuth
    assert float(camera.elevation) == elevation
    # The eye is off the part, not sitting on the constructor target.
    assert float(camera.distance) > float(np.max(np.asarray(part.bbox_si()[1])
                                                  - np.asarray(part.bbox_si()[0])))
    assert FIT_DISTANCE_MIN_M <= float(camera.distance) <= DISTANCE_MAX_M


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    widget = _open_window(tmp_path, monkeypatch)
    qtbot.addWidget(widget)
    yield widget
    closing(widget, destroy=True)


class TestRollbackKeepsTheCamera:

    def test_back_forward_and_end_leave_the_view(self, qtbot, window, tmp_path):
        gl = _install_camera(window)
        assert _view(gl._camera) == _view(OrbitCamera())
        _load(window, tmp_path)
        assert gl.keep_flags == [False]
        fitted = _view(gl._camera)
        _leave_default(gl._camera)
        posed = _view(gl._camera)
        assert posed != fitted
        assert posed[3] == 33.0

        tree = _tree(window)
        full = gl._sdf_glsl
        assert 'Rib' in _active(window)

        # Back, onto the last feature. The rebuild still uploads.
        before = len(gl.keep_flags)
        _click(qtbot, window, tree._step_back_btn)
        assert gl.keep_flags[before:] == [True]
        _assert_same(gl._camera, posed)
        assert tree.rollback_feature_name == 'Rib'

        # Back again, so the next forward is not already the end,
        # and so a solid drops out of the upload.
        before = len(gl.keep_flags)
        _click(qtbot, window, tree._step_back_btn)
        assert gl.keep_flags[before:] == [True]
        _assert_same(gl._camera, posed)
        assert tree.rollback_feature_name == 'rib_profile'
        assert 'Rib' not in _active(window)
        assert 'Boss' in _active(window)
        assert gl._sdf_glsl != full

        # Forward one feature.
        before = len(gl.keep_flags)
        _click(qtbot, window, tree._step_fwd_btn)
        assert gl.keep_flags[before:] == [True]
        _assert_same(gl._camera, posed)
        assert tree.rollback_feature_name == 'Rib'
        assert 'Rib' in _active(window)

        # To the end: every feature built, bar idle.
        before = len(gl.keep_flags)
        _click(qtbot, window, tree._rebuild_all_btn)
        assert gl.keep_flags[before:] == [True]
        _assert_same(gl._camera, posed)
        assert tree.rollback_feature_name is None
        assert 'Rib' in _active(window)
        assert gl._sdf_glsl == full


class TestFirstLoadFits:

    def test_the_first_load_frames_the_part(self, window, tmp_path):
        gl = _install_camera(window)
        before = _view(gl._camera)
        assert before == _view(OrbitCamera())
        part = _load(window, tmp_path)
        assert gl.keep_flags == [False]
        after = _view(gl._camera)
        assert after != before
        assert after[0] != before[0]
        assert after[1] != before[1]
        _assert_frames(gl._camera, part)
        assert window._viewport.document_camera_fitted is True
        assert window._viewport.home_pose is not None


class TestFitAndHomeAfterRollback:

    def test_fit_and_home_still_frame(self, qtbot, window, tmp_path):
        gl = _install_camera(window)
        part = _load(window, tmp_path)
        _assert_frames(gl._camera, part)
        home = window._viewport.home_pose
        fitted = _view(gl._camera)
        assert home is not None

        _leave_default(gl._camera)
        held = _view(gl._camera)
        tree = _tree(window)
        _click(qtbot, window, tree._step_back_btn)
        _click(qtbot, window, tree._step_back_btn)
        _assert_same(gl._camera, held)
        assert window._viewport.home_pose == home

        # Selection follows the bar. Clear it so Fit frames the
        # loaded scene, which is the view-wide Fit row.
        window._selected_feature_name = ''
        away = _view(gl._camera)
        gl._camera.pan(120.0, 40.0)
        assert _view(gl._camera) != away
        pre_fit = _view(gl._camera)
        azimuth = float(gl._camera.azimuth)
        elevation = float(gl._camera.elevation)
        window._fit_to_view()
        rolled = window._last_part
        probe = OrbitCamera()
        lo, hi = rolled.bbox_si()
        probe.fit(lo, hi, margin=2.2, min_span=0.005)
        assert tuple(float(v) for v in gl._camera.target) == tuple(
            float(v) for v in probe.target)
        assert float(gl._camera.distance) == float(probe.distance)
        assert float(gl._camera.azimuth) == azimuth
        assert float(gl._camera.elevation) == elevation
        assert _view(gl._camera) != pre_fit
        assert float(gl._camera.fov) == 33.0

        gl._camera.orbit(-50.0, 20.0)
        gl._camera.pan(-30.0, 15.0)
        assert _view(gl._camera)[:3] != fitted[:3]
        window._go_home()
        position, target, up, fov = _view(gl._camera)
        assert position == fitted[0]
        assert target == fitted[1]
        assert up == fitted[2]
        # Home restores the load-time orbit. It does not rewrite fov.
        assert fov == 33.0
        assert window._viewport.home_pose == home


def _file_new(window):
    window._new_action.trigger()


def _stop_runs(window):
    window._run_timer.stop()
    recovery = getattr(window, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()


def _mark_clean(window):
    """qtbot closes the window before the fixture can.

    closeEvent asks about a dirty buffer with a modal, and offscreen
    has nobody to answer it. An assembly Run also starts the clash
    pool; shut it down so the next test does not inherit the worker.
    """
    window._dirty = False
    _stop_runs(window)
    checker = getattr(window, '_interference_checker', None)
    shutdown = getattr(checker, 'shutdown', None)
    if callable(shutdown):
        shutdown()


def _replace_and_run(window, source):
    """Put ``source`` in the editor and run this document once."""
    window._editor.setText(source)
    _stop_runs(window)
    window._run()


def _click_rollback(window, button):
    """Press a rollback-bar button with QTest, not pytest-qt."""
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    window.resize(1280, 800)
    window.show()
    tree = _tree(window)
    tree.show()
    tree._rollback_chrome.show()
    button.show()
    app = QApplication.instance()
    waited = 0
    while waited <= 5000:
        app.processEvents()
        if button.isVisible() and button.isEnabled():
            break
        QTest.qWait(20)
        waited += 20
    else:
        raise AssertionError('rollback button did not become ready')
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    app.processEvents()


def test_fittable_span_matches_the_gl_loader():
    """#3186 / GPU N5: UI floor stays locked to the GL loader's span."""
    from kenforma.ui.viewport import _FITTABLE_SPAN_M

    assert _FITTABLE_SPAN_M == KenformaGLViewport.MIN_FITTABLE_SPAN_M


class TestFileNewThenFirstRunFrames:

    def test_file_new_then_the_first_run_frames_the_part(self, window):
        """File → New frames empty space and must not latch Home.

        The first Run that has a solid frames that solid. Target and
        distance both move, and Home is that fitted pose. A rollback
        after that keeps the camera.
        """
        gl = _install_camera(window)
        try:
            _file_new(window)
            assert gl.keep_flags == [False]
            assert gl.framed == [False]
            assert window._viewport.document_camera_fitted is False
            assert window._viewport.home_pose is None
            empty_target = tuple(float(v) for v in gl._camera.target)
            empty_distance = float(gl._camera.distance)
            assert empty_target == tuple(float(v) for v in EMPTY_DOCUMENT_TARGET)
            assert empty_distance == float(EMPTY_DOCUMENT_DISTANCE)

            before = len(gl.keep_flags)
            _replace_and_run(window, _SOURCE)
            part = window._last_part
            assert part is not None
            assert part.n_features > 0
            assert gl.keep_flags[before:] == [False]
            assert gl.framed[before:] == [True]
            assert gl.keep_flags[-1] is False
            assert tuple(float(v) for v in gl._camera.target) != empty_target
            assert float(gl._camera.distance) != empty_distance
            _assert_frames(gl._camera, part)
            home = window._viewport.home_pose
            assert home is not None
            assert home == read_pose(gl._camera)
            assert window._viewport.document_camera_fitted is True

            _leave_default(gl._camera)
            posed = _view(gl._camera)
            tree = _tree(window)
            _click_rollback(window, tree._step_back_btn)
            assert gl.keep_flags[-1] is True
            _assert_same(gl._camera, posed)
            assert window._viewport.home_pose == home
        finally:
            _mark_clean(window)


class TestFailedBBoxDoesNotLatch:

    def test_a_failed_bounding_box_does_not_mark_the_document_fitted(
            self, window, monkeypatch):
        gl = _install_camera(window)
        try:
            _file_new(window)
            assert window._viewport.document_camera_fitted is False
            held = _view(gl._camera)

            from kenforma.runner import KenformaRunner
            result = KenformaRunner().run_source(_SOURCE)
            part = result.part
            assert part is not None and part.n_features > 0

            def _fail():
                raise ValueError('bbox failed')

            monkeypatch.setattr(part, 'bbox_si', _fail)
            before = len(gl.framed)
            window._viewport.load_part(
                part,
                keep_camera=bool(window._viewport.document_camera_fitted),
            )
            assert gl.keep_flags[before:] == [False]
            assert gl.framed[before:] == [False]
            assert window._viewport.document_camera_fitted is False
            assert window._viewport.home_pose is None
            _assert_same(gl._camera, held)
        finally:
            _mark_clean(window)


class TestLaterRunKeepsTheCamera:

    def test_an_edit_then_run_keeps_the_posed_view(self, window, tmp_path):
        """After the first fit, a later Run does not re-fit or rewrite Home."""
        gl = _install_camera(window)
        try:
            _load(window, tmp_path)
            assert gl.keep_flags[-1] is False
            home = window._viewport.home_pose
            assert home is not None
            _leave_default(gl._camera)
            posed = _view(gl._camera)
            source = window._editor.text()
            assert 'depth=8.0 * mm' in source
            window._editor.setText(source.replace(
                'depth=8.0 * mm', 'depth=80.0 * mm', 1))
            _stop_runs(window)
            window._run()
            assert gl.keep_flags[-1] is True
            _assert_same(gl._camera, posed)
            assert window._viewport.home_pose == home
            part = window._last_part
            (lo, hi) = part.bbox_si()
            assert float(hi[2] - lo[2]) > 0.05
        finally:
            _mark_clean(window)


class TestRearmPaths:

    def test_a_different_file_frames_and_replaces_home(
            self, window, tmp_path):
        gl = _install_camera(window)
        try:
            path_a = tmp_path / 'a.kenforma'
            path_b = tmp_path / 'b.kenforma'
            path_a.write_text(_SOURCE, encoding='utf-8')
            path_b.write_text(_SOURCE_TALL, encoding='utf-8')
            window._load_file(path_a)
            _stop_runs(window)
            assert gl.keep_flags[-1] is False
            home_a = window._viewport.home_pose
            _leave_default(gl._camera)
            window._load_file(path_b)
            _stop_runs(window)
            assert gl.keep_flags[-1] is False
            part_b = window._last_part
            assert part_b is not None
            assert part_b.name == 'tall_cam'
            _assert_frames(gl._camera, part_b)
            assert window._viewport.home_pose == read_pose(gl._camera)
            assert window._viewport.home_pose != home_a
        finally:
            _mark_clean(window)

    def test_reloading_the_same_path_keeps_the_camera(
            self, window, tmp_path):
        gl = _install_camera(window)
        try:
            path = tmp_path / 'a.kenforma'
            path.write_text(_SOURCE, encoding='utf-8')
            window._load_file(path)
            _stop_runs(window)
            assert gl.keep_flags[-1] is False
            home = window._viewport.home_pose
            _leave_default(gl._camera)
            posed = _view(gl._camera)
            window._load_file(path)
            _stop_runs(window)
            assert gl.keep_flags[-1] is True
            _assert_same(gl._camera, posed)
            assert window._viewport.home_pose == home
        finally:
            _mark_clean(window)

    def test_close_and_new_document_leave_the_flag_clear(
            self, window, tmp_path):
        gl = _install_camera(window)
        try:
            _load(window, tmp_path)
            assert window._viewport.document_camera_fitted is True
            window.close_document()
            assert window._viewport.document_camera_fitted is False
            window.new_document()
            assert gl.framed[-1] is False
            assert window._viewport.document_camera_fitted is False
        finally:
            _mark_clean(window)


def _suppress(window, name):
    """Column-0 click: the feature-tree suppress slot."""
    tree = _tree(window)
    item = tree._item_for_name(name)
    assert item is not None, name
    tree._on_item_clicked(item, 0)
    return tree


_ASSEMBLY = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.assembly import Assembly

assembly = Assembly(
    name='cam_stack',
    units=UnitSystem('mm', 'degree'),
)
plate = assembly.insert('plate_cam.kenforma', name='plate')
cap = assembly.insert('plate_cam.kenforma', name='cap')
plate.fixed()
cap.translate(0 * mm, 0 * mm, 12 * mm)
"""


def _load_assembly(window, tmp_path):
    """Two copies of the rollback part. The tree shows the first."""
    folder = tmp_path / 'stack'
    folder.mkdir()
    (folder / 'plate_cam.kenforma').write_text(_SOURCE, encoding='utf-8')
    path = folder / 'cam_stack.kenforma'
    path.write_text(_ASSEMBLY, encoding='utf-8')
    window._load_file(path)
    _stop_runs(window)
    assembly = window._viewport._assembly
    assert assembly is not None, 'the runner did not produce an assembly'
    assert assembly.n_instances == 2
    tree = _tree(window)
    part = tree._part
    assert part is not None
    names = tuple(f.name for f in part.features)
    assert names == ('profile', 'Boss', 'rib_profile', 'Rib'), names
    return assembly


def _active_tree(window):
    return tuple(f.name for f in _tree(window)._part.active_features)


class TestPartSuppressAndUndoKeepTheCamera:
    """The two part paths the rollback and Run tests do not cover."""

    def test_suppress_and_unsuppress_leave_the_view(self, window, tmp_path):
        gl = _install_camera(window)
        try:
            _load(window, tmp_path)
            home = window._viewport.home_pose
            _leave_default(gl._camera)
            posed = _view(gl._camera)
            distance = float(gl._camera.distance)
            before = len(gl.keep_flags)
            _suppress(window, 'Rib')
            assert gl.keep_flags[before:] == [True]
            assert 'Rib' in _tree(window)._suppressed_names
            assert 'Rib' not in _active(window)
            _assert_same(gl._camera, posed)
            assert float(gl._camera.distance) == distance
            assert window._viewport.home_pose == home

            before = len(gl.keep_flags)
            _suppress(window, 'Rib')
            assert gl.keep_flags[before:] == [True]
            assert 'Rib' not in _tree(window)._suppressed_names
            assert 'Rib' in _active(window)
            _assert_same(gl._camera, posed)
            assert float(gl._camera.distance) == distance
            assert window._viewport.home_pose == home
        finally:
            _mark_clean(window)

    def test_edit_undo_leaves_the_view(self, window, tmp_path):
        gl = _install_camera(window)
        try:
            part = _load(window, tmp_path)
            home = window._viewport.home_pose
            _leave_default(gl._camera)
            posed = _view(gl._camera)
            distance = float(gl._camera.distance)
            part.suppress(part.get_feature('Rib'))
            assert part.get_feature('Rib').suppressed is True
            window._refresh_undo_redo_actions()
            assert window._undo_action.isEnabled()
            before = len(gl.keep_flags)
            window._undo_action.trigger()
            assert gl.keep_flags[before:] == [True]
            assert window._last_part.get_feature('Rib').suppressed is False
            _assert_same(gl._camera, posed)
            assert float(gl._camera.distance) == distance
            assert window._viewport.home_pose == home
            assert window._viewport._assembly is None
        finally:
            _mark_clean(window)


class TestAssemblyKeepsTheCamera:
    """Rollback, F5, suppress, and Edit ▸ Undo on a real assembly."""

    def test_rollback_leaves_the_view(self, window, tmp_path):
        gl = _install_camera(window)
        try:
            _load_assembly(window, tmp_path)
            assert gl.keep_flags == [False]
            assert gl.framed == [True]
            home = window._viewport.home_pose
            assert home is not None
            _leave_default(gl._camera)
            posed = _pose(gl._camera)
            assert posed[3] == 33.0
            tree = _tree(window)
            full = gl._sdf_glsl
            before = len(gl.keep_flags)
            _click_rollback(window, tree._step_back_btn)
            _click_rollback(window, tree._step_back_btn)
            assert gl.keep_flags[before:] == [True, True]
            assert tree.rollback_feature_name == 'rib_profile'
            assert 'Rib' not in _active_tree(window)
            assert 'Boss' in _active_tree(window)
            assert gl._sdf_glsl != full
            _assert_held(gl._camera, posed)
            assert window._viewport.home_pose == home
            assert window._viewport._assembly is not None
        finally:
            _mark_clean(window)

    def test_run_leaves_the_view(self, window, tmp_path):
        gl = _install_camera(window)
        try:
            _load_assembly(window, tmp_path)
            home = window._viewport.home_pose
            before_span = _tree(window)._part.bbox_si()
            assert float(before_span[1][2] - before_span[0][2]) < 0.03
            _leave_default(gl._camera)
            posed = _pose(gl._camera)
            plate = window._file_path.parent / 'plate_cam.kenforma'
            text = plate.read_text(encoding='utf-8')
            assert 'depth=8.0 * mm' in text
            plate.write_text(
                text.replace('depth=8.0 * mm', 'depth=80.0 * mm', 1),
                encoding='utf-8')
            assert window._run_action.isEnabled()
            before = len(gl.keep_flags)
            window._run_action.trigger()
            _stop_runs(window)
            assert gl.keep_flags[before:] == [True]
            _assert_held(gl._camera, posed)
            assert window._viewport.home_pose == home
            after = _tree(window)._part.bbox_si()
            assert float(after[1][2] - after[0][2]) > 0.05
            assert window._viewport._assembly is not None
        finally:
            _mark_clean(window)

    def test_suppress_and_unsuppress_leave_the_view(self, window, tmp_path):
        gl = _install_camera(window)
        try:
            _load_assembly(window, tmp_path)
            home = window._viewport.home_pose
            _leave_default(gl._camera)
            posed = _pose(gl._camera)
            before = len(gl.keep_flags)
            _suppress(window, 'Rib')
            assert gl.keep_flags[before:] == [True]
            assert 'Rib' in _tree(window)._suppressed_names
            assert 'Rib' not in _active_tree(window)
            _assert_held(gl._camera, posed)
            assert window._viewport.home_pose == home
            assert window._viewport._assembly is not None

            before = len(gl.keep_flags)
            _suppress(window, 'Rib')
            assert gl.keep_flags[before:] == [True]
            assert 'Rib' not in _tree(window)._suppressed_names
            assert 'Rib' in _active_tree(window)
            _assert_held(gl._camera, posed)
            assert window._viewport.home_pose == home
            assert window._viewport._assembly is not None
        finally:
            _mark_clean(window)

    def test_edit_undo_leaves_the_view(self, window, tmp_path):
        gl = _install_camera(window)
        try:
            _load_assembly(window, tmp_path)
            home = window._viewport.home_pose
            _leave_default(gl._camera)
            posed = _pose(gl._camera)
            part = _tree(window)._part
            full = gl._sdf_glsl
            part.suppress(part.get_feature('Rib'))
            assert part.get_feature('Rib').suppressed is True
            solve = SimpleNamespace(
                converged=True, solve_time_ms=12.0, residuals={})
            report = ClashReport(clashes=(Clash('plate', 'cap', 0.0),))
            # Upload the suppressed solid first. Undo then puts Rib
            # back, so a stale shader cannot compare equal.
            window._viewport.load_assembly(
                window._viewport._assembly,
                solve_result=solve,
                clash_report=report,
                keep_camera=True,
            )
            suppressed = gl._sdf_glsl
            assert suppressed != full
            checker = getattr(window, '_interference_checker', None)
            if checker is not None:
                checker.invalidate()
            panel = window._interference_panel
            panel.load_report(report, has_assembly=True)
            assert panel.is_stale is False
            window._refresh_undo_redo_actions()
            assert window._undo_action.isEnabled()
            before = len(gl.keep_flags)
            window._undo_action.trigger()
            assert gl.keep_flags[before:] == [True]
            assert _tree(window)._part.get_feature('Rib').suppressed is False
            assert gl._sdf_glsl != suppressed
            _assert_held(gl._camera, posed)
            assert window._viewport.home_pose == home
            assert window._viewport._assembly is not None
            assert window._viewport._part is None
            view = window._viewport._previews['__assembly__']
            assert view._solve_result is solve
            assert view._clash_report is report
            assert 'solved' in view._header.text()
            assert 'clash' in view._header.text()
            panel = window._interference_panel
            assert panel.is_stale
            assert 'stale' in panel._header.text()
        finally:
            _mark_clean(window)

    def test_undo_and_redo_choose_a_part_per_direction(
            self, window, tmp_path):
        """A tree part that can only redo must not hide another undo."""
        _install_camera(window)
        try:
            assembly = _load_assembly(window, tmp_path)
            tree_part = _tree(window)._part
            others = [
                inst.part for inst in assembly.instances
                if inst.part is not tree_part
            ]
            assert len(others) == 1
            other = others[0]
            # Building the part already filled its undo stack. Leave
            # the tree part with a redo and no undo, and the other
            # component with an undo and no redo. Labels stay parallel
            # with the stacks: Part.redo reads the redo label.
            tree_part._undo_stack.clear()
            tree_part._undo_labels.clear()
            tree_part._redo_stack[:] = [tree_part._snapshot_state()]
            tree_part._redo_labels[:] = [None]
            assert tree_part.can_undo is False
            assert tree_part.can_redo is True
            other.suppress(other.get_feature('Rib'))
            assert other.can_undo is True
            assert other.can_redo is False
            window._refresh_undo_redo_actions()
            assert window._undo_action.isEnabled()
            assert window._redo_action.isEnabled()
            assert window._program_history_part() is other
            assert window._program_history_part(redo=True) is tree_part
            window._undo_action.trigger()
            assert other.get_feature('Rib').suppressed is False
            assert other.can_redo is True
            assert tree_part.can_undo is False
            assert tree_part.can_redo is True
            window._redo_action.trigger()
            assert tree_part.can_undo is True
            assert tree_part.can_redo is False
            assert other.can_redo is True
            assert other.get_feature('Rib').suppressed is False
            assert window._viewport._assembly is assembly
        finally:
            _mark_clean(window)

    def test_an_empty_assembly_does_not_frame(self, window):
        """No solids: load_assembly returns framed False."""
        from kenforma.assembly import Assembly

        gl = _install_camera(window)
        assembly = Assembly(name='empty_cam')
        assert assembly.n_instances == 0
        framed = gl.load_assembly(assembly, keep_camera=False)
        assert framed is False
        assert gl.framed == [False]
        assert gl.keep_flags == [False]
