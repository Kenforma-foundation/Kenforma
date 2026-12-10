"""
tests/test_ui_alias_dialog.py
=============================
The Name-this-face form collects an AliasPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.alias_dialog import AliasDialog  # noqa: E402
from kenforma.ui.alias_place import (  # noqa: E402
    DUPLICATE_ALIAS, duplicate_alias_message, suggest_alias,
)
from kenforma.ui.alias_roles import default_alias  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = AliasDialog(None, face='Box.top', alias='seat')
    assert dialog.windowTitle() == 'Name this face'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.face == 'Box.top'
    assert got.alias == 'seat'
    dialog.close()


def test_it_defaults_to_the_suggested_alias(qapp):
    dialog = AliasDialog(None, face='Box.top')
    assert dialog._alias.text() == default_alias('Box.top')
    assert dialog._alias.text() == 'top'
    dialog.close()


def test_ambiguous_geometry_defaults_to_camel_case(qapp):
    dialog = AliasDialog(None, face='Mystery.fillet')
    assert dialog._alias.text() == suggest_alias('Mystery.fillet')
    assert dialog._chips == []
    dialog.close()


def test_a_role_chip_fills_the_alias(qapp):
    dialog = AliasDialog(
        None, face='Box.top', alias='BoxTop', suggestions=('top',))
    assert dialog._alias.text() == 'BoxTop'
    assert [btn.text() for btn in dialog._chips] == ['top']
    dialog._chips[0].click()
    assert dialog._alias.text() == 'top'
    dialog.close()


def test_a_duplicate_alias_does_not_accept(qapp):
    dialog = AliasDialog(
        None, face='Box.bottom', alias='top',
        taken={'top': 'Box.top'})
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == DUPLICATE_ALIAS.format(
        alias='top', owner='Box.top')
    assert dialog._note.text() == duplicate_alias_message('top', 'Box.top')
    dialog.close()


def test_bad_alias_does_not_accept(qapp):
    dialog = AliasDialog(None, face='Box.top')
    dialog._alias.setText('Box.top')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._alias.setText('seat')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = AliasDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
