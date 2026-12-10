"""
tests/test_ui_tolerance_dialog.py
=================================
The Declare-tolerance form collects a TolerancePlacement. Display tier.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.tolerance_dialog import ToleranceDialog  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_the_form_names_the_face(qapp):
    dialog = ToleranceDialog(None, face='Box.top', characteristic='FLATNESS')
    assert dialog.windowTitle() == 'Declare tolerance'
    assert dialog._face_note.text() == 'Box.top'
    got = dialog.placement()
    assert got is not None
    assert got.characteristic == 'FLATNESS'
    assert got.zone == 0.05
    dialog.close()


def test_form_clears_datums(qapp):
    dialog = ToleranceDialog(
        None, face='Box.top', characteristic='POSITION', datums='A, B')
    dialog._characteristic.setCurrentText('FLATNESS')
    got = dialog.placement()
    assert got is not None
    assert got.datums == ()
    dialog.close()


def test_zero_zone_does_not_accept(qapp):
    dialog = ToleranceDialog(None, face='Box.top')
    dialog._zone.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog._zone.setText('0.05')
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog.close()


def test_cancel_is_rejected(qapp):
    dialog = ToleranceDialog(None, face='Box.top')
    dialog.reject()
    assert dialog.result() == QDialog.DialogCode.Rejected
    dialog.close()


def test_the_note_mentions_composite_fcf(qapp):
    dialog = ToleranceDialog(None, face='Box.top')
    assert 'Mark as composite FCF' in dialog._note.text()
    assert 'Mark as FCF translation' in dialog._note.text()
    assert 'Mark as FCF unequally disposed' in dialog._note.text()
    assert 'Mark as FCF unequally disposed offset' in dialog._note.text()
    assert 'Mark as FCF tangent plane' in dialog._note.text()
    assert 'Mark as FCF derived' in dialog._note.text()
    assert 'Mark as FCF unit-basis' in dialog._note.text()
    assert 'Mark as FCF average' in dialog._note.text()
    assert 'Mark as FCF reference' in dialog._note.text()
    assert 'Mark as FCF basic' in dialog._note.text()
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
