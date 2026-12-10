"""
tests/test_ui_l39_hour_path_enter.py
====================================
Enter on the Hour path step list runs the current beat's primary
button, exactly like clicking it, and the key stops at the dock.

On main the step list answers only ``currentRowChanged``: a keyboard
user can move between steps but has to Tab to the primary button to
act, and an Enter on the list is ignored and goes on to the dock's
parents (the main window). The panel now filters Return / Enter on the
list and calls ``_primary_btn.click()`` (so a disabled primary still
does nothing) and accepts the key. Auto-repeats are accepted and run
nothing: a completed beat moves the primary on, so each repeat would
run the next beat. Offscreen, no grab,
no main window (a plain host widget records any key that escapes).

Behaviour mutant table:

=====  ============================================  ==========================================
id     mutant                                        pin
=====  ============================================  ==========================================
H1     list not watched by an event filter           ``test_enter_runs_the_current_beat``
H2     filter emits open_sample regardless of beat   ``test_enter_follows_the_beat``
H3     filter lets Enter go on (returns False)       ``test_enter_does_not_reach_the_host``
H4     filter calls _on_primary (ignores disabled)   ``test_enter_respects_a_disabled_primary``
H5     no auto-repeat guard                          ``test_held_enter_runs_one_beat``
H6     every list key stopped                        ``test_other_keys_still_reach_the_host``,
                                                     ``test_arrows_still_move_the_step``
H7     Escape stopped too                            ``test_other_keys_still_reach_the_host``
H8     only unmodified Enter (keypad Enter leaks)    ``test_enter_does_not_reach_the_host[kp]``
=====  ============================================  ==========================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import QEvent, Qt                           # noqa: E402
from PyQt6.QtGui import QKeyEvent                             # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QVBoxLayout, QWidget,
)

from kenforma.ui.hour_path import SKETCH_FACE                  # noqa: E402
from kenforma.ui.hour_path_panel import HourPathPanel         # noqa: E402

KEYS = [Qt.Key.Key_Return, Qt.Key.Key_Enter]
KP = Qt.KeyboardModifier.KeypadModifier
ENTERS = [
    pytest.param(Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, id='return'),
    pytest.param(Qt.Key.Key_Enter, Qt.KeyboardModifier.NoModifier, id='enter'),
    pytest.param(Qt.Key.Key_Enter, KP, id='kp'),
]


class _Host(QWidget):
    """Stands in for the main window; records keys that reach it."""

    def __init__(self):
        super().__init__()
        self.keys = []
        self.seen = []
        self.panel = HourPathPanel()
        QVBoxLayout(self).addWidget(self.panel)
        p = self.panel
        p.open_sample_requested.connect(lambda: self.seen.append('sample'))
        p.sketch_named_face_requested.connect(
            lambda face: self.seen.append(f'sketch:{face}'))
        p.extrude_requested.connect(lambda: self.seen.append('extrude'))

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


@pytest.mark.parametrize('key', KEYS)
def test_enter_runs_the_current_beat(host, key):
    QTest.keyClick(host.panel._list, key)
    assert host.seen == ['sample']


def test_enter_follows_the_beat(host):
    host.panel.complete_current('sample')
    QTest.keyClick(host.panel._list, Qt.Key.Key_Return)
    host.panel.complete_current('sketch')
    QTest.keyClick(host.panel._list, Qt.Key.Key_Return)
    assert host.seen == [f'sketch:{SKETCH_FACE}', 'extrude']
    assert SKETCH_FACE == 'Pad.top'


@pytest.mark.parametrize('key,mod', ENTERS)
def test_enter_does_not_reach_the_host(host, key, mod):
    QTest.keyClick(host.panel._list, key, mod)
    assert host.keys == []


def test_held_enter_runs_one_beat(host):
    # The sample opens and its beat completes, so the primary is now
    # "sketch". The repeats must not run it.
    host.panel.open_sample_requested.connect(
        lambda: host.panel.complete_current('sample'))
    lst = host.panel._list
    QTest.keyClick(lst, Qt.Key.Key_Return)
    for _ in range(4):
        ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return,
                       Qt.KeyboardModifier.NoModifier, '\r', True, 1)
        QApplication.sendEvent(lst, ev)
        assert ev.isAccepted()
    assert host.seen == ['sample']
    assert host.panel.tour.index == 1
    assert host.keys == []


@pytest.mark.parametrize('key,mod', [
    pytest.param(Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier, id='esc'),
    pytest.param(Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier, id='del'),
    pytest.param(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier, id='ctrl-z'),
])
def test_other_keys_still_reach_the_host(host, key, mod):
    QTest.keyClick(host.panel._list, key, mod)
    assert key in host.keys
    assert host.seen == []


def test_arrows_still_move_the_step(host):
    host.panel.complete_current('sample')
    lst = host.panel._list
    QTest.keyClick(lst, Qt.Key.Key_Up)
    assert lst.currentRow() == 0
    QTest.keyClick(lst, Qt.Key.Key_Down)
    assert lst.currentRow() == 1
    assert host.seen == []


def test_enter_respects_a_disabled_primary(host):
    host.panel._primary_btn.setEnabled(False)
    QTest.keyClick(host.panel._list, Qt.Key.Key_Return)
    assert host.seen == []
    assert host.keys == []
