"""
tests/test_ui_tld_dialog.py
==========================
The Mark-as-through-line-diameter form collects a
ThroughLineDiameterPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.tld_dialog import ThroughLineDiameterDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ThroughLineDiameterDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as through-line diameter'
    assert dialog._face_note.text() == 'Cut1.wall'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Cut1.wall'
    assert got.label == 'through-line diameter'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = ThroughLineDiameterDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as through-line diameter'
    assert 'DimensionKind.DIAMETER' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'through-line' in dialog._note.text()
    assert 'DIAMETRAL' in dialog._note.text()
    assert '#815' in dialog._note.text()
    assert '#1309' in dialog._note.text()
    assert '#1300' in dialog._note.text()
    assert '#1295' in dialog._note.text()
    assert '#1289' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = ThroughLineDiameterDialog(None, face='Cut1.wall')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ThroughLineDiameterDialog(None, face='Cut1.wall')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
