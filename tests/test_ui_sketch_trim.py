"""
Trim and extend of overlay sketch lines and arcs.

The viewport is an editor for the file, so the test of a gesture is
what the file says afterwards. Pure Python — no Qt, no OpenCASCADE.
Lines, arcs, and circles. A click between two crossings writes the
outer pieces. A circle with two crossings is written as one arc.
"""

from __future__ import annotations

import ast
import math

from kenforma.solver.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, is_overlay_origin, overlay_entities,
    overlay_lines,
)
from kenforma.ui.sketch_emit import SourceEdit, apply_line
from kenforma.ui.sketch_on_plane import place_on_offset, place_on_standard
from kenforma.ui.sketch_trim import (
    KIND_EXTEND, KIND_SPLIT, KIND_TRIM, TRIM_EXTEND_KINDS, ArcEdit, GapEdit,
    LineEdit, apply_edit, apply_extend, apply_trim, prompt_for,
    resolve_extend, resolve_trim, resolve_trim_or_delete,
)


INCH = 0.0254

CROSS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

T_JUNCTION = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 0.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

SHORT = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

CORNER = '''\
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

TWO_CUTS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(2.0 * inch, -1.0 * inch, name='E')
    F = sk.point(2.0 * inch, 1.0 * inch, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''

# L1 ends at the origin (A). A is coincident with sk.origin.
# Trim of the far half must keep A and the origin overlay (#3391 T5).
ORIGIN_END = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    sk.constrain(sk.coincident(A, sk.origin))
    return sk
'''

# L1 crosses the cutter at the origin. A sits there and is
# coincident with sk.origin. Trim of the right half must reuse A,
# not the synthetic origin overlay (revert of ``_reuse_point``).
ORIGIN_CUT = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(-2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(2.0 * inch, 0.0 * inch, name='C')
    D = sk.point(0.0 * inch, -1.0 * inch, name='D')
    E = sk.point(0.0 * inch, 1.0 * inch, name='E')
    L1 = sk.line(B, C)
    L2 = sk.line(D, E)
    sk.constrain(sk.coincident(A, sk.origin))
    return sk
'''

PARALLEL = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(0.0 * inch, 0.5 * inch, name='C')
    D = sk.point(1.0 * inch, 0.5 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

BARE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    sk.line(A, B)
    sk.line(C, D)
    return sk
'''

CONSTRUCTION = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    CL = sk.construction(L2)
    return sk
'''

NAMED_KW = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    sk.line(A, B, name='L1')
    sk.line(C, D, name='L2')
    return sk
'''

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')
'''

# Horizontal line A–B through the end of a quarter-circle that T-meets
# it at (1, 0). Trim the right half of L1 back to that meeting.
LINE_T_ARC = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    O = sk.point(1.0 * inch, 1.0 * inch, name='O')
    L1 = sk.line(A, B)
    A1 = sk.arc(O, 1.0 * inch, 180.0 * degree, 90.0 * degree)
    return sk
'''

# Quarter-circle from (1, 0) to (0, 1). A vertical line T-meets it at
# 45°. Trim either dangling arc end back to that T.
ARC_T_LINE = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point(0.7071067811865476 * inch, -1.0 * inch, name='C')
    D = sk.point(0.7071067811865476 * inch, 0.7071067811865476 * inch, name='D')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)
    L2 = sk.line(C, D)
    return sk
'''

# Short line along X that does not reach the bottom of a semicircle.
# Extend grows the clicked end to (1, 0) on the arc.
EXTEND_TO_ARC = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    O = sk.point(1.0 * inch, 1.0 * inch, name='O')
    L1 = sk.line(A, B)
    A1 = sk.arc(O, 1.0 * inch, 180.0 * degree, 180.0 * degree)
    return sk
'''

CIRCLE_ONLY = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    return sk
'''

CIRCLE_TWO = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point(-1.0 * inch, -2.0 * inch, name='C')
    D = sk.point(-1.0 * inch, 2.0 * inch, name='D')
    E = sk.point(1.0 * inch, -2.0 * inch, name='E')
    F = sk.point(1.0 * inch, 2.0 * inch, name='F')
    C1 = sk.circle(O, 1.0 * inch)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''

CIRCLE_ONE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C1 = sk.circle(O, 1.0 * inch)
    L2 = sk.line(A, B)
    return sk
'''

ELLIPSE_ONLY = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    E1 = sk.ellipse(O, 1.0 * inch, 0.5 * inch, 0.0 * degree)
    return sk
'''

SPLINE_ONLY = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    sk.curve_points([
        (0.0 * inch, 0.0 * inch),
        (1.0 * inch, 0.5 * inch),
        (2.0 * inch, 0.0 * inch),
    ])
    return sk
'''

ARC_TWO_CUTS = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point(0.5 * inch, -1.0 * inch, name='C')
    D = sk.point(0.5 * inch, 1.0 * inch, name='D')
    E = sk.point(-0.5 * inch, -1.0 * inch, name='E')
    F = sk.point(-0.5 * inch, 1.0 * inch, name='F')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 180.0 * degree)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _uv(x_in, y_in):
    return (x_in * INCH, y_in * INCH)


def _lines(source, placed=None):
    placed = placed if placed is not None else _xy()
    got = overlay_lines(source, placed)
    assert isinstance(got, list), got
    return got


def _line(source, name, placed=None):
    for line in _lines(source, placed):
        if line.name == name or line.write_name == name:
            return line
    raise AssertionError(f'no line named {name!r}')


def _entities(source, placed=None):
    placed = placed if placed is not None else _xy()
    got = overlay_entities(source, placed)
    assert isinstance(got, list), got
    return got


def _arc(source, name=None, placed=None):
    for item in _entities(source, placed):
        if not isinstance(item, OverlayCircle) or item.kind != 'arc':
            continue
        if name is None or item.name == name or item.write_name == name:
            return item
    raise AssertionError(f'no arc named {name!r}')


def _arc_uv(arc, deg):
    import math
    cx, cy = arc.center_uv
    rad = math.radians(deg)
    return (cx + arc.radius * math.cos(rad),
            cy + arc.radius * math.sin(rad))


def _apply(source, kind, uv, line=None, placed=None):
    placed = placed if placed is not None else _xy()
    got = apply_edit(source, placed, kind, uv, line)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


# ── Geometry ──────────────────────────────────────────────────────────────────

class TestResolveTrim:

    def test_a_crossing_trims_the_clicked_end(self):
        l1 = _line(CROSS, 'L1')
        others = [item for item in _lines(CROSS) if item.name != 'L1']
        right = resolve_trim(l1, others, _uv(1.5, 0.0))
        assert isinstance(right, LineEdit)
        assert right.replace == 'end'
        assert abs(right.point_uv[0] - INCH) < 1e-9
        assert abs(right.point_uv[1]) < 1e-9
        left = resolve_trim(l1, others, _uv(0.5, 0.0))
        assert left.replace == 'start'

    def test_a_shared_corner_is_not_a_cut(self):
        l1 = _line(CORNER, 'L1')
        others = [item for item in _lines(CORNER) if item.name != 'L1']
        got = resolve_trim(l1, others, _uv(0.5, 0.0))
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == "That line doesn't cross anything to trim to."

    def test_a_click_between_two_crossings_writes_the_outer_pieces(self):
        l1 = _line(TWO_CUTS, 'L1')
        others = [item for item in _lines(TWO_CUTS) if item.name != 'L1']
        got = resolve_trim(l1, others, _uv(1.5, 0.0))
        assert isinstance(got, GapEdit)
        assert len(got.pieces) == 2
        left = resolve_trim(l1, others, _uv(0.5, 0.0))
        assert left.replace == 'start'
        right = resolve_trim(l1, others, _uv(2.5, 0.0))
        assert right.replace == 'end'

    def test_a_t_junction_reuses_the_cutter_end(self):
        l1 = _line(T_JUNCTION, 'L1')
        others = [item for item in _lines(T_JUNCTION) if item.name != 'L1']
        got = resolve_trim(l1, others, _uv(1.5, 0.0))
        assert got.replace == 'end'
        assert got.reuse_name == 'D'


class TestResolveExtend:

    def test_the_near_end_grows_to_the_supporting_line(self):
        l1 = _line(SHORT, 'L1')
        others = [item for item in _lines(SHORT) if item.name != 'L1']
        got = resolve_extend(l1, others, _uv(0.4, 0.0))
        assert isinstance(got, LineEdit)
        assert got.replace == 'end'
        assert abs(got.point_uv[0] - INCH) < 1e-9
        assert abs(got.point_uv[1]) < 1e-9

    def test_the_far_end_does_not_grow_the_wrong_way(self):
        l1 = _line(SHORT, 'L1')
        others = [item for item in _lines(SHORT) if item.name != 'L1']
        got = resolve_extend(l1, others, _uv(0.1, 0.0))
        assert isinstance(got, Refusal)

    def test_parallel_lines_are_refused(self):
        l1 = _line(PARALLEL, 'L1')
        others = [item for item in _lines(PARALLEL) if item.name != 'L1']
        got = resolve_extend(l1, others, _uv(0.8, 0.0))
        assert isinstance(got, Refusal)

    def test_an_end_that_already_meets_is_refused(self):
        l1 = _line(CROSS, 'L1')
        others = [item for item in _lines(CROSS) if item.name != 'L1']
        got = resolve_extend(l1, others, _uv(1.5, 0.0))
        assert isinstance(got, Refusal)


# ── The write ─────────────────────────────────────────────────────────────────

class TestTrimWritesTheLine:

    def test_trim_a_line_ending_at_the_origin_keeps_the_origin(self):
        """T5: trim a line that ends at the origin; the origin survives.

        L1 is ``sk.line(A, B)`` with A at (0, 0) and
        ``sk.coincident(A, sk.origin)``. Trimming the far half keeps
        A, does not write ``origin``, and leaves the lineno-0 origin
        overlay in place.
        """
        l1 = _line(ORIGIN_END, 'L1')
        assert l1.start_name == 'A'
        assert abs(l1.start_uv[0]) < 1e-12
        assert abs(l1.start_uv[1]) < 1e-12
        got = _apply(ORIGIN_END, KIND_TRIM, _uv(1.5, 0.0), l1)
        block = got.text[got.text.index('@part.sketch'):got.text.index('return sk')]
        assert 'sk.constrain(sk.coincident(A, sk.origin))' in block
        assert "name='origin'" not in block
        assert 'sk.line(origin,' not in block
        assert 'sk.line(sk.origin,' not in block
        assert 'sk.line(A, origin)' not in block
        assert 'sk.line(A, sk.origin)' not in block
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'A'
        assert kept.end_name != 'B'
        origins = [item for item in _entities(got.text) if is_overlay_origin(item)]
        assert len(origins) == 1
        assert abs(origins[0].uv[0]) < 1e-12
        assert abs(origins[0].uv[1]) < 1e-12

    def test_trim_at_the_origin_reuses_the_named_point_not_origin(self):
        """A new end at (0, 0) reuses A, not the synthetic origin.

        The right half of a through-origin line is trimmed to the
        crossing. ``_reuse_point`` must skip the origin overlay so
        the kept piece is ``sk.line(B, A)``. A revert of the
        ``is_overlay_origin`` skip at ``_reuse_point`` writes
        ``origin``.
        """
        l1 = _line(ORIGIN_CUT, 'L1')
        got = _apply(ORIGIN_CUT, KIND_TRIM, _uv(1.0, 0.0), l1)
        block = got.text[got.text.index('@part.sketch'):got.text.index('return sk')]
        assert 'sk.constrain(sk.coincident(A, sk.origin))' in block
        assert "name='origin'" not in block
        assert 'sk.line(B, origin)' not in block
        assert 'sk.line(B, sk.origin)' not in block
        assert 'sk.line(origin,' not in block
        assert 'sk.line(sk.origin,' not in block
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'B'
        assert kept.end_name == 'A'
        assert abs(kept.end_uv[0]) < 1e-9
        assert abs(kept.end_uv[1]) < 1e-9
        origins = [item for item in _entities(got.text) if is_overlay_origin(item)]
        assert len(origins) == 1
        assert abs(origins[0].uv[0]) < 1e-12
        assert abs(origins[0].uv[1]) < 1e-12

    def test_the_clicked_half_is_removed(self):
        l1 = _line(CROSS, 'L1')
        got = _apply(CROSS, KIND_TRIM, _uv(1.5, 0.0), l1)
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.line(A, B)' not in block
        assert 'sk.line(A, ' in block
        assert 'sk.line(C, D)' in block
        assert 'sk.point(' in block
        assert 'Trimmed' in got.summary
        lines = _lines(got.text)
        kept = next(item for item in lines if item.name == 'L1')
        assert kept.start_name == 'A'
        assert kept.end_name != 'B'
        assert abs(kept.end_uv[0] - INCH) < 1e-6
        assert abs(kept.end_uv[1]) < 1e-6

    def test_the_other_half_trims_the_start(self):
        l1 = _line(CROSS, 'L1')
        got = _apply(CROSS, KIND_TRIM, _uv(0.5, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.end_name == 'B'
        assert kept.start_name != 'A'
        assert abs(kept.start_uv[0] - INCH) < 1e-6

    def test_a_t_junction_reuses_d(self):
        l1 = _line(T_JUNCTION, 'L1')
        got = _apply(T_JUNCTION, KIND_TRIM, _uv(1.5, 0.0), l1)
        block = got.text[got.text.index('@part.sketch'):got.text.index('return sk')]
        assert 'sk.line(A, D)' in block
        assert block.count('sk.point(') == 4

    def test_a_bare_line_is_rewritten(self):
        lines = _lines(BARE)
        l1 = lines[0]
        got = _apply(BARE, KIND_TRIM, _uv(1.5, 0.0), l1)
        assert 'sk.line(A, B)' not in got.text
        assert 'sk.line(A, ' in got.text
        ast.parse(got.text)

    def test_a_name_keyword_is_kept(self):
        l1 = _line(NAMED_KW, 'L1')
        got = _apply(NAMED_KW, KIND_TRIM, _uv(1.5, 0.0), l1)
        assert "name='L1'" in got.text
        assert 'sk.line(A, B, name=' not in got.text

    def test_a_construction_cutter_still_cuts(self):
        l1 = _line(CONSTRUCTION, 'L1')
        got = _apply(CONSTRUCTION, KIND_TRIM, _uv(1.5, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.end_name != 'B'
        assert 'CL = sk.construction(L2)' in got.text

    def test_xz_writes_the_xz_block(self):
        source = CROSS.replace('part.XY_plane', 'part.XZ_plane')
        placed = place_on_standard('xz')
        l1 = _line(source, 'L1', placed)
        got = _apply(source, KIND_TRIM, _uv(1.5, 0.0), l1, placed)
        assert 'part.XZ_plane' in got.text
        assert 'sk.line(A, B)' not in got.text

    def test_an_offset_plane_writes_that_block(self):
        source = CROSS.replace(
            'part.XY_plane', 'part.offset_plane(part.XY_plane, offset=1.0 * inch)')
        placed = place_on_offset('xy', INCH)
        l1 = _line(source, 'L1', placed)
        got = _apply(source, KIND_TRIM, _uv(1.5, 0.0), l1, placed)
        assert 'offset_plane' in got.text
        assert 'sk.line(A, B)' not in got.text


class TestExtendWritesTheLine:

    def test_the_clicked_end_grows(self):
        l1 = _line(SHORT, 'L1')
        got = _apply(SHORT, KIND_EXTEND, _uv(0.4, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'A'
        assert kept.end_name != 'B'
        assert abs(kept.end_uv[0] - INCH) < 1e-6
        assert abs(kept.end_uv[1]) < 1e-6
        assert 'sk.line(C, D)' in got.text
        assert 'Extended' in got.summary

    def test_apply_extend_is_the_kind(self):
        l1 = _line(SHORT, 'L1')
        got = apply_extend(SHORT, _xy(), _uv(0.4, 0.0), l1)
        assert isinstance(got, SourceEdit)
        assert 'sk.line(A, B)' not in got.text


class TestRefusals:

    def test_kinds_are_trim_extend_and_split(self):
        assert TRIM_EXTEND_KINDS == (KIND_TRIM, KIND_EXTEND, KIND_SPLIT)
        assert 'Trim' in prompt_for(KIND_TRIM)
        assert 'Extend' in prompt_for(KIND_EXTEND)
        assert 'Split' in prompt_for(KIND_SPLIT)

    def test_no_sketch_is_refused(self):
        got = apply_trim(PART, _xy(), _uv(0.5, 0.0))
        assert isinstance(got, Refusal)

    def test_source_that_does_not_parse_is_refused(self):
        got = apply_trim('def (:\n', _xy(), _uv(0.5, 0.0))
        assert isinstance(got, Refusal)

    def test_a_miss_is_refused(self):
        got = apply_trim(CROSS, _xy(), _uv(5.0, 5.0))
        assert isinstance(got, Refusal)
        assert 'line' in got.message.lower()

    def test_a_middle_click_writes_the_outer_spans(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = _apply(TWO_CUTS, KIND_TRIM, _uv(1.5, 0.0), l1)
        horizontal = [
            item for item in _lines(got.text)
            if abs(item.start_uv[1]) < 1e-6 and abs(item.end_uv[1]) < 1e-6
        ]
        spans = {
            tuple(sorted((
                round(item.start_uv[0] / INCH, 4),
                round(item.end_uv[0] / INCH, 4),
            )))
            for item in horizontal
        }
        assert spans == {(0.0, 1.0), (2.0, 3.0)}
        assert 'sk.line(C, D)' in got.text
        assert 'sk.line(E, F)' in got.text
        assert got.summary == 'Trimmed L1 to meet L2 and L3 on XY.'

    def test_two_cuts_dangling_clicks_trim_that_end_only(self):
        l1 = _line(TWO_CUTS, 'L1')
        left = _apply(TWO_CUTS, KIND_TRIM, _uv(0.5, 0.0), l1)
        kept = next(item for item in _lines(left.text) if item.name == 'L1')
        xs = tuple(sorted((
            round(kept.start_uv[0] / INCH, 4),
            round(kept.end_uv[0] / INCH, 4),
        )))
        assert xs == (1.0, 3.0)
        assert 'sk.line(C, D)' in left.text
        assert 'sk.line(E, F)' in left.text
        right = _apply(TWO_CUTS, KIND_TRIM, _uv(2.5, 0.0), l1)
        kept = next(item for item in _lines(right.text) if item.name == 'L1')
        xs = tuple(sorted((
            round(kept.start_uv[0] / INCH, 4),
            round(kept.end_uv[0] / INCH, 4),
        )))
        assert xs == (0.0, 2.0)
        assert 'sk.line(C, D)' in right.text
        assert 'sk.line(E, F)' in right.text

    def test_parallel_extend_does_not_write(self):
        l1 = _line(PARALLEL, 'L1')
        got = apply_extend(PARALLEL, _xy(), _uv(0.8, 0.0), l1)
        assert isinstance(got, Refusal)

    def test_an_unknown_kind_is_refused(self):
        got = apply_edit(CROSS, _xy(), 'fillet', _uv(1.5, 0.0))
        assert isinstance(got, Refusal)

    def test_a_click_on_a_line_without_a_cutter_is_refused(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.02, 0.0))
        assert isinstance(first, SourceEdit)
        lines = _lines(first.text)
        before = first.text
        got = apply_trim(before, _xy(), (0.01, 0.0), lines[0])
        assert isinstance(got, Refusal)
        assert got.message == "That line doesn't cross anything to trim to."
        assert got.error_code == 'no_intersection'
        assert before == first.text

    def test_a_circle_is_refused(self):
        circle = next(
            item for item in _entities(CIRCLE_ONLY)
            if isinstance(item, OverlayCircle) and item.kind == 'circle')
        got = apply_trim(CIRCLE_ONLY, _xy(), _uv(1.0, 0.0), circle)
        assert isinstance(got, Refusal)
        assert got.message == "That circle doesn't cross anything to trim to."
        assert got.error_code == 'no_intersection'

    def test_a_circle_with_two_crossings_becomes_an_arc(self):
        circle = next(
            item for item in _entities(CIRCLE_TWO)
            if isinstance(item, OverlayCircle) and item.kind == 'circle')
        got = _apply(CIRCLE_TWO, KIND_TRIM, _uv(0.0, 1.0), circle)
        assert 'sk.circle(' not in got.text
        arcs = [
            item for item in _entities(got.text)
            if isinstance(item, OverlayCircle) and item.kind == 'arc'
        ]
        assert len(arcs) == 1
        assert abs(abs(arcs[0].sweep_angle) - math.pi) < 1e-4
        ast.parse(got.text)
        assert got.summary == 'Trimmed middle of C1 on XY.'

    def test_a_circle_crossed_once_is_refused(self):
        circle = next(
            item for item in _entities(CIRCLE_ONE)
            if isinstance(item, OverlayCircle) and item.kind == 'circle')
        got = apply_trim(CIRCLE_ONE, _xy(), _uv(0.0, 1.0), circle)
        assert isinstance(got, Refusal)
        assert got.error_code == 'one_crossing'
        assert got.message == (
            "That circle is only crossed once. Trimming it needs two crossings.")

    def test_an_ellipse_is_refused(self):
        got = apply_trim(ELLIPSE_ONLY, _xy(), _uv(1.0, 0.0))
        assert isinstance(got, Refusal)
        text = str(got).lower()
        assert 'ellipse' in text or 'arc' in text

    def test_a_spline_is_refused(self):
        got = apply_trim(SPLINE_ONLY, _xy(), _uv(1.0, 0.5))
        assert isinstance(got, Refusal)
        text = str(got).lower()
        assert 'spline' in text or 'arc' in text


# ── Arcs ──────────────────────────────────────────────────────────────────────

class TestArcAsCutter:

    def test_a_t_junction_trims_the_line_to_the_arc(self):
        l1 = _line(LINE_T_ARC, 'L1')
        others = [item for item in _entities(LINE_T_ARC)
                  if not (isinstance(item, OverlayLine) and item.name == 'L1')]
        got = resolve_trim(l1, others, _uv(1.5, 0.0))
        assert isinstance(got, LineEdit)
        assert got.replace == 'end'
        assert abs(got.point_uv[0] - INCH) < 1e-9
        assert abs(got.point_uv[1]) < 1e-9

    def test_a_t_junction_writes_the_line(self):
        l1 = _line(LINE_T_ARC, 'L1')
        got = _apply(LINE_T_ARC, KIND_TRIM, _uv(1.5, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'A'
        assert kept.end_name != 'B'
        assert abs(kept.end_uv[0] - INCH) < 1e-6
        assert abs(kept.end_uv[1]) < 1e-6
        assert 'sk.arc(' in got.text
        assert 'Trimmed' in got.summary

    def test_extend_grows_a_line_to_an_arc(self):
        l1 = _line(EXTEND_TO_ARC, 'L1')
        others = [item for item in _entities(EXTEND_TO_ARC)
                  if not (isinstance(item, OverlayLine) and item.name == 'L1')]
        planned = resolve_extend(l1, others, _uv(0.4, 0.0))
        assert isinstance(planned, LineEdit)
        assert planned.replace == 'end'
        assert abs(planned.point_uv[0] - INCH) < 1e-9
        assert abs(planned.point_uv[1]) < 1e-9
        got = _apply(EXTEND_TO_ARC, KIND_EXTEND, _uv(0.4, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'A'
        assert kept.end_name != 'B'
        assert abs(kept.end_uv[0] - INCH) < 1e-6
        assert abs(kept.end_uv[1]) < 1e-6
        assert 'sk.arc(' in got.text
        assert 'Extended' in got.summary


class TestTrimExtendTargetsArc:

    def test_a_t_junction_trims_the_arc(self):
        a1 = _arc(ARC_T_LINE, 'A1')
        others = [item for item in _entities(ARC_T_LINE) if item is not a1]
        start = resolve_trim(a1, others, _arc_uv(a1, 15.0))
        assert isinstance(start, ArcEdit)
        assert start.replace == 'start'
        assert abs(start.start_angle - math.radians(45.0)) < 1e-6
        assert abs(start.sweep_angle - math.radians(45.0)) < 1e-6
        end = resolve_trim(a1, others, _arc_uv(a1, 75.0))
        assert isinstance(end, ArcEdit)
        assert end.replace == 'end'
        assert abs(end.start_angle - math.radians(0.0)) < 1e-6
        assert abs(end.sweep_angle - math.radians(45.0)) < 1e-6

    def test_a_t_junction_rewrites_sk_arc(self):
        a1 = _arc(ARC_T_LINE, 'A1')
        got = _apply(ARC_T_LINE, KIND_TRIM, _arc_uv(a1, 75.0), a1)
        kept = _arc(got.text, 'A1')
        assert abs(kept.start_angle - math.radians(0.0)) < 1e-6
        assert abs(kept.sweep_angle - math.radians(45.0)) < 1e-6
        assert 'sk.line(C, D)' in got.text
        assert 'Trimmed' in got.summary
        assert "name='A1'" in got.text or 'A1 = sk.arc(' in got.text

    def test_a_click_between_two_arc_crossings_writes_two_arcs(self):
        a1 = _arc(ARC_TWO_CUTS, 'A1')
        others = [item for item in _entities(ARC_TWO_CUTS)
                  if not (isinstance(item, OverlayCircle) and item.name == 'A1')]
        got = resolve_trim(a1, others, _arc_uv(a1, 90.0))
        assert isinstance(got, GapEdit)
        assert len(got.pieces) == 2
        left = resolve_trim(a1, others, _arc_uv(a1, 20.0))
        assert isinstance(left, ArcEdit)
        assert left.replace == 'start'
        right = resolve_trim(a1, others, _arc_uv(a1, 160.0))
        assert isinstance(right, ArcEdit)
        assert right.replace == 'end'
        written = _apply(ARC_TWO_CUTS, KIND_TRIM, _arc_uv(a1, 90.0), a1)
        arcs = [
            item for item in _entities(written.text)
            if isinstance(item, OverlayCircle) and item.kind == 'arc'
        ]
        assert len(arcs) == 2
        sweeps = sorted(abs(item.sweep_angle) for item in arcs)
        assert abs(sweeps[0] - math.radians(60.0)) < 1e-5
        assert abs(sweeps[1] - math.radians(60.0)) < 1e-5
        assert written.summary == 'Trimmed middle of A1 on XY.'

    def test_arc_two_cuts_dangling_clicks_trim_the_nearer_end(self):
        a1 = _arc(ARC_TWO_CUTS, 'A1')
        start = _apply(ARC_TWO_CUTS, KIND_TRIM, _arc_uv(a1, 20.0), a1)
        kept = _arc(start.text, 'A1')
        assert abs(kept.start_angle - math.radians(60.0)) < 1e-5
        assert abs(kept.sweep_angle - math.radians(120.0)) < 1e-5
        end = _apply(ARC_TWO_CUTS, KIND_TRIM, _arc_uv(a1, 160.0), a1)
        kept = _arc(end.text, 'A1')
        assert abs(kept.start_angle - math.radians(0.0)) < 1e-5
        assert abs(kept.sweep_angle - math.radians(120.0)) < 1e-5

    def test_extend_grows_an_arc_to_a_line(self):
        # Reuse EXTEND_TO_ARC the other way: the semicircle already
        # meets y=0. A short 45° arc at the origin grows to y=1.
        source = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point(-1.0 * inch, 1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 45.0 * degree)
    L2 = sk.line(C, D)
    return sk
'''
        a1 = _arc(source, 'A1')
        others = [item for item in _entities(source)
                  if not (isinstance(item, OverlayCircle) and item.name == 'A1')]
        planned = resolve_extend(a1, others, _arc_uv(a1, 30.0))
        assert isinstance(planned, ArcEdit)
        assert planned.replace == 'end'
        assert abs(planned.sweep_angle - math.radians(90.0)) < 1e-6
        got = _apply(source, KIND_EXTEND, _arc_uv(a1, 30.0), a1)
        kept = _arc(got.text, 'A1')
        assert abs(kept.start_angle) < 1e-6
        assert abs(kept.sweep_angle - math.radians(90.0)) < 1e-6
        assert 'Extended' in got.summary

    def test_a_name_keyword_on_an_arc_is_kept(self):
        source = ARC_T_LINE.replace(
            'A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)',
            "sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree, name='A1')")
        a1 = _arc(source, 'A1')
        got = _apply(source, KIND_TRIM, _arc_uv(a1, 75.0), a1)
        assert "name='A1'" in got.text


class TestPromptMentionsArcs:

    def test_kinds_name_line_or_arc(self):
        assert prompt_for(KIND_TRIM) == (
            'Trim: click a segment of a line or arc to trim it to '
            'the closest crossing, or drag across segments to Power '
            'Trim. An entity that crosses nothing is deleted when '
            'the sketch is only overlay lines and arcs. Esc cancels.')
        assert 'arc' in prompt_for(KIND_EXTEND).lower()


def _constrain(text):
    return [
        line.strip() for line in text.splitlines()
        if line.strip().startswith('sk.constrain')
    ]


def _line_calls(text):
    return [
        line.strip() for line in text.splitlines()
        if 'sk.line(' in line.strip()
    ]


def _span_mm(text, assign):
    """Solved length of the line the assignment names, in millimetres.

    ``L1 = sk.line(A, C)`` is the object ``sk.length(L1)`` binds. The
    kernel's own entity name is a separate counter, so the span is
    read from the two point names in that call.
    """
    start_name = end_name = None
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        call = node.value
        if not isinstance(target, ast.Name) or target.id != assign:
            continue
        if not isinstance(call, ast.Call):
            continue
        if not isinstance(call.func, ast.Attribute) or call.func.attr != 'line':
            continue
        start_name = call.args[0].id
        end_name = call.args[1].id
    ns = {}
    exec(compile(text, '<sketch>', 'exec'), ns)
    result = ConstraintSolver().solve(ns['sketch']())
    start = result.positions[start_name]
    end = result.positions[end_name]
    return math.hypot(end[0] - start[0], end[1] - start[1]) * 1000.0


_GAP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(90.0 * mm, 0.0 * mm, name='B')
    P = sk.point(30.0 * mm, -10.0 * mm, name='P')
    Q = sk.point(30.0 * mm, 10.0 * mm, name='Q')
    R = sk.point(60.0 * mm, -10.0 * mm, name='R')
    S = sk.point(60.0 * mm, 10.0 * mm, name='S')
    L1 = sk.line(A, B)
    L2 = sk.line(P, Q)
    L3 = sk.line(R, S)
{body}    return sk
'''

_GAP_LINES = [
    'L1 = sk.line(A, C)',
    'L4 = sk.line(D, B)',
    'L2 = sk.line(P, Q)',
    'L3 = sk.line(R, S)',
]


class TestTrimRewritesConstraintCalls:

    def test_a_gap_drops_length_and_the_first_piece_stays_short(self):
        source = _GAP.format(
            body='    sk.constrain(sk.fixed_point(A))\n'
                 '    sk.constrain(sk.fixed_point(B))\n'
                 '    sk.constrain(sk.length(L1) == 90 * mm)\n')
        got = _apply(source, KIND_TRIM, (0.045, 0.0), _line(source, 'L1'))
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.fixed_point(B))',
        ]
        assert _line_calls(got.text) == _GAP_LINES
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_a_gap_drops_parallel_and_the_first_piece_stays_short(self):
        source = _GAP.format(
            body='    sk.constrain(sk.fixed_point(A))\n'
                 '    sk.constrain(sk.fixed_point(B))\n'
                 '    sk.constrain(sk.parallel(L1, L2))\n')
        got = _apply(source, KIND_TRIM, (0.045, 0.0), _line(source, 'L1'))
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.fixed_point(B))',
        ]
        assert _line_calls(got.text) == _GAP_LINES
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_a_gap_drops_equal_and_the_first_piece_is_not_stretched(self):
        source = _GAP.format(body=(
            "    C = sk.point(0.0 * mm, 20.0 * mm, name='C')\n"
            "    D = sk.point(90.0 * mm, 20.0 * mm, name='D')\n"
            '    L4 = sk.line(C, D)\n'
            '    sk.constrain(sk.fixed_point(A))\n'
            '    sk.constrain(sk.fixed_point(C))\n'
            '    sk.constrain(sk.fixed_point(D))\n'
            '    sk.constrain(sk.equal(L1, L4))\n'
        ))
        got = _apply(source, KIND_TRIM, (0.045, 0.0), _line(source, 'L1'))
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.fixed_point(C))',
            'sk.constrain(sk.fixed_point(D))',
        ]
        assert 'sk.equal' not in got.text
        assert _line_calls(got.text) == [
            'L1 = sk.line(A, E)',
            'L5 = sk.line(F, B)',
            'L2 = sk.line(P, Q)',
            'L3 = sk.line(R, S)',
            'L4 = sk.line(C, D)',
        ]
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_a_gap_keeps_point_distance_and_the_first_piece_stays_short(self):
        source = _GAP.format(
            body='    sk.constrain(sk.fixed_point(A))\n'
                 '    sk.constrain(sk.distance(A, B) == 90 * mm)\n')
        got = _apply(source, KIND_TRIM, (0.045, 0.0), _line(source, 'L1'))
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.distance(A, B) == 90 * mm)',
        ]
        assert _line_calls(got.text) == _GAP_LINES
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_a_shorten_drops_length_and_the_remainder_is_not_stretched(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(90.0 * mm, 0.0 * mm, name='B')
    P = sk.point(60.0 * mm, -10.0 * mm, name='P')
    Q = sk.point(60.0 * mm, 10.0 * mm, name='Q')
    L1 = sk.line(A, B)
    L2 = sk.line(P, Q)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.length(L1) == 90 * mm)
    return sk
'''
        got = _apply(source, KIND_TRIM, (0.080, 0.0), _line(source, 'L1'))
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.horizontal(L1))',
        ]
        assert _line_calls(got.text) == [
            'L1 = sk.line(A, C)',
            'L2 = sk.line(P, Q)',
        ]
        assert abs(_span_mm(got.text, 'L1') - 60.0) < 0.5


class TestTrimSentences:

    def test_an_arc_with_no_cutter_uses_the_arc_sentence(self):
        source = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(2.0 * inch, 2.0 * inch, name='O')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)
    return sk
'''
        arc = _arc(source, 'A1')
        before = source
        got = apply_trim(before, _xy(), (3.0 * INCH, 2.0 * INCH), arc)
        assert isinstance(got, Refusal)
        assert got.message == "That arc doesn't cross anything to trim to."
        assert got.error_code == 'no_intersection'
        assert before == source

    def test_a_click_on_the_crossing_uses_that_sentence(self):
        l1 = _line(CROSS, 'L1')
        before = CROSS
        got = apply_trim(before, _xy(), (INCH, 0.0), l1)
        assert isinstance(got, Refusal)
        assert got.message == (
            "That click is on a crossing, not on a piece to remove.")
        assert got.error_code == 'on_crossing'
        assert before == CROSS

    def test_a_sliver_uses_the_no_length_sentence(self):
        tiny = 1e-7 * 1000.0
        source = f'''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(25.4 * mm, 0.0 * mm, name='B')
    C = sk.point({tiny} * mm, -10.0 * mm, name='C')
    D = sk.point({tiny} * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''
        before = source
        got = apply_trim(before, _xy(), (0.5 * INCH, 0.0), _line(source, 'L1'))
        assert isinstance(got, Refusal)
        assert got.message == "That edit would leave a curve with no length."
        assert got.error_code == 'no_length'
        assert before == source

    def test_a_curve_that_is_not_a_line_or_arc_is_refused(self):
        before = CROSS
        got = apply_trim(before, _xy(), _uv(1.5, 0.0), object())
        assert isinstance(got, Refusal)
        assert got.message == "That curve can't be trimmed or split."
        assert got.error_code == 'unsupported_kind'
        assert before == CROSS


def test_trim_after_fillet_skips_live_remnant_names():
    """#3176: trim after a fillet commit must not reuse remnant point/line names."""
    from kenforma.runner import KenformaRunner
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from kenforma.units import execute_kenforma_source
    from tests.test_ui_sketch_corner import HV, _named

    source = HV.replace(
        '    return sk',
        "    E = sk.point(20.0 * mm, 30.0 * mm, name='E')\n"
        "    F = sk.point(20.0 * mm, 10.0 * mm, name='F')\n"
        "    L8 = sk.line(E, F, name='L8')\n"
        '    return sk')
    l1, l2 = _named(OverlayLine, 'L1', source), _named(OverlayLine, 'L2', source)
    fillet = commit_corner(
        source, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    l3 = _named(OverlayLine, 'L3', fillet.text)
    got = apply_trim(fillet.text, _xy(), (0.030, 0.020), l3)
    assert isinstance(got, SourceEdit), got
    assert "G = sk.point(20.0 * mm, 20.0 * mm, name='G')" in got.text
    assert "name='P0'" not in got.text
    sketch = execute_kenforma_source(got.text)['profile']()
    assert 'G' in sketch._points and 'P0' in sketch._points
    assert len(sketch._points) == len(set(sketch._points))
    assert len(sketch._lines) == len(set(sketch._lines))
    result = KenformaRunner().run_source(got.text)
    assert result.success and not result.errors


LONE_LINE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    return sk
'''

LONE_ARC = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(2.0 * inch, 2.0 * inch, name='O')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)
    return sk
'''

LONE_LINE_RELATED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.length(L1) == 1.0 * inch)
    return sk
'''

LONE_LINE_DELETED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    return sk
'''

LONE_ARC_DELETED = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(2.0 * inch, 2.0 * inch, name='O')
    return sk
'''

CIRCLE_ONLY_DELETED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    return sk
'''

RECTANGLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 1.0 * inch, name='C')
    D = sk.point(0.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    L3 = sk.line(C, D)
    L4 = sk.line(D, A)
    return sk
'''

RECTANGLE_SIDE_DELETED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 1.0 * inch, name='C')
    D = sk.point(0.0 * inch, 1.0 * inch, name='D')
    L2 = sk.line(B, C)
    L3 = sk.line(C, D)
    L4 = sk.line(D, A)
    return sk
'''

T_STEM_DELETED = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 0.0 * inch, name='D')
    L1 = sk.line(A, B)
    return sk
'''

LINE_ACROSS_CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    A = sk.point(-2.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    return sk
'''

ARC_ACROSS_CIRCLE = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    Q = sk.point(2.0 * inch, 0.0 * inch, name='Q')
    A1 = sk.arc(Q, 1.5 * inch, 90.0 * degree, 180.0 * degree)
    return sk
'''

LINE_ACROSS_ELLIPSE = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    E1 = sk.ellipse(O, 1.0 * inch, 0.5 * inch, 0.0 * degree)
    A = sk.point(-2.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    return sk
'''

LINE_ACROSS_SPLINE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    sk.curve_points([
        (0.0 * inch, 0.5 * inch),
        (1.0 * inch, -0.5 * inch),
        (2.0 * inch, 0.5 * inch),
    ])
    return sk
'''

LINE_ACROSS_NON_LITERAL = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

span = 2.0 * inch

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(span, 0.0 * inch, name='B')
    L2 = sk.line(A, B)
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(C, D)
    return sk
'''

LINE_ACROSS_POLYLINE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(-2.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    sk.polyline([
        (0.0 * inch, -1.0 * inch),
        (1.0 * inch, 1.0 * inch),
        (-1.0 * inch, 1.0 * inch),
    ])
    return sk
'''

LINE_ACROSS_EQUATION = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(-2.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    sk.curve_parametric(lambda t: 0.0, lambda t: t, (-1.0, 1.0))
    sk.curve_explicit(lambda x: 0.5 * x, (-1.0, 1.0))
    sk.curve_implicit(lambda x, y: x)
    return sk
'''

LINE_ACROSS_FILLET = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    A = sk.point(2.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.0 * inch, 2.0 * inch, name='B')
    L1 = sk.line(O, A)
    L2 = sk.line(O, B)
    sk.fillet(L1, L2, 0.5 * inch)
    C = sk.point(0.2 * inch, 0.2 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L3 = sk.line(C, D)
    return sk
'''

LINE_ACROSS_LOOP = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    for _ in range(1):
        C = sk.point(1.0 * inch, -1.0 * inch, name='C')
        D = sk.point(1.0 * inch, 1.0 * inch, name='D')
        sk.line(C, D)
    return sk
'''

CROSS_PLUS_HOLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(4.0 * inch, -1.0 * inch, name='E')
    F = sk.point(4.0 * inch, 1.0 * inch, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    O = sk.point(10.0 * inch, 10.0 * inch, name='O')
    C1 = sk.circle(O, 0.5 * inch)
    return sk
'''


def _runs(text):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run_source(text)
    assert result.errors == [], result.errors
    return result


class TestZeroCrossingDelete:
    """Trim to Closest deletes a curve that crosses nothing."""

    def test_an_isolated_line_is_deleted(self):
        line = _line(LONE_LINE, 'L1')
        got = resolve_trim_or_delete(LONE_LINE, _xy(), _uv(0.5, 0.0), line)
        assert isinstance(got, SourceEdit), got
        assert got.text == LONE_LINE_DELETED
        assert got.summary == 'Trimmed: deleted line L1 (it crossed nothing).'
        _runs(got.text)

    def test_an_isolated_arc_is_deleted(self):
        arc = _arc(LONE_ARC, 'A1')
        got = resolve_trim_or_delete(
            LONE_ARC, _xy(), (3.0 * INCH, 2.0 * INCH), arc)
        assert isinstance(got, SourceEdit), got
        assert got.text == LONE_ARC_DELETED
        assert got.summary == 'Trimmed: deleted arc A1 (it crossed nothing).'
        _runs(got.text)

    def test_an_isolated_circle_is_deleted(self):
        circle = next(
            item for item in _entities(CIRCLE_ONLY)
            if isinstance(item, OverlayCircle) and item.kind == 'circle')
        got = resolve_trim_or_delete(
            CIRCLE_ONLY, _xy(), _uv(1.0, 0.0), circle)
        assert isinstance(got, SourceEdit), got
        assert got.text == CIRCLE_ONLY_DELETED
        assert got.summary == 'Trimmed: deleted circle C1 (it crossed nothing).'
        _runs(got.text)

    def test_a_relation_and_a_dimension_go_with_the_line(self):
        from kenforma.ui.sketch_delete import delete_entities

        line = _line(LONE_LINE_RELATED, 'L1')
        placed = _xy()
        uv = _uv(0.5, 0.0)
        deleted = delete_entities(LONE_LINE_RELATED, placed, (line,))
        got = resolve_trim_or_delete(LONE_LINE_RELATED, placed, uv, line)
        assert isinstance(deleted, SourceEdit), deleted
        assert isinstance(got, SourceEdit), got
        assert got.text == LONE_LINE_DELETED
        assert deleted.text == LONE_LINE_DELETED
        assert got.summary == 'Trimmed: deleted line L1 (it crossed nothing).'
        _runs(got.text)

    def test_an_ellipse_stays_refused(self):
        via_trim = apply_trim(ELLIPSE_ONLY, _xy(), _uv(1.0, 0.0))
        got = resolve_trim_or_delete(ELLIPSE_ONLY, _xy(), _uv(1.0, 0.0))
        assert isinstance(got, Refusal)
        assert isinstance(via_trim, Refusal)
        assert got.message == via_trim.message
        text = str(got).lower()
        assert 'ellipse' in text or 'arc' in text
        _runs(ELLIPSE_ONLY)

    def test_a_spline_stays_refused(self):
        via_trim = apply_trim(SPLINE_ONLY, _xy(), _uv(1.0, 0.5))
        got = resolve_trim_or_delete(SPLINE_ONLY, _xy(), _uv(1.0, 0.5))
        assert isinstance(got, Refusal)
        assert isinstance(via_trim, Refusal)
        assert got.message == via_trim.message
        text = str(got).lower()
        assert 'spline' in text or 'arc' in text
        _runs(SPLINE_ONLY)

    def test_a_circle_crossed_once_stays_refused(self):
        circle = next(
            item for item in _entities(CIRCLE_ONE)
            if isinstance(item, OverlayCircle) and item.kind == 'circle')
        via_trim = apply_trim(CIRCLE_ONE, _xy(), _uv(0.0, 1.0), circle)
        got = resolve_trim_or_delete(
            CIRCLE_ONE, _xy(), _uv(0.0, 1.0), circle)
        assert isinstance(got, Refusal)
        assert isinstance(via_trim, Refusal)
        assert got.error_code == 'one_crossing'
        assert got.message == via_trim.message
        assert got.error_code == via_trim.error_code
        _runs(CIRCLE_ONE)

    def test_a_crossed_line_matches_apply_trim(self):
        l1 = _line(CROSS, 'L1')
        uv = _uv(1.5, 0.0)
        expected = apply_trim(CROSS, _xy(), uv, l1)
        got = resolve_trim_or_delete(CROSS, _xy(), uv, l1)
        assert isinstance(expected, SourceEdit), expected
        assert isinstance(got, SourceEdit), got
        assert got.text == expected.text
        assert got.summary == expected.summary
        _runs(got.text)

    def test_trim_click_on_a_line_crossing_only_a_circle_does_not_delete_it(self):
        before = LINE_ACROSS_CIRCLE
        line = _line(before, 'L1')
        got = resolve_trim_or_delete(before, _xy(), _uv(1.5, 0.0), line)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That line crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == LINE_ACROSS_CIRCLE
        _runs(before)

    def test_trim_click_on_an_arc_crossing_only_a_circle_does_not_delete_it(self):
        before = ARC_ACROSS_CIRCLE
        arc = _arc(before, 'A1')
        got = resolve_trim_or_delete(
            before, _xy(), (2.0 * INCH, 1.5 * INCH), arc)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That arc crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == ARC_ACROSS_CIRCLE
        _runs(before)

    def test_trim_click_on_a_line_crossing_only_an_ellipse_or_spline_does_not_delete_it(self):
        for source, uv in (
            (LINE_ACROSS_ELLIPSE, _uv(1.5, 0.0)),
            (LINE_ACROSS_SPLINE, _uv(1.5, 0.0)),
        ):
            before = source
            line = _line(before, 'L1')
            got = resolve_trim_or_delete(before, _xy(), uv, line)
            assert isinstance(got, Refusal), source
            assert got.error_code == 'no_intersection'
            assert got.message == (
                "That line crosses nothing, but Trim can't safely delete it "
                "in this sketch. Use Delete.")
            assert before == source
            _runs(before)

    def test_trim_click_on_a_line_crossing_a_non_literal_line_does_not_delete_it(self):
        before = LINE_ACROSS_NON_LITERAL
        line = _line(before, 'L1')
        got = resolve_trim_or_delete(before, _xy(), _uv(1.0, 0.0), line)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That line crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == LINE_ACROSS_NON_LITERAL
        _runs(before)

    def test_trim_click_on_a_line_crossing_only_a_polyline_or_equation_curve_does_not_delete_it(self):
        before = LINE_ACROSS_POLYLINE
        line = _line(before, 'L1')
        got = resolve_trim_or_delete(before, _xy(), _uv(0.5, 0.0), line)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That line crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == LINE_ACROSS_POLYLINE
        _runs(before)
        before = LINE_ACROSS_EQUATION
        line = _line(before, 'L1')
        got = resolve_trim_or_delete(before, _xy(), _uv(0.5, 0.0), line)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That line crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == LINE_ACROSS_EQUATION
        _runs(before)

    def test_trim_click_on_a_line_crossing_only_a_fillet_arc_does_not_delete_it(self):
        before = LINE_ACROSS_FILLET
        line = _line(before, 'L3')
        got = resolve_trim_or_delete(before, _xy(), _uv(0.6, 0.6), line)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That line crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == LINE_ACROSS_FILLET
        _runs(before)

    def test_trim_click_on_a_line_crossing_a_loop_drawn_line_does_not_delete_it(self):
        before = LINE_ACROSS_LOOP
        line = _line(before, 'L1')
        got = resolve_trim_or_delete(before, _xy(), _uv(0.5, 0.0), line)
        assert isinstance(got, Refusal)
        assert got.error_code == 'no_intersection'
        assert got.message == (
            "That line crosses nothing, but Trim can't safely delete it "
            "in this sketch. Use Delete.")
        assert before == LINE_ACROSS_LOOP
        _runs(before)

    def test_a_rectangle_side_and_a_t_stem_are_whole_deleted(self):
        side = _line(RECTANGLE, 'L1')
        got = resolve_trim_or_delete(RECTANGLE, _xy(), _uv(0.5, 0.0), side)
        assert isinstance(got, SourceEdit), got
        assert got.text == RECTANGLE_SIDE_DELETED
        assert got.summary == 'Trimmed: deleted line L1 (it crossed nothing).'
        _runs(got.text)
        stem = _line(T_JUNCTION, 'L2')
        stem_got = resolve_trim_or_delete(
            T_JUNCTION, _xy(), _uv(1.0, -0.5), stem)
        assert isinstance(stem_got, SourceEdit), stem_got
        assert stem_got.text == T_STEM_DELETED
        assert stem_got.summary == (
            'Trimmed: deleted line L2 (it crossed nothing).')
        _runs(stem_got.text)


def test_between_refusal_is_gone():
    import kenforma.ui.sketch_trim as mod
    from pathlib import Path

    assert not hasattr(mod, '_between_refusal')
    text = Path(mod.__file__).read_text(encoding='utf-8')
    assert '_between_refusal' not in text
    assert 'That click is between two crossings.' not in text


def test_a_middle_click_calls_plan_trim(monkeypatch):
    from kenforma.sketch._trim import plan_trim as real_plan

    seen = []

    def wrapped(*args, **kwargs):
        seen.append(True)
        return real_plan(*args, **kwargs)

    monkeypatch.setattr('kenforma.sketch._trim.plan_trim', wrapped)
    l1 = _line(TWO_CUTS, 'L1')
    got = _apply(TWO_CUTS, KIND_TRIM, _uv(1.5, 0.0), l1)
    assert seen, 'plan_trim was not called'
    assert isinstance(got, SourceEdit)
    assert got.summary == 'Trimmed L1 to meet L2 and L3 on XY.'
