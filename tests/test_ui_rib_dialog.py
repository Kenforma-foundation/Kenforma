"""
tests/test_ui_rib_dialog.py
===========================
Place / Edit-rib form: SolidWorks Both sides = total T, Flip side
on One side, Parallel / Normal tooltips, and a sketch pick prompt.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.feature_edit import RibEdit  # noqa: E402
from kenforma.ui.rib_dialog import (  # noqa: E402
    RibDialog, ask_rib_edit, thickness_note,
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_both_sides_stores_midplane(qapp):
    dialog = RibDialog(None, unit='mm', thickness=4.0, sketch_name='rib_profile')
    assert dialog.thickness_side() == 'midplane'
    assert dialog._side.currentText() == 'Both sides'
    assert 'Total thickness' in dialog._note.text()
    assert 'Mid-plane' not in [
        dialog._side.itemText(i) for i in range(dialog._side.count())
    ]


def test_legacy_both_is_offered_only_when_stored(qapp):
    fresh = RibDialog(None, unit='mm', thickness=4.0)
    labels = [fresh._side.itemText(i) for i in range(fresh._side.count())]
    assert 'Each side (2T)' not in labels
    legacy = RibDialog(
        None, unit='mm', thickness=4.0, thickness_side='both')
    assert legacy.thickness_side() == 'both'
    assert 'Each side (2T)' in [
        legacy._side.itemText(i) for i in range(legacy._side.count())
    ]
    assert '2T' in legacy._note.text() or 'each side' in legacy._note.text()


def test_flip_is_only_for_one_side(qapp):
    dialog = RibDialog(
        None, unit='mm', thickness=4.0, thickness_side='one', flip=True)
    assert not dialog._flip.isHidden()
    assert dialog.flip() is True
    dialog._side.setCurrentIndex(dialog._side.findData('midplane'))
    assert dialog.flip() is False
    assert dialog._flip.isHidden() or not dialog._flip.isEnabled()


def test_direction_tooltips_name_gusset_and_web(qapp):
    dialog = RibDialog(None, unit='mm', thickness=4.0)
    parallel = dialog._direction.itemData(0, Qt.ItemDataRole.ToolTipRole)
    normal = dialog._direction.itemData(1, Qt.ItemDataRole.ToolTipRole)
    assert 'gusset' in str(parallel).lower()
    assert 'web' in str(normal).lower()


def test_the_sketch_row_is_a_pick_prompt(qapp):
    dialog = RibDialog(None, unit='mm', thickness=4.0)
    assert 'open sketch' in dialog._sketch.text().lower()
    named = RibDialog(
        None, unit='mm', thickness=4.0, sketch_name='rib_profile')
    assert named._sketch.text() == 'rib_profile'


def test_thickness_note_names_the_total(qapp):
    assert 'Total thickness 4' in thickness_note('midplane', 'mm', 4.0)
    assert 'on one side' in thickness_note('one', 'mm', 4.0)
    assert 'each side' in thickness_note('both', 'mm', 4.0)


def test_ask_rib_edit_keeps_flip(qapp, monkeypatch):
    dialog_holder = {}

    def fake_exec(self):
        dialog_holder['dialog'] = self
        return RibDialog.DialogCode.Accepted

    monkeypatch.setattr(RibDialog, 'exec', fake_exec)
    got = ask_rib_edit(
        None,
        RibEdit(name='Gusset', thickness=4.0, thickness_side='one',
                direction='parallel', flip=True, sketch='rib_profile'),
        unit='mm',
    )
    assert isinstance(got, RibEdit)
    assert got.flip is True
    assert got.thickness_side == 'one'
    assert dialog_holder['dialog']._flip.isChecked()
    assert got.thickness_unchanged is True


def test_prefill_uses_repr_not_g(qapp):
    dialog = RibDialog(None, unit='mm', thickness=1.23456789)
    assert dialog._thickness.text() == '1.23456789'
    assert f'{1.23456789:g}' == '1.23457'
    assert dialog.thickness_unchanged() is True
    dialog._thickness.setText('1.5')
    assert dialog.thickness_unchanged() is False
