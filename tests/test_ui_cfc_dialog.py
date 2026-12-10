"""
tests/test_ui_cfc_dialog.py
===========================
The Mark-as-composite-FCF form collects a CompositeFcfPlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.cfc_dialog import CompositeFcfDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as composite FCF'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.zone == pytest.approx(0.1)
    assert got.diametral is False
    assert got.datums == ()
    dialog.close()


def test_it_keeps_a_typed_zone_and_datums(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top', diametral=True)
    dialog._zone.setText('0.1')
    dialog._datums.setText('A')
    got = dialog.placement()
    assert got is not None
    assert got.zone == pytest.approx(0.1)
    assert got.diametral is True
    assert got.datums == ('A',)
    dialog.close()


def test_a_looser_zone_does_not_accept(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top', zone=0.1, upper=0.5)
    dialog._zone.setText('0.8')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._zone.setText('0.1')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_zero_zone_does_not_accept(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top')
    dialog._zone.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.close()


def test_junk_zone_does_not_accept(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top')
    dialog._zone.setText('tight')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = CompositeFcfDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as composite FCF'
    assert 'composite=' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'Declare tolerance' in dialog._note.text()
    assert 'tighter' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = CompositeFcfDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
