"""
tests/test_ui_sl_dialog.py
==========================
The Mark-as-MAX/MIN form collects a SingleLimitPlacement.
Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.sl_dialog import SingleLimitDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = SingleLimitDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as MAX / MIN'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.kind == 'maximum'
    dialog.close()


def test_the_note_pins_the_real_label(qapp):
    """Offscreen Qt may drop spaces in grabs — pin the real wording."""
    dialog = SingleLimitDialog(None, face='Box.top')
    assert dialog.windowTitle() == 'Mark as MAX / MIN'
    assert dialog._max.text() == 'MAX'
    assert dialog._min.text() == 'MIN'
    assert 'maximum=True' in dialog._note.text()
    assert 'minimum=True' in dialog._note.text()
    assert 'Y14.5' in dialog._note.text()
    dialog.close()


def test_min_is_the_other_suffix(qapp):
    dialog = SingleLimitDialog(None, face='Box.top', kind='minimum')
    assert dialog._min.isChecked()
    got = dialog.placement()
    assert got is not None
    assert got.kind == 'minimum'
    assert got.label == 'MIN'
    dialog.close()


def test_accept_is_accepted(qapp):
    dialog = SingleLimitDialog(None, face='Box.top')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = SingleLimitDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
