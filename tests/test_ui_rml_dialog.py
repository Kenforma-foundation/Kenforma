"""
tests/test_ui_rml_dialog.py
==========================
The Mark-as-rim-leader form collects a
RimLeaderPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.rml_dialog import RimLeaderDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = RimLeaderDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as rim leader'
    assert dialog._face_note.text() == 'Cut1.wall'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Cut1.wall'
    assert got.label == 'rim leader'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = RimLeaderDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as rim leader'
    assert 'DimensionKind.DIAMETRAL' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'rim leader' in dialog._note.text()
    assert 'DIAMETER' in dialog._note.text()
    assert '#799' in dialog._note.text()
    assert '#1379' in dialog._note.text()
    assert '#1372' in dialog._note.text()
    assert '#1364' in dialog._note.text()
    assert '#1353' in dialog._note.text()
    assert '#1348' in dialog._note.text()
    assert '#1339' in dialog._note.text()
    assert '#1331' in dialog._note.text()
    assert '#1325' in dialog._note.text()
    assert '#1319' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = RimLeaderDialog(None, face='Cut1.wall')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = RimLeaderDialog(None, face='Cut1.wall')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
