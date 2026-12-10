"""
tests/test_ui_aro_dialog.py
==========================
The Mark-as-arrows-outside form collects a
ArrowsOutsidePlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.aro_dialog import ArrowsOutsideDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ArrowsOutsideDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as arrows outside'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'arrows_outside'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = ArrowsOutsideDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as arrows outside'
    assert 'arrows_outside=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Declare dimension' in dialog._note.text()
    assert 'Drawings' in dialog._note.text()
    assert 'datum MMC / LMC' in dialog._note.text()
    assert 'diametral' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = ArrowsOutsideDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ArrowsOutsideDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
