"""
tests/test_ui_sketch_dimension_wiring.py
========================================
U1 item 3's sketch half as the running app performs it: a mode, a drag
across the sketch preview, and the ``.kenforma`` the editor ends up
holding.

Qt6 required, so this file carries the ``display`` marker. Where the
dimensions *are* is tested without Qt in
``tests/test_ui_sketch_dimension.py``; what is here is the wiring, and
the two things that only exist on this side:

* the **pixels-to-millimetres conversion**, which goes through the
  preview's own zoom. Sketch coordinates are SI metres, dimensions are
  millimetres, and the widget paints in pixels — three spaces, and a
  grab pad quoted in the wrong one puts every press in the corner;
* the **forwarding**, because the previews are rebuilt on every F5. A
  main window that connected to them directly would work once and go
  quiet after the first re-run, which is exactly the failure a
  module-boundary test cannot see.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.sketch import Sketch                           # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_preview import SketchPreviewWidget   # noqa: E402
from kenforma.units import UnitSystem, inch                  # noqa: E402

pytestmark = pytest.mark.display

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

WIDTH = 6.0 * inch

part = Part(name='plate')
'''


def plate() -> Sketch:
    sk = Sketch('plate', UnitSystem('inch', 'degree'))
    a = sk.point(0.0 * inch, 0.0 * inch)
    b = sk.point(6.0 * inch, 0.0 * inch)
    bottom = sk.line(a, b, name='BOTTOM')
    sk.constrain(sk.fixed_point(a), sk.horizontal(bottom),
                 sk.length(bottom) == 6.0 * inch)
    return sk


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def preview(qapp):
    w = SketchPreviewWidget()
    w.resize(600, 400)
    w.load_sketch(plate(), 'plate')
    yield w
    w.close()


def at(preview, x_mm, y_mm) -> QPointF:
    """A sketch-millimetre point as a widget point, through its zoom."""
    return preview._w2s(x_mm / 1000.0, y_mm / 1000.0)


def mouse(widget, kind, point, button=Qt.MouseButton.LeftButton):
    return QMouseEvent(kind, point,
                       QPointF(widget.mapToGlobal(point.toPoint())),
                       button, button, Qt.KeyboardModifier.NoModifier)


def drag(preview, frm, to):
    preview.mousePressEvent(mouse(preview, QEvent.Type.MouseButtonPress, frm))
    preview.mouseMoveEvent(mouse(preview, QEvent.Type.MouseMove, to,
                                 Qt.MouseButton.NoButton))
    preview.mouseReleaseEvent(
        mouse(preview, QEvent.Type.MouseButtonRelease, to))


# ── The preview knows where its dimensions are ────────────────────────────────

def test_a_loaded_sketch_places_its_dimensions(preview):
    assert preview.draggable_dimensions == 1


def test_clearing_forgets_them(preview):
    preview.clear()
    assert preview.draggable_dimensions == 0


def test_loading_a_sketch_with_none_leaves_none(preview):
    preview.load_sketch(Sketch('empty', UnitSystem('inch', 'degree')), 'e')
    assert preview.draggable_dimensions == 0


def test_the_mode_is_off_to_start_with(preview):
    assert preview.dimension_mode is False


# ── Dragging one ──────────────────────────────────────────────────────────────

def test_a_drag_with_the_mode_off_pans_instead(preview):
    """Panning is what a left-drag has always done here, and a gesture
    that rewrites a file must not be one the hand finds by accident."""
    before = (preview._offset_x, preview._offset_y)
    seen = []
    preview.dimension_resized.connect(lambda *a: seen.append(a))
    drag(preview, at(preview, 76.2, 8.0), at(preview, 100.0, 8.0))

    assert seen == []
    assert (preview._offset_x, preview._offset_y) != before


def test_a_drag_along_a_dimension_reports_what_it_asks_for(preview):
    preview.set_dimension_mode(True)
    seen = []
    preview.dimension_resized.connect(lambda *a: seen.append(a))
    drag(preview, at(preview, 12.0, 8.0), at(preview, 18.35, 8.0))

    assert len(seen) == 1
    current, wanted, label = seen[0]
    assert current == pytest.approx(152.4)
    assert wanted == pytest.approx(158.75, abs=0.5)
    assert label == 'BOTTOM'


def test_the_zoom_is_undone_so_the_same_drag_means_the_same_thing(preview):
    """Three spaces meet in this widget — metres, millimetres and
    pixels. Zooming in and dragging the same number of *millimetres*
    must ask for the same length, or the gesture means whatever the
    scroll wheel last did."""
    preview.set_dimension_mode(True)
    seen = []
    preview.dimension_resized.connect(lambda *a: seen.append(a[1]))
    drag(preview, at(preview, 12.0, 8.0), at(preview, 18.35, 8.0))

    preview._scale *= 4.0
    drag(preview, at(preview, 12.0, 8.0), at(preview, 18.35, 8.0))

    assert len(seen) == 2
    assert seen[0] == pytest.approx(seen[1], abs=0.5)


def test_a_press_away_from_every_dimension_writes_nothing(preview):
    preview.set_dimension_mode(True)
    seen, said = [], []
    preview.dimension_resized.connect(lambda *a: seen.append(a))
    preview.status_message.connect(said.append)
    drag(preview, at(preview, 300.0, 300.0), at(preview, 320.0, 300.0))

    assert seen == []
    assert said and 'No dimension there' in said[0]


def test_a_click_that_wobbled_writes_nothing(preview):
    preview.set_dimension_mode(True)
    seen, said = [], []
    preview.dimension_resized.connect(lambda *a: seen.append(a))
    preview.status_message.connect(said.append)
    drag(preview, at(preview, 12.0, 8.0), at(preview, 12.2, 8.0))

    assert seen == []
    assert said and 'unchanged' in said[0]


def test_nothing_moves_on_screen_while_the_drag_is_happening(preview):
    """The viewport is an editor for the file, never a second model:
    what the user ends up looking at is the re-run of the edited file,
    and a preview that scrolled under a held dimension would be showing
    a third thing."""
    preview.set_dimension_mode(True)
    before = (preview._offset_x, preview._offset_y)
    preview.mousePressEvent(mouse(preview, QEvent.Type.MouseButtonPress,
                                  at(preview, 12.0, 8.0)))
    preview.mouseMoveEvent(mouse(preview, QEvent.Type.MouseMove,
                                 at(preview, 120.0, 60.0),
                                 Qt.MouseButton.NoButton))
    assert (preview._offset_x, preview._offset_y) == before


def test_turning_the_mode_off_gives_panning_back(preview):
    preview.set_dimension_mode(True)
    preview.set_dimension_mode(False)
    before = (preview._offset_x, preview._offset_y)
    drag(preview, at(preview, 76.2, 8.0), at(preview, 100.0, 8.0))
    assert (preview._offset_x, preview._offset_y) != before


# ── All the way into the editor ───────────────────────────────────────────────

@pytest.fixture
def window(qapp, monkeypatch):
    w = KenformaMainWindow()
    w._editor.setText(PART)
    w._ran = []
    monkeypatch.setattr(w, '_run_now', lambda: w._ran.append(True))
    yield w
    closing(w, destroy=True)


def test_a_dragged_dimension_rewrites_the_constant_and_re_runs(window):
    window._on_sketch_dimension_resized(152.4, 158.75, 'BOTTOM')
    assert 'WIDTH = 6.25 * inch' in window._editor.text()
    assert window._dirty is True
    assert window._ran == [True]


def test_a_value_that_traces_to_nothing_leaves_the_editor_alone(window):
    before = window._editor.text()
    window._on_sketch_dimension_resized(101.6, 120.0, 'RIGHT')
    assert window._editor.text() == before
    assert window._ran == []


def test_the_previews_signal_reaches_the_editor_through_the_viewport(window):
    """The forwarding, which is the half a module-boundary test cannot
    see. The previews are rebuilt on every F5, so the window connects to
    the viewport once and the viewport re-connects each preview — a
    window wired straight to a preview would work once and go quiet."""
    window._viewport.sketch_dimension_resized.emit(152.4, 158.75, 'BOTTOM')
    assert 'WIDTH = 6.25 * inch' in window._editor.text()


def test_the_mode_survives_a_re_run(window):
    """A mode that lived on the previews would come back off after every
    F5 — in the middle of the loop the gesture is for."""
    window._viewport.set_sketch_dimension_mode(True)
    window._viewport._previews['plate'] = SketchPreviewWidget()
    try:
        window._viewport.set_sketch_dimension_mode(
            window._viewport.sketch_dimension_mode)
        assert window._viewport.sketch_dimension_mode is True
        assert window._viewport._previews['plate'].dimension_mode is True
    finally:
        window._viewport._previews.pop('plate').close()


def keys(entries):
    return [str(getattr(e, 'key', '')) for e in entries]


def test_the_ring_keeps_it_dark_before_a_part_has_run(window):
    """**Changed in U2 step 5**, same rule as the feature gizmo: the
    direction is always there, and it lights on a part run. It used to
    be absent, which is what let the ring change shape between runs."""
    entry = next(e for e in window._viewport_ring_entries()
                 if e.key == 'drag_sketch_dimension')
    assert not entry.enabled
    assert entry.tooltip


# The enabled case is not re-asserted here. Lighting this direction
# needs a sketch preview reporting draggable dimensions, which is the
# viewport's own state rather than the ring's, and
# ``tests/test_ui_viewport_ring.py`` covers every combination of it
# against ``ring_entries`` directly. The test below is the one this file
# is for: what a part run with no draggable dimension says.


def test_it_is_disabled_with_a_reason_until_a_sketch_has_a_dimension(window):
    window._last_part = object()
    entry = next(e for e in window._viewport_ring_entries()
                 if e.key == 'drag_sketch_dimension')
    assert not entry.enabled
    assert 'length or radius' in entry.tooltip


def test_choosing_it_turns_the_mode_on_and_off(window):
    from kenforma.ui.radial_menu_model import RadialItem

    entry = RadialItem('drag_sketch_dimension', 'Drag dimension')
    window._act_on_viewport_entry(entry)
    assert window._viewport.sketch_dimension_mode is True
    window._act_on_viewport_entry(entry)
    assert window._viewport.sketch_dimension_mode is False
