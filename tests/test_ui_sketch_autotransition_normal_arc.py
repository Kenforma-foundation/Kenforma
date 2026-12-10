"""Line-chain autotransition: normal arc by exit direction (#3604 FU-1). No Qt.

SolidWorks zones: after the return-to-end gesture, leaving a line's
end more than 45 degrees off the line draws a normal arc that leaves
square to the line, on the pointer's side. The emit writes
``sk.on_curve(centre, line)`` in place of ``sk.tangent(line, arc)``.
Leaving along the line, the A key, and arc anchors stay tangent.
Exactly 45 degrees stays tangent (``|along| < |across|``).

Mutants (each fails at least one test here):
  M1 zone test flipped (``>=`` along): normal-zone tests fail.
  M2 leave sign ignored (always +n): ``test_normal_arc_below_line``.
  M3 gesture not zoned: normal tests fail.
  M4 A key zoned: ``test_a_key_stays_tangent``.
  M5 emit keeps ``sk.tangent``: emit and solve tests fail.
  M6 arc anchors zoned: ``test_helper_zones``.
  M7 45-degree tie flipped to normal: ``test_exactly_45_stays_tangent``.
  M8 on-normal reuse of TANGENT_ARC_ON_TANGENT: ``test_on_normal_refuses``.
  M9 summary stays 'tangent arc': ``test_normal_zone_writes_normal_arc``.
"""

from __future__ import annotations

import math

import pytest

from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.ui.sketch_draw import (
    CHAIN_ARC_NORMAL, TANGENT_ARC_G1_TOL_RAD, TangentArcAnchor,
    chain_arc_normal_leave, tangent_arc_leave, tangent_g1_angle,
)
from kenforma.units import execute_kenforma_source

from tests.test_ui_sketch_autotransition import (
    _bind, _click, _session, _undo_restores, _write, _write_line,
)


def _gesture(s, target):
    s.move((0.040, 0.010), (40.0, 10.0))
    s.move((0.020, 0.0), (20.0, 0.0))
    s.move(target, (target[0] * 1e3, target[1] * 1e3))
    assert s.draft is not None and s.draft.kind == 'arc'


def _commit(target):
    s = _session()
    line_edit, _ = _write_line(s)
    _gesture(s, target)
    stroke = _click(s, target, (target[0] * 1e3, target[1] * 1e3))
    assert stroke is not None and stroke.kind == 'tangent_arc'
    return s, line_edit, stroke


def _leave(stroke):
    return tangent_arc_leave((
        stroke.start, stroke.radius, stroke.start_angle, stroke.sweep_angle))


def _solve(text):
    sketch = execute_kenforma_source(text)['sketch']()
    result = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=TANGENT_ARC_G1_TOL_RAD, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)
    assert result.converged, result.summary()
    line = next(iter(sketch._lines.values()))
    arc = next(iter(sketch._arcs.values()))
    return result, line, arc


def test_helper_zones():
    line = TangentArcAnchor((0.02, 0.0), (1.0, 0.0), source_kind='line')
    arc = TangentArcAnchor((0.02, 0.0), (1.0, 0.0), source_kind='arc')
    assert CHAIN_ARC_NORMAL == 'normal'
    up = chain_arc_normal_leave(line, (0.025, 0.010))
    assert up is not None and math.isclose(up[1], 1.0) and abs(up[0]) < 1e-12
    down = chain_arc_normal_leave(line, (0.015, -0.010))
    assert down is not None and math.isclose(down[1], -1.0)
    assert chain_arc_normal_leave(line, (0.030, 0.004)) is None
    assert chain_arc_normal_leave(line, (0.010, 0.004)) is None
    delta = 2 ** -7
    assert chain_arc_normal_leave(line, (0.02 + delta, delta)) is None
    assert chain_arc_normal_leave(line, (0.02, 0.0)) is None
    assert chain_arc_normal_leave(line, None) is None
    assert chain_arc_normal_leave(arc, (0.025, 0.010)) is None


@pytest.mark.parametrize('target', [(0.025, 0.010), (0.016, 0.012)])
def test_normal_zone_writes_normal_arc(target):
    _s, line_edit, stroke = _commit(target)
    assert stroke.transition == CHAIN_ARC_NORMAL
    assert tangent_g1_angle((0.0, 1.0), _leave(stroke)) < 1e-9
    got = _write(line_edit.text, stroke)
    assert 'sk.on_curve(' in got.text
    assert 'sk.tangent(' not in got.text
    assert 'sk.coincident(A1.start, B)' in got.text
    # Status bar and undo label both use SourceEdit.summary.
    assert got.summary == 'Drew a normal arc on XY.'
    _undo_restores(line_edit.text, got)


@pytest.mark.parametrize('target', [(0.025, 0.010), (0.016, 0.012)])
def test_normal_arc_solves_square_to_line(target):
    _s, line_edit, stroke = _commit(target)
    got = _write(line_edit.text, stroke)
    result, line, arc = _solve(got.text)
    pos = result.positions
    a, b = pos[line.start.name], pos[line.end.name]
    c, s0 = pos[arc.center.name], pos[arc.start.name]
    assert math.hypot(b[0] - s0[0], b[1] - s0[1]) < 1e-6
    t = (b[0] - a[0], b[1] - a[1])
    r = (s0[0] - c[0], s0[1] - c[1])
    cross = t[0] * r[1] - t[1] * r[0]
    assert abs(cross) < 1e-9 * max(1.0, math.hypot(*t) * math.hypot(*r)) + 1e-9


def test_normal_arc_below_line():
    _s, line_edit, stroke = _commit((0.024, -0.012))
    assert stroke.transition == CHAIN_ARC_NORMAL
    assert tangent_g1_angle((0.0, -1.0), _leave(stroke)) < 1e-9
    assert _leave(stroke)[1] < 0.0


def test_along_zone_stays_tangent():
    _s, line_edit, stroke = _commit((0.030, 0.004))
    assert stroke.transition == ''
    assert tangent_g1_angle((1.0, 0.0), _leave(stroke)) < TANGENT_ARC_G1_TOL_RAD
    got = _write(line_edit.text, stroke)
    assert 'sk.tangent(L0, A1)' in got.text
    assert 'sk.on_curve(' not in got.text
    assert got.summary == 'Drew a tangent arc on XY.'


def test_a_key_stays_tangent():
    s = _session()
    line_edit, _ = _write_line(s)
    s.move((0.022, 0.015), (22.0, 15.0))
    assert s.toggle_chain_arc() is True
    assert s.status_hint == (
        'Line: arc mode. Click the end, or press A for a line.')
    stroke = _click(s, (0.022, 0.015), (22.0, 15.0))
    assert stroke is not None and stroke.transition == ''
    got = _write(line_edit.text, stroke)
    assert 'sk.tangent(L0, A1)' in got.text
    assert got.summary == 'Drew a tangent arc on XY.'


def test_chain_after_normal_arc_is_line_then_tangent():
    s, line_edit, stroke = _commit((0.025, 0.010))
    got = _write(line_edit.text, stroke)
    assert s._chain_arc is False
    assert s._tan_normal is False
    _bind(s, got.text)
    end = stroke.end
    s.move((end[0] + 0.02, end[1]), (end[0] * 1e3 + 20, end[1] * 1e3))
    assert s.draft is not None and s.draft.kind == 'line'
    s.move(end, (end[0] * 1e3, end[1] * 1e3))
    far = (end[0] + 0.004, end[1] + 0.010)
    s.move(far, (far[0] * 1e3, far[1] * 1e3))
    assert s.draft is not None and s.draft.kind == 'arc'
    nxt = _click(s, far, (far[0] * 1e3, far[1] * 1e3))
    assert nxt is not None and nxt.transition == ''


def test_exactly_45_stays_tangent():
    line = TangentArcAnchor((0.02, 0.0), (1.0, 0.0), source_kind='line')
    delta = 2 ** -7
    tie = (0.02 + delta, delta)
    assert chain_arc_normal_leave(line, tie) is None
    _s, line_edit, stroke = _commit(tie)
    assert stroke.transition == ''
    got = _write(line_edit.text, stroke)
    assert 'sk.tangent(L0, A1)' in got.text
    assert got.summary == 'Drew a tangent arc on XY.'


def test_zone_named_hints():
    s = _session()
    _write_line(s)
    assert s.status_hint == (
        'Line: press A or return to the end point for a tangent arc.')
    _gesture(s, (0.025, 0.010))
    assert s.status_hint == (
        'Line: normal arc. Click the end, or press A for a line.')
    t = _session()
    _write_line(t)
    _gesture(t, (0.030, 0.004))
    assert t.status_hint == (
        'Line: tangent arc. Click the end, or press A for a line.')
    eq = _session()
    _write_line(eq)
    delta = 2 ** -7
    _gesture(eq, (0.020 + delta, delta))
    assert eq.status_hint == (
        'Line: tangent arc. Click the end, or press A for a line.')


def test_on_normal_refuses():
    s = _session()
    _write_line(s)
    _gesture(s, (0.025, 0.010))
    assert _click(s, (0.020, 0.010), (20.0, 10.0)) is None
    assert s.status_hint == (
        'That point is on the normal. Move off it to bend the arc.')
    assert s.pending is True


def test_on_tangent_in_along_zone_keeps_tangent_refusal():
    s = _session()
    _write_line(s)
    _gesture(s, (0.030, 0.004))
    assert _click(s, (0.040, 0.0), (40.0, 0.0)) is None
    assert s.status_hint == (
        'That point is on the tangent. Move off the line to bend the arc.')


def test_a_key_on_tangent_keeps_tangent_refusal():
    s = _session()
    _write_line(s)
    s.move((0.022, 0.015), (22.0, 15.0))
    assert s.toggle_chain_arc() is True
    assert _click(s, (0.040, 0.0), (40.0, 0.0)) is None
    assert s.status_hint == (
        'That point is on the tangent. Move off the line to bend the arc.')
