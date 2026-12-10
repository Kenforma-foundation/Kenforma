"""Dynamic Mirror sketch tool: arm, emit, solve, undo, Esc, refusals.

Pure Python plus offscreen Qt. No new kernel API — emit is existing
``sk.*`` calls (the source, the mirror, and ``sk.symmetric``).
"""
from __future__ import annotations

import math

import pytest

from kenforma.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine, OverlayPoint
from kenforma.ui.sketch_draw import (
    SKETCH_TOOLS, TOOL_DYNAMIC_MIRROR, TOOL_LINE, TOOL_SELECT,
    SketchDrawSession, SketchStroke,
)
from kenforma.ui.sketch_dynamic_mirror import (
    ACTION_TEXT, MSG_NON_LINE, ON_AXIS_M, STATUS_ARMED, STATUS_ENDED,
    STATUS_PICK, STATUS_SKIPPED, TOOL_TIP, MirrorAxis, DynamicMirrorSession,
    apply_dynamic_mirror_stroke, axis_from_entity, axis_hatch_marks,
    mirror_draft, stroke_on_axis,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_flyouts import FAMILIES, HINTS
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.ui.sketch_snap import KIND_ON_CURVE, SnapTarget
from kenforma.units import execute_kenforma_source

AXIS = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "\n"
    "part = Part(name='plate')\n"
    "\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    O = sk.point(0.0 * mm, 0.0 * mm, name='O')\n"
    "    Y = sk.point(0.0 * mm, 20.0 * mm, name='Y')\n"
    "    AXIS = sk.line(O, Y, name='AXIS')\n"
    "    sk.construction(AXIS, name='CL')\n"
    "    return sk\n"
)


def _xy():
    return place_on_standard('xy')


def _axis():
    return OverlayLine(
        'AXIS', 'O', 'Y', (0.0, 0.0), (0.0, 0.02),
        construction_name='CL')


def _session():
    session = DynamicMirrorSession()
    got = session.arm(_axis())
    assert not isinstance(got, Refusal), got
    return session


def _line_stroke(start=(0.01, 0.0), end=(0.02, 0.005)):
    return SketchStroke('line', start, end)


def _circle_stroke(centre=(0.01, 0.005), radius=0.003):
    end = (centre[0] + radius, centre[1])
    return SketchStroke('circle', centre, end, radius)


def test_decision5_strings_are_pinned_literals():
    assert MSG_NON_LINE == (
        'Dynamic Mirror: pick a line or centerline as the axis')
    assert STATUS_PICK == (
        'Dynamic Mirror: pick a line or centerline as the axis. Esc ends.')
    assert STATUS_ARMED == (
        'Dynamic Mirror: axis armed. Draw a line, arc, circle, or '
        'rectangle. Esc ends.')
    assert STATUS_ENDED == 'Dynamic Mirror ended.'
    assert STATUS_SKIPPED == 'Dynamic Mirror: on-axis stroke, no copy.'
    assert ACTION_TEXT == '&Dynamic Mirror'
    assert TOOL_TIP == (
        'Dynamic Mirror: pick a line or centerline as the axis; each '
        'entity drawn after that is mirrored live.')


def test_tool_is_in_sketch_tools_and_flyouts_keep_four_families():
    assert TOOL_DYNAMIC_MIRROR == 'dynamic_mirror'
    assert TOOL_DYNAMIC_MIRROR in SKETCH_TOOLS
    assert set(FAMILIES) == {
        'line', 'rectangle', 'circle', 'arc', 'move', 'text',
    }
    assert TOOL_DYNAMIC_MIRROR not in {
        row[0] for rows in FAMILIES.values() for row in rows}
    assert HINTS['dynamic_mirror'][0] == (
        'Dynamic Mirror: pick a line or centerline as the axis.')
    session = SketchDrawSession(tool=TOOL_DYNAMIC_MIRROR)
    assert session.tool == TOOL_DYNAMIC_MIRROR
    assert session.press((0.01, 0.0), (10.0, 0.0)) is None
    assert session.release((0.02, 0.005), (20.0, 5.0)) is None


def test_y_axis_line_emits_mirror_and_two_symmetric():
    session = _session()
    got = apply_dynamic_mirror_stroke(AXIS, _xy(), _line_stroke(), session.axis)
    assert isinstance(got, SourceEdit), got
    body = got.text[got.text.index('def profile(sk):'):got.text.index('return sk')]
    assert body.count('sk.line(') == 3
    assert got.text.count('sk.symmetric(') == 2
    assert 'about=AXIS' in got.text
    ns = execute_kenforma_source(got.text)
    sk = ns['profile']()
    drawn = [
        ln for ln in sk._lines.values() if ln.name != 'AXIS']
    assert len(drawn) == 2
    starts = {(round(float(ln.start.x), 12), round(float(ln.start.y), 12))
              for ln in drawn}
    ends = {(round(float(ln.end.x), 12), round(float(ln.end.y), 12))
            for ln in drawn}
    assert (0.01, 0.0) in starts and (-0.01, 0.0) in starts
    assert (0.02, 0.005) in ends and (-0.02, 0.005) in ends
    result = ConstraintSolver().solve(sk)
    assert result.converged, result.errors
    for ln in drawn:
        sx, sy = float(ln.start.x), float(ln.start.y)
        ex, ey = float(ln.end.x), float(ln.end.y)
        image = next(
            other for other in drawn if other is not ln)
        assert abs(float(image.start.x) + sx) <= 1e-9
        assert abs(float(image.start.y) - sy) <= 1e-9
        assert abs(float(image.end.x) + ex) <= 1e-9
        assert abs(float(image.end.y) - ey) <= 1e-9


def test_circle_emits_mirror_and_equal_radius():
    session = _session()
    got = apply_dynamic_mirror_stroke(
        AXIS, _xy(), _circle_stroke(), session.axis)
    assert isinstance(got, SourceEdit), got
    assert got.text.count('sk.circle(') == 2
    assert got.text.count('sk.symmetric(') == 1
    assert 'sk.equal(' in got.text
    ns = execute_kenforma_source(got.text)
    sk = ns['profile']()
    circles = list(sk._circles.values())
    assert len(circles) == 2
    assert abs(float(circles[0].radius) - float(circles[1].radius)) <= 1e-12
    xs = {round(float(c.center.x), 12) for c in circles}
    assert 0.01 in xs and -0.01 in xs
    result = ConstraintSolver().solve(sk)
    assert result.converged, result.errors
    for c in circles:
        other = next(o for o in circles if o is not c)
        assert abs(float(other.center.x) + float(c.center.x)) <= 1e-9
        assert abs(float(other.center.y) - float(c.center.y)) <= 1e-9
        assert abs(float(other.radius) - float(c.radius)) <= 1e-9


def test_on_axis_line_writes_no_copy():
    session = _session()
    stroke = _line_stroke((0.0, 0.005), (0.0, 0.015))
    assert stroke_on_axis(stroke, session.axis) is True
    got = apply_dynamic_mirror_stroke(AXIS, _xy(), stroke, session.axis)
    assert isinstance(got, SourceEdit), got
    assert got.summary == STATUS_SKIPPED
    assert got.text.count('sk.line(') == 2
    assert 'sk.symmetric(' not in got.text
    ns = execute_kenforma_source(got.text)
    sk = ns['profile']()
    assert len([ln for ln in sk._lines.values() if ln.name != 'AXIS']) == 1


def test_high_zoom_offset_stroke_is_mirrored():
    """3 mm off the axis is mirrored; the old 8 mm band would skip it."""
    assert ON_AXIS_M == 1e-9
    session = _session()
    offset = 0.003
    stroke = _line_stroke((offset, 0.005), (offset, 0.015))
    assert stroke_on_axis(stroke, session.axis) is False
    got = apply_dynamic_mirror_stroke(AXIS, _xy(), stroke, session.axis)
    assert isinstance(got, SourceEdit), got
    assert got.text.count('sk.line(') == 3
    assert got.text.count('sk.symmetric(') == 2
    assert 'sk.on_curve(' not in got.text
    from kenforma.ui.sketch_draw import SketchDraft
    ghost = mirror_draft(
        SketchDraft('line', (offset, 0.005), (offset, 0.015)),
        session.axis)
    assert ghost is not None


def test_offset_point_is_not_pulled_onto_axis():
    """A point 3 mm off the axis is mirrored, not on_curve."""
    session = _session()
    stroke = _line_stroke((0.003, 0.005), (0.010, 0.015))
    assert stroke_on_axis(stroke, session.axis) is False
    got = apply_dynamic_mirror_stroke(AXIS, _xy(), stroke, session.axis)
    assert isinstance(got, SourceEdit), got
    assert 'sk.on_curve(' not in got.text
    assert got.text.count('sk.symmetric(') == 2
    ns = execute_kenforma_source(got.text)
    sk = ns['profile']()
    result = ConstraintSolver().solve(sk)
    assert result.converged, result.errors
    xs = {round(float(p.x), 9) for p in sk._points.values()}
    assert 0.003 in xs and -0.003 in xs


def test_snapped_on_axis_point_gets_on_curve():
    """Snap result, not a millimetre band, is what writes on_curve."""
    session = _session()
    start = (0.002, 0.005)
    end = (0.010, 0.015)
    stroke = _line_stroke(start, end)
    snap = SnapTarget(
        kind=KIND_ON_CURVE, uv=(0.0, 0.005),
        line_name='AXIS', entity=_axis(), entity_name='AXIS')
    assert stroke_on_axis(stroke, session.axis) is False
    assert stroke_on_axis(stroke, session.axis, snaps=(snap, None)) is False
    got = apply_dynamic_mirror_stroke(
        AXIS, _xy(), stroke, session.axis, snaps=(snap, None))
    assert isinstance(got, SourceEdit), got
    assert 'sk.on_curve(' in got.text
    assert got.text.count('sk.symmetric(') == 1


def test_skipped_copy_shows_status_message():
    session = _session()
    stroke = _line_stroke((0.0, 0.005), (0.0, 0.015))
    got = apply_dynamic_mirror_stroke(AXIS, _xy(), stroke, session.axis)
    assert isinstance(got, SourceEdit), got
    assert got.summary == STATUS_SKIPPED
    assert got.text.count('sk.line(') == 2
    assert 'sk.symmetric(' not in got.text


def test_one_undo_removes_source_and_mirror():
    session = _session()
    got = apply_dynamic_mirror_stroke(AXIS, _xy(), _line_stroke(), session.axis)
    assert isinstance(got, SourceEdit), got
    span = text_change_span(AXIS, got.text)
    assert span is not None
    undone = got.text[:span[0]] + span[2] + got.text[span[0] + len(span[3]):]
    assert undone == AXIS
    assert 'sk.symmetric(' not in undone
    assert undone.count('sk.line(') == 1


def test_esc_then_draw_gives_no_mirror():
    session = _session()
    assert session.armed is True
    assert session.disarm() is True
    assert session.armed is False
    got = apply_stroke(AXIS, _xy(), _line_stroke())
    assert isinstance(got, SourceEdit), got
    assert got.text.count('sk.line(') == 2
    assert 'sk.symmetric(' not in got.text


def test_non_line_axis_refuses_with_pinned_string():
    session = DynamicMirrorSession()
    point = OverlayPoint('O', (0.0, 0.0))
    circle = OverlayCircle('C1', 'O', 0.01, (0.0, 0.0))
    for entity in (None, point, circle):
        got = session.arm(entity)
        assert isinstance(got, Refusal), entity
        assert str(got) == MSG_NON_LINE
        assert session.armed is False
    assert str(axis_from_entity(point)) == MSG_NON_LINE
    assert apply_dynamic_mirror_stroke(
        AXIS, _xy(), _line_stroke(), point) is not None
    refused = apply_dynamic_mirror_stroke(
        AXIS, _xy(), _line_stroke(), point)
    assert isinstance(refused, Refusal)
    assert str(refused) == MSG_NON_LINE


def test_hatch_marks_and_ghost_are_pure():
    axis = MirrorAxis('AXIS', (0.0, 0.0), (0.0, 0.02), construction=True)
    marks = axis_hatch_marks(axis.start, axis.end)
    assert len(marks) >= 3
    for a, b in marks:
        mid_x = (a[0] + b[0]) / 2.0
        assert abs(mid_x) <= 2e-3
    from kenforma.ui.sketch_draw import SketchDraft
    draft = SketchDraft('line', (0.01, 0.0), (0.02, 0.005))
    ghost = mirror_draft(draft, axis)
    assert ghost is not None
    assert math.isclose(ghost.start[0], -0.01, abs_tol=1e-12)
    assert math.isclose(ghost.end[0], -0.02, abs_tol=1e-12)
    assert math.isclose(ghost.start[1], 0.0, abs_tol=1e-12)
    assert math.isclose(ghost.end[1], 0.005, abs_tol=1e-12)
    on_axis = SketchDraft('line', (0.0, 0.0), (0.0, 0.01))
    assert mirror_draft(on_axis, axis) is None


def test_reselect_disarms():
    session = _session()
    assert session.disarm() is True
    assert session.axis is None
    assert session.disarm() is False


def test_window_esc_leaves_buffer_and_returns_to_select(tmp_path, monkeypatch):
    pytest.importorskip('PyQt6')
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import closing, without_gl

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'k.ini'), QSettings.Format.IniFormat))
    with without_gl():
        window = KenformaMainWindow()
    try:
        window._editor.setText(AXIS)
        window._viewport.set_sketch_plane(_xy())
        window._set_sketch_tool(TOOL_DYNAMIC_MIRROR)
        session = window._dynamic_mirror_session()
        got = session.arm(_axis())
        assert not isinstance(got, Refusal), got
        window._sync_dynamic_mirror_overlay()
        assert window._viewport.sketch_tool == TOOL_DYNAMIC_MIRROR
        assert session.armed is True
        before = window._editor.text()
        assert before == AXIS
        assert window._cancel_sketch_on_plane() is True
        assert window._editor.text() == before
        assert window._viewport.sketch_tool == TOOL_SELECT
        assert session.armed is False
        assert window._statusbar._msg_label.text() == STATUS_ENDED
        assert window._sketch_dynamic_mirror_action.text() == ACTION_TEXT
        assert window._sketch_dynamic_mirror_action.toolTip() == TOOL_TIP
    finally:
        closing(window)
        app.processEvents()


def test_overlay_axis_and_toolbar_offscreen():
    pytest.importorskip('PyQt6')
    from PyQt6.QtWidgets import QApplication, QMainWindow
    from kenforma.ui.primary_icons import icon_for
    from kenforma.ui.sketch_draw import SketchDraft
    from kenforma.ui.sketch_flyouts import build_sketch_toolbar, sync_sketch_toolbar
    from kenforma.ui.sketch_overlay import SketchOverlay
    from PyQt6.QtGui import QAction

    app = QApplication.instance() or QApplication([])
    overlay = SketchOverlay()
    axis = MirrorAxis('AXIS', (0.0, 0.0), (0.0, 0.02), construction=True)
    overlay.set_dynamic_mirror_axis(axis)
    assert overlay.dynamic_mirror_axis is axis
    overlay.set_draft(SketchDraft('line', (0.01, 0.0), (0.02, 0.005)))
    overlay.set_dynamic_mirror_axis(None)
    assert overlay.dynamic_mirror_axis is None

    class _Viewport:
        sketch_plane = object()
        sketch_tool = TOOL_LINE
        _dynamic_mirror = DynamicMirrorSession()

    class _Win(QMainWindow):
        def __init__(self):
            super().__init__()
            self._viewport = _Viewport()
            self._last_part = object()
            self._mate_result = type('R', (), {'assembly': None})()
            self._sketch_dynamic_mirror_action = QAction(
                icon_for('sketch_dynamic_mirror'), 'Dynamic Mirror', self)
            self._sketch_dynamic_mirror_action.setCheckable(True)

        def _settings(self):
            return None

        def _set_sketch_tool(self, tool):
            self._viewport.sketch_tool = tool

    win = _Win()
    win._viewport._dynamic_mirror.arm(_axis())
    tb = build_sketch_toolbar(win)
    sync_sketch_toolbar(win)
    assert win._sketch_dynamic_mirror_action.isChecked() is True
    names = [btn.objectName() for btn in win._sketch_flyout_buttons]
    assert names == [
        'sketchFlyout_line', 'sketchFlyout_rectangle',
        'sketchFlyout_circle', 'sketchFlyout_arc', 'sketchFlyout_move',
        'sketchFlyout_text']
    assert win._sketch_dynamic_mirror_action in tb.actions()
    win._viewport._dynamic_mirror.disarm()
    win._viewport.sketch_tool = TOOL_LINE
    sync_sketch_toolbar(win)
    assert win._sketch_dynamic_mirror_action.isChecked() is False
    overlay.deleteLater()
    win.deleteLater()
    app.processEvents()
