"""
tests/test_ui_datum_dialog.py
============================
The Mark-as-datum form collects a DatumPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.datum_dialog import DatumDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = DatumDialog(None, face='Box.top', letter='A')
    assert dialog.windowTitle() == 'Mark as datum'
    assert dialog._face_note.text() == 'Box.top'
    assert dialog.letter() == 'A'
    dialog.close()


def test_the_note_points_at_datum_target(qapp):
    dialog = DatumDialog(None, face='Box.top', letter='A')
    assert 'Mark as datum target' in dialog._note.text()
    assert 'movable datum target' in dialog._note.text()
    dialog.close()


def test_it_normalises_a_typed_letter(qapp):
    dialog = DatumDialog(None, face='Box.top', letter='A')
    dialog._letter.setText('b')
    assert dialog.letter() == 'B'
    dialog.close()


def test_reserved_letter_does_not_accept(qapp):
    dialog = DatumDialog(None, face='Box.top', letter='A')
    dialog._letter.setText('I')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._letter.setText('A')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = DatumDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
