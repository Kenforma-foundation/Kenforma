"""Move / Copy / Rotate / Scale / Stretch emit: one call, Esc, copy, refusal."""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, OverlayPoint, overlay_entities
from kenforma.ui.sketch_draw import (
    TOOL_COPY, TOOL_MOVE, TOOL_ROTATE, TOOL_SCALE, TOOL_STRETCH,
    SketchDrawSession, SketchStroke,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_flyouts import FAMILIES, tool_status_hint
from kenforma.ui.sketch_transform_tool import (
    HINTS_COPY, HINTS_MOVE, HINTS_ROTATE, HINTS_SCALE, HINTS_STRETCH,
    HINT_EMPTY, HINT_NO_BOX, HINT_NO_CENTER, HINT_NO_DELTA, HINT_NO_REFERENCE,
    HINT_NOT_PLANAR, HINT_PREVIEW, MSG_BAD_FACTOR, MSG_EMPTY, MSG_NO_BOX,
    MSG_NO_CENTER, MSG_NO_DELTA, MSG_NO_PART, MSG_NO_REFERENCE, MSG_NO_SKETCH,
    MSG_NOT_PLANAR, TIP_SKETCH_COPY, TIP_SKETCH_MOVE, TIP_SKETCH_MOVE_EMPTY,
    TIP_SKETCH_ROTATE, TIP_SKETCH_SCALE, TIP_SKETCH_STRETCH,
    commit_move, commit_rotate, commit_scale, commit_stretch,
    commit_transform, plan_from_clicks, preview_polylines, transform_targets,
)
import math

from kenforma.units import execute_kenforma_source

LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

DIMMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.length(L1) == 40.0 * mm)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _entities(source, cls=None, name=None):
    found = overlay_entities(source, _xy())
    assert not isinstance(found, Refusal), found
    if cls is None:
        return found
    items = [item for item in found if isinstance(item, cls)]
    if name is not None:
        items = [item for item in items if item.name == name]
    return items


def _line(source=LINE):
    return _entities(source, OverlayLine, 'L1')[0]


def _point(source, name):
    return _entities(source, OverlayPoint, name)[0]


def test_emit_move_writes_one_call():
    got = commit_move(LINE, _xy(), (_line(),), 0.010, 0.0)
    assert not isinstance(got, Refusal), got
    assert 'from kenforma.sketch.transform import move_entities' in got.text
    assert 'move_entities(sk, [L1], 10.0 * mm, 0.0 * mm)' in got.text
    assert 'copy=True' not in got.text
    ns = execute_kenforma_source(got.text)
    sketch = ns['profile']()
    line = sketch._lines['L1']
    assert abs(line.start.x - 0.010) < 1e-9
    assert abs(line.end.x - 0.050) < 1e-9


def test_emit_copy_adds_entities():
    before = execute_kenforma_source(LINE)['profile']()
    got = commit_move(LINE, _xy(), (_line(),), 0.010, 0.0, copy=True)
    assert not isinstance(got, Refusal), got
    assert 'move_entities(sk, [L1], 10.0 * mm, 0.0 * mm, copy=True)' in got.text
    sketch = execute_kenforma_source(got.text)['profile']()
    assert len(sketch._lines) == len(before._lines) + 1
    assert len(sketch._points) > len(before._points)


def test_emit_rotate_writes_one_call():
    got = commit_rotate(LINE, _xy(), (_line(),), _point(LINE, 'A'), math.pi / 2)
    assert not isinstance(got, Refusal), got
    assert 'from kenforma.sketch.transform import rotate_entities' in got.text
    assert 'rotate_entities(sk, [L1], A, 90.0 * degree)' in got.text
    sketch = execute_kenforma_source(got.text)['profile']()
    line = sketch._lines['L1']
    assert abs(line.end.x) < 1e-9
    assert abs(line.end.y - 0.040) < 1e-9


def test_emit_scale_writes_one_call():
    got = commit_scale(LINE, _xy(), (_line(),), _point(LINE, 'A'), 2.0)
    assert not isinstance(got, Refusal), got
    assert 'from kenforma.sketch.transform import scale_entities' in got.text
    assert 'scale_entities(sk, [L1], A, 2.0)' in got.text
    sketch = execute_kenforma_source(got.text)['profile']()
    line = sketch._lines['L1']
    assert abs(line.end.x - 0.080) < 1e-9


def test_emit_stretch_writes_one_call():
    box = ((0.0, -0.001), (0.050, 0.001))
    got = commit_stretch(LINE, _xy(), (_line(),), box, 0.010, 0.0)
    assert not isinstance(got, Refusal), got
    assert 'from kenforma.sketch.transform import stretch_entities' in got.text
    assert 'stretch_entities(sk, [L1],' in got.text
    assert '10.0 * mm, 0.0 * mm)' in got.text
    sketch = execute_kenforma_source(got.text)['profile']()
    line = sketch._lines['L1']
    assert abs(line.start.x - 0.010) < 1e-9
    assert abs(line.end.x - 0.050) < 1e-9


def test_esc_leaves_the_source_byte_identical():
    source = LINE
    session = SketchDrawSession(tool=TOOL_MOVE)
    session.selection = (_line(),)
    session.press((0.0, 0.0), (0.0, 0.0))
    session.move((0.010, 0.0), (10.0, 0.0))
    assert session.pending is True
    assert session.cancel() is True
    assert session.draft is None
    assert session.pending is False
    assert session.apply_number(0.010) is None
    assert source == LINE


def test_scale_refusal_string_passes_through():
    line = _line(DIMMED)
    got = commit_scale(DIMMED, _xy(), (line,), _point(DIMMED, 'A'), 2.0)
    assert isinstance(got, Refusal)
    assert got.message == (
        'scale_entities cannot scale a dimensioned entity: L1. '
        'Make the dimension driven, or pass copy=True.')


def test_empty_selection_is_refused():
    got = commit_move(LINE, _xy(), (), 0.010, 0.0)
    assert isinstance(got, Refusal)
    assert got.message == MSG_EMPTY
    assert transform_targets(()) == ()


def test_preview_move_translates_and_zero_is_refused():
    chains = preview_polylines((_line(),), TOOL_MOVE, (0.0, 0.0), (0.010, 0.0))
    assert not isinstance(chains, Refusal), chains
    xs = [pt[0] for chain in chains for pt in chain]
    assert min(xs) > 0.009
    zero = preview_polylines((_line(),), TOOL_MOVE, (0.0, 0.0), (0.0, 0.0))
    assert isinstance(zero, Refusal)


def test_session_second_click_emits_one_stroke():
    session = SketchDrawSession(tool=TOOL_COPY)
    session.selection = (_line(),)
    assert session.press((0.0, 0.0), (0.0, 0.0)) is not None
    assert session.release((0.0, 0.0), (0.0, 0.0)) is None
    session.move((0.010, 0.0), (10.0, 0.0))
    stroke = session.release((0.010, 0.0), (10.0, 0.0))
    assert stroke is not None
    assert stroke.kind == TOOL_COPY
    plan = plan_from_clicks(stroke.kind, stroke.start, stroke.end)
    got = commit_transform(LINE, _xy(), (_line(),), plan)
    assert not isinstance(got, Refusal), got
    assert 'copy=True' in got.text


def test_typed_rotate_and_scale_use_the_value():
    session = SketchDrawSession(tool=TOOL_ROTATE)
    session.selection = (_line(),)
    session.press((0.0, 0.0), (0.0, 0.0))
    session.move((0.010, 0.0), (10.0, 0.0))
    stroke = session.apply_number(1.5707963267948966)
    assert stroke is not None and 'typed' in stroke.snap_kinds
    plan = plan_from_clicks(
        TOOL_ROTATE, stroke.start, stroke.end, typed=stroke.start_angle)
    got = commit_transform(LINE, _xy(), (_line(),), plan)
    assert not isinstance(got, Refusal), got
    assert '90.0 * degree' in got.text
    session = SketchDrawSession(tool=TOOL_SCALE)
    session.selection = (_line(),)
    session.press((0.0, 0.0), (0.0, 0.0))
    stroke = session.apply_number(2.0)
    plan = plan_from_clicks(
        TOOL_SCALE, stroke.start, stroke.end, typed=stroke.radius)
    got = commit_transform(LINE, _xy(), (_line(),), plan)
    assert not isinstance(got, Refusal), got
    assert 'scale_entities(sk, [L1], A, 2.0)' in got.text or (
        'scale_entities(sk, [L1], sk.origin, 2.0)' in got.text)


def test_clicked_scale_uses_the_reference_ratio_not_millimetres():
    """factor = |target − base| / |ref − base|. A 40 mm click is not 40×."""
    raw = plan_from_clicks(TOOL_SCALE, (0.0, 0.0), (0.040, 0.0))
    assert isinstance(raw, Refusal)
    assert raw.message == MSG_NO_REFERENCE
    plan = plan_from_clicks(
        TOOL_SCALE, (0.0, 0.0), (0.040, 0.0), reference=(0.020, 0.0))
    assert not isinstance(plan, Refusal), plan
    assert abs(plan['factor'] - 2.0) < 1e-12
    session = SketchDrawSession(tool=TOOL_SCALE)
    session.selection = (_line(),)
    assert not isinstance(_click(session, (0.0, 0.0), (0.0, 0.0)), SketchStroke)
    assert not isinstance(_click(session, (0.020, 0.0), (20.0, 0.0)), SketchStroke)
    stroke = _click(session, (0.040, 0.0), (40.0, 0.0))
    assert isinstance(stroke, SketchStroke)
    assert stroke.mid == (0.020, 0.0)
    planned = plan_from_clicks(
        stroke.kind, stroke.start, stroke.end, reference=stroke.mid)
    assert not isinstance(planned, Refusal), planned
    assert abs(planned['factor'] - 2.0) < 1e-12
    got = commit_transform(LINE, _xy(), (_line(),), planned)
    assert not isinstance(got, Refusal), got
    assert 'scale_entities(sk, [L1], A, 2.0)' in got.text or (
        'scale_entities(sk, [L1], sk.origin, 2.0)' in got.text)
    assert got.summary in (
        'Scale L1 by 2.0.',)


def test_clicked_rotate_sweeps_from_the_reference_ray():
    """Centre then reference then target. Not atan2(target − centre) from +U."""
    from_plus_u = plan_from_clicks(TOOL_ROTATE, (0.0, 0.0), (0.010, 0.0))
    assert isinstance(from_plus_u, Refusal)
    # Reference already +V; target +U. Absolute from +U would be 0.
    plan = plan_from_clicks(
        TOOL_ROTATE, (0.0, 0.0), (0.010, 0.0), reference=(0.0, 0.010))
    assert not isinstance(plan, Refusal), plan
    assert abs(plan['angle'] + math.pi / 2) < 1e-12
    session = SketchDrawSession(tool=TOOL_ROTATE)
    session.selection = (_line(),)
    assert not isinstance(_click(session, (0.0, 0.0), (0.0, 0.0)), SketchStroke)
    assert not isinstance(_click(session, (0.0, 0.010), (0.0, 10.0)), SketchStroke)
    stroke = _click(session, (0.010, 0.0), (10.0, 0.0))
    assert isinstance(stroke, SketchStroke)
    assert stroke.mid == (0.0, 0.010)
    planned = plan_from_clicks(
        stroke.kind, stroke.start, stroke.end, reference=stroke.mid)
    assert not isinstance(planned, Refusal), planned
    assert abs(planned['angle'] + math.pi / 2) < 1e-12
    got = commit_transform(LINE, _xy(), (_line(),), planned)
    assert not isinstance(got, Refusal), got
    assert 'rotate_entities(sk, [L1], A, -90.0 * degree)' in got.text or (
        'rotate_entities(sk, [L1], sk.origin, -90.0 * degree)' in got.text)
    assert got.summary == 'Rotate L1.'


def test_stretch_box_is_separate_from_the_move_vector():
    box = ((0.0, -0.001), (0.020, 0.001))
    session = SketchDrawSession(tool=TOOL_STRETCH)
    session.selection = (_line(),)
    assert not isinstance(_click(session, box[0], (0.0, -1.0)), SketchStroke)
    assert not isinstance(_click(session, box[1], (20.0, 1.0)), SketchStroke)
    assert session.click_stage == 2
    assert not isinstance(_click(session, (0.0, 0.0), (0.0, 0.0)), SketchStroke)
    stroke = _click(session, (0.010, 0.0), (10.0, 0.0))
    assert isinstance(stroke, SketchStroke)
    assert stroke.points == box
    assert stroke.start == (0.0, 0.0)
    assert stroke.end == (0.010, 0.0)
    missing = plan_from_clicks(TOOL_STRETCH, stroke.start, stroke.end)
    assert isinstance(missing, Refusal)
    assert missing.message == MSG_NO_BOX
    plan = plan_from_clicks(
        TOOL_STRETCH, stroke.start, stroke.end, box=stroke.points)
    assert not isinstance(plan, Refusal), plan
    assert plan['box'] == box
    assert abs(plan['dx'] - 0.010) < 1e-12
    assert abs(plan['dy']) < 1e-12
    got = commit_transform(LINE, _xy(), (_line(),), plan)
    assert not isinstance(got, Refusal), got
    assert (
        'stretch_entities(sk, [L1], '
        '((0.0 * mm, -1.0 * mm), (20.0 * mm, 1.0 * mm)), '
        '10.0 * mm, 0.0 * mm)' in got.text)
    assert got.summary == 'Stretch L1.'


def test_stretch_drag_sets_the_box_then_the_move():
    session = SketchDrawSession(tool=TOOL_STRETCH)
    session.selection = (_line(),)
    session.press((0.0, -0.001), (0.0, -1.0))
    session.move((0.020, 0.001), (20.0, 1.0))
    assert not isinstance(
        session.release((0.020, 0.001), (20.0, 1.0)), SketchStroke)
    assert session.click_stage == 2
    assert not isinstance(_click(session, (0.0, 0.0), (0.0, 0.0)), SketchStroke)
    stroke = _click(session, (0.010, 0.0), (10.0, 0.0))
    assert isinstance(stroke, SketchStroke)
    assert stroke.points == ((0.0, -0.001), (0.020, 0.001))
    assert stroke.start == (0.0, 0.0)
    assert stroke.end == (0.010, 0.0)


def test_commit_scale_honors_copy():
    before = execute_kenforma_source(DIMMED)['profile']()
    got = commit_scale(
        DIMMED, _xy(), (_line(DIMMED),), _point(DIMMED, 'A'), 2.0, copy=True)
    assert not isinstance(got, Refusal), got
    assert 'scale_entities(sk, [L1], A, 2.0, copy=True)' in got.text
    assert got.summary == 'Copy L1 scaled by 2.0.'
    sketch = execute_kenforma_source(got.text)['profile']()
    assert len(sketch._lines) == len(before._lines) + 1


def _click(session, uv, px):
    session.press(uv, px)
    return session.release(uv, px)


class TestDecision5Strings:
    """Decision 5: the words the user reads, not a renamed constant."""

    def test_tips_and_flyout_tooltips(self):
        assert TIP_SKETCH_MOVE == (
            'Move the selected entities. Pick a base point, then a '
            'destination or a typed value.')
        assert TIP_SKETCH_COPY == (
            'Copy the selected entities. Pick a base point, then a '
            'destination or a typed value.')
        assert TIP_SKETCH_ROTATE == (
            'Rotate the selected entities. Pick a centre, then a '
            'reference, then a target, or type an angle.')
        assert TIP_SKETCH_SCALE == (
            'Scale the selected entities. Pick a base point, then a '
            'reference, then a target, or type a factor.')
        assert TIP_SKETCH_STRETCH == (
            'Stretch the selected entities. Drag or click a selection '
            'box, then a base point, then a destination.')
        assert TIP_SKETCH_MOVE_EMPTY == 'Select sketch entities first.'
        tips = [row[3] for row in FAMILIES['move']]
        assert tips == [
            TIP_SKETCH_MOVE, TIP_SKETCH_COPY, TIP_SKETCH_ROTATE,
            TIP_SKETCH_SCALE, TIP_SKETCH_STRETCH]

    def test_status_hints(self):
        assert HINTS_MOVE == (
            'Move Entities: click the base point.',
            'Move Entities: click the destination. Type a distance.')
        assert HINTS_COPY == (
            'Copy Entities: click the base point.',
            'Copy Entities: click the destination. Type a distance.')
        assert HINTS_ROTATE == (
            'Rotate Entities: click the centre.',
            'Rotate Entities: click the reference point. Type an angle.',
            'Rotate Entities: click the target. Type an angle.')
        assert HINTS_SCALE == (
            'Scale Entities: click the base point.',
            'Scale Entities: click the reference point. Type a factor.',
            'Scale Entities: click the target. Type a factor.')
        assert HINTS_STRETCH == (
            'Stretch Entities: click the first corner of the box.',
            'Stretch Entities: click the opposite corner of the box.',
            'Stretch Entities: click the base point.',
            'Stretch Entities: click the destination. Type a distance.')
        assert tool_status_hint('move', 0) == HINTS_MOVE[0]
        assert tool_status_hint('move', 1) == HINTS_MOVE[1]
        assert tool_status_hint('copy', 0) == HINTS_COPY[0]
        assert tool_status_hint('copy', 1) == HINTS_COPY[1]
        assert tool_status_hint('rotate', 0) == HINTS_ROTATE[0]
        assert tool_status_hint('rotate', 1) == HINTS_ROTATE[1]
        assert tool_status_hint('rotate', 2) == HINTS_ROTATE[2]
        assert tool_status_hint('scale', 0) == HINTS_SCALE[0]
        assert tool_status_hint('scale', 1) == HINTS_SCALE[1]
        assert tool_status_hint('scale', 2) == HINTS_SCALE[2]
        assert tool_status_hint('stretch', 0) == HINTS_STRETCH[0]
        assert tool_status_hint('stretch', 1) == HINTS_STRETCH[1]
        assert tool_status_hint('stretch', 2) == HINTS_STRETCH[2]
        assert tool_status_hint('stretch', 3) == HINTS_STRETCH[3]

    def test_refusals_and_summaries(self):
        assert MSG_EMPTY == 'Select sketch entities first.'
        assert HINT_EMPTY == 'Click the entities, then Move Entities.'
        assert MSG_NO_DELTA == 'Pick a destination different from the base point.'
        assert HINT_NO_DELTA == 'Click the destination, or type a value.'
        assert MSG_NO_CENTER == 'Click a sketch point for the centre.'
        assert HINT_NO_CENTER == 'Snap to a point, or click the origin.'
        assert MSG_NO_REFERENCE == (
            'Click a reference point different from the base point.')
        assert HINT_NO_REFERENCE == (
            'The factor is |target − base| / |reference − base|, not a length.')
        assert MSG_NO_BOX == 'Drag or click a selection box first.'
        assert HINT_NO_BOX == (
            'The box is the stretch window. Then pick a base point and a '
            'destination.')
        assert MSG_BAD_FACTOR == 'scale_entities needs a factor > 0, got {0}.'
        assert HINT_PREVIEW == 'Change the destination or the typed value.'
        assert MSG_NOT_PLANAR == (
            '{0} is not a planar face or reference plane a sketch can sit on.')
        assert HINT_NOT_PLANAR == (
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then transform.')
        assert MSG_NO_PART == 'This file has no Part to transform in.'
        assert MSG_NO_SKETCH == 'This plane has no sketch to transform in.'
        move = commit_move(LINE, _xy(), (_line(),), 0.010, 0.0)
        assert not isinstance(move, Refusal), move
        assert move.summary == 'Move L1 by 10.0 * mm, 0.0 * mm.'
        copy = commit_move(LINE, _xy(), (_line(),), 0.010, 0.0, copy=True)
        assert not isinstance(copy, Refusal), copy
        assert copy.summary == 'Copy L1 by 10.0 * mm, 0.0 * mm.'
        scale = commit_scale(LINE, _xy(), (_line(),), _point(LINE, 'A'), 2.0)
        assert not isinstance(scale, Refusal), scale
        assert scale.summary == 'Scale L1 by 2.0.'
