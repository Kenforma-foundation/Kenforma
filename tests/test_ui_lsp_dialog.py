"""
tests/test_ui_lsp_dialog.py
==========================
The Mark-as-linear-span form collects a
LinearSpanPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.lsp_dialog import LinearSpanDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = LinearSpanDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as linear span'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'linear span'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = LinearSpanDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as linear span'
    assert 'DimensionKind.LINEAR' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'linear span' in dialog._note.text()
    assert 'ANGULAR' in dialog._note.text()
    assert '#776' in dialog._note.text()
    assert '#1392' in dialog._note.text()
    assert '#1384' in dialog._note.text()
    assert '#1379' in dialog._note.text()
    assert '#1372' in dialog._note.text()
    assert '#1364' in dialog._note.text()
    assert '#1353' in dialog._note.text()
    assert '#1331' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = LinearSpanDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = LinearSpanDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
