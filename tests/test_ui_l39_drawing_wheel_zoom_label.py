"""
tests/test_ui_l39_drawing_wheel_zoom_label.py
=============================================
The drawing preview's zoom percent follows a wheel zoom.

``DrawingPreviewPanel`` shows the sheet's zoom ("120%") beside Fit
sheet / 1:1. Fit, 1:1, zoom-to-view and a panel resize refresh it; the
canvas's ``wheelEvent`` scaled the view but left the label on the old
number until something else refreshed it. The wheel now refreshes the
label the same way. Step, clamp and anchor are unchanged.

Offscreen Qt (``QT_QPA_PLATFORM=offscreen``). No ``display`` marker:
hardware quick's pure-Python tier collects this file. Wheel events are
sent to the canvas viewport (no grab).

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
Z1     wheel does not refresh the label (main)         ``test_wheel_*_updates_the_label``
Z2     label refreshed before the scale                ``test_wheel_*_updates_the_label``
Z3     refresh also when the clamp refuses             ``test_clamped_wheel_leaves_label_and_scale``
=====  ==============================================  ==============================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QPoint, QPointF, Qt                  # noqa: E402
from PyQt6.QtGui import QWheelEvent                           # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.drawing_preview import DrawingPreviewPanel   # noqa: E402
from kenforma.ui.drawing_preview_controller import (          # noqa: E402
    DrawingRenderResult,
)


SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" '
    'viewBox="0 0 400 200">'
    '<rect x="10" y="10" width="380" height="180" fill="none" stroke="black"/>'
    '</svg>'
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = DrawingPreviewPanel()
    p.resize(600, 400)
    p.show_result(DrawingRenderResult(ok=True, svg_text=SVG, skips=[]))
    p.reset_zoom()
    yield p
    p.deleteLater()
    QApplication.processEvents()


def _wheel(panel, steps: int) -> None:
    vp = panel._view.viewport()
    pos = QPointF(vp.width() / 2, vp.height() / 2)
    event = QWheelEvent(
        pos, QPointF(vp.mapToGlobal(pos.toPoint())), QPoint(0, 0),
        QPoint(0, 120 * steps), Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(vp, event)


def test_wheel_in_updates_the_label(panel):
    assert panel._zoom_label.text() == '100%'
    _wheel(panel, 1)
    assert panel._view.zoom_percent == 115
    assert panel._zoom_label.text() == '115%'


def test_wheel_out_updates_the_label(panel):
    _wheel(panel, -1)
    assert panel._zoom_label.text() == f'{panel._view.zoom_percent}%'
    assert panel._zoom_label.text() == '87%'


def test_clamped_wheel_leaves_label_and_scale(panel):
    panel._view.resetTransform()
    panel._view.scale(19.0, 19.0)
    panel._refresh_zoom_label()
    before = (panel._zoom_label.text(), panel._view.transform().m11())
    panel._zoom_label.setText('sentinel')
    _wheel(panel, 1)
    assert panel._view.transform().m11() == pytest.approx(before[1])
    assert panel._zoom_label.text() == 'sentinel'


# A unit-pixel SVG (above) has one_to_one_scale 1.0, so a mutant that
# writes int(round(m11 * 100)) still shows "115%" / "87%". A millimetre
# sheet has a different base, and the label must still match Fit / 1:1.


class _Sheet:
    width_mm = 400.0
    height_mm = 200.0


class _Drawing:
    sheet = _Sheet()
    views: list = []


SVG_MM = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400mm" height="200mm" '
    'viewBox="0 0 400 200">'
    '<rect x="10" y="10" width="380" height="180" fill="none" stroke="black"/>'
    '</svg>'
)


@pytest.fixture
def mm_panel(qapp):
    p = DrawingPreviewPanel()
    p.resize(800, 500)
    p.show_result(DrawingRenderResult(
        ok=True, svg_text=SVG_MM, skips=[], drawing=_Drawing()))
    p.reset_zoom()
    yield p
    p.deleteLater()
    QApplication.processEvents()


def test_wheel_label_matches_one_to_one_and_fit_on_a_mm_sheet(mm_panel):
    """The visible % is the same string Fit / 1:1 would show at that scale.

    Decision 5: literal equality on the painted label, not a raw m11
    percentage. Item and sheet sizes are set so one_to_one_scale is not
    1.0 at any common DPI (otherwise raw m11*100 would also read 115%).
    """
    panel = mm_panel
    panel._view._item_size = (1000.0, 500.0)
    panel._view._sheet_size_mm = (400.0, 200.0)
    panel.reset_zoom()
    QApplication.processEvents()
    panel._one_to_one_btn.click()
    QApplication.processEvents()
    assert panel._zoom_label.text() == '100%'
    assert panel._view.one_to_one_scale() != pytest.approx(1.0)
    raw_at_100 = int(round(panel._view.transform().m11() * 100))
    assert raw_at_100 != 100

    _wheel(panel, 1)
    assert panel._zoom_label.text() == '115%'
    assert panel._view.zoom_percent == 115
    raw_after = int(round(panel._view.transform().m11() * 100))
    assert raw_after != 115
    assert panel._zoom_label.text() != f'{raw_after}%'

    # The same scale, refreshed the way 1:1 / Fit refresh the label.
    held = panel._view.transform().m11()
    panel.reset_zoom()
    QApplication.processEvents()
    factor = held / panel._view.transform().m11()
    panel._view.scale(factor, factor)
    panel._refresh_zoom_label()
    assert panel._zoom_label.text() == '115%'

    panel._fit_btn.click()
    QApplication.processEvents()
    assert panel._zoom_label.text() == f'{panel._view.zoom_percent}%'


def test_wheel_out_on_a_mm_sheet_shows_87_percent(mm_panel):
    mm_panel._view._item_size = (1000.0, 500.0)
    mm_panel._view._sheet_size_mm = (400.0, 200.0)
    mm_panel.reset_zoom()
    QApplication.processEvents()
    mm_panel._one_to_one_btn.click()
    QApplication.processEvents()
    _wheel(mm_panel, -1)
    assert mm_panel._zoom_label.text() == '87%'
    raw = int(round(mm_panel._view.transform().m11() * 100))
    assert mm_panel._zoom_label.text() != f'{raw}%'


def test_clamped_wheel_out_leaves_label_and_scale(panel):
    panel._view.resetTransform()
    panel._view.scale(0.055, 0.055)
    panel._refresh_zoom_label()
    before = panel._view.transform().m11()
    panel._zoom_label.setText('sentinel')
    _wheel(panel, -1)
    assert panel._view.transform().m11() == pytest.approx(before)
    assert panel._zoom_label.text() == 'sentinel'


def test_wheel_on_a_view_with_no_panel_does_not_raise(qapp):
    from kenforma.ui.drawing_preview import DrawingView
    view = DrawingView()
    try:
        pos = QPointF(10, 10)
        event = QWheelEvent(
            pos, pos, QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False)
        view.wheelEvent(event)
        assert view.transform().m11() == pytest.approx(1.15)
    finally:
        view.deleteLater()
        QApplication.processEvents()
