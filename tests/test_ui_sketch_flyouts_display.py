"""Sketch Line/Rectangle/Arc flyout window routes. QUICK_XVFB_EXTRA."""
from __future__ import annotations

import os

import numpy as np
import pytest

from ._qt import require_editor_qt, shots_dir
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                # noqa: E402

from kenforma.runner import KenformaRunner                     # noqa: E402
from kenforma.solver.solver import entity_dof                  # noqa: E402
from kenforma.ui.context_menu import EMPTY, Target             # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow          # noqa: E402
from kenforma.ui.sketch_constraint import overlay_entities     # noqa: E402
from kenforma.ui.sketch_emit import apply_stroke               # noqa: E402
from kenforma.ui.sketch_flyouts import remembered  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard      # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay, _build_projection  # noqa: E402
from kenforma.ui.sketch_typed_dimension import (               # noqa: E402
    apply_typed_length_constraint,
)
from kenforma.units import execute_kenforma_source             # noqa: E402

pytestmark = pytest.mark.display

# Behaviour mutants (killed by the named test, not a source grep):
# nohint            test_stage_hint_reaches_status_bar
# nodraftdraw       test_three_point_preview_paints_chain
# cornerwidthsign   test_typed_width_lands_on_hover_side
# midmirror         test_ui_sketch_flyouts.py midpoint off-origin pin
# silent3pt         test_three_point_arc_refuses_collinear_coincident_zero_sweep
# nowindow3pt       test_three_point_arc_window_clicks_undo_esc_and_dof
BLANK = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\npart = Part(name='plate')\n"
)
STAGE1 = '3 Point Corner Rectangle: click the second corner.'


class _Cam:
    def __init__(self):
        self._pos = np.array([0.0, -0.15, 0.15], dtype=np.float64)
        self.target = np.array([0.02, 0.0, 0.0], dtype=np.float64)
        self.fov = 45.0
        self.distance = 0.22

    def position(self):
        return self._pos


class _Lines:
    def __init__(self):
        self.n = 0

    def setPen(self, *args):
        return None

    def setBrush(self, *args):
        return None

    def drawLine(self, *args):
        self.n += 1


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])


def _window(tmp_path, monkeypatch):
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    w = KenformaMainWindow()
    w._last_part = object()
    w._run_now = lambda: None
    w._editor.setText(BLANK)
    w.show()
    QApplication.processEvents()
    w._sketch_on_standard('xy')
    assert w._viewport.sketch_plane is not None
    return w, store


def _overlay(w):
    ov = w._viewport._sketch_overlay()
    if ov is None:
        ov = SketchOverlay()
        gl = getattr(w._viewport, '_gl_widget', None)
        if gl is None:
            class _GL:
                pass
            gl = _GL()
            w._viewport._gl_widget = gl
        gl._overlay = ov
    placed = w._viewport.sketch_plane
    ov.set_sketch_frame(placed.frame, placed.identifier)
    ov.set_camera(_Cam())
    return ov


def _arm(w, family, tool):
    by = {b._flyout_family: b for b in w._sketch_flyout_buttons}
    by[family]._flyout_actions[tool].trigger()
    return w._viewport._draw_session


def _click(w, session, uv, px):
    session.press(uv, px)
    session.release(uv, px)
    w._viewport._show_sketch_draft(session.draft)


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _viewport_click(w, uv, pos, *, drag_pos=None):
    """One left click (or press-drag-release) through the viewport filter."""
    vp = w._viewport
    gl = vp._gl_widget
    vp._uv_at_event = lambda _e, point=uv: point
    press = _mouse(
        QEvent.Type.MouseButtonPress, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    assert vp.eventFilter(gl, press) is True
    if drag_pos is not None:
        move = _mouse(
            QEvent.Type.MouseMove, drag_pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
        assert vp.eventFilter(gl, move) is True
        pos = drag_pos
    release = _mouse(
        QEvent.Type.MouseButtonRelease, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert vp.eventFilter(gl, release) is True


def _ctrl_z(w):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            w._editor,
            QKeyEvent(kind, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier,
                      '', False, 1))


def _esc(w):
    QApplication.sendEvent(
        w,
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                  Qt.KeyboardModifier.NoModifier))


def _teardown(w):
    """Close the window and drop xcb leftover grab / modifiers.

    ``sendEvent`` of Control+Z leaves Control in
    ``QApplication.keyboardModifiers()`` on xcb. Viewport
    ``_modifiers_of`` ORs that onto the next mouse event, so
    Alt+left is treated as Ctrl+Alt and does not orbit.
    """
    app = QApplication.instance()
    try:
        for button in getattr(w, '_sketch_flyout_buttons', ()) or ():
            getter = getattr(button, 'menu', None)
            menu = getter() if callable(getter) else None
            if menu is not None:
                menu.close()
    except (AttributeError, RuntimeError):
        pass
    grab = QWidget.mouseGrabber()
    if grab is not None:
        try:
            grab.releaseMouse()
        except RuntimeError:
            pass
    closing(w, destroy=True)
    mods = app.keyboardModifiers() if app is not None else None
    if mods:
        sink = QWidget()
        try:
            pairs = (
                (Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier),
                (Qt.Key.Key_Alt, Qt.KeyboardModifier.AltModifier),
                (Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier),
                (Qt.Key.Key_Meta, Qt.KeyboardModifier.MetaModifier),
            )
            for key, bit in pairs:
                if mods & bit:
                    QApplication.sendEvent(
                        sink, QKeyEvent(QEvent.Type.KeyPress, key, bit))
                    QApplication.sendEvent(
                        sink, QKeyEvent(QEvent.Type.KeyRelease, key,
                                        Qt.KeyboardModifier.NoModifier))
        finally:
            sink.close()
            sink.deleteLater()
    if app is not None:
        app.processEvents()


def test_toolbar_memory_chords_canvas_and_arc_tips(qapp, tmp_path, monkeypatch):
    w, store = _window(tmp_path, monkeypatch)
    try:
        assert w._sketch_toolbar.isVisible()
        by = {b._flyout_family: b for b in w._sketch_flyout_buttons}
        assert by['line'].text() == 'Line'
        assert by['rectangle'].text() == 'Rectangle'
        assert by['arc'].text() == 'Arc'
        by['line'].menu().actions()[2].trigger()
        assert w._viewport.sketch_tool == 'midpoint_line'
        assert remembered('line', store) == 'midpoint_line'
        assert by['line'].defaultAction().text() == 'Midpoint Line'
        assert by['line'].text() == 'Line'
        w._viewport_key_filter.eventFilter(w._viewport, QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_L, Qt.KeyboardModifier.NoModifier))
        assert w._viewport.sketch_tool == 'midpoint_line'
        by['line']._flyout_actions['centerline'].trigger()
        assert w._viewport.sketch_tool == 'centerline'
        w._viewport_key_filter.eventFilter(w._viewport, QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_L, Qt.KeyboardModifier.NoModifier))
        assert w._viewport.sketch_tool == 'line'
        by['rectangle']._flyout_actions['parallelogram'].trigger()
        w._viewport_key_filter.eventFilter(w._viewport, QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_R, Qt.KeyboardModifier.NoModifier))
        assert w._viewport.sketch_tool == 'parallelogram'
        assert by['rectangle'].defaultAction().text() == 'Parallelogram'
        w._act_on_viewport_entry(next(
            e for e in w._entries_for_target(Target(EMPTY)) if e.label == 'Line'))
        assert w._viewport.sketch_tool == 'line'
        assert remembered('line', store) == 'line'
        menu = by['arc'].menu()
        assert menu.toolTipsVisible() is True
        labels = {act.text(): act for act in menu.actions()}
        assert 'Tangent Arc' in labels
        assert labels['Tangent Arc'].isEnabled() is True
        assert labels['Tangent Arc'].toolTip() == (
            'Tangent Arc: endpoint of a line or arc, then the end')
        assert labels['3 Point Arc'].isEnabled() is True
        assert labels['3 Point Arc'].toolTip() == (
            '3 Point Arc: start, end, then a point on the arc')
        labels['3 Point Arc'].trigger()
        assert w._viewport.sketch_tool == 'three_point_arc'
        assert remembered('arc', store) == 'three_point_arc'
        assert by['arc'].defaultAction().text() == '3 Point Arc'
    finally:
        _teardown(w)


def test_stage_hint_reaches_status_bar(qapp, tmp_path, monkeypatch):
    w, _store = _window(tmp_path, monkeypatch)
    try:
        _overlay(w)
        session = _arm(w, 'rectangle', 'three_point_corner_rectangle')
        _click(w, session, (0.0, 0.0), (0.0, 0.0))
        assert w._statusbar._msg_label.text() == STAGE1
    finally:
        _teardown(w)


def test_three_point_preview_paints_chain(qapp, tmp_path, monkeypatch):
    w, _store = _window(tmp_path, monkeypatch)
    try:
        ov = _overlay(w)
        session = _arm(w, 'rectangle', 'three_point_corner_rectangle')
        _click(w, session, (0.0, 0.0), (0.0, 0.0))
        _click(w, session, (0.04, 0.0), (40.0, 0.0))
        session.move((0.02, 0.02), (20.0, 20.0))
        w._viewport._show_sketch_draft(session.draft)
        draft = ov._draft
        assert draft is not None and len(getattr(draft, 'points', ()) or ()) >= 4
        painter = _Lines()
        ov._draw_draft(painter, _build_projection(_Cam(), 400, 300), 400, 300)
        assert painter.n >= 3
    finally:
        _teardown(w)


def test_typed_width_lands_on_hover_side(qapp, tmp_path, monkeypatch):
    w, _store = _window(tmp_path, monkeypatch)
    try:
        _overlay(w)
        session = _arm(w, 'rectangle', 'three_point_corner_rectangle')
        _click(w, session, (0.0, 0.0), (0.0, 0.0))
        _click(w, session, (0.04, 0.0), (40.0, 0.0))
        session.move((0.02, -0.01), (20.0, -10.0))
        w._viewport._show_sketch_draft(session.draft)
        stroke = session.apply_number(0.02)
        geo = apply_stroke(w._editor.text(), place_on_standard('xy'), stroke)
        dim = apply_typed_length_constraint(
            geo.text, place_on_standard('xy'), stroke, '20', geo.created)
        sketch = execute_kenforma_source(dim.text)['sketch']()
        KenformaRunner()._check_sketch(sketch)
        c = sketch._points['C']
        assert c.y < 0
        l1, l2 = list(sketch._lines.values())[:2]
        e1 = ((l1.end.x - l1.start.x) ** 2 + (l1.end.y - l1.start.y) ** 2) ** 0.5
        e2 = ((l2.end.x - l2.start.x) ** 2 + (l2.end.y - l2.start.y) ** 2) ** 0.5
        assert (round(e1 * 1000, 9), round(e2 * 1000, 9)) == (40.0, 20.0)
        assert geo.created == ('L2',)
    finally:
        _teardown(w)


def test_three_point_arc_hint_and_flyout_render(qapp, tmp_path, monkeypatch):
    w, store = _window(tmp_path, monkeypatch)
    try:
        _overlay(w)
        session = _arm(w, 'arc', 'three_point_arc')
        assert w._viewport.sketch_tool == 'three_point_arc'
        assert remembered('arc', store) == 'three_point_arc'
        _click(w, session, (0.0, 0.0), (0.0, 0.0))
        assert w._statusbar._msg_label.text() == '3 Point Arc: click the end.'
        shots = shots_dir(tmp_path)
        tb = w._sketch_toolbar
        tb.show()
        QApplication.processEvents()
        grab = tb.grab()
        assert grab.width() >= 60 and grab.height() >= 20
        assert grab.save(os.path.join(shots, 'sketch_flyout_toolbar.png'))
        by = {b._flyout_family: b for b in w._sketch_flyout_buttons}
        for family, name in (
                ('line', 'sketch_flyout_line_menu.png'),
                ('rectangle', 'sketch_flyout_rectangle_menu.png'),
                ('arc', 'sketch_flyout_arc_menu.png')):
            menu = by[family].menu()
            menu.popup(QPoint(80, 80))
            QApplication.processEvents()
            grabbed = menu.grab()
            # Three live Arc rows paint a real menu on hardware xvfb.
            assert grabbed.width() > 80 and grabbed.height() >= 40
            if family == 'arc':
                assert [act.text() for act in menu.actions()] == [
                    'Centerpoint Arc', 'Tangent Arc', '3 Point Arc']
            assert grabbed.save(os.path.join(shots, name))
            menu.close()
    finally:
        _teardown(w)


def test_three_point_arc_refuses_collinear_coincident_zero_sweep(
        qapp, tmp_path, monkeypatch):
    w, _store = _window(tmp_path, monkeypatch)
    try:
        _overlay(w)
        _arm(w, 'arc', 'three_point_arc')
        assert w._viewport.sketch_draw_mode is True
        setter = getattr(w._viewport, 'set_sketch_snap', None)
        if callable(setter):
            setter(False)
        _viewport_click(w, (0.0, 0.0), QPointF(200.0, 200.0))
        _viewport_click(w, (0.02, 0.0), QPointF(260.0, 200.0))
        _viewport_click(w, (0.01, 0.0), QPointF(230.0, 200.0))
        assert w._statusbar._msg_label.text() == (
            'The three points are in a line. Pick a point off the chord.')
        assert w._viewport._draw_session.pending is True
        _esc(w)
        _viewport_click(w, (0.0, 0.0), QPointF(200.0, 200.0))
        _viewport_click(w, (0.0, 0.0), QPointF(200.0, 200.0))
        assert w._statusbar._msg_label.text() == (
            'The start and end are the same point. Pick a different end.')
        _esc(w)
        _viewport_click(w, (0.0, 0.0), QPointF(200.0, 200.0))
        _viewport_click(w, (0.02, 0.0), QPointF(260.0, 200.0))
        _viewport_click(w, (0.01, 100.0), QPointF(230.0, 20.0))
        assert w._statusbar._msg_label.text() == (
            'That arc has no sweep. Pick a point that bends the chord.')
        assert w._viewport._draw_session.pending is True
        assert 'sk.arc(' not in w._editor.text()
    finally:
        _teardown(w)


def test_three_point_arc_window_clicks_undo_esc_and_dof(
        qapp, tmp_path, monkeypatch):
    w, _store = _window(tmp_path, monkeypatch)
    try:
        _overlay(w)
        _arm(w, 'arc', 'three_point_arc')
        setter = getattr(w._viewport, 'set_sketch_snap', None)
        if callable(setter):
            setter(False)
        before = w._editor.text()
        before_chip = w._viewport._dof.chip_text()
        _viewport_click(w, (0.0, 0.0), QPointF(200.0, 200.0))
        _viewport_click(w, (0.02, 0.0), QPointF(260.0, 200.0))
        assert w._viewport._draw_session.pending is True
        _esc(w)
        assert w._editor.text() == before
        assert w._viewport._draw_session.pending is False
        p1, p2, p3 = (0.0, 0.0), (0.02, 0.0), (0.01, 0.01)
        _viewport_click(w, p1, QPointF(200.0, 200.0))
        _viewport_click(w, p2, QPointF(260.0, 200.0))
        _viewport_click(
            w, p3, QPointF(230.0, 160.0), drag_pos=QPointF(230.0, 140.0))
        text = w._editor.text()
        assert 'sk.arc(' in text
        sketch = execute_kenforma_source(text)['sketch']()
        KenformaRunner()._check_sketch(sketch)
        from kenforma.ui.sketch_draw import three_point_arc_locus
        centre, radius, _start, _sweep = three_point_arc_locus(p1, p2, p3)
        arc = next(iter(sketch._arcs.values()))
        assert abs(arc.radius - radius) < 1e-9
        assert abs(arc.center.x - centre[0]) < 1e-9
        assert abs(arc.center.y - centre[1]) < 1e-9
        w._viewport._dof.load_part(sketch)
        w._viewport._dof.flush()
        w._viewport._publish_dof_chrome()
        chip = w._viewport._dof.chip_text()
        report = entity_dof(sketch)
        assert chip == f'{int(report.total_dof)} DOF left'
        assert chip != before_chip
        _ctrl_z(w)
        assert w._editor.text() == before
        assert 'sk.arc(' not in w._editor.text()
    finally:
        _teardown(w)


def test_three_point_arc_committed_overlay_render(qapp, tmp_path, monkeypatch):
    w, _store = _window(tmp_path, monkeypatch)
    try:
        ov = _overlay(w)
        _arm(w, 'arc', 'three_point_arc')
        setter = getattr(w._viewport, 'set_sketch_snap', None)
        if callable(setter):
            setter(False)
        p1, p2, p3 = (0.0, 0.0), (0.02, 0.0), (0.01, -0.005)
        _viewport_click(w, p1, QPointF(200.0, 200.0))
        _viewport_click(w, p2, QPointF(260.0, 200.0))
        _viewport_click(w, p3, QPointF(230.0, 240.0))
        assert 'sk.arc(' in w._editor.text()
        entities = overlay_entities(
            w._editor.text(), w._viewport.sketch_plane)
        arcs = [e for e in entities if getattr(e, 'kind', '') == 'arc']
        assert len(arcs) == 1
        ov.set_committed_entities(entities)
        ov.resize(480, 320)
        pix = QPixmap(ov.size())
        pix.fill(QColor('white'))
        ov.render(pix)
        shots = shots_dir(tmp_path)
        path = os.path.join(shots, 'sketch_three_point_arc_committed.png')
        assert pix.save(path)
        img = pix.toImage()
        ink = 0
        for y in range(0, img.height(), 4):
            for x in range(0, img.width(), 4):
                if img.pixelColor(x, y).name() != '#ffffff':
                    ink += 1
        assert ink > 10
    finally:
        _teardown(w)
