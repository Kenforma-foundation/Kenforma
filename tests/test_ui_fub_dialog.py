"""
tests/test_ui_fub_dialog.py
==========================
The Mark-as-FCF-unit-basis form collects a
FcfUnitBasisPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.fub_dialog import FcfUnitBasisDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = FcfUnitBasisDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as FCF unit-basis'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'unit_basis'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = FcfUnitBasisDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as FCF unit-basis'
    assert 'unit_basis=True' in dialog._note.text()
    assert 'FCF' in dialog._note.text()
    assert 'Declare tolerance' in dialog._note.text()
    assert '#1110' in dialog._note.text()
    assert '#1179' in dialog._note.text()
    assert 'Mark as unit-basis' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = FcfUnitBasisDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = FcfUnitBasisDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
