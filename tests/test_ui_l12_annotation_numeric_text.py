"""
tests.test_ui_l12_annotation_numeric_text
=========================================
Dimension, DTT, MDT, CFC, Hole typed point, and Auto Explode
fields fold Unicode minus / full-width / Arabic decimals through
the private ``normalize_numeric_text`` helper.

No screenshots. Dialog and dock paths skip without a usable
PyQt6 widget stack.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kenforma.ui._numeric_text import decimal_comma_hint


_QT_APP = None
_COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
_POINT_PARSE = 'Type a point as two numbers, like 10, 20.'
_REFUSE_DISTANCE = (
    'Explode step distance must be a positive finite length.'
)
_SUPER_TEN = '10²'
_DIMENSION_REFUSE = (
    'Nominal must be positive. A location needs to= '
    'a different face. Basic and plus-minus do not '
    'travel together.'
)
_DTT_REFUSE = (
    'Mark as datum target needs a named face, a '
    'one-based index, and either a blank area '
    '(point) or a positive millimetre diameter.'
)
_MDT_REFUSE = (
    'Mark as movable datum target needs a named face, a '
    'one-based index, and either a blank area '
    '(point) or a positive millimetre diameter.'
)
_CFC_REFUSE = (
    'Mark as composite FCF needs a named face and a '
    'positive lower zone no looser than the upper '
    'segment. Datum letters are A–Z (not I/O/Q).'
)
_ASM_SOURCE = (
    '# Classification: UNCONTROLLED\n'
    'from kenforma.assembly import Assembly\n'
    'from kenforma.units import UnitSystem, mm\n'
    "asm = Assembly(name='explode_case')\n"
)


def _require_qt():
    from ._qt import require_qt

    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _app():
    global _QT_APP
    from PyQt6.QtWidgets import QApplication

    _QT_APP = QApplication.instance() or QApplication([])
    return _QT_APP


def _close(widget) -> None:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    widget.close()
    widget.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


class _Cube:
    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)


def _three_instance_assembly():
    from kenforma.assembly import Assembly, PartInstance
    from kenforma.units import UnitSystem

    units = UnitSystem('mm', 'degree')
    asm = Assembly(name='explode_case', units=units)

    def _attach(name, tx, ty):
        inst = PartInstance(
            name, Path(f'{name}.kenforma'), _Cube(name), units)
        inst.transform[0, 3] = float(tx)
        inst.transform[1, 3] = float(ty)
        inst._initial_transform = inst.transform.copy()
        inst._assembly = asm
        asm._bind_visibility_clock(inst)
        inst._slot_index = len(asm._instances)
        asm._instances.append(inst)
        return inst

    _attach('a', 0.0, 0.0)
    _attach('b', 0.020, 0.0)
    _attach('c', 0.010, 0.020)
    return asm


def _bind_source(panel, held):
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: held.update(text=edit.text) or True)
    return held


@pytest.mark.display
def test_dimension_fullwidth_nominal_and_band():
    _require_qt()
    from kenforma.ui.dimension_dialog import DimensionDialog

    _app()
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom')
    try:
        dialog._nominal.setText('２５．４')
        dialog._plus_minus.setText('０．１')
        got = dialog.placement()
        assert got is not None
        assert got.nominal == 25.4
        assert got.plus_minus == 0.1
        dialog._nominal.setText('25.4')
        dialog._plus_minus.setText('0.1')
        ascii_got = dialog.placement()
        assert ascii_got is not None
        assert ascii_got.nominal == 25.4
        assert ascii_got.plus_minus == 0.1
    finally:
        _close(dialog)


@pytest.mark.display
def test_dtt_mdt_area_and_cfc_zone_unicode():
    _require_qt()
    from kenforma.ui.cfc_dialog import _parsed_zone
    from kenforma.ui.dtt_dialog import _parsed_area as dtt_area
    from kenforma.ui.mdt_dialog import _parsed_area as mdt_area

    _app()
    for parser in (dtt_area, mdt_area, _parsed_zone):
        assert parser('０．５') == 0.5
        assert parser('٠٫٢٥') == 0.25
        assert parser('') is None
    assert dtt_area('x') is False
    assert mdt_area('x') is False
    assert _parsed_zone('x') is None


@pytest.mark.display
def test_hole_typed_point_fullwidth_and_spaced_pair():
    _require_qt()
    from kenforma.ui.hole_dialog import POINT_PARSE, HoleDialog

    _app()
    assert POINT_PARSE == _POINT_PARSE
    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    try:
        dialog.show()
        dialog._point.setText('１０, \u2212２０')
        dialog._add_typed_point()
        assert dialog._points == [(10.0, -20.0)]
        dialog._point.setText('10 20')
        dialog._add_typed_point()
        assert dialog._status.text() == _POINT_PARSE
        assert dialog._status.text() == POINT_PARSE
        assert dialog._points == [(10.0, -20.0)]
        dialog._point.setText('2,5')
        dialog._add_typed_point()
        assert dialog._points == [(10.0, -20.0), (2.0, 5.0)]
        dialog._point.setText('２，５')
        dialog._add_typed_point()
        assert dialog._status.text() == _POINT_PARSE
        assert dialog._status.text() == POINT_PARSE
        assert dialog._points == [(10.0, -20.0), (2.0, 5.0)]
    finally:
        _close(dialog)


@pytest.mark.display
def test_auto_explode_distance_unicode_and_comma_hint():
    _require_qt()
    from kenforma.ui.explode_panel import REFUSE_DISTANCE, ExplodePanel

    _app()
    assert REFUSE_DISTANCE == _REFUSE_DISTANCE
    assert decimal_comma_hint('2,5') == _COMMA_HINT
    panel = ExplodePanel()
    try:
        asm = _three_instance_assembly()
        held = {'text': _ASM_SOURCE}
        _bind_source(panel, held)
        panel.load(asm)

        panel.begin_auto_explode()
        panel._auto_distance.setText('abc')
        with pytest.raises(ValueError) as junk:
            panel.commit_auto_explode()
        assert str(junk.value) == _REFUSE_DISTANCE
        assert panel._caption.text() == _REFUSE_DISTANCE
        assert panel._caption.text() == REFUSE_DISTANCE

        panel.begin_auto_explode()
        panel._auto_distance.setText('2,5')
        with pytest.raises(ValueError) as comma:
            panel.commit_auto_explode()
        assert str(comma.value) == _COMMA_HINT
        assert panel._caption.text() == _COMMA_HINT
        assert panel._caption.text() == (
            'Use a point for decimals: 2.5, not 2,5.')

        panel.begin_auto_explode()
        panel._auto_distance.setText('２．５')
        assert panel.commit_auto_explode() is True
        assert "distance=2.5 * mm" in held['text']
        assert '２' not in held['text']
        assert '\uff0e' not in held['text']
    finally:
        _close(panel)


@pytest.mark.display
def test_dimension_superscript_nominal_is_refused():
    _require_qt()
    from kenforma.ui.dimension_dialog import DimensionDialog

    _app()
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom')
    try:
        dialog._nominal.setText(_SUPER_TEN)
        assert dialog.placement() is None
        dialog.accept()
        assert dialog._note.text() == _DIMENSION_REFUSE
    finally:
        _close(dialog)


@pytest.mark.display
def test_dimension_superscript_band_is_refused():
    _require_qt()
    from kenforma.ui.dimension_dialog import DimensionDialog

    _app()
    dialog = DimensionDialog(
        None, face='Box.top', kind='LINEAR', to='Box.bottom')
    try:
        dialog._nominal.setText('25.4')
        dialog._plus_minus.setText(_SUPER_TEN)
        assert dialog.placement() is None
        dialog.accept()
        assert dialog._note.text() == _DIMENSION_REFUSE
    finally:
        _close(dialog)


@pytest.mark.display
def test_dtt_superscript_area_is_refused():
    _require_qt()
    from kenforma.ui.dtt_dialog import DatumTargetDialog
    from kenforma.ui.dtt_dialog import _parsed_area as dtt_area

    _app()
    assert dtt_area(_SUPER_TEN) is False
    dialog = DatumTargetDialog(None, face='Box.top')
    try:
        dialog._area.setText(_SUPER_TEN)
        assert dialog.placement() is None
        dialog.accept()
        assert dialog._note.text() == _DTT_REFUSE
    finally:
        _close(dialog)


@pytest.mark.display
def test_mdt_superscript_area_is_refused():
    _require_qt()
    from kenforma.ui.mdt_dialog import MovableDatumTargetDialog
    from kenforma.ui.mdt_dialog import _parsed_area as mdt_area

    _app()
    assert mdt_area(_SUPER_TEN) is False
    dialog = MovableDatumTargetDialog(None, face='Box.top')
    try:
        dialog._area.setText(_SUPER_TEN)
        assert dialog.placement() is None
        dialog.accept()
        assert dialog._note.text() == _MDT_REFUSE
    finally:
        _close(dialog)


@pytest.mark.display
def test_cfc_superscript_zone_is_refused():
    _require_qt()
    from kenforma.ui.cfc_dialog import CompositeFcfDialog, _parsed_zone

    _app()
    assert _parsed_zone(_SUPER_TEN) is None
    dialog = CompositeFcfDialog(None, face='Box.top')
    try:
        dialog._zone.setText(_SUPER_TEN)
        assert dialog.placement() is None
        dialog.accept()
        assert dialog._note.text() == _CFC_REFUSE
    finally:
        _close(dialog)


@pytest.mark.display
def test_hole_superscript_point_is_refused():
    _require_qt()
    from kenforma.ui.hole_dialog import POINT_PARSE, HoleDialog

    _app()
    dialog = HoleDialog(None, face='Slab.top', unit='mm')
    try:
        dialog.show()
        dialog._point.setText('10², 3')
        dialog._add_typed_point()
        assert dialog._status.text() == _POINT_PARSE
        assert dialog._status.text() == POINT_PARSE
        assert dialog._points == []
        assert dialog.placement().points == ()
    finally:
        _close(dialog)


@pytest.mark.display
def test_auto_explode_superscript_distance_is_refused():
    _require_qt()
    from kenforma.ui.explode_panel import REFUSE_DISTANCE, ExplodePanel

    _app()
    panel = ExplodePanel()
    try:
        asm = _three_instance_assembly()
        held = {'text': _ASM_SOURCE}
        _bind_source(panel, held)
        panel.load(asm)
        before = held['text']
        panel.begin_auto_explode()
        panel._auto_distance.setText(_SUPER_TEN)
        with pytest.raises(ValueError) as junk:
            panel.commit_auto_explode()
        assert str(junk.value) == _REFUSE_DISTANCE
        assert str(junk.value) == REFUSE_DISTANCE
        assert panel._caption.text() == _REFUSE_DISTANCE
        assert panel._caption.text() == REFUSE_DISTANCE
        assert held['text'] == before
        assert held['text'] == _ASM_SOURCE
    finally:
        _close(panel)
