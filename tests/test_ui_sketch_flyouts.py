"""#3359: flyout variants, last-used memory, pinned source, undo.

Behaviour mutant: midmirror is killed by
test_midpoint_line_writes_relation_clicks_and_typed_length (midpoint
off the origin; 2*mid − end).
"""

from __future__ import annotations

import math

from kenforma.runner import KenformaRunner
from kenforma.solver import ConstraintSystemStatus, diagnose_sketch
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import (
    SketchDrawSession, SketchStroke, TOOL_MIDPOINT_LINE, TOOL_PARALLELOGRAM,
    TOOL_THREE_POINT_ARC, TOOL_THREE_POINT_CENTER, TOOL_THREE_POINT_CORNER,
    midpoint_line_ends,
    parallelogram_corners, three_point_arc_locus, three_point_center_corners,
    three_point_corner_corners,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_center_rectangle, apply_stroke
from kenforma.ui.primary_chrome import (
    command_by_id, filter_commands, spec_should_grey,
)
from kenforma.ui.sketch_flyouts import (
    DISABLED_TIP, ENABLED_TOOLS, FAMILIES, FLYOUT_LABEL_MIN_WIDTH,
    LINE_LETTER_TOOLS, PALETTE_HANDLER, SKETCH_FIRST_TIP,
    bind_flyout_trigger, flyout_has_menu_arrow, flyout_labels_fit,
    flyout_palette_enabled, is_flyout_harvest_duplicate,
    palette_disabled_reason, remember, remembered, resolve_family,
    tool_status_hint, visible_family_rows,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.ui.sketch_typed_dimension import apply_typed_length_constraint
from kenforma.units import execute_kenforma_source

MM = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='plate')\n"
)


class _Store:
    def __init__(self):
        self.d = {}

    def value(self, key, default=None):
        return self.d.get(key, default)

    def setValue(self, key, value):
        self.d[key] = value


def _xy():
    return place_on_standard('xy')


def _body(text: str) -> str:
    start = text.index('def sketch(sk):')
    end = text.index('return sk', start)
    return text[start:end]


def _write_and_undo(stroke: SketchStroke) -> SourceEdit:
    got = apply_stroke(MM, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    span = text_change_span(MM, got.text)
    applied = MM[:span[0]] + span[3] + MM[span[1]:]
    assert applied == got.text
    undone = applied[:span[0]] + span[2] + applied[span[0] + len(span[3]):]
    assert undone == MM
    return got


def _click(session, uv, px):
    session.press(uv, px)
    return session.release(uv, px)


def _mm(line) -> float:
    return math.hypot(line.end.x - line.start.x, line.end.y - line.start.y) * 1000


def _typed_width(kind, start, end, hover=None) -> SourceEdit:
    s = SketchDrawSession(tool=kind)
    assert _click(s, start, (0.0, 0.0)) is None
    assert _click(s, end, (40.0, 0.0)) is None
    if hover is not None:
        s.move(hover, (50.0, 20.0))
    stroke = s.apply_number(0.02)
    geo = apply_stroke(MM, _xy(), stroke)
    assert geo.created == ('L2',), geo.created
    dim = apply_typed_length_constraint(
        geo.text, _xy(), stroke, '20', geo.created)
    assert 'sk.length(L2) == 20 * mm' in dim.text
    return dim


def test_last_used_memory_hints_and_face_tooltips():
    store = _Store()
    assert remembered('line', store) == 'line'
    remember('midpoint_line', store)
    remember('parallelogram', store)
    remember('centerline', store)
    remember('tangent_arc', store)
    remember('three_point_arc', store)
    assert resolve_family('line', store) == 'centerline'
    assert resolve_family('rectangle', store) == 'parallelogram'
    assert resolve_family('arc', store) == 'three_point_arc'
    store.setValue('sketchLineTool', 'nope')
    assert remembered('line', store) == 'line'
    assert 'tangent_arc' in ENABLED_TOOLS
    assert 'three_point_arc' in ENABLED_TOOLS
    assert DISABLED_TIP == 'Not in this build yet'
    assert tool_status_hint('midpoint_line', 0) == 'Midpoint Line: click the midpoint.'
    assert tool_status_hint('midpoint_line', 1) == 'Midpoint Line: click an endpoint. Type a length.'
    assert tool_status_hint('three_point_corner_rectangle', 0) == '3 Point Corner Rectangle: click the first corner.'
    assert tool_status_hint('three_point_corner_rectangle', 1) == '3 Point Corner Rectangle: click the second corner.'
    assert tool_status_hint('three_point_corner_rectangle', 2) == '3 Point Corner Rectangle: click the width.'
    assert tool_status_hint('three_point_center_rectangle', 0) == '3 Point Center Rectangle: click the centre.'
    assert tool_status_hint('three_point_center_rectangle', 1) == '3 Point Center Rectangle: click the edge midpoint.'
    assert tool_status_hint('three_point_center_rectangle', 2) == '3 Point Center Rectangle: click the width.'
    assert tool_status_hint('parallelogram', 0) == 'Parallelogram: click the first corner.'
    assert tool_status_hint('parallelogram', 1) == 'Parallelogram: click the second corner.'
    assert tool_status_hint('parallelogram', 2) == 'Parallelogram: click the third corner.'
    assert tool_status_hint('three_point_arc', 0) == '3 Point Arc: click the start.'
    assert tool_status_hint('three_point_arc', 1) == '3 Point Arc: click the end.'
    assert tool_status_hint('three_point_arc', 2) == (
        '3 Point Arc: click a point on the arc. Type a radius.')
    assert tool_status_hint('tangent_arc', 0) == (
        'Tangent Arc: click the endpoint of a line or arc.')
    assert tool_status_hint('tangent_arc', 1) == (
        'Tangent Arc: click the end. Type a radius.')
    assert [FAMILIES[f][0][3] for f in ('line', 'rectangle', 'arc')] == [
        'Line: click-click or drag a line',
        'Corner Rectangle: click-drag a corner to the opposite corner',
        'Centerpoint Arc: centre to start, then the end',
    ]


def test_corner_rectangle_writes_hv_and_undo_restores():
    got = _write_and_undo(SketchStroke('rectangle', (0.0, 0.0), (0.02, 0.01)))
    assert got.created == ('L1',)
    assert _body(got.text) == (
        "def sketch(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(20.0 * mm, 0.0 * mm, name='B')\n"
        "    C = sk.point(20.0 * mm, 10.0 * mm, name='C')\n"
        "    D = sk.point(0.0 * mm, 10.0 * mm, name='D')\n"
        "    L1 = sk.line(A, B)\n"
        "    L2 = sk.line(B, C)\n"
        "    L3 = sk.line(C, D)\n"
        "    L4 = sk.line(D, A)\n"
        "    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), "
        "sk.vertical(L2), sk.vertical(L4))\n    "
    )
    assert got.summary == 'Drew a rectangle on XY.'
    assert apply_center_rectangle(
        MM, _xy(), (0.02, 0.01), (0.04, 0.03)).created == ('L1',)


def test_midpoint_line_writes_relation_clicks_and_typed_length():
    got = _write_and_undo(
        SketchStroke('midpoint_line', (0.02, 0.01), (0.04, 0.01)))
    assert got.created == ('L1',)
    assert _body(got.text) == (
        "def sketch(sk):\n"
        "    A = sk.point(20.0 * mm, 10.0 * mm, name='A')\n"
        "    B = sk.point(40.0 * mm, 10.0 * mm, name='B')\n"
        "    C = sk.point(0.0 * mm, 10.0 * mm, name='C')\n"
        "    L1 = sk.line(B, C)\n"
        "    sk.constrain(sk.midpoint(A, L1))\n    "
    )
    s = SketchDrawSession(tool=TOOL_MIDPOINT_LINE)
    assert _click(s, (0.02, 0.01), (20.0, 10.0)) is None
    assert s.length_stage is True
    assert _click(s, (0.04, 0.01), (40.0, 10.0)).kind == TOOL_MIDPOINT_LINE
    s = SketchDrawSession(tool=TOOL_MIDPOINT_LINE)
    _click(s, (0.02, 0.01), (20.0, 10.0))
    typed = s.apply_number(0.04)
    a, b = midpoint_line_ends(typed.start, typed.end)
    assert (round(a[0], 9), round(a[1], 9), round(b[0], 9), round(b[1], 9)) == (
        0.04, 0.01, 0.0, 0.01)


def test_three_point_corner_typed_width_and_30deg_extrude():
    p1, p2, p3 = (0.0, 0.0), (0.04, 0.0), (0.0, 0.02)
    dim = _typed_width(TOOL_THREE_POINT_CORNER, p1, p2)
    sketch = execute_kenforma_source(dim.text)['sketch']()
    KenformaRunner()._check_sketch(sketch)
    l1, l2 = list(sketch._lines.values())[:2]
    assert (round(_mm(l1), 9), round(_mm(l2), 9)) == (40.0, 20.0)
    body = _body(_write_and_undo(SketchStroke(
        TOOL_THREE_POINT_CORNER, p1, p2,
        points=three_point_corner_corners(p1, p2, p3), mid=p3)).text)
    assert 'sk.constrain(sk.parallel(L1, L3), sk.parallel(L2, L4))' in body
    assert 'sk.constrain(sk.perpendicular(L1, L2))' in body
    assert 'sk.horizontal' not in body
    ang = math.radians(30)
    a, b = (0.0, 0.0), (0.04 * math.cos(ang), 0.04 * math.sin(ang))
    c = (b[0] - 0.02 * math.sin(ang), b[1] + 0.02 * math.cos(ang))
    corners = three_point_corner_corners(a, b, c)
    got = apply_stroke(MM, _xy(), SketchStroke(
        TOOL_THREE_POINT_CORNER, a, b, points=corners, mid=c))
    result = KenformaRunner().run_source(
        got.text + "part.extrude(sketch, depth=8.0 * mm, name='Pad')\n")
    sketch = execute_kenforma_source(got.text)['sketch']()
    check = KenformaRunner()._check_sketch(sketch)
    ab = (corners[1][0] - corners[0][0], corners[1][1] - corners[0][1])
    ad = (corners[3][0] - corners[0][0], corners[3][1] - corners[0][1])
    assert (not result.errors and result.part is not None and check.dof > 0
            and abs(ab[0] * ad[0] + ab[1] * ad[1]) < 1e-12
            and diagnose_sketch(sketch) is not ConstraintSystemStatus.OVERCONSTRAINED)


def test_three_point_center_source_typed_width_and_extrude():
    centre, mid, width = (0.02, 0.01), (0.04, 0.01), (0.02, 0.03)
    got = _write_and_undo(SketchStroke(
        TOOL_THREE_POINT_CENTER, centre, mid,
        points=three_point_center_corners(centre, mid, width), mid=width))
    body = _body(got.text)
    assert 'sk.construction(D1)' in body and 'sk.midpoint(A, CL1)' in body
    assert 'sk.parallel(L1, L3)' in body and 'sk.perpendicular(L1, L2)' in body
    assert 'sk.horizontal' not in body
    dim = _typed_width(TOOL_THREE_POINT_CENTER, centre, mid)
    result = KenformaRunner().run_source(
        dim.text + "part.extrude(sketch, depth=8.0 * mm, name='Pad')\n")
    assert not result.errors and result.part is not None


def test_parallelogram_source_typed_width_extrude_and_zero_area():
    p1, p2, p3 = (0.0, 0.0), (0.04, 0.0), (0.05, 0.02)
    got = _write_and_undo(SketchStroke(
        TOOL_PARALLELOGRAM, p1, p2, points=parallelogram_corners(p1, p2, p3),
        mid=p3))
    assert 'sk.parallel(L1, L3)' in got.text and 'perpendicular' not in got.text
    _typed_width(TOOL_PARALLELOGRAM, p1, p2, p3)
    s = SketchDrawSession(tool=TOOL_PARALLELOGRAM)
    assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
    assert _click(s, (0.03, 0.0), (30.0, 0.0)) is None
    got = apply_stroke(MM, _xy(), _click(s, (0.04, 0.02), (40.0, 20.0)))
    result = KenformaRunner().run_source(
        got.text + "part.extrude(sketch, depth=8.0 * mm, name='Pad')\n")
    check = KenformaRunner()._check_sketch(
        execute_kenforma_source(got.text)['sketch']())
    assert not result.errors and check.dof > 0
    assert isinstance(apply_stroke(MM, _xy(), SketchStroke(
        TOOL_PARALLELOGRAM, (0.0, 0.0), (0.03, 0.0),
        points=((0.0, 0.0), (0.03, 0.0), (0.06, 0.0), (0.03, 0.0)))), Refusal)


def test_three_point_arc_source_undo_and_circumscribed_radius():
    p1, p2, p3 = (0.0, 0.0), (0.02, 0.0), (0.01, 0.01)
    locus = three_point_arc_locus(p1, p2, p3)
    centre, radius, start, sweep = locus
    s = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    assert _click(s, p1, (0.0, 0.0)) is None
    assert _click(s, p2, (20.0, 0.0)) is None
    stroke = _click(s, p3, (10.0, 10.0))
    got = _write_and_undo(stroke)
    body = _body(got.text)
    assert 'sk.arc(' in body
    assert 'sk.line' not in body
    assert got.summary == 'Drew an arc on XY.'
    sketch = execute_kenforma_source(got.text)['sketch']()
    KenformaRunner()._check_sketch(sketch)
    arc = next(iter(sketch._arcs.values()))
    assert abs(arc.radius - radius) < 1e-9
    assert abs(arc.center.x - centre[0]) < 1e-9
    assert abs(arc.center.y - centre[1]) < 1e-9
    assert FAMILIES['arc'][2][0] == 'three_point_arc' and FAMILIES['arc'][2][4] is False
    assert FAMILIES['arc'][1][0] == 'tangent_arc' and FAMILIES['arc'][1][4] is False


def test_ctrl_k_reaches_every_flyout_variant_and_disabled_reason():
    """#3418 HIGH 1: flyout variants are catalog rows, not harvest-only."""
    expected = (
        ('Midpoint Line', 'sketch_midpoint_line', 'Midpoint Line'),
        ('Parallelogram', 'sketch_parallelogram', 'Parallelogram'),
        ('Center Rectangle', 'sketch_center_rectangle', 'Center Rectangle'),
        ('Centre Rectangle', 'sketch_center_rectangle', 'Center Rectangle'),
        ('Centre', 'sketch_center_rectangle', 'Center Rectangle'),
        ('3 Point', 'sketch_three_point_arc', '3 Point Arc'),
        ('Tangent Arc', 'sketch_tangent_arc', 'Tangent Arc'),
    )
    for query, key, title in expected:
        hits = filter_commands(query)
        assert hits[0].id == key
        assert hits[0].title == title
    tangent = command_by_id('sketch_tangent_arc')
    assert tangent is not None
    assert tangent.handler == PALETTE_HANDLER
    assert spec_should_grey(tangent) is False
    assert palette_disabled_reason(tangent.key) == ''
    assert DISABLED_TIP.lower() not in tangent.haystack
    mid = command_by_id('sketch_midpoint_line')
    assert flyout_palette_enabled(None) is True
    assert spec_should_grey(mid) is False
    class _Idle:
        _viewport = type('V', (), {'sketch_plane': None})()
    class _Sitting:
        _viewport = type('V', (), {'sketch_plane': object()})()
    assert spec_should_grey(mid, _Idle()) is True
    assert palette_disabled_reason(mid.key, _Idle()) == SKETCH_FIRST_TIP
    assert spec_should_grey(mid, _Sitting()) is False
    assert is_flyout_harvest_duplicate('center_rectangle') is True
    assert is_flyout_harvest_duplicate('point') is False
    picked = []

    class _Win:
        def _set_sketch_tool(self, tool: str) -> None:
            picked.append(tool)

    bind_flyout_trigger(_Win(), mid)()
    assert picked == ['midpoint_line']
    bind_flyout_trigger(_Win(), tangent)()
    assert picked[-1] == 'tangent_arc'


def test_l_letter_does_not_arm_centerline():
    """#3418 MEDIUM 2: L stays in {line, midpoint_line}."""
    store = _Store()
    remember('centerline', store)
    assert resolve_family('line', store) == 'centerline'
    assert resolve_family('line', store, letter=True) == 'line'
    remember('midpoint_line', store)
    assert resolve_family('line', store, letter=True) == 'midpoint_line'
    assert LINE_LETTER_TOOLS == frozenset({'line', 'midpoint_line'})
    remember('parallelogram', store)
    assert resolve_family('rectangle', store, letter=True) == 'parallelogram'


def test_flyout_labels_fit_only_at_default_window_width():
    """S1: icon-only below 1400 so 1280 / 1024 match main."""
    assert FLYOUT_LABEL_MIN_WIDTH == 1400
    assert flyout_labels_fit(1400) is True
    assert flyout_labels_fit(1399) is False
    assert flyout_labels_fit(1280) is False
    assert flyout_labels_fit(1024) is False


def test_disabled_arc_rows_are_hidden_and_arrow_follows_live_count():
    """#3418 MEDIUM 4: hide dead Arc rows; drop the split arrow at one live."""
    visible = {row[0] for row in visible_family_rows('arc')}
    assert visible == {'arc', 'tangent_arc', 'three_point_arc'}
    assert 'tangent_arc' in visible
    assert flyout_has_menu_arrow('arc') is True
    assert flyout_has_menu_arrow('line') is True
    assert flyout_has_menu_arrow('rectangle') is True
    assert flyout_has_menu_arrow('missing') is False
    move = visible_family_rows('move')
    assert [row[0] for row in move] == [
        'move', 'copy', 'rotate', 'scale', 'stretch']
    assert len(move) == 5
    assert flyout_has_menu_arrow('move') is True
