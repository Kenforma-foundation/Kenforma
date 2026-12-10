"""
tests/test_ui_l39_row_keys.py
=============================
:mod:`kenforma.ui.row_keys` — one helper for rows that answer a key the
way they already answer a click or a button — and its first adopters:
Delete / Backspace on an Edit shell face-thickness override row and on
a Loft options guide row is that dialog's Remove button.

On main both lists ignore Delete: a row can be removed only with the
mouse. The helper calls the button's own ``click``, so a disabled
Remove (read-only overrides) still removes nothing. Enter-on-row users
(#4039, #4044, #4045, #4046, all open at write time) can move to the
helper later; this file does not touch them.

Offscreen, no grab, no main window, no OCC (the Loft snapshot is built
directly).

Behaviour mutant table:

=====  ================================================  ==============================================
id     mutant                                            pin
=====  ================================================  ==============================================
R1     no filter on the override list                    ``test_shell_delete_removes_the_current_row``
R2     no filter on the guides list                      ``test_loft_delete_removes_the_current_guide``
R3     action bypasses the button (slot, not click)      ``test_shell_delete_respects_disabled_remove``
R4     helper ignores the modifier check                 ``test_helper_leaves_modified_keys_alone``
R5     helper fires while a cell editor is open          ``test_helper_waits_for_an_open_editor``
R6     helper lets the key go on (returns False)         ``test_helper_runs_and_stops_the_key``
=====  ================================================  ==============================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QListWidget, QListWidgetItem, QVBoxLayout, QWidget,
)

from kenforma.ui.product_loft_options import (                # noqa: E402
    LoftAdvancedSnapshot,
)
from kenforma.ui.product_loft_options_dialog import (         # noqa: E402
    LoftOptionsDialog,
)
from kenforma.ui.row_keys import (                            # noqa: E402
    DELETE_KEYS, ENTER_KEYS, on_row_keys,
)
from kenforma.ui.shell_dialog import ShellDialog              # noqa: E402

OVERRIDES = (('Boss.top', 3.0, 'mm'), ('Boss.side_0', 4.0, 'mm'))
#: Literal keys, not ``DELETE_KEYS``: a pin parametrized on the constant
#: under test passes when the constant loses a key.
DEL_LITERAL = [Qt.Key.Key_Delete, Qt.Key.Key_Backspace]


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _close(widget) -> None:
    widget.close()
    widget.deleteLater()
    QApplication.processEvents()


class _Host(QWidget):
    """Records keys that get past the list."""

    def __init__(self):
        super().__init__()
        self.keys = []
        self.calls = []
        self.view = QListWidget()
        for text in ('a', 'b'):
            item = QListWidgetItem(text)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
            self.view.addItem(item)
        QVBoxLayout(self).addWidget(self.view)
        self.filter = on_row_keys(
            self.view, ENTER_KEYS, lambda: self.calls.append('run'))

    def keyPressEvent(self, event):
        self.keys.append(event.key())
        super().keyPressEvent(event)


@pytest.mark.parametrize('key', DEL_LITERAL)
def test_shell_delete_removes_the_current_row(qapp, key):
    dialog = ShellDialog(None, thickness=2.0, face_thickness=OVERRIDES)
    try:
        assert dialog._override_list.count() == 2
        dialog._override_list.setCurrentRow(1)
        # Moving the current row alone removes nothing; only the key does.
        assert dialog._override_list.count() == 2
        QTest.keyClick(dialog._override_list, key)
        assert [row[0] for row in dialog._overrides] == ['Boss.top']
        assert dialog._override_list.count() == 1
    finally:
        _close(dialog)


def test_shell_delete_respects_disabled_remove(qapp):
    dialog = ShellDialog(None, thickness=2.0, face_thickness=OVERRIDES,
                         face_thickness_writable=False)
    try:
        assert not dialog._remove_override.isEnabled()
        dialog._override_list.setCurrentRow(0)
        QTest.keyClick(dialog._override_list, Qt.Key.Key_Delete)
        assert [row[0] for row in dialog._overrides] == [
            'Boss.top', 'Boss.side_0']
    finally:
        _close(dialog)


@pytest.mark.parametrize('key', DEL_LITERAL)
def test_loft_delete_removes_the_current_guide(qapp, key):
    snap = LoftAdvancedSnapshot(
        name='Duct', call_kind='loft', sketches=('s0', 's1'),
        guides=('rail', 'spine'))
    dialog = LoftOptionsDialog(
        None, snapshot=snap, live_sketches=('s0', 's1', 'rail', 'spine'))
    try:
        dialog.set_guides(('rail', 'spine'))
        dialog._guides_list.setCurrentRow(0)
        assert dialog.guides() == ('rail', 'spine')
        QTest.keyClick(dialog._guides_list, key)
        assert dialog.guides() == ('spine',)
    finally:
        _close(dialog)


@pytest.mark.parametrize('key', ENTER_KEYS)
def test_helper_runs_and_stops_the_key(qapp, key):
    host = _Host()
    try:
        host.view.setCurrentRow(0)
        QTest.keyClick(host.view, key)
        assert host.calls == ['run']
        assert host.keys == []
    finally:
        _close(host)


def test_helper_leaves_modified_keys_alone(qapp):
    host = _Host()
    try:
        host.view.setCurrentRow(0)
        QTest.keyClick(host.view, Qt.Key.Key_Return,
                       Qt.KeyboardModifier.ControlModifier)
        assert host.calls == []
        QTest.keyClick(host.view, Qt.Key.Key_Enter,
                       Qt.KeyboardModifier.KeypadModifier)
        assert host.calls == ['run']
    finally:
        _close(host)


def test_helper_waits_for_an_open_editor(qapp):
    host = _Host()
    try:
        host.show()
        QApplication.processEvents()
        host.view.setCurrentRow(0)
        host.view.editItem(host.view.item(0))
        QApplication.processEvents()
        assert host.view.state() == host.view.State.EditingState
        QApplication.sendEvent(
            host.view, _key_event(Qt.Key.Key_Return))
        assert host.calls == []
    finally:
        _close(host)


def _key_event(key):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent
    return QKeyEvent(QEvent.Type.KeyPress, key,
                     Qt.KeyboardModifier.NoModifier)


def _repeat(key):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QKeyEvent
    return QKeyEvent(QEvent.Type.KeyPress, key,
                     Qt.KeyboardModifier.NoModifier, '', True, 1)


@pytest.mark.parametrize('key', ENTER_KEYS)
def test_helper_held_key_runs_once_and_stops(qapp, key):
    """Auto-repeats are accepted and do nothing: one press, one action."""
    host = _Host()
    try:
        host.view.setCurrentRow(0)
        QTest.keyClick(host.view, key)
        for _ in range(3):
            event = _repeat(key)
            QApplication.sendEvent(host.view, event)
            assert event.isAccepted()
        assert host.calls == ['run']
        assert host.keys == []
    finally:
        _close(host)


def test_shell_held_delete_removes_one_row(qapp):
    overrides = OVERRIDES + (('Cut.wall', 5.0, 'mm'),)
    dialog = ShellDialog(None, thickness=2.0, face_thickness=overrides)
    try:
        dialog._override_list.setCurrentRow(0)
        QTest.keyClick(dialog._override_list, Qt.Key.Key_Delete)
        for _ in range(3):
            QApplication.sendEvent(
                dialog._override_list, _repeat(Qt.Key.Key_Delete))
        assert [row[0] for row in dialog._overrides] == [
            'Boss.side_0', 'Cut.wall']
    finally:
        _close(dialog)


def test_loft_held_delete_removes_one_guide(qapp):
    snap = LoftAdvancedSnapshot(
        name='Duct', call_kind='loft', sketches=('s0', 's1'),
        guides=('rail', 'spine', 'tail'))
    dialog = LoftOptionsDialog(
        None, snapshot=snap,
        live_sketches=('s0', 's1', 'rail', 'spine', 'tail'))
    try:
        dialog.set_guides(('rail', 'spine', 'tail'))
        dialog._guides_list.setCurrentRow(0)
        QTest.keyClick(dialog._guides_list, Qt.Key.Key_Backspace)
        for _ in range(3):
            QApplication.sendEvent(
                dialog._guides_list, _repeat(Qt.Key.Key_Backspace))
        assert dialog.guides() == ('spine', 'tail')
    finally:
        _close(dialog)


def test_helper_stops_the_key_with_no_current_row(qapp):
    """No row: the action decides (a Remove click is a no-op), and the
    key still never reaches the parents."""
    host = _Host()
    try:
        host.view.setCurrentRow(-1)
        QTest.keyClick(host.view, Qt.Key.Key_Return)
        assert host.keys == []
    finally:
        _close(host)
