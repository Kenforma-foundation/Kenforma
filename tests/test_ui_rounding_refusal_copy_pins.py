"""
tests/test_ui_rounding_refusal_copy_pins.py
==========================================
Decision 5 literal pins for Fillet / Chamfer variant refusal and
edit-note sentences. Expected copy is written here — never imported
from rounding_place.py.

Emitter and placement tests are pure Python (no QApplication).
Dialog pins construct real FilletDialog / ChamferDialog widgets.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.picking import Refusal
from kenforma.ui.rounding_emit import apply_placement
from kenforma.ui.rounding_place import RoundingPlacement, advanced_edit_note
from kenforma.ui.sketch_emit import SourceEdit


BOX = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='box', units=UnitSystem('mm', 'degree'))
'''

# UnitSystem('mm') with no mm / kenforma.units binding. _spelling_for
# calls _checked_spelling and has nothing to keep, so _bound_length_unit
# refuses UNITS_UNBOUND (rounding_emit.py:689). That is the same pair
# _finish_spelling returns at :650-653 when a spelling is empty.
UNITS_UNBOUND_SOURCE = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem

part = Part(name='box', units=UnitSystem('mm', 'degree'))
'''

AMBIGUOUS_UNITS_SOURCE = (
    'from kenforma.units import mm, inch\n'
    'from kenforma.part import Part\n'
    "part = Part(name='box')\n"
    'THICK = 10.0 * mm\n'
    'WIDE = 1.0 * inch\n'
    "part.extrude(profile, depth=THICK, name='Box')\n"
)

FACES_PLACEMENT = dict(
    kind='fillet', edge='Box.top', magnitude=3.0, variant='faces',
    set1=('Box.top',), set2=('Box.side_0',),
)


def _assert_refusal(got, source, original, message: str, fix: str) -> None:
    assert source == original
    assert isinstance(got, Refusal)
    assert not isinstance(got, SourceEdit)
    assert got.message == message
    assert got.fix == fix


def test_full_round_empty_center_raises_the_literal():
    # rounding_place.py:397 — empty Center (and empty edge) after the
    # extra-token check, before duplicate-role.
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='fillet', variant='full_round',
            side1='Rib.top', center='', side2='Rib.side_2', edge='')
    assert str(caught.value) == (
        'Full Round needs Side 1, Center, and Side 2 as three different '
        'named faces.')


def test_face_fillet_empty_set2_raises_the_literal():
    # rounding_place.py:410 — empty set2 before the magnitude checks
    # at :416 / :418.
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='fillet', variant='faces', edge='Box.top',
            magnitude=3.0, set1=('Box.top',), set2=())
    assert str(caught.value) == (
        'Face Fillet needs two named-face sets and a positive radius.')


def test_vertex_chamfer_missing_selector_raises_the_literal():
    # rounding_place.py:441 — no vertex and no XYZ, after the
    # vertex_xyz parse at :433 / :436.
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='chamfer', variant='vertex', edge='',
            vertex='', vertex_xyz=None)
    assert str(caught.value) == (
        'Vertex Chamfer needs a named vertex (<face>.vertex_N) or XYZ '
        'coordinates.')


def test_vertex_chamfer_zero_distance2_raises_the_literal():
    # rounding_place.py:455 — named vertex is valid; d1 is positive;
    # distance2 = 0 fails the positive-finite check.
    with pytest.raises(ValueError) as caught:
        RoundingPlacement(
            kind='chamfer', variant='vertex', edge='Box.top.vertex_0',
            vertex='Box.top.vertex_0',
            magnitude=1.0, distance2=0, distance3=1.0)
    assert str(caught.value) == (
        'Vertex Chamfer needs three positive distances.')


def test_nan_magnitude_refuses_with_the_literal_pair():
    original = BOX
    bypass = SimpleNamespace(
        kind='fillet', edge='Box.top', magnitude=float('nan'),
        variant='faces', set1=('Box.top',), set2=('Box.side_0',),
        side1='', center='', side2='', vertex='', vertex_xyz=None,
        distance2=None, distance3=None, name='',
    )
    got = apply_placement(BOX, bypass)
    _assert_refusal(
        got, BOX, original,
        'That magnitude is not a finite positive value the file can '
        'round-trip.',
        'Enter a finite value greater than zero.',
    )


def test_unbound_length_unit_refuses_with_the_literal_pair():
    original = UNITS_UNBOUND_SOURCE
    got = apply_placement(
        UNITS_UNBOUND_SOURCE, RoundingPlacement(**FACES_PLACEMENT))
    _assert_refusal(
        got, UNITS_UNBOUND_SOURCE, original,
        'This file does not bind a length unit the call can use.',
        'Import mm, inch, or meter the same way the rest of the file does, '
        'then place again.',
    )


def test_ambiguous_length_units_refuse_with_the_literal_pair():
    original = AMBIGUOUS_UNITS_SOURCE
    got = apply_placement(
        AMBIGUOUS_UNITS_SOURCE, RoundingPlacement(**FACES_PLACEMENT))
    _assert_refusal(
        got, AMBIGUOUS_UNITS_SOURCE, original,
        "This file's length unit is ambiguous, so nothing was written.",
        'Use one length unit the same way the rest of the file does, then '
        'place again.',
    )


def test_advanced_edit_note_face_fillet_pins_the_literal():
    expected = (
        'This feature is a Face Fillet (part.fillet_faces). '
        'This slice cannot rewrite it as an ordinary edge fillet. '
        'Close the dialog and edit the call in the file.')
    assert advanced_edit_note('fillet_faces') == expected
    assert advanced_edit_note('faces') == expected


def test_advanced_edit_note_full_round_pins_the_literal():
    assert advanced_edit_note('fillet_full_round') == (
        'This feature is a Full Round (part.fillet_full_round). '
        'This slice cannot rewrite it as an ordinary edge fillet. '
        'Close the dialog and edit the call in the file.')


def test_advanced_edit_note_unknown_is_blank():
    assert advanced_edit_note('unknown') == ''


def _dialog_app():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.theme import current_theme

    app = QApplication.instance() or QApplication([])
    return (
        app,
        app.styleSheet(),
        QPalette(app.palette()),
        current_theme(),
    )


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import current_theme

    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _close_dialog(dialog) -> None:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.pick_session import active, close_for_run

    close_for_run()
    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    assert active() is None


def test_fillet_dialog_full_round_missing_role_pins_the_literal():
    app, sheet, palette, theme = _dialog_app()
    from kenforma.ui.fillet_dialog import FilletDialog
    dialog = FilletDialog(
        None, unit='mm', selector=('Rib.top',), title='Fillet face',
        for_place=True)
    try:
        dialog._type.setCurrentText('Full Round')
        dialog._side1.setText('Rib.top')
        dialog._center.setText('')
        dialog._side2.setText('Rib.side_2')
        dialog.accept()
        assert dialog._note.text() == (
            'Full Round needs Side 1, Center, and Side 2 as three different '
            'named faces.')
        _assert_app_unchanged(app, sheet, palette, theme)
    finally:
        _close_dialog(dialog)


def test_chamfer_dialog_vertex_missing_selector_pins_the_literal():
    app, sheet, palette, theme = _dialog_app()
    from kenforma.ui.chamfer_dialog import ChamferDialog
    dialog = ChamferDialog(
        None, unit='mm', selector=('Box.top',), title='Chamfer face',
        for_place=True)
    try:
        dialog._type.setCurrentText('Vertex Chamfer')
        dialog._vertex.setText('')
        dialog._d1.setText('3')
        dialog._d2.setText('4')
        dialog._d3.setText('5')
        dialog.accept()
        assert dialog._note.text() == (
            'Vertex Chamfer needs a named vertex (<face>.vertex_N) or XYZ '
            'coordinates.')
        _assert_app_unchanged(app, sheet, palette, theme)
    finally:
        _close_dialog(dialog)
