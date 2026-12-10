"""Tangent Arc at a corner keeps its end on the bisector (#4627 FU).

No Qt. #3591 lets the pointer pick which end of a corner the arc
leaves along. On the bisector both ends pull equally, so a pointer
wobbling by half a degree flipped the arc between mirror images. The
picked end now stays until the other end's tangent is closer to the
heading by TANGENT_ARC_SWITCH_RAD (10 degrees). The first pick, the
lone endpoint and the release-decides rules are unchanged.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import overlay_entities
from kenforma.ui.sketch_draw import (
    TANGENT_ARC_SWITCH_RAD,
    TOOL_TANGENT_ARC,
    SketchDrawSession,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source

HEAD = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
"""
L1 = "    L1 = sk.line(A, B)\n"
L2 = "    L2 = sk.line(B, C)\n"
TAIL = "    return sk\n"

ORDERS = {'L1-first': HEAD + L1 + L2 + TAIL,
          'L2-first': HEAD + L2 + L1 + TAIL}
CORNER = (0.020, 0.0)
PX_PER_M = 1000.0
# L1 leaves B along +X (0 deg); L2 leaves B reversed, along -Y (-90 deg).
OUTSIDE = -45.0     # outside bisector: G1 arcs mirror each other
INSIDE = 135.0      # inside bisector: two ~270 deg loops
ENDS = {'L1': ('L1', 'end'), 'L2': ('L2', 'start')}
# Pointer 50 px from the corner at PX_PER_M: the 10 deg margin decides
# there (the #4640 FU screen floor only wins inside ~17 px; see
# tests/test_sketch_tangent_arc_switch_px_floor.py).


def _at(deg, r=0.05):
    a = math.radians(deg)
    return (CORNER[0] + r * math.cos(a), CORNER[1] + r * math.sin(a))


def _xy():
    return place_on_standard('xy')


def _session(source, *, snap=False):
    got = overlay_entities(source, _xy())
    assert not isinstance(got, Refusal), got
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = got
    s.px_per_m = PX_PER_M
    s.sketch_snap = snap
    return s


def _start(s):
    s.press(CORNER, (0.0, 0.0))
    assert s.release(CORNER, (0.0, 0.0)) is None


def _commit(s, end):
    s.press(end, (9.0, 9.0))
    stroke = s.release(end, (9.0, 9.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC
    return stroke


def _end(stroke):
    return (stroke.source_name, stroke.source_role)


def _arc(source, end, moves=()):
    s = _session(source)
    _start(s)
    for uv in moves:
        s.move(uv, (5.0, 5.0))
    return _commit(s, end)


def test_switch_margin_is_ten_degrees():
    assert TANGENT_ARC_SWITCH_RAD == pytest.approx(math.radians(10.0),
                                                   abs=1e-15)


@pytest.mark.parametrize('order', sorted(ORDERS))
@pytest.mark.parametrize('first,wobble,want', [
    (OUTSIDE + 0.5, OUTSIDE - 0.5, 'L1'),
    (OUTSIDE - 0.5, OUTSIDE + 0.5, 'L2'),
    (INSIDE - 0.5, INSIDE + 0.5, 'L1'),
    (INSIDE + 0.5, INSIDE - 0.5, 'L2'),
])
def test_bisector_wobble_keeps_the_first_end(order, first, wobble, want):
    # On main a half-degree wobble across the bisector flipped the arc;
    # the release across the bisector now keeps the end first shown.
    stroke = _arc(ORDERS[order], _at(wobble),
                  moves=(_at(first), _at(wobble), _at(first)))
    assert _end(stroke) == ENDS[want]


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_draft_does_not_flip_on_the_bisector(order):
    s = _session(ORDERS[order])
    _start(s)
    first = s.move(_at(OUTSIDE + 0.5), (5.0, 5.0))
    shown = s._tan_anchor
    for deg in (OUTSIDE - 0.5, OUTSIDE + 0.3, OUTSIDE - 4.0,
                OUTSIDE - 0.5):
        draft = s.move(_at(deg), (5.0, 5.0))
        assert draft is not None and first is not None
        assert s._tan_anchor is shown, deg


@pytest.mark.parametrize('order', sorted(ORDERS))
@pytest.mark.parametrize('deg,want', [
    (OUTSIDE - 4.0, 'L1'),    # 8 deg closer to L2: below the margin
    (OUTSIDE - 6.0, 'L2'),    # 12 deg closer: switches
    (OUTSIDE - 30.0, 'L2'),
])
def test_switch_needs_the_margin(order, deg, want):
    stroke = _arc(ORDERS[order], _at(deg), moves=(_at(OUTSIDE + 0.5),))
    assert _end(stroke) == ENDS[want]


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_switch_back_needs_the_margin_too(order):
    moves = (_at(OUTSIDE + 0.5), _at(OUTSIDE - 6.0))
    stroke = _arc(ORDERS[order], _at(OUTSIDE + 4.0), moves=moves)
    assert _end(stroke) == ENDS['L2']
    stroke = _arc(ORDERS[order], _at(OUTSIDE + 6.0), moves=moves)
    assert _end(stroke) == ENDS['L1']


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_first_pick_is_free(order):
    # No earlier pick: the release pointer decides by the plain rule,
    # including the exact-bisector tie keeping the later end.
    assert _end(_arc(ORDERS[order], _at(OUTSIDE + 0.5))) == ENDS['L1']
    assert _end(_arc(ORDERS[order], _at(OUTSIDE - 0.5))) == ENDS['L2']
    later = 'L2' if order == 'L1-first' else 'L1'
    assert _end(_arc(ORDERS[order], _at(OUTSIDE))) == ENDS[later]


def test_next_arc_starts_unlatched():
    # After a commit the next tangent arc picks afresh.
    s = _session(ORDERS['L1-first'])
    _start(s)
    s.move(_at(OUTSIDE + 0.5), (5.0, 5.0))
    assert _end(_commit(s, _at(OUTSIDE - 0.5))) == ENDS['L1']
    assert s._tan_picked is False
    _start(s)
    assert _end(_commit(s, _at(OUTSIDE - 0.5))) == ENDS['L2']


def test_cancel_resets_the_latch():
    s = _session(ORDERS['L1-first'])
    _start(s)
    s.move(_at(OUTSIDE + 0.5), (5.0, 5.0))
    assert s._tan_picked is True
    s.cancel()
    assert s._tan_picked is False


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_kept_end_writes_a_solving_g1_arc(order):
    source = ORDERS[order]
    stroke = _arc(source, _at(OUTSIDE - 0.5), moves=(_at(OUTSIDE + 0.5),))
    edit = apply_stroke(source, _xy(), stroke)
    assert isinstance(edit, SourceEdit), edit
    assert 'sk.arc(' in edit.text
    assert execute_kenforma_source(edit.text)['sketch']() is not None


def _point_source(order, name, deg, r=0.05):
    """Corner sketch plus a named point at heading ``deg`` from B."""
    uv = _at(deg, r=r)
    extra = (f"    {name} = sk.point({uv[0] * 1000:.9f} * mm, "
             f"{uv[1] * 1000:.9f} * mm, name='{name}')\n")
    return ORDERS[order].replace(TAIL, extra + TAIL)


def _snap_arc(source, end, moves=()):
    s = _session(source, snap=True)
    _start(s)
    for uv in moves:
        s.move(uv, (5.0, 5.0))
    return _commit(s, end), s


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_snapped_heading_keeps_the_latch_inside_the_margin(order):
    # Q sits 8 deg closer to L2 than the bisector. Snap uses Q's heading,
    # which is still inside TANGENT_ARC_SWITCH_RAD, so L1 stays shown.
    source = _point_source(order, 'Q', OUTSIDE - 4.0)
    q = _at(OUTSIDE - 4.0)
    s = _session(source, snap=True)
    _start(s)
    # Latch L1 well away from Q so the first move does not snap to it.
    s.move(_at(OUTSIDE + 0.5, r=0.025), (5.0, 5.0))
    shown = s._tan_anchor
    assert (shown.source_name, shown.source_role) == ENDS['L1']
    draft = s.move(q, (5.0, 5.0))
    assert draft is not None
    assert s._tan_anchor is shown
    stroke = _commit(s, q)
    assert _end(stroke) == ENDS['L1']
    assert stroke.end[0] == pytest.approx(q[0], abs=1e-12)
    assert stroke.end[1] == pytest.approx(q[1], abs=1e-12)


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_snapped_heading_switches_past_the_margin(order):
    # R sits 12 deg closer to L2. The snapped heading wins by the margin.
    source = _point_source(order, 'R', OUTSIDE - 6.0)
    r = _at(OUTSIDE - 6.0)
    stroke, _s = _snap_arc(source, r, moves=(_at(OUTSIDE + 0.5, r=0.025), r))
    assert _end(stroke) == ENDS['L2']
    assert stroke.end[0] == pytest.approx(r[0], abs=1e-12)
    assert stroke.end[1] == pytest.approx(r[1], abs=1e-12)


def test_snapped_heading_anchor_is_l1_end():
    # #4625 FU: pointer on the L2 side of the bisector, P on the L1 side.
    # The snapped heading, not the raw pointer, picks L1.end.
    source = (
        HEAD
        + "    P = sk.point(28.0 * mm, -3.0 * mm, name='P')\n"
        + L1 + L2 + TAIL)
    uv = (0.026, -0.008)
    stroke, _s = _snap_arc(source, uv)
    assert _end(stroke) == ENDS['L1']
    assert stroke.end[0] == pytest.approx(0.028, abs=1e-12)
    assert stroke.end[1] == pytest.approx(-0.003, abs=1e-12)
    assert stroke.sweep_angle == pytest.approx(-0.718, abs=0.002)
