"""
U1 item 4 as the running app performs it: a mode, a face click, and
the overlay sitting on that frame.

Qt6 required, so this file carries the ``display`` marker. What a pick
*means* is tested without Qt in ``tests/test_ui_sketch_on_plane.py``;
what is here is the wiring, and the three neighbours this must not
disturb:

* **mate mode still owns the click** when it is on — the same two-
  consumer rule that cost item 1 a day;
* **box-select is ignored** while the mode is on, the way mate mode
  already ignores it (a box is not a plane);
* **middle-orbit is untouched** — this seat does not edit the GL
  widget's mouse handlers. ``tests/test_ui_orbit_bind.py`` and
  ``tests/test_ui_box_select_wiring.py`` keep that bind.

A named planar face writes on the first stroke:
``@part.sketch(part.plane_from_face('Boss.top'))`` plus
``sk.line`` / ``sk.circle`` / ``sk.arc`` / a closed ``sk.line``
rectangle / a closed ``sk.line`` polygon / a two-arc two-line
slot / ``sk.curve_points`` / ``sk.ellipse``. A cylinder does not
write. A reference-plane stroke stays the #510 / #524 path:
``@part.sketch(part.XY_plane)``. Selected overlay entities write
``sk.horizontal`` / ``sk.vertical`` / ``sk.equal`` /
``sk.parallel`` / ``sk.perpendicular`` / ``sk.midpoint`` /
``sk.coincident`` / ``sk.concentric`` / ``sk.symmetric`` /
``sk.distance``. A click on a line or an arc can trim a dangling
end or extend to another line's supporting line or a finite
arc. Split still breaks one line into two — lines only.
Circles, ellipses and splines stay refused. The default tool
stays auto.

The GL widget is stubbed. A real one offscreen has no context, so the
overlay would never be created and every assertion here would pass for
the wrong reason if we waited on a real ``SketchOverlay``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, remember_built_gl_widget, reset_main_window

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtGui import QKeyEvent                            # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.geometry.face_frame import FaceFrame           # noqa: E402
from kenforma.geometry.sketch_frame import sketch_plane_frame  # noqa: E402
from kenforma.ui.box_select import BoxHit                    # noqa: E402
from kenforma.ui.context_menu import (                       # noqa: E402
    FACE_IN_PART, KEY_SKETCH_ON_FACE, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.picking import FacePick                     # noqa: E402
from kenforma.ui.sketch_draw import SketchStroke             # noqa: E402
from kenforma.ui.sketch_on_plane import (                    # noqa: E402
    NEED_A_PART, NOT_A_PART, STARTED, STOPPED,
)
from .test_mate_wiring import FakeAssembly, FakeResult, FakeSolve  # noqa: E402

pytestmark = pytest.mark.display

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''

TOP = FaceFrame('plane', (0.0, 0.0, 0.00635), normal=(0.0, 0.0, 1.0))
WALL = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                 axis=(0.0, 0.0, 1.0), radius=0.005)


class StubOverlay:
    def __init__(self):
        self.frames = []
        self.cleared = 0
        self.selected = []

    def set_sketch_frame(self, frame, label='', feature=None):
        self.frames.append((frame, label))

    def clear_sketch_frame(self):
        self.cleared += 1
        self.frames.append(None)
        self.selected = []

    def set_selected_names(self, names):
        self.selected = list(names)

    def set_dynamic_mirror_axis(self, axis):
        return None


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = StubOverlay()
        self.highlight_calls = []
        self.highlight_cleared = 0

    def set_highlight_face(self, instance_idx, face=None):
        self.highlight_calls.append((instance_idx, face))
        return True

    def clear_highlight_face(self):
        self.highlight_cleared += 1


class FakePart:
    name = 'plate'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def shared_window(qapp):
    w = KenformaMainWindow()
    remember_built_gl_widget(w)
    yield w
    closing(w, destroy=True)


@pytest.fixture
def window(shared_window, monkeypatch):
    """A reused window holding a part run, mate mode off."""
    from kenforma.geometry import face_frame as ff

    def lookup(part, identifier):
        if identifier in ('Boss1.top', 'Boss.top'):
            return TOP
        if identifier in ('Cut1.wall', 'Cyl.lateral'):
            return WALL
        return None

    monkeypatch.setattr(ff, 'named_face_frame', lookup)
    reset_main_window(shared_window)
    w = shared_window
    w._editor.setText(PART)
    w._last_part = FakePart()
    w._mate_result = FakeResult()
    w._mate_result.part = w._last_part
    w._mate_result.assembly = None
    stub = StubGL()
    w._viewport._gl_widget = stub
    yield w
    reset_main_window(w)


def overlay(window):
    return window._viewport._gl_widget._overlay


def messages(window, monkeypatch):
    said = []
    monkeypatch.setattr(window._statusbar, 'show_message', said.append)
    return said


def undo_picture(window):
    chrome = window._chrome_undo_stack()
    source = getattr(window, '_source_undo', None)
    part = getattr(window, '_last_part', None)
    return (
        list(getattr(part, '_undo_stack', []) or []) if part is not None else [],
        list(getattr(chrome, '_undo_stack', []) or []) if chrome else [],
        list(getattr(chrome, '_redo_stack', []) or []) if chrome else [],
        getattr(source, 'can_undo', False) if source is not None else False,
        getattr(window, '_sketch_undo_depth', 0),
    )


def errors(window, monkeypatch):
    said = []
    monkeypatch.setattr(window._statusbar, 'show_error', said.append)
    return said


# ── The mode ──────────────────────────────────────────────────────────────────

class TestTheMode:

    def test_it_starts_off(self, window):
        assert window._sketch_on_plane.active is False
        assert window._viewport.sketch_plane is None

    def test_turning_it_on_names_the_exit(self, window, monkeypatch):
        said = messages(window, monkeypatch)
        window._toggle_sketch_on_plane()
        assert window._sketch_on_plane.active
        assert window._sketch_on_plane_action.isChecked()
        assert said[-1] == STARTED

    def test_an_assembly_is_refused(self, window, monkeypatch):
        window._mate_result.assembly = FakeAssembly()
        bad = errors(window, monkeypatch)
        window._toggle_sketch_on_plane()
        assert window._sketch_on_plane.active is False
        assert bad[-1] == NOT_A_PART

    def test_no_part_is_refused(self, window, monkeypatch):
        window._last_part = None
        bad = errors(window, monkeypatch)
        window._toggle_sketch_on_plane()
        assert window._sketch_on_plane.active is False
        assert bad[-1] == NEED_A_PART


# ── A pick places the overlay ─────────────────────────────────────────────────

class TestAPickPlacesTheOverlay:

    def test_a_planar_face_sits_the_overlay_on_that_frame(self, window):
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss1.top'))

        placed = window._viewport.sketch_plane
        assert placed is not None
        assert placed.identifier == 'Boss1.top'
        assert placed.frame.origin == (0.0, 0.0, 0.00635)
        assert placed.frame.normal == (0.0, 0.0, 1.0)

        frames = overlay(window).frames
        assert frames
        frame, label = frames[-1]
        assert frame.origin == (0.0, 0.0, 0.00635)
        assert label == 'Boss1.top'

    def test_the_file_is_not_written_until_a_stroke(self, window):
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert window._viewport.sketch_draw_mode is True

    def test_the_inspector_does_not_run_while_the_mode_is_on(
            self, window, monkeypatch):
        inspected = []
        monkeypatch.setattr(window, '_report_face_identifier',
                            inspected.append)
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss1.top'))
        assert inspected == []

    def test_a_cylinder_is_refused_and_writes_nothing(
            self, window, monkeypatch):
        bad = errors(window, monkeypatch)
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Cut1.wall'))
        assert window._viewport.sketch_plane is None
        assert overlay(window).frames == []
        assert bad and ('flat' in bad[-1] or 'axis' in bad[-1]
                        or 'cylinder' in bad[-1].lower())
        assert window._editor.text() == before

    def test_a_miss_names_every_plane(self, window, monkeypatch):
        """A click on no plane used to return without a status line."""
        said, bad = messages(window, monkeypatch), errors(window, monkeypatch)
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(None)
        assert said == ['That click missed every plane.']
        assert bad == []
        assert window._editor.text() == before
        assert window._viewport.sketch_plane is None

    def test_a_reference_plane_sits_at_the_origin(self, window):
        window._sketch_on_standard('xy')
        placed = window._viewport.sketch_plane
        assert placed.identifier == 'XY'
        assert placed.frame == sketch_plane_frame('XY')
        frame, label = overlay(window).frames[-1]
        assert label == 'XY'
        assert frame.origin == (0.0, 0.0, 0.0)
        assert window._viewport.sketch_draw_mode is True
        assert window._sketch_on_plane.active is True


# ── Neighbours stay put ───────────────────────────────────────────────────────

class TestMateModeStillOwnsTheClick:

    def test_mate_mode_takes_the_click_when_it_is_active(
            self, window, monkeypatch):
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._mate_result.assembly = FakeAssembly()
        window._mate.start()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert len(window._mate.session._picks) == 1
        assert window._viewport.sketch_plane is None
        assert overlay(window).frames == []


class TestBoxSelectIsIgnored:

    def test_the_mode_ignores_the_box(self, window):
        window._sketch_on_plane.start()
        window._on_box_selected(BoxHit(
            faces=(('plate', 'Boss1.top'),)))
        assert len(window.selection) == 0
        assert window._viewport.sketch_plane is None
        assert overlay(window).frames == []

    def test_a_sitting_reference_plane_still_ignores_the_box(self, window):
        """Drawing owns left-drag; a rubber-band must not steal it."""
        window._sketch_on_standard('xy')
        window._on_box_selected(BoxHit(
            faces=(('plate', 'Boss1.top'),)))
        assert len(window.selection) == 0
        assert window._viewport.sketch_plane is not None

    def test_a_box_still_selects_when_the_mode_is_off(self, window):
        window._on_box_selected(BoxHit(
            faces=(('plate', 'Boss1.top'),)))
        assert list(window.selection) == [('plate', 'Boss1.top')]


class TestMiddleOrbitIsUntouched:

    def test_middle_drag_is_still_orbit(self):
        """This seat's half is the window and the overlay. The bind
        lives in ``camera_drag_for`` (#471 / #490); reading it here
        pins that we did not move orbit off the middle button."""
        from PyQt6.QtCore import Qt
        from kenforma.ui.gl.viewport import camera_drag_for

        assert camera_drag_for(Qt.MouseButton.MiddleButton) == 'orbit'
        assert camera_drag_for(Qt.MouseButton.LeftButton) is None
        assert camera_drag_for(Qt.MouseButton.RightButton) == 'pan'


# ── Esc, clear, context menu ──────────────────────────────────────────────────

class TestEscAndClear:

    def test_esc_does_not_leave_the_sketch(self, window, monkeypatch):
        said = messages(window, monkeypatch)
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss1.top'))
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool != 'select'

        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'select'
        assert said[-1] == 'Select. The sketch stays up.'

        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.sketch_plane is not None
        assert said[-1] == "Esc doesn't leave the sketch. Use Exit Sketch."
        window._exit_sketch()
        assert window._sketch_on_plane.active is False
        assert window._viewport.sketch_plane is None
        assert overlay(window).cleared >= 1

    def test_sketch_escape_and_window_agree_on_rung_4(
            self, window, monkeypatch):
        from kenforma.ui.sketch_esc import SELECT, sketch_escape

        said = messages(window, monkeypatch)
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss1.top'))
        window._enter_sketch_select()
        window._viewport.set_selected_overlay_lines(())
        progress, tool, selected, open_ = sketch_escape(
            in_progress=False, tool=SELECT, selected=False, sketch_open=True)
        assert (progress, tool, selected, open_) == (False, SELECT, False, True)
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.sketch_plane is not None
        assert window._sketch_on_plane.active is True
        assert said[-1] == "Esc doesn't leave the sketch. Use Exit Sketch."

    def test_esc_walks_all_four_rungs_without_writing(
            self, window, monkeypatch):
        from kenforma.ui.sketch_constraint import overlay_lines

        said = messages(window, monkeypatch)
        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.04, 0.0), (20.0, 0.0))
        assert session.pending
        tool = window._viewport.sketch_tool
        assert tool != 'select'
        before = window._editor.text()
        undo = undo_picture(window)

        def esc():
            window.keyPressEvent(QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                Qt.KeyboardModifier.NoModifier))

        def still_sitting():
            assert window._viewport.sketch_plane is not None
            assert window._sketch_on_plane.active is True
            assert window._editor.text() == before
            assert undo_picture(window) == undo

        esc()
        still_sitting()
        assert window._viewport._draw_session.pending is False
        assert window._viewport.sketch_tool == tool
        assert said[-1] == 'Cancelled the stroke. The tool stays armed.'

        esc()
        still_sitting()
        assert window._viewport.sketch_tool == 'select'
        assert said[-1] == 'Select. The sketch stays up.'

        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        assert lines
        window._viewport.set_selected_overlay_lines(lines[:1])
        assert window._viewport.selected_overlay_lines
        esc()
        still_sitting()
        assert window._viewport.selected_overlay_lines == ()
        assert said[-1] == 'Selection cleared. The sketch stays up.'

        esc()
        still_sitting()
        assert said[-1] == "Esc doesn't leave the sketch. Use Exit Sketch."

    def test_clear_from_the_menu_says_stopped(self, window, monkeypatch):
        said = messages(window, monkeypatch)
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss1.top'))
        window._clear_sketch_on_plane()
        assert said[-1] == STOPPED
        assert window._viewport.sketch_plane is None


class TestTheContextMenu:

    def test_sketch_on_this_face_places_the_overlay(self, window):
        window._act_on_viewport_entry(
            SimpleNamespace(key=KEY_SKETCH_ON_FACE),
            Target(FACE_IN_PART, None, 'Boss1.top'))
        placed = window._viewport.sketch_plane
        assert placed is not None
        assert placed.identifier == 'Boss1.top'
        assert overlay(window).frames[-1][1] == 'Boss1.top'

    def test_the_ring_still_lands_on_the_panels_selection(self, window):
        asked = []
        window._sketch_on_face = lambda identifier='': asked.append(identifier)
        window._act_on_viewport_entry(SimpleNamespace(key=KEY_SKETCH_ON_FACE))
        assert asked == ['']


# ── Drawing writes the file ───────────────────────────────────────────────────

class TestDrawingWritesTheFile:

    def test_a_line_and_a_circle_land_in_the_buffer(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._sketch_on_standard('xy')
        before = window._editor.text()
        window._on_sketch_drawn(SketchStroke(
            'line', (0.01, 0.0), (0.03, 0.02)))
        window._on_sketch_drawn(SketchStroke(
            'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        text = window._editor.text()
        assert text != before
        assert '@part.sketch(part.XY_plane)' in text
        assert 'plane_from_face' not in text
        start = text.index('@part.sketch(part.XY_plane)')
        end = text.index('return sk', start)
        block = text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block

    def test_an_arc_and_a_rectangle_land_next_to_a_line_and_a_circle(
            self, window, monkeypatch):
        import math

        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._sketch_on_standard('xy')
        window._on_sketch_drawn(SketchStroke(
            'line', (0.01, 0.0), (0.03, 0.02)))
        window._on_sketch_drawn(SketchStroke(
            'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        window._on_sketch_drawn(SketchStroke(
            'arc', (0.0, 0.0), (0.01, 0.0), 0.01, 0.0, math.pi / 2))
        window._on_sketch_drawn(SketchStroke(
            'rectangle', (0.04, 0.0), (0.06, 0.02)))
        text = window._editor.text()
        assert text.count('@part.sketch(part.XY_plane)') == 1
        start = text.index('@part.sketch(part.XY_plane)')
        end = text.index('return sk', start)
        block = text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block
        assert 'sk.arc(' in block
        assert block.count('sk.line(') == 5  # one drawn line + four-side loop
        assert 'degree' in text

    def test_a_named_face_pick_does_not_write_until_a_stroke(self, window):
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert 'sk.line' not in window._editor.text()
        assert window._viewport.sketch_draw_mode is True

    def test_a_stroke_on_boss_top_writes_plane_from_face(
            self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        before = window._editor.text()
        window._on_sketch_drawn(SketchStroke(
            'line', (0.01, 0.0), (0.03, 0.02)))
        window._on_sketch_drawn(SketchStroke(
            'circle', (0.02, 0.02), (0.03, 0.02), 0.01))
        text = window._editor.text()
        assert text != before
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in text
        start = text.index("part.plane_from_face('Boss.top')")
        end = text.index('return sk', start)
        block = text[start:end]
        assert 'sk.line(' in block
        assert 'sk.circle(' in block
        assert text.count('@part.sketch(part.XY_plane)') == 0

    def test_a_cylinder_does_not_write(self, window):
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Cyl.lateral'))
        assert window._editor.text() == before
        assert 'plane_from_face' not in window._editor.text()
        assert 'sk.line' not in window._editor.text()
        assert window._viewport.sketch_draw_mode is False
        assert window._viewport.sketch_plane is None

    def test_arc_tool_on_a_named_face_does_not_write_until_a_stroke(
            self, window):
        window._set_sketch_tool('arc')
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert window._viewport.sketch_draw_mode is True
        assert window._viewport.sketch_tool == 'arc'

    def test_a_polygon_lands_in_the_buffer(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._set_sketch_tool('polygon')
        window._sketch_on_standard('xy')
        window._on_sketch_drawn(SketchStroke(
            'polygon', (0.0, 0.0), (0.01, 0.02),
            points=((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))))
        text = window._editor.text()
        assert '@part.sketch(part.XY_plane)' in text
        assert 'plane_from_face' not in text
        start = text.index('@part.sketch(part.XY_plane)')
        end = text.index('return sk', start)
        block = text[start:end]
        assert block.count('sk.line(') == 3
        assert 'sk.line(C, A)' in block
        assert window._viewport.sketch_tool == 'polygon'

    def test_polygon_tool_on_a_named_face_does_not_write_until_a_stroke(
            self, window):
        window._set_sketch_tool('polygon')
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert window._viewport.sketch_draw_mode is True
        assert window._viewport.sketch_tool == 'polygon'

    def test_a_slot_lands_in_the_buffer(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._set_sketch_tool('slot')
        window._sketch_on_standard('xy')
        window._on_sketch_drawn(SketchStroke(
            'slot', (0.0, 0.0), (0.02, 0.0), 0.005))
        text = window._editor.text()
        assert '@part.sketch(part.XY_plane)' in text
        assert 'plane_from_face' not in text
        start = text.index('@part.sketch(part.XY_plane)')
        end = text.index('return sk', start)
        block = text[start:end]
        assert block.count('sk.line(') == 2
        assert block.count('sk.arc(') == 2
        assert window._viewport.sketch_tool == 'slot'

    def test_slot_tool_on_a_named_face_does_not_write_until_a_stroke(
            self, window):
        window._set_sketch_tool('slot')
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert window._viewport.sketch_draw_mode is True
        assert window._viewport.sketch_tool == 'slot'

    def test_a_spline_lands_in_the_buffer(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._set_sketch_tool('spline')
        window._sketch_on_standard('xy')
        window._on_sketch_drawn(SketchStroke(
            'spline', (0.0, 0.0), (0.04, 0.0),
            points=((0.0, 0.0), (0.02, 0.01), (0.04, 0.0))))
        text = window._editor.text()
        assert '@part.sketch(part.XY_plane)' in text
        assert 'plane_from_face' not in text
        start = text.index('@part.sketch(part.XY_plane)')
        end = text.index('return sk', start)
        block = text[start:end]
        assert 'sk.curve_points(' in block
        assert 'closed=True' not in block
        assert window._viewport.sketch_tool == 'spline'

    def test_spline_tool_on_a_named_face_does_not_write_until_a_stroke(
            self, window):
        window._set_sketch_tool('spline')
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert window._viewport.sketch_draw_mode is True
        assert window._viewport.sketch_tool == 'spline'

    def test_an_ellipse_lands_in_the_buffer(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        window._set_sketch_tool('ellipse')
        window._sketch_on_standard('xy')
        window._on_sketch_drawn(SketchStroke(
            'ellipse', (0.0, 0.0), (0.02, 0.0), 0.02, 0.0,
            semi_minor=0.01))
        text = window._editor.text()
        assert '@part.sketch(part.XY_plane)' in text
        assert 'plane_from_face' not in text
        start = text.index('@part.sketch(part.XY_plane)')
        end = text.index('return sk', start)
        block = text[start:end]
        assert 'sk.ellipse(' in block
        assert 'sk.circle(' not in block
        assert window._viewport.sketch_tool == 'ellipse'

    def test_ellipse_tool_on_a_named_face_does_not_write_until_a_stroke(
            self, window):
        window._set_sketch_tool('ellipse')
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Boss.top'))
        assert window._editor.text() == before
        assert window._viewport.sketch_draw_mode is True
        assert window._viewport.sketch_tool == 'ellipse'

    def test_esc_cancels_the_stroke_and_writes_nothing(self, window):
        window._sketch_on_standard('xy')
        before = window._editor.text()
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.04, 0.0), (20.0, 0.0))
        assert session.pending

        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._editor.text() == before
        assert window._viewport.sketch_plane is not None
        assert window._sketch_on_plane.active is True
        assert window._viewport._draw_session.pending is False

    def test_esc_returns_to_select_and_stays_in_the_sketch(self, window):
        window._sketch_on_standard('xy')
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.sketch_plane is not None
        assert window._sketch_on_plane.active is True
        assert window._viewport.sketch_tool == 'select'


NAMED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 0.5 * inch, name='C')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    return sk
'''

CIRCLES = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.25 * inch)
    return sk
'''

POINTS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    M = sk.point(0.4 * inch, 0.2 * inch, name='M')
    L1 = sk.line(A, B)
    return sk
'''

SYMMETRIC = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.2 * inch, name='A')
    B = sk.point(1.0 * inch, 0.2 * inch, name='B')
    O = sk.point(0.5 * inch, 0.0 * inch, name='O')
    T = sk.point(0.5 * inch, 0.4 * inch, name='T')
    AXIS = sk.line(O, T)
    return sk
'''


# ── Overlay constraints ───────────────────────────────────────────────────────

class TestOverlayConstraints:

    def test_auto_is_still_the_default_tool(self, window):
        assert window._viewport.sketch_tool == 'auto'
        assert window._viewport.constraint_kind is None

    def test_a_selected_line_writes_horizontal(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_HORIZONTAL, overlay_lines,
        )

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        lines = overlay_lines(window._editor.text(), window._viewport.sketch_plane)
        window._viewport.set_selected_overlay_lines(lines[:1])
        window._set_sketch_constraint_kind(KIND_HORIZONTAL)
        assert 'sk.constrain(sk.horizontal(L1))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'
        assert window._viewport.constraint_kind is None

    def test_two_selected_lines_write_equal(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import KIND_EQUAL, overlay_lines

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        lines = overlay_lines(window._editor.text(), window._viewport.sketch_plane)
        window._viewport.set_selected_overlay_lines(lines)
        window._set_sketch_constraint_kind(KIND_EQUAL)
        assert 'sk.constrain(sk.equal(L1, L2))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'

    def test_horizontal_without_a_selection_waits_for_a_click(
            self, window, monkeypatch):
        from kenforma.ui.sketch_constraint import KIND_HORIZONTAL

        said = messages(window, monkeypatch)
        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        before = window._editor.text()
        window._set_sketch_constraint_kind(KIND_HORIZONTAL)
        assert window._editor.text() == before
        assert window._viewport.constraint_kind == KIND_HORIZONTAL
        assert window._viewport.sketch_tool == 'auto'
        assert 'Horizontal' in said[-1]
        assert window._viewport.sketch_draw_mode is True

    def test_a_click_on_a_line_finishes_horizontal(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_HORIZONTAL, overlay_lines,
        )

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_HORIZONTAL)
        lines = overlay_lines(window._editor.text(), window._viewport.sketch_plane)
        mid = (
            (lines[0].start_uv[0] + lines[0].end_uv[0]) / 2.0,
            (lines[0].start_uv[1] + lines[0].end_uv[1]) / 2.0,
        )
        window._viewport.pick_overlay_line(mid)
        assert 'sk.constrain(sk.horizontal(L1))' in window._editor.text()
        assert window._viewport.constraint_kind is None
        assert window._viewport.sketch_tool == 'auto'

    def test_two_clicks_write_parallel(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_PARALLEL, overlay_lines,
        )

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_PARALLEL)
        lines = overlay_lines(window._editor.text(), window._viewport.sketch_plane)
        a = (
            (lines[0].start_uv[0] + lines[0].end_uv[0]) / 2.0,
            (lines[0].start_uv[1] + lines[0].end_uv[1]) / 2.0,
        )
        b = (
            (lines[1].start_uv[0] + lines[1].end_uv[0]) / 2.0,
            (lines[1].start_uv[1] + lines[1].end_uv[1]) / 2.0,
        )
        window._viewport.pick_overlay_line(a)
        assert 'sk.parallel' not in window._editor.text()
        window._viewport.pick_overlay_line(b)
        assert 'sk.constrain(sk.parallel(L1, L2))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'

    def test_esc_cancels_the_constraint_and_writes_nothing(
            self, window, monkeypatch):
        from kenforma.ui.sketch_constraint import KIND_HORIZONTAL

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        before = window._editor.text()
        window._set_sketch_constraint_kind(KIND_HORIZONTAL)
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._editor.text() == before
        assert window._viewport.constraint_kind is None
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'select'

    def test_a_cylinder_still_does_not_write(self, window):
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Cyl.lateral'))
        assert window._editor.text() == before
        assert 'sk.constrain' not in window._editor.text()
        assert window._viewport.sketch_draw_mode is False
        assert window._viewport.constraint_kind is None

    def test_mate_mode_still_owns_the_click(self, window, monkeypatch):
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._mate_result.assembly = FakeAssembly()
        window._mate.start()
        window._sync_sketch_draw_mode()
        window._set_sketch_constraint_kind('horizontal')
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert len(window._mate.session._picks) == 1
        assert window._viewport.constraint_kind is None
        assert 'sk.constrain' not in window._editor.text()

    def test_box_select_is_still_ignored_while_sitting(self, window):
        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        window._on_box_selected(BoxHit(
            faces=(('plate', 'Boss1.top'),)))
        assert len(window.selection) == 0
        assert window._viewport.sketch_plane is not None

    def test_two_point_clicks_write_coincident(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_COINCIDENT, overlay_entities, OverlayPoint,
        )

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_COINCIDENT)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        points = [item for item in entities if isinstance(item, OverlayPoint)]
        window._viewport.pick_overlay_line(points[0].uv)
        assert 'sk.coincident' not in window._editor.text()
        window._viewport.pick_overlay_line(points[1].uv)
        assert 'sk.constrain(sk.coincident(A, B))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'
        assert window._viewport.constraint_kind is None

    def test_two_circle_clicks_write_concentric(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_CONCENTRIC, overlay_entities, OverlayCircle,
        )

        window._editor.setText(CIRCLES)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_CONCENTRIC)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        circles = [item for item in entities if isinstance(item, OverlayCircle)]
        r1 = (
            circles[0].center_uv[0] + circles[0].radius,
            circles[0].center_uv[1],
        )
        r2 = (
            circles[1].center_uv[0] + circles[1].radius,
            circles[1].center_uv[1],
        )
        window._viewport.pick_overlay_line(r1)
        assert 'sk.concentric' not in window._editor.text()
        window._viewport.pick_overlay_line(r2)
        assert 'sk.constrain(sk.concentric(C1, C2))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'

    def test_a_point_and_a_line_write_midpoint(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_MIDPOINT, overlay_entities, OverlayLine, OverlayPoint,
        )

        window._editor.setText(POINTS)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_MIDPOINT)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        point = next(item for item in entities
                     if isinstance(item, OverlayPoint) and item.name == 'M')
        line = next(item for item in entities if isinstance(item, OverlayLine))
        mid = (
            (line.start_uv[0] + line.end_uv[0]) / 2.0,
            (line.start_uv[1] + line.end_uv[1]) / 2.0,
        )
        window._viewport.pick_overlay_line(point.uv)
        window._viewport.pick_overlay_line(mid)
        assert 'sk.constrain(sk.midpoint(M, L1))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'

    def test_two_points_and_a_line_write_symmetric(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_SYMMETRIC, overlay_entities, OverlayLine, OverlayPoint,
        )

        window._editor.setText(SYMMETRIC)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_SYMMETRIC)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        b = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'B')
        axis = next(item for item in entities if isinstance(item, OverlayLine))
        mid = (
            (axis.start_uv[0] + axis.end_uv[0]) / 2.0,
            (axis.start_uv[1] + axis.end_uv[1]) / 2.0,
        )
        window._viewport.pick_overlay_line(a.uv)
        window._viewport.pick_overlay_line(b.uv)
        assert 'sk.symmetric' not in window._editor.text()
        window._viewport.pick_overlay_line(mid)
        assert 'sk.constrain(sk.symmetric(A, B, about=AXIS))' in window._editor.text()
        assert window._viewport.sketch_tool == 'auto'

    def test_two_point_clicks_write_distance(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import (
            KIND_DISTANCE, overlay_entities, OverlayPoint,
        )

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        window._set_sketch_constraint_kind(KIND_DISTANCE)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        b = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'B')
        window._viewport.pick_overlay_line(a.uv)
        window._viewport.pick_overlay_line(b.uv)
        assert 'sk.constrain(sk.distance(A, B) == 1.0 * inch)' in window._editor.text()
        assert window._viewport.constraint_kind is None
        assert window._viewport.sketch_tool == 'auto'

    def test_esc_cancels_a_half_picked_distance(self, window, monkeypatch):
        from kenforma.ui.sketch_constraint import (
            KIND_DISTANCE, overlay_entities, OverlayPoint,
        )

        window._editor.setText(NAMED)
        window._sketch_on_standard('xy')
        before = window._editor.text()
        window._set_sketch_constraint_kind(KIND_DISTANCE)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        window._viewport.pick_overlay_line(a.uv)
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._editor.text() == before
        assert window._viewport.constraint_kind == KIND_DISTANCE
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'auto'


CROSS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

SHORT = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

TWO_CUTS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(2.0 * inch, -1.0 * inch, name='E')
    F = sk.point(2.0 * inch, 1.0 * inch, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''

ARC_T = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point(0.7071067811865476 * inch, -1.0 * inch, name='C')
    D = sk.point(0.7071067811865476 * inch, 0.7071067811865476 * inch, name='D')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)
    L2 = sk.line(C, D)
    return sk
'''

EXTEND_ARC = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    O = sk.point(1.0 * inch, 1.0 * inch, name='O')
    L1 = sk.line(A, B)
    A1 = sk.arc(O, 1.0 * inch, 180.0 * degree, 180.0 * degree)
    return sk
'''


# ── Overlay trim / extend ─────────────────────────────────────────────────────

class TestOverlayTrimExtend:

    def test_auto_is_still_the_default_tool(self, window):
        assert window._viewport.sketch_tool == 'auto'
        assert window._viewport.trim_kind is None

    def test_a_click_trims_the_dangling_end(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import overlay_lines
        from kenforma.ui.sketch_trim import KIND_TRIM

        window._editor.setText(CROSS)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_TRIM)
        assert window._viewport.trim_kind == KIND_TRIM
        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        l1 = next(item for item in lines if item.name == 'L1')
        click = (
            (l1.start_uv[0] + 3.0 * l1.end_uv[0]) / 4.0,
            (l1.start_uv[1] + 3.0 * l1.end_uv[1]) / 4.0,
        )
        window._viewport.pick_overlay_trim(click)
        assert 'sk.line(A, B)' not in window._editor.text()
        assert 'sk.line(C, D)' in window._editor.text()
        assert window._viewport.trim_kind == KIND_TRIM
        assert window._viewport.sketch_tool == 'auto'
        assert window._viewport.constraint_kind is None

    def test_a_click_extends_the_short_end(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import overlay_lines
        from kenforma.ui.sketch_trim import KIND_EXTEND

        window._editor.setText(SHORT)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_EXTEND)
        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        l1 = next(item for item in lines if item.name == 'L1')
        click = (
            (l1.start_uv[0] + 3.0 * l1.end_uv[0]) / 4.0,
            (l1.start_uv[1] + 3.0 * l1.end_uv[1]) / 4.0,
        )
        window._viewport.pick_overlay_trim(click)
        assert 'sk.line(A, B)' not in window._editor.text()
        assert 'sk.line(C, D)' in window._editor.text()
        assert window._viewport.trim_kind == KIND_EXTEND

    def test_esc_cancels_trim_and_writes_nothing(self, window, monkeypatch):
        from kenforma.ui.sketch_trim import KIND_TRIM

        window._editor.setText(CROSS)
        window._sketch_on_standard('xy')
        before = window._editor.text()
        window._set_sketch_trim_kind(KIND_TRIM)
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._editor.text() == before
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'select'

    def test_a_draw_tool_clears_trim(self, window):
        from kenforma.ui.sketch_trim import KIND_TRIM

        window._editor.setText(CROSS)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_TRIM)
        window._set_sketch_tool('ellipse')
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_tool == 'ellipse'

    def test_mate_mode_still_owns_the_click(self, window, monkeypatch):
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._mate_result.assembly = FakeAssembly()
        window._mate.start()
        window._sync_sketch_draw_mode()
        window._set_sketch_trim_kind('trim')
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert len(window._mate.session._picks) == 1
        assert window._viewport.trim_kind is None

    def test_a_cylinder_still_does_not_write(self, window):
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Cyl.lateral'))
        window._set_sketch_trim_kind('trim')
        assert window._editor.text() == before
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_draw_mode is False

    def test_a_click_trims_an_arc(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import OverlayCircle, overlay_entities
        from kenforma.ui.sketch_trim import KIND_TRIM

        window._editor.setText(ARC_T)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_TRIM)
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        a1 = next(item for item in entities
                  if isinstance(item, OverlayCircle) and item.name == 'A1')
        import math
        click = (
            a1.center_uv[0] + a1.radius * math.cos(math.radians(75.0)),
            a1.center_uv[1] + a1.radius * math.sin(math.radians(75.0)),
        )
        window._viewport.pick_overlay_trim(click)
        text = window._editor.text()
        assert '90.0 * degree' not in text or '45' in text
        kept = next(
            item for item in overlay_entities(text, window._viewport.sketch_plane)
            if isinstance(item, OverlayCircle) and item.name == 'A1')
        assert abs(kept.sweep_angle - math.radians(45.0)) < 1e-6
        assert window._viewport.trim_kind == KIND_TRIM
        assert window._viewport.sketch_tool == 'auto'

    def test_a_click_extends_a_line_to_an_arc(self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.ui.sketch_constraint import overlay_lines
        from kenforma.ui.sketch_trim import KIND_EXTEND

        window._editor.setText(EXTEND_ARC)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_EXTEND)
        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        l1 = next(item for item in lines if item.name == 'L1')
        click = (
            (l1.start_uv[0] + 3.0 * l1.end_uv[0]) / 4.0,
            (l1.start_uv[1] + 3.0 * l1.end_uv[1]) / 4.0,
        )
        window._viewport.pick_overlay_trim(click)
        text = window._editor.text()
        assert 'sk.line(A, B)' not in text
        kept = next(item for item in overlay_lines(
            text, window._viewport.sketch_plane) if item.name == 'L1')
        assert abs(kept.end_uv[0] - 0.0254) < 1e-6
        assert abs(kept.end_uv[1]) < 1e-6
        assert window._viewport.trim_kind == KIND_EXTEND


# ── Overlay split ─────────────────────────────────────────────────────────────

class TestOverlaySplit:

    def test_a_click_between_two_crossings_writes_two_lines(
            self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        from kenforma.runner import KenformaRunner
        from kenforma.ui.sketch_constraint import overlay_lines
        from kenforma.ui.sketch_trim import KIND_SPLIT

        window._editor.setText(TWO_CUTS)
        run = KenformaRunner(
            solve_sketches=False, solve_assembly=False).run_source(TWO_CUTS)
        for value in list(run.namespace.values()):
            if (callable(value) and getattr(value, '_is_kenforma_sketch', False)
                    and getattr(value, '_last_sketch', None) is None):
                value()
        window._sketch_run = run
        window._sketch_run_source = TWO_CUTS
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_SPLIT)
        assert window._viewport.trim_kind == KIND_SPLIT
        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        l1 = next(item for item in lines if item.name == 'L1')
        click = (
            (l1.start_uv[0] + l1.end_uv[0]) / 2.0,
            (l1.start_uv[1] + l1.end_uv[1]) / 2.0,
        )
        window._viewport.pick_overlay_trim(click)
        assert 'sk.line(A, B)' not in window._editor.text()
        assert 'sk.line(C, D)' in window._editor.text()
        assert 'sk.line(E, F)' in window._editor.text()
        assert window._viewport.trim_kind == KIND_SPLIT
        assert window._viewport.sketch_tool == 'auto'
        assert window._viewport.constraint_kind is None

    def test_esc_cancels_split_and_writes_nothing(self, window):
        from kenforma.ui.sketch_trim import KIND_SPLIT

        window._editor.setText(TWO_CUTS)
        window._sketch_on_standard('xy')
        before = window._editor.text()
        window._set_sketch_trim_kind(KIND_SPLIT)
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._editor.text() == before
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_plane is not None
        assert window._viewport.sketch_tool == 'select'

    def test_a_draw_tool_clears_split(self, window):
        from kenforma.ui.sketch_trim import KIND_SPLIT

        window._editor.setText(TWO_CUTS)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_SPLIT)
        window._set_sketch_tool('ellipse')
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_tool == 'ellipse'

    def test_a_constraint_clears_split(self, window):
        from kenforma.ui.sketch_constraint import KIND_HORIZONTAL
        from kenforma.ui.sketch_trim import KIND_SPLIT

        window._editor.setText(TWO_CUTS)
        window._sketch_on_standard('xy')
        window._set_sketch_trim_kind(KIND_SPLIT)
        window._set_sketch_constraint_kind(KIND_HORIZONTAL)
        assert window._viewport.trim_kind is None
        assert window._viewport.constraint_kind == KIND_HORIZONTAL

    def test_mate_mode_still_owns_the_click(self, window, monkeypatch):
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._mate_result.assembly = FakeAssembly()
        window._mate.start()
        window._sync_sketch_draw_mode()
        window._set_sketch_trim_kind('split')
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert len(window._mate.session._picks) == 1
        assert window._viewport.trim_kind is None

    def test_a_cylinder_still_does_not_write(self, window):
        before = window._editor.text()
        window._sketch_on_plane.start()
        window._on_face_selected(FacePick('plate', 'Cyl.lateral'))
        window._set_sketch_trim_kind('split')
        assert window._editor.text() == before
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_draw_mode is False

