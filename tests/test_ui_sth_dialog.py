"""
tests/test_ui_sth_dialog.py
==========================
The Mark-as-ST-hexagon form collects a
StatisticalHexagonPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.sth_dialog import StatisticalHexagonDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = StatisticalHexagonDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as ST hexagon'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == 'ST hexagon'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = StatisticalHexagonDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as ST hexagon'
    assert 'statistical=True' in dialog._note.text()
    assert 'DeclaredDimension' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'hexagon' in dialog._note.text()
    assert '0.8 mm' in dialog._note.text()
    assert '0.4 mm' in dialog._note.text()
    assert 'CF hexagon' in dialog._note.text()
    assert 'ST' in dialog._note.text()
    assert '#887' in dialog._note.text()
    assert '#1013' in dialog._note.text()
    assert '#1274' in dialog._note.text()
    assert '#1252' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = StatisticalHexagonDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = StatisticalHexagonDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
