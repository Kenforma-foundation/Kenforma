"""
tests/test_ui_sos_dialog.py
==========================
The Mark-as-shared-origin-stack form collects a
SharedOriginStackPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.sos_dialog import SharedOriginStackDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = SharedOriginStackDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as shared-origin stack'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'shared-origin stack'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = SharedOriginStackDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as shared-origin stack'
    assert 'DimensionKind.BASELINE' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'shared-origin stack' in dialog._note.text()
    assert 'ORDINATE' in dialog._note.text()
    assert '#830' in dialog._note.text()
    assert '#1414' in dialog._note.text()
    assert '#1379' in dialog._note.text()
    assert '#1300' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = SharedOriginStackDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = SharedOriginStackDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
