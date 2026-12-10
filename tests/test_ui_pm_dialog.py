"""
tests/test_ui_pm_dialog.py
=========================
The Mark-as-plus-minus form collects a
PlusMinusPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.pm_dialog import PlusMinusDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = PlusMinusDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as plus-minus'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.plus_minus == pytest.approx(0.1)
    assert got.label == '\u00b10.1'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = PlusMinusDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as plus-minus'
    assert dialog._plus_minus.placeholderText() == 'Plus-minus (mm, ≥ 0)'
    assert 'plus_minus=' in dialog._note.text()
    assert 'PlusMinus' in dialog._note.text()
    assert '#745' in dialog._note.text()
    assert '#751' in dialog._note.text()
    assert '#1203' in dialog._note.text()
    assert '#1217' in dialog._note.text()
    dialog.close()


def test_a_asked_band_is_the_amount(qapp):
    dialog = PlusMinusDialog(None, face='Box.top', plus_minus=0.2)
    assert dialog._plus_minus.text() == '0.2'
    got = dialog.placement()
    assert got is not None
    assert got.plus_minus == pytest.approx(0.2)
    assert got.label == '\u00b10.2'
    dialog.close()


def test_a_negative_band_is_not_accepted(qapp):
    dialog = PlusMinusDialog(None, face='Box.top')
    dialog._plus_minus.setText('-0.1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'magnitude' in dialog._note.text()
    dialog.close()


def test_zero_is_accepted(qapp):
    dialog = PlusMinusDialog(None, face='Box.top', plus_minus=0.0)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = PlusMinusDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = PlusMinusDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
