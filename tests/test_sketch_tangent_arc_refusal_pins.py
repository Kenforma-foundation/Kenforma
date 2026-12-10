"""Tangent Arc refusal pins left open by #4625 (QA2 F3/F5).

N4: the empty-chord guard (a hover still at the start is not refused).
N5: a press clears a stale refusal from the last hover.
N14: after a refused release the draft stays on the snapped end and the
arc stays locked to its start.
F5: an existing arc's endpoint (an ``R.start`` style name) works end to
end: the release writes the coincident, and the collinear copy names it.
"""

from __future__ import annotations

import math

import pytest

from kenforma.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import overlay_entities
from kenforma.ui.sketch_draw import (
    TANGENT_ARC_ON_POINT_TANGENT, TANGENT_ARC_ON_TANGENT,
    TOOL_TANGENT_ARC, SketchDrawSession,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_snap import KIND_ENDPOINT, snap_target_at
from kenforma.units import execute_kenforma_source

RAILS = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    D = sk.point(0.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    sk.constrain(sk.fixed_point(A), sk.fixed_point(B),
                 sk.fixed_point(C), sk.fixed_point(D))
    return sk
"""

# R starts at (25, 10) and ends at (30, 5); S starts at (40, 0), on
# L1's tangent line through B.
ARCS = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    O = sk.point(30.0 * mm, 10.0 * mm, name='O')
    Q = sk.point(45.0 * mm, 0.0 * mm, name='Q')
    L1 = sk.line(A, B)
    R = sk.arc(O, 5.0 * mm, 180.0 * degree, 90.0 * degree, name='R')
    S = sk.arc(Q, 5.0 * mm, 180.0 * degree, 90.0 * degree, name='S')
    sk.constrain(sk.fixed_point(A), sk.fixed_point(B))
    return sk
"""

PX_PER_M = 1000.0
START = (0.020, 0.0)
COLLINEAR_A = TANGENT_ARC_ON_POINT_TANGENT.format(name='A')


def _xy():
    return place_on_standard('xy')


def _session(source, *, snap=True):
    entities = overlay_entities(source, _xy())
    assert not isinstance(entities, Refusal), entities
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = entities
    s.px_per_m = PX_PER_M
    s.sketch_snap = snap
    s.snap_skip = False
    return s


def _lock(s, start=START):
    s.press(start, (0.0, 0.0))
    assert s.release(start, (0.0, 0.0)) is None
    assert s._tan_start == start
    return s


# N4 ------------------------------------------------------------------

@pytest.mark.parametrize('uv', [START, (0.020 + 1e-9, 0.0)],
                         ids=['at-start', 'one-nm-along'])
def test_hover_still_at_the_start_is_not_refused(uv):
    s = _lock(_session(RAILS, snap=False))
    draft = s.move(uv, (0.0, 0.0))
    assert draft is not None and draft.kind == 'arc'
    assert s._draw_refusal is None
    assert TANGENT_ARC_ON_TANGENT not in (s.status_hint or '')


def test_hover_five_microns_along_the_tangent_is_refused():
    s = _lock(_session(RAILS, snap=False))
    s.move((0.020005, 0.0), (5.0, 0.0))
    assert s._draw_refusal is not None
    assert s._draw_refusal.error_code == 'tangent_arc_on_tangent'
    assert s.status_hint == TANGENT_ARC_ON_TANGENT


# N5 ------------------------------------------------------------------

def test_press_clears_a_stale_refusal_from_the_last_hover():
    s = _lock(_session(RAILS))
    s.move((0.0004, 0.0002), (5.0, 5.0))
    assert s.status_hint == COLLINEAR_A
    draft = s.press((0.026, 0.014), (26.0, 14.0))
    assert draft is not None and draft.mid == START
    assert s._draw_refusal is None
    assert s.status_hint != COLLINEAR_A
    stroke = s.release((0.026, 0.014), (26.0, 14.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC


# N14 -----------------------------------------------------------------

def test_refused_release_keeps_the_snapped_end_and_the_lock():
    uv = (0.0004, 0.0002)
    s = _lock(_session(RAILS))
    s.press(uv, (1.0, 1.0))
    assert s.release(uv, (1.0, 1.0)) is None
    assert s.status_hint == COLLINEAR_A
    assert s._draft is not None
    assert s._draft.start == START
    assert s._draft.end == (0.0, 0.0)
    assert s._draft.end != uv
    assert s._tan_start == START
    # Still locked: the next release off the line writes the arc.
    s.press((0.026, 0.014), (26.0, 14.0))
    stroke = s.release((0.026, 0.014), (26.0, 14.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC


# F5 ------------------------------------------------------------------

@pytest.mark.parametrize('uv,name,at', [
    ((0.0252, 0.0098), 'R.start', (0.025, 0.010)),
    ((0.0298, 0.0052), 'R.end', (0.030, 0.005)),
], ids=['arc-start', 'arc-end'])
def test_release_on_an_arc_endpoint_writes_the_coincident(uv, name, at):
    target = snap_target_at(
        uv, overlay_entities(ARCS, _xy()), px_per_m=PX_PER_M)
    assert target is not None and target.kind == KIND_ENDPOINT
    assert target.point_name == name
    s = _lock(_session(ARCS))
    s.press(uv, (1.0, 1.0))
    stroke = s.release(uv, (1.0, 1.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC
    assert stroke.snap_names == (name,)
    assert math.hypot(stroke.end[0] - at[0], stroke.end[1] - at[1]) <= 1e-12
    edit = apply_stroke(ARCS, _xy(), stroke)
    assert isinstance(edit, SourceEdit), edit
    assert edit.text.count(f'sk.coincident(A1.end, {name})') == 1
    sk = execute_kenforma_source(edit.text)['sketch']()
    result = ConstraintSolver().solve(sk)
    assert result.converged, result.errors
    arcs = {a.name: a for a in sk._arcs.values()}
    drawn = next(a for n, a in arcs.items() if n not in ('R', 'S'))
    r = arcs['R']
    ex = float(drawn.center.x) + float(drawn.radius) * math.cos(
        float(drawn.start_angle) + float(drawn.sweep_angle))
    ey = float(drawn.center.y) + float(drawn.radius) * math.sin(
        float(drawn.start_angle) + float(drawn.sweep_angle))
    ang = float(r.start_angle) + (
        float(r.sweep_angle) if name.endswith('.end') else 0.0)
    tx = float(r.center.x) + float(r.radius) * math.cos(ang)
    ty = float(r.center.y) + float(r.radius) * math.sin(ang)
    assert math.hypot(ex - tx, ey - ty) <= 1e-9


def test_collinear_copy_names_an_arc_endpoint():
    uv = (0.0399, 0.0002)
    s = _lock(_session(ARCS))
    s.move(uv, (5.0, 5.0))
    assert s._draw_refusal is not None
    assert s.status_hint == TANGENT_ARC_ON_POINT_TANGENT.format(name='S.start')
    s.press(uv, (1.0, 1.0))
    assert s.release(uv, (1.0, 1.0)) is None
    assert s.status_hint == TANGENT_ARC_ON_POINT_TANGENT.format(name='S.start')
    assert math.hypot(s._draft.end[0] - 0.04, s._draft.end[1]) <= 1e-12
    assert s._draft.end != uv
