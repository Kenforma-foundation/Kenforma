"""
tests/test_ui_udp_dialog.py
===========================
The Mark-as-unequally-disposed form collects an
UnequallyDisposedPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.udp_dialog import UnequallyDisposedDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = UnequallyDisposedDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as unequally disposed'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == '\u24CA'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = UnequallyDisposedDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as unequally disposed'
    assert 'unequally_disposed=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert '\u24CA' in dialog._note.text()
    assert 'Declare dimension' in dialog._note.text()
    assert 'size or angle' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = UnequallyDisposedDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = UnequallyDisposedDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
