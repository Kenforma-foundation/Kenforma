"""
tests/test_ui_l39_remove_row_selection.py
=========================================
L39 #57: the Edit shell override list and the Loft options guide list
keep a current row after a Remove, and their Remove buttons name the
Delete / Backspace keys (QA2 #4049 FU1-FU3).

On main, removing the last of several Shell overrides leaves
``currentRow == -1``, so a second Delete removes nothing; Loft's
``takeItem`` already selects the new last row. Both Remove buttons
have an empty tooltip. The keys themselves are #4049's
:func:`kenforma.ui.row_keys.on_row_keys`; this file pins what is
current after each removal.

Offscreen, no grab, no main window, no OCC (the Loft snapshot is built
directly).

Behaviour mutant table:

=====  ================================================  ==============================================
id     mutant                                            pin
=====  ================================================  ==============================================
S1     Shell leaves currentRow -1 (main)                 ``test_shell_delete_last_selects_the_new_last``
S2     Shell clears the current row after any Remove     ``test_shell_delete_middle_selects_the_next``
S3     Shell selects row 0 instead of the new last       ``test_shell_delete_last_selects_the_new_last``
L1     Loft clears the current row after a Remove        ``test_loft_delete_*``
T1     Remove tooltips empty (main)                      ``test_remove_buttons_name_the_keys``
=====  ================================================  ==============================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtTest import QTest                                # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton         # noqa: E402

from kenforma.ui.product_loft_options import (                # noqa: E402
    LoftAdvancedSnapshot,
)
from kenforma.ui.product_loft_options_dialog import (         # noqa: E402
    LoftOptionsDialog,
)
from kenforma.ui.shell_dialog import ShellDialog              # noqa: E402

OVERRIDES = (('Boss.top', 3.0, 'mm'), ('Boss.side_0', 4.0, 'mm'),
             ('Boss.side_1', 5.0, 'mm'))
GUIDES = ('rail', 'spine', 'tail')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _close(widget) -> None:
    widget.close()
    widget.deleteLater()
    QApplication.processEvents()


def _shell():
    return ShellDialog(None, thickness=2.0, face_thickness=OVERRIDES)


def _loft():
    snap = LoftAdvancedSnapshot(
        name='Duct', call_kind='loft', sketches=('s0', 's1'), guides=GUIDES)
    dialog = LoftOptionsDialog(
        None, snapshot=snap, live_sketches=('s0', 's1') + GUIDES)
    dialog.set_guides(GUIDES)
    return dialog


def _faces(dialog):
    return [row[0] for row in dialog._overrides]


def test_shell_delete_last_selects_the_new_last(qapp):
    dialog = _shell()
    try:
        lst = dialog._override_list
        lst.setCurrentRow(2)
        QTest.keyClick(lst, Qt.Key.Key_Delete)
        assert _faces(dialog) == ['Boss.top', 'Boss.side_0']
        assert lst.currentRow() == 1
        # The thickness field follows the new current row.
        assert dialog._override_thickness.text() == '4 mm'
        # Bottom-up Delete keeps going, as on Loft.
        QTest.keyClick(lst, Qt.Key.Key_Backspace)
        assert _faces(dialog) == ['Boss.top']
        assert lst.currentRow() == 0
        QTest.keyClick(lst, Qt.Key.Key_Delete)
        assert _faces(dialog) == []
        assert lst.currentRow() == -1
    finally:
        _close(dialog)


def test_shell_delete_middle_selects_the_next(qapp):
    dialog = _shell()
    try:
        lst = dialog._override_list
        lst.setCurrentRow(1)
        QTest.keyClick(lst, Qt.Key.Key_Delete)
        assert _faces(dialog) == ['Boss.top', 'Boss.side_1']
        assert lst.currentRow() == 1
    finally:
        _close(dialog)


def test_loft_delete_last_selects_the_new_last(qapp):
    dialog = _loft()
    try:
        lst = dialog._guides_list
        lst.setCurrentRow(2)
        QTest.keyClick(lst, Qt.Key.Key_Delete)
        assert dialog.guides() == ('rail', 'spine')
        assert lst.currentRow() == 1
    finally:
        _close(dialog)


def test_loft_delete_middle_selects_the_next(qapp):
    dialog = _loft()
    try:
        lst = dialog._guides_list
        lst.setCurrentRow(1)
        QTest.keyClick(lst, Qt.Key.Key_Backspace)
        assert dialog.guides() == ('rail', 'tail')
        assert lst.currentRow() == 1
    finally:
        _close(dialog)


def test_remove_buttons_name_the_keys(qapp):
    shell = _shell()
    loft = _loft()
    try:
        assert shell._remove_override.toolTip() == (
            'Remove the selected override (Delete or Backspace)')
        guide_remove = loft.findChild(QPushButton, 'loftAdvancedGuideRemove')
        assert guide_remove is not None
        assert guide_remove.toolTip() == (
            'Remove the selected guide (Delete or Backspace)')
    finally:
        _close(shell)
        _close(loft)
