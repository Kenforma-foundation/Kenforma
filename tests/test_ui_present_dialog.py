"""
tests/test_ui_present_dialog.py
===============================
The Place-PMI-here form collects a PresentPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.present_dialog import PresentDialog  # noqa: E402
from kenforma.ui.present_place import DEFAULT_TEXT  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = PresentDialog(None, face='Box.top', x=35.0, y=10.0, z=15.0)
    assert dialog.windowTitle() == 'Place PMI here'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.text_point == (35.0, 10.0, 15.0)
    dialog.close()


def test_it_defaults_to_the_readable_offset(qapp):
    dialog = PresentDialog(None, face='Box.top')
    assert dialog._x.text() == f'{DEFAULT_TEXT[0]:g}'
    assert dialog._y.text() == f'{DEFAULT_TEXT[1]:g}'
    assert dialog._z.text() == f'{DEFAULT_TEXT[2]:g}'
    dialog.close()


def test_bad_coordinate_does_not_accept(qapp):
    dialog = PresentDialog(None, face='Box.top')
    dialog._x.setText('left')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._x.setText('35')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = PresentDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
