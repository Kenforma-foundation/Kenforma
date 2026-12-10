"""
tests/test_ui_view_drag_wiring.py
=================================
U1 item 6 as the running app performs it: a press and a drag on the
drawing preview, and the ``.kendraw`` the editor ends up holding.

Qt6 required, so this file carries the ``display`` marker. The decisions
— which view, what text — are tested without Qt in
``tests/test_ui_view_drag.py``; this file covers the wiring, because
that is where the mate feature lost a day twice. Both of its bugs were a
connection nobody made and a type nobody shared, and both passed every
test that stopped at the module boundary.

The scale conversion is the one this file exists for. The sheet SVG is
emitted with ``viewBox="0 0 431.8 279.4"`` and ``width="431.8mm"``, and
``QSvgRenderer`` reports the *pixel* size — about 1632 — so an item
coordinate taken for a millimetre is out by a factor of 3.78 and every
grab lands in the lower-left corner. Nothing but a real renderer on a
real sheet catches that, which is why the SVG below is the shape the
backend actually writes rather than a convenient square.

No OpenCASCADE: the views are placed from bboxes handed over directly,
the way a rendered view carries its own.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.drawing_preview import DrawingPreviewPanel  # noqa: E402
from kenforma.ui.drawing_preview_controller import (         # noqa: E402
    DrawingRenderResult,
)
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.view_drag import item_from_sheet            # noqa: E402
from ._ui_window import closing

pytestmark = pytest.mark.display

SHEET_W_MM = 431.8          # B size, the sheet bracket.kendraw uses
SHEET_H_MM = 279.4

SHEET_SVG = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<svg xmlns="http://www.w3.org/2000/svg" '
    f'width="{SHEET_W_MM}mm" height="{SHEET_H_MM}mm" '
    f'viewBox="0 0 {SHEET_W_MM} {SHEET_H_MM}">'
    '<title>test sheet</title>'
    f'<g transform="translate(0,{SHEET_H_MM}) scale(1,-1)">'
    f'<rect x="0" y="0" width="{SHEET_W_MM}" height="{SHEET_H_MM}" '
    'fill="none" stroke="#000" stroke-width="0.5"/>'
    '</g></svg>'
)

KENDRAW = '''\
from kenforma.drawing import Drawing, OrthographicView, Sheet

d = Drawing(sheet=Sheet.B())
part = d.load_part(__file__, '../examples/bracket.kenforma')

top = d.view(OrthographicView(
    part       = part,
    projection = 'top',
    pos        = (216, 180),
))
'''


# ── Fakes ─────────────────────────────────────────────────────────────────────

class FakeView:
    """A view that already knows its own projected extent.

    ``_hidden_line_data.bbox`` is what a rendered ``OrthographicView``
    carries, so ``view_boxes`` reads it and never asks OpenCASCADE for
    anything.
    """

    def __init__(self, pos, bbox, projection='top'):
        self.pos = pos
        self.projection = projection
        self.effective_scale = 1.0
        self.part = None
        self._hidden_line_data = SimpleNamespace(bbox=bbox)


def fake_drawing(*views):
    return SimpleNamespace(
        sheet=SimpleNamespace(width_mm=SHEET_W_MM, height_mm=SHEET_H_MM),
        views=list(views))


def rendered(drawing):
    return DrawingRenderResult(ok=True, svg_text=SHEET_SVG, drawing=drawing)


BRACKET_TOP = FakeView((216.0, 180.0), (-76.2, -50.8, 76.2, 50.8))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = DrawingPreviewPanel()
    p.resize(900, 600)
    yield p
    p.close()


def press_move_release(view, from_scene, to_scene):
    """Drive one drag through the widget's own handlers."""
    def event(kind, scene_point, button):
        local = QPointF(view.mapFromScene(scene_point))
        return QMouseEvent(kind, local, view.viewport().mapToGlobal(local),
                           button, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier)

    view.mousePressEvent(event(QEvent.Type.MouseButtonPress, from_scene,
                               Qt.MouseButton.LeftButton))
    view.mouseMoveEvent(event(QEvent.Type.MouseMove, to_scene,
                              Qt.MouseButton.NoButton))
    view.mouseReleaseEvent(event(QEvent.Type.MouseButtonRelease, to_scene,
                                 Qt.MouseButton.LeftButton))


def scene_at(panel, x_mm, y_mm):
    """A sheet point as a scene point, through the panel's own item."""
    rect = panel._item.boundingRect()
    x, y = item_from_sheet((x_mm, y_mm), (rect.width(), rect.height()),
                           (SHEET_W_MM, SHEET_H_MM))
    return QPointF(x, y)


def showing(panel, *views):
    """Render a sheet and put the canvas at 1:1 before dragging on it.

    Qt hands a widget integer pixels, so the finest a drag can be is one
    pixel of whatever zoom is showing — at Fit on a B-size sheet in a
    small pane that is around half a millimetre, and in an unshown test
    widget it is several. That is a property of the input, not of the
    conversion, so these tests take the zoom out of the measurement
    rather than loosening what they assert. ``MIN_DRAG_MM`` is the
    matching guard in the widget: a wobble smaller than a millimetre
    never writes.
    """
    panel.show_result(rendered(fake_drawing(*views)))
    panel.reset_zoom()
    return panel


# ── The sheet's own units are not millimetres ────────────────────────────────

def test_the_rendered_item_is_not_measured_in_millimetres(panel):
    """The premise of every conversion below. If this ever becomes
    false the conversions are harmless, but the test that would have
    caught a missing one is gone, so it is asserted rather than assumed."""
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    assert panel._item is not None
    assert panel._item.boundingRect().width() != pytest.approx(SHEET_W_MM,
                                                               abs=1.0)


def test_a_sheet_point_round_trips_through_the_item(panel):
    from kenforma.ui.view_drag import sheet_from_item
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    rect = panel._item.boundingRect()
    point = scene_at(panel, 216.0, 180.0)
    back = sheet_from_item((point.x(), point.y()),
                           (rect.width(), rect.height()),
                           (SHEET_W_MM, SHEET_H_MM))
    assert back == pytest.approx((216.0, 180.0), abs=0.1)


# ── The panel knows where the views are ───────────────────────────────────────

def test_a_render_carrying_its_drawing_places_the_views(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    box, = panel._view._boxes
    assert box.centre == pytest.approx((216.0, 180.0))
    assert box.exact is True


def test_a_render_with_no_drawing_behind_it_places_none(panel):
    """The move button must not offer a gesture that cannot work."""
    panel.show_result(DrawingRenderResult(ok=True, svg_text=SHEET_SVG))
    assert panel._view._boxes == []
    assert panel._move_btn.isEnabled() is False


def test_the_move_button_is_enabled_once_there_is_a_view(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    assert panel._move_btn.isEnabled() is True


def test_clearing_the_panel_forgets_the_views(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel.clear()
    assert panel._view._boxes == []


# ── The gesture ───────────────────────────────────────────────────────────────

def test_the_mode_is_off_until_it_is_turned_on(panel):
    """The same drag pans the sheet, so this must never be a modifier."""
    showing(panel, BRACKET_TOP)
    assert panel.move_mode is False

    moved = []
    panel.view_moved.connect(lambda *a: moved.append(a))
    press_move_release(panel._view, scene_at(panel, 216, 180),
                       scene_at(panel, 260, 180))
    assert moved == []


def test_dragging_a_view_reports_its_new_position_in_sheet_millimetres(panel):
    showing(panel, BRACKET_TOP)
    panel.set_move_mode(True)

    moved = []
    panel.view_moved.connect(lambda *a: moved.append(a))
    press_move_release(panel._view, scene_at(panel, 216, 180),
                       scene_at(panel, 256, 200))

    assert len(moved) == 1
    index, x_mm, y_mm = moved[0]
    assert index == 0
    assert (x_mm, y_mm) == pytest.approx((256.0, 200.0), abs=1.0)


def test_the_drag_reports_where_the_view_lands_not_where_the_mouse_is(panel):
    """Grabbing a view by its corner and dropping must move the view by
    the drag, not centre it under the pointer."""
    showing(panel, BRACKET_TOP)
    panel.set_move_mode(True)

    moved = []
    panel.view_moved.connect(lambda *a: moved.append(a))
    press_move_release(panel._view, scene_at(panel, 150, 150),
                       scene_at(panel, 190, 150))

    _, x_mm, y_mm = moved[0]
    assert (x_mm, y_mm) == pytest.approx((256.0, 180.0), abs=1.0)


def test_a_click_that_wobbled_writes_nothing(panel):
    showing(panel, BRACKET_TOP)
    panel.set_move_mode(True)

    moved = []
    panel.view_moved.connect(lambda *a: moved.append(a))
    press_move_release(panel._view, scene_at(panel, 216, 180),
                       scene_at(panel, 216.4, 180.2))
    assert moved == []


def test_a_press_that_misses_every_view_writes_nothing(panel):
    showing(panel, BRACKET_TOP)
    panel.set_move_mode(True)

    moved = []
    panel.view_moved.connect(lambda *a: moved.append(a))
    press_move_release(panel._view, scene_at(panel, 20, 20),
                       scene_at(panel, 80, 60))
    assert moved == []


def test_the_smaller_of_two_overlapping_views_is_the_one_that_moves(panel):
    detail = FakeView((216.0, 180.0), (-10.0, -10.0, 10.0, 10.0),
                      projection='front')
    showing(panel, BRACKET_TOP, detail)
    panel.set_move_mode(True)

    moved = []
    panel.view_moved.connect(lambda *a: moved.append(a))
    press_move_release(panel._view, scene_at(panel, 216, 180),
                       scene_at(panel, 256, 180))
    assert moved[0][0] == 1


def test_the_ghost_is_gone_before_the_signal_goes_out(panel):
    """The panel draws nothing that outlives the drag: what the user
    ends up looking at is the re-render of the edited file."""
    showing(panel, BRACKET_TOP)
    panel.set_move_mode(True)

    seen = []
    panel.view_moved.connect(
        lambda *a: seen.append(panel._view._ghost))
    press_move_release(panel._view, scene_at(panel, 216, 180),
                       scene_at(panel, 256, 180))
    assert seen == [None]


def test_turning_the_mode_off_mid_drag_drops_it(panel):
    showing(panel, BRACKET_TOP)
    panel.set_move_mode(True)
    view = panel._view

    def event(kind, scene_point, button):
        local = QPointF(view.mapFromScene(scene_point))
        return QMouseEvent(kind, local, view.viewport().mapToGlobal(local),
                           button, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier)

    view.mousePressEvent(event(QEvent.Type.MouseButtonPress,
                               scene_at(panel, 216, 180),
                               Qt.MouseButton.LeftButton))
    assert view._ghost is not None
    panel.set_move_mode(False)
    assert view._ghost is None


# ── All the way into the editor ───────────────────────────────────────────────

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    w = KenformaMainWindow()
    path = tmp_path / 'bracket.kendraw'
    path.write_text(KENDRAW, encoding='utf-8')
    w._file_path = path
    w._editor.setText(KENDRAW)
    w._view_drag_panel = SimpleNamespace(
        result=rendered(fake_drawing(BRACKET_TOP)))
    w._ran = []
    monkeypatch.setattr(w, '_run_now', lambda: w._ran.append(True))
    yield w
    closing(w, destroy=True)


def test_a_moved_view_lands_in_the_editor_and_re_runs(window):
    window._on_view_moved(0, 256.0, 200.0)
    text = window._editor.text()
    assert 'TOP_POS = (256.0, 200.0)' in text
    assert 'pos        = TOP_POS,' in text
    assert window._dirty is True
    assert window._ran == [True]


def test_the_first_move_says_that_it_promoted_the_literal(window):
    said = []
    monkeypatched = window._statusbar.show_message
    window._statusbar.show_message = lambda m: (said.append(m),
                                                monkeypatched(m))
    window._on_view_moved(0, 256.0, 200.0)
    assert 'constant' in said[0]


def test_a_refusal_leaves_the_editor_alone(window):
    """Two views on the sheet, one in the file: nothing is rewritten."""
    window._view_drag_panel = SimpleNamespace(
        result=rendered(fake_drawing(BRACKET_TOP, BRACKET_TOP)))
    before = window._editor.text()
    window._on_view_moved(0, 256.0, 200.0)
    assert window._editor.text() == before
    assert window._ran == []


def test_the_panels_signal_reaches_the_editor_after_a_render(window):
    """The mate feature's own bug was a signal nobody connected, and
    every test up to the widget boundary passed anyway. So this one
    emits from the panel and looks in the editor: nothing in between is
    stubbed, and a missing connect() fails here and nowhere else."""
    panel = DrawingPreviewPanel()
    try:
        panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
        window._viewport._drawing_panel = panel
        window._view_drag_panel = None
        window._connect_view_dragging()
        assert window._view_drag_panel is panel

        panel.view_moved.emit(0, 256.0, 200.0)
        assert 'TOP_POS = (256.0, 200.0)' in window._editor.text()
    finally:
        panel.close()


def test_connecting_twice_does_not_write_the_move_twice(window):
    """Every render calls _connect_view_dragging; only the first one
    should connect, or one drag would edit the file twice."""
    panel = DrawingPreviewPanel()
    try:
        panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
        window._viewport._drawing_panel = panel
        window._view_drag_panel = None
        for _ in range(3):
            window._connect_view_dragging()

        panel.view_moved.emit(0, 256.0, 200.0)
        text = window._editor.text()
        assert text.count('TOP_POS = (256.0, 200.0)') == 1
        assert text.count('TOP_POS') == 2      # the constant and the call
    finally:
        panel.close()
