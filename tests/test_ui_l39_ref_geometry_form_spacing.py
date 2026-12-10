"""Reference Geometry: the label gap grows with the chrome font.

QFormLayout's label-to-field gap is a fixed pixel count from the style,
so at 26 px the Construction label ran into its combo (UXC #4117 F2).
The gap now follows the chrome rule: max(style gap, round(px * gap / 13)),
so the shipped 13 px dialog keeps the style's own gap and size.

Real KenformaMainWindow at 1400x900 under application_stylesheet() with
its ``font-size: 13px;`` token replaced, as official typography sets it.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                   # noqa: E402

require_qt('PyQt6.QtWidgets')

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QPalette         # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QFormLayout, QLabel, QStyle, QStyleOptionComboBox, QWidget,
)

from kenforma.ui.ref_geometry_emit import (                   # noqa: E402
    KIND_AXIS, KIND_TITLES, KINDS,
)

SIZES = ('13px', '14pt', '26px')
# 11 px: the gap never drops below the style's own.
GAP_SIZES = ('11px',) + SIZES


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window, without_gl

    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(str(tmp_path / 'l39_ref_geometry.ini'),
                               QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    built.resize(1400, 900)
    built.show()
    qapp.processEvents()
    try:
        yield built
    finally:
        dispose_window(built)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _chrome(qapp, font_spec):
    """The application QSS at ``font_spec``, as official typography sets it."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    probe = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        probe.setPixelSize(int(font_spec[:-2]))
    else:
        probe.setPointSize(int(font_spec[:-2]))
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    qapp.setFont(probe)
    qapp.processEvents()


def _settle(qapp):
    """A spacing change relays the form on the next pass of the loop."""
    qapp.processEvents()
    qapp.processEvents()


def _style_gap(qapp):
    """The style's own label gap (what main uses at every size)."""
    host = QWidget()
    form = QFormLayout(host)
    form.addRow('Kind', QLabel('x'))
    gap = form.horizontalSpacing()
    host.deleteLater()
    qapp.processEvents()
    return gap


def _dialog(window, qapp, kind=KIND_AXIS):
    from kenforma.ui.ref_geometry_dialog import ReferenceGeometryDialog
    dialog = ReferenceGeometryDialog(
        window, kind=kind, taken_names=window._feature_names_in_use(),
        title=KIND_TITLES[kind])
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _gaps(dialog):
    """Painted gap from each row label's right edge to its field."""
    form = dialog._form_layout
    out = {}
    for field in (dialog._kind, dialog._form, dialog._name):
        label = form.labelForField(field)
        out[label.text()] = field.x() - (label.x() + label.width())
    return out


def _want(dialog, base):
    chrome = dialog.fontInfo().pixelSize()
    return max(base, round(chrome * base / 13))


@pytest.mark.parametrize('font_spec', GAP_SIZES)
def test_construction_label_keeps_a_gap_that_grows_with_the_font(
        window, qapp, font_spec):
    _chrome(qapp, font_spec)
    base = _style_gap(qapp)
    assert base > 0
    dialog = _dialog(window, qapp)
    try:
        want = _want(dialog, base)
        label = dialog._form_layout.labelForField(dialog._form)
        assert label.text() == 'Construction'
        assert label.width() >= QFontMetrics(label.font()).horizontalAdvance(
            'Construction')
        gaps = _gaps(dialog)
        assert gaps['Construction'] == want, (gaps, want)
        assert min(gaps.values()) >= want, (gaps, want)
        assert dialog._form_layout.horizontalSpacing() == want
        if font_spec in ('11px', '13px'):
            assert want == base
        else:
            assert want > base
    finally:
        _close(dialog, qapp)


def test_the_gap_follows_a_live_font_change(window, qapp):
    _chrome(qapp, '13px')
    base = _style_gap(qapp)
    dialog = _dialog(window, qapp)
    try:
        assert min(_gaps(dialog).values()) >= base
        _chrome(qapp, '26px')
        _settle(qapp)
        want = _want(dialog, base)
        assert want > base
        assert _gaps(dialog)['Construction'] == want
        _chrome(qapp, '13px')
        _settle(qapp)
        assert dialog._form_layout.horizontalSpacing() == base
        assert _gaps(dialog)['Construction'] == base
    finally:
        _close(dialog, qapp)


def test_a_plain_app_font_without_the_sheet_scales_the_gap(window, qapp):
    """The rule reads the font, not the sheet: app font only, 26 -> 13 px."""
    base = _style_gap(qapp)
    qapp.setStyleSheet('')
    big = QFont(qapp.font())
    big.setPixelSize(26)
    qapp.setFont(big)
    _settle(qapp)
    dialog = _dialog(window, qapp)
    try:
        assert dialog.fontInfo().pixelSize() == 26
        assert _gaps(dialog)['Construction'] == _want(dialog, base) > base
        small = QFont(qapp.font())
        small.setPixelSize(13)
        qapp.setFont(small)
        _settle(qapp)
        assert dialog.fontInfo().pixelSize() == 13
        assert _gaps(dialog)['Construction'] == base
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('font_spec', SIZES)
def test_every_kind_name_fits_its_combo(window, qapp, font_spec):
    """F1 guard: the Kind combo shows each kind in full (no elision)."""
    _chrome(qapp, font_spec)
    for kind in KINDS:
        dialog = _dialog(window, qapp, kind)
        try:
            combo = dialog._kind
            opt = QStyleOptionComboBox()
            combo.initStyleOption(opt)
            field = combo.style().subControlRect(
                QStyle.ComplexControl.CC_ComboBox, opt,
                QStyle.SubControl.SC_ComboBoxEditField, combo)
            need = QFontMetrics(combo.font()).horizontalAdvance(
                combo.currentText())
            assert combo.currentText() == KIND_TITLES[kind]
            assert field.width() >= need, (kind, field.width(), need)
        finally:
            _close(dialog, qapp)
