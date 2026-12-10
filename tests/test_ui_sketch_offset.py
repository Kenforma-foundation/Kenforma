"""
Offset Entities writer: preview, flip, and one SourceEdit.

No Qt. The kernel already offsets lines, arcs, and circles; this
file pins the source write, the live preview polylines, and the
refusals the window shows.
"""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.context_menu import TIP_SKETCH_OFFSET, TIP_SKETCH_OFFSET_EMPTY
from kenforma.ui.sketch_offset import (
    ACTION_TEXT, DEFAULT_DISTANCE_M, HINT_EMPTY_SELECTION,
    HINT_NOT_A_LENGTH, HINT_PREVIEW_REFUSAL, HINT_ZERO_DISTANCE,
    MSG_EMPTY_SELECTION, MSG_NOT_A_LENGTH, MSG_ZERO_DISTANCE,
    REVERSE_LABEL, WINDOW_TITLE, commit_offset, default_side,
    distance_label, file_length_unit, flip_side, offset_targets,
    preview_polylines,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source


RECT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
'''

LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    sk.line(A, B)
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


def _lines(source):
    return _entities(source, OverlayLine)


class TestOffsetTargets:

    def test_points_are_dropped(self):
        items = _entities(RECT)
        points = [item for item in items if isinstance(item, OverlayPoint)]
        assert points
        got = offset_targets(items)
        assert got
        assert all(isinstance(item, OverlayLine) for item in got)

    def test_closed_rectangle_defaults_outward(self):
        assert default_side(_lines(RECT)) == 'outward'

    def test_open_line_defaults_left(self):
        assert default_side(_lines(LINE)) == 'left'

    def test_flip_side_pairs(self):
        assert flip_side('outward') == 'inward'
        assert flip_side('left') == 'right'


class TestPreview:

    def test_outward_rectangle_grows(self):
        chains = preview_polylines(_lines(RECT), 0.002, 'outward')
        assert not isinstance(chains, Refusal), chains
        assert len(chains) >= 4
        xs = [pt[0] for chain in chains for pt in chain]
        assert min(xs) < -0.001
        assert max(xs) > 0.041

    def test_flip_moves_the_other_way(self):
        outward = preview_polylines(_lines(RECT), 0.002, 'outward')
        inward = preview_polylines(_lines(RECT), 0.002, 'inward')
        assert not isinstance(outward, Refusal), outward
        assert not isinstance(inward, Refusal), inward
        out_xs = [pt[0] for chain in outward for pt in chain]
        in_xs = [pt[0] for chain in inward for pt in chain]
        assert min(out_xs) < min(in_xs)

    def test_zero_distance_is_refused(self):
        got = preview_polylines(_lines(RECT), 0.0, 'outward')
        assert isinstance(got, Refusal)
        assert got.message == MSG_ZERO_DISTANCE
        assert got.fix == HINT_ZERO_DISTANCE

    def test_empty_selection_is_refused(self):
        got = preview_polylines((), DEFAULT_DISTANCE_M, 'outward')
        assert isinstance(got, Refusal)
        assert got.message == MSG_EMPTY_SELECTION
        assert got.fix == HINT_EMPTY_SELECTION

    def test_decision_5_strings_are_pinned(self):
        assert WINDOW_TITLE == 'Offset Entities'
        assert ACTION_TEXT == '&Offset Entities'
        assert REVERSE_LABEL == 'Reverse'
        assert distance_label('mm') == 'Distance (mm)'
        assert DEFAULT_DISTANCE_M == 0.002
        assert TIP_SKETCH_OFFSET == (
            'Offset the selected chain. The distance in the file updates '
            'the copies on the next run.')
        assert MSG_EMPTY_SELECTION == TIP_SKETCH_OFFSET_EMPTY
        assert MSG_EMPTY_SELECTION == (
            'Select a sketch line, arc, or circle chain first.')
        assert MSG_ZERO_DISTANCE == (
            'Offset distance must be a non-zero finite length.')
        assert MSG_NOT_A_LENGTH == 'Offset distance must be a length.'
        assert HINT_EMPTY_SELECTION == (
            'Click the entities, then Offset Entities.')
        assert HINT_NOT_A_LENGTH == 'Enter a non-zero distance.'
        assert HINT_ZERO_DISTANCE == 'Enter a distance greater than zero.'
        assert HINT_PREVIEW_REFUSAL == 'Change the distance or Reverse.'


class TestCommit:

    def test_writes_the_kernel_call_and_import(self):
        got = commit_offset(RECT, _xy(), _lines(RECT), 0.002, 'outward')
        assert not isinstance(got, Refusal), got
        assert 'from kenforma.sketch.offset import offset_entities' in got.text
        assert "offset_entities(sk, [L1, L2, L3, L4], 2.0 * mm, side='outward')" in got.text
        assert 'Offset 4 entities outward by 2.0 * mm.' == got.summary
        ns = execute_kenforma_source(got.text)
        sketch = ns['profile']()
        assert sketch.n_entities > 8

    def test_flip_writes_inward(self):
        got = commit_offset(RECT, _xy(), _lines(RECT), 0.002, 'inward')
        assert not isinstance(got, Refusal), got
        assert "side='inward'" in got.text

    def test_names_a_bare_line(self):
        line = _lines(LINE)[0]
        assert line.name == ''
        got = commit_offset(LINE, _xy(), (line,), 0.002, 'left')
        assert not isinstance(got, Refusal), got
        assert 'L0 = sk.line(A, B)' in got.text
        assert "offset_entities(sk, [L0], 2.0 * mm, side='left')" in got.text

    def test_nothing_selected_is_refused(self):
        got = commit_offset(RECT, _xy(), (), 0.002, 'outward')
        assert isinstance(got, Refusal)
        assert got.message == MSG_EMPTY_SELECTION

    def test_collapse_is_refused_with_no_edit(self):
        got = commit_offset(RECT, _xy(), _lines(RECT), 0.011, 'inward')
        assert isinstance(got, Refusal)
        assert got.message == 'inward offset collapses a segment'
        assert got.fix == HINT_PREVIEW_REFUSAL

    def test_file_unit_follows_the_import(self):
        assert file_length_unit(RECT) == 'mm'

    def test_offset_after_fillet_skips_live_remnant_names(self):
        """#3176: fillet remnants are not in the AST; offset must not reuse them."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.sketch_constraint import OverlayLine
        from kenforma.ui.sketch_corner import CornerPlan, commit_corner
        from tests.test_ui_sketch_corner import HV, _named

        l1, l2 = _named(OverlayLine, 'L1', HV), _named(OverlayLine, 'L2', HV)
        fillet = commit_corner(
            HV, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
        assert not isinstance(fillet, Refusal), fillet
        l3 = _named(OverlayLine, 'L3', fillet.text)
        got = commit_offset(fillet.text, _xy(), (l3,), 0.002, 'left')
        assert not isinstance(got, Refusal), got
        sketch = execute_kenforma_source(got.text)['profile']()
        assert len(sketch._lines) == len(set(sketch._lines))
        assert 'L5' in sketch._lines and 'L0' in sketch._lines
        result = KenformaRunner().run_source(got.text)
        assert result.success and not result.errors
