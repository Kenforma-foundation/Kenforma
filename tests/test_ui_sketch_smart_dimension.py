"""
Smart Dimension S2a, without Qt.

Acceptance checks 1 to 6 from the UX spec, for the rows this slice
can write: line length, point–point distance, two-line angle,
line-to-axis angle, and radius. Point-to-line, horizontal and
vertical, diameter, reference, stored placement, and over-define
prediction name a reason and write nothing.
"""

from __future__ import annotations

import ast
import math
import re
from pathlib import Path

import pytest

from kenforma.sketch import Sketch
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine, OverlayPoint
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_dimension_infer import (
    CURVE_HIT_PX, nogo_entities, overlay_hits, px_per_m_from_steps,
    resolve_wait_ms,
)
from kenforma.ui.sketch_dimension_resolve import live_dimensions
from kenforma.ui.sketch_smart_dimension import (
    HOVER, IDLE, MSG_ANGLE, MSG_ANGLE_PARALLEL, MSG_COINCIDENT, MSG_DIAMETER,
    MSG_DELIBERATE_REFERENCE, MSG_ENDPOINT, MSG_HV, MSG_LENGTH,
    MSG_NOT_ONE_LINE, MSG_NUMBER, MSG_OVERDEFINE, MSG_PARALLEL,
    MSG_POINT_LINE, MSG_REACH, MSG_REFERENCE, MSG_SPLINE, PICKED, PLACING,
    POINT_HIT_PX, SELECT, VALUE, VALUE_BOX_KEYS, HoverChoice, HoverHit,
    OverlayAxis, OverlayRejected, SmartDimensionSession, choose_hover,
    commit_expression, dimension_entries, display_prefill, infer,
    module_constants, parse_dimension_value,
)
from kenforma.units import UnitSystem, degree, inch, mm

SRC = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

WIDTH = 2.0 * inch

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(0.0 * inch, 1.0 * inch, name='C')
    L1 = sk.line(A, B)
    return sk
'''

MM_SRC = '''\
from kenforma.units import mm, degree

WIDTH = 10 * mm
THIRTY = 30 * degree

def inner():
    LOCAL = 2 * mm
'''

MM_FILE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _apply(source, edits):
    """Apply ``(start, end, expected, replacement)`` spans, high index first."""
    text = source
    ordered = sorted(edits, key=lambda item: item[0], reverse=True)
    for start, end, expected, replacement in ordered:
        assert text[start:end] == expected
        text = text[:start] + replacement + text[end:]
    return text


def _line(name, start, end, start_name='A', end_name='B'):
    return OverlayLine(name, start_name, end_name, start, end)


def _session(source=SRC, sketch=None):
    return SmartDimensionSession(source, _xy(), sketch)


def _length_sketch():
    sk = Sketch('plate', UnitSystem('inch', 'degree'))
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(2.0 * inch, 0.0 * inch, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk, _line('L1', (0.0, 0.0), (0.0508, 0.0))


def _mm_length_sketch():
    sk = Sketch('plate', UnitSystem('mm', 'degree'))
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(50.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk, _line('L1', (0.0, 0.0), (0.05, 0.0))


class TestPickTable:
    """Check 1. The S2a rows, and a refusal with no edit for the rest."""

    def test_line_length_and_axis_aligned_offers_aligned_only(self):
        horizontal = _line('H', (0.0, 0.0), (0.05, 0.0))
        intent = infer([horizontal])
        assert intent.factory == 'length'
        assert intent.args == ('H',)
        assert intent.variants == ('aligned',)
        assert infer([horizontal], variant='horizontal').refusal == ''

    def test_diagonal_length_refuses_horizontal(self):
        diagonal = _line('L1', (0.0, 0.0), (0.03, 0.03))
        intent = infer([diagonal], variant='horizontal')
        assert intent.refusal == MSG_HV
        assert intent.factory == ''

    def test_point_pair_distance_and_coincident(self):
        a = OverlayPoint('A', (0.0, 0.0))
        b = OverlayPoint('B', (0.02, 0.01))
        intent = infer([a, b])
        assert intent.factory == 'distance'
        assert intent.args == ('A', 'B')
        from kenforma.ui.sketch_constraint import overlay_origin_point
        origin_span = infer([b, overlay_origin_point()])
        assert origin_span.factory == 'distance'
        assert origin_span.args == ('B', 'sk.origin')
        same = infer([a, OverlayPoint('A2', (0.0, 0.0))])
        assert same.refusal == MSG_COINCIDENT

    def test_endpoint_and_point_to_line_refuse(self):
        line = _line('L1', (0.0, 0.0), (0.05, 0.0))
        end = OverlayPoint('A', (0.0, 0.0))
        off = OverlayPoint('C', (0.02, 0.02))
        assert infer([end, line]).refusal == MSG_ENDPOINT
        assert infer([off, line]).refusal == MSG_POINT_LINE

    def test_parallel_lines_and_two_line_angle(self):
        first = _line('H', (0.0, 0.0), (0.05, 0.0))
        parallel = _line('H2', (0.0, 0.01), (0.05, 0.01), 'P', 'Q')
        vertical = _line('V', (0.0, 0.0), (0.0, 0.05), 'A', 'C')
        assert infer([first, parallel]).refusal == MSG_PARALLEL
        angle = infer([first, vertical])
        assert angle.factory == 'angle'
        assert angle.args == ('H', 'V')
        assert angle.shown_degrees == 90.0

    def test_axis_angle_and_y_axis_locks_the_line(self):
        diagonal = _line('L1', (0.0, 0.0), (1.0, 1.0))
        y_axis = infer([diagonal, OverlayAxis('Y')])
        assert y_axis.factory == 'angle'
        assert y_axis.args == ('L1',)
        assert y_axis.y_axis
        parsed = parse_dimension_value(
            '45', kind='angle', file_unit='mm', angle_unit='degree')
        written = commit_expression(parsed, y_axis, 'degree')
        assert written == '90 * degree - (45.0 * degree)'

    def test_circle_is_radius_and_diameter_refuses(self):
        circle = OverlayCircle(
            'C1', 'O', radius=0.01, center_uv=(0.0, 0.0), kind='circle')
        arc = OverlayCircle(
            'A1', 'O', radius=0.01, center_uv=(0.0, 0.0), kind='arc')
        radius = infer([circle])
        assert radius.factory == 'radius'
        assert radius.prefix == 'R'
        assert infer([circle], variant='diameter').refusal == MSG_DIAMETER
        assert infer([arc], variant='diameter').factory == 'radius'

    def test_centres_are_point_distance_and_their_horizontal_refuses(self):
        first = OverlayCircle(
            'C1', 'O', radius=0.01, center_uv=(0.0, 0.0))
        second = OverlayCircle(
            'C2', 'P', radius=0.01, center_uv=(0.03, 0.01))
        intent = infer([first, second])
        assert intent.factory == 'distance'
        assert intent.args == ('C1.center', 'C2.center')
        assert infer([first, second], variant='horizontal').refusal == MSG_HV

    def test_spline_and_same_entity_and_deferred_keys(self):
        assert infer([OverlayRejected('S', 'spline')]).refusal == MSG_SPLINE
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start()
        hit = HoverChoice(hit=HoverHit('L1', 'line', 1.0, line))
        session.press(hit)
        session.press(hit)
        assert session.picks == [line]
        assert session.source == SRC
        assert session.state == VALUE
        assert session.alt_r() is True
        assert session.notice == MSG_DELIBERATE_REFERENCE
        assert session.hint == MSG_DELIBERATE_REFERENCE
        assert session.move_label() is None
        assert session.predict_overdefine() is False


class TestHoverPrecedence:
    """Check 2. Point inside 8 px beats a nearer curve. Tie within 1 px."""

    def test_a_point_inside_eight_pixels_beats_a_nearer_line(self):
        point = HoverHit('A', 'point', POINT_HIT_PX, OverlayPoint('A', (0, 0)))
        line = HoverHit('L', 'line', 1.0, _line('L', (0, 0), (1, 0)))
        assert choose_hover([point, line]).hit.key == 'A'

    def test_a_tie_within_one_pixel_orders_point_then_line(self):
        point = HoverHit('A', 'point', 3.4, OverlayPoint('A', (0, 0)))
        line = HoverHit('L', 'line', 3.0, _line('L', (0, 0), (1, 0)))
        circle = HoverHit('C', 'circle', 3.2, OverlayCircle('C', 'O'))
        assert choose_hover([circle, line, point]).hit.kind == 'point'

    def test_a_centre_is_a_point_only_while_its_circle_is_near(self):
        centre = HoverHit(
            'O', 'point', 1.0, OverlayPoint('O', (0, 0)), centre_of='C1')
        far = HoverHit('C1', 'circle', 9.0, OverlayCircle('C1', 'O'))
        near = HoverHit('C1', 'circle', 4.0, OverlayCircle('C1', 'O'))
        assert choose_hover([centre, far]).hit is None
        assert choose_hover([centre, near]).hit.key == 'O'
        assert choose_hover(
            [centre, far], picked_keys=['C1']).hit.key == 'O'

    def test_a_spline_under_the_pointer_refuses(self):
        spline = HoverHit('S', 'spline', 2.0, OverlayRejected('S', 'spline'))
        choice = choose_hover([spline])
        assert choice.hit is None
        assert choice.refusal == MSG_SPLINE


class TestValueParsing:
    """Check 3. Units, fractions, names, and the refusal strings."""

    def _parse(self, text, kind='length'):
        return parse_dimension_value(
            text, kind=kind, file_unit='mm', angle_unit='degree',
            constants=module_constants(MM_SRC))

    def test_lengths_and_angles_rewrite(self):
        cases = {
            '12.5': '12.5 * mm',
            '0.5 in': '0.5 * inch',
            '0.5in': '0.5 * inch',
            '0.5"': '0.5 * inch',
            '12.7 mm': '12.7 * mm',
            '1.2 cm': '1.2 * cm',
            '2 ft': '2 * ft',
            "2'": '2 * ft',
            '1/4 in': '1 / 4 * inch',
            '3 + 1/2': '(3 + 1 / 2) * mm',
            'WIDTH / 2': 'WIDTH / 2',
            '=WIDTH/2': 'WIDTH / 2',
        }
        for text, written in cases.items():
            parsed = self._parse(text)
            assert parsed.reason == '', text
            assert parsed.written == written
        assert self._parse('2*T + 1 mm').written == '2 * T + 1 * mm'
        assert self._parse('2*T + 1 mm').reason == MSG_NUMBER
        assert self._parse('30', 'angle').written == '30 * degree'
        assert self._parse('30 deg', 'angle').written == '30 * degree'
        assert self._parse('30°', 'angle').written == '30 * degree'
        assert self._parse('0.5 rad', 'angle').written == '0.5 * radian'
        assert self._parse('THIRTY', 'angle').written == 'THIRTY'

    def test_invalid_reasons_and_completions(self):
        assert self._parse('foo').reason == MSG_NUMBER
        assert self._parse('WIDTH', 'angle').reason == (
            '`WIDTH` is a length; this is an angle')
        assert self._parse('0').reason == MSG_LENGTH
        assert self._parse('0', 'angle').reason == MSG_ANGLE_PARALLEL
        assert self._parse('180', 'angle').reason == MSG_ANGLE_PARALLEL
        assert self._parse('200', 'angle').reason == MSG_ANGLE
        assert self._parse('W').completions == ('WIDTH',)
        names = [item.name for item in module_constants(MM_SRC)]
        assert names == ['WIDTH', 'THIRTY']

    def test_value_box_keys_are_not_sheet_rows(self):
        from kenforma.ui.primary_chrome import (
            CHORD_SKETCH_TOOLS, HELP_CHORDS, SKETCH_TOOLS_ACTION,
        )
        from kenforma.ui.shortcut_registry import (
            SKETCH_ROW_ACTION, SKETCH_ROW_CHORD,
        )
        from kenforma.ui.shortcut_sheet import (
            SHORTCUT_SHEET_ROW_LIMIT, shortcut_sheet_rows,
        )

        chords = {row.chord for row in HELP_CHORDS}
        assert 'Alt+Enter' not in chords
        assert 'Alt+R' not in chords
        assert [key for key, _action in VALUE_BOX_KEYS] == [
            'Alt+Enter', 'Alt+R']
        assert CHORD_SKETCH_TOOLS == SKETCH_ROW_CHORD
        assert SKETCH_TOOLS_ACTION == SKETCH_ROW_ACTION
        rows = shortcut_sheet_rows()
        assert len(rows) <= SHORTCUT_SHEET_ROW_LIMIT
        assert dict(rows)[SKETCH_ROW_CHORD] == SKETCH_ROW_ACTION


class TestEscLadder:
    """Check 4. Esc writes nothing, one step at a time."""

    def test_escape_drops_the_box_then_the_tool(self):
        session = _session()
        line = _line('L1', (0.0, 0.0), (0.0508, 0.0))
        session.start([line])
        assert session.state == PLACING
        session.press(HoverChoice())
        assert session.state == VALUE
        assert session.escape() == IDLE
        assert session.active
        assert session.source == SRC
        assert session.escape() == SELECT
        assert not session.active
        assert session.source == SRC

    def test_escape_from_a_pick_lands_idle(self):
        session = _session()
        session.start([OverlayPoint('A', (0.0, 0.0))])
        assert session.state == PICKED
        assert session.escape() == IDLE
        assert session.picks == []
        assert session.source == SRC


class TestOneUndo:
    """Check 5. One commit, one undo, the previous bytes."""

    def test_length_prefill_switches_at_the_hundredth(self):
        assert display_prefill(49.995, angle=False) == '49.99'
        assert display_prefill(49.996, angle=False) == '50.00'
        assert display_prefill(50.004, angle=False) == '50.00'
        assert display_prefill(50.005, angle=False) == '50.01'

    def test_angle_prefill_switches_at_the_tenth(self):
        assert display_prefill(44.94, angle=True) == '44.9'
        assert display_prefill(44.95, angle=True) == '45.0'
        assert display_prefill(45.05, angle=True) == '45.0'
        assert display_prefill(45.051, angle=True) == '45.1'

    def test_enter_on_the_untouched_prefill_locks_the_measured_size(self):
        """Enter on the number the box opened with writes that size."""
        sketch, line = _mm_length_sketch()
        session = SmartDimensionSession(MM_FILE, _xy(), sketch)
        session.start([line])
        session.press(HoverChoice(), (0.025, 0.02))
        assert session.state == VALUE
        assert session.value_text == '50.00'
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert 'sk.constrain(sk.length(L1) == 50.00 * mm)' in edit.text

    def test_enter_then_undo_restores_the_source(self):
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start([line])
        session.press(HoverChoice())
        session.set_value('3')
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert 'sk.constrain(sk.length(L1) == 3 * inch)' in edit.text
        assert session.source == edit.text
        assert edit.base == SRC
        assert edit.edits
        assert ast.parse(edit.text)

    def test_delete_is_one_undo(self):
        source = SRC.replace(
            '    return sk',
            '    sk.constrain(sk.length(L1) == 2.0 * inch)\n    return sk',
        )
        session = _session(source)
        edit = session.delete_dimension(0)
        assert not isinstance(edit, Refusal)
        assert 'sk.constrain' not in edit.text
        assert edit.base == source
        assert edit.edits
        assert edit.text == _apply(source, edit.edits)

    def test_alt_enter_rewrites_the_constant_everywhere(self):
        source = SRC.replace(
            '    return sk',
            '    sk.constrain(sk.length(L1) == WIDTH)\n    return sk',
        )
        session = _session(source)
        assert session.begin_edit(0) == 'WIDTH'
        session.set_value('4')
        assert session.hint == 'Replaces WIDTH here only'
        edit = session.alt_enter()
        assert 'WIDTH = 4 * inch' in edit.text
        assert '== WIDTH' in edit.text
        assert edit.base == source
        assert edit.edits
        assert edit.text == _apply(source, edit.edits)


class TestLiveResolve:
    """Check 6. The preview moves. The file does not, until Enter."""

    def test_a_converging_value_moves_geometry_and_keeps_the_chip(self):
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.note_view(
            camera='cam', selection=('A',), scroll=4, chip='underconstrained')
        before = dict(session.geometry['points'])
        session.start([line])
        session.press(HoverChoice())
        session.set_value('3')
        assert session.source == SRC
        assert session.converged
        assert session.view.chip == 'underconstrained'
        assert session.view.camera == 'cam'
        assert session.view.selection == ('A',)
        assert session.view.scroll == 4
        moved = session.geometry['points']['B'][0]
        assert moved > before['B'][0] + 0.01
        # The sketch object the file will re-run is unchanged.
        assert sketch._points['B'].x == before['B'][0]

    def test_a_value_the_constraints_cannot_reach_keeps_the_last_good(self):
        sk = Sketch('plate', UnitSystem('inch', 'degree'))
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L1')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        session = _session(sketch=sk)
        session.note_view(
            camera='cam', selection=(), scroll=1, chip='underconstrained')
        overlay = _line('L1', (0.0, 0.0), (0.0508, 0.0))
        session.start([overlay])
        session.press(HoverChoice())
        good = dict(session.geometry['points'])
        session._force_driving = True
        session._as_reference = False
        session.set_value('9')
        assert session.geometry['points'] == good
        assert session._as_reference is False
        assert session.notice == MSG_REACH
        assert session.view.chip == MSG_REACH
        assert session.source == SRC
        assert session.view.camera == 'cam'
        assert session.view.scroll == 1

    def test_an_over_defining_value_commits_as_reference(self):
        sk = Sketch('plate', UnitSystem('inch', 'degree'))
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L1')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        session = _session(sketch=sk)
        overlay = _line('L1', (0.0, 0.0), (0.0508, 0.0))
        session.start([overlay])
        session.press(HoverChoice())
        session.set_value('9')
        assert session._as_reference is True
        assert session.notice == MSG_REFERENCE
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert '9 * inch' in edit.text
        assert 'reference=True' in edit.text

    def test_editing_re_solves_without_writing(self):
        source = SRC.replace(
            '    return sk',
            '    sk.constrain(sk.length(L1) == 2.0 * inch)\n    return sk',
        )
        sketch, _line_overlay = _length_sketch()
        sketch.constrain(
            sketch.length(sketch._lines['L1']) == 2.0 * inch)
        session = _session(source, sketch)
        session.note_view(chip='underconstrained', camera='c', selection=(), scroll=0)
        assert session.begin_edit(0) == '2.0 * inch'
        session.set_value('3')
        assert session.source == source
        assert session.converged
        assert session.view.chip == 'underconstrained'
        assert session.geometry['points']['B'][0] > 0.07
        edit = session.commit()
        assert '== 3 * inch' in edit.text
        assert edit.base == source
        assert session.source == edit.text

    def test_wheel_steps_one_file_unit(self):
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start([line])
        session.press(HoverChoice())
        session.wheel(1)
        assert session.value_text.startswith('3')
        assert session.source == SRC
        session.wheel(-1, ctrl=True)
        assert session.source == SRC


class TestToolFlow:
    def test_tab_then_shift_tab_returns_to_the_start(self):
        """UX ruling T2 (a). Forward, then backward, is the same variant."""
        session = _session()
        diagonal = _line('L1', (0.0, 0.0), (0.04, 0.03))
        session.start([diagonal])
        start = session.intent.variant
        session.tab()
        assert session.intent.variant != start
        session.tab(forward=False)
        assert session.intent.variant == start
        assert session.hint == (
            'Tab / Shift+Tab: next / previous variant. Esc: cancel.')

    def test_shift_tab_from_the_first_variant_wraps(self):
        session = _session()
        diagonal = _line('L1', (0.0, 0.0), (0.04, 0.03))
        session.start([diagonal])
        assert session.intent.variant == session.intent.variants[0]
        session.tab(forward=False)
        assert session.intent.variant == session.intent.variants[-1]

    def test_a_circle_tab_does_not_refuse(self):
        """One variant before K3. Both directions stay put and stay quiet."""
        from kenforma.ui.sketch_constraint import OverlayCircle

        session = _session()
        circle = OverlayCircle(
            'C1', 'O', radius=0.01, center_uv=(0.0, 0.0), kind='circle')
        session.start([circle])
        assert session.intent.variants == ('radius',)
        session.tab()
        session.tab(forward=False)
        assert session.intent.variant == 'radius'
        assert session.notice == ''

    def test_preselection_and_tab_and_click_away(self):
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start([line])
        assert session.state == PLACING
        refused = session.tab()
        assert refused.refusal == ''
        session.press(HoverChoice())
        assert session.state == VALUE
        session.set_value('2.5')
        session.press(HoverChoice())
        assert '2.5 * inch' in session.source
        assert session.state == IDLE
        assert '2.5 * inch' in session.last_edit.text

    def test_a_second_pick_that_cannot_pair_does_not_write(self):
        session = _session()
        line = _line('L1', (0.0, 0.0), (0.05, 0.0))
        point = OverlayPoint('C', (0.02, 0.02))
        session.start()
        session.press(HoverChoice(hit=HoverHit('L1', 'line', 1.0, line)))
        session.press(HoverChoice(hit=HoverHit('C', 'point', 1.0, point)))
        assert session.notice == MSG_POINT_LINE
        assert session.source == SRC
        assert session.state != VALUE

    def test_hover_state_follows_the_pointer(self):
        session = _session()
        session.start()
        line = _line('L1', (0.0, 0.0), (0.05, 0.0))
        session.move(HoverChoice(hit=HoverHit('L1', 'line', 1.0, line)))
        assert session.state == HOVER
        session.move(HoverChoice())
        assert session.state == IDLE


class TestHoverGhost:
    """Feedforward: a complete hover paints a ghost before the first click."""

    def test_hovering_a_line_ghosts_length_and_writes_nothing(self):
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start()
        before = session.source
        session.move(
            HoverChoice(hit=HoverHit('L1', 'line', 1.0, line), badge='↔'),
            (0.025, 0.02),
        )
        preview = session.preview_state()
        assert session.state == HOVER
        assert session.picks == []
        assert session.intent.kind == 'length'
        assert session.intent.factory == 'length'
        assert session.intent.incomplete is False
        assert preview.label == '2.00'
        assert preview.anchor_uv == (0.025, 0.02)
        assert session.source == before
        session.move(HoverChoice(), (0.08, 0.08))
        assert session.state == IDLE
        assert session.preview_state().label == ''
        assert session.source == before

    def test_hovering_a_circle_ghosts_radius(self):
        from kenforma.ui.sketch_constraint import OverlayCircle

        session = _session()
        session.start()
        circle = OverlayCircle(
            'C1', 'O', radius=0.01, center_uv=(0.0, 0.0), kind='circle')
        session.move(
            HoverChoice(hit=HoverHit('C1', 'circle', 1.0, circle), badge='R'),
            (0.02, 0.0),
        )
        preview = session.preview_state()
        assert session.state == HOVER
        assert session.picks == []
        assert session.intent.kind == 'radius'
        assert preview.label == 'R0.39'
        assert preview.anchor_uv == (0.02, 0.0)

    def test_a_point_pair_ghosts_distance_after_the_first_pick(self):
        session = _session()
        session.start()
        a = OverlayPoint('A', (0.0, 0.0))
        b = OverlayPoint('B', (0.02, 0.01))
        session.press(HoverChoice(hit=HoverHit('A', 'point', 1.0, a)))
        assert session.intent.incomplete is True
        session.move(
            HoverChoice(hit=HoverHit('B', 'point', 1.0, b), badge='↔'),
            (0.01, 0.02),
        )
        preview = session.preview_state()
        assert session.picks == [a]
        assert session.intent.kind == 'distance'
        assert session.intent.factory == 'distance'
        assert session.intent.incomplete is False
        assert preview.label == '0.88'
        assert preview.anchor_uv == (0.01, 0.02)
        session.move(HoverChoice(), (0.04, 0.04))
        assert session.intent.incomplete is True
        assert session.preview_state().label == ''

    def test_two_lines_ghost_an_angle_and_a_click_places(self):
        sketch, first = _length_sketch()
        vertical = _line('V', (0.0, 0.0), (0.0, 0.05), 'A', 'C')
        session = _session(sketch=sketch)
        session.start()
        session.press(HoverChoice(hit=HoverHit('L1', 'line', 1.0, first)))
        session.move(
            HoverChoice(hit=HoverHit('V', 'line', 1.0, vertical), badge='∠'),
            (0.01, 0.01),
        )
        preview = session.preview_state()
        assert session.picks == [first]
        assert session.intent.kind == 'angle'
        assert session.intent.factory == 'angle'
        assert preview.label == '90.0°'
        before = session.source
        session.press(HoverChoice(hit=HoverHit('V', 'line', 1.0, vertical)))
        session.press(HoverChoice(), (0.01, 0.01))
        assert session.state == VALUE
        assert session.source == before


    def test_ghost_label_equals_placed_value(self):
        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start()
        session.move(
            HoverChoice(hit=HoverHit('L1', 'line', 1.0, line), badge='↔'),
            (0.025, 0.02),
        )
        ghost = session.preview_state().label
        assert ghost == '2.00'
        session.press(
            HoverChoice(hit=HoverHit('L1', 'line', 1.0, line), badge='↔'))
        session.press(HoverChoice(), (0.025, 0.02))
        assert session.state == VALUE
        assert session.value_text == ghost
        assert session.preview_state().label == session.value_text


def _sketch_file(body: str, units: str = 'mm') -> str:
    return (
        f'from kenforma.units import {units}\n'
        'from kenforma.part import Part\n'
        "part = Part(name='plate')\n"
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        f'{body}'
        '    return sk\n'
    )


class TestColumnSplice:
    """B3. The value span, not the first copy of the letters."""

    def test_width_edge_keeps_its_name(self):
        source = _sketch_file(
            '    A = sk.point(0.0 * mm, 0.0 * mm)\n'
            '    B = sk.point(10.0 * mm, 0.0 * mm)\n'
            '    width_edge = sk.line(A, B)\n'
            '    sk.constrain(sk.length(width_edge) == width)\n',
        )
        session = SmartDimensionSession(source, _xy(), None)
        assert session.begin_edit(0) == 'width'
        session.set_value('40')
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert 'sk.length(width_edge) == 40 * mm' in edit.text
        assert '40 * mm_edge' not in edit.text
        assert edit.text == _apply(source, edit.edits)

    def test_hole_r_replaces_the_right_hand_side(self):
        source = (
            'from kenforma.units import mm\n'
            'HOLE_R = R\n'
            + _sketch_file(
                '    sk.constrain(sk.radius(C1) == HOLE_R)\n',
            ).split('\n', 1)[1]
        )
        session = SmartDimensionSession(source, _xy(), None)
        assert session.begin_edit(0) == 'HOLE_R'
        session.set_value('4')
        edit = session.alt_enter()
        assert not isinstance(edit, Refusal)
        assert 'HOLE_R = 4 * mm' in edit.text
        assert 'HOLE_4' not in edit.text
        assert any(
            expected == 'R' and replacement == '4 * mm'
            for _start, _end, expected, replacement in edit.edits)
        assert edit.text == _apply(source, edit.edits)

    def test_non_ascii_earlier_on_the_line_keeps_the_column(self):
        source = (
            'from kenforma.units import mm\n'
            'label = "café"; HOLE_R = R\n'
            + _sketch_file(
                '    sk.constrain(sk.radius(C1) == HOLE_R)\n',
            ).split('\n', 1)[1]
        )
        session = SmartDimensionSession(source, _xy(), None)
        assert session.begin_edit(0) == 'HOLE_R'
        session.set_value('4')
        edit = session.alt_enter()
        assert not isinstance(edit, Refusal)
        assert 'label = "café"; HOLE_R = 4 * mm' in edit.text
        assert 'café' in edit.text
        assert edit.text == _apply(source, edit.edits)

    def test_form_feed_and_line_separator_do_not_move_the_edit(self):
        """``\\f`` and U+2028 before the edit must not drift the offset.

        ``splitlines`` treats both as line breaks. The file does not.
        The span has to be the dimension line itself, and every other
        byte of the file stays as the user wrote it.
        """
        from kenforma.ui.sketch_dimension_resolve import _import_spans, _offset_at

        mark = '\f\u2028'
        line = '    sk.constrain(sk.length(L1) == 2.0 * inch)\n'
        source = SRC.replace(
            'from kenforma.units import inch, degree\n',
            'from kenforma.units import inch, degree  # keep' + mark + '\n',
        ).replace('    return sk\n', line + '    return sk\n')
        at = source.index(line)
        assert mark in source[:at]
        session = _session(source)
        edit = session.delete_dimension(0)
        assert not isinstance(edit, Refusal)
        assert edit.edits == ((at, at + len(line), line, ''),)
        kept = source[:at] + source[at + len(line):]
        assert edit.text.encode('utf-8') == kept.encode('utf-8')
        assert mark.encode('utf-8') in edit.text.encode('utf-8')
        entry = dimension_entries(source, _xy())[0]
        assert _offset_at(source, entry.stmt.lineno, 0) == at
        spans = _import_spans(source, ast.parse(source), ('mm',))
        start, end, expected, _replacement = spans[0]
        first_nl = source.index('\n')
        assert (start, end, expected) == (0, first_nl, source[:first_nl])
        assert mark in expected
        assert source[end:].encode('utf-8') == source[first_nl:].encode('utf-8')


class TestNotOneLine:
    """B4. A loop dimension and a different sketch object both refuse."""

    def test_a_loop_dimension_followed_by_a_literal_one(self):
        source = _sketch_file(
            '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
            '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
            '    C = sk.point(0.0 * mm, 20.0 * mm, name="C")\n'
            '    D = sk.point(40.0 * mm, 20.0 * mm, name="D")\n'
            '    L1 = sk.line(A, B)\n'
            '    L2 = sk.line(C, D)\n'
            '    for item in (10 * mm,):\n'
            '        sk.constrain(sk.length(L1) == item)\n'
            '    sk.constrain(sk.length(L2) == 40 * mm)\n',
        )
        sketch = Sketch('plate', UnitSystem('mm', 'degree'))
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
        c = sketch.point(0.0 * mm, 20.0 * mm, name='C')
        d = sketch.point(40.0 * mm, 20.0 * mm, name='D')
        first = sketch.line(a, b, name='L1')
        second = sketch.line(c, d, name='L2')
        sketch.constrain(
            sketch.length(first) == 10 * mm,
            sketch.length(second) == 40 * mm,
        )
        assert len(dimension_entries(source, _xy())) == 1
        assert len(live_dimensions(sketch)) == 2
        session = SmartDimensionSession(source, _xy(), sketch)
        assert session.dimension_targets_match(sketch) is False
        assert session.begin_edit(0) is None
        assert session.notice == MSG_NOT_ONE_LINE
        assert session.source == source

    def test_a_different_sketch_object_refuses(self):
        source = MM_FILE.replace(
            '    return sk\n',
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n    return sk\n',
        )
        sketch, _line_overlay = _mm_length_sketch()
        sketch.constrain(sketch.length(sketch._lines['L1']) == 50.0 * mm)
        session = SmartDimensionSession(source, _xy(), sketch)
        other = Sketch('other', UnitSystem('mm', 'degree'))
        assert session.dimension_targets_match(other) is False
        assert session.notice == MSG_NOT_ONE_LINE
        assert session.dimension_targets_match(sketch) is True
        assert session.begin_edit(0) == '50.0 * mm'


class TestFileUnitAliases:
    """B5. Aliases evaluate, and a missing canonical name is imported."""

    def test_bare_numbers_use_m_and_deg(self):
        length = parse_dimension_value(
            '20', kind='length', file_unit='m', angle_unit='degree',
            imported=('m',))
        assert length.reason == ''
        assert length.written == '20 * m'
        angle = parse_dimension_value(
            '30', kind='angle', file_unit='mm', angle_unit='deg',
            imported=('deg',))
        assert angle.reason == ''
        assert angle.written == '30 * deg'

    def test_a_module_constant_in_m_evaluates(self):
        source = 'from kenforma.units import meter as m\nW = 0.02 * m\n'
        found = module_constants(source)
        assert [item.name for item in found] == ['W']
        assert found[0].dimension == 'length'
        parsed = parse_dimension_value(
            'W', kind='length', file_unit='m', angle_unit='degree',
            constants=found, imported=('m',))
        assert parsed.reason == ''
        assert parsed.written == 'W'
        assert abs(float(parsed.quantity.to('m').magnitude) - 0.02) < 1e-12

    def test_edit_path_writes_the_file_alias(self):
        source = _sketch_file(
            '    A = sk.point(0.0 * m, 0.0 * m, name="A")\n'
            '    B = sk.point(0.02 * m, 0.0 * m, name="B")\n'
            '    L1 = sk.line(A, B)\n'
            '    sk.constrain(sk.length(L1) == 0.02 * m)\n',
            units='meter as m',
        )
        session = SmartDimensionSession(source, _xy(), None)
        assert session.begin_edit(0) == '0.02 * m'
        session.set_value('0.04')
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert '== 0.04 * m' in edit.text
        assert '0.04 * meter' not in edit.text
        assert '0.04 * mm' not in edit.text

    def test_one_inch_in_an_mm_file_imports_inch_and_runs(self):
        source = MM_FILE.replace(
            '    return sk\n',
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n    return sk\n',
        )
        session = SmartDimensionSession(source, _xy(), None)
        assert session.begin_edit(0) == '50.0 * mm'
        session.set_value('1 in')
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert '== 1 * inch' in edit.text
        header = edit.text.split('def sketch', 1)[0]
        assert 'inch' in header
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run_source(edit.text)
        assert result.success, result.errors


class TestPinnedSentences:
    """B7. The sentences the review names, character for character."""

    def test_literal_sentences(self):
        assert MSG_REACH == "Can't reach this value with the other constraints"
        assert MSG_NUMBER == 'Not a number or a known name'
        assert MSG_LENGTH == 'A length must be more than 0'
        assert MSG_ANGLE_PARALLEL == (
            'An angle must be between 0° and 180°. Use Parallel')
        assert MSG_HV == (
            'Horizontal and vertical dimensions are not available yet.')
        assert MSG_POINT_LINE == (
            'Point-to-line distance is not available yet.')
        assert MSG_PARALLEL == (
            'Distance between parallel lines is not available yet.')
        assert MSG_REFERENCE == (
            'Already set by the other dimensions. Added as reference.')
        assert MSG_DELIBERATE_REFERENCE == 'Reference dimension.'
        assert MSG_OVERDEFINE == (
            'Over-defines the sketch: added as reference')
        assert MSG_NOT_ONE_LINE == (
            'That dimension is not one line of this sketch. '
            'Nothing was written.')


class TestSolveSnapshot:
    """What ``_solve_in_memory`` restores, and what it does not touch."""

    def test_set_value_restores_the_sketch(self):
        sketch, line = _length_sketch()
        arc = sketch.arc(
            sketch._points['A'], 0.5 * inch,
            10.0 * degree, 40.0 * degree, name='A1')
        before = _sketch_fingerprint(sketch)
        session = _session(sketch=sketch)
        session.start([line])
        session.press(HoverChoice())
        session.set_value('3')
        assert session.converged
        assert _sketch_fingerprint(sketch) == before
        assert arc.start_angle == before['arc_angles']['A1'][0]
        assert sketch._constraints is before['constraints_list']


def _sketch_fingerprint(sketch) -> dict:
    """Fields constrain() or solve() could disturb.

    Checked in ``_solve_in_memory`` and not written by either call, so
    they are not snapshotted there: arc ``start_angle`` / ``sweep_angle``,
    ellipse semi-axes and angle, curve ``_polyline_cache``, ``_entities``,
    the entity dicts, ``_counters``. ``degrees_of_freedom`` is computed.
    The warm-start cache is ``_SKETCH_CACHE`` on the solver module.
    Points, radii, ``_constraints``, and ``_system_status`` are restored.
    """
    arcs = {}
    for name, entity in (getattr(sketch, '_arcs', {}) or {}).items():
        arcs[name] = (entity.start_angle, entity.sweep_angle)
    return {
        'constraints_list': sketch._constraints,
        'constraints': tuple(sketch._constraints),
        'points': {
            name: (point._x_si, point._y_si)
            for name, point in sketch._points.items()
        },
        'radii': {
            (store, name): entity._radius_si
            for store in ('_circles', '_arcs')
            for name, entity in (getattr(sketch, store, {}) or {}).items()
        },
        'arc_angles': arcs,
        'counters': dict(sketch._counters),
        'entity_ids': tuple(id(entity) for entity in sketch._entities),
        'has_status': hasattr(sketch, '_system_status'),
        'status': getattr(sketch, '_system_status', None),
    }


class TestHoverRadius:
    """Hover radii in pixels, including splines."""

    def test_px_per_m_uses_the_finer_step(self):
        assert px_per_m_from_steps(0.002, 0.001) == 1000.0
        assert px_per_m_from_steps(0.001, 0.002) == 1000.0

    def test_point_boundary_is_eight_pixels(self):
        point = OverlayPoint('A', (1.0, 1.0))
        scale = 1000.0
        assert POINT_HIT_PX == 8.0
        near = overlay_hits([point], (1.0 + 7.9 / scale, 1.0), scale)
        far = overlay_hits([point], (1.0 + 8.1 / scale, 1.0), scale)
        assert choose_hover(near).hit.kind == 'point'
        assert choose_hover(far).hit is None

    def test_curve_boundary_is_five_pixels(self):
        line = _line('L1', (1.0, 1.0), (1.05, 1.0))
        scale = 1000.0
        assert CURVE_HIT_PX == 5.0
        near = overlay_hits([line], (1.02, 1.0 + 4.9 / scale), scale)
        far = overlay_hits([line], (1.02, 1.0 + 5.1 / scale), scale)
        assert choose_hover(near).hit.kind == 'line'
        assert choose_hover(far).hit is None

    def test_a_spline_with_samples_refuses(self):
        sketch = Sketch('s', UnitSystem('mm', 'degree'))
        sketch.curve_parametric(
            lambda t: 20.0 + 20.0 * t, lambda t: 30.0,
            (0.0, 1.0), n=4, name='S')
        found = nogo_entities(sketch)
        assert len(found) == 1
        assert found[0].kind == 'spline'
        assert found[0].samples
        hits = overlay_hits(found, (0.03, 0.03), 1000.0)
        assert choose_hover(hits).refusal == MSG_SPLINE

    def test_resolve_wait_is_immediate_only_when_the_last_solve_was_quick(self):
        assert resolve_wait_ms(10.0, 0.0) == 0.0
        assert resolve_wait_ms(80.0, 0.0) == 150.0
        assert resolve_wait_ms(80.0, 100.0) == 50.0
        assert resolve_wait_ms(80.0, 150.0) == 0.0


def _axis_line(degrees: float, name: str = 'L1'):
    rad = math.radians(degrees)
    return _line(name, (0.0, 0.0), (math.cos(rad), math.sin(rad)))


def _axis_src(x_mm: float, y_mm: float) -> str:
    return (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        "part = Part(name='plate')\n"
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        f'    B = sk.point({x_mm} * mm, {y_mm} * mm, name="B")\n'
        '    L1 = sk.line(A, B)\n'
        '    return sk\n'
    )


def _written_angle_token(text: str) -> str:
    """The magnitude the value box must match in a line+axis emit."""
    complement = re.search(
        r'90 \* \w+ - \((-?\d+(?:\.\d+)?) \* \w+\)', text)
    if complement:
        return complement.group(1)
    match = re.search(
        r'(?:== |^)(-?\d+(?:\.\d+)?) \* \w+', text)
    assert match, text
    return match.group(1)


def _eval_axis_expr(written: str) -> float:
    token = float(_written_angle_token(written))
    if '90 *' in written and ' - (' in written:
        return 90.0 - token
    return token


class TestLineAxisBoxMatchesWrite:
    """#2935. Line+axis box prefill is the angle that gets written."""

    # Below +X: the QA cursor that opened the box on 135 for a 45° line.
    _SUPPLEMENT = (0.04, -0.02)

    def _intent_and_write(self, degrees, axis_name, *, variant='q1'):
        line = _axis_line(degrees)
        intent = infer(
            [line, OverlayAxis(axis_name)], self._SUPPLEMENT, variant=variant)
        box = display_prefill(intent.shown_degrees, angle=True)
        parsed = parse_dimension_value(
            box, kind='angle', file_unit='mm', angle_unit='degree')
        written = commit_expression(parsed, intent, 'degree')
        return intent, box, written

    def _session_box_and_source(self, degrees, axis_name):
        rad = math.radians(degrees)
        line = _axis_line(degrees)
        session = SmartDimensionSession(
            _axis_src(40.0 * math.cos(rad), 40.0 * math.sin(rad)), _xy())
        session.start()
        session.press(
            HoverChoice(hit=HoverHit(line.key, 'line', 1.0, line)),
            (0.02, 0.02))
        axis = OverlayAxis(axis_name)
        session.press(
            HoverChoice(hit=HoverHit(axis.key, 'axis', 1.0, axis)),
            self._SUPPLEMENT)
        session.press(HoverChoice(), self._SUPPLEMENT)
        assert session.state == VALUE
        box = session.value_text
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        return box, edit.text

    def test_forty_five_x_box_equals_write(self):
        intent, box, written = self._intent_and_write(45.0, 'X')
        assert box == '45.0'
        assert written == '45.0 * degree'
        assert _written_angle_token(written) == box
        assert intent.shown_degrees == pytest.approx(45.0)

    def test_forty_five_y_box_equals_positive_write(self):
        intent, box, written = self._intent_and_write(45.0, 'Y')
        assert box == '45.0'
        assert written == '90 * degree - (45.0 * degree)'
        assert _written_angle_token(written) == box
        kernel = _eval_axis_expr(written)
        assert kernel == pytest.approx(45.0)
        assert kernel > 0.0
        assert intent.shown_degrees == pytest.approx(45.0)

    def test_thirty_x_and_y_box_equal_write(self):
        x_intent, x_box, x_written = self._intent_and_write(30.0, 'X')
        assert x_box == '30.0'
        assert x_written == '30.0 * degree'
        assert _written_angle_token(x_written) == x_box
        y_intent, y_box, y_written = self._intent_and_write(30.0, 'Y')
        assert y_box == '60.0'
        assert y_written == '90 * degree - (60.0 * degree)'
        assert _written_angle_token(y_written) == y_box
        assert _eval_axis_expr(y_written) == pytest.approx(30.0)
        assert _eval_axis_expr(y_written) > 0.0
        assert x_intent.shown_degrees == pytest.approx(30.0)
        assert y_intent.shown_degrees == pytest.approx(60.0)

    def test_one_twenty_x_and_y_box_equal_write(self):
        x_intent, x_box, x_written = self._intent_and_write(120.0, 'X')
        assert x_box == '120.0'
        assert x_written == '120.0 * degree'
        assert _written_angle_token(x_written) == x_box
        y_intent, y_box, y_written = self._intent_and_write(120.0, 'Y')
        assert y_box == '120.0'
        assert y_written == '120.0 * degree'
        assert _written_angle_token(y_written) == y_box
        assert _eval_axis_expr(y_written) == pytest.approx(120.0)
        assert _eval_axis_expr(y_written) > 0.0
        assert x_intent.shown_degrees == pytest.approx(120.0)
        assert y_intent.shown_degrees == pytest.approx(120.0)

    def test_session_prefill_equals_written_angle(self):
        for degrees, axis, expect_box in (
            (45.0, 'X', '45.0'),
            (45.0, 'Y', '45.0'),
            (30.0, 'X', '30.0'),
            (30.0, 'Y', '60.0'),
            (120.0, 'X', '120.0'),
            (120.0, 'Y', '120.0'),
        ):
            box, source = self._session_box_and_source(degrees, axis)
            assert box == expect_box, (degrees, axis)
            token = _written_angle_token(source)
            assert token == box, (degrees, axis, source)
            expr = source[source.index('==') + 3:].strip().rstrip(')')
            if axis == 'Y':
                assert _eval_axis_expr(expr) > 0.0


class TestS2cUxReview:
    """#2970. UX review items 5–7. No Qt. No ``QTest.qWait``."""

    def test_reference_preview_uses_grey_style_and_warning_badge(self):
        """Item 5 / U4. Over-define preview draws grey ``(`` + ⚠."""
        from kenforma.ui.sketch_dimension import (
            REFERENCE_RGBA, drawn_preview, preview_ink_rgba,
        )

        sk = Sketch('plate', UnitSystem('inch', 'degree'))
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L1')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        session = _session(sketch=sk)
        overlay = _line('L1', (0.0, 0.0), (0.0508, 0.0))
        session.start([overlay])
        session.press(HoverChoice())
        session.set_value('9')
        preview = session.preview_state()
        caption, ink = drawn_preview(preview)
        assert session._as_reference is True
        assert preview.reference is True
        assert preview.warning is True
        assert '(' in caption and '⚠' in caption
        assert ink == REFERENCE_RGBA
        assert ink[3] == 255
        assert preview_ink_rgba(preview) == ink

    def test_committed_reference_uses_inactive_ink_and_has_no_handles(self):
        """Item 6 / U3 / U4. Committed reference: driven ink, no drag."""
        from kenforma.ui.dimension_drag import DimensionBox
        from kenforma.ui.icon_ink import SUBTEXT0 as ICON_SUBTEXT0
        from kenforma.ui.sketch_dimension import (
            DRIVING_RGBA, GEOMETRY_RGBA, INACTIVE_RGB, REFERENCE_ALPHA,
            REFERENCE_RGBA, SELECTED_RGBA, SUBTEXT0,
            committed_ink_rgba, dimension_boxes, dimension_has_handles,
            draggable_dimension_boxes, drawn_dimension,
            ink_contrast_on_viewport, viewport_contrast_background,
        )
        from kenforma.ui.sketch_overlay import _SKETCH_RGBA

        from kenforma.ui.theme import contrast_ratio, current_theme
        theme = current_theme()
        assert SUBTEXT0 is ICON_SUBTEXT0
        assert INACTIVE_RGB == (166, 173, 200)
        assert REFERENCE_RGBA == _SKETCH_RGBA['driven']
        assert REFERENCE_RGBA == theme.rgba8('dimension_driven', REFERENCE_ALPHA)
        assert REFERENCE_ALPHA == 255
        assert SELECTED_RGBA == _SKETCH_RGBA['selected']
        assert DRIVING_RGBA == theme.rgba8('dimension_driving')
        assert DRIVING_RGBA[:3] != GEOMETRY_RGBA[:3]
        assert DRIVING_RGBA[:3] != REFERENCE_RGBA[:3]
        sky = viewport_contrast_background()
        assert sky == theme.gradient_top
        assert sky != '#11111b'
        assert ink_contrast_on_viewport(DRIVING_RGBA) >= 3.0
        assert ink_contrast_on_viewport(REFERENCE_RGBA) >= 3.0
        assert ink_contrast_on_viewport(DRIVING_RGBA, sky) >= 3.0
        assert ink_contrast_on_viewport(REFERENCE_RGBA, sky) >= 3.0
        viewport = theme.gradient_bottom
        driven_rgb = theme.rgb8('dimension_driven')
        weight = REFERENCE_ALPHA / 255.0
        blended = '#%02x%02x%02x' % tuple(
            round(weight * c + (1.0 - weight) * int(viewport[i:i + 2], 16))
            for c, i in zip(driven_rgb, (1, 3, 5))
        )
        assert contrast_ratio(blended, viewport) >= 3.0
        assert contrast_ratio(theme.dimension_driving, viewport) >= 3.0
        sk = Sketch('plate', UnitSystem('mm', 'degree'))
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(50.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L1')
        sk.constrain(sk.length(line, reference=True) == 50.0 * mm)
        boxes = dimension_boxes(sk)
        assert len(boxes) == 1
        box = boxes[0]
        caption, ink = drawn_dimension(box)
        assert box.reference is True
        assert box.warning is False
        assert '(' in caption and '⚠' not in caption
        assert ink == REFERENCE_RGBA
        assert dimension_has_handles(box) is False
        assert committed_ink_rgba(box) == REFERENCE_RGBA
        assert draggable_dimension_boxes(boxes) == []
        driving = DimensionBox(
            index=0, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
            text_pos=(25.0, 8.0), length_mm=50.0, drawn_mm=50.0,
        )
        assert dimension_has_handles(driving) is True
        assert committed_ink_rgba(driving) == DRIVING_RGBA
        assert len(draggable_dimension_boxes([driving, box])) == 1

    def test_alt_r_reference_preview_has_no_warning_badge(self):
        """B2 / U4. A deliberate Alt+R reference is grey parentheses, no ⚠."""
        from kenforma.ui.sketch_dimension import drawn_preview

        sketch, line = _length_sketch()
        session = _session(sketch=sketch)
        session.start([line])
        session.press(HoverChoice())
        assert session._as_reference is False
        assert session.alt_r() is True
        assert session.notice == MSG_DELIBERATE_REFERENCE
        assert session.hint == MSG_DELIBERATE_REFERENCE
        assert session.notice != MSG_REFERENCE
        preview = session.preview_state()
        caption, ink = drawn_preview(preview)
        assert preview.reference is True
        assert preview.warning is False
        assert '(' in caption
        assert '⚠' not in caption
        assert ink[3] == 255
        from kenforma.ui.theme import current_theme
        assert ink[:3] == current_theme().rgb8('dimension_driven')

    def test_redundant_dimension_chip_reads_and_selects(self):
        """U1. Over-defined stays primary; count is secondary."""
        from kenforma.solver import entity_dof
        from kenforma.solver.config import (
            ConstraintSystemStatus, EntityDof, EntityDofFinding,
            EntityDofReport,
        )
        from kenforma.ui.sketch_status import (
            chip_label_color_key, chip_paint_from_report, chip_paint_text,
            redundant_dimension_chip_text, report_chip_secondary,
            report_chip_text,
        )

        assert redundant_dimension_chip_text(1) == '1 redundant'
        assert redundant_dimension_chip_text(2) == '2 redundant'
        two = EntityDofReport(
            by_id={'L': EntityDof(0, ConstraintSystemStatus.OVERCONSTRAINED)},
            total_dof=0,
            status=ConstraintSystemStatus.OVERCONSTRAINED,
            findings=(
                EntityDofFinding('redundant', 'length(L1)'),
                EntityDofFinding('redundant', 'length(L2)'),
            ),
        )
        assert report_chip_text(two) == 'Over-defined'
        assert report_chip_secondary(two) == '2 redundant'
        assert chip_paint_from_report(two) == (
            'Over-defined ⚠ · 2 redundant')
        assert chip_label_color_key('Over-defined') == 'conflict'
        assert chip_label_color_key(chip_paint_from_report(two)) == 'conflict'
        mixed = EntityDofReport(
            by_id={'L': EntityDof(0, ConstraintSystemStatus.OVERCONSTRAINED)},
            total_dof=0,
            status=ConstraintSystemStatus.OVERCONSTRAINED,
            findings=(
                EntityDofFinding('redundant', 'coincident(A,B)'),
                EntityDofFinding('redundant', 'length(L1)'),
            ),
        )
        assert report_chip_text(mixed) == 'Over-defined'
        assert report_chip_secondary(mixed) == '2 redundant'

        sk = Sketch('plate', UnitSystem('inch', 'degree'))
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L1')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.length(line) == 2.0 * inch,
        )
        report = entity_dof(sk)
        assert report_chip_text(report) == 'Over-defined'
        assert report_chip_secondary(report) == '1 redundant'
        assert chip_paint_from_report(report) == (
            'Over-defined ⚠ · 1 redundant')
        assert chip_paint_text('Over-defined') == 'Over-defined ⚠'

    def test_subtext0_is_editor_subtext(self):
        """N2. ``SUBTEXT0`` is the editor subtext token (no Qsci required)."""
        from kenforma.ui.icon_ink import SUBTEXT0 as EDITOR_SUBTEXT
        from kenforma.ui.sketch_dimension import SUBTEXT0

        assert SUBTEXT0 == EDITOR_SUBTEXT
        source = (
            Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'editor.py'
        ).read_text(encoding='utf-8')
        assert 'from kenforma.ui.icon_ink import SUBTEXT0' in source
        assert '_SUBTEXT  = QColor(SUBTEXT0)' in source

    def test_solver_named_redundant_box_draws_warning(self):
        """U2 / U4. The box K6 names draws ⚠; the other length does not."""
        from kenforma.solver import entity_dof
        from kenforma.ui.sketch_dimension import dimension_boxes, drawn_dimension

        _source, sketch = _two_length_source()
        report = entity_dof(sketch)
        boxes = dimension_boxes(sketch)
        assert all(box.warning is False for box in boxes)
        boxes = dimension_boxes(sketch, findings=report.findings)
        assert len(boxes) == 2
        warned = [box for box in boxes if box.warning]
        assert len(warned) == 1
        caption, _ink = drawn_dimension(warned[0])
        assert '⚠' in caption
        clean = [box for box in boxes if not box.warning]
        assert clean
        assert '⚠' not in drawn_dimension(clean[0])[0]

    def test_redundant_chip_with_unmatched_origin_selects_nothing(self):
        """B1 / QA. No origin match: click selects nothing, not dim@0."""
        from kenforma.sketch._base import ConstraintOrigin
        from kenforma.solver.config import (
            ConstraintSystemStatus, EntityDof, EntityDofFinding,
            EntityDofReport,
        )

        sk = Sketch('plate', UnitSystem('inch', 'degree'))
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L1')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.length(line) == 2.0 * inch,
        )
        missing = ConstraintOrigin(
            file='<unsaved>', line=99, column=0, call_index=0,
            end_line=99, end_column=8,
            span_digest='ab' * 32,
        )
        report = EntityDofReport(
            by_id={'L': EntityDof(0, ConstraintSystemStatus.OVERCONSTRAINED)},
            total_dof=0,
            status=ConstraintSystemStatus.OVERCONSTRAINED,
            findings=(EntityDofFinding(
                'redundant', 'length(L1)', origin=missing),),
        )
        session = _dof_session()
        session.bind_sketch(sk)
        assert session.accept_report(report, session.generation) is True
        assert session.chip_text() == 'Over-defined'
        assert session.chip_secondary() == '1 redundant'
        session.click_chip()
        assert session.selected_dimension is None

    def test_redundant_chip_selects_the_second_length_by_origin(self):
        """B1. The selected key is that constraint's own box, not dim@0."""
        from kenforma.ui.sketch_dimension import dimension_boxes

        source, sketch = _two_length_source()
        boxes = dimension_boxes(sketch)
        assert len(boxes) == 2
        extra = boxes[-1]
        session = _dof_session()
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        assert session.chip_secondary() == '1 redundant'
        assert session.chip_paint() == (
            'Over-defined ⚠ · 1 redundant')
        session.click_chip(source)
        selected = session.selected_dimension
        assert selected is not None
        assert selected.key == f'dim@{extra.index}'
        assert selected.key != 'dim@0'
        assert selected.index == extra.index


def _dof_session(**kw):
    """#3073: frozen clock so the 200 ms automatic budget cannot fire.

    ``flush`` of an automatic request stops when the session clock
    passes ``AUTOMATIC_DIAGNOSIS_BUDGET_S``. A loaded runner can
    spend more than 200 ms in ``entity_dof``; the chip then stays
    ``DOF pending`` for good. Polling cannot recover that. A frozen
    clock (the #2868 helper) lets diagnosis finish. The product
    budget is unchanged.
    """
    from kenforma.ui.sketch_dof import DofSession

    kw.setdefault('clock', lambda: 0.0)
    return DofSession(**kw)


def _two_length_source():
    from kenforma.units import execute_kenforma_source

    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane, name="profile")\n'
        'def profile(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    return sk\n'
        'profile()\n'
    )
    namespace = execute_kenforma_source(source, filename='two_len.kenforma')
    sketch = namespace['part'].get_feature('profile').params['sketch']
    return source, sketch


def test_smart_dimension_after_fillet_skips_live_remnant_names():
    """#3176: dimension after a fillet commit; live remnant names stay unique."""
    from kenforma.runner import KenformaRunner
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from tests.test_ui_sketch_corner import HV, _named

    l1, l2 = _named(OverlayLine, 'L1', HV), _named(OverlayLine, 'L2', HV)
    fillet = commit_corner(
        HV, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    sketch = execute_kenforma_source(fillet.text)['profile']()
    line = _named(OverlayLine, 'L3', fillet.text)
    session = SmartDimensionSession(fillet.text, _xy(), sketch)
    session.start([line])
    session.press(HoverChoice())
    session.set_value('40')
    edit = session.commit()
    assert not isinstance(edit, Refusal), edit
    assert 'sk.constrain(sk.length(L3) == 40 * mm)' in edit.text
    live = execute_kenforma_source(edit.text)['profile']()
    assert 'P0' in live._points and 'L5' in live._lines
    assert len(live._points) == len(set(live._points))
    assert len(live._lines) == len(set(live._lines))
    result = KenformaRunner().run_source(edit.text)
    assert result.success and not result.errors
