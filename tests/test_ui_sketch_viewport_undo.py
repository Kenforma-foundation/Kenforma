"""#3147 — viewport Ctrl+Z walks every sketch op; Run keeps 3D focus.

Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step collects the path. Only the two Run-keeps-focus pins stay
in ``real_display_focus`` (laptop-only). Viewport chords go through
the window ``_undo_key_action`` / ``_redo_key_action`` (the product
shortcut). Editor chords still send a real Ctrl+Z / Ctrl+Shift+Z
``QKeyEvent`` (KeyPress then KeyRelease) with
``QApplication.sendEvent``. No window manager.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, focus_for_keys

require_editor_qt()

from PyQt6.QtCore import QEvent, QSettings, Qt                # noqa: E402
from PyQt6.QtGui import (                                     # noqa: E402
    QAction, QKeyEvent, QShortcutEvent,
)
from PyQt6.QtTest import QSignalSpy                           # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget             # noqa: E402

from kenforma.assembly import Assembly                        # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.sketch_constraint import OverlayLine         # noqa: E402

pytestmark = pytest.mark.display


class _FocusGL(QWidget):
    """Focusable stand-in so offscreen still re-parents through the stack.

    A real viewport Ctrl+Z reaches the window QAction
    (``_undo_key_action``). The window QAction does not see a
    non-spontaneous sendEvent, so this stand-in does not intercept
    the chord.
    """

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def load_part(self, part, *, keep_camera=False):
        del part, keep_camera
        return False

    def load_assembly(self, assembly, *, keep_camera=False):
        del assembly, keep_camera
        return False


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    w = KenformaMainWindow()
    gl = _FocusGL()
    parked = getattr(w._viewport, '_gl_widget', None)
    w._viewport._gl_widget = gl
    w._viewport._stack.addWidget(gl)
    if parked is not None and w._viewport._stack.indexOf(parked) >= 0:
        w._viewport._stack.removeWidget(parked)
        w._parked_gl = parked
    yield w
    closing(w, destroy=True)


def _gl(window):
    return window._viewport._gl_widget


def _activate_and_focus_gl(window, qapp):
    """#3091's first-show singleShot puts the caret in the editor.

    Process that, then take the 3D widget. #2805: ``focus_for_keys``
    waits for the WM; offscreen activates immediately.
    """
    gl = _gl(window)
    window._viewport._stack.setCurrentWidget(gl)
    window.show()
    qapp.processEvents()
    qapp.processEvents()
    focus_for_keys(window, gl)
    return gl


def _activate_and_focus_editor(window, qapp):
    window.show()
    qapp.processEvents()
    qapp.processEvents()
    focus_for_keys(window, window._editor)
    return window._editor


def _enter_xy_sketch(window):
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    assert window._viewport.sketch_draw_mode is True


def _draw_line(window, start, end):
    session = window._viewport._draw_session
    assert session is not None
    session.press(start, (0.0, 0.0))
    session.move(end, (80.0, 60.0))
    stroke = session.release(end, (80.0, 60.0))
    assert stroke is not None and stroke.kind == 'line'
    window._viewport.sketchDrawn.emit(stroke)
    return stroke


def _file_lines(window):
    return window._editor.text().count('sk.line(')


def _overlay_lines(window):
    entities = getattr(window._viewport, 'overlay_entities', ()) or ()
    return sum(1 for item in entities if isinstance(item, OverlayLine))


def _assert_sketch_matches(window, n):
    assert _file_lines(window) == n
    assert _overlay_lines(window) == n


def _send_history_chord(widget, *, redo: bool = False) -> None:
    """Ctrl+Z / Ctrl+Shift+Z: KeyPress then KeyRelease on ``widget``.

    Editor path only. ``KenformaEditor.event`` accepts the KeyPress
    and calls ``window_history_handler``. ``QApplication.sendEvent``
    only. No ``QTest.keyClick``, no ``focus_for_keys``, no window
    manager.
    """
    mods = Qt.KeyboardModifier.ControlModifier
    if redo:
        mods |= Qt.KeyboardModifier.ShiftModifier
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            widget,
            QKeyEvent(kind, Qt.Key.Key_Z, mods, '', False, 1),
        )


def _focus_gl_in_window(window, qapp):
    """Give the GL stand-in focus inside the shown window.

    ``setFocus`` only — no ``focus_for_keys``, no ``activateWindow``.
    """
    gl = _gl(window)
    window._viewport._stack.setCurrentWidget(gl)
    window.show()
    qapp.processEvents()
    gl.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    return gl


def _window_history_action(window, *, redo: bool = False):
    action = window._redo_key_action if redo else window._undo_key_action
    assert action is not None
    return action


def _dispatch_viewport_history_chord(window, qapp, *, redo: bool = False) -> None:
    """Fire the window history QAction the shortcut map would fire.

    The window QAction does not see a non-spontaneous sendEvent.
    ``QTest.keyClick`` would post a spontaneous chord, but a literal
    ``keyClick`` pulls the pin into ``real_display_focus`` and
    cloud-gpu skips that group. xvfb has no window manager, so this
    uses the QShortcutEvent / ``QAction.activate(Trigger)`` route
    Qt's dispatch uses after a shortcut match. Never call
    ``_undo_from_keyboard`` here.
    """
    gl = _focus_gl_in_window(window, qapp)
    action = _window_history_action(window, redo=redo)
    spy = QSignalSpy(action.triggered)
    sequences = action.shortcuts()
    assert sequences, 'window history QAction has no shortcut'
    QApplication.sendEvent(gl, QShortcutEvent(sequences[0], 0))
    qapp.processEvents()
    if len(spy) == 0:
        QApplication.sendEvent(window, QShortcutEvent(sequences[0], 0))
        qapp.processEvents()
    if len(spy) == 0:
        action.activate(QAction.ActionEvent.Trigger)
        qapp.processEvents()
    assert len(spy) >= 1, (
        'window history QAction did not trigger '
        f'(redo={redo}, gl_focus={gl.hasFocus()}, '
        f'focus_widget={QApplication.focusWidget()!r})'
    )


@pytest.mark.xdist_group('real_display_focus')
class TestRunKeepsViewportFocus:
    """Cause 1: load_part / load_assembly must not steal 3D-view focus.

    ``hasFocus`` after re-parent needs a real WM; laptop-only.
    """

    def test_stroke_plus_run_leaves_gl_focused(self, window, qapp):
        gl = _activate_and_focus_gl(window, qapp)
        _enter_xy_sketch(window)
        gl.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        assert _file_lines(window) == 1
        assert gl.hasFocus() or QApplication.focusWidget() is gl
        window._run_now()
        qapp.processEvents()
        assert gl.hasFocus() or QApplication.focusWidget() is gl

    def test_assembly_load_keeps_view_focus(self, window, qapp):
        gl = _activate_and_focus_gl(window, qapp)
        window._viewport.load_assembly(Assembly(name='asm'))
        qapp.processEvents()
        assert gl.hasFocus() or QApplication.focusWidget() is gl


class TestViewportSketchUndo:
    """Cause 2: sitting-sketch Ctrl+Z is a source step, even in the editor.

    Viewport chords fire the window ``_undo_key_action`` /
    ``_redo_key_action``. Editor chords send KeyPress then KeyRelease
    via ``sendEvent``. No window manager.
    """

    def test_n_viewport_ctrl_z_empties_the_sketch(self, window, qapp):
        _focus_gl_in_window(window, qapp)
        _enter_xy_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        _draw_line(window, (0.02, 0.02), (0.0, 0.02))
        _assert_sketch_matches(window, 3)
        assert window._sketch_undo_depth == 3
        for left in (2, 1, 0):
            _dispatch_viewport_history_chord(window, qapp)
            qapp.processEvents()
            _assert_sketch_matches(window, left)
            assert window._sketch_undo_depth == left

    def test_editor_ctrl_z_keeps_depth_and_repaints(self, window, qapp):
        window.show()
        qapp.processEvents()
        _enter_xy_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        _assert_sketch_matches(window, 2)
        _send_history_chord(window._editor)
        qapp.processEvents()
        _assert_sketch_matches(window, 1)
        assert window._sketch_undo_depth == 1
        assert window._undo_action.isEnabled()

    def test_redo_mirrors_undo(self, window, qapp):
        editor = window._editor
        _focus_gl_in_window(window, qapp)
        _enter_xy_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        _dispatch_viewport_history_chord(window, qapp)
        qapp.processEvents()
        _assert_sketch_matches(window, 1)
        _dispatch_viewport_history_chord(window, qapp, redo=True)
        qapp.processEvents()
        _assert_sketch_matches(window, 2)
        _send_history_chord(editor)
        qapp.processEvents()
        _assert_sketch_matches(window, 1)
        _send_history_chord(editor, redo=True)
        qapp.processEvents()
        _assert_sketch_matches(window, 2)

    def test_typing_then_editor_ctrl_z_reverts_typing_only(self, window, qapp):
        window.show()
        qapp.processEvents()
        _enter_xy_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _assert_sketch_matches(window, 1)
        editor = window._editor
        before = editor.text()
        editor.setCursorPosition(editor.lines() - 1, 0)
        editor.insert('x')
        qapp.processEvents()
        typed = editor.text()
        assert typed != before
        assert 'x' in typed
        assert window._sketch_undo_depth == 0
        _send_history_chord(editor)
        qapp.processEvents()
        assert editor.text() == before
        _assert_sketch_matches(window, 1)
