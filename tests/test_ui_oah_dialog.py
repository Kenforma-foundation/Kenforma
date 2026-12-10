"""
tests/test_ui_oah_dialog.py
==========================
The Mark-as-origin-arrowhead form collects an
OriginArrowheadPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.oah_dialog import OriginArrowheadDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = OriginArrowheadDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as origin arrowhead'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'origin arrowhead'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = OriginArrowheadDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as origin arrowhead'
    assert 'DimensionKind.ORIGIN' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'origin arrowhead' in dialog._note.text()
    assert 'CHAIN' in dialog._note.text()
    assert '#846' in dialog._note.text()
    assert '#1402' in dialog._note.text()
    assert '#1364' in dialog._note.text()
    assert '#1353' in dialog._note.text()
    assert '#1289' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = OriginArrowheadDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = OriginArrowheadDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
