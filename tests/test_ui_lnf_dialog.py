"""
tests/test_ui_lnf_dialog.py
==========================
The Mark-as-linear-form form collects a
LinearFormPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.lnf_dialog import LinearFormDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = LinearFormDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as linear form'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'linear form'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = LinearFormDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as linear form'
    assert 'DimensionKind.LINEAR' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'offset span' in dialog._note.text()
    assert 'ORIGIN' in dialog._note.text()
    assert '#776' in dialog._note.text()
    assert '#1348' in dialog._note.text()
    assert '#1339' in dialog._note.text()
    assert '#1331' in dialog._note.text()
    assert '#1325' in dialog._note.text()
    assert '#1319' in dialog._note.text()
    assert '#1309' in dialog._note.text()
    assert '#1300' in dialog._note.text()
    assert '#1295' in dialog._note.text()
    assert '#1289' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = LinearFormDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = LinearFormDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
