"""
tests/test_ui_dia_dialog.py
==========================
The Mark-as-diametral form collects a
DiametralPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.dia_dialog import DiametralDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = DiametralDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as diametral'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'diametral'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = DiametralDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as diametral'
    assert 'diametral=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'Declare tolerance' in dialog._note.text()
    assert 'FCF zone' in dialog._note.text()
    assert 'MMC / LMC' in dialog._note.text()
    assert 'average' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = DiametralDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = DiametralDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
