"""
U2 step 2 — two-level emphasis and hover, wired up. Display tier.

The GPU seat's #340 made the three emphasis levels independent and
added a hover pick; this is the UI half of the design note's step 2.
Four behaviours, and each one is a row of its mouse-model table:

* a **plain left click** selects the face and marks its part;
* **Ctrl+Left** adds to the selection;
* **Esc** clears it;
* **mouse-move** drives the pre-selection tint, at most one pick per
  presented frame.

What is checked, and what is not
--------------------------------
The **wiring**: that the right index and identifier reach the widget,
that the modifier read is the one the click was made with, that a move
becomes a `set_hover_face` and a move off the model becomes a
`clear_hover_face`. The drawing is the GPU seat's and lives in
`tests/test_gpu_face_highlight.py`.

**The GL widget is stubbed**, for the reason the face-highlight wiring
file already gives: a real one offscreen has no context and answers
False to everything, so every assertion here would pass for the wrong
reason. This sandbox in particular never creates a GL context at all —
`context() is None` — so there is no version of this test that could
use the real widget.

The pure halves — when to pick, and what a click does to the selection
— are `tests/test_ui_hover.py` and `tests/test_ui_selection.py`, and
they need no display.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt      # noqa: E402
from PyQt6.QtGui import QMouseEvent                        # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget          # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.ui.picking import FacePick                   # noqa: E402
from ._ui_window import closing                            # noqa: E402

from .test_mate_wiring import (                            # noqa: E402
    FakeAssembly, FakeResult, FakeSolve,
)

pytestmark = pytest.mark.display


class FakePick:
    """What ``pick_face_at`` gives back, as much of it as hover reads."""

    def __init__(self, instance_index=0, face='Plate.top'):
        self.instance_index = instance_index
        self.face = face


class StubGL(QWidget):
    """Every emphasis call U2 makes, and what it was given.

    Deliberately records the three levels separately: the whole point of
    #340 is that selecting a part no longer clears the face, and a stub
    that collapsed them could not show that.

    A ``QWidget`` because the event filter hands anything it does not
    take to ``super().eventFilter``, which will only accept a QObject —
    the same reason ``test_ui_right_button``'s stub is one.
    """

    def __init__(self, pick=None):
        super().__init__()
        self.resize(800, 600)
        self.highlight_calls = []
        self.hover_calls = []
        self.hover_cleared = 0
        self.highlight_cleared = 0
        self.picked_at = []
        self._pick = pick if pick is not None else FakePick()

    # the selected face (and, in the real widget, its part)
    def set_highlight_face(self, instance_idx, face=None):
        self.highlight_calls.append((instance_idx, face))
        return True

    def clear_highlight_face(self):
        self.highlight_cleared += 1

    # the hovered face
    def set_hover_face(self, instance_idx, face=None):
        self.hover_calls.append((instance_idx, face))
        return face is not None

    def clear_hover_face(self):
        self.hover_cleared += 1
        return True

    def pick_face_at(self, mx, my):
        self.picked_at.append((mx, my))
        return self._pick


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w
    closing(w, destroy=True)


@pytest.fixture
def quick_mates(window):
    """Stub the quick-mate popup and record what it was offered.

    Two faces in an assembly queue U2 step 4's popup on a zero-delay
    timer, and pytest-qt turns the loop after every test, so the real
    ``_choose_from_menu`` would reach a modal ``QMenu.exec`` that nobody
    dismisses (hardware full run 36570072536 hung on that three times).
    None is Escape, as in ``tests/test_ui_quick_mates_wiring.py``.
    """
    offered = []

    def menu(entries, at=None, toolbar=()):
        offered.append([e.key for e in entries])
        return None

    window._choose_from_menu = menu
    return offered


@pytest.fixture
def gl(window):
    stub = StubGL()
    window._viewport._gl_widget = stub
    return stub


def click_modifier(window, modifier):
    """Set what the viewport recorded for the last left release."""
    window._viewport._last_click_modifiers = modifier


# ── A plain left click: the face, and its part ────────────────────────────────

class TestAPlainClick:

    def test_it_marks_the_face_and_its_part(self, window, gl):
        """One call carries both levels: ``set_highlight_face`` selects
        the instance and then sets the face, and since #340 the second
        no longer undoes the first."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert gl.highlight_calls == [(0, 'Plate.top')]

    def test_it_is_the_whole_selection(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert list(window.selection) == [('plate_bottom', 'Plate.top')]

    def test_a_second_plain_click_replaces_the_first(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert list(window.selection) == [('plate_top', 'Plate.bottom')]
        assert gl.highlight_calls[-1] == (1, 'Plate.bottom')

    def test_one_face_gets_no_count_in_the_status_line(self, window, gl):
        """"1 selected" after every click is noise on the line that is
        already naming the face."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert 'selected)' not in window._statusbar._msg_label.text()


# ── Ctrl+Left adds ────────────────────────────────────────────────────────────

class TestCtrlClick:

    def test_it_adds_rather_than_replacing(self, qapp, window, gl, quick_mates):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert list(window.selection) == [
            ('plate_bottom', 'Plate.top'), ('plate_top', 'Plate.bottom')]

    def test_the_view_marks_the_latest_of_the_two(self, qapp, window, gl, quick_mates):
        """``set_highlight_face`` takes one face. The user sees the one
        they just aimed at; the count says there are two."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert gl.highlight_calls[-1] == (1, 'Plate.bottom')

    def test_two_faces_do_say_so(self, qapp, window, gl, quick_mates):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window._statusbar._msg_label.text() == (
            '2 faces selected. Ctrl+M opens the mate palette.')

    def test_two_selected_faces_are_a_pair_for_step_4(self, qapp, window, gl, quick_mates):
        """Quick mates are the reason the selection is a list at all."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window.selection.pair == (
            ('plate_bottom', 'Plate.top'), ('plate_top', 'Plate.bottom'))
        qapp.processEvents()
        assert quick_mates == []

    def test_ctrl_clicking_a_selected_face_takes_it_back_out(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert list(window.selection) == [('plate_bottom', 'Plate.top')]

    def test_emptying_it_by_ctrl_click_clears_the_emphasis(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert len(window.selection) == 0
        assert gl.highlight_cleared >= 1


# ── The modifier is read from the click, not from the keyboard ────────────────

class TestWhereTheModifierComesFrom:

    def test_the_event_filter_records_it_on_the_release(self, window):
        """The GL widget's payload carries no modifier, and asking
        ``QApplication.keyboardModifiers()`` when the signal is handled
        would ask a global a question only the event can answer."""
        viewport = window._viewport
        stub = StubGL()
        viewport._gl_widget = stub
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease, QPointF(10.0, 12.0),
            QPointF(10.0, 12.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.ControlModifier)
        viewport.eventFilter(stub, release)
        assert viewport.last_click_modifiers & Qt.KeyboardModifier.ControlModifier

    def test_before_any_click_it_is_the_plain_answer(self, window):
        """A stale read's failure mode is a click that adds when it
        should have replaced, so the default is the one that does not."""
        assert (window._viewport.last_click_modifiers
                == Qt.KeyboardModifier.NoModifier)


# ── Esc ───────────────────────────────────────────────────────────────────────

class TestEscape:

    def test_it_clears_the_selection(self, window, gl):
        from PyQt6.QtGui import QKeyEvent
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert len(window.selection) == 0
        assert gl.highlight_cleared >= 1

    def test_a_running_solve_wins(self, window, gl):
        """Both mean "stop", and the solve is the one being waited on."""
        from PyQt6.QtGui import QKeyEvent
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._run_in_progress = True
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._run_cancel_requested
        assert len(window.selection) == 1          # untouched

    def test_esc_with_nothing_selected_is_not_eaten(self, window):
        """It has to reach Qt, or the editor never sees an Esc again."""
        from PyQt6.QtGui import QKeyEvent
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                          Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(event)
        assert len(window.selection) == 0


# ── Clicking empty space ──────────────────────────────────────────────────────

class TestAClickThatMissed:

    def test_it_clears_the_selection(self, window, gl):
        """How a user says "never mind" in every package they have used.
        A missed click stays silent otherwise — it is not worth a red
        message every time the view is rotated."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(None)
        assert len(window.selection) == 0


# ── Hover ─────────────────────────────────────────────────────────────────────

def move(viewport, x, y, buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        QEvent.Type.MouseMove, QPointF(float(x), float(y)),
        QPointF(float(x), float(y)),
        Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier)


class TestHover:

    def test_a_move_picks_and_sets_the_hover_face(self, window, gl):
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 40, 50))
        assert gl.picked_at == [(40, 50)]
        assert gl.hover_calls == [(0, 'Plate.top')]

    def test_hover_never_selects(self, window, gl):
        """The whole reason ``set_hover_face`` exists beside
        ``set_highlight_face``: a cursor crossing a part must not select
        it."""
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 40, 50))
        assert gl.highlight_calls == []
        assert len(window.selection) == 0

    def test_a_move_that_names_no_face_clears_the_tint(self, window):
        """A stale tint under a cursor that has moved off the face says
        the wrong thing, which is worse than saying nothing."""
        viewport = window._viewport
        stub = StubGL(pick=FakePick(instance_index=-1, face=None))
        viewport._gl_widget = stub
        viewport.eventFilter(stub, move(viewport, 5, 5))
        assert stub.hover_calls == []
        assert stub.hover_cleared >= 1

    def test_the_second_move_of_a_frame_does_not_pick(self, window, gl):
        """At most one pick per presented frame — the GPU seat's
        recommendation in #340, from a measured 1.53 ms."""
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 10, 10))
        viewport.eventFilter(gl, move(viewport, 11, 11))
        viewport.eventFilter(gl, move(viewport, 12, 12))
        assert gl.picked_at == [(10, 10)]

    def test_a_presented_frame_picks_the_latest_position(self, window, gl):
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 10, 10))
        viewport.eventFilter(gl, move(viewport, 11, 11))
        viewport.eventFilter(gl, move(viewport, 12, 12))
        viewport._on_frame_presented()
        assert gl.picked_at == [(10, 10), (12, 12)]

    def test_a_drag_does_not_hover(self, window, gl):
        """A drag is aiming the camera, not aiming at a face."""
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(
            gl, move(viewport, 10, 10, buttons=Qt.MouseButton.LeftButton))
        assert gl.picked_at == []

    def test_the_right_button_gesture_suppresses_it(self, window, gl):
        """Step 1 holds the right press until it knows what it is; a
        hover pick in the middle of that would be a pick per move of a
        pan the user has already started."""
        viewport = window._viewport
        viewport._gl_widget = gl
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(10.0, 10.0),
            QPointF(10.0, 10.0),
            Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, press)
        assert viewport._right_state() == 'pending'
        viewport.eventFilter(gl, move(viewport, 10, 10))
        assert gl.picked_at == []
        viewport._end_right_gesture()

    def test_leaving_the_widget_clears_the_tint(self, window, gl):
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 10, 10))
        viewport.eventFilter(gl, QEvent(QEvent.Type.Leave))
        assert gl.hover_cleared >= 1

    def test_and_re_arms_so_the_next_move_picks_at_once(self, window, gl):
        """Nothing is being redrawn while the pointer is away, so
        waiting for a frame would leave the next hover stuck."""
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 10, 10))
        viewport.eventFilter(gl, QEvent(QEvent.Type.Leave))
        viewport.eventFilter(gl, move(viewport, 20, 20))
        assert gl.picked_at == [(10, 10), (20, 20)]

    def test_a_left_press_drops_the_pre_selection(self, window, gl):
        """The next thing the user should see is the selection itself,
        not a hint of it."""
        viewport = window._viewport
        viewport._gl_widget = gl
        viewport.eventFilter(gl, move(viewport, 10, 10))
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress, QPointF(10.0, 10.0),
            QPointF(10.0, 10.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, press)
        assert gl.hover_cleared >= 1

    def test_the_move_is_never_swallowed(self, window, gl):
        """Hover happens *alongside* whatever else a move means. A
        filter that took the event would stop the camera."""
        viewport = window._viewport
        viewport._gl_widget = gl
        assert viewport.eventFilter(gl, move(viewport, 10, 10)) is False

    def test_a_widget_that_cannot_pick_is_not_an_error(self, window):
        """Same promise the GPU seat's own hover methods make: this runs
        on mouse-move, and a pointer crossing a window is not a place an
        exception may reach the user."""
        class Hopeless(QWidget):
            def pick_face_at(self, mx, my):
                raise RuntimeError('no context')

        viewport = window._viewport
        stub = Hopeless()
        viewport._gl_widget = stub
        viewport.eventFilter(stub, move(viewport, 1, 1))

    def test_no_gl_widget_at_all_is_not_an_error(self, window):
        viewport = window._viewport
        viewport._gl_widget = None
        viewport._hover_pick(QPoint(1, 1))
        viewport._hover_left()
