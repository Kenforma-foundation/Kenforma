"""
tests/test_ui_dc_dialog.py
==========================
The Mark-as-double-circle form collects a DoubleCirclePlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.dc_dialog import DoubleCircleDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = DoubleCircleDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as double-circle'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == '⊚'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = DoubleCircleDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as double-circle'
    assert 'all_over=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'double circle' in dialog._note.text()
    assert '3.2 mm' in dialog._note.text()
    assert '1.8 mm' in dialog._note.text()
    assert '6 mm' in dialog._note.text()
    assert '◎' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = DoubleCircleDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = DoubleCircleDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
