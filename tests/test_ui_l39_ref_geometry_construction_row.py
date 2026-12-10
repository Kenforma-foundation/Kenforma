"""Reference Geometry: the Construction label goes with its combo.

Coordinate System and both plane kinds have no construction forms, so the
dialog hides the Construction combo. The label stayed, showing a caption
with no field beside it (UXC #4128 NIT). The whole row now hides and comes
back with the combo, also on a live kind change.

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
    QApplication, QFormLayout, QStyle, QStyleOptionComboBox,
)

from kenforma.ui.ref_geometry_emit import (                   # noqa: E402
    KIND_AXIS, KIND_CSYS, KIND_PLANE_CURVE, KIND_PLANE_POINTS, KIND_POINT,
    KIND_TITLES,
)

SIZES = ('13px', '14pt', '26px')
WITH_FORMS = (KIND_AXIS, KIND_POINT)
NO_FORMS = (KIND_CSYS, KIND_PLANE_POINTS, KIND_PLANE_CURVE)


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
        lambda self: QSettings(str(tmp_path / 'l39_ref_construction.ini'),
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
    qapp.processEvents()
    qapp.processEvents()


def _dialog(window, qapp, kind):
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


def _construction(dialog):
    label = dialog._form_layout.labelForField(dialog._form)
    assert label is not None and label.text() == 'Construction'
    return label


def _row_state(dialog):
    """(label shown, combo shown)."""
    label = _construction(dialog)
    return (label.isVisible(), dialog._form.isVisible())


def _shown_labels(dialog):
    """Shown row labels with text, top to bottom."""
    form = dialog._form_layout
    out = []
    for row in range(form.rowCount()):
        item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
        label = item.widget() if item is not None else None
        if label is not None and label.isVisible() and label.text():
            out.append(label)
    return sorted(out, key=lambda w: w.y())


def _set_kind(dialog, qapp, kind):
    dialog._kind.setCurrentIndex(dialog._kind.findData(kind))
    _settle(qapp)


@pytest.mark.parametrize('font_spec', SIZES)
@pytest.mark.parametrize('kind', NO_FORMS)
def test_a_kind_without_forms_hides_the_construction_label(
        qapp, window, kind, font_spec):
    _chrome(qapp, font_spec)
    dialog = _dialog(window, qapp, kind)
    try:
        assert _row_state(dialog) == (False, False)
        # The next shown row starts right under Kind: no empty caption row.
        kind_label, below = _shown_labels(dialog)[:2]
        assert kind_label.text() == 'Kind'
        assert below.text() != 'Construction'
        gap = below.y() - (kind_label.y() + kind_label.height())
        assert gap <= max(dialog._form_layout.verticalSpacing(), 0) + 12
        # The narrower dialog still fits every Kind title in its combo.
        combo = dialog._kind
        opt = QStyleOptionComboBox()
        combo.initStyleOption(opt)
        field = combo.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt,
            QStyle.SubControl.SC_ComboBoxEditField, combo)
        metrics = QFontMetrics(combo.font())
        assert field.width() >= max(
            metrics.horizontalAdvance(combo.itemText(i))
            for i in range(combo.count()))
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('font_spec', SIZES)
@pytest.mark.parametrize('kind', WITH_FORMS)
def test_a_kind_with_forms_keeps_the_label_beside_its_combo(
        qapp, window, kind, font_spec):
    _chrome(qapp, font_spec)
    dialog = _dialog(window, qapp, kind)
    try:
        assert _row_state(dialog) == (True, True)
        label = _construction(dialog)
        assert abs(label.geometry().center().y()
                   - dialog._form.geometry().center().y()) <= 2
        assert dialog._form.count() > 0
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('font_spec', SIZES)
def test_a_live_kind_change_hides_and_restores_the_row(
        qapp, window, font_spec):
    _chrome(qapp, font_spec)
    dialog = _dialog(window, qapp, KIND_AXIS)
    try:
        assert _row_state(dialog) == (True, True)
        axis_forms = dialog._form.count()
        for kind in NO_FORMS:
            _set_kind(dialog, qapp, kind)
            assert _row_state(dialog) == (False, False), kind
        _set_kind(dialog, qapp, KIND_POINT)
        assert _row_state(dialog) == (True, True)
        _set_kind(dialog, qapp, KIND_AXIS)
        assert _row_state(dialog) == (True, True)
        assert dialog._form.count() == axis_forms
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('font_spec', SIZES)
def test_a_live_kind_walk_fits_the_dialog_to_each_kind(
        qapp, window, font_spec):
    # The dialog grows for Axis / Point and must shrink back for the
    # form-less kinds, not keep the largest size seen (#4136 FU).
    _chrome(qapp, font_spec)
    dialog = _dialog(window, qapp, KIND_AXIS)
    try:
        opened = dialog.size()
        assert opened == dialog.sizeHint()
        for kind in NO_FORMS + (KIND_POINT, KIND_AXIS):
            _set_kind(dialog, qapp, kind)
            assert dialog.size() == dialog.sizeHint(), kind
        assert dialog.size() == opened
        # The Construction combo rebuilds the pick rows the same way.
        for i in range(dialog._form.count()):
            dialog._form.setCurrentIndex(i)
            _settle(qapp)
            assert dialog.size() == dialog.sizeHint(), i
    finally:
        _close(dialog, qapp)
