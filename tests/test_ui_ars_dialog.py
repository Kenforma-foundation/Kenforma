"""
tests/test_ui_ars_dialog.py
==========================
The Mark-as-arrowed-span form collects a
ArrowedSpanPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.ars_dialog import ArrowedSpanDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ArrowedSpanDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as arrowed span'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'arrowed span'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = ArrowedSpanDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as arrowed span'
    assert 'DimensionKind.LINEAR' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'arrowed span' in dialog._note.text()
    assert 'ORDINATE' in dialog._note.text()
    assert '#776' in dialog._note.text()
    assert '#1372' in dialog._note.text()
    assert '#1364' in dialog._note.text()
    assert '#1353' in dialog._note.text()
    assert '#1348' in dialog._note.text()
    assert '#1339' in dialog._note.text()
    assert '#1331' in dialog._note.text()
    assert '#1325' in dialog._note.text()
    assert '#1319' in dialog._note.text()
    assert '#1309' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = ArrowedSpanDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ArrowedSpanDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
