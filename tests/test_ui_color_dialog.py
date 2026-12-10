"""
tests/test_ui_color_dialog.py
=============================
The Paint-this-face form collects a ColorPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.color_dialog import ColorDialog  # noqa: E402
from kenforma.ui.color_place import DEFAULT_HEX  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ColorDialog(None, face='Box.top', hex='#cc3333')
    assert dialog.windowTitle() == 'Paint this face'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.hex == '#cc3333'
    dialog.close()


def test_it_defaults_to_the_mid_blue(qapp):
    dialog = ColorDialog(None, face='Box.top')
    assert dialog._hex.text() == DEFAULT_HEX
    dialog.close()


def test_bad_hex_does_not_accept(qapp):
    dialog = ColorDialog(None, face='Box.top')
    dialog._hex.setText('red')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._hex.setText('#00ff00')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ColorDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
