"""Tangent Arc at a corner leaves along the end the pointer heads to (#3591).

No Qt. At ``L1.end == L2.start`` both ends tie. The pointer picks the
end whose leaving tangent it follows: continuing L1 gives a G1 arc on
L1, the reverse pointer gives one on L2, whatever the file order.
A lone endpoint is unchanged.
"""

from __future__ import annotations

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import overlay_entities
from kenforma.ui.sketch_draw import (
    TOOL_TANGENT_ARC,
    SketchDrawSession,
    tangent_arc_anchor_at,
    _tangent_arc_tied_anchors,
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
ALONG_L1 = (0.030, 0.005)     # continues A->B
BACK_L2 = (0.015, -0.008)     # leaves B away from C (reverse of L2)
PX_PER_M = 1000.0


def _xy():
    return place_on_standard('xy')


def _session(source):
    got = overlay_entities(source, _xy())
    assert not isinstance(got, Refusal), got
    s = SketchDrawSession(tool=TOOL_TANGENT_ARC)
    s.entities = got
    s.px_per_m = PX_PER_M
    s.sketch_snap = False
    return s


def _arc(source, end, *, moves=()):
    s = _session(source)
    s.press(CORNER, (0.0, 0.0))
    assert s.release(CORNER, (0.0, 0.0)) is None
    for uv in moves:
        s.move(uv, (5.0, 5.0))
    s.press(end, (9.0, 9.0))
    stroke = s.release(end, (9.0, 9.0))
    assert stroke is not None and stroke.kind == TOOL_TANGENT_ARC
    edit = apply_stroke(source, _xy(), stroke)
    assert isinstance(edit, SourceEdit), edit
    return stroke, edit.text


def _arc_name(text):
    return [ln for ln in text.splitlines()
            if 'sk.arc(' in ln][0].split('=')[0].strip()


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_corner_ties_both_ends(order):
    got = overlay_entities(ORDERS[order], _xy())
    tied = _tangent_arc_tied_anchors(CORNER, got, px_per_m=PX_PER_M)
    assert sorted((a.source_name, a.source_role) for a in tied) == [
        ('L1', 'end'), ('L2', 'start')]
    # The single-anchor helper still returns the later end.
    assert tangent_arc_anchor_at(
        CORNER, got, px_per_m=PX_PER_M) == tied[-1]


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_pointer_continuing_l1_leaves_along_l1(order):
    stroke, text = _arc(ORDERS[order], ALONG_L1)
    assert (stroke.source_name, stroke.source_role) == ('L1', 'end')
    arc = _arc_name(text)
    assert f'sk.tangent(L1, {arc})' in text
    # G1 with L1 (along +x): the centre sits straight above B.
    assert abs(stroke.start[0] - 0.020) < 1e-12


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_reverse_pointer_leaves_along_l2(order):
    stroke, text = _arc(ORDERS[order], BACK_L2)
    assert (stroke.source_name, stroke.source_role) == ('L2', 'start')
    arc = _arc_name(text)
    assert f'sk.tangent(L2, {arc})' in text
    # G1 with L2 (leaving along -y): the centre sits on y == 0.
    assert abs(stroke.start[1]) < 1e-12


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_written_corner_arc_solves(order):
    _stroke, text = _arc(ORDERS[order], ALONG_L1)
    sketch = execute_kenforma_source(text)['sketch']()
    arc = next(iter(sketch._arcs.values()))
    assert abs(arc.center.x - 0.020) < 1e-9
    assert abs(arc.start.x - 0.020) < 1e-9 and abs(arc.start.y) < 1e-9


def test_draft_follows_the_pointer_then_release_wins():
    # The live draft re-picks per move; the release pointer decides.
    stroke, _text = _arc(ORDERS['L1-first'], ALONG_L1,
                         moves=(BACK_L2, ALONG_L1))
    assert stroke.source_name == 'L1'
    stroke, _text = _arc(ORDERS['L1-first'], BACK_L2,
                         moves=(ALONG_L1,))
    assert stroke.source_name == 'L2'


def test_draft_shows_the_picked_end():
    s = _session(ORDERS['L2-first'])
    s.press(CORNER, (0.0, 0.0))
    s.release(CORNER, (0.0, 0.0))
    draft = s.move(ALONG_L1, (5.0, 5.0))
    assert draft is not None and abs(draft.start[0] - 0.020) < 1e-12
    draft = s.move(BACK_L2, (6.0, 6.0))
    assert draft is not None and abs(draft.start[1]) < 1e-12


def test_lone_endpoint_is_unchanged():
    # A has one end only: no tie, the arc leaves A reversed along L1.
    source = ORDERS['L1-first']
    got = overlay_entities(source, _xy())
    assert len(_tangent_arc_tied_anchors(
        (0.0, 0.0), got, px_per_m=PX_PER_M)) == 1
    s = _session(source)
    s.press((0.0, 0.0), (0.0, 0.0))
    s.release((0.0, 0.0), (0.0, 0.0))
    s.press((-0.005, 0.005), (9.0, 9.0))
    stroke = s.release((-0.005, 0.005), (9.0, 9.0))
    assert (stroke.source_name, stroke.source_role) == ('L1', 'start')


@pytest.mark.parametrize('order', sorted(ORDERS))
def test_bisector_pointer_keeps_the_later_end(order):
    # Equal pull from both ends: the later entity wins, as on main.
    stroke, _text = _arc(ORDERS[order], (0.025, -0.005))
    later = 'L2' if order == 'L1-first' else 'L1'
    assert stroke.source_name == later


def test_drag_release_pointer_decides():
    # Second press heads back along L2, the drag ends continuing L1.
    s = _session(ORDERS['L1-first'])
    s.press(CORNER, (0.0, 0.0))
    s.release(CORNER, (0.0, 0.0))
    s.press(BACK_L2, (9.0, 9.0))
    stroke = s.release(ALONG_L1, (9.0, 9.0))
    assert stroke is not None
    assert (stroke.source_name, stroke.source_role) == ('L1', 'end')
