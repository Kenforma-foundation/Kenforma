"""Tangent Arc tool: flyout, gesture, emit, G1, undo.

No Qt. The session starts on a line or arc endpoint, the second
click writes ``sk.arc`` plus coincident and tangent, and Esc
leaves the source unchanged.
"""

from __future__ import annotations

import math

from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, attach_sketch_geometry, overlay_entities
from kenforma.ui.sketch_draw import (
    TANGENT_ARC_G1_TOL_RAD, TANGENT_ARC_NEED_SIDE, TANGENT_ARC_NOT_ENDPOINT,
    TANGENT_ARC_ON_TANGENT, TANGENT_ARC_TYPED_RADIUS, TOOL_TANGENT_ARC,
    SketchDrawSession, SketchStroke, tangent_arc_anchor_at,
    tangent_arc_from_mouse, tangent_arc_leave, tangent_g1_angle,
    tangent_pair_angle,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_flyouts import DISABLED_TIP, ENABLED_TOOLS, FAMILIES, HINTS
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.units import execute_kenforma_source

LINE_SRC = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.fixed_point(A), sk.fixed_point(B), sk.horizontal(L1))
    return sk
"""

ARC_SRC = """\
from kenforma.units import degree, mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 20.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    sk.constrain(sk.fixed_point(O), sk.radius(A1) == 20.0 * mm)
    return sk
"""

UNNAMED_ENDS = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    L1 = sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(20.0 * mm, 0.0 * mm))
    return sk
"""

BARE_LINE = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(20.0 * mm, 0.0 * mm))
    return sk
"""

EMPTY_PART = """\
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


def _session(source, live=False):
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = _live_entities(source) if live else _entities(source)
    return s


def _write(source, stroke):
    got = apply_stroke(source, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    return got


def _undo_restores(source, got):
    span = text_change_span(source, got.text)
    applied = source[:span[0]] + span[3] + source[span[1]:]
    assert applied == got.text
    undone = applied[:span[0]] + span[2] + applied[span[0] + len(span[3]):]
    assert undone == source
    return undone


def _arc_start_tangent(arc) -> tuple:
    radial = (arc.start.x - arc.center.x, arc.start.y - arc.center.y)
    ccw = (-radial[1], radial[0])
    sign = 1.0 if float(arc.sweep_angle) >= 0.0 else -1.0
    return (sign * ccw[0], sign * ccw[1])


def _solve(sketch):
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=TANGENT_ARC_G1_TOL_RAD, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)


def _assert_g1(leave, arc_t):
    assert tangent_g1_angle(leave, arc_t) < TANGENT_ARC_G1_TOL_RAD


def _assert_emitted_relations(text: str):
    assert 'sk.arc(' in text
    assert 'sk.coincident(' in text
    assert 'sk.tangent(' in text


def _assert_status_refusal(session, expected, *, pending, stage):
    assert session.status_hint == expected
    assert expected not in HINTS['tangent_arc']
    assert session.pending is pending
    assert session.click_stage == stage


def test_decision_5_tangent_arc_copy():
    """Decision 5: the words the user reads, not a renamed constant."""
    assert TANGENT_ARC_NOT_ENDPOINT == (
        'Tangent Arc starts on the endpoint of a line or arc.')
    assert TANGENT_ARC_ON_TANGENT == (
        'That point is on the tangent. Move off the line to bend the arc.')
    assert TANGENT_ARC_NEED_SIDE == (
        'Move the pointer off the start to pick a side, then type a radius.')
    assert TANGENT_ARC_TYPED_RADIUS == (
        'That radius does not make an arc. Move the pointer off the '
        'tangent, or type a different radius.')
    row = FAMILIES['arc'][1]
    assert row[1] == 'Tangent Arc'
    assert row[3] == (
        'Tangent Arc: endpoint of a line or arc, then the end')
    assert HINTS['tangent_arc'] == (
        'Tangent Arc: click the endpoint of a line or arc.',
        'Tangent Arc: click the end. Type a radius.',
    )


def test_flyout_entry_is_enabled_and_not_stub():
    row = FAMILIES['arc'][1]
    assert row[0] == 'tangent_arc'
    assert row[1] == 'Tangent Arc'
    assert row[4] is False
    assert row[3] != DISABLED_TIP
    assert row[3] == (
        'Tangent Arc: endpoint of a line or arc, then the end')
    assert 'tangent_arc' in ENABLED_TOOLS


def test_line_then_tangent_arc_emits_relations_g1_and_undo():
    s = _session(LINE_SRC)
    start, end = (0.020, 0.0), (0.020, 0.020)
    assert _click(s, start, (20.0, 0.0)) is None
    assert s.click_stage == 1
    assert s.length_stage is True
    stroke = _click(s, end, (20.0, 20.0))
    assert stroke is not None
    assert stroke.kind == TOOL_TANGENT_ARC
    assert stroke.source_name == 'L1'
    assert stroke.point_name == 'B'
    got = _write(LINE_SRC, stroke)
    _assert_emitted_relations(got.text)
    assert got.summary == 'Drew a tangent arc on XY.'
    sketch = execute_kenforma_source(got.text)['sketch']()
    line = next(iter(sketch._lines.values()))
    arc = next(iter(sketch._arcs.values()))
    leave = (line.end.x - line.start.x, line.end.y - line.start.y)
    _assert_g1(leave, _arc_start_tangent(arc))
    result = _solve(sketch)
    assert result.converged, result.summary()
    bx, by = result.positions['B']
    ax, ay = result.positions[arc.start.name]
    assert math.hypot(bx - ax, by - ay) < TANGENT_ARC_G1_TOL_RAD
    leave = (
        result.positions['B'][0] - result.positions['A'][0],
        result.positions['B'][1] - result.positions['A'][1],
    )
    cx, cy = result.positions[arc.center.name]
    sx, sy = result.positions[arc.start.name]
    sweep = float(arc.sweep_angle)
    sign = 1.0 if sweep >= 0.0 else -1.0
    radial = (sx - cx, sy - cy)
    arc_t = (sign * -radial[1], sign * radial[0])
    _assert_g1(leave, arc_t)
    undone = _undo_restores(LINE_SRC, got)
    assert 'sk.arc(' not in undone
    assert 'sk.tangent(' not in undone
    assert 'sk.coincident(' not in undone


def test_arc_then_tangent_arc_emits_relations_and_g1():
    s = _session(ARC_SRC)
    start, end = (0.0, 0.020), (-0.020, 0.040)
    assert _click(s, start, (0.0, 20.0)) is None
    stroke = _click(s, end, (-20.0, 40.0))
    assert stroke is not None
    assert stroke.source_name == 'A1'
    assert stroke.point_name == 'A1.end'
    got = _write(ARC_SRC, stroke)
    _assert_emitted_relations(got.text)
    sketch = execute_kenforma_source(got.text)['sketch']()
    src = sketch._arcs['A1']
    new = next(arc for name, arc in sketch._arcs.items() if name != 'A1')
    radial = (src.end.x - src.center.x, src.end.y - src.center.y)
    sign = 1.0 if float(src.sweep_angle) >= 0.0 else -1.0
    src_t = (sign * -radial[1], sign * radial[0])
    _assert_g1(src_t, _arc_start_tangent(new))
    result = _solve(sketch)
    assert result.converged, result.summary()
    cx, cy = result.positions[new.center.name]
    sx, sy = result.positions[new.start.name]
    sweep = float(new.sweep_angle)
    sign = 1.0 if sweep >= 0.0 else -1.0
    leave = (
        result.positions[src.end.name][0] - result.positions[src.center.name][0],
        result.positions[src.end.name][1] - result.positions[src.center.name][1],
    )
    src_sign = 1.0 if float(src.sweep_angle) >= 0.0 else -1.0
    src_t = (src_sign * -leave[1], src_sign * leave[0])
    arc_t = (sign * -(sy - cy), sign * (sx - cx))
    _assert_g1(src_t, arc_t)
    _undo_restores(ARC_SRC, got)


def test_g1_angle_fails_on_a_flipped_tangent():
    aligned = tangent_g1_angle((1.0, 0.0), (1.0, 0.0))
    cusp = tangent_g1_angle((1.0, 0.0), (-1.0, 0.0))
    assert aligned < TANGENT_ARC_G1_TOL_RAD
    assert cusp > math.pi / 2
    assert tangent_pair_angle((1.0, 0.0), (-1.0, 0.0)) < TANGENT_ARC_G1_TOL_RAD


def test_start_away_from_endpoint_is_refused():
    s = _session(LINE_SRC)
    assert _click(s, (0.010, 0.010), (10.0, 10.0)) is None
    _assert_status_refusal(
        s, 'Tangent Arc starts on the endpoint of a line or arc.',
        pending=False, stage=0)


def test_end_on_tangent_is_refused():
    s = _session(LINE_SRC)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    assert s.click_stage == 1
    assert _click(s, (0.040, 0.0), (40.0, 0.0)) is None
    _assert_status_refusal(
        s, 'That point is on the tangent. Move off the line to bend the arc.',
        pending=True, stage=1)


def test_esc_after_start_writes_nothing():
    s = _session(LINE_SRC)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    assert s.pending is True
    assert s.cancel() is True
    assert s.pending is False
    assert s.release((0.020, 0.020), (20.0, 20.0)) is None


def test_typed_radius_commits_after_the_start():
    s = _session(LINE_SRC)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    s.move((0.020, 0.020), (20.0, 20.0))
    stroke = s.apply_number(0.010)
    assert stroke is not None
    assert abs(stroke.radius - 0.010) < 1e-12
    leave = tangent_arc_leave((
        stroke.start, stroke.radius, stroke.start_angle, stroke.sweep_angle))
    _assert_g1((1.0, 0.0), leave)
    got = _write(LINE_SRC, stroke)
    _assert_emitted_relations(got.text)


def test_typed_radius_on_start_shows_status():
    s = _session(LINE_SRC)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    s.move((0.020, 0.0), (20.0, 0.0))
    assert s.apply_number(0.010) is None
    _assert_status_refusal(
        s, 'Move the pointer off the start to pick a side, then type a radius.',
        pending=True, stage=1)


def test_typed_radius_failure_shows_status():
    s = _session(LINE_SRC)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    s.move((0.020, 0.020), (20.0, 20.0))
    assert s.apply_number(0.0) is None
    _assert_status_refusal(
        s,
        'That radius does not make an arc. Move the pointer off the '
        'tangent, or type a different radius.',
        pending=True, stage=1)


def test_mouse_zones_keep_g1_and_flip_the_bend():
    start, tangent = (0.020, 0.0), (1.0, 0.0)
    up = tangent_arc_from_mouse(start, tangent, (0.030, 0.010))
    down = tangent_arc_from_mouse(start, tangent, (0.030, -0.010))
    back = tangent_arc_from_mouse(start, tangent, (0.010, 0.010))
    assert up is not None and down is not None and back is not None
    assert up[3] * down[3] < 0.0
    _assert_g1(tangent, tangent_arc_leave(up))
    _assert_g1(tangent, tangent_arc_leave(down))
    _assert_g1(tangent, tangent_arc_leave(back))


def test_unnamed_line_endpoints_fall_back_to_line_role():
    s = _session(UNNAMED_ENDS, live=True)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    stroke = _click(s, (0.020, 0.020), (20.0, 20.0))
    assert stroke is not None
    assert stroke.source_name == 'L1'
    assert stroke.point_name == 'L1.end'
    got = _write(UNNAMED_ENDS, stroke)
    _assert_emitted_relations(got.text)
    assert 'L1.end' in got.text
    sketch = execute_kenforma_source(got.text)['sketch']()
    line = next(iter(sketch._lines.values()))
    arc = next(iter(sketch._arcs.values()))
    leave = (line.end.x - line.start.x, line.end.y - line.start.y)
    _assert_g1(leave, _arc_start_tangent(arc))


def test_bare_line_binds_then_falls_back_to_line_role():
    s = _session(BARE_LINE, live=True)
    assert _click(s, (0.020, 0.0), (20.0, 0.0)) is None
    stroke = _click(s, (0.020, 0.020), (20.0, 20.0))
    assert stroke is not None
    assert stroke.source_name == ''
    assert stroke.source_role == 'end'
    got = _write(BARE_LINE, stroke)
    _assert_emitted_relations(got.text)
    assert '.end' in got.text
    sketch = execute_kenforma_source(got.text)['sketch']()
    line = next(iter(sketch._lines.values()))
    arc = next(iter(sketch._arcs.values()))
    leave = (line.end.x - line.start.x, line.end.y - line.start.y)
    _assert_g1(leave, _arc_start_tangent(arc))


def test_emit_refuses_without_an_existing_source():
    stroke = SketchStroke(
        TOOL_TANGENT_ARC, (0.0, 0.0), (0.020, 0.020),
        0.010, 0.0, math.pi / 2,
        source_name='L1', point_name='B')
    got = apply_stroke(EMPTY_PART, _xy(), stroke)
    assert isinstance(got, Refusal)
    assert str(got) == (
        'Tangent Arc needs an existing line or arc on this sketch. '
        'Draw a line or arc first, then start Tangent Arc on '
        'one of its endpoints.')


def test_emit_refuses_without_an_endpoint_role():
    stroke = SketchStroke(
        TOOL_TANGENT_ARC, (0.020, 0.0), (0.020, 0.020),
        0.010, 0.0, math.pi / 2,
        source_name='L1', point_name='', source_kind='line',
        source_lineno=5, source_role='')
    got = apply_stroke(LINE_SRC, _xy(), stroke)
    assert isinstance(got, Refusal)
    assert str(got) == (
        'Tangent Arc needs a named endpoint to leave from. '
        'Start on the endpoint of a named line or arc.')


def test_equidistant_endpoints_prefer_the_later_entity():
    first = OverlayLine(
        name='L1', start_name='A', end_name='B',
        start_uv=(0.0, 0.0), end_uv=(0.020, 0.0), lineno=1)
    second = OverlayLine(
        name='L2', start_name='B', end_name='C',
        start_uv=(0.020, 0.0), end_uv=(0.040, 0.0), lineno=2)
    at = (0.020, 0.0)
    later = tangent_arc_anchor_at(at, (first, second), px_per_m=1000.0)
    earlier = tangent_arc_anchor_at(at, (second, first), px_per_m=1000.0)
    assert later is not None and earlier is not None
    assert later.source_name == 'L2'
    assert later.source_role == 'start'
    assert earlier.source_name == 'L1'
    assert earlier.source_role == 'end'
