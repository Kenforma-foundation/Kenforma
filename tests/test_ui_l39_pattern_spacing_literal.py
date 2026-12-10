"""Linear Sketch Pattern writes the spacing the user typed (l39_423).

On main, emit_pattern divided the SI spacing by the unit factor and wrote
the raw quotient, so a typed 125.6 mm spacing landed in the file as
``125.59999999999998 * mm`` and 25 um as ``25.000000000000004 * um``.
``spacing_in_unit`` snaps the quotient to its 15-significant-digit value
when that is within 4 ulp (the DXF import rule), so the literal reads what
was typed. Offscreen only; no display mark.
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
    parse_spacing,
    si_per_unit,
    spacing_in_unit,
)
from kenforma.ui.product_sketch_pattern_dialog import (  # noqa: E402
    open_sketch_pattern,
)

from ._ui_window import closing, without_gl  # noqa: E402

UNITS = ('um', 'mm', 'cm', 'm', 'inch')

MM = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    return sk
"""


def _source(unit: str) -> str:
    return MM.replace(
        'from kenforma.units import mm', f'from kenforma.units import {unit}'
    ).replace(' * mm', f' * {unit}')


# --- pure: every typed tenth 0.1..200.0 round-trips in every unit ----------

@pytest.mark.parametrize('unit', UNITS)
def test_every_typed_tenth_round_trips(unit):
    bad = []
    for i in range(1, 2001):
        typed = '%g' % (i / 10)
        value, _note = parse_spacing(typed, unit)
        assert value is not None, (typed, unit)
        if spacing_in_unit(value, unit) != float(typed):
            bad.append(typed)
    assert bad == []


@pytest.mark.parametrize('si, unit, want', [
    (25e-6, 'um', 25.0),
    (0.1256, 'mm', 125.6),
    (1.277, 'cm', 127.7),
    (0.0254 * 199.9, 'inch', 199.9),
])
def test_known_main_drift_cases_are_tidy(si, unit, want):
    raw = si / si_per_unit(unit)
    assert raw != want          # main wrote this raw quotient
    assert spacing_in_unit(si, unit) == want


def test_a_value_far_from_clean_is_left_alone():
    # A third of a millimetre: its 15-digit form is more than 4 ulp away,
    # so the quotient is written unchanged (the snap never invents digits).
    si = 1e-3 / 3.0
    raw = si / si_per_unit('mm')
    assert abs(float(f'{raw:.15g}') - raw) > 4 * math.ulp(raw)
    assert spacing_in_unit(si, 'mm') == raw


@pytest.mark.parametrize('bad', [math.inf, -math.inf])
def test_non_finite_passes_through(bad):
    assert spacing_in_unit(bad, 'mm') == bad


def test_nan_passes_through():
    assert math.isnan(spacing_in_unit(math.nan, 'mm'))


# --- end to end: the OK click writes the typed literal ---------------------

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-pattern-spacing.ini'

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


@pytest.mark.parametrize('unit, typed, want', [
    ('um', '25', '25.0 * um'),
    ('mm', '125.6', '125.6 * mm'),
    ('cm', '127.7', '127.7 * cm'),
    ('inch', '199.9', '199.9 * inch'),
    ('mm', '10', '10.0 * mm'),
])
def test_ok_writes_the_typed_spacing(window, qapp, unit, typed, want):
    window._editor.setText(_source(unit))
    window._sketch_on_standard('xy')
    _settle(qapp)
    by = {str(getattr(e, 'name', '') or ''): e
          for e in window._viewport._overlay_entities}
    window._viewport.set_selected_overlay_lines((by['L1'],))
    dialog = open_sketch_pattern(window, LINEAR)
    assert dialog is not None
    try:
        _settle(qapp)
        dialog._spacing.setText(typed)
        _settle(qapp, 4)
        assert dialog._ok.isEnabled()
        dialog._ok.click()
        _settle(qapp)
        line = _call_line(window._editor.text())
        assert line.endswith(f', {want})'), line
    finally:
        dialog.close()
        dialog.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        qapp.processEvents()
