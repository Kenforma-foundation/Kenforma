"""
tests/test_ui_l39_relations_dock_enter.py
=========================================
Enter on the Relations dock's filter combos, Selected / All toggles and
footer buttons stays in the dock.

#4051 stopped Return / Enter on the two lists. The closed Status and
Type combos, the Selected / All toggles and the Delete, Delete all,
Suppress and Replace buttons still ignore the key, so it goes on to
``KenformaMainWindow.keyPressEvent``: with a sketch sitting it exits the
sketch, with a mate snap armed it commits, and the focused button never
clicks. One dock-level guard on those widgets: a button clicks and
accepts; a combo or toggle accepts.

Offscreen, no grab, no display marker; the window is destroyed in the
test that built it.

=====  ==============================================  ===============================================
id     mutant                                          pin
=====  ==============================================  ===============================================
G1     guard not installed (tip)                       every test below except other-keys
G2     combos not watched                              ``*[combo-*]``
G3     toggles not watched                             ``*[toggle-*]``
G4     buttons accept but do not click                 ``test_enter_clicks_a_button_once[button-*]``
G5     toggles click too                               ``test_enter_clicks_a_button_once[toggle-*]``
G6     guard stops every key                           ``test_other_keys_still_reach_the_host``
G7     keypad Enter not stopped                        ``test_enter_stays_in_the_dock[*-kp]``
G8     a held Enter repeats the click                  ``test_held_enter_clicks_once``
=====  ==============================================  ===============================================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QVBoxLayout, QWidget,
)

from kenforma.ui.sketch_relation_panel import (               # noqa: E402
    SketchRelationsPanel,
)

WIDGETS = [
    pytest.param('combo', '_status', id='combo-status'),
    pytest.param('combo', '_type', id='combo-type'),
    pytest.param('toggle', '_scope_selected', id='toggle-selected'),
    pytest.param('toggle', '_scope_all', id='toggle-all'),
    pytest.param('button', '_delete', id='button-delete'),
    pytest.param('button', '_delete_all', id='button-delete-all'),
    pytest.param('button', '_suppress', id='button-suppress'),
    pytest.param('button', '_replace', id='button-replace'),
]
KP = Qt.KeyboardModifier.KeypadModifier
NONE = Qt.KeyboardModifier.NoModifier
KEYS = [
    pytest.param(Qt.Key.Key_Return, NONE, id='return'),
    pytest.param(Qt.Key.Key_Enter, NONE, id='enter'),
    pytest.param(Qt.Key.Key_Enter, KP, id='kp'),
]


class _Host(QWidget):
    """Stands in for the main window; records keys that reach it."""

    def __init__(self):
        super().__init__()
        self.keys = []
        self.panel = SketchRelationsPanel()
        QVBoxLayout(self).addWidget(self.panel)

    def keyPressEvent(self, event):
        self.keys.append(event.key())
        super().keyPressEvent(event)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def host(qapp):
    h = _Host()
    yield h
    h.close()
    h.deleteLater()
    QApplication.processEvents()


def _widget(panel, attr):
    widget = getattr(panel, attr)
    widget.setEnabled(True)
    return widget


def _state(kind, widget):
    if kind == 'combo':
        return widget.currentIndex()
    return widget.isChecked()


@pytest.mark.parametrize('key,mod', KEYS)
@pytest.mark.parametrize('kind,attr', WIDGETS)
def test_enter_stays_in_the_dock(host, kind, attr, key, mod):
    QTest.keyClick(_widget(host.panel, attr), key, mod)
    assert host.keys == []


@pytest.mark.parametrize('kind,attr', WIDGETS)
def test_enter_clicks_a_button_once(host, kind, attr):
    widget = _widget(host.panel, attr)
    clicks = []
    if kind != 'combo':
        widget.clicked.connect(lambda *_a: clicks.append(attr))
    before = _state(kind, widget)
    QTest.keyClick(widget, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert clicks == ([attr] if kind == 'button' else [])
    assert _state(kind, widget) == before
    if kind == 'combo':
        assert widget.view().isVisible() is False


@pytest.mark.parametrize('kind,attr', [p for p in WIDGETS if p.values[0] == 'button'])
def test_held_enter_clicks_once(host, kind, attr):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent

    widget = _widget(host.panel, attr)
    clicks = []
    widget.clicked.connect(lambda *_a: clicks.append(attr))
    for repeat in (False, True, True, True):
        QApplication.sendEvent(widget, QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, NONE, '', repeat))
    QApplication.processEvents()
    assert clicks == [attr]
    assert host.keys == []


@pytest.mark.parametrize('kind,attr', WIDGETS)
def test_other_keys_still_reach_the_host(host, kind, attr):
    QTest.keyClick(_widget(host.panel, attr), Qt.Key.Key_Escape)
    assert Qt.Key.Key_Escape in host.keys


@pytest.mark.parametrize('mode', ['sketch', 'mate'])
def test_enter_on_the_dock_never_exits_or_commits(qapp, mode):
    from ._ui_window import closing, without_gl
    from kenforma.ui.mainwindow import KenformaMainWindow

    with without_gl():
        window = KenformaMainWindow()
    try:
        calls = []
        if mode == 'sketch':
            window._sketch_canvas_active = lambda: True
            window._consume_enter_for_sketch_tool = lambda: False
            window._exit_sketch = lambda: calls.append('exit')
        else:
            window._mate = SimpleNamespace(snapping=True)
            window._commit_mate_snap = lambda: calls.append('commit')
        panel = window._relations_panel
        panel.blockSignals(True)   # clicks are counted; the window's slots stay out
        clicks = []
        for param in WIDGETS:
            kind, attr = param.values
            widget = _widget(panel, attr)
            if kind == 'button':
                widget.clicked.connect(
                    lambda *_a, name=attr: clicks.append(name))
            QTest.keyClick(widget, Qt.Key.Key_Return)
            QApplication.processEvents()
            assert calls == [], attr
        assert clicks == ['_delete', '_delete_all', '_suppress', '_replace']
        panel.blockSignals(False)
        # The hooks are live: Enter on the window itself still reaches them.
        QTest.keyClick(window, Qt.Key.Key_Return)
        assert calls == ['exit' if mode == 'sketch' else 'commit']
    finally:
        closing(window, destroy=True)
