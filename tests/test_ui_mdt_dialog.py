"""
tests/test_ui_mdt_dialog.py
===========================
The Mark-as-movable-datum-target form collects a
MovableDatumTargetPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.mdt_dialog import MovableDatumTargetDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as movable datum target'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.index == 1
    assert got.is_point is True
    assert got.movable is True
    dialog.close()


def test_it_keeps_a_typed_index_and_area(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    dialog._index.setText('2')
    dialog._area.setText('6.0')
    got = dialog.placement()
    assert got is not None
    assert got.index == 2
    assert got.area == pytest.approx(6.0)
    assert got.is_point is False
    assert got.movable is True
    dialog.close()


def test_blank_area_is_a_point(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top', index=1)
    dialog._area.setText('')
    got = dialog.placement()
    assert got is not None
    assert got.is_point is True
    dialog.close()


def test_index_zero_does_not_accept(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    dialog._index.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._index.setText('1')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_junk_area_does_not_accept(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    dialog._area.setText('wide')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as movable datum target'
    assert 'datum_target' in dialog._note.text()
    assert 'movable=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'as_datum' in dialog._note.text()
    assert 'Mark as datum' in dialog._note.text()
    assert 'Mark as datum target' in dialog._note.text()
    assert 'one-based' in dialog._note.text()
    assert 'does not flip' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
