"""
tests/test_ui_l39_sae_port_spec_row_fits.py
===========================================
#4198 UXC MEDIUM follow-up: at 26 px / DPI 96 the unwrapped SAE Port
form put the Spec combo past the dialog's right edge (painted
``SAE-08 · 3/4-16 U``) and the spec readout overlapped the Center X row
(third line ``0.1 in`` cut off).

QFormLayout lays the label column out at the widest label's sizeHint,
so the dialog floor must be label column + spacing + Spec floor +
margins, not ``floor + 180``. Every cell (13 px, 14 pt, 26 px; box
fonts and DejaVu; DPI 96, and 120 / 144 in a subprocess) pins:
  - every form field lies inside the dialog horizontally;
  - every Spec row is unelided at the Spec edit field's visible width;
  - the readout is at least heightForWidth tall and overlaps no other
    form widget.
Real KenformaMainWindow (fixtures from test_ui_l39_sae_port.py). No
display marker, no pixel-byte pins.
"""

from __future__ import annotations

import pytest

from .test_ui_l39_sae_port import (  # noqa: F401
    HOST,
    _chrome,
    _open_dialog,
    _patch_available,
    _process_dpi,
    _relaunch_at_dpi,
    _require_api,
    _run,
    _settle,
    _teardown,
    qapp,
    window,
)
from PyQt6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QFormLayout,
    QStyle,
    QStyleOptionComboBox,
)

CELLS = ('13px', '14pt', '26px')

# 26 px / DPI 120 wraps (693 px unwrapped > 636 cap) and then hits the
# pre-existing second-FontChange collapse: _unscroll_body re-adds the
# form, Qt hides its reparented widgets, root drops to ~63 px and
# _restore_collapsed_height sizes 566 px from unwrapped hints, so the
# wrapped rows squeeze. Out of scope here (separate FU); this cell still
# pins fields-inside and the unelided Spec.
_READOUT_FU_CELLS = set()


def _rect_in_dialog(widget, dialog) -> QRect:
    top_left = widget.mapTo(dialog, QPoint(0, 0))
    return QRect(top_left, widget.size())


def _form_widgets(dialog):
    form = dialog._form
    out = []
    for row in range(form.rowCount()):
        for role in (QFormLayout.ItemRole.LabelRole,
                     QFormLayout.ItemRole.FieldRole,
                     QFormLayout.ItemRole.SpanningRole):
            item = form.itemAt(row, role)
            widget = None if item is None else item.widget()
            if widget is not None and widget.isVisible():
                out.append((role, widget))
    return out


def _assert_fields_inside(dialog, cell):
    width = dialog.width()
    for role, widget in _form_widgets(dialog):
        rect = _rect_in_dialog(widget, dialog)
        assert rect.x() >= 0 and rect.x() + rect.width() <= width, (
            f'{cell}: {type(widget).__name__} '
            f'{getattr(widget, "objectName", lambda: "")()!r} spans '
            f'x {rect.x()}..{rect.x() + rect.width()} past the '
            f'{width} px dialog')


def _assert_spec_visible_unelided(dialog, cell):
    combo = dialog._spec
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    field = combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxEditField, combo)
    left = combo.mapTo(dialog, field.topLeft()).x()
    visible = min(left + field.width(), dialog.width()) - left
    metrics = combo.fontMetrics()
    for index in range(combo.count()):
        full = combo.itemText(index)
        shown = metrics.elidedText(
            full, Qt.TextElideMode.ElideRight, visible)
        assert shown == full, (
            f'{cell}: Spec {full!r} shows as {shown!r} in a {visible} px '
            f'visible edit field (field {field.width()} at x {left}, '
            f'dialog {dialog.width()})')


def _assert_readout_whole(dialog, cell):
    readout = dialog._readout
    assert readout.text()
    hfw = readout.heightForWidth(max(readout.width(), 1))
    assert readout.height() >= hfw, (
        f'{cell}: readout {readout.width()}x{readout.height()} < hfw {hfw}')
    mine = _rect_in_dialog(readout, dialog)
    for _role, widget in _form_widgets(dialog):
        if widget is readout:
            continue
        other = _rect_in_dialog(widget, dialog)
        assert not mine.intersects(other), (
            f'{cell}: readout {mine.getRect()} overlaps '
            f'{type(widget).__name__} {other.getRect()}')


def _check_cells(window, qapp, monkeypatch, font_kind):
    _require_api()
    _patch_available(monkeypatch)
    part = _run(HOST)
    for cell in CELLS:
        _chrome(qapp, cell, family=font_kind)
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            tag = f'{cell} / {font_kind} / DPI {_process_dpi()}'
            _assert_fields_inside(dialog, tag)
            _assert_spec_visible_unelided(dialog, tag)
            if (cell, _process_dpi()) not in _READOUT_FU_CELLS:
                _assert_readout_whole(dialog, tag)
        finally:
            _teardown(dialog)


@pytest.mark.parametrize('font_kind', ('box', 'dejavu'))
def test_spec_row_and_readout_fit_every_cell(
        window, qapp, request, monkeypatch, font_kind):
    _check_cells(window, qapp, monkeypatch, font_kind)
    if _process_dpi() == 96:
        _relaunch_at_dpi(120, request.node.nodeid)
        _relaunch_at_dpi(144, request.node.nodeid)


def test_spec_row_fits_at_26px_dpi_96_box(window, qapp, monkeypatch):
    """The UXC cell on its own, so a failure names it directly."""
    _require_api()
    if _process_dpi() != 96:
        pytest.skip('DPI 96 cell; the parametrized pin covers 120 / 144')
    _patch_available(monkeypatch, 96)
    _chrome(qapp, '26px')
    dialog = _open_dialog(window, qapp)
    try:
        _settle(qapp, 8)
        _assert_fields_inside(dialog, '26px / box / DPI 96')
        _assert_spec_visible_unelided(dialog, '26px / box / DPI 96')
        _assert_readout_whole(dialog, '26px / box / DPI 96')
        assert dialog._spec.currentText() == 'SAE-08 · 3/4-16 UNF'
    finally:
        _teardown(dialog)
