"""
tests.test_ui_numeric_text
==========================
Private ``kenforma.ui._numeric_text`` pins and tier-1 parser wiring.

No screenshots. Helper and Qt-free parsers run in the plain tier.
Dialog collect paths skip without a usable PyQt6 widget stack.
"""

from __future__ import annotations

import ast
import math
import os
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    decimal_comma_pointed,
    normalize_numeric_text,
)
from kenforma.ui.hole_place import (
    parse_finite_error,
    parse_finite_number as parse_hole,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.product_cosmetic_thread import (
    decimal_comma_message,
    depth_too_long_message,
    parse_depth_text,
    validate_cosmetic_thread_input,
)
from kenforma.ui.product_driven_patterns import (
    DrivenPatternRetarget,
    estimate_station_count,
    rewrite_driven_pattern,
)
from kenforma.ui.product_properties import (
    apply_part_properties_source,
    parse_finite_number as parse_prop,
    validate_property_rows,
)


_FULLWIDTH = '１２'
_ARABIC = '٣٫٥'
_EXTENDED = '\u06f1\u06f2.\u06f5'
_FULLWIDTH_POINT = '12\uff0e5'
_FULLWIDTH_MINUS = '\uff0d5'
_MINUS = '\u22125'
_NBSP = '12\u00a0'
_THIN = '\u200912.5'
_COMMA = '2,5'
_SUPER = '5\u00b2'
_THOUSANDS_AR = '1\u066c5'
_COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
_BAD_SUPER = (
    "Value '5\u00b2' is not a finite number. Type a number such as 20 or 20.0."
)
_BAD_THOUSANDS = (
    "Value '1\u066c5' is not a finite number. "
    'Type a number such as 20 or 20.0.'
)
_COSMETIC_BAD = (
    'Depth must be a positive number in mm, or empty for Through.'
)
_FILL_SPACING_MSG = (
    'Part.pattern_fill(spacing=...) must be a positive length.'
)
_FILL_SPACING_FIX = 'Give it a spacing in mm.'

_PROP_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
"""

_FILL_SRC = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='driven',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
size = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='Pad_sk')
def profile(sk):
    sk.polyline([
        (zero, zero), (size, zero), (size, size), (zero, size),
    ], name='Pad_outline')
    return sk

Pad = part.extrude(profile, depth=size, name='Pad')

@part.sketch(part.XY_plane, name='region')
def region(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (40.0 * mm, 0.0 * mm),
        (40.0 * mm, 40.0 * mm),
        (0.0 * mm, 40.0 * mm),
    ], name='box')
    return sk

part.pattern_fill(Pad, region, spacing=20.0 * mm, name='Fill')
"""

_BOSS_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 3.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * mm, 0.0 * mm)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Boss1')
"""

_LOFT_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='duct',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='s0')
def s0(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

top = part.offset_plane(part.XY_plane, offset=20 * mm)

@part.sketch(top, name='s1')
def s1(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

part.loft(s0, s1, connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))], name='Duct')
"""

_EXTRUDE_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='plate_profile')
def plate_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk
"""


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _assert_ascii(text: str) -> None:
    assert isinstance(text, str)
    assert text.isascii(), repr(text)


def _numeric_constants(source: str):
    tree = ast.parse(source)
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
    ]


def _fill_spec(spacing):
    return DrivenPatternRetarget(
        kind='pattern_fill', name='Fill', seed='Pad',
        sketch='region', spacing=spacing, unit='mm')


_QT_APP = None


def _require_qt():
    from ._qt import require_qt

    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _app():
    global _QT_APP
    from PyQt6.QtWidgets import QApplication

    _QT_APP = QApplication.instance() or QApplication([])
    return _QT_APP


def _close(dialog) -> None:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


_SIGNED_OK = (
    (_FULLWIDTH, 12.0),
    (_ARABIC, 3.5),
    (_EXTENDED, 12.5),
    (_FULLWIDTH_POINT, 12.5),
    (_FULLWIDTH_MINUS, -5.0),
    (_MINUS, -5.0),
    (_NBSP, 12.0),
    (_THIN, 12.5),
)
_POSITIVE_OK = tuple(row for row in _SIGNED_OK if row[1] > 0.0)


# ── Helper ───────────────────────────────────────────────────────────────────


def test_normalize_numeric_text_pins():
    assert normalize_numeric_text('１２.５') == '12.5'
    assert normalize_numeric_text('٣٫٥') == '3.5'
    assert normalize_numeric_text(_EXTENDED) == '12.5'
    assert normalize_numeric_text(_FULLWIDTH_POINT) == '12.5'
    assert normalize_numeric_text(_FULLWIDTH_MINUS) == '-5'
    assert normalize_numeric_text('\ufe635') == '-5'
    assert normalize_numeric_text(_MINUS) == '-5'
    assert normalize_numeric_text(_NBSP) == '12'
    assert normalize_numeric_text(_THIN) == '12.5'
    assert normalize_numeric_text('12.5\u202f') == '12.5'
    assert normalize_numeric_text('１，５') == '1，5'
    assert normalize_numeric_text('  ７ ') == '7'
    assert normalize_numeric_text(None) == ''
    assert normalize_numeric_text('12 mm') == '12 mm'
    assert normalize_numeric_text(_THOUSANDS_AR) == _THOUSANDS_AR
    assert normalize_numeric_text(_SUPER) == _SUPER
    assert normalize_numeric_text('2\u2075') == '2\u2075'
    assert normalize_numeric_text('\u2460') == '\u2460'
    assert normalize_numeric_text('1e\u207b\u00b3') == '1e\u207b\u00b3'
    assert normalize_numeric_text('25 mm\u00b2') == '25 mm\u00b2'
    assert normalize_numeric_text('\u00bd') == '\u00bd'
    assert normalize_numeric_text('\u2488') == '\u2488'
    assert normalize_numeric_text('\u2164') == '\u2164'
    assert normalize_numeric_text('\u207a') == '\u207a'


def test_nfkc_fold_must_not_accept_superscripts():
    assert normalize_numeric_text(_SUPER) == _SUPER
    assert normalize_numeric_text(_SUPER) != '52'
    got = parse_prop(_SUPER)
    assert isinstance(got, Refusal)
    assert got.message == _BAD_SUPER
    assert parse_hole(_SUPER) is None


def test_decimal_comma_pointed_pins():
    assert decimal_comma_pointed(_COMMA) == '2.5'
    assert decimal_comma_pointed('１，５') is None
    assert decimal_comma_pointed('1,000') is None
    assert decimal_comma_pointed('12.5') is None
    assert decimal_comma_pointed(_THOUSANDS_AR) is None
    assert decimal_comma_hint(_COMMA) == _COMMA_HINT
    assert decimal_comma_hint(_THOUSANDS_AR) is None


def test_helper_is_private():
    import kenforma
    import kenforma.ui as ui
    import kenforma.ui._numeric_text as mod

    assert not hasattr(kenforma, 'normalize_numeric_text')
    assert not hasattr(ui, 'normalize_numeric_text')
    assert not hasattr(mod, '__all__')


# ── Properties ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize('raw, expected', _SIGNED_OK)
def test_product_properties_parse_unicode(raw, expected):
    got = parse_prop(raw)
    assert got == expected
    cleaned = validate_property_rows(
        [{
            'name': 'Width', 'kind': 'length', 'value': raw, 'unit': 'mm',
            'origin_name': 'Width',
        }],
        original_names=('Width',),
        source=_PROP_SRC,
    )
    assert not isinstance(cleaned, Refusal), cleaned
    row = cleaned[0]
    assert row['magnitude'] == expected
    _assert_ascii(row['value_text'])
    assert row['value_text'] == normalize_numeric_text(raw)


def test_product_properties_fullwidth_write_is_ascii_literal():
    rows = [{
        'name': 'Width', 'kind': 'length', 'value': _FULLWIDTH, 'unit': 'mm',
        'origin_name': 'Width',
    }]
    cleaned = validate_property_rows(
        rows, original_names=('Width',), source=_PROP_SRC)
    assert not isinstance(cleaned, Refusal), cleaned
    assert cleaned[0]['value_text'] == '12'
    _assert_ascii(cleaned[0]['value_text'])
    edit = apply_part_properties_source(
        _PROP_SRC, rows, original_names=('Width',), base=_PROP_SRC)
    assert not isinstance(edit, Refusal), edit
    ast.parse(edit.text)
    assert '１２' not in edit.text
    line = next(l for l in edit.text.splitlines() if "set_prop('Width'" in l)
    assert '12' in line
    assert 12.0 in _numeric_constants(edit.text) or 12 in _numeric_constants(edit.text)


def test_product_properties_refusals_are_literal():
    got = parse_prop(_SUPER)
    assert isinstance(got, Refusal)
    assert got.message == _BAD_SUPER
    circled = parse_prop('\u2460')
    assert isinstance(circled, Refusal)
    assert circled.message == (
        "Value '\u2460' is not a finite number. "
        'Type a number such as 20 or 20.0.'
    )
    sci = parse_prop('1e\u207b\u00b3')
    assert isinstance(sci, Refusal)
    assert sci.message == (
        "Value '1e\u207b\u00b3' is not a finite number. "
        'Type a number such as 20 or 20.0.'
    )
    thousands = parse_prop(_THOUSANDS_AR)
    assert isinstance(thousands, Refusal)
    assert thousands.message == _BAD_THOUSANDS
    comma = parse_prop(_COMMA)
    assert isinstance(comma, Refusal)
    assert comma.message == _COMMA_HINT


# ── Hole ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize('raw, expected', _SIGNED_OK)
def test_hole_place_parse_unicode(raw, expected):
    assert parse_hole(raw) == expected


def test_hole_place_refusals_are_literal():
    assert parse_hole(_SUPER) is None
    assert parse_finite_error(_SUPER) is None
    assert parse_hole('\u2460') is None
    assert parse_hole(_THOUSANDS_AR) is None
    assert parse_finite_error(_THOUSANDS_AR) is None
    assert parse_finite_error(_COMMA) == _COMMA_HINT
    assert parse_hole(_COMMA) is None


# ── Cosmetic Thread ──────────────────────────────────────────────────────────


@pytest.mark.parametrize('raw, expected', _POSITIVE_OK)
def test_cosmetic_thread_parse_unicode_depth(raw, expected):
    value, error = parse_depth_text(raw, 'mm')
    assert error == ''
    assert value == expected


def test_cosmetic_thread_unicode_minus_is_existing_refusal():
    value, error = parse_depth_text(_MINUS, 'mm')
    assert value is None
    assert error == _COSMETIC_BAD


def test_cosmetic_thread_refusals_are_literal():
    value, error = parse_depth_text(_SUPER, 'mm')
    assert value is None
    assert error == _COSMETIC_BAD
    value, error = parse_depth_text('\u2460', 'mm')
    assert value is None
    assert error == _COSMETIC_BAD
    value, error = parse_depth_text(_THOUSANDS_AR, 'mm')
    assert value is None
    assert error == _COSMETIC_BAD


def test_cosmetic_thread_inch_maximum_is_truncated_display():
    assert depth_too_long_message(8 / 25.4, 'inch', 'Boss.side') == (
        'Depth must be at most 0.314 inch (the length of Boss.side), '
        'or empty for Through.'
    )


def test_cosmetic_thread_typed_inch_display_is_accepted():
    part = _run(_BOSS_SRC)
    names = [face.identifier for face in part.named_faces()]
    wall = next(
        ident for ident in names
        if ident.endswith('.lateral') or ident.endswith('.side'))
    spec, error, field, warning = validate_cosmetic_thread_input(
        face=wall, spec_text='M6x1', depth_text='0.314',
        hand='right', length_unit='inch', part=part,
    )
    assert error == ''
    assert field == ''
    assert isinstance(warning, str)
    assert spec is not None
    assert spec.depth == pytest.approx(0.314)


def test_cosmetic_thread_decimal_comma_keeps_original_text():
    value, error = parse_depth_text('２,５', 'mm')
    assert value is None
    assert error == 'Use a point for decimals: 2.5, not ２,５.'
    assert error == decimal_comma_message('２,５')
    value, error = parse_depth_text(_COMMA, 'mm')
    assert value is None
    assert error == _COMMA_HINT
    assert error == decimal_comma_message(_COMMA)


# ── Driven patterns ──────────────────────────────────────────────────────────


@pytest.mark.parametrize('raw, expected', _POSITIVE_OK)
def test_driven_patterns_parse_unicode_spacing(raw, expected):
    part = _run(_FILL_SRC)
    spec = _fill_spec(raw)
    got = estimate_station_count(part, spec)
    assert not isinstance(got, Refusal), got
    assert got >= 2
    written = rewrite_driven_pattern(_FILL_SRC, spec, part=part)
    assert not isinstance(written, Refusal), written
    ast.parse(written.text)
    _assert_ascii(written.text)
    shown = normalize_numeric_text(raw)
    if shown.endswith('.0'):
        shown = shown[:-2]
    assert shown in written.text
    assert raw not in written.text


def test_driven_patterns_unicode_minus_is_existing_refusal():
    part = _run(_FILL_SRC)
    got = estimate_station_count(part, _fill_spec(_MINUS))
    assert isinstance(got, Refusal)
    assert got.message == _FILL_SPACING_MSG
    assert got.fix == _FILL_SPACING_FIX


def test_driven_patterns_refusals_are_literal():
    part = _run(_FILL_SRC)
    super_got = estimate_station_count(part, _fill_spec(_SUPER))
    assert isinstance(super_got, Refusal)
    assert super_got.message == _FILL_SPACING_MSG
    assert super_got.fix == _FILL_SPACING_FIX
    thousands = estimate_station_count(part, _fill_spec(_THOUSANDS_AR))
    assert isinstance(thousands, Refusal)
    assert thousands.message == _FILL_SPACING_MSG
    comma = estimate_station_count(part, _fill_spec(_COMMA))
    assert isinstance(comma, Refusal)
    assert comma.message == _COMMA_HINT


# ── Loft (Qt module) ─────────────────────────────────────────────────────────


@pytest.mark.display
@pytest.mark.parametrize('raw, expected', _SIGNED_OK)
def test_loft_cell_parse_unicode(raw, expected):
    _require_qt()
    from kenforma.ui.product_loft_options_dialog import _parse_cell_length
    from kenforma.ui.picking import Refusal as LoftRefusal

    got = _parse_cell_length(f'{raw} mm', 'mm')
    assert not isinstance(got, LoftRefusal), got
    value, unit, mag_text = got
    assert value == expected
    assert unit == 'mm'
    _assert_ascii(mag_text)
    assert mag_text == normalize_numeric_text(raw)


@pytest.mark.display
def test_loft_connector_cell_write_is_ascii_literal():
    _require_qt()
    from kenforma.ui.product_loft_options import (
        ConnectorPoint, LoftAdvancedWrite, apply_loft_advanced,
    )
    from kenforma.ui.product_loft_options_dialog import (
        _parse_cell_length, parse_connector_cell,
    )

    parsed = _parse_cell_length('１２ mm', 'mm')
    assert parsed[0] == 12.0
    assert parsed[2] == '12'
    _assert_ascii(parsed[2])
    cell = parse_connector_cell('１２ mm, 0 mm', 'mm')
    assert not isinstance(cell, Refusal), cell
    _assert_ascii(cell.x_text)
    assert cell.x_text == '12'
    assert cell.x == 12.0
    other = ConnectorPoint(
        kind='xy', x=0.0, y=0.0, unit='mm', unit_alias='mm',
        x_text='0', y_text='0')
    written = apply_loft_advanced(
        _LOFT_SRC,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((cell, other),),
            live_sketches=('s0', 's1'),
            snapshot_source=_LOFT_SRC,
        ),
    )
    assert not isinstance(written, Refusal), written
    ast.parse(written.text)
    assert '１２' not in written.text
    assert '12' in written.text
    assert 12.0 in _numeric_constants(written.text) or 12 in _numeric_constants(
        written.text)


@pytest.mark.display
def test_loft_refusals_are_literal():
    _require_qt()
    from kenforma.ui.product_loft_options_dialog import _parse_cell_length

    super_got = _parse_cell_length(_SUPER, 'mm')
    assert isinstance(super_got, Refusal)
    assert super_got.message == _BAD_SUPER
    original = _parse_cell_length('\uff15\u00b2', 'mm')
    assert isinstance(original, Refusal)
    assert original.message == (
        "Value '\uff15\u00b2' is not a finite number. "
        'Type a number such as 20 or 20.0.'
    )
    thousands = _parse_cell_length(_THOUSANDS_AR, 'mm')
    assert isinstance(thousands, Refusal)
    assert thousands.message == _BAD_THOUSANDS
    comma = _parse_cell_length(_COMMA, 'mm')
    assert isinstance(comma, Refusal)
    assert comma.message == _COMMA_HINT


# ── Driven-pattern dialog / extrude dialog ───────────────────────────────────


@pytest.mark.display
@pytest.mark.parametrize('raw, expected', _SIGNED_OK)
def test_driven_patterns_dialog_spacing_unicode(raw, expected):
    _require_qt()
    from kenforma.ui.product_driven_patterns_dialog import (
        PatternDrivenOptionsDialog,
    )

    _app()
    part = _run(_FILL_SRC)
    dlg = PatternDrivenOptionsDialog(
        None, kind='pattern_fill',
        edit=SimpleNamespace(name='Fill'),
        part=part, source=_FILL_SRC, unit='mm')
    try:
        dlg._spacing.setText(raw)
        spec = dlg.current_spec()
        assert spec.spacing == expected
        dlg._original_spacing = lambda: None
        prefill = dlg._prefill_spacing(raw, 'mm')
        assert prefill is not None
        mag_text, unit = prefill
        _assert_ascii(mag_text)
        assert unit == 'mm'
        assert float(mag_text) == expected
    finally:
        _close(dlg)


@pytest.mark.display
def test_driven_patterns_dialog_comma_hint():
    _require_qt()
    from kenforma.ui.product_driven_patterns_dialog import (
        PatternDrivenOptionsDialog,
    )

    _app()
    part = _run(_FILL_SRC)
    dlg = PatternDrivenOptionsDialog(
        None, kind='pattern_fill',
        edit=SimpleNamespace(name='Fill'),
        part=part, source=_FILL_SRC, unit='mm')
    try:
        dlg._spacing.setText(_COMMA)
        spec = dlg.current_spec()
        got = estimate_station_count(part, spec)
        assert isinstance(got, Refusal)
        assert got.message == _COMMA_HINT
    finally:
        _close(dlg)


@pytest.mark.display
@pytest.mark.parametrize('raw, expected', _SIGNED_OK)
def test_extrude_conditions_dialog_unicode_fields(raw, expected):
    _require_qt()
    from kenforma.ui.product_extrude_conditions_dialog import (
        ExtrudeConditionsDialog,
    )

    _app()
    part = _run(_EXTRUDE_SRC)
    dlg = ExtrudeConditionsDialog(
        None, source=_EXTRUDE_SRC, part=part, unit='mm')
    try:
        signed = dlg._optional_length(raw, positive=False)
        assert signed == expected
        depth = dlg._optional_length(raw, positive=True)
        if expected < 0:
            assert depth is not None and math.isnan(depth)
        else:
            assert depth == expected
        dlg._thin.setChecked(True)
        dlg._thickness.setText(raw)
        dlg._draft.setText(raw)
        spec = dlg.collect()
        assert spec.thickness == expected
        assert spec.draft == expected
    finally:
        _close(dlg)


@pytest.mark.display
def test_extrude_offset_unicode_and_refusals():
    _require_qt()
    from kenforma.ui.product_extrude_conditions import END_UP_TO_FACE
    from kenforma.ui.product_extrude_conditions_dialog import (
        ExtrudeConditionsDialog,
    )

    _app()
    part = _run(_EXTRUDE_SRC)
    dlg = ExtrudeConditionsDialog(
        None, source=_EXTRUDE_SRC, part=part, unit='mm')
    try:
        dlg._set_combo(dlg._end, END_UP_TO_FACE)
        dlg._offset.setText(_FULLWIDTH)
        spec = dlg.collect()
        assert spec.end == END_UP_TO_FACE
        assert spec.offset == 12.0
        dlg._offset.setText(_EXTENDED)
        assert dlg.collect().offset == 12.5
        dlg._offset.setText(_FULLWIDTH_POINT)
        assert dlg.collect().offset == 12.5
        dlg._offset.setText(_NBSP)
        assert dlg.collect().offset == 12.0
        dlg._offset.setText(_THIN)
        assert dlg.collect().offset == 12.5
        dlg._offset.setText(_SUPER)
        refused = dlg.collect()
        assert refused.offset is not None
        assert math.isnan(refused.offset)
        dlg._offset.setText(_THOUSANDS_AR)
        thousands = dlg.collect()
        assert thousands.offset is not None
        assert math.isnan(thousands.offset)
        dlg._offset.setText(_COMMA)
        comma = dlg.collect()
        assert comma.offset is not None
        assert math.isnan(comma.offset)
        dlg._sync_apply()
        assert dlg.last_error == _COMMA_HINT
    finally:
        _close(dlg)
