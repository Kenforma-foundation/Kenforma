"""
Split of overlay sketch lines.

The viewport is an editor for the file, so the test of a gesture is
what the file says afterwards. Pure Python — no Qt, no OpenCASCADE.
A click on a line splits at the projection. No second cutter is
required. An arc becomes two arcs. A circle takes two points.
"""

from __future__ import annotations

import ast
import math

from kenforma.solver.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import overlay_entities, overlay_lines
from kenforma.ui.sketch_emit import SourceEdit, apply_line
from kenforma.ui.sketch_on_plane import place_on_offset, place_on_standard
from kenforma.ui.sketch_split import (
    KIND_SPLIT, NEEDS_RUN, SplitEdit, apply_split,
    prompt_for_split, resolve_split, _plan_split_on_source,
)
from kenforma.ui.sketch_trim import KIND_SPLIT as TRIM_KIND_SPLIT
from kenforma.ui.sketch_trim import apply_edit


INCH = 0.0254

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

TWO_TEES = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 0.0 * inch, name='D')
    E = sk.point(2.0 * inch, -1.0 * inch, name='E')
    F = sk.point(2.0 * inch, 0.0 * inch, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''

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

BARE = '''\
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
    sk.line(A, B)
    sk.line(C, D)
    sk.line(E, F)
    return sk
'''

NAMED_KW = '''\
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
    sk.line(A, B, name='L1')
    sk.line(C, D, name='L2')
    sk.line(E, F, name='L3')
    return sk
'''

CONSTRUCTION = '''\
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
    CL = sk.construction(L2)
    return sk
'''

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')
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


def _window_run(source):
    """The run ``KenformaMainWindow._run`` uses. Not ``_ran(call=True)``.

    Default ``KenformaRunner`` solves, then each uncalled
    ``@part.sketch`` is built once, off the feature tree. An unsaved
    buffer takes the ``run_source`` branch, which is what ``_run``
    does when the document has no path.
    """
    from kenforma.ui.runner import run_editor_buffer
    return run_editor_buffer(source)


def _ran(source, *, solve=False, call=False):
    """A run of ``source``. The click plans from this and does not re-run it.

    The runner builds each uncalled ``@part.sketch`` once, off the
    feature tree. ``call`` invokes those wrappers instead, which
    registers a sketch feature. The product does not do that.
    """
    from kenforma.runner import KenformaRunner
    result = KenformaRunner(
        solve_sketches=solve, solve_assembly=False,
        build_idle_sketches=True).run_source(source)
    if call and result.success and result.part is not None:
        for value in list(result.namespace.values()):
            if not callable(value):
                continue
            if not getattr(value, '_is_kenforma_sketch', False):
                continue
            if getattr(value, '_last_sketch', None) is None:
                value()
    return result


def _editor_unchanged(source, refusal) -> bool:
    """A refusal does not reach ``replace_spans``. The buffer stays."""
    class _Buf:
        def __init__(self, text):
            self._text = text
            self.calls = []

        def text(self):
            return self._text

        def replace_spans(self, edits, *, label, source_undo=None):
            self.calls.append(label)
            return None

    class _Status:
        def show_error(self, message):
            self.message = message

    buf = _Buf(source)
    host = type('Host', (), {})()
    host._editor = buf
    host._statusbar = _Status()
    host._source_undo = None
    host._dirty = False
    from kenforma.ui.mainwindow import KenformaMainWindow
    wrote = KenformaMainWindow._after_sketch_write(
        host, source, refusal, 'split')
    assert wrote is False
    assert buf.text() == source
    assert buf.calls == []
    assert host._dirty is False
    return True


def _apply(source, uv, line=None, placed=None):
    placed = placed if placed is not None else _xy()
    got = apply_split(source, placed, uv, line, run=_ran(source))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


# ── Geometry ──────────────────────────────────────────────────────────────────

class TestResolveSplit:

    def test_a_click_splits_at_the_projection(self):
        l1 = _line(TWO_CUTS, 'L1')
        left = resolve_split(l1, [], _uv(1.4, 0.0))
        assert isinstance(left, SplitEdit)
        assert abs(left.point_uv[0] - 1.4 * INCH) < 1e-9
        assert abs(left.point_uv[1]) < 1e-9
        right = resolve_split(l1, [], _uv(1.6, 0.0))
        assert abs(right.point_uv[0] - 1.6 * INCH) < 1e-9

    def test_no_second_cutter_is_still_a_split(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = resolve_split(l1, [], _uv(1.5, 0.0))
        assert isinstance(got, SplitEdit)
        assert abs(got.point_uv[0] - 1.5 * INCH) < 1e-9

    def test_a_t_junction_reuses_the_cutter_end(self):
        l1 = _line(TWO_TEES, 'L1')
        others = [item for item in _lines(TWO_TEES) if item.name != 'L1']
        got = resolve_split(l1, others, _uv(1.0, 0.0))
        assert got.reuse_name == 'D'
        far = resolve_split(l1, others, _uv(2.0, 0.0))
        assert far.reuse_name == 'F'

    def test_one_crossing_splits_at_the_click(self):
        l1 = _line(CROSS, 'L1')
        got = resolve_split(l1, [], _uv(1.0, 0.0))
        assert isinstance(got, SplitEdit)
        assert abs(got.point_uv[0] - INCH) < 1e-9

    def test_a_dangling_end_splits_at_the_click(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = resolve_split(l1, [], _uv(0.5, 0.0))
        assert isinstance(got, SplitEdit)
        assert abs(got.point_uv[0] - 0.5 * INCH) < 1e-9

    def test_an_endpoint_is_not_interior(self):
        l1 = _line(CORNER, 'L1')
        got = resolve_split(l1, [], _uv(0.0, 0.0))
        assert isinstance(got, Refusal)
        assert got.message == "That click is on an end, not a point to split at."
        assert got.error_code == 'not_interior'


# ── The write ─────────────────────────────────────────────────────────────────

class TestSplitWritesTwoLines:

    def test_one_line_becomes_two_that_share_a_point(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = _apply(TWO_CUTS, _uv(1.4, 0.0), l1)
        start = got.text.index('@part.sketch(part.XY_plane)')
        end = got.text.index('return sk', start)
        block = got.text[start:end]
        assert 'sk.line(A, B)' not in block
        assert 'sk.line(A, ' in block
        assert 'sk.line(C, D)' in block
        assert 'sk.line(E, F)' in block
        assert 'sk.point(' in block
        assert 'Split' in got.summary
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'A'
        assert kept.end_name != 'B'
        second = next(
            item for item in _lines(got.text)
            if item.start_name == kept.end_name and item.end_name == 'B')
        assert abs(kept.end_uv[0] - 1.4 * INCH) < 1e-6
        assert abs(second.start_uv[0] - 1.4 * INCH) < 1e-6
        assert second.start_name == kept.end_name

    def test_the_nearer_second_crossing_is_the_break(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = _apply(TWO_CUTS, _uv(1.6, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.start_name == 'A'
        assert abs(kept.end_uv[0] - 1.6 * INCH) < 1e-6
        second = next(
            item for item in _lines(got.text)
            if item.start_name == kept.end_name and item.end_name == 'B')
        assert abs(second.start_uv[0] - 1.6 * INCH) < 1e-6

    def test_two_tees_reuse_d(self):
        l1 = _line(TWO_TEES, 'L1')
        got = _apply(TWO_TEES, _uv(1.0, 0.0), l1)
        block = got.text[got.text.index('@part.sketch'):got.text.index('return sk')]
        assert 'sk.line(A, D)' in block
        assert 'sk.line(D, B)' in block
        assert block.count('sk.point(') == 6

    def test_a_bare_line_is_rewritten(self):
        lines = _lines(BARE)
        l1 = lines[0]
        got = _apply(BARE, _uv(1.4, 0.0), l1)
        assert 'sk.line(A, B)' not in got.text
        assert 'sk.line(A, ' in got.text
        assert ', B)' in got.text
        ast.parse(got.text)

    def test_a_name_keyword_is_kept_on_the_first_half(self):
        l1 = _line(NAMED_KW, 'L1')
        got = _apply(NAMED_KW, _uv(1.4, 0.0), l1)
        assert "name='L1'" in got.text
        assert got.text.count("name='L1'") == 1
        assert 'sk.line(A, B, name=' not in got.text

    def test_a_construction_cutter_still_cuts(self):
        l1 = _line(CONSTRUCTION, 'L1')
        got = _apply(CONSTRUCTION, _uv(1.4, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert kept.end_name != 'B'
        assert 'CL = sk.construction(L2)' in got.text

    def test_xz_writes_the_xz_block(self):
        source = TWO_CUTS.replace('part.XY_plane', 'part.XZ_plane')
        placed = place_on_standard('xz')
        l1 = _line(source, 'L1', placed)
        got = _apply(source, _uv(1.4, 0.0), l1, placed)
        assert 'part.XZ_plane' in got.text
        assert 'sk.line(A, B)' not in got.text

    def test_an_offset_plane_writes_that_block(self):
        source = TWO_CUTS.replace(
            'part.XY_plane', 'part.offset_plane(part.XY_plane, offset=1.0 * inch)')
        placed = place_on_offset('xy', INCH)
        l1 = _line(source, 'L1', placed)
        got = _apply(source, _uv(1.4, 0.0), l1, placed)
        assert 'offset_plane' in got.text
        assert 'sk.line(A, B)' not in got.text

    def test_apply_edit_dispatches_the_kind(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = apply_edit(
            TWO_CUTS, _xy(), KIND_SPLIT, _uv(1.4, 0.0), l1, run=_ran(TWO_CUTS))
        assert isinstance(got, SourceEdit)
        assert 'sk.line(A, B)' not in got.text
        assert TRIM_KIND_SPLIT == KIND_SPLIT


class TestRefusals:

    def test_prompt_names_split(self):
        assert prompt_for_split() == (
            'Split: click a line or an arc to break it in two. '
            'A circle takes two clicks. Esc cancels.')

    def test_no_sketch_is_refused(self):
        got = apply_split(PART, _xy(), _uv(1.5, 0.0))
        assert isinstance(got, Refusal)

    def test_source_that_does_not_parse_is_refused(self):
        got = apply_split('def (:\n', _xy(), _uv(1.5, 0.0))
        assert isinstance(got, Refusal)

    def test_a_miss_is_refused(self):
        got = apply_split(TWO_CUTS, _xy(), _uv(5.0, 5.0))
        assert isinstance(got, Refusal)
        assert 'line' in got.message.lower()

    def test_one_crossing_splits_the_line(self):
        l1 = _line(CROSS, 'L1')
        got = _apply(CROSS, _uv(1.0, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert abs(kept.end_uv[0] - INCH) < 1e-6

    def test_a_dangling_end_splits_the_line(self):
        l1 = _line(TWO_CUTS, 'L1')
        got = _apply(TWO_CUTS, _uv(0.5, 0.0), l1)
        kept = next(item for item in _lines(got.text) if item.name == 'L1')
        assert abs(kept.end_uv[0] - 0.5 * INCH) < 1e-6

    def test_a_line_without_a_cutter_still_splits(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.02, 0.0))
        assert isinstance(first, SourceEdit)
        lines = _lines(first.text)
        got = _apply(first.text, (0.01, 0.0), lines[0])
        assert got.text.count('sk.line(') == 2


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
    """Solved length of the line the assignment names, in millimetres."""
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


def _split_at_mid(source):
    got = apply_split(
        source, _xy(), (0.03, 0.0), _line(source, 'L1'), run=_ran(source))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestSplitRewritesConstraintCalls:

    def test_length_becomes_parallel_and_distance_and_is_not_stretched(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.length(L1) == 60 * mm)
    return sk
'''
        got = _split_at_mid(source)
        assert _line_calls(got.text) == [
            'L1 = sk.line(A, C)',
            'L2 = sk.line(C, B)',
        ]
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.horizontal(L1))',
            'sk.constrain(sk.parallel(L1, L2))',
            'sk.constrain(sk.distance(A, B) == 60 * mm)',
        ]
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_parallel_is_kept_and_the_new_piece_is_parallel_too(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 20.0 * mm, name='C')
    D = sk.point(60.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.fixed_point(B))
    sk.constrain(sk.parallel(L1, L2))
    return sk
'''
        got = _split_at_mid(source)
        assert _line_calls(got.text) == [
            'L1 = sk.line(A, E)',
            'L3 = sk.line(E, B)',
            'L2 = sk.line(C, D)',
        ]
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.fixed_point(B))',
            'sk.constrain(sk.parallel(L1, L2))',
            'sk.constrain(sk.parallel(L1, L3))',
        ]
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_equal_is_dropped_and_the_first_piece_is_not_stretched(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 20.0 * mm, name='C')
    D = sk.point(60.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.fixed_point(C))
    sk.constrain(sk.fixed_point(D))
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.equal(L1, L2))
    return sk
'''
        got = _split_at_mid(source)
        assert 'sk.equal' not in got.text
        assert _line_calls(got.text) == [
            'L1 = sk.line(A, E)',
            'L3 = sk.line(E, B)',
            'L2 = sk.line(C, D)',
        ]
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.fixed_point(C))',
            'sk.constrain(sk.fixed_point(D))',
            'sk.constrain(sk.horizontal(L1))',
            'sk.constrain(sk.parallel(L1, L3))',
        ]
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_point_distance_is_kept_and_the_first_piece_is_not_stretched(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 20.0 * mm, name='C')
    D = sk.point(60.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.distance(A, B) == 60 * mm)
    return sk
'''
        got = _split_at_mid(source)
        assert _line_calls(got.text) == [
            'L1 = sk.line(A, E)',
            'L3 = sk.line(E, B)',
            'L2 = sk.line(C, D)',
        ]
        assert _constrain(got.text) == [
            'sk.constrain(sk.fixed_point(A))',
            'sk.constrain(sk.horizontal(L1))',
            'sk.constrain(sk.distance(A, B) == 60 * mm)',
            'sk.constrain(sk.parallel(L1, L3))',
        ]
        assert abs(_span_mm(got.text, 'L1') - 30.0) < 0.5

    def test_an_unknown_constraint_refuses_and_writes_nothing(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.weld(L1))
    return sk
'''
        before = source
        got = apply_split(before, _xy(), (0.03, 0.0), _line(source, 'L1'))
        assert isinstance(got, Refusal)
        assert got.message == (
            "That constraint can't be kept or moved, so nothing was changed.")
        assert got.error_code == 'unreported_constraint'
        assert before == source


class TestSplitSentences:

    def test_a_click_off_an_arc_is_not_on_the_curve(self):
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
        from kenforma.ui.sketch_constraint import overlay_entities
        arc = next(
            item for item in overlay_entities(source, _xy())
            if getattr(item, 'name', '') == 'A1')
        before = source
        got = apply_split(
            before, _xy(), (1.0 * INCH, 2.0 * INCH), arc, run=_ran(source))
        assert isinstance(got, Refusal)
        assert got.message == "That click isn't on the curve."
        assert got.error_code == 'not_on_curve'
        assert before == source

    def test_one_point_on_a_circle_needs_a_second(self):
        source = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    return sk
'''
        from kenforma.ui.sketch_constraint import OverlayCircle, overlay_entities
        circle = next(
            item for item in overlay_entities(source, _xy())
            if isinstance(item, OverlayCircle))
        before = source
        got = apply_split(before, _xy(), (INCH, 0.0), circle)
        assert isinstance(got, Refusal)
        assert got.message == "A circle needs two points to split."
        assert got.error_code == 'needs_second_point'
        assert before == source

    def test_a_taken_name_is_refused(self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.ui.sketch_emit._next_names',
            lambda used, prefix, count: ['L1'])
        before = CROSS
        got = apply_split(
            before, _xy(), _uv(1.0, 0.0), _line(CROSS, 'L1'), run=_ran(CROSS))
        assert isinstance(got, Refusal)
        assert got.message == (
            "That name is already used, so nothing was changed.")
        assert got.error_code == 'name_collision'
        assert before == CROSS


def _function(text, name):
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            segment = ast.get_source_segment(text, node)
            assert segment
            return segment
    raise AssertionError(name)


def _entity(source, name, placed=None):
    from kenforma.ui.sketch_constraint import overlay_entities as entities
    placed = placed if placed is not None else _xy()
    for item in entities(source, placed):
        if getattr(item, 'name', '') == name or getattr(item, 'write_name', '') == name:
            return item
    raise AssertionError(name)


def _exec_sketch(text):
    namespace = {}
    exec(compile(text, '<sketch>', 'exec'), namespace)
    sketch = namespace['sketch']()
    ConstraintSolver().solve(sketch)
    return sketch


class TestSplitInTheSittingFunction:

    def test_added_calls_land_in_the_second_sketch(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def base(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    return sk

@part.sketch(part.XZ_plane)
def side(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.length(L1) == 60 * mm)
    return sk
'''
        from kenforma.ui.sketch_on_plane import place_on_standard
        placed = place_on_standard('xz')
        got = apply_split(
            source, placed, (0.03, 0.0), _entity(source, 'L1', placed),
            run=_ran(source))
        assert isinstance(got, SourceEdit), got
        assert _function(source, 'base') == _function(got.text, 'base')
        assert _function(got.text, 'side') == '''\
def side(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    C = sk.point(30.0 * mm, 0.0 * mm, name='C')
    L1 = sk.line(A, C)
    L2 = sk.line(C, B)
    sk.constrain(sk.parallel(L1, L2))
    sk.constrain(sk.distance(A, B) == 60 * mm)
    return sk'''


class TestNamedKeywordBindsAVariable:

    def test_a_name_keyword_line_executes_and_solves(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    sk.line(A, B, name='L1')
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.fixed_point(B))
    return sk
'''
        got = apply_split(
            source, _xy(), (0.03, 0.0), _entity(source, 'L1'), run=_ran(source))
        assert isinstance(got, SourceEdit), got
        assert "name='L1'" in got.text
        assert 'sk.parallel(L1,' not in got.text
        assert 'sk.parallel(C,' not in got.text
        sketch = _exec_sketch(got.text)
        assert any(item.kind == 'parallel' for item in sketch.constraints)

    def test_a_name_keyword_circle_does_not_bind_point_c(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    C = sk.point(0.0 * mm, 20.0 * mm, name='C')
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    sk.circle(O, 10.0 * mm, name='C')
    sk.constrain(sk.fixed_point(O))
    return sk
'''
        from kenforma.ui.sketch_constraint import OverlayCircle
        circle = next(
            item for item in overlay_entities(source, _xy())
            if isinstance(item, OverlayCircle) and item.kind == 'circle')
        got = apply_split(
            source, _xy(), ((0.01, 0.0), (0.0, 0.01)), circle,
            run=_ran(source))
        assert isinstance(got, SourceEdit), got
        assert 'sk.equal(C,' not in got.text
        assert 'sk.equal(C)' not in got.text
        sketch = _exec_sketch(got.text)
        equal = next(item for item in sketch.constraints if item.kind == 'equal')
        assert equal.lhs is not sketch._points['C']
        assert equal.rhs is not sketch._points['C']


class TestPlanComesFromTheSittingSketch:

    def test_length_on_the_sitting_sketch_is_carried(self, monkeypatch):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def base(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    return sk

@part.sketch(part.XY_plane)
def side(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.length(L1) == 60 * mm)
    return sk

base()
side()
'''
        from kenforma.sketch._split import plan_split as real_plan

        seen = []

        def wrapped(sketch, *args, **kwargs):
            seen.append(sketch.name)
            return real_plan(sketch, *args, **kwargs)

        monkeypatch.setattr('kenforma.sketch._split.plan_split', wrapped)
        got = apply_split(
            source, _xy(), (0.03, 0.0), _entity(source, 'L1'), run=_ran(source))
        assert isinstance(got, SourceEdit), got
        assert seen, 'plan_split was not called; a None plan would hide this'
        assert seen[0] == 'side'
        side = _function(got.text, 'side')
        assert 'sk.distance' in side
        assert 'sk.distance' not in _function(got.text, 'base')
        assert _function(source, 'base') == _function(got.text, 'base')

    def test_a_buffer_that_raises_refuses_and_writes_nothing(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    sk.constrain(sk.fixed_point(A))
    sk.constrain(sk.length(L1) == 60 * mm)
    return sk

raise RuntimeError('cannot build')
'''
        failed = _ran(source)
        line = _entity(source, 'L1')
        for run in (None, failed):
            looked = _plan_split_on_source(
                source, line, (0.03, 0.0), placed=_xy(), run=run)
            assert looked.message == NEEDS_RUN
            assert looked.error_code == 'needs_run'
            got = apply_split(source, _xy(), (0.03, 0.0), line, run=run)
            assert isinstance(got, Refusal)
            assert got.message == (
                'Split needs the file to run first. '
                'Run it (F5), then split again.')
            assert got.error_code == 'needs_run'
        assert _editor_unchanged(source, got)

    def test_an_unmatched_curve_refuses_and_writes_nothing(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(60.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B)
    return sk
'''
        other = source.replace('60.0 * mm', '10.0 * mm')
        other = other.replace('return sk', 'return sk\n\nsketch()\n')
        run = _ran(other)
        assert run.success and run.part is not None
        line = _entity(source, 'L1')
        got = apply_split(source, _xy(), (0.03, 0.0), line, run=run)
        assert isinstance(got, Refusal)
        assert got.message == (
            'Split needs the file to run first. Run it (F5), then split again.')
        assert got.error_code == 'needs_run'
        assert _editor_unchanged(source, got)

    def test_a_never_called_sketch_splits(self):
        """TWO_CUTS is the Sketch-on-Plane emitter's shape: defined, never called."""
        run = _ran(TWO_CUTS)
        assert run.success and run.part is not None
        assert run.idle_sketches
        assert len(run.part._features) == 0
        line = _line(TWO_CUTS, 'L1')
        got = apply_split(TWO_CUTS, _xy(), _uv(1.5, 0.0), line, run=run)
        assert isinstance(got, SourceEdit), got

    def test_an_uncalled_apply_line_splits_after_the_window_run(self):
        first = apply_line(PART, _xy(), (0.0, 0.0), (0.02, 0.0))
        assert isinstance(first, SourceEdit)
        assert 'sketch()' not in first.text
        run = _window_run(first.text)
        assert run.success and run.part is not None
        line = _lines(first.text)[0]
        got = apply_split(first.text, _xy(), (0.01, 0.0), line, run=run)
        assert isinstance(got, SourceEdit), got

    def test_the_idle_build_adds_no_feature(self):
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.runner import KenformaRunner

        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 40.0 * mm, name='C')
    D = sk.point(0.0 * mm, 40.0 * mm, name='D')
    sk.line(A, B, name='L1')
    sk.line(B, C, name='L2')
    sk.line(C, D, name='L3')
    sk.line(D, A, name='L4')
    return sk

part.extrude(profile, depth=10.0 * mm, name='Boss')

@part.sketch(part.XY_plane)
def idle(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    sk.line(A, B, name='L1')
    return sk
'''
        off = KenformaRunner(build_idle_sketches=False).run_source(source)
        on = KenformaRunner(build_idle_sketches=True).run_source(source)
        assert off.success and on.success
        assert not off.idle_sketches
        assert on.idle_sketches
        assert any(key[0] == 'idle' for key in on.idle_sketches)
        assert any(item.kind == 'extrude' for item in on.part._features)
        assert KenformaRunner().run_source(TWO_CUTS).idle_sketches == {}
        assert len(on.part._features) == len(off.part._features) > 0
        assert part_geometry_hash(on.part) == part_geometry_hash(off.part)
        assert [item.name for item in on.part._features] == [
            item.name for item in off.part._features]
        assert set(on.part._face_registry._faces) == set(off.part._face_registry._faces)
        assert on.n_sketches == off.n_sketches >= 1
        assert on.warnings == off.warnings
        assert on.errors == off.errors
        assert dict(on.part._counters) == dict(off.part._counters)
        assert dict(on.part._registry._counters) == dict(off.part._registry._counters)
        assert len(on.part._undo_stack) == len(off.part._undo_stack)

        def _summary(result):
            return '\n'.join(
                line for line in result.summary().splitlines()
                if not line.startswith('Run time:'))

        assert _summary(on) == _summary(off)
        for sketch in on.idle_sketches.values():
            assert sketch._registry is not on.part._registry
        for value in on.namespace.values():
            if getattr(value, '__name__', None) == 'idle':
                assert getattr(value, '_last_sketch', None) is None

    def test_an_idle_body_that_mutates_the_part_is_discarded(self):
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.runner import KenformaRunner

        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 40.0 * mm, name='C')
    D = sk.point(0.0 * mm, 40.0 * mm, name='D')
    sk.line(A, B, name='L1')
    sk.line(B, C, name='L2')
    sk.line(C, D, name='L3')
    sk.line(D, A, name='L4')
    return sk

part.extrude(profile, depth=10.0 * mm, name='Boss')

@part.sketch(part.XY_plane)
def idle(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(8.0 * mm, 0.0 * mm, name='A2')
    C = sk.point(8.0 * mm, 8.0 * mm, name='B2')
    D = sk.point(0.0 * mm, 8.0 * mm, name='C2')
    sk.line(A, B)
    sk.line(B, C)
    sk.line(C, D)
    sk.line(D, A)
    part.extrude(sk, depth=2.0 * mm, name='Sneak')
    return sk
'''
        off = KenformaRunner(build_idle_sketches=False).run_source(source)
        on = KenformaRunner(build_idle_sketches=True).run_source(source)
        assert off.success and on.success
        assert all(key[0] != 'idle' for key in on.idle_sketches)
        assert [item.name for item in on.part._features] == [
            item.name for item in off.part._features]
        assert 'Sneak' not in [item.name for item in on.part._features]
        assert part_geometry_hash(on.part) == part_geometry_hash(off.part)
        assert len(on.part._features) == len(off.part._features)
        assert set(on.part._face_registry._faces) == set(off.part._face_registry._faces)
        assert dict(on.part._counters) == dict(off.part._counters)
        assert dict(on.part._registry._counters) == dict(off.part._registry._counters)

    def test_an_idle_body_that_calls_another_wrapper_is_discarded(self):
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.runner import KenformaRunner

        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 40.0 * mm, name='C')
    D = sk.point(0.0 * mm, 40.0 * mm, name='D')
    sk.line(A, B, name='L1')
    sk.line(B, C, name='L2')
    sk.line(C, D, name='L3')
    sk.line(D, A, name='L4')
    return sk

part.extrude(profile, depth=10.0 * mm, name='Boss')

@part.sketch(part.XY_plane)
def other(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='P')
    B = sk.point(5.0 * mm, 0.0 * mm, name='Q')
    sk.line(A, B, name='L9')
    return sk

@part.sketch(part.XY_plane)
def idle(sk):
    other()
    return sk
'''
        off = KenformaRunner(build_idle_sketches=False).run_source(source)
        on = KenformaRunner(build_idle_sketches=True).run_source(source)
        assert off.success and on.success
        assert all(key[0] != 'idle' for key in on.idle_sketches)
        assert [item.name for item in on.part._features] == [
            item.name for item in off.part._features]
        assert part_geometry_hash(on.part) == part_geometry_hash(off.part)
        assert len(on.part._features) == len(off.part._features)
        assert set(on.part._face_registry._faces) == set(off.part._face_registry._faces)
        assert dict(on.part._counters) == dict(off.part._counters)
        assert dict(on.part._registry._counters) == dict(off.part._registry._counters)
        for value in on.namespace.values():
            if getattr(value, '__name__', None) == 'other':
                assert getattr(value, '_last_sketch', None) is None

    def test_an_idle_build_that_raises_refuses(self):
        source = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    raise RuntimeError('idle build fails')
    return sk
'''
        run = _window_run(source)
        assert run.success and run.part is not None
        got = apply_split(
            source, _xy(), _uv(1.5, 0.0), _line(source, 'L1'), run=run)
        assert isinstance(got, Refusal)
        assert got.message == (
            'Split needs the file to run first. Run it (F5), then split again.')
        assert got.error_code == 'needs_run'
        assert _editor_unchanged(source, got)

    def test_an_arc_split_without_a_plan_reanchors_midpoint(self):
        from kenforma.ui.sketch_source_fate import _action

        assert _action('midpoint', 'split', 'arc') == 'reanchored'
        assert _action('midpoint', 'split', 'circle') == 'reanchored'
        assert _action('length', 'split', 'arc') == 'dropped'
        assert _action('arc_length', 'split', 'arc') == 'dropped'
        assert _action('arc_length', 'shorten', 'arc') == 'dropped'


class TestArcAndCircleWriters:

    def test_an_arc_split_drops_length_adds_equal_and_keeps_radius(self):
        source = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 10.0 * mm, 0.0 * degree, 90.0 * degree)
    sk.constrain(sk.fixed_point(O))
    sk.constrain(sk.length(A1) == 15.7 * mm)
    sk.constrain(sk.radius(A1) == 10.0 * mm)
    return sk
'''
        arc = _entity(source, 'A1')
        angle = math.pi / 4.0
        got = apply_split(
            source, _xy(),
            (0.01 * math.cos(angle), 0.01 * math.sin(angle)), arc,
            run=_ran(source))
        assert isinstance(got, SourceEdit), got
        assert 'sk.length' not in got.text
        assert 'sk.equal' in got.text
        assert 'sk.radius(A1)' in got.text
        sketch = _exec_sketch(got.text)
        kinds = {item.kind for item in sketch.constraints}
        assert 'length' not in kinds
        assert 'equal' in kinds
        assert 'radius' in kinds

    def test_a_circle_split_drops_length_adds_equal_and_keeps_radius(self):
        source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    C1 = sk.circle(O, 10.0 * mm)
    sk.constrain(sk.fixed_point(O))
    sk.constrain(sk.length(C1) == 62.8 * mm)
    sk.constrain(sk.radius(C1) == 10.0 * mm)
    return sk
'''
        circle = _entity(source, 'C1')
        got = apply_split(
            source, _xy(), ((0.01, 0.0), (0.0, 0.01)), circle,
            run=_ran(source))
        assert isinstance(got, SourceEdit), got
        assert 'sk.length' not in got.text
        assert 'sk.equal' in got.text
        assert 'sk.radius' in got.text
        sketch = _exec_sketch(got.text)
        kinds = {item.kind for item in sketch.constraints}
        assert 'length' not in kinds
        assert 'equal' in kinds
        assert 'radius' in kinds


def test_split_after_fillet_skips_live_remnant_names():
    """#3176: fillet radials occupy L0/L5; AST-only minting would collide on L5."""
    from kenforma.runner import KenformaRunner
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from kenforma.units import execute_kenforma_source
    from tests.test_ui_sketch_corner import HV, _named

    l1, l2 = _named(OverlayLine, 'L1', HV), _named(OverlayLine, 'L2', HV)
    fillet = commit_corner(
        HV, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    l3 = _named(OverlayLine, 'L3', fillet.text)
    mid = (
        (l3.start_uv[0] + l3.end_uv[0]) / 2,
        (l3.start_uv[1] + l3.end_uv[1]) / 2,
    )
    got = apply_split(fillet.text, _xy(), mid, l3, run=_ran(fillet.text))
    assert isinstance(got, SourceEdit), got
    assert 'L6 = sk.line(' in got.text
    assert 'L5 = sk.line(' not in got.text
    sketch = execute_kenforma_source(got.text)['profile']()
    assert 'L5' in sketch._lines and 'L6' in sketch._lines
    assert len(sketch._lines) == len(set(sketch._lines))
    result = KenformaRunner().run_source(got.text)
    assert result.success and not result.errors
