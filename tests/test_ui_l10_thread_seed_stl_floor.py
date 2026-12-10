"""
tests/test_ui_l10_thread_seed_stl_floor.py
=========================================
L10 #4: Cosmetic Thread seeds holes by tap drill; STL export
refuses sub-0.5 degree angular deflection at export too.

Copy pins are the literals written here. Screenshots:
``/tmp/batch-l10-thread-seed-hole-68-{theme}.png``.
"""

from __future__ import annotations

import inspect
import os
import unicodedata
from types import SimpleNamespace

import pytest

from kenforma.ui.product_cosmetic_thread import (
    face_diameter_mm,
    list_thread_candidates,
    nearest_seed_spec,
    parse_depth_text,
    thread_fit_line,
)
from kenforma.ui import product_stl_export as stl_mod
from kenforma.ui.product_stl_export import (
    StlExportSettings,
    _parse_positive_deflection,
    attempt_stl_export,
    parse_angular_text,
    parse_linear_text,
)
from tests.test_ui_product_cosmetic_thread import (
    BOSS_SOURCE,
    ThreadHost,
    _require_qt,
    _run,
    _teardown,
)


SHOT = '/tmp/batch-l10-thread-seed-hole-68-{theme}.png'
ANGULAR_FLOOR = 'Angular deflection must be at least 0.5 degrees.'
ANGULAR_INVALID = (
    'Angular deflection must be a positive number of degrees, at most 180.'
)
LINEAR_INVALID = 'Linear deflection must be a positive number in mm.'
DEPTH_BAD = (
    'Depth must be a positive number in mm, or empty for Through.'
)
SUPER_TEN = '10²'
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
SHOP_HOLE_SEEDS = (
    (5.0, 'M6x1'),
    (6.8, 'M8x1.25'),
    (8.5, 'M10x1.5'),
)


def _hole_source(diameter_mm: float) -> str:
    radius = diameter_mm / 2.0
    return f"""\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = {radius} * mm
zero = 0.0 * mm
side_x = 40.0 * mm
side_y = 20.0 * mm

@part.sketch(part.XY_plane)
def plate_sk(sk):
    sk.polyline(
        [(zero, zero), (side_x, zero), (side_x, side_y), (zero, side_y)],
        name='outline',
    )
    o = sk.point(10.0 * mm, 10.0 * mm)
    c = sk.circle(o, r, name='hole')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
"""


def _inch_hole_source(diameter_mm: float) -> str:
    radius = diameter_mm / 2.0
    return f"""\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='plate',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = {radius} * mm
zero = 0.0 * inch
side_x = 1.5 * inch
side_y = 0.8 * inch

@part.sketch(part.XY_plane)
def plate_sk(sk):
    sk.polyline(
        [(zero, zero), (side_x, zero), (side_x, side_y), (zero, side_y)],
        name='outline',
    )
    o = sk.point(0.4 * inch, 0.4 * inch)
    c = sk.circle(o, r, name='hole')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(plate_sk, depth=0.3 * inch, name='Plate')
"""


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def test_seed_literals_holes_by_tap_drill_bosses_by_major():
    assert nearest_seed_spec(5.0, internal=True) == 'M6x1'
    assert nearest_seed_spec(6.8, internal=True) == 'M8x1.25'
    assert nearest_seed_spec(8.5, internal=True) == 'M10x1.5'
    assert nearest_seed_spec(6.0, internal=False) == 'M6x1'
    assert nearest_seed_spec(6.35, internal=False) == '1/4-20'
    assert nearest_seed_spec(6.0) == 'M6x1'
    assert nearest_seed_spec(6.35) == '1/4-20'
    assert nearest_seed_spec(5.0, internal=True, length_unit='mm') == 'M6x1'
    assert nearest_seed_spec(
        5.105, internal=True, length_unit='inch') == '1/4-20'
    assert nearest_seed_spec(
        5.105, internal=True, length_unit='in') == '1/4-20'


def test_shop_holes_seed_and_fit_without_misfit():
    for diameter_mm, spec in SHOP_HOLE_SEEDS:
        hole = _run(_hole_source(diameter_mm))
        rows = list_thread_candidates(hole)
        assert len(rows) == 1, (diameter_mm, rows)
        row = rows[0]
        assert row.internal is True
        assert face_diameter_mm(row.radius_si) == pytest.approx(
            diameter_mm, abs=1e-9)
        seed = nearest_seed_spec(
            face_diameter_mm(row.radius_si), internal=row.internal)
        assert seed == spec
        _info, warning = thread_fit_line(hole, row.identifier, seed)
        assert warning == ''
        assert 'does not fit this face' not in warning
        assert 'does not fit this face' not in _info
    hole_68 = _run(_hole_source(6.8))
    wall = list_thread_candidates(hole_68)[0].identifier
    _info, warning = thread_fit_line(hole_68, wall, '1/4-20')
    assert warning == (
        '1/4-20 does not fit this face (Ø 6.80 mm). OK still applies it.')
    boss = _run(BOSS_SOURCE)
    boss_row = list_thread_candidates(boss)[0]
    assert boss_row.internal is False
    assert nearest_seed_spec(
        face_diameter_mm(boss_row.radius_si),
        internal=boss_row.internal,
    ) == 'M6x1'


def test_inch_document_internal_hole_prefers_un_seed():
    hole = _run(_inch_hole_source(5.105))
    rows = list_thread_candidates(hole)
    assert len(rows) == 1
    row = rows[0]
    assert row.internal is True
    assert face_diameter_mm(row.radius_si) == pytest.approx(5.105, abs=1e-9)
    from kenforma.ui.product_extrude_conditions import document_length_unit
    unit = document_length_unit('', hole)
    assert unit in ('inch', 'in')
    seed = nearest_seed_spec(
        face_diameter_mm(row.radius_si),
        internal=row.internal,
        length_unit=unit,
    )
    assert seed == '1/4-20'
    _info, warning = thread_fit_line(hole, row.identifier, seed)
    assert warning == ''
    assert 'does not fit this face' not in _info
    assert nearest_seed_spec(5.0, internal=True, length_unit='mm') == 'M6x1'


def test_parse_angular_text_floor_and_half_degree():
    assert parse_angular_text('0.4999') == (None, ANGULAR_FLOOR)
    assert parse_angular_text('0.4999') == (
        None, 'Angular deflection must be at least 0.5 degrees.')
    value, error = parse_angular_text('0.5')
    assert error is None
    assert value == 0.5


def test_superscript_ten_squared_is_refused_not_nfkc_102():
    assert SUPER_TEN == '10²'
    assert unicodedata.normalize('NFKC', SUPER_TEN) == '102'
    assert parse_angular_text(SUPER_TEN) == (None, ANGULAR_INVALID)
    assert parse_angular_text(SUPER_TEN) == (
        None,
        'Angular deflection must be a positive number of degrees, at most 180.',
    )
    assert parse_linear_text(SUPER_TEN, custom=True) == (None, LINEAR_INVALID)
    value, error = parse_depth_text(SUPER_TEN, 'mm')
    assert value is None
    assert error == DEPTH_BAD
    src = inspect.getsource(_parse_positive_deflection)
    assert 'normalize_numeric_text' in src
    assert 'parse_finite' in src
    assert 'float(' not in src
    assert 'NFKC' not in src
    assert 'unicodedata.normalize' not in src
    module_src = inspect.getsource(stl_mod)
    assert 'NFKC' not in module_src
    assert 'unicodedata.normalize' not in module_src


def test_attempt_stl_export_refuses_0_4999_without_calling_exporter(
        monkeypatch):
    calls = []

    def fake(*_args, **_kwargs):
        calls.append(1)
        return SimpleNamespace(path=None)

    monkeypatch.setattr(
        'kenforma.ui.product_stl_export.export_stl', fake)
    settings = StlExportSettings(
        binary=True, custom=False, linear_mm=None, angular_deg=0.4999)
    outcome = attempt_stl_export(object(), 'out.stl', settings)
    assert outcome.kind == 'failed'
    assert outcome.title == 'Export Failed'
    assert outcome.text == ANGULAR_FLOOR
    assert outcome.text == 'Angular deflection must be at least 0.5 degrees.'
    assert calls == []


def test_stl_decimal_comma_hint_and_generic_refusals():
    assert parse_linear_text('2,5', custom=True) == (None, COMMA_HINT)
    assert parse_linear_text('2,5', custom=True) == (
        None, 'Use a point for decimals: 2.5, not 2,5.')
    assert parse_angular_text('2,5') == (None, COMMA_HINT)
    for typed in ('0', 'nan', '', '1,000'):
        linear, linear_error = parse_linear_text(typed, custom=True)
        assert linear is None
        assert linear_error == LINEAR_INVALID
        assert linear_error == (
            'Linear deflection must be a positive number in mm.')
        angular, angular_error = parse_angular_text(typed)
        assert angular is None
        assert angular_error == ANGULAR_INVALID
        assert angular_error == (
            'Angular deflection must be a positive number of degrees, '
            'at most 180.')


def test_dialog_seeds_internal_kwarg_is_wired():
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog
    src = inspect.getsource(CosmeticThreadDialog._select_nearest_spec)
    assert 'internal=row.internal' in src
    assert 'length_unit=self._unit' in src


def test_dialog_hole_6_8_seeds_m8x1_25(qapp):
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog

    host = ThreadHost(_hole_source(6.8))
    dlg = CosmeticThreadDialog(window=host)
    qapp.processEvents()
    assert dlg.spec_text() == 'M8x1.25'
    assert '1/4-20' not in dlg.spec_text()
    assert 'does not fit this face' not in dlg.fit_text()
    five = CosmeticThreadDialog(window=ThreadHost(_hole_source(5.0)))
    qapp.processEvents()
    assert five.spec_text() == 'M6x1'
    assert 'does not fit this face' not in five.fit_text()
    eight = CosmeticThreadDialog(window=ThreadHost(_hole_source(8.5)))
    qapp.processEvents()
    assert eight.spec_text() == 'M10x1.5'
    assert 'does not fit this face' not in eight.fit_text()
    inch = CosmeticThreadDialog(window=ThreadHost(_inch_hole_source(5.105)))
    qapp.processEvents()
    assert inch.spec_text() == '1/4-20'
    assert 'does not fit this face' not in inch.fit_text()
    _teardown(dlg)
    _teardown(five)
    _teardown(eight)
    _teardown(inch)


@pytest.mark.xdist_group('app_chrome')
def test_dialog_hole_6_8_screenshot_both_palettes(qapp):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.product_cosmetic_thread_dialog import CosmeticThreadDialog
    from kenforma.ui.theme import (
        PALETTE_A, PALETTE_B, current_theme, set_current_theme,
    )

    def snapshot():
        return (
            qapp.styleSheet(),
            QPalette(qapp.palette()),
            current_theme(),
        )

    def restore(sheet, palette, theme):
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)

    sheet, palette, theme = snapshot()
    dialogs = []
    host = ThreadHost(_hole_source(6.8))
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        for pal in (PALETTE_A, PALETTE_B):
            set_current_theme(pal, settings=None)
            qapp.setStyleSheet(application_stylesheet(pal))
            dlg = CosmeticThreadDialog(window=host)
            dialogs.append(dlg)
            dlg.show()
            qapp.processEvents()
            assert dlg.spec_text() == 'M8x1.25'
            assert 'does not fit this face' not in dlg.fit_text()
            path = SHOT.format(theme=pal.name)
            pix = dlg.grab()
            assert not pix.isNull(), path
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100
        restore(sheet, palette, theme)
        assert qapp.styleSheet() == sheet
        assert qapp.palette() == palette
        assert current_theme() is theme
    finally:
        for dlg in dialogs:
            try:
                dlg.close()
                dlg.deleteLater()
            except RuntimeError:
                pass
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        restore(sheet, palette, theme)
