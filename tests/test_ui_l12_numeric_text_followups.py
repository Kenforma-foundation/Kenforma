"""
tests.test_ui_l12_numeric_text_followups
========================================
#3906 follow-ups: strip decimal-comma echo; refuse underscore digits.

H-1: an authored ``1_000`` cell is kept when another row is edited.
M-1: refusals echo typed text, never mapped U+FF3F (Loft ``my_mm``).
M-3: source-prefilled text is covered, not only typed input.
"""

from __future__ import annotations

import os

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    decimal_comma_message,
    normalize_numeric_text,
)
from kenforma.ui.hole_place import parse_finite_number as parse_hole
from kenforma.ui.picking import Refusal
from kenforma.ui.product_cosmetic_thread import (
    decimal_comma_message as cosmetic_decimal_comma_message,
)
from kenforma.ui.product_driven_patterns import _parse_spacing_value
from kenforma.ui.product_extrude_conditions import parse_finite
from kenforma.ui.product_properties import (
    BAD_VALUE,
    NAN_VALUE,
    apply_part_properties_source,
    parse_finite_number as parse_prop,
    validate_property_rows,
)


_UNDERSCORE_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 1_000 * mm)
part.set_prop('Tilt', 45.0 * degree)
"""

_WIDTH_ROW = {
    'name': 'Width', 'kind': 'length', 'value': '1_000', 'unit': 'mm',
    'origin_name': 'Width',
}
_TILT_ROW = {
    'name': 'Tilt', 'kind': 'angle', 'value': '45.0', 'unit': 'degree',
    'origin_name': 'Tilt',
}


def test_decimal_comma_hint_strips_echo():
    assert decimal_comma_hint(' 2,5 ') == (
        'Use a point for decimals: 2.5, not 2,5.'
    )
    assert decimal_comma_hint('\u00a02,5\u2009') == (
        'Use a point for decimals: 2.5, not 2,5.'
    )
    assert decimal_comma_hint('２,５') == (
        'Use a point for decimals: 2.5, not ２,５.'
    )


def test_normalize_numeric_text_refuses_underscore_digits():
    assert normalize_numeric_text('1_0') == '1\uff3f0'
    assert normalize_numeric_text('1_000.5') == '1\uff3f000.5'
    assert normalize_numeric_text('１_０') == '1\uff3f0'
    assert normalize_numeric_text('12.5') == '12.5'
    assert normalize_numeric_text('1\uff3f0') == '1\uff3f0'
    assert normalize_numeric_text('my_mm') == 'my_mm'
    assert normalize_numeric_text('5 * my_mm') == '5 * my_mm'


def test_decimal_comma_message_fallback_does_not_echo_mapped_underscore():
    assert '\uff3f' not in decimal_comma_message('1_0')
    assert '\uff3f' not in cosmetic_decimal_comma_message('1_0')
    assert cosmetic_decimal_comma_message('1_0') == (
        'Use a point for decimals: 1_0, not 1_0.'
    )


def test_callers_refuse_underscore_digits():
    assert parse_hole('1_0') is None
    got = parse_prop('1_0')
    assert isinstance(got, Refusal)
    assert got.message == BAD_VALUE.format(raw='1_0')
    assert parse_finite(normalize_numeric_text('1_0')) is None
    assert _parse_spacing_value('1_0') is None
    assert parse_hole('10') == 10.0
    assert parse_prop('10') == 10.0
    assert parse_finite('10') == 10.0
    assert _parse_spacing_value('10') == 10.0


def test_underscore_and_compat_refusal_pins():
    for raw in ('1_0', '1__0', '_1', '1_', '1\uff3f0'):
        assert parse_hole(raw) is None
        got = parse_prop(raw)
        assert isinstance(got, Refusal)
        assert got.message == BAD_VALUE.format(raw=raw)
        if raw != '1\uff3f0':
            assert '\uff3f' not in got.message
        assert parse_finite(normalize_numeric_text(raw)) is None
        assert _parse_spacing_value(raw) is None
    super_ten = '10\u00b2'
    hole = parse_hole(super_ten)
    assert hole is None
    prop = parse_prop(super_ten)
    assert isinstance(prop, Refusal)
    assert prop.message == BAD_VALUE.format(raw=super_ten)


def test_legit_and_nonfinite_pins():
    assert parse_hole('1e3') == 1000.0
    assert parse_prop('1e3') == 1000.0
    assert parse_finite('1e3') == 1000.0
    assert _parse_spacing_value('1e3') == 1000.0
    assert parse_hole('-2.5') == -2.5
    assert parse_prop('-2.5') == -2.5
    assert parse_finite('-2.5') == -2.5
    assert parse_hole('+3') == 3.0
    assert parse_prop('+3') == 3.0
    assert parse_finite('+3') == 3.0
    assert _parse_spacing_value('+3') == 3.0
    assert parse_hole('５') == 5.0
    assert parse_prop('５') == 5.0
    assert parse_finite(normalize_numeric_text('５')) == 5.0
    assert parse_hole('٢٫٥') == 2.5
    assert parse_prop('٢٫٥') == 2.5
    for raw in ('inf', 'nan', '1e999'):
        assert parse_hole(raw) is None
        got = parse_prop(raw)
        assert isinstance(got, Refusal)
        assert got.message == NAN_VALUE.format(raw=raw)
        assert parse_finite(raw) is None


def test_authored_underscore_literal_kept_when_other_row_edits():
    rows = [
        dict(_WIDTH_ROW),
        {**_TILT_ROW, 'value': '30'},
    ]
    cleaned = validate_property_rows(
        rows, original_names=('Width', 'Tilt'), source=_UNDERSCORE_SRC)
    assert not isinstance(cleaned, Refusal), cleaned
    assert cleaned[0]['unchanged'] is True
    assert cleaned[0]['value_text'] == '1_000'
    edit = apply_part_properties_source(
        _UNDERSCORE_SRC, rows, original_names=('Width', 'Tilt'),
        base=_UNDERSCORE_SRC)
    assert not isinstance(edit, Refusal), edit
    width_before = [
        line for line in _UNDERSCORE_SRC.splitlines()
        if "set_prop('Width'" in line
    ]
    width_after = [
        line for line in edit.text.splitlines()
        if "set_prop('Width'" in line
    ]
    assert width_after == width_before
    tilt_before = [
        line for line in _UNDERSCORE_SRC.splitlines()
        if "set_prop('Tilt'" in line
    ]
    tilt_after = [
        line for line in edit.text.splitlines()
        if "set_prop('Tilt'" in line
    ]
    assert tilt_after != tilt_before
    assert "set_prop('Tilt', 30.0 * degree)" in edit.text
    other_before = [
        line for line in _UNDERSCORE_SRC.splitlines()
        if "set_prop('Tilt'" not in line
    ]
    other_after = [
        line for line in edit.text.splitlines()
        if "set_prop('Tilt'" not in line
    ]
    assert other_after == other_before


def test_typed_underscore_in_properties_still_refuses():
    rows = [
        {**_WIDTH_ROW, 'value': '1_0'},
        dict(_TILT_ROW),
    ]
    cleaned = validate_property_rows(
        rows, original_names=('Width', 'Tilt'), source=_UNDERSCORE_SRC)
    assert isinstance(cleaned, Refusal)
    assert cleaned.message == BAD_VALUE.format(raw='1_0')


@pytest.mark.display
def test_loft_unit_refusal_echoes_my_mm():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from kenforma.ui.product_loft_options import BAD_UNIT
    from kenforma.ui.product_loft_options_dialog import _parse_cell_length

    got = _parse_cell_length('5 * my_mm', 'mm')
    assert isinstance(got, Refusal)
    assert got.message == BAD_UNIT.format(unit='my_mm')
    assert '\uff3f' not in got.message


_QT_APP = None


def _app():
    global _QT_APP
    from PyQt6.QtWidgets import QApplication

    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    _QT_APP = QApplication.instance() or QApplication([])
    return _QT_APP


@pytest.mark.display
def test_properties_dialog_keeps_authored_underscore_when_editing_tilt():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.product_properties_dialog import ProductPropertiesDialog

    result = KenformaRunner().run_source(_UNDERSCORE_SRC)
    assert result.success and result.part is not None, list(result.errors or [])
    held = {'text': _UNDERSCORE_SRC}

    def apply_edit(edit):
        held['text'] = edit.text
        return True

    _app()
    dlg = ProductPropertiesDialog(
        None,
        target=result.part,
        source=_UNDERSCORE_SRC,
        apply_edit=apply_edit,
        source_get=lambda: held['text'],
        target_get=lambda: result.part,
    )
    try:
        names = [dlg.cell_text(r, 0) for r in range(dlg.row_count())]
        assert names == ['Width', 'Tilt']
        assert dlg.cell_text(0, 2) == '1_000'
        dlg.set_cell(1, 2, '30')
        assert dlg.commit() is True, dlg.last_error
        after = held['text']
        width_before = [
            line for line in _UNDERSCORE_SRC.splitlines()
            if "set_prop('Width'" in line
        ]
        width_after = [
            line for line in after.splitlines()
            if "set_prop('Width'" in line
        ]
        assert width_after == width_before
        other_before = [
            line for line in _UNDERSCORE_SRC.splitlines()
            if "set_prop('Tilt'" not in line
        ]
        other_after = [
            line for line in after.splitlines()
            if "set_prop('Tilt'" not in line
        ]
        assert other_after == other_before
        assert "set_prop('Tilt', 30.0 * degree)" in after
    finally:
        dlg.close()
        dlg.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
