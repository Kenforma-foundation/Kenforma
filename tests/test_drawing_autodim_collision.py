"""
tests/test_drawing_autodim_collision.py
=======================================
Tests for the auto-dim layout pass's collision detection.

The layout pass has two halves, and they are tested separately:

  - ``resolve_anchors`` projects each intent's named faces through its
    view to sheet mm. That half needs OCC, and is covered by the
    OCC-gated class at the bottom.
  - ``place_intents`` decides where everything goes given those
    anchors. That half is pure arithmetic, so the bulk of the tests
    here build ``DimensionAnchor`` objects by hand and assert on the
    resulting placements with no view, part or OCC involved.

Footprints come from the same geometry helpers the annotation classes
render from, so a footprint test that passes here is a statement about
what the SVG backend will actually draw.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.autodim import DimensionIntent
from kenforma.drawing.autodim._layout import (
    DimensionAnchor,
    DimensionFootprint,
    Rect,
    footprint_baseline,
    footprint_circular,
    footprint_linear,
    footprints_for_intents,
    overlapping_pairs,
    place_intents,
    value_text_len,
    _DIM_LINE_STACK_STEP_MM,
    _FIRST_DIM_LINE_OFFSET_MM,
    _SHEET_MARGIN_MM,
)


SHEET_W, SHEET_H = 431.8, 279.4


# ── Test helpers ──────────────────────────────────────────────────────────────

def _linear_intent(refs, pos, *, view='top'):
    return DimensionIntent(
        kind='linear', feature_refs=refs, view_name=view, priority=1,
        suggested_pos=pos, rationale='linear test intent',
        suggested_code=(
            'd.annotate(LinearDimension(\n'
            f'    pos=({pos[0]:.3f}, {pos[1]:.3f}),\n'
            '))'
        ),
    )


def _diametral_intent(refs, pos, *, view='top'):
    return DimensionIntent(
        kind='diametral', feature_refs=refs, view_name=view, priority=1,
        suggested_pos=pos, rationale='diametral test intent',
        suggested_code=(
            'd.annotate(DiametralDimension(\n'
            f'    pos=({pos[0]:.3f}, {pos[1]:.3f}),\n'
            '))'
        ),
    )


def _baseline_intent(refs, pos, level, *, view='top', axis='x'):
    return DimensionIntent(
        kind='baseline', feature_refs=refs, view_name=view, priority=1,
        suggested_pos=pos,
        rationale=f'{axis.upper()}-axis hole-pattern position',
        suggested_code=(
            'd.annotate(BaselineDimension(\n'
            f"    axis={axis!r},\n"
            f'    level={level},\n'
            '))'
        ),
    )


def _linear_anchor(a, b, *, view='top'):
    return DimensionAnchor(view_name=view, kind='linear', a=a, b=b,
                           text_len=value_text_len(
                               ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5))


def _circular_anchor(centre, radius, *, view='top'):
    return DimensionAnchor(view_name=view, kind='circular', a=centre,
                           radius=radius,
                           text_len=value_text_len(2 * radius) + 3)


def _baseline_anchor(origin, feature, level, *, view='top', axis='x'):
    return DimensionAnchor(view_name=view, kind='baseline', a=origin,
                           b=feature, axis=axis, level=level, text_len=12)


def _dim_line_perp(intent, anchor):
    """Perpendicular coordinate of a horizontal linear dim's line.

    For the horizontal spans used throughout these tests the dimension
    line sits at the text position's y, so this reads straight off the
    placement.
    """
    return intent.suggested_pos[1]


# ── Rect ──────────────────────────────────────────────────────────────────────

class TestRect:

    def test_around_points(self):
        r = Rect.around([(0, 0), (10, 5)])
        assert (r.x0, r.y0, r.x1, r.y1) == (0, 0, 10, 5)

    def test_around_with_pad(self):
        r = Rect.around([(0, 0), (10, 5)], pad=1.0)
        assert (r.x0, r.y0, r.x1, r.y1) == (-1, -1, 11, 6)

    def test_segment_has_nonzero_thickness(self):
        # A horizontal line still covers area, so a dimension line and
        # a text box sitting exactly on it register as overlapping.
        r = Rect.segment((0, 0), (10, 0))
        assert r.y1 > r.y0

    def test_disjoint_rects_do_not_overlap(self):
        a = Rect(0, 0, 10, 10)
        b = Rect(20, 0, 30, 10)
        assert not a.overlaps(b)

    def test_touching_rects_overlap_within_clearance(self):
        a = Rect(0, 0, 10, 10)
        b = Rect(11, 0, 20, 10)
        assert not a.overlaps(b)
        assert a.overlaps(b, clearance=2.0)

    def test_overlap_is_symmetric(self):
        a = Rect(0, 0, 10, 10)
        b = Rect(5, 5, 15, 15)
        assert a.overlaps(b) and b.overlaps(a)


# ── Footprints ────────────────────────────────────────────────────────────────

class TestFootprints:

    def test_linear_footprint_has_four_parts(self):
        # Two extension lines, the dimension line, the value text.
        fp = footprint_linear((100, 100), (150, 100), (125, 80), 12)
        assert len(fp.rects) == 4

    def test_linear_footprint_covers_the_dimension_line(self):
        # pos 20 mm below the feature → dimension line 20 mm below it,
        # with the extension lines running from just short of the
        # feature (Y14.5 §1.7.8 leaves a visible gap, DIM_EXTENSION_GAP)
        # to just past the dimension line (DIM_EXTENSION_OVERSHOOT).
        from kenforma.drawing.backend._styles import (
            DIM_EXTENSION_GAP, DIM_EXTENSION_OVERSHOOT,
        )
        fp = footprint_linear((100, 100), (150, 100), (125, 80), 12)
        assert fp.bounds.y0 <= 100 - 20 - DIM_EXTENSION_OVERSHOOT
        # Never reaches the feature itself — that gap is deliberate.
        assert fp.bounds.y1 < 100
        assert fp.bounds.y1 >= 100 - DIM_EXTENSION_GAP - 1.0
        assert fp.bounds.x0 <= 100 and fp.bounds.x1 >= 150

    def test_linear_footprint_coincident_endpoints_is_empty(self):
        # The renderer skips a zero-length dimension, so it covers
        # nothing and can never collide.
        fp = footprint_linear((100, 100), (100, 100), (125, 80), 12)
        assert fp.rects == ()
        assert not fp.overlaps(footprint_linear(
            (100, 100), (150, 100), (125, 80), 12))

    def test_circular_footprint_is_leader_plus_text(self):
        fp = footprint_circular((200, 150), 5.0, (230, 180), 12)
        assert len(fp.rects) == 2
        # The leader runs from the circle edge out to the text.
        assert fp.bounds.x1 >= 230 and fp.bounds.y1 >= 180

    def test_circular_footprint_text_on_centre_is_empty(self):
        # _compute_leader_geometry returns None (no leader direction),
        # and the renderer draws nothing.
        fp = footprint_circular((200, 150), 5.0, (200, 150), 12)
        assert fp.rects == ()

    def test_baseline_footprint_rises_with_level(self):
        low  = footprint_baseline((100, 100), (140, 100), 'x', 0, 15.0, 12)
        high = footprint_baseline((100, 100), (140, 100), 'x', 2, 15.0, 12)
        assert high.bounds.y1 > low.bounds.y1

    def test_baseline_footprint_rises_with_base_offset(self):
        near = footprint_baseline((100, 100), (140, 100), 'x', 0, 15.0, 12)
        far  = footprint_baseline((100, 100), (140, 100), 'x', 0, 40.0, 12)
        assert far.bounds.y1 > near.bounds.y1

    def test_empty_footprint_never_overlaps(self):
        empty = DimensionFootprint(elements=())
        solid = footprint_linear((0, 0), (50, 0), (25, 20), 12)
        assert not empty.overlaps(solid)
        assert not solid.overlaps(empty)

    def test_value_text_len_grows_with_magnitude(self):
        assert value_text_len(9.525) < value_text_len(152.400)


# ── Parallel linear dimensions stack ──────────────────────────────────────────

class TestLinearStacking:
    """Three parallel linear dimensions below the same view."""

    def _setup(self):
        # Three horizontal spans sharing a feature line at y=100, all
        # placed below it by the rules' heuristic — so all three land
        # in one lane and must be laddered.
        specs = [
            (('a0', 'a1'), (100.0, 100.0), (120.0, 100.0)),   # span  20
            (('b0', 'b1'), (90.0, 100.0),  (140.0, 100.0)),   # span  50
            (('c0', 'c1'), (80.0, 100.0),  (160.0, 100.0)),   # span  80
        ]
        intents, anchors = [], {}
        for i, (refs, a, b) in enumerate(specs):
            intents.append(_linear_intent(refs, (120.0, 88.0)))
            anchors[i] = _linear_anchor(a, b)
        return intents, anchors

    def test_all_three_end_up_at_distinct_offsets(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        ys = [p.suggested_pos[1] for p in placed]
        assert len(set(ys)) == 3

    def test_no_footprints_overlap_after_placement(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert overlapping_pairs(placed, anchors) == []

    def test_smallest_span_sits_nearest_the_part(self):
        # Y14.5 §1.7.2: the shortest dimension goes closest to the
        # outline, longer ones stack outside it.
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        # The lane is below the part, so "nearer the part" is a larger y.
        by_span = sorted(range(3), key=lambda i: anchors[i].span)
        ys = [placed[i].suggested_pos[1] for i in by_span]
        assert ys == sorted(ys, reverse=True), (
            f'expected span-ascending order to run inward-to-outward; got {ys}'
        )

    def test_spacing_between_rungs_is_uniform(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        ys = sorted(p.suggested_pos[1] for p in placed)
        gaps = [round(b - a, 6) for a, b in zip(ys, ys[1:])]
        assert gaps == [_DIM_LINE_STACK_STEP_MM] * 2

    def test_first_rung_clears_the_part_outline(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        # The features all sit at y=100; the innermost dimension line
        # must stand off by at least the Y14.5 outline gap.
        nearest = max(p.suggested_pos[1] for p in placed)
        assert 100.0 - nearest >= _FIRST_DIM_LINE_OFFSET_MM - 1e-6

    def test_snippet_is_rewritten_to_match_the_new_pos(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        for p in placed:
            assert f'pos=({p.suggested_pos[0]:.3f}, {p.suggested_pos[1]:.3f})' \
                in p.suggested_code

    def test_opposite_sides_are_separate_lanes(self):
        # One dimension below the features, one above: they are not in
        # the same ladder and neither has to move for the other.
        intents = [_linear_intent(('a0', 'a1'), (120.0, 80.0)),
                   _linear_intent(('b0', 'b1'), (120.0, 120.0))]
        anchors = {0: _linear_anchor((100.0, 100.0), (140.0, 100.0)),
                   1: _linear_anchor((100.0, 100.0), (140.0, 100.0))}
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert placed[0].suggested_pos[1] < 100.0
        assert placed[1].suggested_pos[1] > 100.0

    def test_intents_without_anchors_are_untouched(self):
        # An intent whose faces don't project keeps the placement the
        # heuristic pass gave it, rather than being dropped or moved.
        intents, anchors = self._setup()
        del anchors[2]
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert placed[2].suggested_pos == intents[2].suggested_pos
        assert placed[2].suggested_code == intents[2].suggested_code


# ── A dimension that is already clear stays put ───────────────────────────────

class TestAlreadyClearIsNotMoved:

    def test_lone_linear_dimension_keeps_its_position(self):
        intents = [_linear_intent(('a0', 'a1'), (120.0, 70.0))]
        anchors = {0: _linear_anchor((100.0, 100.0), (140.0, 100.0))}
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert placed[0].suggested_pos == (120.0, 70.0)
        assert placed[0].suggested_code == intents[0].suggested_code

    def test_clear_diametral_leader_keeps_its_position(self):
        intents = [_diametral_intent(('Cut1.wall',), (260.0, 190.0))]
        anchors = {0: _circular_anchor((200.0, 150.0), 5.0)}
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert placed[0].suggested_pos == (260.0, 190.0)

    def test_placement_is_idempotent(self):
        # Running the pass over its own output changes nothing.
        intents = [_linear_intent(('a0', 'a1'), (120.0, 88.0)),
                   _linear_intent(('b0', 'b1'), (120.0, 88.0))]
        anchors = {0: _linear_anchor((100.0, 100.0), (120.0, 100.0)),
                   1: _linear_anchor((90.0, 100.0), (140.0, 100.0))}
        once  = place_intents(intents, anchors,
                              sheet_w=SHEET_W, sheet_h=SHEET_H)
        twice = place_intents(once, anchors,
                              sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert [p.suggested_pos for p in twice] == \
               [p.suggested_pos for p in once]


# ── Circular leaders move off dimension lines ─────────────────────────────────

class TestCircularLeaderAvoidance:

    def _setup(self):
        # A linear dimension line runs right through where the
        # diametral leader's text wants to sit.
        linear = _linear_intent(('a0', 'a1'), (200.0, 130.0))
        diam   = _diametral_intent(('Cut1.wall',), (200.0, 130.0))
        anchors = {0: _linear_anchor((160.0, 150.0), (240.0, 150.0)),
                   1: _circular_anchor((200.0, 150.0), 5.0)}
        return [linear, diam], anchors

    def test_leader_starts_out_overlapping(self):
        # Guard the premise: without the pass these two collide.
        intents, anchors = self._setup()
        assert overlapping_pairs(intents, anchors) == [(0, 1)]

    def test_leader_is_moved_off_the_dimension_line(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert placed[1].suggested_pos != intents[1].suggested_pos
        assert overlapping_pairs(placed, anchors) == []

    def test_moved_leader_stays_attached_to_its_circle(self):
        # Whatever direction it picks, the callout must stay near the
        # feature it points at — Y14.5 keeps a leader short.
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        cx, cy = anchors[1].a
        px, py = placed[1].suggested_pos
        assert ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5 <= 60.0

    def test_leader_snippet_rewritten(self):
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        x, y = placed[1].suggested_pos
        assert f'pos=({x:.3f}, {y:.3f})' in placed[1].suggested_code


# ── Baseline chains ───────────────────────────────────────────────────────────

class TestBaselineChains:

    def _setup(self):
        intents = [_baseline_intent(('o', f'f{n}'), (120.0, 120.0), n)
                   for n in range(3)]
        anchors = {n: _baseline_anchor((100.0, 100.0),
                                       (100.0 + 20.0 * (n + 1), 100.0), n)
                   for n in range(3)}
        return intents, anchors

    def test_chain_members_are_not_reported_against_each_other(self):
        # A baseline set shares the datum extension line by design
        # (Y14.5 §1.8.15), so members overlapping each other is not a
        # collision and must not be "fixed".
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert overlapping_pairs(placed, anchors) == []

    def test_chain_gets_an_explicit_base_offset(self):
        # baseline_rule emits no base_offset; the pass writes one so
        # the chain clears the part and any linear ladder below it.
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        for p in placed:
            assert 'base_offset=' in p.suggested_code

    def test_all_members_share_one_base_offset(self):
        # The levels do the stacking; a chain has a single origin.
        from kenforma.drawing.autodim._layout import _base_offset_in
        intents, anchors = self._setup()
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        offsets = {round(_base_offset_in(p.suggested_code), 6) for p in placed}
        assert len(offsets) == 1

    def test_chain_stacks_outside_a_linear_ladder_on_the_same_side(self):
        # Y14.5 §1.7.2: chains go outside the individual dimensions.
        from kenforma.drawing.autodim._layout import _base_offset_in
        intents, anchors = self._setup()
        # Add two linear dims above the same features, forcing a ladder
        # in the lane the baseline chain also occupies.
        intents = list(intents) + [
            _linear_intent(('l0', 'l1'), (120.0, 115.0)),
            _linear_intent(('l2', 'l3'), (120.0, 115.0)),
        ]
        anchors = dict(anchors)
        anchors[3] = _linear_anchor((100.0, 100.0), (130.0, 100.0))
        anchors[4] = _linear_anchor((100.0, 100.0), (160.0, 100.0))
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        outermost_linear = max(placed[3].suggested_pos[1],
                               placed[4].suggested_pos[1])
        chain_level0 = 100.0 + _base_offset_in(placed[0].suggested_code)
        assert chain_level0 > outermost_linear
        assert overlapping_pairs(placed, anchors) == []


# ── Sheet bounds ──────────────────────────────────────────────────────────────

class TestSheetBounds:

    def test_ladder_near_the_edge_stays_on_the_sheet(self):
        # Features close to the bottom edge: the ladder would run off
        # the sheet if it were not clamped.
        intents, anchors = [], {}
        for i, span in enumerate((20.0, 50.0, 80.0)):
            intents.append(_linear_intent((f'a{i}', f'b{i}'), (120.0, 18.0)))
            anchors[i] = _linear_anchor((100.0, 20.0), (100.0 + span, 20.0))
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        for p in placed:
            x, y = p.suggested_pos
            assert _SHEET_MARGIN_MM <= x <= SHEET_W - _SHEET_MARGIN_MM
            assert _SHEET_MARGIN_MM <= y <= SHEET_H - _SHEET_MARGIN_MM

    def test_leader_is_not_pushed_off_the_sheet(self):
        # The circle sits near the right edge, so the candidate
        # directions that reach off-sheet must be rejected.
        linear = _linear_intent(('a0', 'a1'), (400.0, 130.0))
        diam   = _diametral_intent(('Cut1.wall',), (400.0, 130.0))
        anchors = {0: _linear_anchor((380.0, 150.0), (415.0, 150.0)),
                   1: _circular_anchor((400.0, 150.0), 5.0)}
        placed = place_intents([linear, diam], anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        x, y = placed[1].suggested_pos
        assert _SHEET_MARGIN_MM <= x <= SHEET_W - _SHEET_MARGIN_MM
        assert _SHEET_MARGIN_MM <= y <= SHEET_H - _SHEET_MARGIN_MM


# ── Determinism ───────────────────────────────────────────────────────────────

class TestDeterminism:

    def _setup(self):
        intents = [
            _linear_intent(('a0', 'a1'), (120.0, 88.0)),
            _diametral_intent(('Cut1.wall',), (120.0, 88.0)),
            _linear_intent(('b0', 'b1'), (120.0, 88.0)),
            _baseline_intent(('o', 'f1'), (120.0, 120.0), 0),
        ]
        anchors = {
            0: _linear_anchor((100.0, 100.0), (120.0, 100.0)),
            1: _circular_anchor((110.0, 100.0), 4.7625),
            2: _linear_anchor((90.0, 100.0), (150.0, 100.0)),
            3: _baseline_anchor((100.0, 100.0), (140.0, 100.0), 0),
        }
        return intents, anchors

    def test_two_runs_give_identical_output(self):
        intents, anchors = self._setup()
        a = place_intents(intents, anchors, sheet_w=SHEET_W, sheet_h=SHEET_H)
        b = place_intents(intents, anchors, sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert [(p.suggested_pos, p.suggested_code) for p in a] == \
               [(p.suggested_pos, p.suggested_code) for p in b]

    def test_anchor_dict_insertion_order_does_not_matter(self):
        # Guards against a placement decision leaking dict ordering:
        # the same anchors built back-to-front must place identically.
        intents, anchors = self._setup()
        reversed_anchors = {k: anchors[k] for k in reversed(list(anchors))}
        a = place_intents(intents, anchors,
                          sheet_w=SHEET_W, sheet_h=SHEET_H)
        b = place_intents(intents, reversed_anchors,
                          sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert [p.suggested_pos for p in a] == [p.suggested_pos for p in b]

    def test_result_is_a_new_list_and_inputs_are_unmutated(self):
        intents, anchors = self._setup()
        before = [(p.suggested_pos, p.suggested_code) for p in intents]
        placed = place_intents(intents, anchors,
                               sheet_w=SHEET_W, sheet_h=SHEET_H)
        assert placed is not intents
        assert [(p.suggested_pos, p.suggested_code) for p in intents] == before


# ── OCC-gated end-to-end on the bracket ───────────────────────────────────────

try:
    import OCC.Core  # noqa: F401
    OCC_AVAILABLE = True
except ImportError:
    OCC_AVAILABLE = False


@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestCollisionPassOnBracket:
    """End-to-end: run autodim on the bracket and check the placements.

    All nine intents resolve and render. Four of them used to not:
    they anchored on ``Boss1.side_N`` face centroids, and a face
    parallel to the view's look direction projects to a line with no
    centroid, so the anchors raised and ``Drawing.export`` silently
    skipped those dimensions. The span rules now anchor on a bounding
    EDGE of each face, which resolves geometrically rather than
    through the HLR visibility map.
    """

    @pytest.fixture
    def bracket(self):
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.drawing.view import OrthographicView

        bracket_path = (Path(__file__).parent.parent
                        / 'examples' / 'bracket.kenforma')
        if not bracket_path.is_file():
            pytest.skip(f'bracket fixture not at {bracket_path}')
        result = KenformaRunner().run(str(bracket_path))
        if not result.success or result.part is None:
            pytest.skip(f'bracket fixture failed: {result.errors}')

        # Same view placement as the shipped drawings/bracket.kendraw.
        # It matters: the bracket is 101.6 mm tall, so a top view
        # centred at y=220 puts the part's own outline past the
        # sheet's top margin and there is genuinely nowhere on-sheet
        # for a dimension ladder above it.
        d = Drawing(sheet=Sheet.B())
        top = d.view(OrthographicView(
            part=result.part, projection='top', pos=(216, 180)))
        front = d.view(OrthographicView(
            part=result.part, projection='front', pos=(216, 80)))
        return d, result.part, {id(top): 'top', id(front): 'front'}

    def _run(self, bracket):
        from kenforma.drawing.autodim import autodim_drawing
        from kenforma.drawing.autodim._layout import resolve_anchors
        d, part, view_var_map = bracket
        intents, notes = autodim_drawing(d, part, view_var_map=view_var_map)
        anchors = resolve_anchors(intents, drawing=d, part=part,
                                  view_var_map=view_var_map)
        return intents, anchors

    def _render(self, bracket, intents, tmp_path):
        """Paste every suggestion into the drawing and export it."""
        from kenforma.drawing.annotation import (
            DiametralDimension, LinearDimension, BaselineDimension,
            BilateralTol,
        )
        d, part, view_var_map = bracket
        views = {name: v for v in d.views
                 for vid, name in view_var_map.items() if vid == id(v)}
        ns = dict(d=d, part=part,
                  DiametralDimension=DiametralDimension,
                  LinearDimension=LinearDimension,
                  BaselineDimension=BaselineDimension,
                  BilateralTol=BilateralTol,
                  **views)
        for intent in intents:
            exec(intent.suggested_code, ns)
        out = tmp_path / 'bracket_autodim.svg'
        d.export(out)
        return out.read_text(encoding='utf-8')

    def test_resolvable_intents_do_not_overlap(self, bracket):
        intents, anchors = self._run(bracket)
        assert overlapping_pairs(intents, anchors) == []

    def test_every_intent_resolves(self, bracket):
        # Was: four of the nine could not resolve, because the span
        # rules anchored on the centroid of a face seen edge-on. With
        # edge anchors every intent resolves, including the ones on
        # Boss1.side_1, which is back-facing in every orthographic
        # view and so has no visible projection at all.
        intents, anchors = self._run(bracket)
        assert len(intents) == 9
        assert set(anchors) == set(range(9))

    def test_span_dimensions_anchor_on_edges(self, bracket):
        # The specific repair: any intent referencing a side face
        # anchors on one of that face's bounding edges, not on the
        # face itself.
        intents, _ = self._run(bracket)
        side_anchored = [i for i in intents
                         if any(r.startswith('Boss1.side_')
                                for r in i.feature_refs)]
        assert len(side_anchored) == 4
        for intent in side_anchored:
            assert '.edges[' in intent.suggested_code

    def test_every_placement_is_on_the_sheet(self, bracket):
        intents, _ = self._run(bracket)
        for intent in intents:
            x, y = intent.suggested_pos
            assert _SHEET_MARGIN_MM <= x <= 431.8 - _SHEET_MARGIN_MM
            assert _SHEET_MARGIN_MM <= y <= 279.4 - _SHEET_MARGIN_MM

    def test_hole_chain_members_share_one_base_offset(self, bracket):
        # The levels do the stacking within a chain, so every member
        # of the 4-hole chain carries the same base_offset. The two
        # position dims are separate one-level chains with their own
        # offsets, so they are excluded here.
        from kenforma.drawing.autodim._layout import _base_offset_in
        intents, _ = self._run(bracket)
        chain = [i for i in intents
                 if i.kind == 'baseline' and i.feature_refs[0] == 'Cut1.wall']
        assert len(chain) == 3
        offsets = {round(_base_offset_in(i.suggested_code), 6) for i in chain}
        assert len(offsets) == 1

    def test_footprints_resolve_for_every_anchored_intent(self, bracket):
        intents, anchors = self._run(bracket)
        fps = footprints_for_intents(intents, anchors)
        assert set(fps) == set(anchors)
        for fp in fps.values():
            assert fp.rects

    def test_run_is_deterministic(self, bracket):
        first  = self._run(bracket)[0]
        second = self._run(bracket)[0]
        assert [(i.suggested_pos, i.suggested_code) for i in first] == \
               [(i.suggested_pos, i.suggested_code) for i in second]

    def test_suggestions_still_render(self, bracket, tmp_path):
        # Pasting the suggestions into the drawing and exporting must
        # produce a well-formed SVG, as tests/test_drawing_examples
        # does for the shipped .kendraw files.
        from xml.etree import ElementTree as ET
        intents, _ = self._run(bracket)
        svg = self._render(bracket, intents, tmp_path)
        assert len(svg) > 500
        ET.fromstring(svg)      # raises on malformed XML

    def test_every_intent_renders(self, bracket, tmp_path):
        # All nine reach the SVG. `Drawing.export` skips an annotation
        # whose anchors don't resolve rather than raising, so counting
        # the rendered groups is the only way to catch a regression
        # back to silently-dropped dimensions.
        #
        # The Z-axis bbox span is 6.350 mm. The printed value
        # ``6.350 ±0.130`` is wider than that span, so the renderer
        # puts the arrows outside and the group is
        # ``class="linear-dimension narrow-span"``. Counting the exact
        # attribute ``class="linear-dimension"`` dropped that group
        # (8) even though ``last_export_skips`` was empty and the
        # value was on the sheet — the same prefix the baseline and
        # circular counts already use.
        d, part, _ = bracket
        intents, anchors = self._run(bracket)
        svg = self._render(bracket, intents, tmp_path)
        drawn = (svg.count('class="linear-dimension')
                 + svg.count('class="baseline-dimension')
                 + svg.count('class="circular-dimension'))
        assert drawn == len(anchors) == len(intents) == 9

    def test_rendered_values_match_the_intended_values(self, bracket, tmp_path):
        # A dimension that renders the wrong number is worse than one
        # that doesn't render, so pin the values themselves. The two
        # 19.050 position dims are the ones this would catch: as
        # LinearDimensions they measured the 26.941 mm diagonal.
        import re
        intents, _ = self._run(bracket)
        svg = self._render(bracket, intents, tmp_path)
        values = sorted(
            m.split('±')[0].split('&#177;')[0].strip()
            for m in re.findall(r'>([^<>]*(?:±|&#177;)[^<>]*)<', svg)
        )
        assert values == sorted([
            '4× ⌀9.525',            # the count-prefixed hole callout
            '152.400', '101.600', '6.350',      # bbox spans
            '38.100', '76.200', '114.300',      # hole chain
            '19.050', '19.050',                 # pattern position
        ])
