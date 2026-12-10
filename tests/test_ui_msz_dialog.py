"""
tests/test_ui_msz_dialog.py
==========================
The Mark-as-MMC/LMC-size form collects a
MmcSizePlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.msz_dialog import MmcSizeDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = MmcSizeDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as MMC / LMC size'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.kind == 'mmc'
    assert got.label == 'MMC size'
    dialog.close()


def test_lmc_radio_writes_lmc(qapp):
    dialog = MmcSizeDialog(None, face='Box.top', kind='LMC')
    assert dialog._lmc.isChecked()
    got = dialog.placement()
    assert got is not None
    assert got.kind == 'lmc'
    assert got.label == 'LMC size'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = MmcSizeDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as MMC / LMC size'
    assert 'mmc=True' in dialog._note.text()
    assert 'lmc=True' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'Declare dimension' in dialog._note.text()
    assert '#1122' in dialog._note.text()
    assert '#1252' in dialog._note.text()
    assert '#1239' in dialog._note.text()
    assert '#1225' in dialog._note.text()
    assert 'FCF zone' in dialog._note.text()
    assert 'diametral size' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = MmcSizeDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = MmcSizeDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
