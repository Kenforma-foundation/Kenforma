"""
tests/test_ui_dimension_drag_wiring.py
======================================
U1 item 3 as the running app performs it: a press and a drag on a
dimension in the drawing preview, and what the window does with it.

Qt6 required, so this file carries the ``display`` marker. The decisions
— which dimension, what value, what text — are tested without Qt in
``tests/test_ui_dimension_drag.py``; this file covers the wiring, for
the same reason ``test_ui_view_drag_wiring.py`` does: the two bugs that
cost the mate feature a day were a connection nobody made and a type
nobody shared, and both passed every test that stopped at the module
boundary.

Two things here are not in the pure file and cannot be:

* the **sheet-to-item scale**. ``QSvgRenderer`` reports pixels, not
  millimetres, so an item coordinate taken for a millimetre is out by
  about 3.78 and every grab lands in the corner;
* the **file the edit lands in**. A dimension is written in the
  ``.kendraw`` and measures a part somewhere else, so the window has to
  find that part's source before it can trace anything — and then decide
  what to do when it is not the file the author is looking at.

No OpenCASCADE: the view hands over its own projected extent, the way a
rendered ``OrthographicView`` carries one.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.drawing.annotation import LinearDimension      # noqa: E402
from kenforma.ui.drawing_preview import DrawingPreviewPanel  # noqa: E402
from kenforma.ui.drawing_preview_controller import (         # noqa: E402
    DrawingRenderResult,
)
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.view_drag import item_from_sheet            # noqa: E402


SHEET_W_MM = 431.8          # B size, the sheet bracket.kendraw uses
SHEET_H_MM = 279.4

SHEET_SVG = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<svg xmlns="http://www.w3.org/2000/svg" '
    f'width="{SHEET_W_MM}mm" height="{SHEET_H_MM}mm" '
    f'viewBox="0 0 {SHEET_W_MM} {SHEET_H_MM}">'
    '<title>test sheet</title>'
    f'<rect x="0" y="0" width="{SHEET_W_MM}" height="{SHEET_H_MM}" '
    'fill="none" stroke="#000" stroke-width="0.5"/>'
    '</svg>'
)

PART_SOURCE = '''\
from kenforma.units import inch
from kenforma.part import Part

WIDTH = 6.0 * inch

part = Part(name='plate')
'''


# ── Fakes ─────────────────────────────────────────────────────────────────────

class FakeView:
    """A view that already knows its own projected extent.

    ``to_sheet`` and ``effective_scale`` are the whole contract a
    dimension needs — the real ``OrthographicView`` computes the first
    from ``pos``, ``effective_scale`` and its HLR bbox, and this
    reproduces that arithmetic rather than asking OpenCASCADE for a
    projection.
    """

    def __init__(self, pos=(216.0, 180.0), bbox=(-76.2, -50.8, 76.2, 50.8),
                 scale=1.0, projection='top', part=None):
        self.pos = pos
        self.projection = projection
        self.effective_scale = scale
        self.part = part
        self._hidden_line_data = SimpleNamespace(bbox=bbox)

    def to_sheet(self, point) -> tuple:
        xmin, ymin, xmax, ymax = self._hidden_line_data.bbox
        bx, by = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
        return ((point[0] - bx) * self.effective_scale + self.pos[0],
                (point[1] - by) * self.effective_scale + self.pos[1])


def point(view, x, y):
    """A ViewPoint, as far as an annotation is concerned."""
    return SimpleNamespace(view=view, resolve=lambda: (x, y))


def width_dimension(view, *, half=76.2, text_y=240.0) -> LinearDimension:
    """A horizontal dimension across the whole plate, 152.4 mm wide."""
    return LinearDimension(
        from_=point(view, -half, 0.0),
        to_=point(view, half, 0.0),
        pos=(216.0, text_y),
    )


def fake_drawing(view, *annotations, part=None, path=None):
    return SimpleNamespace(
        sheet=SimpleNamespace(width_mm=SHEET_W_MM, height_mm=SHEET_H_MM),
        views=[view],
        annotations=list(annotations),
        part_refs=[SimpleNamespace(part=part, path=path)] if path else [],
    )


def rendered(drawing):
    return DrawingRenderResult(ok=True, svg_text=SHEET_SVG, drawing=drawing)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def dialogs(monkeypatch):
    """Every modal this file can raise, answered instead of shown.

    Autouse and not optional. A modal blocks on the offscreen platform
    exactly as it does on a real display, so an untrapped one **hangs
    the suite** rather than failing a test — which is what happened the
    first time the part-file write asked its question. ``answer`` is
    what the user clicks; the default is No, matching the dialog's own
    default button, so a test that does not say otherwise is a test in
    which nothing was written.
    """
    from PyQt6.QtWidgets import QMessageBox

    class Trap:
        def __init__(self):
            self.asked = []
            self.answer = QMessageBox.StandardButton.No

        def question(self, *args, **kwargs):
            self.asked.append(args[2] if len(args) > 2 else '')
            return self.answer

    trap = Trap()
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(trap.question))
    return trap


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


def showing(panel, drawing):
    """Render a sheet and put the canvas at 1:1 before dragging on it.

    Qt hands a widget integer pixels, so the finest a drag can be is one
    pixel of whatever zoom is showing. Taking the zoom out of the
    measurement is what ``test_ui_view_drag_wiring`` does and for the
    same reason; ``MIN_DRAG_MM`` is the matching guard in the widget.
    """
    panel.show_result(rendered(drawing))
    panel.reset_zoom()
    return panel


# ── The panel knows where the dimensions are ──────────────────────────────────

def test_a_render_carrying_its_drawing_places_the_dimensions(panel):
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))
    assert panel._view.resizable_dimensions == 1


def test_an_annotation_that_is_not_a_dimension_is_not_one(panel):
    """The sheet also carries surface finishes, balloons and feature
    control frames. Only a length can be dragged into a new length."""
    view = FakeView()
    showing(panel, fake_drawing(view, SimpleNamespace(pos=(216.0, 240.0))))
    assert panel._view.resizable_dimensions == 0


def test_clearing_the_panel_forgets_them(panel):
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))
    panel.clear()
    assert panel._view.resizable_dimensions == 0


def test_the_edit_button_is_enabled_by_a_dimension_alone(panel):
    """A sheet whose views all came from standard_layout() has nothing
    to move and may still have something to resize."""
    view = FakeView()
    drawing = fake_drawing(view, width_dimension(view))
    drawing.views = []
    showing(panel, drawing)
    assert panel._move_btn.isEnabled()


# ── Dragging one ──────────────────────────────────────────────────────────────

def test_dragging_a_dimension_reports_the_model_length_it_asks_for(panel):
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))
    panel.set_move_mode(True)

    seen = []
    panel.dimension_resized.connect(lambda i, v: seen.append((i, v)))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 240.0),
                       scene_at(panel, 222.35, 240.0))

    assert len(seen) == 1
    index, value = seen[0]
    assert index == 0
    assert value == pytest.approx(158.75, abs=0.5)


def test_a_half_scale_view_asks_for_twice_the_drag(panel):
    """The number a dimension prints is a property of the part, so the
    view's scale is undone before the signal goes out — nothing
    downstream should have to know there was one."""
    view = FakeView(scale=0.5)
    showing(panel, fake_drawing(view, width_dimension(view)))
    panel.set_move_mode(True)

    seen = []
    panel.dimension_resized.connect(lambda i, v: seen.append(v))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 240.0),
                       scene_at(panel, 222.35, 240.0))

    assert seen and seen[0] == pytest.approx(152.4 + 2 * 6.35, abs=1.0)


def test_dragging_across_a_dimension_changes_nothing(panel):
    """Perpendicular is the move-the-label gesture, and not this one.
    The drag is long enough to pass MIN_DRAG_MM, so what stops it is the
    projection rather than the wobble guard."""
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))
    panel.set_move_mode(True)

    seen = []
    panel.dimension_resized.connect(lambda i, v: seen.append(v))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 240.0),
                       scene_at(panel, 216.0, 260.0))

    assert seen and seen[0] == pytest.approx(152.4, abs=0.5)


def test_a_click_that_wobbled_writes_nothing(panel):
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))
    panel.set_move_mode(True)

    seen = []
    panel.dimension_resized.connect(lambda i, v: seen.append(v))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 240.0),
                       scene_at(panel, 216.2, 240.0))
    assert seen == []


def test_the_mode_is_off_until_it_is_turned_on(panel):
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))

    seen = []
    panel.dimension_resized.connect(lambda i, v: seen.append(v))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 240.0),
                       scene_at(panel, 222.35, 240.0))
    assert seen == []


def test_a_dimension_is_grabbed_before_the_view_it_lies_across(panel):
    """The two targets overlap wherever a dimension is drawn over the
    geometry it measures, and the dimension is the tighter aim. Trying
    the view first would make those unreachable."""
    view = FakeView()
    over_the_view = width_dimension(view, text_y=180.0)
    showing(panel, fake_drawing(view, over_the_view))
    panel.set_move_mode(True)

    moved, resized = [], []
    panel.view_moved.connect(lambda *a: moved.append(a))
    panel.dimension_resized.connect(lambda *a: resized.append(a))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 180.0),
                       scene_at(panel, 226.0, 180.0))

    assert len(resized) == 1
    assert moved == []


def test_the_ghost_is_gone_before_the_signal_goes_out(panel):
    """A ghost still in the scene when the re-render arrives is a stray
    dashed line over the new sheet."""
    view = FakeView()
    showing(panel, fake_drawing(view, width_dimension(view)))
    panel.set_move_mode(True)

    ghosts = []
    panel.dimension_resized.connect(
        lambda *a: ghosts.append(panel._view._ghost))
    press_move_release(panel._view,
                       scene_at(panel, 216.0, 240.0),
                       scene_at(panel, 226.0, 240.0))
    assert ghosts == [None]


# ── What the window does with it ──────────────────────────────────────────────

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    w = KenformaMainWindow()
    monkeypatch.setattr(w, '_run_now', lambda: None)
    yield w
    closing(w, destroy=True)


@pytest.fixture
def part_file(tmp_path):
    path = tmp_path / 'plate.kenforma'
    path.write_text(PART_SOURCE, encoding='utf-8')
    return path


def loaded(window, part_file, *, editing):
    """Point the window at a sheet whose one dimension measures a part.

    ``editing`` is the file the editor is holding — the part itself, or
    the ``.kendraw``, which is the two cases that differ.
    """
    part = object()
    view = FakeView(part=part)
    drawing = fake_drawing(view, width_dimension(view),
                           part=part, path=part_file)
    window._view_drag_panel = SimpleNamespace(result=rendered(drawing))
    window._file_path = editing
    window._editor.setText(part_file.read_text(encoding='utf-8') if editing == part_file
                           else 'd = 1\n')
    return drawing


def test_a_drag_on_the_part_in_the_editor_rewrites_its_constant(
        window, part_file):
    loaded(window, part_file, editing=part_file)
    window._on_dimension_resized(0, 158.75)
    assert 'WIDTH = 6.25 * inch' in window._editor.text()
    assert window._dirty


# ── A part the editor is not holding ──────────────────────────────────────────
#
# Andrew's decision of 2026-09-09: the drag **may** write that file,
# after a confirmation naming the file and the line. #270 shipped this
# half as show-only, because a drag on one document silently rewriting a
# second one is not something a seat decides on its own.


def test_it_asks_before_writing_a_file_the_editor_is_not_holding(
        window, part_file, dialogs):
    loaded(window, part_file, editing=None)
    window._on_dimension_resized(0, 158.75)
    assert len(dialogs.asked) == 1


def test_the_question_names_the_file_the_line_and_the_change(
        window, part_file, dialogs):
    """The confirmation is the whole of the safeguard, so it has to say
    the three things needed to answer it."""
    loaded(window, part_file, editing=None)
    window._on_dimension_resized(0, 158.75)

    asked = dialogs.asked[0]
    assert 'plate.kenforma' in asked
    assert 'line 4' in asked, asked          # WIDTH's line in PART_SOURCE
    assert 'WIDTH = 6.25 * inch' in asked


def test_answering_no_writes_nothing(window, part_file, dialogs):
    """The default answer, and the dialog's default button. A mis-grab
    that rewrote a part would be found later, by its consequences."""
    loaded(window, part_file, editing=None)
    before = window._editor.text()

    said = []
    window._statusbar.show_message = said.append
    window._on_dimension_resized(0, 158.75)

    assert part_file.read_text(encoding='utf-8') == PART_SOURCE
    assert window._editor.text() == before
    assert said and 'not changed' in said[0]


def test_answering_yes_writes_the_part_and_re_runs(window, part_file,
                                                   dialogs):
    from PyQt6.QtWidgets import QMessageBox

    loaded(window, part_file, editing=None)
    dialogs.answer = QMessageBox.StandardButton.Yes
    ran = []
    window._run_now = lambda: ran.append(True)

    window._on_dimension_resized(0, 158.75)

    assert 'WIDTH = 6.25 * inch' in part_file.read_text(encoding='utf-8')
    assert ran == [True], (
        'the sheet was left showing the part as it was, and the '
        '.kendraw pin left stale')


def test_the_editors_own_document_is_never_touched(window, part_file,
                                                   dialogs):
    """The drawing is what the author has open; the part is somewhere
    else. Writing the part must not disturb the buffer."""
    from PyQt6.QtWidgets import QMessageBox

    loaded(window, part_file, editing=None)
    dialogs.answer = QMessageBox.StandardButton.Yes
    before = window._editor.text()
    was_dirty = window._dirty          # setText in `loaded` already dirtied it
    window._run_now = lambda: None

    window._on_dimension_resized(0, 158.75)
    assert window._editor.text() == before
    assert window._dirty is was_dirty, (
        'writing the part marked the drawing as edited')


def test_a_file_that_cannot_be_written_is_reported(window, part_file,
                                                   dialogs, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    loaded(window, part_file, editing=None)
    dialogs.answer = QMessageBox.StandardButton.Yes

    def refuse(*a, **k):
        raise OSError('read-only file system')

    monkeypatch.setattr(Path, 'write_text', refuse)
    errors = []
    window._statusbar.show_error = errors.append
    window._run_now = lambda: pytest.fail('it re-ran after a failed write')

    window._on_dimension_resized(0, 158.75)
    assert errors and 'read-only file system' in errors[0]


def test_the_open_file_is_still_edited_without_asking(window, part_file,
                                                      dialogs):
    """The other branch, unchanged: the author is looking at the text
    that changes, so there is nothing to ask."""
    loaded(window, part_file, editing=part_file)
    window._run_now = lambda: None
    window._on_dimension_resized(0, 158.75)

    assert dialogs.asked == []
    assert 'WIDTH = 6.25 * inch' in window._editor.text()


def test_a_value_that_traces_to_nothing_is_refused(window, part_file):
    """The window shows the refusal and leaves both files alone."""
    loaded(window, part_file, editing=part_file)
    before = window._editor.text()
    window._on_dimension_resized(0, 158.75)      # the traceable one first
    window._editor.setText(before)

    # Now a dimension measuring something the part does not state.
    drawing = window._view_drag_panel.result.drawing
    view = drawing.views[0]
    drawing.annotations[0] = width_dimension(view, half=20.0)
    window._on_dimension_resized(0, 50.0)
    assert window._editor.text() == before


def test_a_dimension_that_is_no_longer_on_the_sheet_is_refused(
        window, part_file):
    loaded(window, part_file, editing=part_file)
    before = window._editor.text()
    window._on_dimension_resized(7, 158.75)
    assert window._editor.text() == before


def test_a_sheet_that_names_no_part_file_is_refused(window, part_file):
    """A ``.kendraw`` that built its part inline rather than loading one
    has nothing to trace back to."""
    loaded(window, part_file, editing=part_file)
    window._view_drag_panel.result.drawing.part_refs = []
    before = window._editor.text()
    window._on_dimension_resized(0, 158.75)
    assert window._editor.text() == before


def test_the_panels_signal_reaches_the_editor_after_a_render(window,
                                                             part_file):
    """The connection itself. The mate feature's own bug was a signal
    nobody connected, and every test up to the widget boundary passed
    anyway — so this one emits from the panel and looks in the editor,
    with nothing in between stubbed."""
    panel = DrawingPreviewPanel()
    try:
        drawing = loaded(window, part_file, editing=part_file)
        panel.show_result(rendered(drawing))
        window._viewport._drawing_panel = panel
        window._view_drag_panel = None
        window._connect_view_dragging()
        assert window._view_drag_panel is panel

        panel.dimension_resized.emit(0, 158.75)
        assert 'WIDTH = 6.25 * inch' in window._editor.text()
    finally:
        panel.close()


def test_connecting_twice_does_not_write_the_resize_twice(window, part_file):
    """Every render calls the connector; only the first should connect,
    or one drag would edit the file twice."""
    panel = DrawingPreviewPanel()
    try:
        drawing = loaded(window, part_file, editing=part_file)
        panel.show_result(rendered(drawing))
        window._viewport._drawing_panel = panel
        window._view_drag_panel = None
        for _ in range(3):
            window._connect_view_dragging()

        panel.dimension_resized.emit(0, 158.75)
        assert window._editor.text().count('6.25 * inch') == 1
    finally:
        panel.close()
