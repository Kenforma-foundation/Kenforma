"""
Writing overlay constraints into the .kenforma source.

The viewport is an editor for the file, so the test of a gesture is
what the file says afterwards. Pure Python — no Qt, no OpenCASCADE,
no new solver. Residuals already live in the kernel (#532 / #535 /
#541 / #551 / #555); construction unwraps through ``_geom``.
"""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path
from types import SimpleNamespace

from kenforma.geometry.face_frame import FaceFrame
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    CONSTRAINT_KINDS, HIT_M, KIND_COINCIDENT, KIND_COLLINEAR,
    KIND_CONCENTRIC, KIND_DISTANCE, KIND_EQUAL, KIND_FIX,
    KIND_HORIZONTAL, KIND_MIDPOINT, KIND_PARALLEL, KIND_PERPENDICULAR,
    KIND_SYMMETRIC, KIND_TANGENT, KIND_VERTICAL,
    ConstraintSession, OverlayCircle, OverlayLine, OverlayPoint,
    _need_refusal, _pick_hint, _unnamed_end_refusal, _wrong_kind_message,
    apply_constraint, attach_sketch_geometry, hit_entity, hit_line,
    is_overlay_origin, needed_count, offered_kinds, overlay_entities,
    overlay_lines, overlay_origin_point, prompt_for, select_line, take_for,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, apply_arc, apply_circle, apply_line, apply_slot, apply_stroke,
)
from kenforma.ui.sketch_draw import SketchStroke
from kenforma.ui.sketch_on_plane import (
    place_on_identifier, place_on_offset, place_on_standard,
)


PART = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''

NAMED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 0.5 * inch, name='C')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    return sk
'''

CONSTRUCTION = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.2 * inch, name='B')
    L1 = sk.line(A, B)
    CL = sk.construction(L1)
    return sk
'''

CIRCLES = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.25 * inch)
    return sk
'''

CIRCLE_ARC = '''\
from kenforma.units import degree, inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    A1 = sk.arc(P, 0.25 * inch, 0.0 * degree, 180.0 * degree)
    return sk
'''

EQUAL_RADIUS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.25 * inch)
    sk.constrain(
        sk.fixed_point(O),
        sk.fixed_point(P),
        sk.radius(C1) == 0.5 * inch,
    )
    return sk
'''

DIMENSIONED_RADII = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.25 * inch)
    sk.constrain(
        sk.radius(C1) == 0.5 * inch,
        sk.radius(C2) == 0.25 * inch,
    )
    return sk
'''

EQUAL_DIMENSIONED_RADII = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    C2 = sk.circle(P, 0.5 * inch)
    sk.constrain(
        sk.radius(C1) == 0.5 * inch,
        sk.radius(C2) == 0.5 * inch,
    )
    return sk
'''

POINTS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    M = sk.point(0.4 * inch, 0.2 * inch, name='M')
    L1 = sk.line(A, B)
    return sk
'''

SYMMETRIC = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.2 * inch, name='A')
    B = sk.point(1.0 * inch, 0.2 * inch, name='B')
    O = sk.point(0.5 * inch, 0.0 * inch, name='O')
    T = sk.point(0.5 * inch, 0.4 * inch, name='T')
    AXIS = sk.line(O, T)
    return sk
'''

CONSTRUCTION_POINT = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    CL = sk.construction(B)
    return sk
'''

CONSTRUCTION_CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    P = sk.point(2.0 * inch, 0.0 * inch, name='P')
    C1 = sk.circle(O, 0.5 * inch)
    RAW = sk.circle(P, 0.25 * inch)
    CL = sk.construction(RAW)
    return sk
'''

LINE_CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(6.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    O = sk.point(3.0 * inch, 2.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.fixed_point(B),
        sk.radius(C1) == 1.0 * inch,
    )
    return sk
'''

LINE_ARC = '''\
from kenforma.units import degree, inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(6.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    O = sk.point(3.0 * inch, 2.0 * inch, name='O')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 180.0 * degree)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _lines(source=NAMED, placed=None):
    placed = placed if placed is not None else _xy()
    got = overlay_lines(source, placed)
    assert isinstance(got, list), got
    return got


def _apply(source, kind, selected, placed=None):
    placed = placed if placed is not None else _xy()
    got = apply_constraint(source, placed, kind, selected)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


# ── What a selection can write ────────────────────────────────────────────────

class TestOfferedKinds:

    def test_nothing_offers_nothing(self):
        assert offered_kinds(()) == ()

    def test_one_line_offers_horizontal_vertical_and_fix(self):
        line = OverlayLine('L1', 'A', 'B')
        assert offered_kinds((line,)) == (
            KIND_HORIZONTAL, KIND_VERTICAL, KIND_FIX)

    def test_two_lines_offer_the_five_line_kinds(self):
        a = OverlayLine('L1', 'A', 'B')
        b = OverlayLine('L2', 'B', 'C')
        assert offered_kinds((a, b)) == (
            KIND_HORIZONTAL, KIND_VERTICAL, KIND_EQUAL,
            KIND_PARALLEL, KIND_PERPENDICULAR, KIND_COLLINEAR,
            KIND_FIX,
        )

    def test_one_circle_offers_fix(self):
        assert offered_kinds((OverlayCircle('C1', 'O'),)) == (KIND_FIX,)
        assert offered_kinds((OverlayCircle('A1', 'O', kind='arc'),)) == (
            KIND_FIX,)

    def test_two_points_offer_fix_coincident_and_distance(self):
        a = OverlayPoint('A')
        b = OverlayPoint('B')
        assert offered_kinds((a, b)) == (
            KIND_FIX, KIND_COINCIDENT, KIND_DISTANCE,
        )

    def test_one_point_offers_fix(self):
        assert offered_kinds((OverlayPoint('P1'),)) == (KIND_FIX,)

    def test_origin_alone_does_not_offer_fix(self):
        origin = overlay_origin_point()
        assert is_overlay_origin(origin)
        assert KIND_FIX not in offered_kinds((origin,))

    def test_origin_and_a_point_offer_coincident(self):
        origin = overlay_origin_point()
        point = OverlayPoint('A', uv=(0.01, 0.02))
        kinds = offered_kinds((point, origin))
        assert KIND_COINCIDENT in kinds
        assert KIND_DISTANCE in kinds
        assert KIND_FIX in kinds

    def test_a_point_and_a_line_offer_midpoint(self):
        point = OverlayPoint('M')
        line = OverlayLine('L1', 'A', 'B')
        assert KIND_MIDPOINT in offered_kinds((point, line))
        assert KIND_HORIZONTAL in offered_kinds((point, line))

    def test_two_points_and_a_line_offer_symmetric(self):
        a = OverlayPoint('A')
        b = OverlayPoint('B')
        line = OverlayLine('AXIS', 'O', 'T')
        assert KIND_SYMMETRIC in offered_kinds((a, b, line))
        assert take_for(KIND_SYMMETRIC, (a, b, line)) == (a, b, line)

    def test_two_circles_offer_concentric(self):
        a = OverlayCircle('C1', 'O')
        b = OverlayCircle('C2', 'P')
        assert offered_kinds((a, b)) == (
            KIND_FIX, KIND_CONCENTRIC, KIND_EQUAL)

    def test_one_line_and_one_circle_offer_tangent(self):
        line = OverlayLine('L1', 'A', 'B')
        circle = OverlayCircle('C1', 'O')
        arc = OverlayCircle('A1', 'O', kind='arc')
        assert KIND_TANGENT in offered_kinds((line, circle))
        assert KIND_TANGENT in offered_kinds((circle, line))
        assert KIND_TANGENT in offered_kinds((line, arc))
        assert KIND_TANGENT not in offered_kinds((
            OverlayLine('L1', 'A', 'B'), OverlayLine('L2', 'B', 'C')))
        assert KIND_TANGENT not in offered_kinds((
            OverlayCircle('C1', 'O'), OverlayCircle('C2', 'P')))

    def test_needed_count_matches_the_kind(self):
        assert needed_count(KIND_HORIZONTAL) == 1
        assert needed_count(KIND_VERTICAL) == 1
        assert needed_count(KIND_EQUAL) == 2
        assert needed_count(KIND_PARALLEL) == 2
        assert needed_count(KIND_PERPENDICULAR) == 2
        assert needed_count(KIND_MIDPOINT) == 2
        assert needed_count(KIND_COINCIDENT) == 2
        assert needed_count(KIND_CONCENTRIC) == 2
        assert needed_count(KIND_TANGENT) == 2
        assert needed_count(KIND_SYMMETRIC) == 3
        assert needed_count(KIND_DISTANCE) == 2
        assert needed_count(KIND_COLLINEAR) == 2
        assert needed_count(KIND_FIX) == 1
        assert set(CONSTRAINT_KINDS) == {
            KIND_HORIZONTAL, KIND_VERTICAL, KIND_EQUAL,
            KIND_PARALLEL, KIND_PERPENDICULAR, KIND_MIDPOINT,
            KIND_COINCIDENT, KIND_CONCENTRIC, KIND_TANGENT,
            KIND_SYMMETRIC, KIND_DISTANCE, KIND_COLLINEAR, KIND_FIX,
        }


# ── Reading lines off the sitting sketch ──────────────────────────────────────

class TestOverlayLines:

    def test_named_lines_keep_their_names(self):
        lines = _lines()
        names = [line.name for line in lines]
        assert names == ['L1', 'L2']
        assert lines[0].start_name == 'A'
        assert lines[0].end_name == 'B'
        assert lines[0].start_uv == (0.0, 0.0)
        assert abs(lines[0].end_uv[0] - 0.0254) < 1e-9
        assert lines[0].end_uv[1] == 0.0

    def test_a_bare_overlay_line_has_no_name_yet(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.02, 0.0))
        assert isinstance(first, SourceEdit)
        lines = _lines(first.text)
        assert len(lines) == 1
        assert lines[0].name == ''
        assert lines[0].start_name == 'A'
        assert lines[0].end_name == 'B'

    def test_a_construction_wrapper_is_also_selectable(self):
        lines = _lines(CONSTRUCTION)
        names = [line.write_name for line in lines]
        assert 'L1' in names
        assert 'CL' in names

    def test_xz_reads_the_xz_block(self):
        source = NAMED.replace('part.XY_plane', 'part.XZ_plane')
        lines = _lines(source, place_on_standard('xz'))
        assert [line.name for line in lines] == ['L1', 'L2']

    def test_an_empty_plane_is_refused(self):
        got = overlay_lines(PART, _xy())
        assert isinstance(got, Refusal)
        assert 'sketch' in got.message.lower() or 'geometry' in got.message.lower()

    def test_named_points_and_circles_are_readable(self):
        entities = overlay_entities(CIRCLES, _xy())
        assert isinstance(entities, list), entities
        names = {item.write_name for item in entities}
        assert {'O', 'P', 'C1', 'C2'} <= names
        circles = [item for item in entities if isinstance(item, OverlayCircle)]
        assert [c.write_name for c in circles] == ['C1', 'C2']
        assert circles[0].center_name == 'O'
        assert abs(circles[0].radius - 0.0127) < 1e-9

    def test_source_that_does_not_parse_is_refused(self):
        got = overlay_lines('def (:\n', _xy())
        assert isinstance(got, Refusal)


# ── Hit-test ──────────────────────────────────────────────────────────────────

class TestHitLine:

    def test_a_click_on_the_segment_hits(self):
        lines = _lines()
        mid = (
            (lines[0].start_uv[0] + lines[0].end_uv[0]) / 2.0,
            (lines[0].start_uv[1] + lines[0].end_uv[1]) / 2.0,
        )
        assert hit_line(mid, lines).name == 'L1'

    def test_a_click_far_away_misses(self):
        lines = _lines()
        assert hit_line((1.0, 1.0), lines) is None

    def test_tolerance_is_three_millimetres(self):
        assert HIT_M == 0.003
        line = OverlayLine(
            'L1', 'A', 'B', start_uv=(0.0, 0.0), end_uv=(0.02, 0.0))
        assert hit_line((0.01, 0.0029), (line,)) is line
        assert hit_line((0.01, 0.004), (line,)) is None

    def test_select_replaces_unless_additive(self):
        a = OverlayLine('L1', 'A', 'B')
        b = OverlayLine('L2', 'B', 'C')
        assert select_line((), a) == (a,)
        assert select_line((a,), b) == (b,)
        assert select_line((a,), b, additive=True) == (a, b)
        assert select_line((a, b), a, additive=True) == (b,)


# ── The session ───────────────────────────────────────────────────────────────

class TestConstraintSession:

    def test_horizontal_is_ready_after_one_line(self):
        session = ConstraintSession(KIND_HORIZONTAL)
        line = OverlayLine('L1', 'A', 'B')
        assert session.pick(line) is line
        assert session.ready
        assert session.picks == (line,)

    def test_equal_waits_for_the_second_line(self):
        session = ConstraintSession(KIND_EQUAL)
        a = OverlayLine('L1', 'A', 'B')
        b = OverlayLine('L2', 'B', 'C')
        assert session.ready is False
        session.pick(a)
        assert session.ready is False
        assert 'second' in prompt_for(KIND_EQUAL, 1).lower()
        session.pick(b)
        assert session.ready
        assert session.picks == (a, b)

    def test_the_same_line_twice_is_refused(self):
        session = ConstraintSession(KIND_PARALLEL)
        line = OverlayLine('L1', 'A', 'B')
        session.pick(line)
        got = session.pick(line)
        assert isinstance(got, Refusal)
        assert session.ready is False

    def test_a_circle_is_refused(self):
        session = ConstraintSession(KIND_HORIZONTAL)
        got = session.pick(object())
        assert isinstance(got, Refusal)
        got = session.pick(OverlayCircle('C1', 'O'))
        assert isinstance(got, Refusal)
        assert 'circle' in got.message.lower() or 'horizontal' in got.message.lower()

    def test_coincident_waits_for_the_second_point(self):
        session = ConstraintSession(KIND_COINCIDENT)
        a = OverlayPoint('A')
        b = OverlayPoint('B')
        assert session.ready is False
        session.pick(a)
        assert session.ready is False
        assert 'second' in prompt_for(KIND_COINCIDENT, 1).lower()
        session.pick(b)
        assert session.ready
        assert session.picks == (a, b)

    def test_midpoint_takes_a_point_and_a_line_in_either_order(self):
        session = ConstraintSession(KIND_MIDPOINT)
        point = OverlayPoint('M')
        line = OverlayLine('L1', 'A', 'B')
        session.pick(line)
        assert session.ready is False
        session.pick(point)
        assert session.ready
        assert take_for(KIND_MIDPOINT, session.picks) == (point, line)

    def test_symmetric_needs_two_points_and_a_line(self):
        session = ConstraintSession(KIND_SYMMETRIC)
        a = OverlayPoint('A')
        b = OverlayPoint('B')
        axis = OverlayLine('AXIS', 'O', 'T')
        session.pick(a)
        session.pick(b)
        assert session.ready is False
        session.pick(axis)
        assert session.ready
        assert take_for(KIND_SYMMETRIC, session.picks) == (a, b, axis)

    def test_a_line_is_refused_for_coincident(self):
        session = ConstraintSession(KIND_COINCIDENT)
        got = session.pick(OverlayLine('L1', 'A', 'B'))
        assert isinstance(got, Refusal)

    def test_cancel_drops_the_picks(self):
        session = ConstraintSession(KIND_EQUAL)
        session.pick(OverlayLine('L1', 'A', 'B'))
        assert session.cancel() is True
        assert session.picks == ()
        assert session.cancel() is False


# ── The write ─────────────────────────────────────────────────────────────────

class TestANamedLineWrites:

    def test_horizontal_lands_in_the_sitting_block(self):
        lines = _lines()
        got = _apply(NAMED, KIND_HORIZONTAL, (lines[0],))
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.constrain(sk.horizontal(L1))' in block
        assert 'plane_from_face' not in got.text
        assert 'horizontal' in got.summary

    def test_vertical_uses_the_bound_name(self):
        lines = _lines()
        got = _apply(NAMED, KIND_VERTICAL, (lines[1],))
        assert 'sk.constrain(sk.vertical(L2))' in got.text

    def test_equal_takes_two_lines(self):
        lines = _lines()
        got = _apply(NAMED, KIND_EQUAL, lines)
        assert 'sk.constrain(sk.equal(L1, L2))' in got.text

    def test_parallel_and_perp_take_two_lines(self):
        lines = _lines()
        par = _apply(NAMED, KIND_PARALLEL, lines)
        assert 'sk.constrain(sk.parallel(L1, L2))' in par.text
        perp = _apply(NAMED, KIND_PERPENDICULAR, lines)
        assert 'sk.constrain(sk.perpendicular(L1, L2))' in perp.text

    def test_a_second_constraint_appends(self):
        lines = _lines()
        first = _apply(NAMED, KIND_HORIZONTAL, (lines[0],))
        second = _apply(first.text, KIND_VERTICAL, (lines[1],))
        assert second.text.count('sk.constrain(') == 2
        assert 'sk.horizontal(L1)' in second.text
        assert 'sk.vertical(L2)' in second.text


class TestAnUnnamedOverlayLineIsBound:

    def test_a_bare_line_becomes_l1_then_horizontal(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.02, 0.0))
        assert isinstance(first, SourceEdit)
        lines = _lines(first.text)
        got = _apply(first.text, KIND_HORIZONTAL, lines)
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'L0 = sk.line(A, B)' in block
        assert 'sk.constrain(sk.horizontal(L0))' in block
        assert block.count('sk.line(') == 1

    def test_a_second_bare_line_becomes_l2(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.02, 0.0))
        second = apply_line(first.text, _xy(), (0.0, 0.01), (0.02, 0.01))
        assert isinstance(second, SourceEdit)
        lines = _lines(second.text)
        got = _apply(second.text, KIND_EQUAL, lines)
        assert 'L0 = sk.line(' in got.text
        assert 'L1 = sk.line(' in got.text
        assert 'sk.constrain(sk.equal(L0, L1))' in got.text


class TestConstructionUnwrapsInTheKernel:

    def test_selecting_the_wrapper_writes_that_name(self):
        lines = _lines(CONSTRUCTION)
        wrapper = next(line for line in lines if line.write_name == 'CL')
        got = _apply(CONSTRUCTION, KIND_HORIZONTAL, (wrapper,))
        assert 'sk.constrain(sk.horizontal(CL))' in got.text
        assert 'sk.horizontal(L1)' not in got.text

    def test_selecting_the_underlying_line_writes_the_line(self):
        lines = _lines(CONSTRUCTION)
        raw = next(line for line in lines if line.name == 'L1')
        got = _apply(CONSTRUCTION, KIND_HORIZONTAL, (raw,))
        assert 'sk.constrain(sk.horizontal(L1))' in got.text


class TestThePickedPlane:

    def test_xz_stays_on_xz(self):
        source = NAMED.replace('part.XY_plane', 'part.XZ_plane')
        placed = place_on_standard('xz')
        lines = _lines(source, placed)
        got = _apply(source, KIND_HORIZONTAL, (lines[0],), placed)
        assert '@part.sketch(part.XZ_plane)' in got.text
        assert 'plane_from_face' not in got.text
        assert 'sk.constrain(sk.horizontal(L1))' in got.text

    def test_an_offset_stays_an_offset(self):
        first = apply_line(
            PART, place_on_offset('xy', 0.00635), (0.0, 0.0), (0.02, 0.0))
        assert isinstance(first, SourceEdit)
        placed = place_on_offset('xy', 0.00635)
        lines = _lines(first.text, placed)
        got = _apply(first.text, KIND_VERTICAL, lines, placed)
        assert 'offset_plane' in got.text
        assert 'part.XY_plane' in got.text
        assert 'plane_from_face' not in got.text
        assert 'sk.constrain(sk.vertical(L0))' in got.text


def _face(monkeypatch, identifier='Boss.top'):
    from kenforma.geometry import face_frame as ff

    top = FaceFrame('plane', (0.0, 0.0, 0.00635), normal=(0.0, 0.0, 1.0))
    monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: top)
    return place_on_identifier(identifier, object())


class TestANamedFaceWrites:

    def test_a_constraint_stays_on_the_face_block(self, monkeypatch):
        placed = _face(monkeypatch, 'Boss.top')
        first = apply_line(PART, placed, (0.0, 0.0), (0.01, 0.0))
        assert isinstance(first, SourceEdit)
        lines = _lines(first.text, placed)
        got = apply_constraint(first.text, placed, KIND_HORIZONTAL, lines)
        assert isinstance(got, SourceEdit), got
        assert "@part.sketch(part.plane_from_face('Boss.top'))" in got.text
        start = got.text.index("part.plane_from_face('Boss.top')")
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.constrain(sk.horizontal(L0))' in block
        assert '@part.sketch(part.XY_plane)' not in got.text


class TestACylinderDoesNotWrite:

    def test_a_cylinder_is_not_a_sketch_plane(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_constraint(
            NAMED, placed, KIND_HORIZONTAL,
            (OverlayLine('L1', 'A', 'B'),))
        assert isinstance(got, Refusal)
        assert 'sk.constrain' not in getattr(got, 'text', '')
        assert 'cylinder' in str(got).lower() or 'axis' in str(got).lower() \
            or 'plane' in str(got).lower()


class TestRefusals:

    def test_equal_with_one_line_is_refused(self):
        lines = _lines()
        got = apply_constraint(NAMED, _xy(), KIND_EQUAL, (lines[0],))
        assert isinstance(got, Refusal)
        assert 'two' in got.message.lower()

    def test_horizontal_with_nothing_is_refused(self):
        got = apply_constraint(NAMED, _xy(), KIND_HORIZONTAL, ())
        assert isinstance(got, Refusal)

    def test_an_unknown_kind_is_refused(self):
        lines = _lines()
        got = apply_constraint(NAMED, _xy(), 'on_curve', (lines[0],))
        assert isinstance(got, Refusal)

    def test_source_that_does_not_parse_is_refused(self):
        got = apply_constraint(
            'def (:\n', _xy(), KIND_HORIZONTAL,
            (OverlayLine('L1', 'A', 'B'),))
        assert isinstance(got, Refusal)

    def test_no_part_is_refused(self):
        got = apply_constraint(
            'x = 1\n', _xy(), KIND_HORIZONTAL,
            (OverlayLine('L1', 'A', 'B'),))
        assert isinstance(got, Refusal)

    def test_a_rectangle_stroke_is_still_four_lines(self):
        """Corner Rectangle is still a line loop, now named for H/V."""
        got = apply_stroke(
            PART, _xy(), SketchStroke('rectangle', (0.0, 0.0), (0.02, 0.01)))
        assert isinstance(got, SourceEdit)
        lines = _lines(got.text)
        assert len(lines) == 4
        assert [line.name for line in lines] == ['L1', 'L2', 'L3', 'L4']
        assert 'sk.constrain(sk.horizontal(L1), sk.horizontal(L3), ' \
               'sk.vertical(L2), sk.vertical(L4))' in got.text

    def test_a_slot_stroke_is_still_two_lines(self):
        """#552 slot sides are overlay lines this can constrain."""
        got = apply_slot(PART, _xy(), (0.0, 0.0), (0.02, 0.0), 0.005)
        assert isinstance(got, SourceEdit)
        lines = _lines(got.text)
        assert len(lines) == 2
        equal = _apply(got.text, KIND_EQUAL, lines)
        assert 'sk.constrain(sk.equal(L1, L2))' in equal.text
        assert equal.text.count('sk.line(') == 2
        assert equal.text.count('sk.arc(') == 2


class TestAttachLiveGeometry:

    def test_a_named_constant_picks_up_uv_from_the_sketch(self):
        line = OverlayLine('L1', 'A', 'B', start_uv=None, end_uv=None)

        class _Pt:
            def __init__(self, x, y, name):
                self.x, self.y, self.name = x, y, name

        class _Ln:
            def __init__(self):
                self.name = 'L1'
                self.start = _Pt(0.0, 0.0, 'A')
                self.end = _Pt(0.0254, 0.0, 'B')

        class _Sk:
            _lines = {'L1': _Ln()}
            _constructions = {}

        filled = attach_sketch_geometry((line,), _Sk())
        assert filled[0].start_uv == (0.0, 0.0)
        assert filled[0].end_uv == (0.0254, 0.0)
        assert filled[0].name == 'L1'


# ── Remaining kinds ───────────────────────────────────────────────────────────

class TestRemainingKindsWrite:

    def test_coincident_takes_two_points(self):
        entities = overlay_entities(POINTS, _xy())
        points = [item for item in entities if isinstance(item, OverlayPoint)]
        a = next(p for p in points if p.name == 'A')
        b = next(p for p in points if p.name == 'B')
        got = _apply(POINTS, KIND_COINCIDENT, (a, b))
        assert 'sk.constrain(sk.coincident(A, B))' in got.text
        assert 'coincident' in got.summary

    def test_midpoint_takes_a_point_and_a_line(self):
        entities = overlay_entities(POINTS, _xy())
        point = next(item for item in entities
                     if isinstance(item, OverlayPoint) and item.name == 'M')
        line = next(item for item in entities
                    if isinstance(item, OverlayLine) and item.name == 'L1')
        got = _apply(POINTS, KIND_MIDPOINT, (point, line))
        assert 'sk.constrain(sk.midpoint(M, L1))' in got.text
        assert 'midpoint' in got.summary

    def test_midpoint_reorders_a_line_then_a_point(self):
        entities = overlay_entities(POINTS, _xy())
        point = next(item for item in entities
                     if isinstance(item, OverlayPoint) and item.name == 'M')
        line = next(item for item in entities if isinstance(item, OverlayLine))
        got = _apply(POINTS, KIND_MIDPOINT, (line, point))
        assert 'sk.constrain(sk.midpoint(M, L1))' in got.text

    def test_concentric_takes_two_circles(self):
        entities = overlay_entities(CIRCLES, _xy())
        circles = [item for item in entities if isinstance(item, OverlayCircle)]
        got = _apply(CIRCLES, KIND_CONCENTRIC, circles)
        assert 'sk.constrain(sk.concentric(C1, C2))' in got.text

    def test_symmetric_takes_two_points_and_a_line(self):
        entities = overlay_entities(SYMMETRIC, _xy())
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        b = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'B')
        axis = next(item for item in entities if isinstance(item, OverlayLine))
        got = _apply(SYMMETRIC, KIND_SYMMETRIC, (a, b, axis))
        assert 'sk.constrain(sk.symmetric(A, B, about=AXIS))' in got.text
        assert 'symmetric' in got.summary

    def test_distance_writes_the_current_span(self):
        entities = overlay_entities(POINTS, _xy())
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        b = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'B')
        got = _apply(POINTS, KIND_DISTANCE, (a, b))
        assert 'sk.constrain(sk.distance(A, B) == 1.0 * inch)' in got.text
        assert 'distance' in got.summary

    def test_a_bare_circle_is_bound_then_concentric(self):
        first = apply_circle(PART, _xy(), (0.0, 0.0), 0.01)
        second = apply_circle(first.text, _xy(), (0.02, 0.0), 0.005)
        assert isinstance(second, SourceEdit)
        entities = overlay_entities(second.text, _xy())
        assert isinstance(entities, list), entities
        circles = [item for item in entities if isinstance(item, OverlayCircle)]
        assert len(circles) == 2
        assert all(c.name == '' for c in circles)
        got = _apply(second.text, KIND_CONCENTRIC, circles)
        assert 'C0 = sk.circle(' in got.text
        assert 'C1 = sk.circle(' in got.text
        assert 'sk.constrain(sk.concentric(C0, C1))' in got.text
        assert got.text.count('sk.circle(') == 2

    def test_a_bare_arc_is_bound_then_concentric(self):
        import math
        first = apply_circle(PART, _xy(), (0.0, 0.0), 0.01)
        second = apply_arc(
            first.text, _xy(), (0.02, 0.0), 0.008, 0.0, math.pi / 2)
        assert isinstance(second, SourceEdit)
        entities = overlay_entities(second.text, _xy())
        circles = [item for item in entities if isinstance(item, OverlayCircle)]
        assert len(circles) == 2
        got = _apply(second.text, KIND_CONCENTRIC, circles)
        assert 'C0 = sk.circle(' in got.text
        assert 'A0 = sk.arc(' in got.text
        assert 'sk.constrain(sk.concentric(C0, A0))' in got.text

    def test_selecting_a_construction_point_writes_that_name(self):
        entities = overlay_entities(CONSTRUCTION_POINT, _xy())
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        wrapper = next(item for item in entities
                       if isinstance(item, OverlayPoint)
                       and item.write_name == 'CL')
        got = _apply(CONSTRUCTION_POINT, KIND_COINCIDENT, (a, wrapper))
        assert 'sk.constrain(sk.coincident(A, CL))' in got.text
        assert 'sk.coincident(A, B)' not in got.text

    def test_selecting_a_construction_circle_writes_that_name(self):
        entities = overlay_entities(CONSTRUCTION_CIRCLE, _xy())
        raw = next(item for item in entities
                   if isinstance(item, OverlayCircle) and item.name == 'C1')
        wrapper = next(item for item in entities
                       if isinstance(item, OverlayCircle)
                       and item.write_name == 'CL')
        got = _apply(CONSTRUCTION_CIRCLE, KIND_CONCENTRIC, (raw, wrapper))
        assert 'sk.constrain(sk.concentric(C1, CL))' in got.text
        assert 'sk.concentric(C1, RAW)' not in got.text


class TestRemainingKindHits:

    def test_a_click_on_a_point_hits_the_point(self):
        entities = overlay_entities(POINTS, _xy())
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        assert hit_entity(a.uv, entities).name == 'A'

    def test_a_click_on_a_circle_rim_hits_the_circle(self):
        entities = overlay_entities(CIRCLES, _xy())
        circle = next(item for item in entities
                      if isinstance(item, OverlayCircle) and item.name == 'C1')
        rim = (circle.center_uv[0] + circle.radius, circle.center_uv[1])
        got = hit_entity(rim, entities, prefer=(OverlayCircle,))
        assert got.name == 'C1'

    def test_horizontal_prefers_the_line_at_an_endpoint(self):
        entities = overlay_entities(POINTS, _xy())
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        got = hit_entity(a.uv, entities, prefer=(OverlayLine,))
        assert isinstance(got, OverlayLine)
        assert got.name == 'L1'


class TestRemainingKindRefusals:

    def test_coincident_with_one_point_is_refused(self):
        entities = overlay_entities(POINTS, _xy())
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        got = apply_constraint(POINTS, _xy(), KIND_COINCIDENT, (a,))
        assert isinstance(got, Refusal)
        assert 'two' in got.message.lower()

    def test_concentric_with_a_line_is_refused(self):
        lines = _lines()
        got = apply_constraint(NAMED, _xy(), KIND_CONCENTRIC, lines)
        assert isinstance(got, Refusal)

    def test_midpoint_with_two_lines_is_refused(self):
        lines = _lines()
        got = apply_constraint(NAMED, _xy(), KIND_MIDPOINT, lines)
        assert isinstance(got, Refusal)

    def test_symmetric_without_the_about_line_is_refused(self):
        a = OverlayPoint('A', uv=(0.0, 0.0))
        b = OverlayPoint('B', uv=(0.02, 0.0))
        got = apply_constraint(SYMMETRIC, _xy(), KIND_SYMMETRIC, (a, b))
        assert isinstance(got, Refusal)

    def test_distance_without_uv_is_refused(self):
        a = OverlayPoint('A', uv=None)
        b = OverlayPoint('B', uv=None)
        got = apply_constraint(POINTS, _xy(), KIND_DISTANCE, (a, b))
        assert isinstance(got, Refusal)

    def test_a_cylinder_still_does_not_write_the_new_kinds(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        placed = place_on_identifier('Cyl.lateral', object())
        assert isinstance(placed, Refusal)
        got = apply_constraint(
            POINTS, placed, KIND_COINCIDENT,
            (OverlayPoint('A'), OverlayPoint('B')))
        assert isinstance(got, Refusal)
        assert 'sk.constrain' not in getattr(got, 'text', '')


class TestOriginIsPickable:

    def test_overlay_entities_include_the_origin_last(self):
        entities = overlay_entities(POINTS, _xy())
        assert isinstance(entities, list), entities
        origins = [item for item in entities if is_overlay_origin(item)]
        assert len(origins) == 1
        assert origins[0] is entities[-1]
        assert origins[0].uv == (0.0, 0.0)
        assert origins[0].name == 'origin'

    def test_empty_sketch_origin_is_hit_at_zero(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(10.0 * mm, 20.0 * mm, name='A')
    B = sk.point(30.0 * mm, 20.0 * mm, name='B')
    L1 = sk.line(A, B)
    return sk
'''
        entities = overlay_entities(source, _xy())
        assert isinstance(entities, list), entities
        hit = hit_entity((0.0, 0.0), entities)
        assert is_overlay_origin(hit)
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        assert hit_entity(a.uv, entities).name == 'A'

    def test_named_point_at_zero_wins_over_origin(self):
        entities = overlay_entities(POINTS, _xy())
        hit = hit_entity((0.0, 0.0), entities)
        assert hit.name == 'A'
        assert not is_overlay_origin(hit)

    def test_coincident_writes_point_then_sk_origin(self):
        entities = overlay_entities(POINTS, _xy())
        origin = next(item for item in entities if is_overlay_origin(item))
        m = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'M')
        got = _apply(POINTS, KIND_COINCIDENT, (m, origin))
        assert 'sk.constrain(sk.coincident(M, sk.origin))' in got.text
        assert 'sk.coincident(sk.origin, M)' not in got.text
        assert 'sk._points' not in got.text

    def test_coincident_normalizes_origin_first_pick(self):
        entities = overlay_entities(POINTS, _xy())
        origin = next(item for item in entities if is_overlay_origin(item))
        m = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'M')
        got = _apply(POINTS, KIND_COINCIDENT, (origin, m))
        assert 'sk.constrain(sk.coincident(M, sk.origin))' in got.text

    def test_midpoint_can_use_the_origin(self):
        entities = overlay_entities(POINTS, _xy())
        origin = next(item for item in entities if is_overlay_origin(item))
        line = next(item for item in entities
                    if isinstance(item, OverlayLine) and item.name == 'L1')
        got = _apply(POINTS, KIND_MIDPOINT, (origin, line))
        assert 'sk.constrain(sk.midpoint(sk.origin, L1))' in got.text

    def test_fix_on_origin_is_already_fixed(self):
        entities = overlay_entities(POINTS, _xy())
        origin = next(item for item in entities if is_overlay_origin(item))
        assert take_for(KIND_FIX, (origin,)) is None
        assert KIND_FIX not in offered_kinds((origin,))
        got = apply_constraint(POINTS, _xy(), KIND_FIX, (origin,))
        assert isinstance(got, Refusal)
        assert 'sk.fixed_point' not in POINTS

    def test_distance_and_symmetric_write_sk_origin(self):
        entities = overlay_entities(POINTS, _xy())
        origin = next(item for item in entities if is_overlay_origin(item))
        a = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'A')
        m = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'M')
        line = next(item for item in entities
                    if isinstance(item, OverlayLine) and item.name == 'L1')
        distance = _apply(POINTS, KIND_DISTANCE, (m, origin))
        assert 'sk.constrain(sk.distance(M, sk.origin)' in distance.text
        assert KIND_HORIZONTAL not in offered_kinds((m, origin))
        assert KIND_VERTICAL not in offered_kinds((m, origin))
        symmetric = _apply(POINTS, KIND_SYMMETRIC, (origin, a, line))
        assert 'sk.constrain(sk.symmetric(sk.origin, A, about=L1))' in (
            symmetric.text)

    def test_fix_with_origin_and_a_point_writes_only_the_point(self):
        entities = overlay_entities(POINTS, _xy())
        origin = next(item for item in entities if is_overlay_origin(item))
        m = next(item for item in entities
                 if isinstance(item, OverlayPoint) and item.name == 'M')
        got = _apply(POINTS, KIND_FIX, (origin, m))
        assert 'sk.constrain(sk.fixed_point(M))' in got.text
        assert 'sk.fixed_point(sk.origin)' not in got.text
        assert got.text.count('sk.fixed_point') == 1
        assert got.summary == 'Marked M fixed on XY. Skipped the origin.'

    def test_a_user_point_named_origin_is_not_the_datum(self):
        from kenforma.ui.sketch_mirror import constraint_write_ref
        user = OverlayPoint(name='origin', uv=(0.01, 0.02), lineno=12)
        assert is_overlay_origin(user) is False
        assert constraint_write_ref(user, None) != 'sk.origin'
        assert constraint_write_ref(user, None) == "sk._points['origin']"
        assert constraint_write_ref(overlay_origin_point(), None) == 'sk.origin'


def _line_and_circle(source=LINE_CIRCLE):
    entities = overlay_entities(source, _xy())
    assert isinstance(entities, list), entities
    line = next(item for item in entities if isinstance(item, OverlayLine))
    circle = next(item for item in entities if isinstance(item, OverlayCircle))
    return line, circle


def _dist_point_to_line_mm(result, point, start, end):
    import math
    px, py = result.positions[point]
    ax, ay = result.positions[start]
    bx, by = result.positions[end]
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    length = math.hypot(bx - ax, by - ay)
    return abs(cross) / length * 1000.0


def _sketch_from_source(source: str):
    from kenforma.units import execute_kenforma_source
    namespace = execute_kenforma_source(source)
    fn = namespace.get('sketch')
    if callable(fn) and getattr(fn, '_is_kenforma_sketch', False):
        built = fn()
        if built is not None:
            return built
    part = namespace['part']
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        sketch = (feat.params or {}).get('sketch')
        if sketch is not None and not isinstance(sketch, str):
            return sketch
    raise AssertionError('executed source built no sketch')


def _assert_solved_tangency(source: str, *, radius_mm: float):
    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
    sketch = _sketch_from_source(source)
    result = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)
    assert result.converged, result.summary()
    assert not any('produced no residuals' in w for w in result.warnings)
    residual_mm = abs(_dist_point_to_line_mm(result, 'O', 'A', 'B') - radius_mm)
    assert residual_mm < 1e-6


def test_a_line_and_a_circle_write_tangent():
    line, circle = _line_and_circle()
    got = _apply(LINE_CIRCLE, KIND_TANGENT, (line, circle))
    assert 'sk.tangent(' in got.text
    assert 'sk.constrain(sk.tangent(L1, C1))' in got.text
    assert 'tangent' in got.summary

    swapped = _apply(LINE_CIRCLE, KIND_TANGENT, (circle, line))
    assert 'sk.constrain(sk.tangent(L1, C1))' in swapped.text

    arc_line, arc = _line_and_circle(LINE_ARC)
    arced = _apply(LINE_ARC, KIND_TANGENT, (arc_line, arc))
    assert 'sk.constrain(sk.tangent(L1, A1))' in arced.text

    _assert_solved_tangency(got.text, radius_mm=25.4)


class TestTangentKind:

    def test_tangent_on_two_lines_is_refused(self):
        lines = _lines()
        got = apply_constraint(NAMED, _xy(), KIND_TANGENT, lines)
        assert isinstance(got, Refusal)
        assert got.message == 'tangent needs a line and a circle or arc.'
        assert 'sk.tangent' not in getattr(got, 'text', '')

    def test_tangent_on_two_circles_is_refused(self):
        entities = overlay_entities(CIRCLES, _xy())
        circles = [item for item in entities if isinstance(item, OverlayCircle)]
        got = apply_constraint(CIRCLES, _xy(), KIND_TANGENT, circles)
        assert isinstance(got, Refusal)
        assert got.message == 'tangent needs a line and a circle or arc.'
        assert 'sk.tangent' not in getattr(got, 'text', '')

    def test_a_bare_line_and_circle_are_bound_then_tangent(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.15, 0.0))
        second = apply_circle(first.text, _xy(), (0.075, 0.05), 0.0254)
        assert isinstance(second, SourceEdit)
        entities = overlay_entities(second.text, _xy())
        assert isinstance(entities, list), entities
        line = next(item for item in entities if isinstance(item, OverlayLine))
        circle = next(
            item for item in entities if isinstance(item, OverlayCircle))
        assert line.name == ''
        assert circle.name == ''
        got = _apply(second.text, KIND_TANGENT, (line, circle))
        assert 'L0 = sk.line(' in got.text
        assert 'C0 = sk.circle(' in got.text
        assert 'sk.constrain(sk.tangent(L0, C0))' in got.text

    def test_session_takes_a_line_and_a_circle_in_either_order(self):
        session = ConstraintSession(KIND_TANGENT)
        line = OverlayLine('L1', 'A', 'B')
        circle = OverlayCircle('C1', 'O')
        assert session.wanted_types() == (OverlayLine, OverlayCircle)
        session.pick(circle)
        assert session.ready is False
        assert session.wanted_types() == (OverlayLine,)
        assert 'still needed' in prompt_for(KIND_TANGENT, 1).lower()
        session.pick(line)
        assert session.ready
        assert take_for(KIND_TANGENT, session.picks) == (line, circle)

    def test_session_refuses_a_second_line(self):
        session = ConstraintSession(KIND_TANGENT)
        session.pick(OverlayLine('L1', 'A', 'B'))
        got = session.pick(OverlayLine('L2', 'B', 'C'))
        assert isinstance(got, Refusal)
        assert session.ready is False


def _circles_of(source):
    entities = overlay_entities(source, _xy())
    assert isinstance(entities, list), entities
    return [item for item in entities if isinstance(item, OverlayCircle)]


def _solve_radii(source: str):
    from math import hypot

    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
    from kenforma.solver.config import ConstraintSystemStatus

    sketch = _sketch_from_source(source)
    result, var_reg = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-9, max_iter=3000,
        verbose=False, sympy_simplify=True,
    ))._solve_to_registry(sketch)
    radii = []
    for store in ('_circles', '_arcs'):
        for name, entity in getattr(sketch, store).items():
            var = var_reg.get(f'{name}_r')
            if var is not None:
                radii.append(float(var.value))
                continue
            center = getattr(entity, 'center', None)
            start = getattr(entity, 'start', None)
            cname = getattr(center, 'name', '') if center is not None else ''
            sname = getattr(start, 'name', '') if start is not None else ''
            if cname in result.positions and sname in result.positions:
                cx, cy = result.positions[cname]
                sx, sy = result.positions[sname]
                radii.append(hypot(sx - cx, sy - cy))
    under = {
        ConstraintSystemStatus.UNDERCONSTRAINED: 1,
        ConstraintSystemStatus.UNKNOWN: 1,
        ConstraintSystemStatus.WELL_CONSTRAINED: 0,
        ConstraintSystemStatus.OVERCONSTRAINED: 0,
    }
    return result, radii, under.get(result.system_status, 1), sketch


def test_two_circles_write_equal_radius():
    circles = _circles_of(CIRCLES)
    assert [item.write_name for item in circles] == ['C1', 'C2']
    got = _apply(CIRCLES, KIND_EQUAL, circles)
    assert 'sk.constrain(sk.equal(C1, C2))' in got.text

    line, circle = _line_and_circle()
    mixed = apply_constraint(LINE_CIRCLE, _xy(), KIND_EQUAL, (line, circle))
    assert isinstance(mixed, Refusal)
    assert 'sk.equal' not in getattr(mixed, 'text', '')

    session = ConstraintSession(KIND_EQUAL)
    session.pick(line)
    picked = session.pick(circle)
    assert isinstance(picked, Refusal)
    assert session.ready is False

    swapped = ConstraintSession(KIND_EQUAL)
    swapped.pick(circle)
    picked = swapped.pick(line)
    assert isinstance(picked, Refusal)
    assert swapped.ready is False
    assert picked.message == (
        'Equal pairs a line with a line, or a circle/arc with a '
        'circle/arc.')


def test_equal_wrong_kind_message_names_the_pair_rule():
    circle = OverlayCircle('C1', 'O')
    line = OverlayLine('L1', 'A', 'B')
    assert _wrong_kind_message(KIND_EQUAL, circle) == (
        'Equal pairs a line with a line, or a circle/arc with a '
        'circle/arc.')
    assert _wrong_kind_message(KIND_EQUAL, line) == (
        'Equal pairs a line with a line, or a circle/arc with a '
        'circle/arc.')
    assert _wrong_kind_message(KIND_EQUAL, OverlayCircle(
        'A1', 'O', kind='arc')) == (
        'Equal pairs a line with a line, or a circle/arc with a '
        'circle/arc.')


def test_equal_prompt_narrows_to_the_first_pick():
    line = OverlayLine('L1', 'A', 'B')
    circle = OverlayCircle('C1', 'O')
    arc = OverlayCircle('A1', 'O', kind='arc')
    assert prompt_for(KIND_EQUAL, 1, first=line) == (
        'Equal: click the second line. Esc cancels.')
    assert prompt_for(KIND_EQUAL, 1, first=circle) == (
        'Equal: click the second circle or arc. Esc cancels.')
    assert prompt_for(KIND_EQUAL, (arc,)) == (
        'Equal: click the second circle or arc. Esc cancels.')
    session = ConstraintSession(KIND_EQUAL)
    session.pick(circle)
    assert prompt_for(KIND_EQUAL, session.picks) == (
        'Equal: click the second circle or arc. Esc cancels.')


def test_equal_need_and_pick_hint_casing_and_narrowing():
    need = _need_refusal(KIND_EQUAL)
    assert need.message.startswith('Equal needs')
    assert need.message == (
        'Equal needs two lines or two circles/arcs.')
    line = OverlayLine('L1', 'A', 'B')
    circle = OverlayCircle('C1', 'O')
    arc = OverlayCircle('A1', 'O', kind='arc')
    assert _pick_hint(KIND_EQUAL) == (
        'Click two lines or two circles/arcs on the overlay.')
    assert _pick_hint(KIND_EQUAL, line) == 'Click the second line.'
    assert _pick_hint(KIND_EQUAL, circle) == (
        'Click the second circle or arc.')
    assert _pick_hint(KIND_EQUAL, arc) == (
        'Click the second circle or arc.')
    session = ConstraintSession(KIND_EQUAL)
    session.pick(arc)
    assert _pick_hint(KIND_EQUAL, session.picks) == (
        'Click the second circle or arc.')
    refused = session.pick(OverlayLine('L1', 'A', 'B'))
    assert isinstance(refused, Refusal)
    assert refused.fix == 'Click the second circle or arc.'


def _viewport_pick_overlay_line():
    """The real ``KenformaViewport.pick_overlay_line``, without importing Qt.

    AST-exec couples this host to every free name the method reads:
    ``_constraint_session``, ``overlay_entities``,
    ``selected_overlay_lines``, ``status_message.emit``,
    ``sketchConstrained.emit``, ``set_selected_overlay_lines``,
    and ``set_constraint_kind``. A rename there fails this extract.
    """
    path = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'viewport.py'
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != 'KenformaViewport':
            continue
        for item in node.body:
            if (isinstance(item, ast.FunctionDef)
                    and item.name == 'pick_overlay_line'):
                text = ast.get_source_segment(source, item)
                assert text is not None
                ns = {}
                exec(textwrap.dedent(text), ns)
                return ns['pick_overlay_line']
    raise AssertionError('KenformaViewport.pick_overlay_line not found')


class _ConstraintViewport:
    """Host for the extracted viewport pick — same attributes, no Qt.

    Must supply the attributes listed on ``_viewport_pick_overlay_line``.
    """

    pick_overlay_line = None

    def __init__(self, entities):
        self._overlay_entities = tuple(entities)
        self._constraint_session = None
        self.selected_overlay_lines = ()
        self.statuses = []
        self.status_message = SimpleNamespace(emit=self.statuses.append)
        self.sketchConstrained = SimpleNamespace(emit=lambda *_a, **_k: None)

    @property
    def overlay_entities(self):
        return self._overlay_entities

    def set_selected_overlay_lines(self, lines):
        self.selected_overlay_lines = tuple(lines)

    def set_constraint_kind(self, kind):
        if kind is None:
            self._constraint_session = None
            return
        self._constraint_session = ConstraintSession(kind)


def test_viewport_equal_prompt_narrows_after_first_pick():
    _ConstraintViewport.pick_overlay_line = _viewport_pick_overlay_line()
    circle = OverlayCircle(
        'C1', 'O', radius=0.005, center_uv=(0.0, 0.0))
    line = OverlayLine(
        'L1', 'A', 'B', start_uv=(0.0, 0.0), end_uv=(0.02, 0.0))

    host = _ConstraintViewport((circle,))
    host.set_constraint_kind(KIND_EQUAL)
    host.pick_overlay_line((0.005, 0.0))
    assert host.statuses
    assert 'second circle or arc' in host.statuses[-1]

    host = _ConstraintViewport((line,))
    host.set_constraint_kind(KIND_EQUAL)
    host.pick_overlay_line((0.01, 0.0))
    assert host.statuses
    assert 'second line' in host.statuses[-1]


_EQUAL_RADIUS_CONFLICT_WARNING = (
    'Warning: radii differ (R 0.5 in vs R 0.25 in). The solve may not '
    'converge; delete the radius dimension on C2 (or C1).')


def test_equal_radius_conflict_warns_and_still_writes():
    undimensioned = _circles_of(CIRCLES)
    assert undimensioned[0].radius != undimensioned[1].radius
    quiet = _apply(CIRCLES, KIND_EQUAL, undimensioned)
    assert 'sk.constrain(sk.equal(C1, C2))' in quiet.text
    assert 'Warning' not in quiet.summary

    one_dim = _apply(EQUAL_RADIUS, KIND_EQUAL, _circles_of(EQUAL_RADIUS))
    assert 'sk.constrain(sk.equal(C1, C2))' in one_dim.text
    assert 'Warning' not in one_dim.summary

    warning = _EQUAL_RADIUS_CONFLICT_WARNING
    got = _apply(DIMENSIONED_RADII, KIND_EQUAL, _circles_of(DIMENSIONED_RADII))
    assert 'sk.constrain(sk.equal(C1, C2))' in got.text
    assert got.summary.endswith(warning)
    assert warning == (
        'Warning: radii differ (R 0.5 in vs R 0.25 in). The solve may not '
        'converge; delete the radius dimension on C2 (or C1).')

    equal = _apply(
        EQUAL_DIMENSIONED_RADII, KIND_EQUAL,
        _circles_of(EQUAL_DIMENSIONED_RADII))
    assert 'sk.constrain(sk.equal(C1, C2))' in equal.text
    assert 'Warning' not in equal.summary


def test_equal_take_for_refuses_a_mix():
    line, circle = _line_and_circle()
    mixed = take_for(KIND_EQUAL, (line, circle))
    assert isinstance(mixed, Refusal)
    assert mixed.message == (
        'Equal pairs a line with a line, or a circle/arc with a '
        'circle/arc.')
    applied = apply_constraint(LINE_CIRCLE, _xy(), KIND_EQUAL, (line, circle))
    assert isinstance(applied, Refusal)
    assert applied.message == mixed.message
    circles = _circles_of(CIRCLES)
    assert take_for(KIND_EQUAL, circles) == tuple(circles)


def test_circle_and_arc_write_equal_radius():
    entities = _circles_of(CIRCLE_ARC)
    assert [item.write_name for item in entities] == ['C1', 'A1']
    got = _apply(CIRCLE_ARC, KIND_EQUAL, entities)
    assert 'sk.constrain(sk.equal(C1, A1))' in got.text


def test_equal_radius_solves():
    circles = _circles_of(EQUAL_RADIUS)
    before, before_radii, before_under, before_sketch = _solve_radii(
        EQUAL_RADIUS)
    assert before.converged, before.summary()
    got = _apply(EQUAL_RADIUS, KIND_EQUAL, circles)
    assert 'sk.constrain(sk.equal(C1, C2))' in got.text
    after, radii, after_under, after_sketch = _solve_radii(got.text)
    assert after.converged, after.summary()
    assert not any('produced no residuals' in w for w in after.warnings)
    assert len(radii) >= 2
    assert abs(radii[0] - radii[1]) < 1e-9
    assert after_under <= before_under
    assert after_sketch.degrees_of_freedom() <= before_sketch.degrees_of_freedom()


COLLINEAR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(2.0 * mm, 3.0 * mm, name='C')
    D = sk.point(12.0 * mm, 4.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

FIX_POINTS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    P1 = sk.point(5.0 * mm, 4.0 * mm, name='P1')
    P2 = sk.point(15.0 * mm, 4.0 * mm, name='P2')
    L1 = sk.line(P1, P2)
    return sk
'''

ALREADY_FIXED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    P1 = sk.point(5.0 * mm, 4.0 * mm, name='P1')
    P2 = sk.point(15.0 * mm, 4.0 * mm, name='P2')
    L1 = sk.line(P1, P2)
    sk.constrain(sk.fixed_point(P1))
    return sk
'''

ALREADY_FIXED_LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    P1 = sk.point(5.0 * mm, 4.0 * mm, name='P1')
    P2 = sk.point(15.0 * mm, 4.0 * mm, name='P2')
    L1 = sk.line(P1, P2)
    sk.constrain(sk.fixed_point(P1))
    sk.constrain(sk.fixed_point(P2))
    return sk
'''

ALREADY_FIXED_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm)
    sk.constrain(sk.fixed_point(O))
    return sk
'''

INLINE_LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(10.0 * mm, 0.0 * mm))
    return sk
'''

INLINE_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    sk.circle(sk.point(0.0 * mm, 0.0 * mm), 5.0 * mm)
    return sk
'''

ORIGIN_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    ring = sk.circle(sk.origin, radius=5.0 * mm, name='outer')
    return sk
'''

REF_LINE_END = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    P1 = sk.point(0.0 * mm, 0.0 * mm, name='P1')
    P2 = sk.point(10.0 * mm, 0.0 * mm, name='P2')
    P3 = sk.point(10.0 * mm, 10.0 * mm, name='P3')
    L1 = sk.line(P1, P2)
    L2 = sk.line(L1.end, P3)
    return sk
'''

REF_CIRCLE_CENTRE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm)
    C2 = sk.circle(C1.center, 2.0 * mm)
    return sk
'''

TWO_INLINE_LINES = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(10.0 * mm, 0.0 * mm))
    keep = 1
    sk.line(sk.point(0.0 * mm, 10.0 * mm), sk.point(10.0 * mm, 10.0 * mm))
    return sk
'''

THREE_INLINE_LINES = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    sk.line(sk.point(0.0 * mm, 0.0 * mm), sk.point(10.0 * mm, 0.0 * mm))
    sk.line(sk.point(0.0 * mm, 5.0 * mm), sk.point(10.0 * mm, 5.0 * mm))
    sk.line(sk.point(0.0 * mm, 10.0 * mm), sk.point(10.0 * mm, 10.0 * mm))
    return sk
'''


def _assert_solved_collinear(source: str):
    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
    sketch = _sketch_from_source(source)
    result = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(sketch)
    assert result.converged, result.summary()
    dax, day = _dir(result, 'A', 'B')
    dbx, dby = _dir(result, 'C', 'D')
    ax, ay = result.positions['A']
    cx, cy = result.positions['C']
    direction = dax * dby - day * dbx
    offset = dax * (cy - ay) - day * (cx - ax)
    assert abs(direction) < 1e-8, f'direction cross {direction}'
    assert abs(offset) < 1e-8, f'offset cross {offset}'


def _dir(result, start, end):
    sx, sy = result.positions[start]
    ex, ey = result.positions[end]
    return ex - sx, ey - sy


def test_two_lines_write_collinear():
    entities = overlay_entities(COLLINEAR, _xy())
    assert isinstance(entities, list), entities
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    assert [line.name for line in lines] == ['L1', 'L2']
    got = _apply(COLLINEAR, KIND_COLLINEAR, lines)
    assert 'sk.constrain(sk.collinear(L1, L2))' in got.text
    assert 'collinear' in got.summary
    assert prompt_for(KIND_COLLINEAR) == (
        'Collinear: click two lines on the overlay. Esc cancels.')
    assert prompt_for(KIND_COLLINEAR, 1) == (
        'Collinear: click the second line. Esc cancels.')
    _assert_solved_collinear(got.text)


def test_fix_writes_fixed_point():
    entities = overlay_entities(FIX_POINTS, _xy())
    assert isinstance(entities, list), entities
    p1 = next(item for item in entities
              if isinstance(item, OverlayPoint) and item.name == 'P1')
    p2 = next(item for item in entities
              if isinstance(item, OverlayPoint) and item.name == 'P2')
    one = _apply(FIX_POINTS, KIND_FIX, (p1,))
    assert '    sk.constrain(sk.fixed_point(P1))' in one.text
    assert one.text.count('sk.constrain(sk.fixed_point(') == 1
    assert 'fixed' in one.summary
    assert prompt_for(KIND_FIX) == (
        'Fix: click a sketch point, line, arc or circle on the '
        'overlay. Esc cancels.')

    two = _apply(FIX_POINTS, KIND_FIX, (p1, p2))
    assert 'sk.constrain(sk.fixed_point(P1))' in two.text
    assert 'sk.constrain(sk.fixed_point(P2))' in two.text
    assert two.text.count('sk.constrain(sk.fixed_point(') == 2
    start = two.text.index('@part.sketch(part.XY_plane)')
    end = two.text.index('return sk', start)
    block = two.text[start:end]
    assert block.index('sk.constrain(sk.fixed_point(P1))') < block.index(
        'sk.constrain(sk.fixed_point(P2))')

    stretched = one.text.replace(
        '    return sk',
        '    sk.constrain(sk.length(L1) == 20.0 * mm)\n    return sk',
    )
    from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
    result = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=True,
    )).solve(_sketch_from_source(stretched))
    assert result.converged, result.summary()
    px, py = result.positions['P1']
    assert abs(px - 0.005) < 1e-8
    assert abs(py - 0.004) < 1e-8

    already = overlay_entities(ALREADY_FIXED, _xy())
    pinned = next(item for item in already
                  if isinstance(item, OverlayPoint) and item.name == 'P1')
    again = apply_constraint(ALREADY_FIXED, _xy(), KIND_FIX, (pinned,))
    assert isinstance(again, SourceEdit)
    assert again.text.count('sk.fixed_point(P1)') == 1
    assert again.text == ALREADY_FIXED
    assert again.summary == 'Already fixed on XY.'
    assert ConstraintSession(KIND_FIX).wanted_types() == (
        OverlayPoint, OverlayLine, OverlayCircle)
    assert take_for(KIND_FIX, (p1, OverlayLine('L1', 'P1', 'P2'))) == (p1,)


def test_fix_on_a_line_writes_both_endpoints():
    entities = overlay_entities(FIX_POINTS, _xy())
    assert isinstance(entities, list), entities
    line = next(item for item in entities
                if isinstance(item, OverlayLine) and item.name == 'L1')
    assert take_for(KIND_FIX, (line,)) == (line,)
    got = _apply(FIX_POINTS, KIND_FIX, (line,))
    assert '    sk.constrain(sk.fixed_point(P1))' in got.text
    assert '    sk.constrain(sk.fixed_point(P2))' in got.text
    assert got.text.count('sk.constrain(sk.fixed_point(') == 2
    start = got.text.index('@part.sketch(part.XY_plane)')
    end = got.text.index('return sk', start)
    block = got.text[start:end]
    assert block.index('sk.constrain(sk.fixed_point(P1))') < block.index(
        'sk.constrain(sk.fixed_point(P2))')
    assert got.summary == 'Marked P1 and P2 fixed on XY.'
    session = ConstraintSession(KIND_FIX)
    assert session.pick(line) is line
    assert session.ready


def test_fix_on_a_circle_writes_the_named_centre():
    entities = overlay_entities(CIRCLES, _xy())
    assert isinstance(entities, list), entities
    circle = next(item for item in entities
                  if isinstance(item, OverlayCircle) and item.name == 'C1')
    got = _apply(CIRCLES, KIND_FIX, (circle,))
    assert '    sk.constrain(sk.fixed_point(O))' in got.text
    assert got.text.count('sk.constrain(sk.fixed_point(') == 1
    assert 'arc.center' not in got.text
    assert '.center' not in got.text.split('sk.fixed_point(')[1].split(')')[0]
    assert got.summary == 'Marked O fixed on XY.'


def test_fix_on_an_arc_writes_the_named_centre():
    entities = overlay_entities(LINE_ARC, _xy())
    assert isinstance(entities, list), entities
    arc = next(item for item in entities
               if isinstance(item, OverlayCircle) and item.kind == 'arc')
    got = _apply(LINE_ARC, KIND_FIX, (arc,))
    assert '    sk.constrain(sk.fixed_point(O))' in got.text
    assert got.text.count('sk.constrain(sk.fixed_point(') == 1
    assert 'arc.center' not in got.text
    assert 'A1.center' not in got.text


def test_fix_on_already_fixed_line_writes_nothing():
    entities = overlay_entities(ALREADY_FIXED_LINE, _xy())
    assert isinstance(entities, list), entities
    line = next(item for item in entities
                if isinstance(item, OverlayLine) and item.name == 'L1')
    again = apply_constraint(ALREADY_FIXED_LINE, _xy(), KIND_FIX, (line,))
    assert isinstance(again, SourceEdit)
    assert again.text == ALREADY_FIXED_LINE
    assert again.text.count('sk.fixed_point(') == 2
    assert again.summary == 'Already fixed on XY.'


def test_fix_on_already_fixed_circle_writes_nothing():
    entities = overlay_entities(ALREADY_FIXED_CIRCLE, _xy())
    assert isinstance(entities, list), entities
    circle = next(item for item in entities
                  if isinstance(item, OverlayCircle) and item.name == 'C1')
    again = apply_constraint(ALREADY_FIXED_CIRCLE, _xy(), KIND_FIX, (circle,))
    assert isinstance(again, SourceEdit)
    assert again.text == ALREADY_FIXED_CIRCLE
    assert again.summary == 'Already fixed on XY.'
    assert 'arc.center' not in again.text


def test_fix_mints_unnamed_line_ends():
    entities = overlay_entities(INLINE_LINE, _xy())
    assert isinstance(entities, list), entities
    line = next(item for item in entities if isinstance(item, OverlayLine))
    assert line.start_name == ''
    assert line.end_name == ''
    got = _apply(INLINE_LINE, KIND_FIX, (line,))
    assert 'A = sk.point(0.0 * mm, 0.0 * mm)' in got.text
    assert 'B = sk.point(10.0 * mm, 0.0 * mm)' in got.text
    assert 'sk.line(A, B)' in got.text
    assert '    sk.constrain(sk.fixed_point(A))' in got.text
    assert '    sk.constrain(sk.fixed_point(B))' in got.text
    assert got.text.count('sk.constrain(sk.fixed_point(') == 2


def test_fix_mints_an_unnamed_circle_centre():
    entities = overlay_entities(INLINE_CIRCLE, _xy())
    assert isinstance(entities, list), entities
    circle = next(item for item in entities if isinstance(item, OverlayCircle))
    assert circle.center_name == ''
    got = _apply(INLINE_CIRCLE, KIND_FIX, (circle,))
    assert 'A = sk.point(0.0 * mm, 0.0 * mm)' in got.text
    assert 'sk.circle(A, 5.0 * mm)' in got.text
    assert '    sk.constrain(sk.fixed_point(A))' in got.text
    assert 'arc.center' not in got.text
    assert got.text.count('sk.constrain(sk.fixed_point(') == 1


def _sketch_line_end_texts(source: str):
    tree = ast.parse(source)
    func = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == 'sketch')
    assigns = {}
    ends = []
    for stmt in func.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 \
                and isinstance(stmt.targets[0], ast.Name):
            assigns[stmt.targets[0].id] = ast.get_source_segment(
                source, stmt.value)
            call = stmt.value
        elif isinstance(stmt, ast.Expr):
            call = stmt.value
        else:
            continue
        if not (isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == 'line'):
            continue
        pair = []
        for arg in call.args[:2]:
            if isinstance(arg, ast.Name) and arg.id in assigns:
                pair.append(assigns[arg.id])
            else:
                pair.append(ast.get_source_segment(source, arg))
        ends.append(tuple(pair))
    return ends


def test_fix_on_origin_circle_is_already_fixed():
    entities = overlay_entities(ORIGIN_CIRCLE, _xy())
    assert isinstance(entities, list), entities
    circle = next(item for item in entities if isinstance(item, OverlayCircle))
    attached = OverlayCircle(
        name=circle.name,
        center_name='',
        radius=circle.radius,
        center_uv=(0.0, 0.0),
        lineno=circle.lineno,
        kind=circle.kind,
    )
    assert attached.center_name == ''
    assert attached.center_uv == (0.0, 0.0)
    got = apply_constraint(ORIGIN_CIRCLE, _xy(), KIND_FIX, (attached,))
    assert isinstance(got, SourceEdit)
    assert got.text == ORIGIN_CIRCLE
    assert got.summary == 'Already fixed on XY.'
    assert 'sk.origin' in got.text
    assert 'sk.fixed_point' not in got.text


def test_fix_on_referenced_line_end_is_refused():
    entities = overlay_entities(REF_LINE_END, _xy())
    assert isinstance(entities, list), entities
    line = next(item for item in entities
                if isinstance(item, OverlayLine) and item.name == 'L2')
    attached = OverlayLine(
        name=line.name,
        start_name='',
        end_name=line.end_name,
        start_uv=(0.01, 0.0),
        end_uv=line.end_uv,
        lineno=line.lineno,
    )
    assert attached.start_name == ''
    assert attached.start_uv is not None
    got = apply_constraint(REF_LINE_END, _xy(), KIND_FIX, (attached,))
    assert isinstance(got, Refusal)
    assert got.message == (
        "That line's end is another entity's point. Fix that point instead.")
    assert not isinstance(got, SourceEdit)


def test_fix_on_referenced_circle_centre_is_refused():
    entities = overlay_entities(REF_CIRCLE_CENTRE, _xy())
    assert isinstance(entities, list), entities
    circle = next(item for item in entities
                  if isinstance(item, OverlayCircle) and item.name == 'C2')
    attached = OverlayCircle(
        name=circle.name,
        center_name='',
        radius=circle.radius,
        center_uv=(0.0, 0.0),
        lineno=circle.lineno,
        kind=circle.kind,
    )
    got = apply_constraint(REF_CIRCLE_CENTRE, _xy(), KIND_FIX, (attached,))
    assert isinstance(got, Refusal)
    assert got.message == (
        "That circle's centre is another entity's point. "
        'Fix that point instead.')
    assert not isinstance(got, SourceEdit)
    assert 'C1.center' in REF_CIRCLE_CENTRE


def test_fix_two_inline_lines_with_a_statement_between():
    entities = overlay_entities(TWO_INLINE_LINES, _xy())
    assert isinstance(entities, list), entities
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    assert len(lines) == 2
    assert lines[0].lineno < lines[1].lineno
    got = _apply(TWO_INLINE_LINES, KIND_FIX, (lines[0], lines[1]))
    ends = _sketch_line_end_texts(got.text)
    assert ends[0] == (
        'sk.point(0.0 * mm, 0.0 * mm)',
        'sk.point(10.0 * mm, 0.0 * mm)',
    )
    assert ends[1] == (
        'sk.point(0.0 * mm, 10.0 * mm)',
        'sk.point(10.0 * mm, 10.0 * mm)',
    )
    assert got.text.count('sk.constrain(sk.fixed_point(') == 4
    assert 'keep = 1' in got.text


def test_fix_two_inline_lines_skips_unselected_middle():
    entities = overlay_entities(THREE_INLINE_LINES, _xy())
    assert isinstance(entities, list), entities
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    assert len(lines) == 3
    got = _apply(THREE_INLINE_LINES, KIND_FIX, (lines[0], lines[2]))
    ends = _sketch_line_end_texts(got.text)
    assert ends[0] == (
        'sk.point(0.0 * mm, 0.0 * mm)',
        'sk.point(10.0 * mm, 0.0 * mm)',
    )
    assert ends[1] == (
        'sk.point(0.0 * mm, 5.0 * mm)',
        'sk.point(10.0 * mm, 5.0 * mm)',
    )
    assert ends[2] == (
        'sk.point(0.0 * mm, 10.0 * mm)',
        'sk.point(10.0 * mm, 10.0 * mm)',
    )
    assert (
        'sk.line(sk.point(0.0 * mm, 5.0 * mm), '
        'sk.point(10.0 * mm, 5.0 * mm))') in got.text
    assert got.text.count('sk.constrain(sk.fixed_point(') == 4


def test_fix_refusal_strings_are_pinned():
    need = _need_refusal(KIND_FIX)
    assert need.message == (
        'Fix: select a sketch point, line, arc or circle.')
    empty = apply_constraint(FIX_POINTS, _xy(), KIND_FIX, ())
    assert isinstance(empty, Refusal)
    assert empty.message == need.message
    unnamed = _unnamed_end_refusal(OverlayLine('L1', '', ''))
    assert unnamed.message == 'That line has no named endpoint in the file.'
    missing = apply_constraint(
        FIX_POINTS, _xy(), KIND_FIX,
        (OverlayLine('L1', '', '', lineno=0),))
    assert isinstance(missing, Refusal)
    assert missing.message == unnamed.message
    assert _pick_hint(KIND_FIX) == (
        'Click a point, line, arc or circle on the overlay.')
    assert prompt_for(KIND_FIX) == (
        'Fix: click a sketch point, line, arc or circle on the '
        'overlay. Esc cancels.')
    entities = overlay_entities(REF_LINE_END, _xy())
    line = next(item for item in entities
                if isinstance(item, OverlayLine) and item.name == 'L2')
    line_ref = apply_constraint(
        REF_LINE_END, _xy(), KIND_FIX,
        (OverlayLine(
            name=line.name, start_name='', end_name=line.end_name,
            start_uv=(0.01, 0.0), end_uv=line.end_uv,
            lineno=line.lineno),))
    assert isinstance(line_ref, Refusal)
    assert line_ref.message == (
        "That line's end is another entity's point. Fix that point instead.")
    entities = overlay_entities(REF_CIRCLE_CENTRE, _xy())
    circle = next(item for item in entities
                  if isinstance(item, OverlayCircle) and item.name == 'C2')
    circle_ref = apply_constraint(
        REF_CIRCLE_CENTRE, _xy(), KIND_FIX,
        (OverlayCircle(
            name=circle.name, center_name='', radius=circle.radius,
            center_uv=(0.0, 0.0), lineno=circle.lineno,
            kind=circle.kind),))
    assert isinstance(circle_ref, Refusal)
    assert circle_ref.message == (
        "That circle's centre is another entity's point. "
        'Fix that point instead.')
