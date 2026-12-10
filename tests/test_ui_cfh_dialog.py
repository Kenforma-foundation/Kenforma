"""
tests/test_ui_cfh_dialog.py
===========================
The Mark-as-CF-hexagon form collects a ContinuousFeatureHexagonPlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.cfh_dialog import ContinuousFeatureHexagonDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ContinuousFeatureHexagonDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as CF hexagon'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.label == '⬡'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = ContinuousFeatureHexagonDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as CF hexagon'
    assert 'continuous_feature=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    assert 'hexagon' in dialog._note.text()
    assert '0.8 mm' in dialog._note.text()
    assert '0.4 mm' in dialog._note.text()
    assert 'ST hexagon' in dialog._note.text()
    assert 'CF' in dialog._note.text()
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = ContinuousFeatureHexagonDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ContinuousFeatureHexagonDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
