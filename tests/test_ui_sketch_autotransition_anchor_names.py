"""Autotransition anchor names (#3604 NIT-B, NIT-A). No Qt.

NIT-B: when a collinear neighbour ends at the chain end with the same
leaving tangent, ``_named_last_segment`` took the last match, so the
transition arc's ``sk.tangent(...)`` could name the neighbour. The
session now remembers where the committed segment started
(``_chain_last_from``) and prefers the entity whose other end is
there; with no such entity it keeps today's last match.

NIT-A: the written source is bound (real overlay entities), and the
emitted arc's ``tangent(...)`` / ``coincident(...)`` name the line
just drawn, not the neighbour.

Mutants (Planner r1210_): M1 ``own`` ignored (return best) → 2 fail;
M2 ``_chain_last_from`` never set for lines → 4 fail; M3 reset keeps
``_chain_last_from`` → 1 fail; M4 arc origin x = arc end x → 1 fail.
On main 0e5ed736: 4 fail.
"""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayLine, attach_sketch_geometry, overlay_entities,
)
from kenforma.ui.sketch_draw import TOOL_LINE, SketchDrawSession
from kenforma.ui.sketch_emit import SourceEdit, apply_stroke
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source

EMPTY = """\
from kenforma.part import Part
part = Part(name='plate')
"""

# Collinear neighbour ending at B=(20 mm, 0) and leaving along +x, the
# same G1 tangent as the committed line A→B.
NEIGHBOUR = OverlayLine(
    name='N9', start_name='S', end_name='E',
    start_uv=(-0.010, 0.0), end_uv=(0.020, 0.0), lineno=99)


def _xy():
    return place_on_standard('xy')


def _live(source):
    got = overlay_entities(source, _xy())
    assert not isinstance(got, Refusal), got
    sketch = execute_kenforma_source(source)['sketch']()
    return tuple(attach_sketch_geometry(got, sketch))


def _click(session, uv, px):
    session.press(uv, px)
    return session.release(uv, px)


def _write(source, stroke):
    got = apply_stroke(source, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    return got


def _line_session():
    s = SketchDrawSession(tool=TOOL_LINE)
    s.px_per_m = 1000.0
    assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
    stroke = _click(s, (0.020, 0.0), (20.0, 0.0))
    assert stroke is not None and stroke.kind == 'line'
    got = _write(EMPTY, stroke)
    return s, got.text


def _committed_lineno(entities):
    lines = [e for e in entities if type(e).__name__ == 'OverlayLine']
    assert len(lines) == 1
    return int(lines[0].lineno)


def test_neighbour_after_committed_line_does_not_name_the_arc():
    s, text = _line_session()
    live = _live(text)
    s.entities = live + (NEIGHBOUR,)
    assert s.toggle_chain_arc() is True
    anchor = s._tan_anchor
    assert anchor.source_lineno == _committed_lineno(live)
    assert anchor.source_name != 'N9'
    assert anchor.point_name == 'B'


def test_neighbour_before_committed_line_still_loses():
    s, text = _line_session()
    live = _live(text)
    s.entities = (NEIGHBOUR,) + live
    assert s.toggle_chain_arc() is True
    assert s._tan_anchor.source_lineno == _committed_lineno(live)
    assert s._tan_anchor.point_name == 'B'


def test_no_own_segment_keeps_last_match():
    s, _text = _line_session()
    other = OverlayLine(
        name='N8', start_name='S8', end_name='E8',
        start_uv=(-0.020, 0.0), end_uv=(0.020, 0.0), lineno=98)
    s.entities = (other, NEIGHBOUR)
    assert s.toggle_chain_arc() is True
    assert s._tan_anchor.source_name == 'N9'
    assert s._tan_anchor.point_name == 'E'


def test_emitted_arc_names_the_new_line():
    s, text = _line_session()
    s.entities = _live(text) + (NEIGHBOUR,)
    assert s.toggle_chain_arc() is True
    arc = _click(s, (0.030, 0.010), (30.0, 10.0))
    assert arc is not None and arc.kind == 'tangent_arc'
    got = _write(text, arc)
    assert 'sk.coincident(A1.start, B)' in got.text
    assert 'sk.tangent(L0, A1)' in got.text
    assert 'N9' not in got.text and 'E)' not in got.text
    assert 'L0 = sk.line(A, B)' in got.text
    execute_kenforma_source(got.text)['sketch']()


def test_chain_origin_follows_lines_and_arcs():
    s, text = _line_session()
    assert s._chain_last_from == (0.0, 0.0)
    s.entities = _live(text)
    assert s.toggle_chain_arc() is True
    arc = _click(s, (0.030, 0.010), (30.0, 10.0))
    assert arc is not None
    start = s._chain_last_from
    assert abs(start[0] - 0.020) < 1e-12 and abs(start[1]) < 1e-12


def test_reset_clears_chain_origin():
    s, _text = _line_session()
    assert s._chain_last_from is not None
    s._reset_chain_transition()
    assert s._chain_last_from is None
