"""
tests/test_ui_btwe_dialog.py
============================
The Mark-as-between-A/B form collects a BetweenExtremitiesPlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.btwe_dialog import BetweenExtremitiesDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as between A/B'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.between_from == 'A'
    assert got.between_to == 'B'
    assert got.label == '↔ A/B'
    dialog.close()


def test_it_normalises_typed_letters(qapp):
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    dialog._from.setText('c')
    dialog._to.setText('d')
    got = dialog.placement()
    assert got is not None
    assert got.between_from == 'C'
    assert got.between_to == 'D'
    dialog.close()


def test_reserved_letter_does_not_accept(qapp):
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    dialog._from.setText('I')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._from.setText('A')
    dialog._to.setText('B')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_the_same_letter_twice_does_not_accept(qapp):
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    dialog._from.setText('A')
    dialog._to.setText('A')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as between A/B'
    assert 'between_from' in dialog._note.text()
    assert 'between_to' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert '↔ A/B' in dialog._note.text()
    assert 'I, O, Q' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = BetweenExtremitiesDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
