"""
tests/test_ui_l39_enter_in_dock.py
==================================
While sketching, Return / Enter typed inside a dock no longer commits
the pending sketch tool or exits the sketch. Enter with focus on the
canvas (or on nothing) still does both, as before.

The shared root of the per-dock Enter fixes (l39_15/22/23/26-29): item
views, combos, spin boxes, line edits and non-dialog buttons all leave
Enter ignored, so it travels up to ``KenformaMainWindow.keyPressEvent``.
That handler read any Enter as "commit the sketch tool, else exit the
sketch". It now asks ``viewport_keys.focus_in_dock()`` first: with focus
inside a ``QDockWidget`` the sketch branch is skipped and the key goes
on to Qt's default handler, as on any other window.

Real main window (no GL) with sketch-active and the commit/exit hooks
patched on the instance; focus is set offscreen (no grab). The window
is destroyed in the test that built it.

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
W1     no dock check in keyPressEvent (main)           ``test_enter_in_a_dock_does_not_touch_the_sketch``
W2     focus_in_dock checks only the focus widget      ``test_enter_in_a_dock_does_not_touch_the_sketch``
W3     focus_in_dock always True                       ``test_enter_on_the_canvas_still_*``
W4     relations combo/button Enter reaches window     ``test_enter_on_relations_filters_and_buttons_does_not_touch_the_sketch``
W5     dock check also skips the mate-snap commit      ``test_mate_snap_enter_still_commits_from_a_dock_and_the_canvas``
W6     dock check lets held (auto-repeat) Enter exit   ``test_held_and_modified_enter_in_a_dock_does_not_touch_the_sketch``
W7     dock check only for unmodified Enter            ``test_held_and_modified_enter_in_a_dock_does_not_touch_the_sketch``
W8     dock check swallows every key                   ``test_escape_from_a_dock_still_reaches_the_window``
W9     any focus widget skips the sketch Enter         ``test_enter_on_the_viewport_and_its_value_box_still_commits_or_exits``
=====  ==============================================  ==============================================

The mate-snap Enter branch runs before the dock check: Enter from a dock
still commits a mate snap, as on main (Lead 2 ruling).
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt                           # noqa: E402
from PyQt6.QtGui import QKeyEvent                             # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QComboBox, QDockWidget, QPushButton, QWidget,
)

from kenforma.ui.viewport_keys import focus_in_dock           # noqa: E402

#: Docks whose own children ignore Enter on main (no per-dock fix).
DOCKS = ['_draft_analysis_dock', '_named_face_dock', '_feature_dag_dock',
         '_configuration_dock', '_relations_dock']


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def window(qapp):
    from ._ui_window import closing, without_gl
    from kenforma.ui.mainwindow import KenformaMainWindow

    with without_gl():
        w = KenformaMainWindow()
    w.calls = []
    w._sketch_canvas_active = lambda: True
    w._consume_enter_for_sketch_tool = (
        lambda: w.calls.append('commit') or False)
    w._exit_sketch = lambda: w.calls.append('exit')
    w.show()
    w.activateWindow()
    QApplication.processEvents()
    yield w
    closing(w, destroy=True)


def _focusable_child(dock):
    for child in dock.widget().findChildren(QWidget):
        if (child.focusPolicy() != Qt.FocusPolicy.NoFocus
                and child.isVisibleTo(dock)):
            return child
    return dock.widget()


def _focus(window, widget):
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    return QApplication.focusWidget()


@pytest.mark.parametrize('key', [Qt.Key.Key_Return, Qt.Key.Key_Enter],
                         ids=lambda k: k.name)
@pytest.mark.parametrize('dock_name', DOCKS)
def test_enter_in_a_dock_does_not_touch_the_sketch(window, dock_name, key):
    dock = getattr(window, dock_name)
    dock.show()
    dock.raise_()
    QApplication.processEvents()
    child = _focusable_child(dock)
    if _focus(window, child) is not child:
        pytest.skip('offscreen platform would not focus %s' % dock_name)
    window.calls.clear()
    QTest.keyClick(child, key)
    QApplication.processEvents()
    assert window.calls == []


@pytest.mark.parametrize('key', [Qt.Key.Key_Return, Qt.Key.Key_Enter],
                         ids=lambda k: k.name)
def test_enter_on_relations_filters_and_buttons_does_not_touch_the_sketch(
        window, key):
    """Lead 2 06:29 (#4051 UI FU): filter combos and dock buttons.

    Enumerate with ``findChildren`` so an empty dock cannot pass.
    """
    dock = window._relations_dock
    dock.show()
    dock.raise_()
    QApplication.processEvents()
    combos = dock.findChildren(QComboBox)
    buttons = dock.findChildren(QPushButton)
    assert combos, 'Relations dock has no QComboBox'
    assert buttons, 'Relations dock has no QPushButton'
    window.calls.clear()
    n_combo = n_button = 0
    for widget in (*combos, *buttons):
        if widget.focusPolicy() == Qt.FocusPolicy.NoFocus:
            continue
        if not widget.isVisibleTo(dock):
            continue
        widget.setEnabled(True)
        QApplication.processEvents()
        if _focus(window, widget) is not widget:
            pytest.skip(
                'offscreen platform would not focus Relations %s'
                % (widget.objectName() or type(widget).__name__))
        QTest.keyClick(widget, key)
        QApplication.processEvents()
        assert window.calls == []
        if isinstance(widget, QComboBox):
            n_combo += 1
        else:
            n_button += 1
    assert n_combo > 0 and n_button > 0


def test_enter_on_the_canvas_still_commits_or_exits(window):
    canvas = window.centralWidget()
    canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    if _focus(window, canvas) is not canvas:
        pytest.skip('offscreen platform would not focus the canvas')
    window.calls.clear()
    QTest.keyClick(canvas, Qt.Key.Key_Return)
    assert window.calls == ['commit', 'exit']


def test_enter_on_the_window_still_commits_or_exits(window):
    focused = QApplication.focusWidget()
    if focused is not None:
        focused.clearFocus()
    QApplication.processEvents()
    window.calls.clear()
    QTest.keyClick(window, Qt.Key.Key_Return)
    assert window.calls == ['commit', 'exit']


def test_focus_in_dock_walks_up_to_the_dock(qapp):
    dock = QDockWidget('d')
    inner = QWidget()
    leaf = QWidget(inner)
    dock.setWidget(inner)
    try:
        assert focus_in_dock(leaf) is True
        assert focus_in_dock(inner) is True
        assert focus_in_dock(QWidget()) is False
    finally:
        dock.deleteLater()


def _dock_child(window, dock_name='_draft_analysis_dock'):
    """A dock child that still lets Enter reach the window.

    #4051 accepts Enter on the Relations lists. #4084 accepts it on the
    closed Status/Type combos, Selected/All toggles and footer buttons.
    A closed Draft analysis combo still ignores the key, so mate-snap
    Enter still commits and the sketch is not exited.
    """
    dock = getattr(window, dock_name)
    dock.show()
    dock.raise_()
    QApplication.processEvents()
    child = dock.findChildren(QComboBox)[0]
    if _focus(window, child) is not child:
        pytest.skip('offscreen platform would not focus %s' % dock_name)
    return child


def _press(widget, key, modifiers=Qt.KeyboardModifier.NoModifier,
           repeat=False):
    QApplication.sendEvent(widget, QKeyEvent(
        QEvent.Type.KeyPress, key, modifiers, '', repeat))
    QApplication.processEvents()


@pytest.mark.parametrize('where', ['dock', 'viewport'])
def test_mate_snap_enter_still_commits_from_a_dock_and_the_canvas(
        window, monkeypatch, where):
    """Lead 2: mate-snap Enter is unchanged, from a dock too.

    ``[dock]`` focuses a Draft analysis combo, not Relations: after
    #4051 and #4084 those widgets accept Enter so it never reaches
    the window.
    """
    class _Mate:
        snapping = True
        active = False
    monkeypatch.setattr(window, '_mate', _Mate(), raising=False)
    monkeypatch.setattr(window, '_commit_mate_snap',
                        lambda: window.calls.append('mate'))
    if where == 'dock':
        target = _dock_child(window)
    else:
        target = window._viewport
        if _focus(window, target) is not target:
            pytest.skip('offscreen platform would not focus the viewport')
    window.calls.clear()
    _press(target, Qt.Key.Key_Return)
    assert window.calls == ['mate']


@pytest.mark.parametrize('key,mods,repeat', [
    (Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier, False),
    (Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier, False),
    (Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier, False),
    (Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, True),
    (Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier, True),
], ids=['keypad', 'shift', 'ctrl', 'held-return', 'held-keypad'])
def test_held_and_modified_enter_in_a_dock_does_not_touch_the_sketch(
        window, key, mods, repeat):
    child = _dock_child(window)
    window.calls.clear()
    _press(child, key, mods)
    for _ in range(3 if repeat else 0):
        _press(child, key, mods, repeat=True)
    assert window.calls == []


def test_escape_from_a_dock_still_reaches_the_window(window, monkeypatch):
    """Only Enter skips the sketch branch; Esc still cancels the sketch."""
    monkeypatch.setattr(window, '_cancel_sketch_on_plane',
                        lambda: window.calls.append('esc') or True)
    child = _dock_child(window)
    window.calls.clear()
    _press(child, Qt.Key.Key_Escape)
    assert window.calls == ['esc']


@pytest.mark.parametrize('where', ['viewport', 'value-box'])
def test_enter_on_the_viewport_and_its_value_box_still_commits_or_exits(
        window, where):
    """The real canvas widgets (not a stand-in) keep the sketch Enter."""
    if where == 'viewport':
        target = window._viewport
    else:
        window._ensure_dimension_box()
        target = window._dimension_value
        target.show()
    if _focus(window, target) is not target:
        pytest.skip('offscreen platform would not focus %s' % where)
    for key, mods in ((Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier),
                      (Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)):
        window.calls.clear()
        _press(target, key, mods)
        assert window.calls == ['commit', 'exit']
    if where == 'value-box':
        target.hide()
