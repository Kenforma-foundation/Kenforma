"""UI: Infinite Line tool writes ``sk.infinite_line``."""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import (
    SKETCH_TOOLS, TOOL_INFINITE_LINE, SketchDrawSession, SketchStroke,
)
from kenforma.ui.sketch_emit import MSG_STROKE_KIND, apply_stroke
from kenforma.ui.sketch_flyouts import (
    FAMILIES, HINT_INFINITE_LINE_DIR, HINT_INFINITE_LINE_POINT, HINTS,
    STATUS_INFINITE_LINE, TIP_INFINITE_LINE, tool_status_hint,
)
from kenforma.ui.sketch_on_plane import place_on_standard


SRC = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''


def test_infinite_line_is_a_sketch_tool():
    assert TOOL_INFINITE_LINE == 'infinite_line'
    assert TOOL_INFINITE_LINE in SKETCH_TOOLS
    assert FAMILIES['line'][-1][0] == 'infinite_line'
    assert FAMILIES['line'][-1][3] == TIP_INFINITE_LINE
    assert TIP_INFINITE_LINE == (
        'Infinite Line: click a point, then a direction')
    assert STATUS_INFINITE_LINE == (
        'Infinite Line: click a point, then a direction. Esc cancels.')
    assert HINTS['infinite_line'] == (
        HINT_INFINITE_LINE_POINT, HINT_INFINITE_LINE_DIR)
    assert HINT_INFINITE_LINE_POINT == 'Infinite Line: click a point.'
    assert HINT_INFINITE_LINE_DIR == 'Infinite Line: click a direction.'
    assert tool_status_hint('infinite_line', 0) == HINT_INFINITE_LINE_POINT
    assert MSG_STROKE_KIND == (
        'That stroke is not a line, centerline, infinite line, point, '
        'circle, arc, '
        'rectangle, polygon, slot, spline, or ellipse.')


def test_click_click_commits_infinite_line():
    session = SketchDrawSession(tool=TOOL_INFINITE_LINE)
    assert session.press((0.0, 0.0), (10.0, 10.0)) is None
    assert session.release((0.0, 0.0), (10.0, 10.0)) is None
    session.press((0.01, 0.0), (40.0, 10.0))
    stroke = session.release((0.01, 0.0), (40.0, 10.0))
    assert stroke is not None
    assert stroke.kind == TOOL_INFINITE_LINE


def test_emit_writes_infinite_line_call():
    stroke = SketchStroke('infinite_line', (0.0, 0.0), (0.01, 0.0))
    got = apply_stroke(SRC, place_on_standard('xy'), stroke)
    assert 'sk.infinite_line' in got.text
    assert 'sk.line' not in got.text.split('def profile', 1)[1]
    assert 'an infinite line' in got.summary


def test_emit_reserves_only_one_point_name():
    first = apply_stroke(
        SRC, place_on_standard('xy'),
        SketchStroke('infinite_line', (0.0, 0.0), (0.01, 0.0)),
    )
    body = first.text.split('def profile', 1)[1]
    assert 'A = sk.point' in body
    assert 'B = sk.point' not in body
    second = apply_stroke(
        first.text, place_on_standard('xy'),
        SketchStroke('infinite_line', (0.0, 0.01), (0.01, 0.01)),
    )
    body = second.text.split('def profile', 1)[1]
    assert 'B = sk.point' in body


def test_apply_stroke_refusal_text_is_pinned():
    got = apply_stroke(
        SRC, place_on_standard('xy'),
        SketchStroke('not_a_tool', (0.0, 0.0), (0.01, 0.0)),
    )
    assert isinstance(got, Refusal)
    assert got.message == MSG_STROKE_KIND
