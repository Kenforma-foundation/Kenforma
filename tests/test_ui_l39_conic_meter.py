"""Conic / Parabola lengths are metres in a meter file (#4444 UI FU M2).

``display_length_unit`` reports ``'meter'`` for both ``import meter`` and
``meter as m``. On main ``product_conic`` had no ``'meter'`` key, so the
fields read a typed value as millimetres: the caption said ``(meter)``, the
seeds showed ``20`` / ``10`` (millimetre numbers under a metre caption), and
typing ``0.2`` under that caption wrote ``0.0002 * meter`` (1000x short).
Now the caption says ``(m)``, the seeds are the same physical 20 mm span in
metres (``0.02`` / ``0.01``) and typed ``0.2`` writes ``0.2 * meter``.
Every other unit is unchanged.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.product_conic import (  # noqa: E402
    conic_defaults,
    default_span,
    format_length,
    parabola_defaults,
    parse_length,
    si_per_unit,
    unit_label,
)
from kenforma.ui.product_conic_dialog import (  # noqa: E402
    open_conic,
    open_parabola,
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
    'meter': (BASE.format(imp='meter', n='meter', b='0.01'), 'meter'),
    'meter as m': (BASE.format(imp='meter as m', n='m', b='0.01'), 'm'),
    'mm': (BASE.format(imp='mm', n='mm', b='10.0'), 'mm'),
}


# --- pure: the 'meter' unit name ------------------------------------------

def test_meter_factor_label_and_default_span():
    assert si_per_unit('meter') == 1.0
    assert unit_label('meter') == 'm'
    assert default_span('meter') == 0.02


@pytest.mark.parametrize('unit', ('um', 'mm', 'cm', 'm', 'meter', 'inch'))
def test_default_span_is_the_same_20_mm_in_every_metric_unit(unit):
    si = default_span(unit) * si_per_unit(unit)
    if unit == 'inch':
        assert si == pytest.approx(0.0254)
    else:
        assert si == pytest.approx(0.02, rel=1e-12)


@pytest.mark.parametrize('unit, want', [
    ('um', '\u00b5m'), ('mm', 'mm'), ('cm', 'cm'), ('m', 'm'),
    ('inch', 'in'), ('in', 'in'), ('', 'mm')])
def test_other_labels_unchanged(unit, want):
    assert unit_label(unit) == want


@pytest.mark.parametrize('typed, si', [
    ('0.2', 0.2), ('0.01', 0.01), ('125.6', 125.6), ('-0.005', -0.005)])
def test_typed_meter_value_is_metres(typed, si):
    value, note = parse_length(typed, 'Start X', 'meter')
    assert note == ''
    assert value == si
    assert format_length(value, 'meter') == typed


def test_meter_defaults_seed_metres():
    start, end, apex, extra = conic_defaults((), 'meter')
    assert not extra
    assert [format_length(v, 'meter') for v in (*start, *end, *apex)] == [
        '0', '0', '0.02', '0', '0.01', '0.01']
    focus, vertex, start_u, end_u, extra = parabola_defaults((), 'meter')
    assert [format_length(v, 'meter') for v in (*focus, *vertex)] == [
        '0', '0.005', '0', '0']
    assert format_length(start_u, 'meter') == '-0.01'
    assert format_length(end_u, 'meter') == '0.01'


# --- end to end ------------------------------------------------------------

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-conic-meter.ini'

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


def _open(window, qapp, key, kind):
    window._editor.setText(SOURCES[key][0])
    window._sketch_on_standard('xy')
    _settle(qapp)
    dialog = (open_conic if kind == 'conic' else open_parabola)(window)
    assert dialog is not None
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    qapp.processEvents()


def _new_lines(before, after):
    old = set(before.splitlines())
    return [ln.strip() for ln in after.splitlines() if ln not in old]


@pytest.mark.parametrize('key, caption, seeds', [
    ('meter', '(m)', ['0', '0', '0.02', '0', '0.01', '0.01']),
    ('meter as m', '(m)', ['0', '0', '0.02', '0', '0.01', '0.01']),
    ('mm', '(mm)', ['0', '0', '20', '0', '10', '10']),
])
def test_conic_ok_writes_typed_metres(window, qapp, key, caption, seeds):
    n = SOURCES[key][1]
    dialog = _open(window, qapp, key, 'conic')
    try:
        assert [r.x.accessibleName() for r in dialog._rows] == [
            f'{t} X {caption}' for t in ('Start', 'End', 'Apex')]
        assert [t for r in dialog._rows
                for t in (r.x.text(), r.y.text())] == seeds
        for row, (x, y) in zip(dialog._rows,
                               (('0', '0'), ('0.2', '0'), ('0.1', '0.1'))):
            row.x.setText(x)
            row.y.setText(y)
        _settle(qapp, 4)
        assert dialog._ok.isEnabled(), dialog._note.text()
        before = window._editor.text()
        dialog._ok.click()
        _settle(qapp)
        lines = _new_lines(before, window._editor.text())
        assert f"D = sk.point(0.2 * {n}, 0.0 * {n}, name='D')" in lines, lines
        assert f"E = sk.point(0.1 * {n}, 0.1 * {n}, name='E')" in lines, lines
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('key, caption, seeds', [
    ('meter', '(m)', ['0', '0.005', '0', '0', '-0.01', '0.01']),
    ('meter as m', '(m)', ['0', '0.005', '0', '0', '-0.01', '0.01']),
    ('mm', '(mm)', ['0', '5', '0', '0', '-10', '10']),
])
def test_parabola_ok_writes_typed_metres(window, qapp, key, caption, seeds):
    n = SOURCES[key][1]
    dialog = _open(window, qapp, key, 'parabola')
    try:
        assert [r.x.accessibleName() for r in dialog._rows] == [
            f'{t} X {caption}' for t in ('Focus', 'Vertex')]
        assert [e.accessibleName() for e in dialog._distances] == [
            f'{t} distance from axis {caption}' for t in ('Start', 'End')]
        got = [t for r in dialog._rows for t in (r.x.text(), r.y.text())]
        assert got + [e.text() for e in dialog._distances] == seeds
        dialog._rows[0].y.setText('0.1')
        dialog._distances[0].setText('-0.2')
        dialog._distances[1].setText('0.2')
        _settle(qapp, 4)
        assert dialog._ok.isEnabled(), dialog._note.text()
        before = window._editor.text()
        dialog._ok.click()
        _settle(qapp)
        lines = _new_lines(before, window._editor.text())
        assert f"C = sk.point(0.0 * {n}, 0.1 * {n}, name='C')" in lines, lines
        ends = [ln for ln in lines if ln.startswith(('E = ', 'F = '))]
        assert len(ends) == 2, lines
        assert ends[0].startswith(f'E = sk.point(0.2 * {n}, '), ends
        assert ends[1].startswith(f'F = sk.point(-0.2 * {n}, '), ends
    finally:
        _close(dialog, qapp)
