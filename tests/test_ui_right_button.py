"""
U2 step 1 — the right button, split three ways. Display tier.

Andrew's first defect on the wheel: a right-click opened the menu *and*
started the viewport's pan, and the two fought. Both halves were right
separately. ``kenforma/ui/gl/viewport.py`` pans on any right-button move
with no dead zone and no press/hold discrimination, and
``KenformaViewport.eventFilter`` turned the same press into a
``ContextMenu``. Nothing was deciding which gesture it was.

This is the deciding, and there is a test for each row of the table in
``docs/phase-u2-selection-and-context.md``:

===============================  =================================
released inside the dead zone    context menu
still held past RIGHT_HOLD_MS    radial
moved past the dead zone         pan, unchanged
===============================  =================================

The GL widget is a stub that records what reaches it. A real one
offscreen has no context, and what is under test is *which* events get
through to the pan — so a stub that counts them is the instrument, not a
shortcut.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt          # noqa: E402
from PyQt6.QtGui import QMouseEvent                           # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget             # noqa: E402

from kenforma.ui.viewport import (                            # noqa: E402
    RIGHT_DEAD_ZONE_PX, RIGHT_HOLD_MS, KenformaViewport,
)

pytestmark = pytest.mark.display


class StubGL(QWidget):
    """Records the presses and moves that reach the viewport's own pan."""

    def __init__(self):
        super().__init__()
        self.resize(800, 600)
        self.presses = []
        self.moves = []

    def mousePressEvent(self, event):              # noqa: N802
        self.presses.append(event.position().toPoint())

    def mouseMoveEvent(self, event):               # noqa: N802
        self.moves.append(event.position().toPoint())


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def viewport(qapp):
    v = KenformaViewport()
    gl = StubGL()
    v._gl_widget = gl
    v._watch_for_context_menu(gl)
    yield v
    gl.deleteLater()
    v.close()


def event(widget, kind, x, y, button=Qt.MouseButton.RightButton):
    point = QPointF(float(x), float(y))
    return QMouseEvent(kind, point,
                       QPointF(widget.mapToGlobal(point.toPoint())),
                       button, button, Qt.KeyboardModifier.NoModifier)


def press(viewport, x=100, y=100, button=Qt.MouseButton.RightButton):
    return viewport.eventFilter(
        viewport._gl_widget,
        event(viewport._gl_widget, QEvent.Type.MouseButtonPress, x, y,
              button))


def move(viewport, x, y):
    return viewport.eventFilter(
        viewport._gl_widget,
        event(viewport._gl_widget, QEvent.Type.MouseMove, x, y,
              Qt.MouseButton.NoButton))


def release(viewport, x=100, y=100, button=Qt.MouseButton.RightButton):
    return viewport.eventFilter(
        viewport._gl_widget,
        event(viewport._gl_widget, QEvent.Type.MouseButtonRelease, x, y,
              button))


def wait(qapp, milliseconds):
    import time
    deadline = time.monotonic() + milliseconds / 1000.0
    while time.monotonic() < deadline:
        qapp.processEvents()


def test_the_hold_is_still_two_hundred_and_fifty_milliseconds():
    """Decision 3b is deferred. 250 is NX's number and must not move
    with the orbit-bind change (3a) or the tint settings (3c)."""
    assert RIGHT_HOLD_MS == 250


# ── The press decides nothing on its own ──────────────────────────────────────

def test_the_press_is_held_and_does_not_reach_the_pan(viewport):
    """The defect, stated. The press used to go straight through and
    start a pan while the menu was opening on the same event."""
    assert press(viewport) is True
    assert viewport._gl_widget.presses == []


def test_the_press_opens_nothing_yet(viewport):
    menus, radials = [], []
    viewport.viewport_menu_requested.connect(menus.append)
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport)
    assert menus == [] and radials == []


# ── Released inside the dead zone → context menu ──────────────────────────────

def test_a_click_opens_the_context_menu(viewport):
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    press(viewport, 100, 100)
    release(viewport, 100, 100)
    assert len(menus) == 1


def test_a_click_opens_no_radial(viewport):
    radials = []
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport)
    release(viewport)
    assert radials == []


def test_a_click_never_reaches_the_pan(viewport):
    press(viewport)
    release(viewport)
    assert viewport._gl_widget.presses == []
    assert viewport._gl_widget.moves == []


def test_a_wobble_inside_the_dead_zone_is_still_a_click(viewport):
    """A hand is not steady, and a menu that needed a still hand would
    be a menu that sometimes panned instead."""
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    press(viewport, 100, 100)
    move(viewport, 100 + RIGHT_DEAD_ZONE_PX, 100)
    release(viewport, 100 + RIGHT_DEAD_ZONE_PX, 100)
    assert len(menus) == 1
    assert viewport._gl_widget.presses == []


def test_the_menu_opens_where_the_press_was(viewport):
    """Not where the release was: a menu that walked with the wobble
    would open under a different part than the one aimed at."""
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    press(viewport, 100, 100)
    move(viewport, 100 + RIGHT_DEAD_ZONE_PX, 100)
    release(viewport, 100 + RIGHT_DEAD_ZONE_PX, 100)
    assert menus[0] == viewport._gl_widget.mapToGlobal(QPoint(100, 100))


# ── Held past the threshold → radial ──────────────────────────────────────────

def test_a_hold_opens_the_radial(viewport, qapp):
    radials = []
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport)
    wait(qapp, RIGHT_HOLD_MS * 3)
    assert len(radials) == 1


def test_a_hold_opens_no_context_menu(viewport, qapp):
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    press(viewport)
    wait(qapp, RIGHT_HOLD_MS * 3)
    assert menus == []


def test_releasing_after_a_hold_opens_nothing_more(viewport, qapp):
    """The radial is already up; a second menu behind it would be the
    old defect wearing different clothes."""
    menus, radials = [], []
    viewport.viewport_menu_requested.connect(menus.append)
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport)
    wait(qapp, RIGHT_HOLD_MS * 3)
    release(viewport)
    assert len(radials) == 1
    assert menus == []


def test_a_hold_never_reaches_the_pan(viewport, qapp):
    press(viewport)
    wait(qapp, RIGHT_HOLD_MS * 3)
    assert viewport._gl_widget.presses == []


def test_a_still_hold_in_a_sketch_opens_the_ring_at_the_pointer(viewport, qapp):
    """A still hold opens the ring. The flick is measured from the
    pointer at that moment, including a wobble still inside the dead zone."""
    viewport._sketch_plane = object()
    radials = []
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport, 100, 100)
    move(viewport, 102, 101)
    wait(qapp, RIGHT_HOLD_MS * 3)
    assert viewport._right_phase == 'radial'
    assert viewport._gl_widget.presses == []
    assert viewport._flick_origin == QPoint(102, 101)
    assert radials == [viewport._gl_widget.mapToGlobal(QPoint(102, 101))]


def test_moving_away_before_the_threshold_cancels_the_radial(viewport, qapp):
    radials = []
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport, 100, 100)
    move(viewport, 300, 100)
    wait(qapp, RIGHT_HOLD_MS * 3)
    assert radials == []


# ── Moved past the dead zone → pan, unchanged ─────────────────────────────────

def test_a_sketch_drag_past_the_dead_zone_pans(viewport):
    """Right-drag keeps panning while a sketch is sitting."""
    viewport._sketch_plane = object()
    press(viewport, 100, 100)
    move(viewport, 100, 100 + RIGHT_DEAD_ZONE_PX + 1)
    assert viewport._right_phase == 'panning'
    assert viewport._gl_widget.presses == [
        QPoint(100, 100 + RIGHT_DEAD_ZONE_PX + 1)]


def test_a_drag_hands_the_press_to_the_viewport(viewport):
    """The pan runs on the GPU seat's own code, with their signs and
    their scaling — this only decides *whether* it runs."""
    press(viewport, 100, 100)
    move(viewport, 300, 220)
    assert viewport._gl_widget.presses == [QPoint(300, 220)]


def test_the_pan_starts_where_the_drag_was_recognised(viewport):
    """Not at the original press, or the view would jump by the dead
    zone the moment a drag was noticed."""
    press(viewport, 100, 100)
    move(viewport, 300, 220)
    assert viewport._gl_widget.presses[0] == QPoint(300, 220)


def test_every_move_after_that_reaches_the_pan(viewport):
    press(viewport, 100, 100)
    assert move(viewport, 300, 220) is False       # not taken; passed on
    assert move(viewport, 320, 240) is False


def test_a_drag_opens_neither_menu(viewport, qapp):
    menus, radials = [], []
    viewport.viewport_menu_requested.connect(menus.append)
    viewport.viewport_radial_requested.connect(radials.append)
    press(viewport, 100, 100)
    move(viewport, 300, 220)
    release(viewport, 300, 220)
    wait(qapp, RIGHT_HOLD_MS * 3)
    assert menus == [] and radials == []


def test_the_release_of_a_drag_is_passed_on(viewport):
    """The widget ends its own drag, so it has to see the release."""
    press(viewport, 100, 100)
    move(viewport, 300, 220)
    assert release(viewport, 300, 220) is False


# ── The other buttons are left alone ──────────────────────────────────────────

def test_a_left_press_is_not_taken(viewport):
    """Left is select, and this gesture is the right button's."""
    assert press(viewport, button=Qt.MouseButton.LeftButton) is False


def test_a_middle_press_is_not_taken(viewport):
    assert press(viewport, button=Qt.MouseButton.MiddleButton) is False


def test_a_move_with_no_right_gesture_in_flight_is_not_taken(viewport):
    assert move(viewport, 200, 200) is False


# ── Qt's own context-menu event ───────────────────────────────────────────────

def test_the_policy_stops_qt_sending_one(viewport):
    """It fires on the *press*, which is the half of the defect that put
    a menu on screen while the pan was already running."""
    assert viewport._gl_widget.contextMenuPolicy() == \
        Qt.ContextMenuPolicy.PreventContextMenu


def test_one_that_arrives_anyway_is_swallowed(viewport):
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    handled = viewport.eventFilter(viewport._gl_widget,
                                   QEvent(QEvent.Type.ContextMenu))
    assert handled is True
    assert menus == []
