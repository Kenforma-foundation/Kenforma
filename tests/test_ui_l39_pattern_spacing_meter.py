"""l39_428: Linear Sketch Pattern spacing in a metre file is metres.

On main ``product_sketch_pattern`` had no ``'meter'`` key, while
``display_length_unit`` reports ``'meter'`` for both ``import meter``
and ``meter as m``. The field then read a typed value as millimetres,
the caption said ``(meter)`` and the default spacing was 10. In a bare
``import meter`` file the OK click also divided the SI spacing by the
millimetre factor, so the file got the millimetre number in metres (1000x).

Also pins the l39_423 snap (#4439 FUs): a 15-significant-digit typed
value round-trips (kills a ``.14g`` mutant), typed tenths in a metre
file round-trip, and the snap's 4-ulp limit is documented as applying to
any quotient. Offscreen only; no display mark.
"""

from __future__ import annotations

import math
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.product_sketch_pattern import (  # noqa: E402
    LINEAR,
    default_spacing_text,
    default_spacing_value,
    length_unit,
    parse_spacing,
    si_per_unit,
    spacing_in_unit,
    unit_label,
)
from kenforma.ui.product_sketch_pattern_dialog import (  # noqa: E402
    open_sketch_pattern,
)

from ._ui_window import closing, without_gl  # noqa: E402

BASE = """\
from kenforma.units import {imp}
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * {n}, 0.0 * {n}, name='A')
    B = sk.point({b} * {n}, 0.0 * {n}, name='B')
    L1 = sk.line(A, B)
    return sk
"""

SOURCES = {
    'meter': BASE.format(imp='meter', n='meter', b='0.01'),
    'meter as m': BASE.format(imp='meter as m', n='m', b='0.01'),
    'mm': BASE.format(imp='mm', n='mm', b='10.0'),
    'um': BASE.format(imp='um', n='um', b='10000.0'),
}


# --- pure: the 'meter' unit name ------------------------------------------

def test_meter_factor_label_and_default():
    assert si_per_unit('meter') == 1.0
    assert unit_label('meter') == 'm'
    assert default_spacing_value('meter') == 0.01
    assert default_spacing_text('meter') == '0.01'
    # Same physical default as every other unit: 10 mm.
    for unit in ('um', 'mm', 'cm', 'm', 'meter', 'inch'):
        si = default_spacing_value(unit) * si_per_unit(unit)
        assert math.isclose(si, 0.01 if unit not in ('inch', 'in')
                            else 0.5 * 0.0254), unit


def test_typed_meter_value_is_metres():
    value, note = parse_spacing('0.2', 'meter')
    assert note == '' and value == 0.2
    value, note = parse_spacing('0.2', 'mm')
    assert note == '' and math.isclose(value, 0.0002)


@pytest.mark.parametrize('unit, want', [
    ('mm', 'mm'), ('um', '\u00b5m'), ('inch', 'in'), ('cm', 'cm'),
    ('m', 'm')])
def test_other_labels_unchanged(unit, want):
    assert unit_label(unit) == want


@pytest.mark.parametrize('si, want', [(0.2, 0.2), (0.1999, 0.1999),
                                      (0.01, 0.01), (12.5, 12.5)])
def test_bare_meter_write_is_metres_not_millimetres(si, want):
    # emit_pattern writes spacing_in_unit(spacing_si, unit) * unit; in a
    # bare ``import meter`` file unit is 'meter'. Main divided by the
    # millimetre factor and wrote 1000x (0.2 m -> ``200.0 * meter``).
    assert spacing_in_unit(si, 'meter') == want


@pytest.mark.parametrize('unit', ('meter', 'm'))
def test_every_typed_tenth_round_trips_in_metres(unit):
    bad = []
    for i in range(1, 2001):
        typed = '%g' % (i / 10)
        value, _note = parse_spacing(typed, unit)
        assert value is not None, (typed, unit)
        if spacing_in_unit(value, unit) != float(typed):
            bad.append(typed)
    assert bad == []


@pytest.mark.parametrize('typed, unit', [
    ('255.558887687943', 'mm'),
    ('243.254493595982', 'cm'),
    ('489.714133421334', 'inch'),
])
def test_fifteen_digit_typed_value_round_trips(typed, unit):
    value, note = parse_spacing(typed, unit)
    assert note == ''
    raw = value / si_per_unit(unit)
    assert raw != float(typed)          # the raw quotient drifts
    assert spacing_in_unit(value, unit) == float(typed)


def test_snap_limit_is_four_ulp_for_any_quotient():
    # The snap is a 4-ulp rule on the quotient, not a typed-text rule: a
    # computed 2/3 mm within 4 ulp is snapped, 1/3 mm (5+ ulp) is not.
    two_thirds = (2e-3 / 3.0) / si_per_unit('mm')
    assert spacing_in_unit(2e-3 / 3.0, 'mm') == float(f'{two_thirds:.15g}')
    third = (1e-3 / 3.0) / si_per_unit('mm')
    assert spacing_in_unit(1e-3 / 3.0, 'mm') == third
    assert '4 ulp on any quotient' in ' '.join(spacing_in_unit.__doc__.split())


# --- end to end ------------------------------------------------------------

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-pattern-meter.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    qapp.processEvents()


def _settle(qapp, n=6):
    for _ in range(n):
        qapp.processEvents()


def _call_line(text):
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip().startswith('linear_pattern_entities')]
    assert len(lines) == 1, lines
    return lines[0]


def _open(window, qapp, key):
    window._editor.setText(SOURCES[key])
    window._sketch_on_standard('xy')
    _settle(qapp)
    by = {str(getattr(e, 'name', '') or ''): e
          for e in window._viewport._overlay_entities}
    window._viewport.set_selected_overlay_lines((by['L1'],))
    dialog = open_sketch_pattern(window, LINEAR)
    assert dialog is not None
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    qapp.processEvents()


@pytest.mark.parametrize('key, typed, want, caption, seed', [
    ('meter as m', '0.2', '0.2 * m', '(m)', '0.01'),
    ('meter as m', '0.1999', '0.1999 * m', '(m)', '0.01'),
    ('mm', '125.6', '125.6 * mm', '(mm)', '10'),
    ('um', '25', '25.0 * um', '(\u00b5m)', '10000'),
])
def test_ok_writes_metres_in_a_metre_file(
        window, qapp, key, typed, want, caption, seed):
    dialog = _open(window, qapp, key)
    try:
        assert dialog._spacing.text() == seed
        label = dialog._spacing.accessibleName()
        assert label == f'Spacing {caption}', label
        dialog._spacing.setText(typed)
        _settle(qapp, 4)
        assert dialog._ok.isEnabled()
        dialog._ok.click()
        _settle(qapp)
        line = _call_line(window._editor.text())
        assert line.endswith(f', {want})'), line
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('key, want', [
    ('meter', 'meter'), ('meter as m', 'meter'), ('mm', 'mm')])
def test_length_unit_reports(window, qapp, key, want):
    window._editor.setText(SOURCES[key])
    _settle(qapp)
    assert length_unit(window) == want
