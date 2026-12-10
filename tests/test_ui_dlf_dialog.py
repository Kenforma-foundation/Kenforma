"""
tests/test_ui_dlf_dialog.py
==========================
The Mark-as-diametral-form form collects a
DiametralFormPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.dlf_dialog import DiametralFormDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = DiametralFormDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as diametral form'
    assert dialog._face_note.text() == 'Cut1.wall'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Cut1.wall'
    assert got.label == 'diametral form'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = DiametralFormDialog(None, face='Cut1.wall')
    assert dialog.windowTitle() == 'Mark as diametral form'
    assert 'DimensionKind.DIAMETRAL' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'circular leader' in dialog._note.text()
    assert 'RADIAL' in dialog._note.text()
    assert '#799' in dialog._note.text()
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
    dialog = DiametralFormDialog(None, face='Cut1.wall')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = DiametralFormDialog(None, face='Cut1.wall')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
