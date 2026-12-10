"""
tests/test_ui_chf_dialog.py
===========================
The Mark-as-chamfer form collects a ChamferPlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.chf_dialog import ChamferNoteDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ChamferNoteDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as chamfer'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'CH'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = ChamferNoteDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as chamfer'
    assert 'chamfer=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert '§4.5.16.1' in dialog._note.text()
    assert '× 45°' in dialog._note.text()
    assert '⌓' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = ChamferNoteDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ChamferNoteDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
