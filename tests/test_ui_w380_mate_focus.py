"""
Wave 380: Ctrl+M lists valid mates, and Hold-M / numpad views respect focus.

Offscreen Qt. The session's grey-out is the validity rule. The picker
drops disabled rows. Hold-M and numpad 1/3/7/0 go through one application
event filter: a text field or the code editor types the key.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                      # noqa: E402
from PyQt6.QtTest import QTest                                   # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit, QMenu       # noqa: E402

from kenforma.ui.gl.camera import OrbitCamera                    # noqa: E402
from kenforma.ui.mate_chrome import LATCH_HOLD                   # noqa: E402
from kenforma.ui.mate_controller import (                        # noqa: E402
    KIND_ALIGNED, KIND_COINCIDENT, KIND_CONCENTRIC, KIND_FIXED,
    KIND_TANGENT,
)
from kenforma.ui.mate_picker import EMPTY_MATE_PICKER, WHY_NOT_LABEL  # noqa: E402
from kenforma.ui.named_face_model import FaceRow                 # noqa: E402
from kenforma.ui.picking import FacePick                         # noqa: E402
from kenforma.ui.viewcube import target_named                    # noqa: E402
from kenforma.ui.viewport_keys import NUMPAD_VIEWS               # noqa: E402

from ._ui_window import focus_for_keys                          # noqa: E402
from .test_mate_wiring import window                             # noqa: E402
from .test_ui_named_view_animation import (                     # noqa: E402
    finish_named_view_animation,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _show(window):
    """Show the window and wait until the window manager has activated it.

    ``setActiveWindow`` plus a fixed wait races a real window manager:
    Qt marks the window active, then the WM's own focus event clears
    it, and ``focusWidget()`` is None at the assert. Wait for that
    event, then let the caller ``setFocus`` the widget it means.
    """
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window, 2000)


def _planar(instance, identifier):
    return FaceRow(identifier, kind='planar')


def _conical(instance, identifier):
    return FaceRow(identifier, kind='conical')


def _pick_pair(window, lookup):
    window._mate.session._lookup = lookup
    window._toggle_mate_mode()
    assert window._mate.active
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))


def _main_mate_actions(menu):
    rows = []
    for action in menu.actions():
        if action.isSeparator() or action.menu() is not None:
            continue
        rows.append(action)
    return rows


def _why_not(menu):
    return menu.findChild(QMenu, 'matePickerWhyNot')


class TestThePickerListsOnlyValidKinds:

    def test_a_face_pair_has_no_disabled_rows(self, window, monkeypatch):
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        _pick_pair(window, _planar)
        menu = window._build_mate_picker_menu()
        rows = _main_mate_actions(menu)
        assert rows
        assert all(action.isEnabled() for action in rows)
        keys = [entry.key for entry in menu._mate_choices.values()]
        assert KIND_COINCIDENT in keys
        assert KIND_FIXED in keys
        assert KIND_ALIGNED not in keys
        assert KIND_CONCENTRIC not in keys
        assert KIND_TANGENT not in keys
        labels = [action.text() for action in rows]
        assert 'Aligned' not in labels
        assert 'Concentric' not in labels
        assert 'Tangent' not in labels
        assert EMPTY_MATE_PICKER not in labels

        why = _why_not(menu)
        assert why is not None
        assert not why.isVisible()
        assert why.menuAction().text() == WHY_NOT_LABEL
        assert why.menuAction() not in menu._mate_choices
        assert all(not action.isEnabled() for action in why.actions())
        text = ' '.join(action.text() for action in why.actions())
        assert 'Aligned' in text and 'cylindrical' in text
        assert 'Tangent' in text

    def test_a_pair_with_no_valid_kind_shows_the_empty_state(
            self, window, monkeypatch):
        """Two picks, and the session's grey-out refuses every kind."""
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        _pick_pair(window, _conical)
        assert window._mate.session.state == 'ready'

        def refuse(kind):
            return False, f'{kind.label} does not fit this pair.'

        monkeypatch.setattr(window._mate.session, '_availability', refuse)
        menu = window._build_mate_picker_menu()
        rows = _main_mate_actions(menu)
        assert [action.text() for action in rows] == [EMPTY_MATE_PICKER]
        assert rows[0].isEnabled() is False
        assert menu._mate_choices == {}
        why = _why_not(menu)
        assert why is not None
        assert not why.isVisible()
        assert len(why.actions()) == 11
        assert all(not action.isEnabled() for action in why.actions())
        assert all(
            'does not fit this pair' in (action.toolTip() or action.text())
            for action in why.actions())


class _CameraHost:
    """Stand-in 3D widget when this process has no OpenGL viewport."""

    def __init__(self):
        self._camera = OrbitCamera()

    def update(self):
        return None

    def hasFocus(self):
        return False

    def isVisible(self):
        # Offscreen does not construct QOpenGLWidget, so this stand-in
        # is the viewport's _gl_widget. It is not on screen; the key
        # target falls back to the viewport pane.
        return False


def _ensure_camera(window):
    gl = getattr(window._viewport, '_gl_widget', None)
    if gl is None:
        gl = _CameraHost()
        window._viewport._gl_widget = gl
    if getattr(gl, '_camera', None) is None:
        gl._camera = OrbitCamera()
    return gl._camera


def _viewport_key_target(window):
    """The widget that should receive a viewport key. Always a QWidget.

    The pre-created GL widget is not parented until a part is shown, so
    on a real display it cannot take focus and a key sent there is not
    a key the user can press. The viewport is the pane on screen. A
    visible GL widget (a part is up) is the surface that actually has
    the caret.
    """
    gl = window._gl()
    if gl is not None and gl.isVisible() and hasattr(gl, 'setFocus'):
        return gl
    return window._viewport


@pytest.mark.xdist_group('real_display_focus')
class TestViewportKeysRespectTextFocus:

    def test_launch_focus_stays_on_the_editor(self, window, qapp):
        """The viewport is StrongFocus, and it must not take the first key.

        Tab never leaves the editor (QScintilla consumes it). Launch
        focus is the path that is not covered by that. #3059's first-
        show ``setSizes`` / ``resizeDocks`` run on the next turn; a
        leaked hidden-editor setting would leave the pane hidden and
        the caret on the 3D view.
        """
        _show(window)
        assert window.isActiveWindow()
        QApplication.processEvents()
        QApplication.processEvents()
        assert not window._left_pane.isHidden()
        assert QApplication.focusWidget() is window._editor

    def test_hold_m_in_the_editor_types_and_does_not_mate(self, window, qapp):
        window._editor.setText('abc')
        focus_for_keys(window, window._editor)
        QTest.keyClick(window._editor, Qt.Key.Key_M)
        QApplication.processEvents()
        assert window._editor.text() == 'mabc' or 'm' in window._editor.text()
        assert len(window._editor.text()) == 4
        assert sorted(window._editor.text()) == sorted('abcm')
        assert window._mate.active is False

    def test_hold_m_in_a_line_edit_types_and_does_not_mate(self, window, qapp):
        field = QLineEdit(window)
        field.setText('')
        field.show()
        focus_for_keys(window, field)
        QTest.keyClick(field, Qt.Key.Key_M)
        QApplication.processEvents()
        assert field.text() == 'm'
        assert window._mate.active is False

    def test_hold_m_on_the_viewport_starts_the_gesture(self, window, qapp):
        before = window._editor.text()
        window.show()
        target = _viewport_key_target(window)
        focus_for_keys(window, target)
        try:
            QTest.keyPress(target, Qt.Key.Key_M)
            QApplication.processEvents()
            assert window._editor.text() == before
            assert window._mate.active is True
            assert window._mate.latch == LATCH_HOLD
        finally:
            QTest.keyRelease(target, Qt.Key.Key_M)
            window._release_mate_hold()
            window._release_mate_keyboard()

    def test_ctrl_m_still_toggles_while_the_editor_is_focused(
            self, window, qapp):
        window._editor.setText('abc')
        focus_for_keys(window, window._editor)
        QTest.keyClick(window._editor, Qt.Key.Key_M,
                       Qt.KeyboardModifier.ControlModifier)
        QApplication.processEvents()
        assert window._mate.active is True
        assert window._editor.text() == 'abc'
        window._toggle_mate_mode()

    def test_numpad_1_in_the_editor_types_and_does_not_snap(
            self, window, qapp):
        camera = _ensure_camera(window)
        before_az = float(camera.azimuth)
        before_el = float(camera.elevation)
        window._editor.setText('abc')
        focus_for_keys(window, window._editor)
        QTest.keyClick(window._editor, Qt.Key.Key_1,
                       Qt.KeyboardModifier.KeypadModifier)
        QApplication.processEvents()
        assert len(window._editor.text()) == 4
        assert '1' in window._editor.text()
        assert float(camera.azimuth) == before_az
        assert float(camera.elevation) == before_el
        front = target_named('front')
        assert (before_az, before_el) != (front.azimuth, front.elevation)

    def test_numpad_1_on_the_viewport_snaps_the_front_view(
            self, window, qapp):
        camera = _ensure_camera(window)
        camera.azimuth = 30.0
        camera.elevation = 25.0
        distance = float(camera.distance)
        before = window._editor.text()
        window.show()
        target = _viewport_key_target(window)
        focus_for_keys(window, target)
        QTest.keyClick(target, Qt.Key.Key_1,
                       Qt.KeyboardModifier.KeypadModifier)
        QApplication.processEvents()
        # #3550 tweens 80–250 ms; hw-full 41146745815 read az 30 mid-tween.
        finish_named_view_animation(window)
        front = target_named('front')
        assert camera.azimuth == pytest.approx(front.azimuth)
        assert camera.elevation == pytest.approx(front.elevation)
        assert float(camera.distance) == pytest.approx(distance)
        assert window._editor.text() == before
        assert NUMPAD_VIEWS[int(Qt.Key.Key_1)] == 'front'
        assert NUMPAD_VIEWS[int(Qt.Key.Key_3)] == 'right'
        assert NUMPAD_VIEWS[int(Qt.Key.Key_7)] == 'top'
        assert NUMPAD_VIEWS[int(Qt.Key.Key_0)] == 'front_top_right'

    def test_main_row_1_does_not_snap_the_view(self, window, qapp):
        """The keypad modifier is what makes 1 a view key."""
        camera = _ensure_camera(window)
        camera.azimuth = 30.0
        camera.elevation = 25.0
        window.show()
        target = _viewport_key_target(window)
        focus_for_keys(window, target)
        QTest.keyClick(target, Qt.Key.Key_1)
        QApplication.processEvents()
        assert float(camera.azimuth) == pytest.approx(30.0)
        assert float(camera.elevation) == pytest.approx(25.0)
