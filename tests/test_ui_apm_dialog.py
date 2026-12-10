"""
tests/test_ui_apm_dialog.py
==========================
The Mark-as-asymmetric-plus/minus form collects an
AsymPlusMinusPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.apm_dialog import AsymPlusMinusDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = AsymPlusMinusDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as asymmetric plus/minus'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.plus == pytest.approx(0.1)
    assert got.minus == pytest.approx(0.05)
    assert got.label == '+0.1 / -0.05'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = AsymPlusMinusDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as asymmetric plus/minus'
    assert dialog._plus.placeholderText() == 'Plus (mm, ≥ 0)'
    assert dialog._minus.placeholderText() == 'Minus (mm, ≥ 0)'
    assert 'plus=' in dialog._note.text()
    assert 'minus=' in dialog._note.text()
    assert 'PlusMinus' in dialog._note.text()
    assert '#745' in dialog._note.text()
    assert '#751' in dialog._note.text()
    assert '#1225' in dialog._note.text()
    assert '#1203' in dialog._note.text()
    assert '#1217' in dialog._note.text()
    dialog.close()


def test_a_asked_band_is_the_amount(qapp):
    dialog = AsymPlusMinusDialog(
        None, face='Box.top', plus=0.2, minus=0.04)
    assert dialog._plus.text() == '0.2'
    assert dialog._minus.text() == '0.04'
    got = dialog.placement()
    assert got is not None
    assert got.plus == pytest.approx(0.2)
    assert got.minus == pytest.approx(0.04)
    assert got.label == '+0.2 / -0.04'
    dialog.close()


def test_a_negative_plus_is_not_accepted(qapp):
    dialog = AsymPlusMinusDialog(None, face='Box.top')
    dialog._plus.setText('-0.1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'magnitude' in dialog._note.text()
    dialog.close()


def test_a_negative_minus_is_not_accepted(qapp):
    dialog = AsymPlusMinusDialog(None, face='Box.top')
    dialog._minus.setText('-0.1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'magnitude' in dialog._note.text()
    dialog.close()


def test_zero_is_accepted(qapp):
    dialog = AsymPlusMinusDialog(
        None, face='Box.top', plus=0.0, minus=0.0)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = AsymPlusMinusDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = AsymPlusMinusDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
