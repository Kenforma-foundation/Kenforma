"""
tests/test_ui_fudo_dialog.py
===========================
The Mark-as-FCF-unequally-disposed-offset form collects a
FcfUnequallyDisposedOffsetPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.fudo_dialog import (  # noqa: E402
    FcfUnequallyDisposedOffsetDialog,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = FcfUnequallyDisposedOffsetDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as FCF unequally disposed offset'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.offset == pytest.approx(0.1)
    assert got.label == '\u24CA 0.1'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = FcfUnequallyDisposedOffsetDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as FCF unequally disposed offset'
    assert dialog._offset.placeholderText() == 'Offset (mm, ≥ 0)'
    assert 'unequally_disposed_offset=' in dialog._note.text()
    assert 'FCF' in dialog._note.text()
    assert 'Declare tolerance' in dialog._note.text()
    assert '#1161' in dialog._note.text()
    assert '#1160' in dialog._note.text()
    assert '#1154' in dialog._note.text()
    assert '\u24CA' in dialog._note.text()
    dialog.close()


def test_a_asked_offset_is_the_amount(qapp):
    dialog = FcfUnequallyDisposedOffsetDialog(
        None, face='Box.top', offset=0.2)
    assert dialog._offset.text() == '0.2'
    got = dialog.placement()
    assert got is not None
    assert got.offset == pytest.approx(0.2)
    assert got.label == '\u24CA 0.2'
    dialog.close()


def test_a_negative_offset_is_not_accepted(qapp):
    dialog = FcfUnequallyDisposedOffsetDialog(None, face='Box.top')
    dialog._offset.setText('-0.1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'magnitude' in dialog._note.text()
    dialog.close()


def test_zero_is_accepted(qapp):
    dialog = FcfUnequallyDisposedOffsetDialog(
        None, face='Box.top', offset=0.0)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = FcfUnequallyDisposedOffsetDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = FcfUnequallyDisposedOffsetDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
