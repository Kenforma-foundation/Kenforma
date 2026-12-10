"""
tests/test_ui_nx_dialog.py
==========================
The Mark-as-nX form collects an NxPlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.nx_dialog import NxDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = NxDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as nX'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.places == 2
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = NxDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as nX'
    assert dialog._places.placeholderText() == 'Places (integer ≥ 2)'
    assert 'places=N' in dialog._note.text()
    assert 'nX' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert '1X is not repetitive' in dialog._note.text()
    dialog.close()


def test_four_places_is_the_asked_count(qapp):
    dialog = NxDialog(None, face='Box.top', places=4)
    assert dialog._places.text() == '4'
    got = dialog.placement()
    assert got is not None
    assert got.places == 4
    assert got.label == '4X'
    dialog.close()


def test_one_place_is_not_accepted(qapp):
    dialog = NxDialog(None, face='Box.top')
    dialog._places.setText('1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert 'two or more' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = NxDialog(None, face='Box.top', places=4)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = NxDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
