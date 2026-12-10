"""
tests/test_ui_rad_dialog.py
==========================
The Mark-as-radial form collects a
RadialPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.rad_dialog import RadialDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = RadialDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as radial'
    assert dialog._face_note.text() == 'Cut1.wall'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Cut1.wall'
    assert got.label == 'radial'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = RadialDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as radial'
    assert 'DimensionKind.RADIAL' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'circular leader' in dialog._note.text()
    assert 'DIAMETRAL' in dialog._note.text()
    assert '#799' in dialog._note.text()
    assert '#1331' in dialog._note.text()
    assert '#1325' in dialog._note.text()
    assert '#1319' in dialog._note.text()
    assert '#1309' in dialog._note.text()
    assert '#1300' in dialog._note.text()
    assert '#1295' in dialog._note.text()
    assert '#1289' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = RadialDialog(None, face='Cut1.wall')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = RadialDialog(None, face='Cut1.wall')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
