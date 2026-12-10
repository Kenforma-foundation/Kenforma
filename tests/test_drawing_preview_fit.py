"""The sheet fills the preview canvas on open and on resize.

On main ``fb2f245c`` the Drawing tab fitted the sheet while the view
was still its pre-layout size. Offscreen that viewport is 98×28, so a
B sheet (431.8×279.4 mm, the coffee mug) was scaled to 43×28 px and
then stayed there, centred, after the canvas grew. These tests
open every ``drawings/*.kendraw`` at 1200×800 and require the sheet to
cover the canvas.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QPoint, QPointF, Qt                     # noqa: E402
from PyQt6.QtGui import QColor, QImage, QWheelEvent             # noqa: E402
from PyQt6.QtWidgets import QApplication                        # noqa: E402

from kenforma.ui.drawing_preview import (                     # noqa: E402
    ONE_TO_ONE_TOOLTIP, DrawingPreviewPanel, screen_dots_per_inch,
)
from kenforma.ui.drawing_preview_controller import (            # noqa: E402
    DrawingRenderResult,
)

pytestmark = pytest.mark.display

_DRAWINGS = Path(__file__).resolve().parents[1] / 'drawings'
_CANVAS = (1200, 800)
#: White sheet pixels, not the dark canvas (#11111b).
_SHEET = 200


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _drawing_from(path: Path):
    """The ``Drawing`` a ``.kendraw`` built, even if a later line raised.

    HLR is not available here, and a few files raise while attaching a
    dimension. The ``Drawing`` (and therefore the sheet size) is
    assigned before that. The preview fits the sheet rectangle, which
    does not need the projection.
    """
    from kenforma.config import searching_from

    namespace = {'__name__': '__main__', '__file__': str(path)}
    source = path.read_text(encoding='utf-8')
    try:
        with searching_from(path):
            exec(compile(source, str(path), 'exec'), namespace)  # noqa: S102
    except Exception:
        pass
    drawing = namespace.get('__drawing__') or namespace.get('d')
    assert drawing is not None, f'{path.name} did not define a Drawing'
    assert float(drawing.sheet.width_mm) > 0
    assert float(drawing.sheet.height_mm) > 0
    return drawing


def _sheet_svg(drawing) -> str:
    """The sheet rectangle in the same millimetre SVG the backend writes."""
    from kenforma.drawing.backend.svg import SVGBackend

    backend = SVGBackend()
    backend.begin_drawing(drawing, Path('sheet.svg'))
    backend.render_sheet(drawing.sheet)
    backend._lines.append('  </g>')
    backend._lines.append('</svg>')
    return '\n'.join(backend._lines) + '\n'


def _result_for(path: Path) -> DrawingRenderResult:
    drawing = _drawing_from(path)
    return DrawingRenderResult(
        ok=True, svg_text=_sheet_svg(drawing), drawing=drawing,
    )


def _sheet_in_view(panel):
    item = panel._item
    view = panel._view
    rect = view.mapFromScene(item.sceneBoundingRect()).boundingRect()
    return rect, view.viewport().rect()


def _open(panel, path: Path):
    panel.show_result(_result_for(path), kendraw_path=path)
    panel.resize(*_CANVAS)
    panel.show()
    QApplication.processEvents()
    return panel


def _assert_covers(panel, path: Path):
    sheet, viewport = _sheet_in_view(panel)
    assert viewport.width() > 200 and viewport.height() > 200, (
        path.name, viewport)
    assert sheet.width() <= viewport.width() + 1, (path.name, sheet, viewport)
    assert sheet.height() <= viewport.height() + 1, (path.name, sheet, viewport)
    assert sheet.left() >= -1 and sheet.top() >= -1
    assert sheet.right() <= viewport.width() + 1
    assert sheet.bottom() <= viewport.height() + 1
    cover = max(
        sheet.width() / viewport.width(),
        sheet.height() / viewport.height(),
    )
    assert cover >= 0.80, (path.name, sheet, viewport, cover)
    return sheet, viewport


def _white_bounds(image: QImage):
    width, height = image.width(), image.height()
    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        for x in range(width):
            color = image.pixelColor(x, y)
            if (color.red() < _SHEET or color.green() < _SHEET
                    or color.blue() < _SHEET):
                continue
            min_x = min(min_x, x)
            min_y = min(min_y, y)
            max_x = max(max_x, x)
            max_y = max(max_y, y)
    assert max_x >= 0, 'no sheet-white pixels'
    return min_x, min_y, max_x - min_x + 1, max_y - min_y + 1


def test_every_drawing_sheet_fits_a_1200x800_canvas(qapp):
    paths = sorted(_DRAWINGS.glob('*.kendraw'))
    assert len(paths) >= 9, paths
    for path in paths:
        panel = DrawingPreviewPanel()
        try:
            _open(panel, path)
            sheet, viewport = _assert_covers(panel, path)
            assert viewport.width() >= 1000, (path.name, sheet, viewport)
        finally:
            panel.deleteLater()
            QApplication.processEvents()


def test_coffee_mug_pixels_span_the_canvas(qapp):
    """A grab of the viewport, not only the mapped scene rect."""
    path = _DRAWINGS / 'coffee_mug.kendraw'
    panel = DrawingPreviewPanel()
    try:
        _open(panel, path)
        _assert_covers(panel, path)
        viewport = panel._view.viewport()
        image = QImage(viewport.size(), QImage.Format.Format_RGB32)
        image.fill(QColor('#11111b'))
        viewport.render(image)
        x, y, width, height = _white_bounds(image)
        assert width <= image.width() and height <= image.height()
        cover = max(width / image.width(), height / image.height())
        assert cover >= 0.80, (x, y, width, height, image.size(), cover)
    finally:
        panel.deleteLater()


def test_a_resize_refits_until_the_user_zooms(qapp):
    path = _DRAWINGS / 'coffee_mug.kendraw'
    panel = DrawingPreviewPanel()
    try:
        _open(panel, path)
        _assert_covers(panel, path)
        panel.resize(900, 600)
        QApplication.processEvents()
        _assert_covers(panel, path)

        before = panel._view.transform().m11()
        panel._view.wheelEvent(QWheelEvent(
            QPointF(20, 20), QPointF(20, 20), QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        ))
        zoomed = panel._view.transform().m11()
        assert zoomed > before
        panel.resize(1100, 700)
        QApplication.processEvents()
        assert panel._view.transform().m11() == pytest.approx(zoomed)
    finally:
        panel.deleteLater()


def test_opening_a_second_drawing_refits_the_canvas(qapp):
    """A zoom on the first sheet must not stick when another .kendraw opens."""
    first = _DRAWINGS / 'coffee_mug.kendraw'
    second = next(
        path for path in sorted(_DRAWINGS.glob('*.kendraw'))
        if path != first
    )
    panel = DrawingPreviewPanel()
    try:
        _open(panel, first)
        _assert_covers(panel, first)
        before = panel._view.transform().m11()
        panel._view.wheelEvent(QWheelEvent(
            QPointF(20, 20), QPointF(20, 20), QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        ))
        assert panel._view._user_framed is True
        assert panel._view.transform().m11() > before
        _open(panel, second)
        assert panel._view._user_framed is False
        _assert_covers(panel, second)
    finally:
        panel.deleteLater()


def test_one_to_one_then_fit_restores_the_fitted_rect(qapp):
    path = _DRAWINGS / 'coffee_mug.kendraw'
    panel = DrawingPreviewPanel()
    try:
        _open(panel, path)
        fitted, _viewport = _assert_covers(panel, path)
        drawing = panel.result.drawing
        sheet_w = float(drawing.sheet.width_mm)
        sheet_h = float(drawing.sheet.height_mm)

        panel.reset_zoom()
        scale = panel._view.transform().m11()
        assert scale == pytest.approx(panel._view.one_to_one_scale())
        assert panel._view.zoom_percent == 100
        screen = panel._view.screen() or qapp.primaryScreen()
        px_per_mm = screen_dots_per_inch(screen) / 25.4
        assert panel._one_to_one_btn.toolTip() == (
            'Actual size: 1 mm on the sheet equals 1 mm on screen'
        )
        assert panel._one_to_one_btn.toolTip() == ONE_TO_ONE_TOOLTIP
        shown, _vp = _sheet_in_view(panel)
        assert shown.width() / px_per_mm == pytest.approx(sheet_w, rel=0.02)
        assert shown.height() / px_per_mm == pytest.approx(sheet_h, rel=0.02)

        panel.fit_to_window()
        again, _vp = _assert_covers(panel, path)
        assert again.width() == pytest.approx(fitted.width(), abs=2)
        assert again.height() == pytest.approx(fitted.height(), abs=2)

        panel.reset_zoom()
        panel.resize(1000, 700)
        QApplication.processEvents()
        # 1:1 is a manual frame. A resize must not silently fit.
        assert panel._view.transform().m11() == pytest.approx(scale)
        panel.fit_to_window()
        _assert_covers(panel, path)
    finally:
        panel.deleteLater()


def test_a_pan_stops_the_resize_refit(qapp):
    from PyQt6.QtTest import QTest

    path = _DRAWINGS / 'coffee_mug.kendraw'
    panel = DrawingPreviewPanel()
    try:
        _open(panel, path)
        view = panel._view
        view.scale(2, 2)
        view._user_framed = False
        held = view.transform().m11()
        viewport = view.viewport()
        QTest.mousePress(
            viewport, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, QPoint(500, 300))
        QTest.mouseMove(viewport, QPoint(200, 120))
        QTest.mouseRelease(
            viewport, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, QPoint(200, 120))
        assert view._user_framed
        panel.resize(1000, 700)
        QApplication.processEvents()
        assert view.transform().m11() == pytest.approx(held)
    finally:
        panel.deleteLater()


def test_without_the_resize_fit_the_sheet_stays_a_stamp(qapp):
    """Negative control for the coverage test.

    ``show_result`` still fits immediately. On an unshown panel the
    view's viewport is 98×28, and the B sheet maps to 43×28 px
    (measured offscreen; Andrew's laptop showed roughly 20×12, the
    same stamp). Setting ``_user_framed`` is what the old
    ``resizeEvent`` did in effect: it left that transform alone. The
    coverage test fails on this rect.
    """
    path = _DRAWINGS / 'coffee_mug.kendraw'
    panel = DrawingPreviewPanel()
    try:
        panel.show_result(_result_for(path), kendraw_path=path)
        stale, tiny = _sheet_in_view(panel)
        assert tiny.width() < 120 and tiny.height() < 40, tiny
        assert stale.width() < 80 and stale.height() < 50, (stale, tiny)
        panel._view._user_framed = True
        panel.resize(*_CANVAS)
        panel.show()
        QApplication.processEvents()
        stamp, canvas = _sheet_in_view(panel)
        assert canvas.width() >= 1000, canvas
        assert stamp.width() == pytest.approx(stale.width(), abs=2)
        assert stamp.height() == pytest.approx(stale.height(), abs=2)
        cover = max(stamp.width() / canvas.width(),
                    stamp.height() / canvas.height())
        assert cover < 0.20, (stamp, canvas, cover)
    finally:
        panel.deleteLater()
