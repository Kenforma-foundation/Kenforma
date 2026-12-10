"""Tangent Arc corner switch needs travel on screen too (#4640 UXC FU).

No Qt. #4640 keeps the shown end of a corner arc until the other end's
tangent is TANGENT_ARC_SWITCH_RAD (10 deg) closer to the heading. Near
the start that band is under a pixel, so a one-pixel wobble still
flipped the arc. The switch now also needs the pointer 3 px past the
bisector on screen, and within 3 px of the start the shown end stays.
Far from the start, and with no screen scale, the 10 deg rule is
unchanged. The first pick is unchanged.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui import sketch_draw
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import overlay_entities
from kenforma.ui.sketch_draw import (
    TANGENT_ARC_SWITCH_RAD,
    TOOL_TANGENT_ARC,
    SketchDrawSession,
)
from kenforma.ui.sketch_on_plane import place_on_standard

SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part
part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(20.0 * mm, 0.0 * mm, name='B')
    C = sk.point(20.0 * mm, 10.0 * mm, name='C')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    return sk
"""
CORNER = (0.020, 0.0)
PX_PER_M = 1000.0           # 1 mm == 1 px
OUTSIDE = -45.0             # bisector between L1 (0 deg) and L2 (-90 deg)
L1_END = ('L1', 'end')
L2_END = ('L2', 'start')


def _at(deg, r_px):
    a = math.radians(deg)
    r = r_px / PX_PER_M
    return (CORNER[0] + r * math.cos(a), CORNER[1] + r * math.sin(a))


def _session(px_per_m=PX_PER_M):
    got = overlay_entities(SOURCE, place_on_standard('xy'))
    assert not isinstance(got, Refusal), got
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = got
    s.px_per_m = px_per_m
    s.sketch_snap = False
    s.press(CORNER, (0.0, 0.0))
    assert s.release(CORNER, (0.0, 0.0)) is None
    return s


def _shown(s):
    a = s._tan_anchor
    return (a.source_name, a.source_role)


def _arc_end(s, end):
    s.press(end, (9.0, 9.0))
    stroke = s.release(end, (9.0, 9.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC
    return (stroke.source_name, stroke.source_role)


def test_floor_is_three_px_of_lateral_travel():
    f = sketch_draw._tangent_arc_switch_rad
    assert sketch_draw._TANGENT_ARC_SWITCH_PX == 3.0
    assert f(None) == TANGENT_ARC_SWITCH_RAD
    assert f(0.0) == TANGENT_ARC_SWITCH_RAD
    assert f(50.0) == TANGENT_ARC_SWITCH_RAD
    assert f(10.0) == pytest.approx(2.0 * math.asin(0.3), abs=1e-15)
    assert f(10.0) > TANGENT_ARC_SWITCH_RAD
    # The two rules cross where 3 px of travel is 10 deg (~17.3 px).
    cross = 3.0 / math.sin(TANGENT_ARC_SWITCH_RAD / 2.0)
    assert f(cross * 1.01) == TANGENT_ARC_SWITCH_RAD
    assert f(cross * 0.99) > TANGENT_ARC_SWITCH_RAD
    assert f(3.0) == math.inf
    assert f(2.0) == math.inf


@pytest.mark.parametrize('r_px,deg,want', [
    (10.0, OUTSIDE - 6.0, L1_END),     # 12 deg, only 1.0 px past: holds
    (10.0, OUTSIDE - 16.0, L1_END),    # 32 deg, 2.8 px past: holds
    (10.0, OUTSIDE - 19.0, L2_END),    # 38 deg, 3.3 px past: switches
    (50.0, OUTSIDE - 6.0, L2_END),     # far out: the 10 deg rule decides
])
def test_switch_needs_three_px_past_the_bisector(r_px, deg, want):
    s = _session()
    s.move(_at(OUTSIDE + 0.5, r_px), (5.0, 5.0))
    assert _shown(s) == L1_END
    assert s.move(_at(deg, r_px), (5.0, 5.0)) is not None
    assert _shown(s) == want
    assert _arc_end(s, _at(deg, r_px)) == want


def test_one_px_wobble_near_the_start_keeps_the_end():
    # At 6 px a 1 px wobble is ~10 deg: on main it flipped the arc.
    s = _session()
    s.move(_at(OUTSIDE + 1.0, 6.0), (5.0, 5.0))
    shown = s._tan_anchor
    for deg in (OUTSIDE - 10.5, OUTSIDE + 1.0, OUTSIDE - 10.5):
        s.move(_at(deg, 6.0), (5.0, 5.0))
        assert s._tan_anchor is shown, deg
    assert _arc_end(s, _at(OUTSIDE - 10.5, 6.0)) == L1_END


def test_within_three_px_the_shown_end_stays():
    s = _session()
    s.move(_at(OUTSIDE + 0.5, 2.5), (5.0, 5.0))
    assert _shown(s) == L1_END
    s.move(_at(-85.0, 2.5), (5.0, 5.0))     # 80 deg closer to L2
    assert _shown(s) == L1_END
    s.move(_at(-85.0, 20.0), (5.0, 5.0))    # same heading, further out
    assert _shown(s) == L2_END


def test_first_pick_near_the_start_is_unchanged():
    s = _session()
    s.move(_at(OUTSIDE - 0.5, 1.0), (5.0, 5.0))
    assert _shown(s) == L2_END
    s = _session()
    s.move(_at(OUTSIDE + 0.5, 1.0), (5.0, 5.0))
    assert _shown(s) == L1_END


@pytest.mark.parametrize('px_per_m', [None, 0.0])
def test_no_screen_scale_keeps_the_angular_rule(px_per_m):
    s = _session(px_per_m)
    s.move(_at(OUTSIDE + 0.5, 5.0), (5.0, 5.0))
    assert _shown(s) == L1_END
    s.move(_at(OUTSIDE - 4.0, 5.0), (5.0, 5.0))
    assert _shown(s) == L1_END
    s.move(_at(OUTSIDE - 6.0, 5.0), (5.0, 5.0))
    assert _shown(s) == L2_END
