"""Perimeter Circle (3-point) flyout. No Qt. No new kernel call."""

from __future__ import annotations

import ast
import math

from kenforma import sketch as sketch_mod
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, overlay_entities
from kenforma.ui.sketch_draw import (
    SKETCH_TOOLS, TOOL_CIRCLE, TOOL_PERIMETER_CIRCLE,
    THREE_POINT_ARC_SHORT_RADIUS, SketchDrawSession, SketchStroke,
    perimeter_circle_refusal,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, apply_perimeter_circle, apply_stroke,
)
from kenforma.ui.sketch_entity_feedback import entity_cue_uv
from kenforma.ui.sketch_snap import (
    KIND_MIDPOINT, KIND_ON_CURVE, SNAP_OVERDEFINE_STATUS, LinkCheck,
    SnapTarget,
)
from kenforma.ui.sketch_flyouts import (
    FAMILIES, remember, remembered, resolve_family, tool_status_hint,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span


MM = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='plate')\n"
)

LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

ARC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 40.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

#: Frozen on main at 1d41e569; SketchText added with A1 sketch text.
#: The Perimeter Circle emit must not grow this.
SKETCH_ALL = (
    'SketchPlane',
    'ConstraintExpr',
    'ConstraintOrigin',
    'SketchEntity',
    'ArcEndOffCircleError',
    'ArcStartOnCentreError',
    'ConicDegenerateError',
    'ConicRhoError',
    'ParabolaOffCurveError',
    'SketchPoint',
    'SketchLine',
    'SketchArc',
    'SketchCircle',
    'SketchConstruction',
    'SketchCurve',
    'SketchConic',
    'SketchParabola',
    'SketchStyleSpline',
    'SketchText',
    'SketchPicture',
    'InfiniteLineError',
    'SketchInfiniteLine',
    'SKETCH_CLOSE_TO_MODEL_FORMAT',
    'CloseToModelError',
    'Sketch',
    'ModelCurve',
    'PierceError',
    'LINKED_SOURCE_MISSING',
    'LinkedError',
    'LinkedPolyline',
    'LinkedSource',
    'SKETCH_LINKED_FORMAT',
    'ConvertError',
    'ConvertSource',
    'LIVE_CONVERT_SOURCE_MISSING',
    'SKETCH_CONVERT_FORMAT',
    'SKETCH_BLOCK_FORMAT',
    'MSG_DUPLICATE',
    'MSG_EMPTY',
    'MSG_NAME',
    'MSG_SCALE',
    'MSG_UNKNOWN',
    'BlockError',
    'SketchBlock',
    'SketchBlockInstance',
    'ArcPiece',
    'LinePiece',
    'TrimError',
    'TrimPlan',
    'plan_trim',
    'ExtendError',
    'ExtendPlan',
    'plan_extend',
    'ConstraintFate',
    'SplitError',
    'SplitPlan',
    'plan_split',
    'SKETCH_REPLACE_FORMAT',
    'MSG_ALIAS_CYCLE',
    'MSG_ALIAS_NEW',
    'MSG_DEGENERATE',
    'MSG_FORMAT',
    'MSG_FORMAT_INT',
    'MSG_FORMAT_REQUIRED',
    'MSG_KIND',
    'MSG_MISSING_NEW',
    'MSG_MISSING_OLD',
    'MSG_OFF_CIRCLE',
    'MSG_ORIGIN',
    'MSG_ORIGIN_NEW',
    'MSG_RECORD',
    'MSG_SAME',
    'MSG_TYPE',
    'MSG_WRAPS',
    'ReplaceError',
    'SketchCornerError',
    'SketchTransformError',
    'circular_pattern_entities',
    'linear_pattern_entities',
    'mirror_entities',
    'move_entities',
    'rotate_entities',
    'scale_entities',
    'stretch_entities',
    'infer_relations',
    'SketchIssue',
)

P1 = (0.0, 0.0)
P2 = (2.0, 0.0)
P3 = (0.0, 2.0)
CENTRE = (1.0, 1.0)
RADIUS = math.sqrt(2.0)
PX = 1000.0


class _Store:
    def __init__(self):
        self.d = {}

    def value(self, key, default=None):
        return self.d.get(key, default)

    def setValue(self, key, value):
        self.d[key] = value


def _xy():
    return place_on_standard('xy')


def _click(session, uv, px):
    session.press(uv, px)
    return session.release(uv, px)


def _three_clicks(p1=P1, p2=P2, p3=P3, session=None):
    s = session or SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    assert _click(s, p1, (0.0, 0.0)) is None
    assert _click(s, p2, (20.0, 0.0)) is None
    return s, _click(s, p3, (0.0, 20.0))


def _sk_calls(source: str) -> list[str]:
    tree = ast.parse(source)
    names = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                and fn.value.id == 'sk'):
            names.append(fn.attr)
    return names


def test_three_clicks_make_circumcircle():
    s, stroke = _three_clicks()
    assert stroke is not None
    assert stroke.kind == TOOL_PERIMETER_CIRCLE
    assert abs(stroke.start[0] - CENTRE[0]) < 1e-9
    assert abs(stroke.start[1] - CENTRE[1]) < 1e-9
    assert abs(stroke.radius - RADIUS) < 1e-9
    assert s.pending is False
    live = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    assert _click(live, P1, (0.0, 0.0)) is None
    assert _click(live, P2, (20.0, 0.0)) is None
    draft = live.move(P3, (0.0, 20.0))
    assert draft is not None and draft.kind == 'circle'
    assert abs(draft.start[0] - CENTRE[0]) < 1e-9
    assert abs(draft.start[1] - CENTRE[1]) < 1e-9
    assert abs(draft.radius - RADIUS) < 1e-9
    assert tool_status_hint('perimeter_circle', 0) == (
        'Perimeter Circle: click the first point.')
    assert tool_status_hint('perimeter_circle', 1) == (
        'Perimeter Circle: click the second point.')
    assert tool_status_hint('perimeter_circle', 2) == (
        'Perimeter Circle: click the third point. Type a radius.')
    assert FAMILIES['circle'][0] == (
        'circle', 'Circle', 'sketch_circle',
        'Circle: click the centre, then the radius', False)
    assert FAMILIES['circle'][1][1] == 'Perimeter Circle'
    assert FAMILIES['circle'][1][3] == (
        'Perimeter Circle: click three points on the circle')
    assert TOOL_PERIMETER_CIRCLE in SKETCH_TOOLS


def test_collinear_picks_refused_session_pending():
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    assert _click(s, P1, (0.0, 0.0)) is None
    assert _click(s, P2, (20.0, 0.0)) is None
    assert _click(s, (1.0, 0.0), (10.0, 0.0)) is None
    assert s.pending is True
    assert s.status_hint == (
        'The three points are in a line. Pick a point off the line.')
    assert str(perimeter_circle_refusal(P1, P2, (1.0, 0.0))) == (
        'The three points are in a line. Pick a point off the line.')


def test_coincident_picks_refused():
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    assert _click(s, P1, (0.0, 0.0)) is None
    assert _click(s, P1, (0.0, 0.0)) is None
    assert s.pending is True
    assert s.click_stage == 1
    assert s.status_hint == (
        'Two points are the same. Pick a different point.')
    third = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    _click(third, P1, (0.0, 0.0))
    _click(third, P2, (20.0, 0.0))
    assert _click(third, P2, (20.0, 0.0)) is None
    assert third.pending is True
    assert third.status_hint == (
        'Two points are the same. Pick a different point.')


def test_typed_radius_after_two_clicks():
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    assert _click(s, P1, (0.0, 0.0)) is None
    assert _click(s, P2, (20.0, 0.0)) is None
    assert s.length_stage is True
    s.move((1.0, 1.0), (10.0, 10.0))
    stroke = s.apply_number(RADIUS)
    assert stroke is not None
    assert abs(stroke.radius - RADIUS) < 1e-9
    assert abs(stroke.start[0] - CENTRE[0]) < 1e-9
    assert abs(stroke.start[1] - CENTRE[1]) < 1e-9
    assert s.pending is False
    assert len(stroke.points) == 2
    got = apply_stroke(MM, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    assert got.text.count('sk.point(') == 3
    assert 'sk.circle(' in got.text


def test_short_typed_radius_refused():
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    _click(s, P1, (0.0, 0.0))
    _click(s, P2, (20.0, 0.0))
    s.move((1.0, 1.0), (10.0, 10.0))
    assert s.apply_number(0.5) is None
    assert s.pending is True
    assert s.status_hint == THREE_POINT_ARC_SHORT_RADIUS
    assert s.status_hint == (
        'That radius is shorter than half the chord. Type a larger radius.')


def test_click_on_line_adds_on_curve():
    placed = _xy()
    entities = overlay_entities(LINE, placed)
    assert not isinstance(entities, Refusal)
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    s.entities = entities
    s.px_per_m = PX
    assert _click(s, (0.02, 0.0), (20.0, 0.0)) is None
    assert _click(s, (0.04, 0.02), (40.0, 20.0)) is None
    stroke = _click(s, (0.0, 0.02), (0.0, 20.0))
    assert stroke is not None
    got = apply_perimeter_circle(LINE, placed, stroke)
    assert isinstance(got, SourceEdit), got
    assert 'sk.on_curve(' in got.text
    assert ', L1)' in got.text


def test_snap_off_endpoint_click_writes_no_relation():
    placed = _xy()
    entities = overlay_entities(LINE, placed)
    assert not isinstance(entities, Refusal)
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    s.entities = entities
    s.px_per_m = PX
    s.sketch_snap = False
    assert _click(s, (0.04, 0.0), (40.0, 0.0)) is None
    assert _click(s, (0.04, 0.02), (40.0, 20.0)) is None
    stroke = _click(s, (0.0, 0.02), (0.0, 20.0))
    assert stroke is not None
    assert stroke.snap_names == ('', '', '')
    got = apply_perimeter_circle(LINE, placed, stroke, link=True)
    assert isinstance(got, SourceEdit), got
    assert 'on_curve(B,' not in got.text
    assert 'on_curve(L1.end' not in got.text
    skipped = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    skipped.entities = entities
    skipped.px_per_m = PX
    skipped.snap_skip = True
    assert _click(skipped, (0.04, 0.0), (40.0, 0.0)) is None
    assert _click(skipped, (0.04, 0.02), (40.0, 20.0)) is None
    skip_stroke = _click(skipped, (0.0, 0.02), (0.0, 20.0))
    assert skip_stroke is not None
    assert skip_stroke.snap_names == ('', '', '')
    on = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    on.entities = entities
    on.px_per_m = PX
    assert _click(on, (0.04, 0.0), (40.0, 0.0)) is None
    assert _click(on, (0.04, 0.02), (40.0, 20.0)) is None
    on_stroke = _click(on, (0.0, 0.02), (0.0, 20.0))
    assert on_stroke is not None
    on_got = apply_perimeter_circle(LINE, placed, on_stroke, link=True)
    assert isinstance(on_got, SourceEdit), on_got
    assert 'on_curve(B,' in on_got.text


def test_midpoint_pick_writes_midpoint():
    placed = _xy()
    entities = overlay_entities(LINE, placed)
    assert not isinstance(entities, Refusal)
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    s.entities = entities
    s.px_per_m = PX
    assert _click(s, (0.02, 0.0), (20.0, 0.0)) is None
    assert _click(s, (0.04, 0.02), (40.0, 20.0)) is None
    stroke = _click(s, (0.0, 0.02), (0.0, 20.0))
    assert stroke is not None
    got = apply_perimeter_circle(LINE, placed, stroke)
    assert isinstance(got, SourceEdit), got
    assert 'sk.midpoint(' in got.text and ', L1)' in got.text
    assert not any(
        'on_curve(' in line and ', L1)' in line
        for line in got.text.splitlines())


def test_arc_midpoint_pick_writes_on_curve():
    placed = _xy()
    entities = overlay_entities(ARC, placed)
    assert not isinstance(entities, Refusal)
    arc = next(
        item for item in entities
        if isinstance(item, OverlayCircle) and item.kind == 'arc')
    mid = entity_cue_uv(arc)
    assert mid is not None
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    s.entities = entities
    s.px_per_m = PX
    s._shape_pts = [mid]
    s._snap_record(SnapTarget(
        kind=KIND_MIDPOINT, uv=mid, entity=arc,
        line_name='', entity_name='A1'))
    assert s._shape_snaps == [(KIND_ON_CURVE, 'A1')]
    assert _click(s, (0.05, 0.0), (50.0, 0.0)) is None
    stroke = _click(s, (0.0, 0.05), (0.0, 50.0))
    assert stroke is not None
    assert stroke.snap_kinds[0] == KIND_ON_CURVE
    got = apply_perimeter_circle(ARC, placed, stroke)
    assert isinstance(got, SourceEdit), got
    assert 'sk.midpoint(' not in got.text
    assert any(
        'on_curve(' in line and ', A1)' in line
        for line in got.text.splitlines())


def test_overdefine_check_drops_relations_and_shows_status():
    placed = _xy()
    entities = overlay_entities(LINE, placed)
    assert not isinstance(entities, Refusal)
    s = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    s.entities = entities
    s.px_per_m = PX
    assert _click(s, (0.04, 0.0), (40.0, 0.0)) is None
    assert _click(s, (0.04, 0.02), (40.0, 20.0)) is None
    stroke = _click(s, (0.0, 0.02), (0.0, 20.0))
    assert stroke is not None
    assert any(stroke.snap_names)
    linked = apply_perimeter_circle(LINE, placed, stroke)
    assert isinstance(linked, SourceEdit), linked
    assert 'on_curve(B,' in linked.text
    got = apply_perimeter_circle(
        LINE, placed, stroke,
        checker=lambda *_a, **_k: LinkCheck(
            linked=False, overdefined=True))
    assert isinstance(got, SourceEdit), got
    assert 'on_curve(B,' not in got.text
    assert got.summary == SNAP_OVERDEFINE_STATUS


def test_flyout_remembers_perimeter_circle():
    store = _Store()
    assert remembered('circle', store) == 'circle'
    remember('perimeter_circle', store)
    assert remembered('circle', store) == 'perimeter_circle'
    assert resolve_family('circle', store) == 'perimeter_circle'
    store.setValue('sketchCircleTool', 'nope')
    assert remembered('circle', store) == 'circle'


def test_c_letter_arms_centre_circle_only():
    store = _Store()
    remember('perimeter_circle', store)
    assert resolve_family('circle', store) == 'perimeter_circle'
    assert resolve_family('circle', store, letter=True) == TOOL_CIRCLE
    remember('circle', store)
    assert resolve_family('circle', store, letter=True) == TOOL_CIRCLE


def test_undo_removes_circle_and_points():
    s, stroke = _three_clicks()
    got = apply_stroke(MM, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    span = text_change_span(MM, got.text)
    applied = MM[:span[0]] + span[3] + MM[span[1]:]
    assert applied == got.text
    undone = applied[:span[0]] + span[2] + applied[span[0] + len(span[3]):]
    assert undone == MM
    assert 'sk.circle(' in got.text
    assert 'sk.construction' not in got.text
    pending = SketchDrawSession(tool=TOOL_PERIMETER_CIRCLE)
    _click(pending, P1, (0.0, 0.0))
    _click(pending, P2, (20.0, 0.0))
    assert pending.pending is True
    assert pending.cancel() is True
    assert pending.pending is False
    assert pending.draft is None


def test_emitted_source_uses_only_existing_sketch_calls():
    _s, stroke = _three_clicks()
    got = apply_stroke(MM, _xy(), stroke)
    assert isinstance(got, SourceEdit), got
    allowed = {
        'point', 'circle', 'on_curve', 'coincident', 'constrain', 'midpoint',
    }
    assert set(_sk_calls(got.text)) <= allowed
    assert 'point' in _sk_calls(got.text)
    assert 'circle' in _sk_calls(got.text)
    assert 'on_curve' in _sk_calls(got.text)
    assert tuple(sketch_mod.__all__) == SKETCH_ALL
    assert 'perimeter_circle' not in sketch_mod.__all__
