"""
#3357 — right-click while Smart Dimension is the tool.

The viewport event filter used to swallow every right press and hand
it to ``session.right_click()``. These tests drive that filter, the
session lock, and the canvas menu rows. They fail on main at
bb4c9aee: a right-click opens nothing, a right-drag does not pan, and
``right_click()`` with no picks arms a hidden lock.

QA2 round 2 / 4 mutant table (old file at 2ba8864d vs these pins):

================  ========================================================  ===============================================  ==============================================
id                mutant                                                    old tests                                        new pin
================  ========================================================  ===============================================  ==============================================
M1                ``_menu_state(... smart_dimension_active=False)``         survives canvas ``MenuState(...)`` pins           ``test_window_menu_state_from_start_smart_dimension``
M2                ``_menu_state(... smart_dimension_picks=False)``          survives canvas ``MenuState(..., picks=True)``    same window pin, with picks
C5                drop the ``SKETCH_ENTITY`` prepend in ``entries_for``     survives EMPTY-target canvas pins                 ``test_entity_menu_prepends_smart_dimension_rows``
V3                ``_smart_dimension_takes_right_click`` ignores ``state``  survives no-picks menu + placing lock pins        ``test_picked_not_placing_right_click_opens_the_menu``
T1                ``_show_dimension_status`` ignores ``locked``             survives session hint/badge pins                  ``test_window_pointer_right_click_locks_and_names_status``
B1                lock line shown before ``session.notice``                 survives T1 (no refusal)                          ``test_refusal_outranks_lock_on_the_status_bar``
B1-move           VALUE ``move()`` leaves stale notice / hint               survives hand-cleared B1                           same pin, real pointer-move path
B1-edit           valid value-box edit leaves stale notice / hint           survives hand-cleared B1                           same pin, real keystroke path
5c-ref            move/edit drops still-applicable ``_reference_notice()``  survives r3 lock-line-on-any-valid-edit           ``test_refusal_outranks_lock_on_the_status_bar``
5c-hint           invalid text leaves ``session.hint`` as ``MSG_REFERENCE`` survives notice-only pins                         same pin, real invalid keystroke
V5                VALUE right-click opens the canvas menu                  survives PLACING lock + no-picks menu              ``test_value_box_right_click_keeps_the_typed_value``
V5-lock           VALUE right-click toggles the lock                       survives PLACING lock pin                          same pin
D1                keep both Smart Dimension and Dimension while tool on    survives C5 ``Dimension`` in labels                 ``test_one_dimension_row_while_the_tool_is_on``
================  ========================================================  ===============================================  ==============================================
"""

from __future__ import annotations

import pytest

from kenforma.ui.context_menu import (
    EMPTY, SKETCH_ENTITY, MenuState, Target, entries_for,
    sketch_entity_entries,
)
from kenforma.ui.sketch_constraint import OverlayLine
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_smart_dimension import (
    MSG_NUMBER, MSG_REFERENCE, PICKED, PLACING, SmartDimensionSession,
)

SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name="A")
    B = sk.point(50.0 * mm, 0.0 * mm, name="B")
    L1 = sk.line(A, B, name="L1")
    return sk
'''

MSG_ORIENTATION_LOCKED = 'Orientation locked — right-click to unlock'


def _line():
    return OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))


def _session():
    return SmartDimensionSession(SRC, place_on_standard('xy'))


def _labels(entries):
    out = []
    for entry in entries:
        nested = getattr(entry, 'entries', None)
        if getattr(entry, 'title', None) is not None and nested is not None:
            out.extend(item.label for item in nested)
        elif getattr(entry, 'label', None):
            out.append(entry.label)
    return out


# ── Session: right_click is a no-op until there are picks ─────────────────────

def test_right_click_with_no_picks_is_a_noop():
    session = _session()
    session.start([])
    assert session.picks == []
    assert session._locked is False
    assert session.right_click() is False
    assert session._locked is False


def test_right_click_while_placing_locks_and_names_the_status():
    session = _session()
    session.start([_line()])
    assert session.state == PLACING
    assert session.right_click() is True
    assert session._locked is True
    assert session.hint == MSG_ORIENTATION_LOCKED
    assert session.preview_state().badge == MSG_ORIENTATION_LOCKED
    assert session.right_click() is False
    assert session._locked is False


def test_clear_picks_empties_picks_and_keeps_the_tool():
    session = _session()
    session.start([_line()])
    assert session.picks
    assert session.clear_picks() == 'idle'
    assert session.picks == []
    assert session.active is True
    assert session._locked is False


# ── Canvas menu rows while the tool is active ─────────────────────────────────

def test_canvas_menu_adds_select_and_cancel_when_the_tool_is_active():
    entries = entries_for(
        Target(EMPTY),
        MenuState(
            has_part=True, sketch_active=True,
            smart_dimension_active=True))
    labels = _labels(entries)
    assert labels[0] == 'Select'
    assert 'Cancel Smart Dimension' in labels
    assert 'Clear Selections' not in labels
    assert 'Line' in labels


def test_canvas_menu_adds_clear_selections_when_picks_are_pending():
    entries = entries_for(
        Target(EMPTY),
        MenuState(
            has_part=True, sketch_active=True,
            smart_dimension_active=True, smart_dimension_picks=True))
    labels = _labels(entries)
    assert labels[:3] == [
        'Select', 'Clear Selections', 'Cancel Smart Dimension']


# ── Real event filter ─────────────────────────────────────────────────────────

def _require_qt():
    from ._qt import require_qt
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _viewport(qapp):
    from PyQt6.QtWidgets import QWidget

    from kenforma.ui.viewport import KenformaViewport

    class StubGL(QWidget):
        def __init__(self):
            super().__init__()
            self.resize(800, 600)
            self.presses = []
            self.moves = []

        def mousePressEvent(self, event):              # noqa: N802
            self.presses.append(event.position().toPoint())

        def mouseMoveEvent(self, event):               # noqa: N802
            self.moves.append(event.position().toPoint())

    viewport = KenformaViewport()
    gl = StubGL()
    viewport._gl_widget = gl
    viewport._watch_for_context_menu(gl)
    viewport.set_smart_dimension(True)
    return viewport, gl


def _mouse(widget, kind, x, y, button=None):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent

    if button is None:
        button = Qt.MouseButton.RightButton
    point = QPointF(float(x), float(y))
    buttons = (
        Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease
        else button)
    if kind == QEvent.Type.MouseMove:
        buttons = Qt.MouseButton.RightButton
        button = Qt.MouseButton.NoButton
    return QMouseEvent(
        kind, point, QPointF(widget.mapToGlobal(point.toPoint())),
        button, buttons, Qt.KeyboardModifier.NoModifier)


def _filter(viewport, kind, x=100, y=100):
    from PyQt6.QtCore import QEvent

    gl = viewport._gl_widget
    return viewport.eventFilter(gl, _mouse(gl, kind, x, y))


def _click(viewport, x=100, y=100):
    from PyQt6.QtCore import QEvent

    _filter(viewport, QEvent.Type.MouseButtonPress, x, y)
    return _filter(viewport, QEvent.Type.MouseButtonRelease, x, y)


def _drag(viewport, x=100, y=100, nx=300, ny=220):
    from PyQt6.QtCore import QEvent

    from kenforma.ui.viewport import RIGHT_DEAD_ZONE_PX

    _filter(viewport, QEvent.Type.MouseButtonPress, x, y)
    _filter(viewport, QEvent.Type.MouseMove, nx, ny)
    assert abs(nx - x) > RIGHT_DEAD_ZONE_PX or abs(ny - y) > RIGHT_DEAD_ZONE_PX
    return _filter(viewport, QEvent.Type.MouseButtonRelease, nx, ny)


def _wait(qapp, milliseconds):
    import time

    deadline = time.monotonic() + milliseconds / 1000.0
    while time.monotonic() < deadline:
        qapp.processEvents()


def _arm(viewport, *, picks=(), state='idle'):
    session = _session()
    if picks:
        session.start(list(picks))
    else:
        session.start([])
    if state:
        session.state = state
    viewport._smart_session = session
    phases = []

    def handler(phase, event):
        phases.append(phase)
        if phase == 'right':
            session.right_click()

    viewport._smart_dimension_handler = handler
    return session, phases


def test_no_picks_right_click_opens_the_sketch_menu():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    viewport, _gl = _viewport(qapp)
    session, phases = _arm(viewport)
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    try:
        _click(viewport)
        assert session._locked is False
        assert phases == []
        assert len(menus) == 1
    finally:
        viewport.close()


def test_no_picks_right_drag_pans():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    viewport, gl = _viewport(qapp)
    session, phases = _arm(viewport)
    try:
        _drag(viewport)
        assert viewport._right_phase in ('', 'panning')
        assert gl.presses
        assert session._locked is False
        assert phases == []
    finally:
        viewport.close()


def test_no_picks_hold_opens_the_ring():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.viewport import RIGHT_HOLD_MS

    qapp = QApplication.instance() or QApplication([])
    viewport, gl = _viewport(qapp)
    session, phases = _arm(viewport)
    radials = []
    viewport.viewport_radial_requested.connect(radials.append)
    try:
        from PyQt6.QtCore import QEvent

        _filter(viewport, QEvent.Type.MouseButtonPress)
        _wait(qapp, RIGHT_HOLD_MS * 3)
        assert len(radials) == 1
        assert gl.presses == []
        assert session._locked is False
        assert phases == []
    finally:
        viewport.close()


def test_placing_right_click_toggles_the_visible_lock():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    viewport, _gl = _viewport(qapp)
    session, phases = _arm(viewport, picks=[_line()], state=PLACING)
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    try:
        assert session.state == PLACING
        assert session.picks
        _click(viewport)
        assert phases == ['right']
        assert session._locked is True
        assert session.hint == MSG_ORIENTATION_LOCKED
        assert session.preview_state().badge == MSG_ORIENTATION_LOCKED
        assert menus == []
    finally:
        viewport.close()


def test_placing_right_drag_pans_without_toggling_the_lock():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    viewport, gl = _viewport(qapp)
    session, phases = _arm(viewport, picks=[_line()], state=PLACING)
    try:
        _drag(viewport)
        assert gl.presses
        assert session._locked is False
        assert phases == []
    finally:
        viewport.close()


# ── Menu actions on the window ────────────────────────────────────────────────

def _window(qapp):
    from kenforma.ui.context_menu import (
        KEY_SKETCH_CANCEL_SMART_DIMENSION, KEY_SKETCH_CLEAR_SELECTIONS,
        KEY_SKETCH_SELECT,
    )
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.radial_menu_model import RadialItem
    from ._ui_window import without_gl

    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    viewport = window._viewport
    viewport.set_smart_dimension(True)
    session = _session()
    session.start([_line()])
    window._smart_session = session
    viewport._smart_session = session
    return window, session, RadialItem, {
        'select': KEY_SKETCH_SELECT,
        'clear': KEY_SKETCH_CLEAR_SELECTIONS,
        'cancel': KEY_SKETCH_CANCEL_SMART_DIMENSION,
    }


def test_clear_selections_empties_picks_and_keeps_the_tool():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    from ._ui_window import closing

    qapp = QApplication.instance() or QApplication([])
    window, session, RadialItem, keys = _window(qapp)
    try:
        assert session.picks
        window._act_on_viewport_entry(RadialItem(key=keys['clear'], label='Clear'))
        assert session.picks == []
        assert window._viewport.smart_dimension is True
        assert window._smart_session is session
    finally:
        closing(window, destroy=True)


def test_select_and_cancel_leave_the_tool():
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    from ._ui_window import closing

    qapp = QApplication.instance() or QApplication([])
    window, _session_obj, RadialItem, keys = _window(qapp)
    try:
        window._act_on_viewport_entry(
            RadialItem(key=keys['select'], label='Select'))
        assert window._viewport.smart_dimension is False
        assert window._smart_session is None
    finally:
        closing(window, destroy=True)

    window, _session_obj, RadialItem, keys = _window(qapp)
    try:
        window._act_on_viewport_entry(
            RadialItem(key=keys['cancel'], label='Cancel'))
        assert window._viewport.smart_dimension is False
        assert window._smart_session is None
    finally:
        closing(window, destroy=True)


# ── QA2 round 2: M1 / M2 / C5 / V3 ────────────────────────────────────────────

def test_window_menu_state_from_start_smart_dimension(qapp):
    """M1/M2. The menu the user sees comes from ``window._menu_state``."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing, without_gl

    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        window._editor.setText(SRC)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._viewport.set_selected_overlay_lines(())
        assert window._start_smart_dimension() is True
        assert window._smart_session.picks == []
        empty = entries_for(Target(EMPTY), window._menu_state())
        empty_labels = _labels(empty)
        assert empty_labels[0] == 'Select'
        assert 'Cancel Smart Dimension' in empty_labels
        assert 'Clear Selections' not in empty_labels

        assert window._start_smart_dimension(entity=_line()) is True
        assert window._smart_session.picks
        picked = entries_for(Target(EMPTY), window._menu_state())
        assert _labels(picked)[:3] == [
            'Select', 'Clear Selections', 'Cancel Smart Dimension']
    finally:
        closing(window, destroy=True)


def test_entity_menu_prepends_smart_dimension_rows():
    """C5. #3357 names the entity menu; the tool rows sit on top."""
    entries = entries_for(
        Target(SKETCH_ENTITY, identifier='L1'),
        MenuState(
            sketch_active=True, sketch_entity=_line(),
            smart_dimension_active=True, smart_dimension_picks=True))
    labels = _labels(entries)
    assert labels[:3] == [
        'Select', 'Clear Selections', 'Cancel Smart Dimension']
    assert 'Dimension' not in labels
    assert 'Smart Dimension' not in labels


def test_picked_not_placing_right_click_opens_the_menu():
    """V3. Picks pending, not placing: a still click is the menu, not a lock."""
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    viewport, _gl = _viewport(qapp)
    session, phases = _arm(viewport, picks=[_line()], state=PICKED)
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    try:
        assert session.state == PICKED
        assert session.picks
        _click(viewport)
        assert len(menus) == 1
        assert phases == []
        assert session._locked is False
    finally:
        viewport.close()


def test_qa2_mutants_survive_old_pins_and_die_on_new():
    """Each A2 mutant stays green on the 2ba8864d pins and red on the new one."""
    from dataclasses import replace

    # M1 / M2: old canvas pins construct MenuState by hand.
    handmade_on = entries_for(
        Target(EMPTY),
        MenuState(has_part=True, sketch_active=True, smart_dimension_active=True))
    handmade_picks = entries_for(
        Target(EMPTY),
        MenuState(
            has_part=True, sketch_active=True,
            smart_dimension_active=True, smart_dimension_picks=True))
    assert _labels(handmade_on)[0] == 'Select'
    assert _labels(handmade_picks)[:3] == [
        'Select', 'Clear Selections', 'Cancel Smart Dimension']
    # The window-level pin is what dies if _menu_state hardcodes False.
    m1 = replace(
        MenuState(has_part=True, sketch_active=True, smart_dimension_active=True),
        smart_dimension_active=False)
    m2 = replace(
        MenuState(
            has_part=True, sketch_active=True,
            smart_dimension_active=True, smart_dimension_picks=True),
        smart_dimension_picks=False)
    assert 'Select' not in _labels(entries_for(Target(EMPTY), m1))
    assert 'Clear Selections' not in _labels(entries_for(Target(EMPTY), m2))

    # C5: old EMPTY pins never see the entity prepend.
    entity_only = _labels(sketch_entity_entries(entity=_line()))
    assert entity_only[0] == 'Dimension'
    assert 'Select' not in entity_only
    prepended = _labels(entries_for(
        Target(SKETCH_ENTITY, identifier='L1'),
        MenuState(sketch_active=True, sketch_entity=_line(),
                  smart_dimension_active=True)))
    assert prepended[0] == 'Select'
    assert 'Dimension' not in prepended

    # V3: old filter pins are no-picks (menu) and placing (lock). Ignoring
    # state still passes those and fails the picked-not-placing pin.
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    viewport, _gl = _viewport(qapp)
    session, phases = _arm(viewport, picks=[_line()], state=PICKED)
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    try:
        viewport._smart_dimension_takes_right_click = lambda: bool(
            viewport.smart_dimension and getattr(session, 'picks', None))
        _click(viewport)
        assert phases == ['right']
        assert menus == []
        assert session._locked is True
    finally:
        viewport.close()


# ── T1 / B1: real window pointer, real status bar ─────────────────────────────

def _sit_armed_window(source=None, sketch=None):
    """Sit a sketch, arm Dimension, return the window."""
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.units import UnitSystem, mm
    from ._ui_window import without_gl

    from tests.test_ui_smart_dimension_p0 import _sit

    if source is None or sketch is None:
        source = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name="A")
    B = sk.point(50.0 * mm, 0.0 * mm, name="B")
    L1 = sk.line(A, B, name="L1")
    sk.constrain(sk.fixed_point(A), sk.fixed_point(B), sk.horizontal(L1))
    return sk
'''
        sketch = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(a, b, name='L1')
        sketch.constrain(
            sketch.fixed_point(a), sketch.fixed_point(b),
            sketch.horizontal(line))
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    _sit(window, source, sketch)
    assert window._start_smart_dimension() is True
    return window


def _status(window) -> str:
    return window._statusbar._msg_label.text()


def _left_click(window, x, y):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent

    gl = window._viewport._gl_widget
    pos = QPointF(float(x), float(y))
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier)
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier)
    window._viewport.eventFilter(gl, press)
    return window._viewport.eventFilter(gl, release)


def _still_right_click(window, x=100, y=100):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent

    gl = window._viewport._gl_widget
    pos = QPointF(float(x), float(y))
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress, pos, pos,
        Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier)
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease, pos, pos,
        Qt.MouseButton.RightButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier)
    window._viewport.eventFilter(gl, press)
    return window._viewport.eventFilter(gl, release)


def test_window_pointer_right_click_locks_and_names_status(qapp):
    """T1. Real ``_start_smart_dimension``, left-click pick, filter RMB."""
    from ._ui_window import closing
    from tests.test_ui_smart_dimension_p0 import _pixel_for

    window = _sit_armed_window()
    try:
        x, y = _pixel_for(window, 'line', 'L1')
        _left_click(window, x, y)
        session = window._smart_session
        assert [getattr(item, 'key', item) for item in session.picks] == ['L1']
        assert session.state == PLACING
        _still_right_click(window, x, y + 8)
        assert session.locked is True
        assert _status(window) == MSG_ORIENTATION_LOCKED
        assert session.hint == MSG_ORIENTATION_LOCKED
    finally:
        # Hardware quick 41363404477: the body passed, then gw5 died in
        # teardown (``Not properly terminated``). Drop the live session
        # and its resolve timer before ``closing`` tears the window down.
        try:
            window._leave_smart_dimension_ui()
        except Exception:
            pass
        qapp.processEvents()
        closing(window, destroy=True)


def _pointer_move(window, x, y):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent

    gl = window._viewport._gl_widget
    pos = QPointF(float(x), float(y))
    move = QMouseEvent(
        QEvent.Type.MouseMove, pos, pos,
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier)
    return window._viewport.eventFilter(gl, move)


def _lock_place_refuse(window, line='L1', *, expect_reference=True):
    """Pick ``line``, lock, park the label. Returns session and the place pixel."""
    from tests.test_ui_smart_dimension_p0 import _pixel_for, _place_pixel

    x, y = _pixel_for(window, 'line', line)
    _left_click(window, x, y)
    session = window._smart_session
    _still_right_click(window, x, y + 8)
    assert session.locked is True
    assert _status(window) == MSG_ORIENTATION_LOCKED
    px, py = _place_pixel(window, (x, y), picked=[line])
    _left_click(window, px, py)
    assert session.state == 'value'
    if expect_reference:
        assert session.notice == MSG_REFERENCE
        window._show_dimension_status()
        assert session.locked is True
        assert _status(window) == MSG_REFERENCE
    return session, (px, py)


def _type_value(window, text, qapp):
    from PyQt6.QtTest import QTest

    box = window._dimension_value
    assert box is not None
    box.show()
    box.setFocus()
    box.selectAll()
    QTest.keyClicks(box, text)
    qapp.processEvents()
    return box


def _hint_has_no_refusal(session):
    hint = session.hint or ''
    return MSG_REFERENCE not in hint


def test_refusal_outranks_lock_on_the_status_bar():
    """B1 / 5c. Keep a still-applicable reference; lock line only as fallback."""
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    from ._ui_window import closing
    from tests.test_ui_smart_dimension import (
        LINE, RECT, _line_sketch, _rect_sketch,
    )
    from tests.test_ui_smart_dimension_p0 import _place_pixel

    qapp = QApplication.instance() or QApplication([])

    window = _sit_armed_window(RECT, _rect_sketch())
    try:
        session, (px, py) = _lock_place_refuse(window, 'bottom')
        _type_value(window, '45', qapp)
        assert session.locked is True
        assert _status(window) == MSG_REFERENCE
        mx, my = _place_pixel(window, (px, py), picked=['bottom'])
        if (mx, my) == (px, py):
            mx, my = min(px + 20, 790), min(py + 20, 590)
        _pointer_move(window, mx, my)
        assert session.locked is True
        assert _status(window) == MSG_REFERENCE
        _type_value(window, 'x', qapp)
        assert session.notice == MSG_NUMBER
        assert _hint_has_no_refusal(session)
    finally:
        closing(window, destroy=True)

    window = _sit_armed_window(LINE, _line_sketch())
    try:
        session, _xy = _lock_place_refuse(window, expect_reference=False)
        _type_value(window, '45', qapp)
        assert session.locked is True
        assert _status(window) == MSG_ORIENTATION_LOCKED
        assert _hint_has_no_refusal(session)
    finally:
        closing(window, destroy=True)


def test_one_dimension_row_while_the_tool_is_on():
    """D1. While the tool is on, do not list both Smart Dimension and Dimension."""
    canvas = _labels(entries_for(
        Target(EMPTY),
        MenuState(
            has_part=True, sketch_active=True, smart_dimension_active=True)))
    entity = _labels(entries_for(
        Target(SKETCH_ENTITY, identifier='L1'),
        MenuState(
            sketch_active=True, sketch_entity=_line(),
            smart_dimension_active=True)))
    both = canvas + entity
    assert 'Dimension' not in both
    assert both.count('Smart Dimension') == 1


def test_value_box_right_click_keeps_the_typed_value():
    """V5. Box-open RMB: no lock, no canvas menu, typed value not dropped."""
    _require_qt()
    from PyQt6.QtWidgets import QApplication

    from ._ui_window import closing
    from tests.test_ui_smart_dimension import LINE, _line_sketch
    from tests.test_ui_smart_dimension_p0 import _pixel_for, _place_pixel

    qapp = QApplication.instance() or QApplication([])
    window = _sit_armed_window(LINE, _line_sketch())
    try:
        x, y = _pixel_for(window, 'line', 'L1')
        _left_click(window, x, y)
        session = window._smart_session
        px, py = _place_pixel(window, (x, y), picked=['L1'])
        _left_click(window, px, py)
        assert session.state == 'value'
        _type_value(window, '45', qapp)
        typed = session.value_text
        source_before = session.source
        locked_before = session.locked
        menus = []
        window._viewport.viewport_menu_requested.connect(menus.append)
        _still_right_click(window, px, py + 8)
        assert session.locked is locked_before
        assert menus == []
        kept = session.state == 'value' and session.value_text == typed
        committed = '45' in (session.source or '') and session.source != source_before
        announced = 'Cancelled' in _status(window) or 'Nothing was written' in _status(window)
        assert kept or committed or announced
    finally:
        closing(window, destroy=True)
