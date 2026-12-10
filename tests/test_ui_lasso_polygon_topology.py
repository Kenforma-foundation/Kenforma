"""Lasso window/crossing topology — cloud tier, no Qt, no GPU.

Window requires the whole projected rectangle inside the stroke; a
concave notch through the interior is not containment. Crossing
accepts a true edge intersection when no vertex or corner is
contained. Visible-only pixel short-circuit, select-through, clip,
and the vectorized device-pixel mask stay on the existing path.
"""

from __future__ import annotations

import inspect

from kenforma.ui.box_select import (
    BoxHit, FaceTarget, InstanceTarget, PickVisible,
    aabb_hits_polygon, aabb_inside_polygon, entirely_discarded, hits,
    is_crossing, lasso_device_mask, point_in_polygon,
)


# C-notch: a 10×10 square missing (4,4)–(6,10). All four corners of
# (2,2,8,8) sit in the fill; the notch still cuts the interior.
NOTCH = (
    (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (6.0, 10.0),
    (6.0, 4.0), (4.0, 4.0), (4.0, 10.0), (0.0, 10.0),
)
NOTCH_SPAN = (2.0, 2.0, 8.0, 8.0)
NOTCH_ARM = (0.5, 5.0, 3.5, 9.0)

# Horizontal strip vs vertical box: a plus. No vertex of either sits
# inside the other; the interiors still overlap.
PLUS_STRIP = ((-2.0, -0.5), (2.0, -0.5), (2.0, 0.5), (-2.0, 0.5))
PLUS_STRIP_CROSSING = ((2.0, -0.5), (2.0, 0.5), (-2.0, 0.5), (-2.0, -0.5))
PLUS_BOX = (-0.5, -2.0, 0.5, 2.0)
PLUS_NEAR = (2.5, -2.0, 3.5, 2.0)
PLUS_ABOVE = (-0.5, 0.6, 0.5, 2.0)

SQUARE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))


def _rev(poly):
    return tuple(reversed(poly))


def _closed(poly):
    return tuple(poly) + (poly[0],)


class TestPublicSignatures:
    """No new parameters. Helpers stay ``(box, polygon) -> bool``."""

    def test_aabb_inside_polygon_is_box_then_polygon(self):
        assert tuple(inspect.signature(aabb_inside_polygon).parameters) == (
            'box', 'polygon')

    def test_aabb_hits_polygon_is_box_then_polygon(self):
        assert tuple(inspect.signature(aabb_hits_polygon).parameters) == (
            'box', 'polygon')


class TestConcaveWindow:
    """The spanning box is not inside the notch; an arm-box is."""

    def test_notch_rejects_a_box_whose_corners_are_all_inside(self):
        corners = ((2.0, 2.0), (2.0, 8.0), (8.0, 2.0), (8.0, 8.0))
        assert all(point_in_polygon(x, y, NOTCH) for x, y in corners) is True
        assert aabb_inside_polygon(NOTCH_SPAN, NOTCH) is False

    def test_a_box_fully_in_one_arm_stays_inside(self):
        assert aabb_inside_polygon(NOTCH_ARM, NOTCH) is True

    def test_hits_window_drops_the_spanning_instance(self):
        body = InstanceTarget(0, 'span', 2.0, 2.0, 8.0, 8.0)
        hit = hits(0, 0, 1, 1, [body], polygon=NOTCH)
        assert hit.crossing is False
        assert hit.empty is True
        assert hit.instances == ()

    def test_hits_window_keeps_the_arm_instance(self):
        body = InstanceTarget(0, 'arm', 0.5, 5.0, 3.5, 9.0)
        hit = hits(0, 0, 1, 1, [body], polygon=NOTCH)
        assert hit.crossing is False
        assert hit.instances == ((0, 'arm'),)

    def test_hits_window_drops_the_spanning_face(self):
        face = FaceTarget(None, 'Pad.top', 5.0, 5.0, 2.0, 2.0, 8.0, 8.0)
        hit = hits(0, 0, 1, 1, [face], polygon=NOTCH)
        assert hit.faces == ()
        assert hit.empty is True


class TestEdgeCrossing:
    """A plus intersects; nearby disjoint rectangles do not."""

    def test_plus_hits_with_no_contained_vertex_or_corner(self):
        corners = ((-0.5, -2.0), (-0.5, 2.0), (0.5, -2.0), (0.5, 2.0))
        assert all(
            point_in_polygon(x, y, PLUS_STRIP) is False for x, y in corners
        ) is True
        assert [
            (x, y) for x, y in PLUS_STRIP
            if PLUS_BOX[0] <= x <= PLUS_BOX[2] and PLUS_BOX[1] <= y <= PLUS_BOX[3]
        ] == []
        assert aabb_hits_polygon(PLUS_BOX, PLUS_STRIP) is True

    def test_a_box_to_the_right_of_the_strip_misses(self):
        assert aabb_hits_polygon(PLUS_NEAR, PLUS_STRIP) is False

    def test_a_box_above_the_strip_misses(self):
        assert aabb_hits_polygon(PLUS_ABOVE, PLUS_STRIP) is False

    def test_hits_crossing_keeps_the_plus_instance(self):
        assert is_crossing(PLUS_STRIP_CROSSING[0][0],
                           PLUS_STRIP_CROSSING[-1][0]) is True
        body = InstanceTarget(0, 'plus', -0.5, -2.0, 0.5, 2.0)
        hit = hits(0, 0, 1, 1, [body], polygon=PLUS_STRIP_CROSSING)
        assert hit.crossing is True
        assert hit.instances == ((0, 'plus'),)

    def test_hits_crossing_misses_the_separated_instance(self):
        body = InstanceTarget(0, 'away', 2.5, -2.0, 3.5, 2.0)
        hit = hits(0, 0, 1, 1, [body], polygon=PLUS_STRIP_CROSSING)
        assert hit.crossing is True
        assert hit.instances == ()
        assert hit.empty is True

    def test_window_stroke_of_the_plus_does_not_contain_the_vertical_box(self):
        assert aabb_inside_polygon(PLUS_BOX, PLUS_STRIP) is False


class TestWindingAndClosure:
    """Even-odd fill and closed edges do not depend on vertex order."""

    def test_reverse_winding_still_rejects_the_notch_span(self):
        assert aabb_inside_polygon(NOTCH_SPAN, _rev(NOTCH)) is False
        assert aabb_inside_polygon(NOTCH_ARM, _rev(NOTCH)) is True

    def test_reverse_winding_still_hits_the_plus(self):
        assert aabb_hits_polygon(PLUS_BOX, _rev(PLUS_STRIP)) is True
        assert aabb_hits_polygon(PLUS_NEAR, _rev(PLUS_STRIP)) is False

    def test_repeated_closing_point_does_not_change_the_notch(self):
        closed = _closed(NOTCH)
        assert aabb_inside_polygon(NOTCH_SPAN, closed) is False
        assert aabb_inside_polygon(NOTCH_ARM, closed) is True

    def test_repeated_closing_point_does_not_change_the_plus(self):
        assert aabb_hits_polygon(PLUS_BOX, _closed(PLUS_STRIP)) is True
        assert aabb_hits_polygon(PLUS_NEAR, _closed(PLUS_STRIP)) is False


class TestConvexAndNested:
    """A convex window still contains; a polygon inside a box is crossing."""

    def test_convex_square_contains_an_inset_box(self):
        assert aabb_inside_polygon((2.0, 2.0, 8.0, 8.0), SQUARE) is True
        assert aabb_hits_polygon((2.0, 2.0, 8.0, 8.0), SQUARE) is True

    def test_polygon_inside_box_is_crossing_not_window(self):
        inner = ((3.0, 3.0), (4.0, 3.0), (4.0, 4.0), (3.0, 4.0))
        outer = (0.0, 0.0, 10.0, 10.0)
        assert aabb_inside_polygon(outer, inner) is False
        assert aabb_hits_polygon(outer, inner) is True

    def test_disjoint_squares_miss_both_tests(self):
        other = ((20.0, 20.0), (30.0, 20.0), (30.0, 30.0), (20.0, 30.0))
        box = (0.0, 0.0, 10.0, 10.0)
        assert aabb_inside_polygon(box, other) is False
        assert aabb_hits_polygon(box, other) is False


class TestBoundaryAndIdentical:
    """Closed tests: a matching box is in; a shared edge is a crossing hit."""

    def test_identical_square_is_window_and_crossing(self):
        box = (0.0, 0.0, 10.0, 10.0)
        assert aabb_inside_polygon(box, SQUARE) is True
        assert aabb_hits_polygon(box, SQUARE) is True

    def test_a_shared_vertical_edge_is_crossing_not_window(self):
        # Box sits on the square's right edge; interiors do not overlap.
        touching = (10.0, 2.0, 20.0, 8.0)
        assert aabb_inside_polygon(touching, SQUARE) is False
        assert aabb_hits_polygon(touching, SQUARE) is True

    def test_a_box_just_off_the_shared_edge_misses(self):
        apart = (10.5, 2.0, 20.0, 8.0)
        assert aabb_inside_polygon(apart, SQUARE) is False
        assert aabb_hits_polygon(apart, SQUARE) is False


class TestDegenerate:
    """Unreadable or short strokes are a miss, matching point_in_polygon."""

    def test_empty_polygon_is_a_miss(self):
        box = (0.0, 0.0, 1.0, 1.0)
        assert aabb_inside_polygon(box, ()) is False
        assert aabb_hits_polygon(box, ()) is False
        assert aabb_inside_polygon(box, []) is False
        assert aabb_hits_polygon(box, []) is False

    def test_two_points_are_not_a_window(self):
        box = (0.0, 0.0, 1.0, 1.0)
        stroke = ((0.0, 0.0), (1.0, 0.0))
        assert aabb_inside_polygon(box, stroke) is False

    def test_two_points_still_hit_when_a_vertex_sits_in_the_box(self):
        """Pre-existing refusal: a 2-point stroke is not a lasso, but a
        vertex in the AABB still counted as crossing."""
        assert aabb_hits_polygon(
            (0.0, 0.0, 1.0, 1.0), ((0.5, 0.5), (2.0, 2.0))) is True
        assert aabb_hits_polygon(
            (0.0, 0.0, 1.0, 1.0), ((2.0, 2.0), (3.0, 3.0))) is False

    def test_none_is_a_miss(self):
        box = (0.0, 0.0, 1.0, 1.0)
        assert aabb_inside_polygon(box, None) is False
        assert aabb_hits_polygon(box, None) is False

    def test_non_finite_vertices_are_a_miss(self):
        box = (0.0, 0.0, 1.0, 1.0)
        nan_stroke = ((0.0, 0.0), (1.0, 0.0), (float('nan'), 1.0))
        inf_stroke = ((0.0, 0.0), (1.0, 0.0), (float('inf'), 1.0))
        assert aabb_inside_polygon(box, nan_stroke) is False
        assert aabb_hits_polygon(box, nan_stroke) is False
        assert aabb_inside_polygon(box, inf_stroke) is False
        assert aabb_hits_polygon(box, inf_stroke) is False

    def test_hits_falls_back_to_the_rectangle_when_the_stroke_is_short(self):
        body = InstanceTarget(0, 'body', 2.0, 2.0, 4.0, 4.0)
        hit = hits(0, 0, 10, 10, [body], polygon=((0.0, 0.0), (1.0, 0.0)))
        assert hit.crossing is False
        assert hit.instances == ((0, 'body'),)


class TestFiniteCoordinates:
    """Integer counterexamples stay stable at other finite scales."""

    def test_scaled_notch_still_rejects_the_span(self):
        scale = 1.0e6
        poly = tuple((x * scale, y * scale) for x, y in NOTCH)
        span = tuple(v * scale for v in NOTCH_SPAN)
        arm = tuple(v * scale for v in NOTCH_ARM)
        assert aabb_inside_polygon(span, poly) is False
        assert aabb_inside_polygon(arm, poly) is True

    def test_scaled_plus_still_hits(self):
        scale = 1.0e6
        poly = tuple((x * scale, y * scale) for x, y in PLUS_STRIP)
        box = tuple(v * scale for v in PLUS_BOX)
        near = tuple(v * scale for v in PLUS_NEAR)
        assert aabb_hits_polygon(box, poly) is True
        assert aabb_hits_polygon(near, poly) is False

    def test_tiny_plus_still_hits(self):
        scale = 1.0e-6
        poly = tuple((x * scale, y * scale) for x, y in PLUS_STRIP)
        box = tuple(v * scale for v in PLUS_BOX)
        assert aabb_hits_polygon(box, poly) is True
        assert aabb_inside_polygon(box, poly) is False


class TestHitsRouting:
    """PickVisible, select-through, and clip keep their existing split."""

    def test_visible_only_window_still_requires_the_whole_box(self):
        body = InstanceTarget(0, 'span', 2.0, 2.0, 8.0, 8.0)
        visible = PickVisible(instances=frozenset({0}))
        hit = hits(0, 0, 1, 1, [body], visible=visible, polygon=NOTCH)
        assert hit.crossing is False
        assert hit.instances == ()

    def test_visible_only_window_keeps_a_fully_contained_arm(self):
        body = InstanceTarget(0, 'arm', 0.5, 5.0, 3.5, 9.0)
        visible = PickVisible(instances=frozenset({0}))
        hit = hits(0, 0, 1, 1, [body], visible=visible, polygon=NOTCH)
        assert hit.instances == ((0, 'arm'),)

    def test_visible_only_crossing_keeps_a_listed_target_without_geometry(self):
        """The buffer already clipped the stroke; crossing does not re-test."""
        body = InstanceTarget(0, 'plus', -0.5, -2.0, 0.5, 2.0)
        visible = PickVisible(instances=frozenset({0}))
        hit = hits(0, 0, 1, 1, [body], visible=visible,
                   polygon=PLUS_STRIP_CROSSING)
        assert hit.crossing is True
        assert hit.instances == ((0, 'plus'),)

    def test_visible_only_drops_an_unlisted_plus_without_select_through(self):
        body = InstanceTarget(0, 'plus', -0.5, -2.0, 0.5, 2.0)
        visible = PickVisible(instances=frozenset())
        hit = hits(0, 0, 1, 1, [body], visible=visible,
                   polygon=PLUS_STRIP_CROSSING)
        assert hit.crossing is True
        assert hit.instances == ()
        assert hit.empty is True

    def test_select_through_crossing_uses_the_edge_intersection(self):
        body = InstanceTarget(0, 'plus', -0.5, -2.0, 0.5, 2.0)
        visible = PickVisible(instances=frozenset())
        hit = hits(0, 0, 1, 1, [body], visible=visible, select_through=True,
                   polygon=PLUS_STRIP_CROSSING)
        assert hit.crossing is True
        assert hit.instances == ((0, 'plus'),)

    def test_select_through_window_still_rejects_the_notch_span(self):
        body = InstanceTarget(0, 'span', 2.0, 2.0, 8.0, 8.0)
        visible = PickVisible(instances=frozenset({0}))
        hit = hits(0, 0, 1, 1, [body], visible=visible, select_through=True,
                   polygon=NOTCH)
        assert hit.crossing is False
        assert hit.instances == ()

    def test_a_discarded_box_stays_gone_with_select_through(self):
        gone = InstanceTarget(
            0, 'gone', -0.5, -2.0, 0.5, 2.0,
            world_min=(0.0, 0.0, 1.0), world_max=(1.0, 1.0, 2.0))
        stay = InstanceTarget(
            1, 'stay', -0.5, -2.0, 0.5, 2.0,
            world_min=(-1.0, -1.0, -1.0), world_max=(1.0, 1.0, 1.0))
        plane = (0.0, 0.0, 1.0, 0.0)
        assert entirely_discarded(gone.world_min, gone.world_max, plane) is True
        assert entirely_discarded(stay.world_min, stay.world_max, plane) is False
        for flag in (False, True):
            hit = hits(0, 0, 1, 1, [gone, stay], select_through=flag,
                       clip_plane=plane, polygon=PLUS_STRIP_CROSSING)
            assert hit.instances == ((1, 'stay'),)

    def test_an_empty_hit_is_still_the_miss_tuple(self):
        hit = BoxHit()
        assert hit.empty is True
        assert hit.faces == ()
        assert hit.instances == ()
        assert hit.edges == ()
        assert hit.crossing is False


class TestDeviceMaskUnchanged:
    """The vectorized pixel mask is not rewritten as per-pixel Python."""

    def test_lasso_device_mask_is_a_numpy_bool_grid(self):
        poly = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
        packed = lasso_device_mask(poly, 10.0, 2.0, 20, 20)
        assert packed is not None
        gx, gy, mask = packed
        assert gx == 0
        assert gy == 0
        assert mask.dtype.kind == 'b'
        assert bool(mask.any()) is True
