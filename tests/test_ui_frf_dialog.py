"""
tests/test_ui_frf_dialog.py
==========================
The Mark-as-FCF-reference form collects a
FcfReferencePlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.frf_dialog import FcfReferenceDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = FcfReferenceDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as FCF reference'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'reference'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = FcfReferenceDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as FCF reference'
    assert 'reference=True' in dialog._note.text()
    assert 'FCF' in dialog._note.text()
    assert 'Declare tolerance' in dialog._note.text()
    assert '#1091' in dialog._note.text()
    assert '#1192' in dialog._note.text()
    assert 'Mark as reference' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = FcfReferenceDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = FcfReferenceDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
