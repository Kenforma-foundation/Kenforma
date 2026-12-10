"""Jog Line: geometry, emit, solve, undo, flyout. Window tests use stub GL."""

from __future__ import annotations

import ast
import json

from kenforma.part import PART_READER_REPLACE, dump_min_reader
from kenforma.sketch import SKETCH_REPLACE_FORMAT, Sketch, SketchLine
from kenforma.solver.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import command_by_id, filter_commands
from kenforma.ui.sketch_constraint import OverlayLine, overlay_lines
from kenforma.ui.sketch_draw import (
    SKETCH_TOOLS, TOOL_JOG_LINE, TYPED_LENGTH_TOOLS, SketchDrawSession,
    SketchStroke,
)
from kenforma.ui.sketch_flyouts import (
    ENABLED_TOOLS, FAMILIES, HINTS, LINE_LETTER_TOOLS, tool_status_hint,
    visible_family_rows,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_jog import (
    HINT_GONE, HINT_NOT_LINE, HINT_NOT_READY, HINT_NO_PART, HINT_NO_ROOM,
    HINT_NO_SKETCH, HINT_REPLACE, HINT_RUN, HINT_SLOT, HINT_SOLVE,
    HINT_CONSTRUCTION, HINT_START, HINT_WHOLE, HINT_WIDTH, JogSession,
    KIND_JOG_LINE, MSG_CONSTRUCTION, MSG_EQUAL, MSG_GONE, MSG_LENGTH,
    MSG_MIDPOINT, MSG_NOT_LINE,
    MSG_NOT_READY, MSG_NO_PART, MSG_NO_ROOM, MSG_NO_SKETCH, MSG_ON_CURVE,
    MSG_POINT_LINE, MSG_RATIO, MSG_REPLACE, MSG_RUN, MSG_SLOT, MSG_SOLVE,
    MSG_START, MSG_SYMMETRY, MSG_TANGENT, MSG_UNKNOWN, MSG_WIDTH, SUMMARY,
    apply_jog, apply_jog_stroke, jog_points, jog_segments, jog_slot_refusal,
    prompt_for_jog, resolve_jog,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_plane_command import text_change_span
from kenforma.units import UnitSystem, execute_kenforma_source


MM = 0.001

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

RELATED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.horizontal(L1))
    return sk

part.extrude(sketch, depth=1.0 * mm, name='Pad')
'''


def _xy():
    return place_on_standard('xy')


def _lines(source):
    got = overlay_lines(source, _xy())
    assert isinstance(got, list), got
    return [item for item in got if isinstance(item, OverlayLine)]


def _line(source, name='L1'):
    for item in _lines(source):
        if item.name == name or item.write_name == name:
            return item
    raise AssertionError(f'no line named {name!r}')


def _bbox_mm(source):
    xs, ys = [], []
    for item in _lines(source):
        assert item.start_uv is not None and item.end_uv is not None
        xs.extend((item.start_uv[0] / MM, item.end_uv[0] / MM))
        ys.extend((item.start_uv[1] / MM, item.end_uv[1] / MM))
    return (min(xs), max(xs), min(ys), max(ys))


def _sketch(source, name='sketch'):
    ns = execute_kenforma_source(source)
    part = ns.get('part')
    for node in getattr(part, '_features', ()) or ():
        held = (getattr(node, 'params', None) or {}).get('sketch')
        if held is not None and getattr(held, 'name', None) == name:
            return held
    fn = ns[name]
    return fn()


def _dof(source):
    return _sketch(source).degrees_of_freedom()


def _apply(source=LINE, s=0.5, w=10 * MM, d=5 * MM):
    return apply_jog(source, _xy(), _line(source), s, w, d)


def _with_body(extra):
    return LINE.replace('    return sk\n', extra + '    return sk\n')


def _state(source):
    """A dump of the live sketch, or of the file AST if the file cannot run."""
    try:
        return ('sketch', _sketch(source).to_dict())
    except Exception:
        return ('ast', ast.dump(ast.parse(source), include_attributes=True))


def test_jog_points_six_corners_and_five_segments():
    pts = jog_points((0.0, 0.0), (0.040, 0.0), 0.5, 0.010, 0.005)
    assert not isinstance(pts, Refusal), pts
    assert len(pts) == 6
    segs = jog_segments(pts)
    assert len(segs) == 5
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    assert min(xs) == 0.0 and max(xs) == 0.040
    assert min(ys) == 0.0 and max(ys) == 0.005
    assert pts[1] == (0.020, 0.0)
    assert pts[2] == (0.020, 0.005)
    assert pts[3] == (0.030, 0.005)
    assert pts[4] == (0.030, 0.0)


def test_width_at_least_line_length_is_refused():
    got = jog_points((0.0, 0.0), (0.040, 0.0), 0.5, 0.040, 0.005)
    assert isinstance(got, Refusal)
    assert got.error_code == 'width_too_big'
    assert got.message == MSG_WIDTH
    assert MSG_WIDTH == (
        'Jog Line: width must be less than the line length.')
    assert got.fix == HINT_WIDTH
    refused = _apply(w=40 * MM)
    assert isinstance(refused, Refusal)
    assert refused.error_code == 'width_too_big'
    assert refused.message == MSG_WIDTH


def test_midpoint_jog_emits_five_lines_with_bbox():
    got = _apply()
    assert not isinstance(got, Refusal), got
    lines = _lines(got.text)
    assert len(lines) == 5
    xmin, xmax, ymin, ymax = _bbox_mm(got.text)
    assert xmin == 0.0
    assert xmax == 40.0
    assert ymin == 0.0
    assert ymax == 5.0
    assert got.text.count('sk.line(') == 5
    assert 'sk.coincident' in got.text
    assert 'sk.parallel' in got.text
    assert 'sk.perpendicular' in got.text
    assert 'sk.distance' in got.text
    assert 'sk.distance(C, F)' in got.text
    assert 'sk.line(A, C)' in got.text
    assert 'sk.line(C, D)' in got.text
    assert got.summary == SUMMARY


def test_solve_converges_and_dof_does_not_grow():
    before = _dof(LINE)
    got = _apply()
    assert not isinstance(got, Refusal), got
    sk = _sketch(got.text)
    result = ConstraintSolver().solve(sk)
    assert result.converged
    assert result.errors == []
    after = sk.degrees_of_freedom()
    assert after <= before


def test_editing_width_and_resolving_moves_the_jog():
    got = _apply()
    assert not isinstance(got, Refusal), got
    assert 'sk.distance(C, F) == 10.0 * mm' in got.text
    edited = got.text.replace(
        'sk.distance(C, F) == 10.0 * mm',
        'sk.distance(C, F) == 12.0 * mm',
        1,
    )
    assert edited != got.text
    sk = _sketch(edited)
    result = ConstraintSolver().solve(sk)
    assert result.converged
    pos = result.positions
    c, f = pos['C'], pos['F']
    jog_span = ((f[0] - c[0]) ** 2 + (f[1] - c[1]) ** 2) ** 0.5 / MM
    assert abs(jog_span - 12.0) < 1e-6


def test_one_undo_restores_the_original_line_byte_identical():
    got = _apply()
    assert not isinstance(got, Refusal), got
    assert got.base == LINE
    span = text_change_span(LINE, got.text)
    assert span is not None
    applied = LINE[:span[0]] + span[3] + LINE[span[1]:]
    assert applied == got.text
    undone = applied[:span[0]] + span[2] + applied[span[0] + len(span[3]):]
    assert undone == LINE


def test_horizontal_is_retargeted_to_the_first_segment():
    got = _apply(RELATED)
    assert not isinstance(got, Refusal), got
    first = got.created[0]
    assert f'sk.replace_entity(L1, {first})' in got.text
    assert 'sk.horizontal(L1)' in got.text
    sk = _sketch(got.text)
    result = ConstraintSolver().solve(sk)
    assert result.converged
    alias = sk.to_dict()['replacements']
    assert alias[0]['old'] == 'L1'
    assert sk.get_entity('L1') is sk.get_entity(alias[0]['new'])
    lines = [item for item in sk.entities if isinstance(item, SketchLine)]
    assert len(lines) == 5
    assert len(sk.constraints) == 13


def test_whole_line_relations_refuse_and_leave_source():
    cases = (
        (
            '    sk.constrain(sk.length(L1) == 40.0 * mm)\n',
            'length',
            'Jog Line: cannot retarget a length on that line to the first segment.',
        ),
        (
            '    C0 = sk.point(0.0 * mm, 10.0 * mm, name=\'C0\')\n'
            '    D0 = sk.point(40.0 * mm, 10.0 * mm, name=\'D0\')\n'
            '    L0 = sk.line(C0, D0, name=\'L0\')\n'
            '    sk.constrain(sk.equal(L1, L0))\n',
            'equal',
            'Jog Line: cannot retarget an equal relation on that line '
            'to the first segment.',
        ),
        (
            '    C0 = sk.point(0.0 * mm, 10.0 * mm, name=\'C0\')\n'
            '    D0 = sk.point(20.0 * mm, 10.0 * mm, name=\'D0\')\n'
            '    L0 = sk.line(C0, D0, name=\'L0\')\n'
            '    sk.constrain(sk.length_ratio(L1, L0, 2))\n',
            'ratio',
            'Jog Line: cannot retarget a length ratio on that line '
            'to the first segment.',
        ),
        (
            '    M = sk.point(20.0 * mm, 0.0 * mm, name=\'M\')\n'
            '    sk.constrain(sk.midpoint(M, L1))\n',
            'midpoint',
            'Jog Line: cannot retarget a midpoint on that line to the first segment.',
        ),
        (
            '    P = sk.point(0.0 * mm, 5.0 * mm, name=\'P\')\n'
            '    Q = sk.point(40.0 * mm, 5.0 * mm, name=\'Q\')\n'
            '    sk.constrain(sk.symmetric(P, Q, about=L1))\n',
            'symmetry_axis',
            'Jog Line: cannot retarget a symmetry axis on that line '
            'to the first segment.',
        ),
        (
            '    P = sk.point(20.0 * mm, 0.0 * mm, name=\'P\')\n'
            '    sk.constrain(sk.on_curve(P, L1))\n',
            'on_curve',
            'Jog Line: cannot retarget an on-curve relation on that line '
            'to the first segment.',
        ),
        (
            '    O = sk.point(20.0 * mm, 10.0 * mm, name=\'O\')\n'
            '    C1 = sk.circle(O, 10.0 * mm, name=\'C1\')\n'
            '    sk.constrain(sk.tangent(L1, C1))\n',
            'tangent',
            'Jog Line: cannot retarget a tangent on that line to the first segment.',
        ),
        (
            '    P = sk.point(20.0 * mm, 10.0 * mm, name=\'P\')\n'
            '    sk.constrain(sk.distance(P, L1) == 10.0 * mm)\n',
            'point_line_distance',
            'Jog Line: cannot retarget a point-line distance on that line '
            'to the first segment.',
        ),
        (
            '    C0 = sk.point(0.0 * mm, 10.0 * mm, name=\'C0\')\n'
            '    D0 = sk.point(40.0 * mm, 10.0 * mm, name=\'D0\')\n'
            '    L0 = sk.line(C0, D0, name=\'L0\')\n'
            '    sk.constrain(sk.angle(L1, L0) == 0 * degree)\n',
            'unknown',
            'Jog Line: cannot retarget that relation on that line to the first segment.',
        ),
    )
    for extra, code, message in cases:
        source = _with_body(extra)
        if 'degree' in extra:
            source = source.replace(
                'from kenforma.units import mm',
                'from kenforma.units import mm, degree',
            )
        got = _apply(source)
        _assert_refusal_leaves_state(
            source, got, code=code, message=message, hint=HINT_WHOLE)


def test_unmatched_line_name_refuses_unknown():
    cases = (
        (
            '    C0 = sk.point(0.0 * mm, 10.0 * mm, name=\'C0\')\n'
            '    D0 = sk.point(40.0 * mm, 10.0 * mm, name=\'D0\')\n'
            '    L0 = sk.line(C0, D0, name=\'L0\')\n'
            '    sk.constrain(sk.length(L0) == sk.length(L1))\n',
            'length',
            'Jog Line: cannot retarget a length on that line to the first segment.',
        ),
        (
            '    sk.constrain(40.0 * mm == sk.length(L1))\n',
            'length',
            'Jog Line: cannot retarget a length on that line to the first segment.',
        ),
        (
            '    ln = L1\n'
            '    sk.constrain(sk.horizontal(ln))\n',
            'unknown',
            'Jog Line: cannot retarget that relation on that line to the first segment.',
        ),
        (
            '    keep([L1])\n',
            'unknown',
            'Jog Line: cannot retarget that relation on that line to the first segment.',
        ),
    )
    for extra, code, message in cases:
        source = _with_body(extra)
        if 'keep([L1])' in extra:
            source = source.replace(
                'part = Part(name=\'plate\')\n',
                'part = Part(name=\'plate\')\n\n'
                'def keep(xs):\n'
                '    return xs\n',
            )
        got = _apply(source)
        _assert_refusal_leaves_state(
            source, got, code=code, message=message)


def test_construction_l1_relation_refuses():
    """A construction wrap, assigned or sitting-call, refuses the jog."""
    message = 'Jog Line: cannot jog a construction line.'
    assert MSG_CONSTRUCTION == message
    cases = (
        '    CL = sk.construction(L1)\n',
        '    sk.construction(L1)\n',
    )
    for extra in cases:
        source = _with_body(extra)
        got = _apply(source)
        _assert_refusal_leaves_state(
            source,
            got,
            code='construction',
            message=message,
            hint=HINT_CONSTRUCTION,
        )


def test_save_load_solve_keeps_alias_and_min_reader():
    got = _apply(RELATED)
    assert not isinstance(got, Refusal), got
    ns = execute_kenforma_source(got.text)
    sk = _sketch(got.text)
    dumped = sk.to_dict()
    assert dumped['replace_format'] == SKETCH_REPLACE_FORMAT
    assert dumped['replacements'][0]['old'] == 'L1'
    assert dumped['n_constraints'] == 13
    lines = [item for item in sk.entities if isinstance(item, SketchLine)]
    assert len(lines) == 5
    loaded = Sketch.from_dict(
        json.loads(json.dumps(dumped)), units=UnitSystem('mm', 'degree'))
    assert loaded.get_entity('L1') is loaded.get_entity(
        dumped['replacements'][0]['new'])
    assert loaded.to_dict()['replacements'] == dumped['replacements']
    assert loaded.to_dict()['replace_format'] == SKETCH_REPLACE_FORMAT
    result = ConstraintSolver().solve(loaded)
    assert result.converged
    part = ns['part']
    assert dump_min_reader(part) == PART_READER_REPLACE
    assert part.to_dict()['min_reader'] == PART_READER_REPLACE
    assert PART_READER_REPLACE == 3


def test_dry_run_execute_error_is_a_refusal(monkeypatch):
    import kenforma.ui.sketch_jog as jog

    def boom(source):
        raise NameError('elsewhere')

    monkeypatch.setattr(jog, 'execute_kenforma_source', boom)
    got = _apply()
    assert isinstance(got, Refusal)
    assert got.error_code == 'run_failed'
    assert got.message == MSG_RUN


def test_dry_run_non_converged_solve_is_a_refusal(monkeypatch):
    import kenforma.ui.sketch_jog as jog

    class _Failed:
        converged = False

    monkeypatch.setattr(
        jog.ConstraintSolver, 'solve', lambda self, sketch: _Failed())
    got = _apply()
    assert isinstance(got, Refusal)
    assert got.error_code == 'did_not_solve'
    assert got.message == MSG_SOLVE


def test_non_line_pick_is_refused():
    session = JogSession()
    got = session.pick_line(object())
    assert isinstance(got, Refusal)
    assert got.error_code == 'not_a_line'
    assert got.message == MSG_NOT_LINE
    assert MSG_NOT_LINE == 'Jog Line: pick a sketch line.'


def test_esc_cancel_resets_the_session_and_emits_nothing():
    line = _line(LINE)
    session = JogSession()
    assert session.pick_line(line) is line
    assert session.pick_start((20 * MM, 0.0)) == 0.5
    assert session.pending is True
    assert session.cancel() is True
    assert session.line is None
    assert session.s is None
    assert session.pending is False
    assert session.cancel() is False
    s = SketchDrawSession(tool=TOOL_JOG_LINE)
    s.entities = _lines(LINE)
    assert s.press((20 * MM, 0.0), (20.0, 0.0)) is not None
    assert s.release((20 * MM, 0.0), (20.0, 0.0)) is None
    assert s.press((20 * MM, 0.0), (20.0, 0.0)) is not None
    assert s.release((20 * MM, 0.0), (20.0, 0.0)) is None
    assert s.pending is True
    assert s.cancel() is True
    assert s.pending is False
    assert s._jog is None or s._jog.pending is False


def test_session_drag_and_typed_length_commit():
    line = _line(LINE)
    session = JogSession()
    assert session.pick_line(line) is line
    assert session.pick_start((20 * MM, 0.0)) == 0.5
    assert session.length_stage is True
    assert session.apply_number(10 * MM) is None
    planned = session.apply_number(5 * MM)
    assert not isinstance(planned, Refusal), planned
    assert abs(planned.w) == 10 * MM
    assert abs(planned.d) == 5 * MM
    stroke = planned.to_stroke()
    assert stroke.kind == KIND_JOG_LINE
    got = apply_jog_stroke(LINE, _xy(), stroke)
    assert not isinstance(got, Refusal), got
    assert len(_lines(got.text)) == 5


def test_draw_session_clicks_emit_a_jog_stroke():
    s = SketchDrawSession(tool=TOOL_JOG_LINE)
    s.entities = _lines(LINE)
    assert s.press((20 * MM, 0.0), (20.0, 0.0)) is not None
    assert s.release((20 * MM, 0.0), (20.0, 0.0)) is None
    assert s.click_stage == 1
    assert s.press((20 * MM, 0.0), (20.0, 0.0)) is not None
    assert s.release((20 * MM, 0.0), (20.0, 0.0)) is None
    assert s.length_stage is True
    s.press((30 * MM, 5 * MM), (30.0, 5.0))
    s.move((30 * MM, 5 * MM), (50.0, 25.0))
    stroke = s.release((30 * MM, 5 * MM), (50.0, 25.0))
    assert stroke is not None
    assert stroke.kind == KIND_JOG_LINE
    got = apply_jog_stroke(LINE, _xy(), stroke)
    assert not isinstance(got, Refusal), got
    xmin, xmax, ymin, ymax = _bbox_mm(got.text)
    assert (xmin, xmax, ymin, ymax) == (0.0, 40.0, 0.0, 5.0)


def test_tool_and_flyout_entry():
    assert TOOL_JOG_LINE == 'jog_line'
    assert TOOL_JOG_LINE in SKETCH_TOOLS
    assert TOOL_JOG_LINE in TYPED_LENGTH_TOOLS
    assert TOOL_JOG_LINE in ENABLED_TOOLS
    assert TOOL_JOG_LINE not in LINE_LETTER_TOOLS
    names = [row[0] for row in FAMILIES['line']]
    assert 'jog_line' in names
    assert any(row[0] == 'jog_line' for row in visible_family_rows('line'))
    assert HINTS['jog_line'][0] == prompt_for_jog(0)
    assert tool_status_hint('jog_line', 0) == 'Jog Line: click a sketch line.'
    assert tool_status_hint('jog_line', 2) == (
        'Jog Line: drag or type the width and depth.')
    cmd = command_by_id('sketch_jog_line')
    assert cmd is not None
    assert cmd.title == 'Jog Line'
    hits = filter_commands('jog line')
    assert hits and hits[0].id == 'sketch_jog_line'


def test_pinned_strings():
    assert MSG_NOT_LINE == 'Jog Line: pick a sketch line.'
    assert HINT_NOT_LINE == 'Click a sketch line, then the jog start on it.'
    assert MSG_START == 'Jog Line: click the jog start on the selected line.'
    assert HINT_START == 'Click a point on the line, then drag the jog.'
    assert MSG_WIDTH == 'Jog Line: width must be less than the line length.'
    assert HINT_WIDTH == 'Type or drag a width shorter than the line.'
    assert MSG_NO_ROOM == 'Jog Line: the jog does not fit on the line.'
    assert HINT_NO_ROOM == 'Click closer to the middle, or use a smaller width.'
    assert MSG_REPLACE == (
        'Jog Line: cannot retarget relations on that line to the first segment.')
    assert HINT_REPLACE == (
        'Remove those relations, or pick a line replace_entity can retarget.')
    assert MSG_NOT_READY == (
        'Jog Line: that line has no position this can jog yet.')
    assert HINT_NOT_READY == (
        'Run again (F5) so the overlay has live coordinates, then jog.')
    assert MSG_GONE == 'That line disappeared while the jog was written.'
    assert HINT_GONE == 'Run again (F5) and jog once more.'
    assert MSG_NO_PART == 'This file has no Part to edit a sketch on.'
    assert HINT_NO_PART == (
        'Sketches belong in the part file — the one with part = Part(...) — '
        'not in an assembly.')
    assert MSG_NO_SKETCH == 'This plane has no sketch with geometry on it yet.'
    assert HINT_NO_SKETCH == 'Draw on the overlay first, then jog it.'
    assert MSG_LENGTH == (
        'Jog Line: cannot retarget a length on that line to the first segment.')
    assert MSG_EQUAL == (
        'Jog Line: cannot retarget an equal relation on that line '
        'to the first segment.')
    assert MSG_RATIO == (
        'Jog Line: cannot retarget a length ratio on that line '
        'to the first segment.')
    assert MSG_MIDPOINT == (
        'Jog Line: cannot retarget a midpoint on that line to the first segment.')
    assert MSG_SYMMETRY == (
        'Jog Line: cannot retarget a symmetry axis on that line '
        'to the first segment.')
    assert MSG_ON_CURVE == (
        'Jog Line: cannot retarget an on-curve relation on that line '
        'to the first segment.')
    assert MSG_TANGENT == (
        'Jog Line: cannot retarget a tangent on that line to the first segment.')
    assert MSG_POINT_LINE == (
        'Jog Line: cannot retarget a point-line distance on that line '
        'to the first segment.')
    assert MSG_UNKNOWN == (
        'Jog Line: cannot retarget that relation on that line to the first segment.')
    assert HINT_WHOLE == (
        'Remove that relation, or pick a line that only has orientation '
        'constraints.')
    assert MSG_SOLVE == 'Jog Line: the jog did not solve.'
    assert HINT_SOLVE == (
        'Change the jog width or depth, or remove a conflicting relation.')
    assert MSG_RUN == 'Jog Line: that file could not be run after the jog.'
    assert HINT_RUN == 'Fix the error in the file, then jog again.'
    assert MSG_SLOT == 'Jog Line: that jog could not be written.'
    assert HINT_SLOT == 'Check the file, then jog again.'
    assert SUMMARY == 'Jogged a sketch line.'
    assert HINTS['jog_line'] == (
        'Jog Line: click a sketch line.',
        'Jog Line: click the jog start on the line.',
        'Jog Line: drag or type the width and depth.',
    )
    assert prompt_for_jog(0) == 'Jog Line: click a sketch line.'
    assert prompt_for_jog(1) == 'Jog Line: click the jog start on the line.'
    assert prompt_for_jog(2) == 'Jog Line: drag or type the width and depth.'
    assert resolve_jog(_line(LINE), 0.5, 40 * MM, 5 * MM).message == MSG_WIDTH
    slot = jog_slot_refusal()
    assert slot.message == MSG_SLOT
    assert slot.error_code == 'slot_failed'


class _Editor:
    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text

    def go_to_line(self, _n):
        return None


class _Status:
    def __init__(self):
        self.errors = []
        self.messages = []

    def show_error(self, message):
        self.errors.append(message)

    def show_message(self, message):
        self.messages.append(message)


class _Viewport:
    def __init__(self, session=None):
        self.sketch_plane = _xy()
        self.sketch_snap = False
        self._snap_skip_start = False
        self._snap_skip_end = False
        self._snap_start_target = None
        self._snap_end_target = None
        self._chain_has_start = False
        self._draw_session = session
        self.note_dof_stroke = None

    def cancel_sketch_stroke(self):
        session = self._draw_session
        if session is None or not session.cancel():
            return False
        return True


class _DrawnWindow:
    """Binds the real sketch-drawn slot without constructing the Qt window."""

    def __init__(self, text=LINE, session=None):
        self._editor = _Editor(text)
        self._viewport = _Viewport(session)
        self._statusbar = _Status()
        self._typed_length_pending = None
        self._create_dimension = False
        self._dirty = False

    def _shape_reset_length(self):
        return None

    def _set_snap_dof_pending(self, _pending):
        return None

    def _write_sketch_source_edit(self, edit, *, label):
        del label
        self._editor._text = edit.text
        return True

    def _rebind_sitting_lineno(self, *_args, **_kwargs):
        return None

    def _update_title(self):
        return None

    def _refresh_overlay_lines(self):
        return None

    def _on_sketch_drawn(self, stroke):
        from kenforma.ui.mainwindow import KenformaMainWindow
        return KenformaMainWindow._on_sketch_drawn(self, stroke)


def _width_stroke():
    line = _line(LINE)
    return SketchStroke(
        KIND_JOG_LINE,
        line.start_uv,
        line.end_uv,
        start_angle=0.5,
        semi_minor=0.040,
        sweep_angle=0.005,
        source_name='L1',
        source_lineno=int(line.lineno or 0),
    )


def _ok_stroke():
    planned = resolve_jog(_line(LINE), 0.5, 10 * MM, 5 * MM)
    assert not isinstance(planned, Refusal), planned
    return planned.to_stroke()


def _stroke_for(source, s=0.5, w=10 * MM, d=5 * MM):
    planned = resolve_jog(_line(source), s, w, d)
    assert not isinstance(planned, Refusal), planned
    return planned.to_stroke()


def _assert_refusal_leaves_state(source, got, *, code, message, hint=None):
    """Pin the refusal literal and prove a write would fail this test.

    ``getattr(got, 'text', source)`` is the file after applying ``got``.
    A Refusal has no text, so that stays ``source``. A SourceEdit carries
    the five-segment rewrite, so ``written == source`` and the window
    buffer check both fail if the classifier stops refusing.
    """
    assert isinstance(got, Refusal), (code, got)
    assert not isinstance(got, SourceEdit), got
    assert got.error_code == code
    assert got.message == message
    if hint is not None:
        assert got.fix == hint
    written = getattr(got, 'text', source)
    assert written == source
    before_state = _state(source)
    assert _state(written) == before_state
    window = _DrawnWindow(text=source)
    before = window._editor.text()
    window._on_sketch_drawn(_stroke_for(source))
    assert window._editor.text() == before
    assert window._editor.text() == source
    assert _state(window._editor.text()) == before_state


def test_window_width_refusal_leaves_the_buffer():
    window = _DrawnWindow()
    before = window._editor.text()
    window._on_sketch_drawn(_width_stroke())
    assert window._editor.text() == before
    assert window._statusbar.errors
    assert MSG_WIDTH in window._statusbar.errors[-1]


def test_window_slot_exception_is_a_logged_refusal(monkeypatch, caplog):
    import kenforma.ui.sketch_jog as jog

    def boom(*_args, **_kwargs):
        raise RuntimeError('elsewhere')

    monkeypatch.setattr(jog, 'apply_jog_stroke', boom)
    window = _DrawnWindow()
    before = window._editor.text()
    with caplog.at_level('ERROR', logger='kenforma.mainwindow'):
        window._on_sketch_drawn(_ok_stroke())
    assert window._editor.text() == before
    assert window._statusbar.errors
    assert MSG_SLOT in window._statusbar.errors[-1]
    assert any('Jog Line slot failed' in rec.message for rec in caplog.records)


def test_window_esc_cancels_and_leaves_the_buffer():
    session = SketchDrawSession(tool=TOOL_JOG_LINE)
    session.entities = _lines(LINE)
    assert session.press((20 * MM, 0.0), (20.0, 0.0)) is not None
    assert session.release((20 * MM, 0.0), (20.0, 0.0)) is None
    assert session.press((20 * MM, 0.0), (20.0, 0.0)) is not None
    assert session.release((20 * MM, 0.0), (20.0, 0.0)) is None
    window = _DrawnWindow(session=session)
    before = window._editor.text()
    assert window._viewport.cancel_sketch_stroke() is True
    assert session.pending is False
    assert window._editor.text() == before
