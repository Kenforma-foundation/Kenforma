"""
tests/test_ui_feature_gizmo_wiring.py
=====================================
U1 item 5 as the running app performs it: a mode, a drag across the 3D
view, and the ``.kenforma`` the editor ends up holding.

Qt6 required, so this file carries the ``display`` marker. What the drag
*writes* is tested without Qt in ``tests/test_ui_feature_drag.py``; what
is here is the wiring, and two things that only exist on this side:

* the **pixels-to-millimetres conversion**, which reads the camera off
  the GL widget and is the one coupling into ``ui/gl/`` this feature
  has. A test that stubbed it would be testing the stub;
* the **event filter**, which is how a left-drag reaches this seat's
  code at all without editing the GPU seat's widget. It is the same
  filter the right-click ring already goes through, so the risk it
  carries is that turning the gizmo on swallows the left button or that
  turning it off does not give the button back — asserted below both
  ways. Orbit is middle-drag now (Andrew, 2026-09-13); the gizmo still
  owns left-drag while it is on.

The GL widget is stubbed for everything except the conversion, which
takes a stub camera with real numbers in it. A real one offscreen has no
context, so it answers nothing and every assertion would pass for the
wrong reason.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.viewport import (                           # noqa: E402
    GIZMO_MIN_DRAG_PX, KenformaViewport,
)


PART = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''


class StubGL(QWidget):
    """A widget with a camera and nothing else the gizmo needs."""

    def __init__(self, distance=0.35, fov=45.0, height=600):
        super().__init__()
        self._camera = SimpleNamespace(distance=distance, fov=fov)
        self.resize(800, height)
        self.cursors = []

    def setCursor(self, shape):                    # noqa: N802
        self.cursors.append(shape)
        super().setCursor(shape)


class FakeQuantity:
    def __init__(self, mm):
        self._mm = mm

    def to(self, unit):
        return type('M', (), {'magnitude': self._mm})()


class FakeFeature:
    def __init__(self, kind='extrude', name='Boss1', **params):
        self.kind = kind
        self.name = name
        self.params = params


class FakePart:
    def __init__(self, *features):
        self.name = 'plate'
        self.features = list(features)
        self.active_features = list(features)


def quarter_inch_boss():
    return FakeFeature(depth=FakeQuantity(6.35))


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


def mouse(widget, kind, y, button=Qt.MouseButton.LeftButton):
    point = QPointF(10.0, float(y))
    return QMouseEvent(kind, point, QPointF(widget.mapToGlobal(
        point.toPoint())), button, button, Qt.KeyboardModifier.NoModifier)


def drag(viewport, from_y, to_y):
    """Press, move and release on the GL widget, through the filter."""
    gl = viewport._gl_widget
    for kind, y in ((QEvent.Type.MouseButtonPress, from_y),
                    (QEvent.Type.MouseMove, to_y),
                    (QEvent.Type.MouseButtonRelease, to_y)):
        viewport.eventFilter(gl, mouse(gl, kind, y))


# ── Millimetres per pixel ─────────────────────────────────────────────────────

def test_the_conversion_is_the_perspective_one(viewport):
    """``2 * distance * tan(fov / 2) / height``, in the plane the camera
    is looking at — which is where the part is, because the camera was
    fitted to it. Asserted against the arithmetic rather than a recorded
    number so a changed camera does not silently change the gesture."""
    gl = viewport._gl_widget
    expected = (2000.0 * 0.35 * math.tan(math.radians(45.0) / 2.0)
                / gl.height())
    assert viewport.mm_per_pixel() == pytest.approx(expected)


def test_zooming_in_makes_the_drag_finer(viewport):
    coarse = viewport.mm_per_pixel()
    viewport._gl_widget._camera.distance = 0.035
    assert viewport.mm_per_pixel() == pytest.approx(coarse / 10.0)


def test_a_widget_with_no_camera_cannot_say(viewport):
    """``_camera`` is private to the GPU seat's widget. When it is not
    there the gesture refuses rather than inventing a scale — the number
    it would invent goes straight into somebody's source."""
    viewport._gl_widget = QWidget()
    assert viewport.mm_per_pixel() is None


def test_no_gl_widget_cannot_say(viewport):
    viewport._gl_widget = None
    assert viewport.mm_per_pixel() is None


@pytest.mark.parametrize('distance,fov,height', [
    (0.0, 45.0, 600), (0.35, 0.0, 600), (0.35, 180.0, 600), (0.35, 45.0, 0),
])
def test_a_camera_that_makes_no_sense_cannot_say(viewport, distance, fov,
                                                 height):
    gl = viewport._gl_widget
    gl._camera.distance, gl._camera.fov = distance, fov
    gl.resize(800, height)
    assert viewport.mm_per_pixel() is None


# ── The mode, and the filter ──────────────────────────────────────────────────

def test_the_mode_is_off_to_start_with(viewport):
    assert viewport.gizmo_mode is False


def test_a_drag_with_the_mode_off_is_not_taken(viewport):
    """Orbiting is the GL widget's own, and the filter has to leave it
    alone or the 3D view stops turning."""
    gl = viewport._gl_widget
    seen = []
    viewport.feature_drag_delta.connect(seen.append)
    assert viewport.eventFilter(
        gl, mouse(gl, QEvent.Type.MouseButtonPress, 300)) is False
    drag(viewport, 300, 200)
    assert seen == []


def test_a_drag_with_the_mode_on_is_taken_and_measured(viewport):
    viewport.set_gizmo_mode(True)
    seen = []
    viewport.feature_drag_delta.connect(seen.append)
    drag(viewport, 300, 200)

    assert len(seen) == 1
    assert seen[0] == pytest.approx(100 * viewport.mm_per_pixel())


def test_up_is_longer(viewport):
    """A feature growing as the mouse rises is the mapping nobody has to
    learn. Item coordinates have Y down, so this is the sign that would
    be wrong if it were taken straight from the event."""
    viewport.set_gizmo_mode(True)
    seen = []
    viewport.feature_drag_delta.connect(seen.append)
    drag(viewport, 300, 400)
    assert seen and seen[0] < 0


def test_a_click_that_wobbled_writes_nothing(viewport):
    viewport.set_gizmo_mode(True)
    seen = []
    viewport.feature_drag_delta.connect(seen.append)
    drag(viewport, 300, 300 - (GIZMO_MIN_DRAG_PX - 1))
    assert seen == []


def test_turning_the_mode_off_gives_the_left_button_back(viewport):
    gl = viewport._gl_widget
    viewport.set_gizmo_mode(True)
    viewport.set_gizmo_mode(False)
    assert viewport.eventFilter(
        gl, mouse(gl, QEvent.Type.MouseButtonPress, 300)) is False


def test_turning_the_mode_off_mid_drag_drops_it(viewport):
    gl = viewport._gl_widget
    viewport.set_gizmo_mode(True)
    viewport.eventFilter(gl, mouse(gl, QEvent.Type.MouseButtonPress, 300))

    seen = []
    viewport.feature_drag_delta.connect(seen.append)
    viewport.set_gizmo_mode(False)
    viewport.set_gizmo_mode(True)
    viewport.eventFilter(gl, mouse(gl, QEvent.Type.MouseButtonRelease, 200))
    assert seen == []


def test_the_gizmo_takes_the_left_button_and_leaves_the_right(viewport):
    """Three gestures share one filter now — the gizmo drag, the right
    click and the right hold — and the gizmo must not swallow the right
    button on its way past.

    Asserted through the filter rather than through ``_gizmo_event``:
    which branch an event takes is the thing that was wrong when the
    menu and the pan fought."""
    viewport.set_gizmo_mode(True)
    gl = viewport._gl_widget
    seen = []
    viewport.viewport_menu_requested.connect(seen.append)

    def right(kind):
        point = QPointF(10.0, 20.0)
        return QMouseEvent(kind, point,
                           QPointF(gl.mapToGlobal(point.toPoint())),
                           Qt.MouseButton.RightButton,
                           Qt.MouseButton.RightButton,
                           Qt.KeyboardModifier.NoModifier)

    assert viewport.eventFilter(
        gl, right(QEvent.Type.MouseButtonPress)) is True
    assert viewport.eventFilter(
        gl, right(QEvent.Type.MouseButtonRelease)) is True
    assert len(seen) == 1, 'the gizmo ate the right button'


def test_qts_context_menu_event_is_swallowed_while_the_gizmo_is_on(viewport):
    viewport.set_gizmo_mode(True)
    seen = []
    viewport.viewport_menu_requested.connect(seen.append)
    event = QEvent(QEvent.Type.ContextMenu)
    assert viewport.eventFilter(viewport._gl_widget, event) is True
    assert seen == []


def test_a_drag_the_view_cannot_measure_says_so_rather_than_guessing(
        viewport):
    viewport.set_gizmo_mode(True)
    viewport._gl_widget._camera = None

    said, seen = [], []
    viewport.status_message.connect(said.append)
    viewport.feature_drag_delta.connect(seen.append)
    drag(viewport, 300, 200)

    assert seen == []
    assert said and 'how far a pixel is' in said[0]


# ── All the way into the editor ───────────────────────────────────────────────

@pytest.fixture
def window(qapp, monkeypatch):
    w = KenformaMainWindow()
    w._editor.setText(PART)
    w._last_part = FakePart(quarter_inch_boss())
    w._ran = []
    monkeypatch.setattr(w, '_run_now', lambda: w._ran.append(True))
    yield w
    closing(w, destroy=True)


def test_a_drag_rewrites_the_selected_features_constant(window):
    window._on_feature_selected('Boss1')
    window._on_feature_dragged(6.35)            # 0.25 in → 0.5 in
    assert 'THICK = 0.5 * inch' in window._editor.text()
    assert window._dirty is True
    assert window._ran == [True]


def test_the_delta_is_added_to_what_the_run_built_not_to_the_source(window):
    """The source says THICK and the run says 6.35 mm. Adding the drag
    to the built value is what makes the gesture agree with what is on
    screen when the constant is shared or scaled."""
    window._on_feature_selected('Boss1')
    window._on_feature_dragged(-3.175)          # 0.25 in → 0.125 in
    assert 'THICK = 0.125 * inch' in window._editor.text()


def test_no_selection_writes_nothing(window):
    before = window._editor.text()
    window._on_feature_dragged(6.35)
    assert window._editor.text() == before
    assert window._ran == []


def test_a_feature_with_no_length_writes_nothing(window):
    window._last_part = FakePart(FakeFeature(kind='revolve', name='Rev1',
                                             angle=90))
    window._on_feature_selected('Rev1')
    before = window._editor.text()
    window._on_feature_dragged(6.35)
    assert window._editor.text() == before


def test_a_parameter_with_no_unit_on_it_writes_nothing(window):
    """Strict units. A bare float could be anything, and guessing
    millimetres is how a part grows by 25.4x."""
    window._last_part = FakePart(FakeFeature(depth=6.35))
    window._on_feature_selected('Boss1')
    before = window._editor.text()
    window._on_feature_dragged(6.35)
    assert window._editor.text() == before


def test_a_refusal_leaves_the_editor_alone(window):
    window._editor.setText(PART.replace('depth=THICK', 'depth=THICK / 2'))
    before = window._editor.text()
    window._on_feature_selected('Boss1')
    window._on_feature_dragged(6.35)
    assert window._editor.text() == before
    assert window._ran == []


# ── The ring entry ────────────────────────────────────────────────────────────

def keys(entries):
    return [str(getattr(e, 'key', '')) for e in entries]


def test_the_ring_offers_the_gizmo_on_a_part_run(window):
    window._on_feature_selected('Boss1')
    assert 'drag_feature' in keys(window._viewport_ring_entries())


def test_the_entry_names_the_parameter_it_would_drag(window):
    window._on_feature_selected('Boss1')
    entry = next(e for e in window._viewport_ring_entries()
                 if e.key == 'drag_feature')
    assert entry.label == 'Drag depth'
    assert entry.enabled


def test_the_entry_is_disabled_with_a_reason_until_a_feature_is_picked(
        window):
    entry = next(e for e in window._viewport_ring_entries()
                 if e.key == 'drag_feature')
    assert not entry.enabled
    assert 'Select a feature' in entry.tooltip


def test_an_assembly_run_keeps_the_direction_and_darkens_it(window):
    """**Changed in U2 step 5, reversing a decision — see below.**

    This used to assert the entry was *absent* in an assembly, on the
    rule that "a direction that is always dead teaches the hand
    nothing". That rule is about one run considered alone, and its cost
    only shows across runs: dropping four of the six entries made the
    ring 2 or 4 items, so the third direction was Transparent in an
    assembly and Drag dimension in a part editor. A ring exists so a
    hand can learn a direction; one that changes meaning is worse than
    one that is sometimes dark.

    So every direction is always present now, and an assembly says what
    to do instead — open a part — rather than what is missing.
    """
    window._mate_result = SimpleNamespace(assembly=object())
    entry = next(e for e in window._viewport_ring_entries()
                 if e.key == 'drag_feature')
    assert not entry.enabled
    assert 'assembly' in entry.tooltip


def test_choosing_it_turns_the_mode_on_and_off(window):
    from kenforma.ui.radial_menu_model import RadialItem

    window._on_feature_selected('Boss1')
    window._act_on_viewport_entry(RadialItem('drag_feature', 'Drag depth'))
    assert window._viewport.gizmo_mode is True
    window._act_on_viewport_entry(RadialItem('drag_feature', 'Drag depth'))
    assert window._viewport.gizmo_mode is False
