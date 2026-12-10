"""
tests/test_ui_dimension_dialog.py
=================================
The Declare-dimension form collects a DimensionPlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.dimension_dialog import DimensionDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom')
    assert dialog.windowTitle() == 'Declare dimension'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.kind == 'LINEAR'
    assert got.to == 'Box.bottom'
    assert got.nominal == 10.0
    assert 'Mark as envelope' in dialog._note.text()
    assert 'Mark as free state' in dialog._note.text()
    assert 'Mark as projected' in dialog._note.text()
    assert 'Mark as independency' in dialog._note.text()
    assert 'Mark as tangent plane' in dialog._note.text()
    assert 'Mark as unequally disposed' in dialog._note.text()
    assert 'Mark as translation' in dialog._note.text()
    assert 'Mark as FCF translation' in dialog._note.text()
    assert 'Mark as FCF unequally disposed' in dialog._note.text()
    assert 'Mark as FCF unequally disposed offset' in dialog._note.text()
    assert 'Mark as FCF tangent plane' in dialog._note.text()
    assert 'Mark as FCF derived' in dialog._note.text()
    assert 'Mark as FCF unit-basis' in dialog._note.text()
    assert 'Mark as FCF average' in dialog._note.text()
    assert 'Mark as FCF reference' in dialog._note.text()
    assert 'Mark as FCF basic' in dialog._note.text()
    assert 'Mark as reference' in dialog._note.text()
    assert 'Mark as basic' in dialog._note.text()
    assert 'Mark as derived' in dialog._note.text()
    assert 'Mark as unit-basis' in dialog._note.text()
    assert 'Mark as average' in dialog._note.text()
    assert 'Mark as MMC / LMC' in dialog._note.text()
    assert 'Mark as diametral' in dialog._note.text()
    assert 'Mark as datum MMC / LMC' in dialog._note.text()
    assert 'Mark as arrows outside' in dialog._note.text()
    assert 'Mark as limit' in dialog._note.text()
    assert 'Mark as unequally disposed offset' in dialog._note.text()
    assert 'Mark as plus-minus' in dialog._note.text()
    assert 'Mark as asymmetric plus/minus' in dialog._note.text()
    assert 'Mark as diametral size' in dialog._note.text()
    assert 'Mark as MMC / LMC size' in dialog._note.text()
    assert 'Mark as ST hexagon' in dialog._note.text()
    assert 'Mark as origin circle' in dialog._note.text()
    assert 'Mark as chain form' in dialog._note.text()
    assert 'Mark as baseline form' in dialog._note.text()
    assert 'Mark as ordinate form' in dialog._note.text()
    assert 'Mark as through-line diameter' in dialog._note.text()
    assert 'Mark as hole callout' in dialog._note.text()
    assert 'Mark as angular arc' in dialog._note.text()
    assert 'Mark as radial' in dialog._note.text()
    assert 'Mark as diametral form' in dialog._note.text()
    assert 'Mark as linear form' in dialog._note.text()
    assert 'Mark as offset span' in dialog._note.text()
    assert 'Mark as dimension line' in dialog._note.text()
    assert 'Mark as arrowed span' in dialog._note.text()
    assert 'Mark as rim leader' in dialog._note.text()
    assert 'Mark as circular leader' in dialog._note.text()
    assert 'Mark as linear span' in dialog._note.text()
    assert 'Mark as origin arrowhead' in dialog._note.text()
    assert 'Mark as adjacent-feature line' in dialog._note.text()
    assert 'Mark as shared-origin stack' in dialog._note.text()
    assert 'Mark as opposite-rim span' in dialog._note.text()
    dialog.close()


def test_size_kind_clears_to(qapp):
    dialog = DimensionDialog(
        None, face='Cut1.wall', kind='LINEAR', to='Box.top')
    dialog._kind.setCurrentText('DIAMETRAL')
    got = dialog.placement()
    assert got is not None
    assert got.kind == 'DIAMETRAL'
    assert got.to == ''
    dialog.close()


def test_basic_clears_plus_minus(qapp):
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom', plus_minus=0.1)
    dialog._basic.setChecked(True)
    got = dialog.placement()
    assert got is not None
    assert got.basic
    assert got.plus_minus is None
    dialog.close()


def test_zero_nominal_does_not_accept(qapp):
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom')
    dialog._nominal.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._nominal.setText('10')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()
