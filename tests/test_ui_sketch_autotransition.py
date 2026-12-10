"""Line-chain autotransition to Tangent Arc. No Qt.

After a committed Line segment, A or the SolidWorks return-to-end
gesture turns the next rubber-band into a tangent-arc draft. A click
writes the existing ``tangent_arc`` stroke (arc + coincident +
tangent). The chain continues from the arc end in line mode.
"""

from __future__ import annotations

import math

from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayLine, attach_sketch_geometry, overlay_entities,
)
from kenforma.ui.sketch_draw import (
    LINE_CHAIN_ARC_HINT, LINE_CHAIN_TRANSITION_HINT, TANGENT_ARC_G1_TOL_RAD,
    TANGENT_ARC_ON_TANGENT, TOOL_CENTERLINE, TOOL_LINE, SketchDrawSession,
    tangent_arc_leave, tangent_g1_angle,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_flyouts import FAMILIES, HINTS, tool_status_hint
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.units import execute_kenforma_source

EMPTY = """\
from kenforma.part import Part
part = Part(name='plate')
"""


def _xy():
    return place_on_standard('xy')


def _entities(source):
    got = overlay_entities(source, _xy())
    assert not isinstance(got, Refusal), got
    return got


def _live_entities(source):
    sketch = execute_kenforma_source(source)['sketch']()
    return attach_sketch_geometry(_entities(source), sketch)


def _click(session, uv, px):
    session.press(uv, px)
    return session.release(uv, px)


def _session(tool=TOOL_LINE):
    s = SketchDrawSession(tool=tool)
    s.px_per_m = 1000.0
    return s


def _commit_first_line(session, end=(0.020, 0.0), end_px=(20.0, 0.0)):
    assert _click(session, (0.0, 0.0), (0.0, 0.0)) is None
    stroke = _click(session, end, end_px)
    assert stroke is not None
    assert stroke.kind in ('line', 'centerline')
    return stroke


def _write(source, stroke):
    got = apply_stroke(source, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    return got


def _bind(session, source):
    session.entities = _live_entities(source)
    return source


def _write_line(session):
    stroke = _commit_first_line(session)
    got = _write(EMPTY, stroke)
    _bind(session, got.text)
    return got, stroke


def _undo_restores(source, got):
    span = text_change_span(source, got.text)
    applied = source[:span[0]] + span[3] + source[span[1]:]
    assert applied == got.text
    undone = applied[:span[0]] + span[2] + applied[span[0] + len(span[3]):]
    assert undone == source
    return undone


def _solve(sketch):
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=TANGENT_ARC_G1_TOL_RAD, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)


def _arc_start_tangent(arc) -> tuple:
    radial = (arc.start.x - arc.center.x, arc.start.y - arc.center.y)
    ccw = (-radial[1], radial[0])
    sign = 1.0 if float(arc.sweep_angle) >= 0.0 else -1.0
    return (sign * ccw[0], sign * ccw[1])


def test_a_key_switches_line_chain_to_tangent_arc():
    assert LINE_CHAIN_ARC_HINT == (
        'Line: arc mode. Click the end, or press A for a line.')
    assert LINE_CHAIN_TRANSITION_HINT == (
        'Line: press A or return to the end point for a tangent arc.')
    assert TANGENT_ARC_ON_TANGENT == (
        'That point is on the tangent. Move off the line to bend the arc.')
    assert FAMILIES['line'][0][3] == 'Line: click-click or drag a line'
    assert 'line' not in HINTS
    assert tool_status_hint('line', 0) == ''
    assert tool_status_hint('line', 1) == ''
    s = _session()
    assert s.status_hint == ''
    assert LINE_CHAIN_TRANSITION_HINT not in (s.status_hint, tool_status_hint('line', 0))
    assert LINE_CHAIN_ARC_HINT not in (s.status_hint, tool_status_hint('line', 1))
    assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
    assert s.status_hint == ''
    assert s.status_hint not in (LINE_CHAIN_TRANSITION_HINT, LINE_CHAIN_ARC_HINT)
    s = _session()
    _write_line(s)
    assert s.status_hint == LINE_CHAIN_TRANSITION_HINT
    assert s.toggle_chain_arc() is True
    assert s.draft is not None and s.draft.kind == 'arc'
    assert s.status_hint == LINE_CHAIN_ARC_HINT
    s.move((0.040, 0.0), (40.0, 0.0))
    assert _click(s, (0.040, 0.0), (40.0, 0.0)) is None
    assert s.status_hint == TANGENT_ARC_ON_TANGENT
    assert s.pending is True


def test_return_to_endpoint_gesture_switches_to_tangent_arc():
    s = _session()
    _write_line(s)
    s.move((0.040, 0.010), (40.0, 10.0))
    assert s.draft is not None and s.draft.kind == 'line'
    assert s.status_hint == LINE_CHAIN_TRANSITION_HINT
    s.move((0.020, 0.0), (20.0, 0.0))
    assert s.draft is not None and s.draft.kind == 'line'
    s.move((0.030, 0.015), (30.0, 15.0))
    assert s.draft is not None and s.draft.kind == 'arc'
    assert s.status_hint == (
        'Line: normal arc. Click the end, or press A for a line.')


def test_transition_arc_is_g1_with_previous_line():
    s = _session()
    line_edit, _line = _write_line(s)
    assert s.toggle_chain_arc() is True
    s.move((0.020, 0.020), (20.0, 20.0))
    stroke = _click(s, (0.020, 0.020), (20.0, 20.0))
    assert stroke is not None
    assert stroke.kind == 'tangent_arc'
    leave = tangent_arc_leave((
        stroke.start, stroke.radius, stroke.start_angle, stroke.sweep_angle))
    assert tangent_g1_angle((1.0, 0.0), leave) < TANGENT_ARC_G1_TOL_RAD
    got = _write(line_edit.text, stroke)
    assert 'sk.arc(' in got.text
    assert 'sk.coincident(' in got.text
    assert 'sk.tangent(' in got.text
    sketch = execute_kenforma_source(got.text)['sketch']()
    line = next(iter(sketch._lines.values()))
    arc = next(iter(sketch._arcs.values()))
    leave = (line.end.x - line.start.x, line.end.y - line.start.y)
    assert tangent_g1_angle(leave, _arc_start_tangent(arc)) < 1e-6
    result = _solve(sketch)
    assert result.converged, result.summary()
    bx, by = result.positions[line.end.name]
    ax, ay = result.positions[arc.start.name]
    assert math.hypot(bx - ax, by - ay) < TANGENT_ARC_G1_TOL_RAD
    leave = (
        result.positions[line.end.name][0] - result.positions[line.start.name][0],
        result.positions[line.end.name][1] - result.positions[line.start.name][1],
    )
    cx, cy = result.positions[arc.center.name]
    sx, sy = result.positions[arc.start.name]
    sweep = float(arc.sweep_angle)
    sign = 1.0 if sweep >= 0.0 else -1.0
    radial = (sx - cx, sy - cy)
    arc_t = (sign * -radial[1], sign * radial[0])
    assert tangent_g1_angle(leave, arc_t) < 1e-6


def test_chain_resumes_line_mode_after_arc():
    s = _session()
    line_edit, _line = _write_line(s)
    assert s.toggle_chain_arc() is True
    s.move((0.020, 0.020), (20.0, 20.0))
    arc = _click(s, (0.020, 0.020), (20.0, 20.0))
    assert arc is not None and arc.kind == 'tangent_arc'
    _write(line_edit.text, arc)
    assert s._chain_arc is False
    assert s.tool == TOOL_LINE
    s.move((0.040, 0.020), (40.0, 20.0))
    assert s.draft is not None and s.draft.kind == 'line'
    assert s.status_hint == LINE_CHAIN_TRANSITION_HINT
    nxt = _click(s, (0.040, 0.020), (40.0, 20.0))
    assert nxt is not None
    assert nxt.kind == 'line'
    assert nxt.start == arc.end


def test_second_a_press_returns_to_line_without_write():
    s = _session()
    line_edit, _line = _write_line(s)
    before = line_edit.text
    assert s.toggle_chain_arc() is True
    assert s.draft is not None and s.draft.kind == 'arc'
    s.move((0.030, 0.015), (30.0, 15.0))
    assert s.toggle_chain_arc() is True
    assert s.draft is not None and s.draft.kind == 'line'
    assert s._chain_arc is False
    assert s.status_hint == LINE_CHAIN_TRANSITION_HINT
    assert _click(s, (0.030, 0.015), (30.0, 15.0)) is not None
    assert 'sk.arc(' not in before
    assert s.tool == TOOL_LINE


def test_centerline_does_not_autotransition():
    s = _session(TOOL_CENTERLINE)
    _commit_first_line(s)
    assert s.toggle_chain_arc() is False
    assert s.draft is None or s.draft.kind == 'centerline'
    s.move((0.040, 0.010), (40.0, 10.0))
    assert s.draft is not None and s.draft.kind == 'centerline'
    s.move((0.020, 0.0), (20.0, 0.0))
    s.move((0.030, 0.015), (30.0, 15.0))
    assert s.draft is not None and s.draft.kind == 'centerline'
    assert s._chain_arc is False


def test_esc_ends_the_chain_and_does_not_write_the_pending_arc():
    s = _session()
    line_edit, _line = _write_line(s)
    source = line_edit.text
    assert s.toggle_chain_arc() is True
    s.move((0.020, 0.020), (20.0, 20.0))
    assert s.pending is True
    assert s.cancel() is True
    assert s.pending is False
    assert s._line_start is None
    assert s.line_chain_pending() is False
    assert s.release((0.020, 0.020), (20.0, 20.0)) is None
    assert 'sk.arc(' not in source
    assert 'sk.line(' in source
    assert 'sk.tangent(' not in source


def test_undo_removes_arc_and_its_two_relations():
    s = _session()
    line_edit, _line = _write_line(s)
    assert s.toggle_chain_arc() is True
    s.move((0.020, 0.020), (20.0, 20.0))
    stroke = _click(s, (0.020, 0.020), (20.0, 20.0))
    assert stroke is not None
    got = _write(line_edit.text, stroke)
    assert 'sk.arc(' in got.text
    assert 'sk.coincident(' in got.text
    assert 'sk.tangent(' in got.text
    undone = _undo_restores(line_edit.text, got)
    assert 'sk.arc(' not in undone
    assert 'sk.tangent(' not in undone
    assert 'sk.coincident(' not in undone
    assert 'sk.line(' in undone


def test_typed_radius_in_transition():
    s = _session()
    line_edit, _line = _write_line(s)
    assert s.toggle_chain_arc() is True
    s.move((0.020, 0.020), (20.0, 20.0))
    stroke = s.apply_number(0.010)
    assert stroke is not None
    assert stroke.kind == 'tangent_arc'
    assert abs(stroke.radius - 0.010) < 1e-12
    leave = tangent_arc_leave((
        stroke.start, stroke.radius, stroke.start_angle, stroke.sweep_angle))
    assert tangent_g1_angle((1.0, 0.0), leave) < TANGENT_ARC_G1_TOL_RAD
    got = _write(line_edit.text, stroke)
    assert 'sk.arc(' in got.text
    assert 'sk.coincident(' in got.text
    assert 'sk.tangent(' in got.text
    assert s._chain_arc is False
    assert s.tool == TOOL_LINE


def test_return_to_end_in_arc_mode_resumes_line():
    s = _session()
    _write_line(s)
    s.move((0.040, 0.010), (40.0, 10.0))
    s.move((0.020, 0.0), (20.0, 0.0))
    s.move((0.030, 0.015), (30.0, 15.0))
    assert s.draft is not None and s.draft.kind == 'arc'
    s.move((0.020, 0.0), (20.0, 0.0))
    assert s.draft is not None and s.draft.kind == 'line'
    assert s._chain_arc is False
    s.move((0.030, 0.015), (30.0, 15.0))
    assert s.draft is not None and s.draft.kind == 'line'
    assert s._chain_arc is False
    assert s.status_hint == LINE_CHAIN_TRANSITION_HINT
    s.move((0.020, 0.0), (20.0, 0.0))
    s.move((0.030, 0.015), (30.0, 15.0))
    assert s.draft is not None and s.draft.kind == 'arc'


def test_chain_anchor_prefers_last_committed_segment():
    existing = OverlayLine(
        name='L0', start_name='P', end_name='Q',
        start_uv=(0.020, -0.020), end_uv=(0.020, 0.0), lineno=1)
    s = _session()
    s.entities = (existing,)
    _commit_first_line(s)
    assert s.toggle_chain_arc() is True
    assert s._tan_tangent is not None
    assert abs(s._tan_tangent[0] - 1.0) < 1e-9
    assert abs(s._tan_tangent[1]) < 1e-9
