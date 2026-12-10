"""
tests/test_ui_safe_camera.py
============================
Safe camera pack as the running app paints it.

Offscreen Qt. Decisions live in ``tests/test_safe_camera.py``; this
file is the wiring — Home and Fit on the View menu and the viewport
header, viewport-scoped Home / F shortcuts, and recovery when the
camera is lost.

No OpenGL: the 3D view is stubbed the same way the Fit row already is.
U2 orbit / pan / zoom binds are not this file
(``tests/test_ui_orbit_bind.py``).
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QKeySequence                         # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget             # noqa: E402

from kenforma.ui.mainwindow import SHORTCUT_SHEET_HTML, KenformaMainWindow
from kenforma.ui.safe_camera import (                        # noqa: E402
    FIT_DONE,
    FIT_EMPTY,
    DEFAULT_AZIMUTH_DEG,
    DEFAULT_ELEVATION_DEG,
    HOME_DONE,
    HOME_EMPTY,
    NO_VIEWPORT,
    RECOVERED_FIT,
    RECOVERED_HOME,
    SHEET_FIT,
    SHEET_HOME,
    STEM_FIT,
    STEM_HOME,
    VIEWCUBE_V1,
    CameraPose,
)
from ._ui_window import closing, focus_for_keys, without_gl  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


class _Cam:
    def __init__(self):
        self.azimuth = 30.0
        self.elevation = 25.0
        self.distance = 0.35
        self.target = [0.1, 0.2, 0.3]


class _GL:
    def __init__(self, *, framed=True):
        self._camera = _Cam()
        self.fits = 0
        self._framed = framed
        self.updates = 0

    def fit_scene(self):
        self.fits += 1
        return self._framed

    def fit_bounds(self, lo, hi):
        self.fits += 1
        return self._framed

    def update(self):
        self.updates += 1


def _view_menu(window):
    bar = window.menuBar()
    for action in bar.actions():
        menu = action.menu()
        if menu is not None and action.text().replace('&', '') == 'View':
            return menu
    raise AssertionError('no View menu')


def _view_titles(window):
    return [a.text().replace('&', '') for a in _view_menu(window).actions()
            if not a.isSeparator()]


class TestAlwaysReachable:

    def test_view_menu_leads_with_home_and_fit(self, window):
        titles = _view_titles(window)
        assert titles[0] == 'Toggle Viewport'
        assert STEM_HOME in titles
        assert STEM_FIT in titles
        assert titles.index(STEM_HOME) < titles.index('Mate Two Faces')
        assert titles.index(STEM_FIT) < titles.index('Mate Two Faces')

    def test_the_same_objects_are_on_the_window(self, window):
        assert window._home_action in _view_menu(window).actions()
        assert window._fit_action in _view_menu(window).actions()

    def test_viewport_header_shows_both_buttons(self, window):
        home = window._viewport._home_btn
        fit = window._viewport._fit_btn
        assert home is not None and fit is not None
        assert home.text() == STEM_HOME
        assert fit.text() == STEM_FIT
        assert home.objectName() == 'safeCameraHome'
        assert fit.objectName() == 'safeCameraFit'
        assert not home.icon().isNull()
        assert not fit.icon().isNull()

    def test_home_and_f_are_not_window_wide(self, window):
        """The editor still owns Home (start of line) and the letter F."""
        bound = []
        for action in window.actions():
            bound.extend(s.toString() for s in action.shortcuts())
        bar = window.menuBar()
        if bar is not None:
            for action in bar.actions():
                bound.extend(s.toString() for s in action.shortcuts())
                menu = action.menu()
                if menu is not None:
                    for child in menu.actions():
                        bound.extend(s.toString() for s in child.shortcuts())
        assert QKeySequence(SHEET_HOME).toString() not in bound
        assert QKeySequence(SHEET_FIT).toString() not in bound
        assert window._home_shortcut.context() == (
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        assert window._fit_shortcut.context() == (
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        assert window._home_shortcut.parent() is window._viewport
        assert window._fit_shortcut.parent() is window._viewport


class TestHomeRestores:

    def test_home_restores_the_load_snapshot(self, window):
        gl = _GL()
        window._viewport._gl_widget = gl
        assert window._viewport.remember_home_pose()
        gl._camera.azimuth = 200.0
        gl._camera.elevation = 10.0
        window._go_home()
        assert gl._camera.azimuth == 30.0
        assert gl._camera.elevation == 25.0
        assert gl._camera.distance == 0.35
        assert gl._camera.target == [0.1, 0.2, 0.3]
        assert window._statusbar._msg_label.text() == HOME_DONE

    def test_home_without_a_snapshot_fits_default_iso(self, window):
        gl = _GL()
        gl._camera.azimuth = 270.0
        window._viewport._gl_widget = gl
        window._viewport.clear_home_pose()
        window._go_home()
        assert gl._camera.azimuth == pytest.approx(DEFAULT_AZIMUTH_DEG)
        assert gl._camera.elevation == pytest.approx(DEFAULT_ELEVATION_DEG)
        assert gl.fits >= 1
        assert window._statusbar._msg_label.text() == HOME_DONE

    def test_a_lost_camera_names_recovery(self, window):
        gl = _GL()
        window._viewport._gl_widget = gl
        window._viewport.remember_home_pose()
        gl._camera.elevation = 85.0
        window._go_home()
        assert window._statusbar._msg_label.text() == RECOVERED_HOME

    def test_empty_home_says_so(self, window):
        gl = _GL(framed=False)
        window._viewport._gl_widget = gl
        window._viewport.clear_home_pose()
        window._go_home()
        assert window._statusbar._msg_label.text() == HOME_EMPTY

    def test_no_viewport_reports(self, window):
        window._viewport._gl_widget = None
        window._go_home()
        assert NO_VIEWPORT in window._statusbar._msg_label.text()


class TestFitFrames:

    def test_fit_frames_the_scene(self, window):
        gl = _GL()
        window._viewport._gl_widget = gl
        window._fit_to_view()
        assert gl.fits == 1
        assert window._statusbar._msg_label.text() == FIT_DONE

    @pytest.mark.xdist_group('real_display_focus')
    def test_f_after_top_does_not_say_recovered(self, qapp, window):
        """Top is a chosen view. F must not announce a recovery."""
        gl = _GL()
        window._viewport._gl_widget = gl
        assert window._viewport.remember_home_pose()
        assert window._viewport._snap_viewcube('top') is True
        focus_for_keys(window, window._viewport)
        QTest.keyClick(window._viewport, Qt.Key.Key_F)
        qapp.processEvents()
        text = window._statusbar._msg_label.text()
        assert 'recovered' not in text.lower()
        assert text == FIT_DONE

    def test_fit_recovers_a_lost_camera(self, window):
        gl = _GL()
        window._viewport._gl_widget = gl
        window._viewport._home_pose = CameraPose(
            30.0, 25.0, 0.35, (0.1, 0.2, 0.3))
        gl._camera.distance = 19.0
        window._fit_to_view()
        assert window._statusbar._msg_label.text() == RECOVERED_FIT

    def test_empty_fit_says_so(self, window):
        gl = _GL(framed=False)
        window._viewport._gl_widget = gl
        window._fit_to_view()
        assert window._statusbar._msg_label.text() == FIT_EMPTY

    def test_header_fit_fires_the_window_slot(self, window):
        gl = _GL()
        window._viewport._gl_widget = gl
        window._viewport._fit_btn.click()
        assert gl.fits == 1

    def test_header_home_fires_the_window_slot(self, window):
        gl = _GL()
        window._viewport._gl_widget = gl
        window._viewport.remember_home_pose()
        gl._camera.azimuth = 90.0
        window._viewport._home_btn.click()
        assert gl._camera.azimuth == 30.0


class TestPaletteAndSheet:

    def test_the_palette_finds_home_and_fit(self, window):
        window._open_command_palette()
        window._command_palette._query.setText('home')
        titles = window._command_palette.visible_titles()
        assert any(STEM_HOME == t or STEM_HOME in t for t in titles)
        window._command_palette._query.setText('fit')
        titles = window._command_palette.visible_titles()
        assert any(STEM_FIT == t or STEM_FIT in t for t in titles)
        window._command_palette.hide()

    def test_the_sheet_pins_the_decision_5_rows(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        rows = dict(shortcut_sheet_rows(SHORTCUT_SHEET_HTML))
        assert SHEET_HOME in rows
        assert SHEET_FIT in rows
        assert 'camera' in rows[SHEET_HOME].lower()
        assert 'fit' in rows[SHEET_FIT].lower()

    def test_viewcube_is_shown_not_a_menu_stub(self, qapp, window):
        """The corner cube is the control. The View menu does not grow
        Front / Top / Right stubs in its place."""
        assert VIEWCUBE_V1 is True
        titles = _view_titles(window)
        assert 'Front' not in titles
        assert 'Top' not in titles
        assert 'Right' not in titles
        assert 'ViewCube' not in titles
        assert any(STEM_HOME == t or STEM_HOME in t for t in titles)
        assert any(STEM_FIT == t or STEM_FIT in t for t in titles)
        window.resize(1000, 800)
        window.show()
        qapp.processEvents()
        cube = window._viewport.findChild(QWidget, 'viewCube')
        assert cube is not None
        assert cube.isVisible()
        assert cube.width() >= 32
        assert cube.height() >= 32


class TestU2NavUnchanged:

    def test_middle_drag_still_orbits(self):
        from kenforma.ui.gl.viewport import camera_drag_for

        assert camera_drag_for(Qt.MouseButton.MiddleButton) == 'orbit'
        assert camera_drag_for(Qt.MouseButton.LeftButton) is None
        assert camera_drag_for(Qt.MouseButton.RightButton) == 'pan'
