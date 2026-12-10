"""
tests/test_ui_mmc_dialog.py
==========================
The Mark-as-MMC/LMC form collects a
MmcPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.mmc_dialog import MmcDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = MmcDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as MMC / LMC'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.kind == 'MMC'
    assert got.label == 'MMC'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = MmcDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as MMC / LMC'
    assert dialog._mmc.text() == 'MMC'
    assert dialog._lmc.text() == 'LMC'
    assert 'modifier=Modifier.MMC' in dialog._note.text()
    assert 'modifier=Modifier.LMC' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'Declare tolerance' in dialog._note.text()
    assert 'FCF zone' in dialog._note.text()
    dialog.close()


def test_lmc_is_the_other_modifier(qapp):
    dialog = MmcDialog(None, face='Box.top', kind='LMC')
    assert dialog._lmc.isChecked()
    got = dialog.placement()
    assert got is not None
    assert got.kind == 'LMC'
    assert got.label == 'LMC'
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = MmcDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = MmcDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
