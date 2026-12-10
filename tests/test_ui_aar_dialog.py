"""
tests/test_ui_aar_dialog.py
==========================
The Mark-as-angular-arc form collects a
AngularArcPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.aar_dialog import AngularArcDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = AngularArcDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as angular arc'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'angular arc'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = AngularArcDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as angular arc'
    assert 'DimensionKind.ANGULAR' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'angular' in dialog._note.text()
    assert 'LINEAR' in dialog._note.text()
    assert '#806' in dialog._note.text()
    assert '#1325' in dialog._note.text()
    assert '#1319' in dialog._note.text()
    assert '#1309' in dialog._note.text()
    assert '#1300' in dialog._note.text()
    assert '#1295' in dialog._note.text()
    assert '#1289' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = AngularArcDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = AngularArcDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
