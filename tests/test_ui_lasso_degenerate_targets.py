"""Zero-area lasso targets — #3763 follow-up, cloud tier, no Qt, no GPU.

Window containment of a line is the whole span, not the endpoints.
A chord through a C-notch is not inside. Crossing and window share
the closed-boundary rule. Length tolerance is
``max(1e-12, 64 ulps of |coordinate|)``: that is float rounding of
widget pixels, not a screen-pixel hit slop. Existing positive-area
notch / plus cases live in ``test_ui_lasso_polygon_topology.py``.
"""

from __future__ import annotations

import inspect
import math

from kenforma.ui.box_select import (
    FaceTarget, InstanceTarget, PickVisible,
    aabb_hits_polygon, aabb_inside_polygon, hits, is_crossing,
    point_in_polygon,
)


# C-notch: 10×10 square missing (4,4)–(6,10). Horizontal line (2,8)–(8,8)
# has both endpoints in the fill and its middle in the hole.
NOTCH = (
    (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (6.0, 10.0),
    (6.0, 4.0), (4.0, 4.0), (4.0, 10.0), (0.0, 10.0),
)
NOTCH_LINE = (2.0, 8.0, 8.0, 8.0)
NOTCH_ARM_LINE = (0.5, 8.0, 3.5, 8.0)
NOTCH_POINT = (2.0, 8.0, 2.0, 8.0)
NOTCH_HOLE_POINT = (5.0, 8.0, 5.0, 8.0)
NOTCH_MOUTH_POINT = (5.0, 10.0, 5.0, 10.0)
NOTCH_BOUNDARY_LINE = (0.0, 0.0, 10.0, 0.0)
NOTCH_CORNER = (0.0, 0.0, 0.0, 0.0)

SQUARE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

# 1e-6 px is well above 64 ulps at a 1e6-pixel pan (~8e-9) and well
# above the 1e-12 floor, so it stays geometrically separated.
_SEPARATION = 1.0e-6
_PAN = (1.0e6, 2.0e5)


def _rev(poly):
    return tuple(reversed(poly))


def _closed(poly):
    return tuple(poly) + (poly[0],)


def _swap_xy_poly(poly):
    return tuple((y, x) for x, y in poly)


def _swap_xy_box(box):
    x0, y0, x1, y1 = box
    return (y0, x0, y1, x1)


def _shift_poly(poly, dx, dy):
    return tuple((x + dx, y + dy) for x, y in poly)


def _shift_box(box, dx, dy):
    x0, y0, x1, y1 = box
    return (x0 + dx, y0 + dy, x1 + dx, y1 + dy)


def _scale_poly(poly, s):
    return tuple((x * s, y * s) for x, y in poly)


def _scale_box(box, s):
    return tuple(v * s for v in box)


def _rtl(poly):
    """Same cycle, first vertex right of the last so hits() is crossing."""
    pts = tuple(poly)
    return pts[1:] + pts[:1]


class TestPublicSignatures:
    """No new parameters. Helpers stay ``(box, polygon) -> bool``."""

    def test_aabb_inside_polygon_is_box_then_polygon(self):
        assert tuple(inspect.signature(aabb_inside_polygon).parameters) == (
            'box', 'polygon')

    def test_aabb_hits_polygon_is_box_then_polygon(self):
        assert tuple(inspect.signature(aabb_hits_polygon).parameters) == (
            'box', 'polygon')

    def test_hits_polygon_keyword_is_unchanged(self):
        assert 'polygon' in inspect.signature(hits).parameters
        assert inspect.signature(hits).parameters['polygon'].kind == (
            inspect.Parameter.KEYWORD_ONLY)

    def test_private_geometry_helpers_are_not_public(self):
        import kenforma.ui.box_select as box_select
        public = {name for name in dir(box_select) if not name.startswith('_')}
        assert 'aabb_inside_polygon' in public
        assert 'aabb_hits_polygon' in public
        assert 'segment_inside_polygon' not in public
        assert 'segment_meet_ts' not in public
        assert 'len_eps' not in public
        assert 'GEOM_EPS' not in public


class TestZeroAreaWindow:
    """A line through a notch is not contained; a span in one arm is."""

    def test_horizontal_line_through_the_notch_is_not_inside(self):
        x0, y0, x1, y1 = NOTCH_LINE
        assert point_in_polygon(x0, y0, NOTCH) is True
        assert point_in_polygon(x1, y1, NOTCH) is True
        assert point_in_polygon(5.0, 8.0, NOTCH) is False
        assert aabb_inside_polygon(NOTCH_LINE, NOTCH) is False

    def test_vertical_rotated_equivalent_is_not_inside(self):
        poly = _swap_xy_poly(NOTCH)
        box = _swap_xy_box(NOTCH_LINE)
        assert aabb_inside_polygon(box, poly) is False

    def test_a_line_wholly_in_one_arm_is_inside(self):
        assert aabb_inside_polygon(NOTCH_ARM_LINE, NOTCH) is True

    def test_a_point_in_the_arm_is_inside(self):
        assert aabb_inside_polygon(NOTCH_POINT, NOTCH) is True

    def test_a_line_on_a_shared_boundary_is_inside(self):
        assert aabb_inside_polygon(NOTCH_BOUNDARY_LINE, NOTCH) is True

    def test_a_point_on_a_boundary_corner_is_inside(self):
        assert aabb_inside_polygon(NOTCH_CORNER, NOTCH) is True

    def test_a_line_crossing_only_the_hole_between_endpoints_is_not_inside(
            self):
        # Same topology as NOTCH_LINE: the only exit is the notch.
        assert aabb_inside_polygon((2.0, 8.0, 8.0, 8.0), NOTCH) is False

    def test_hits_window_drops_the_spanning_line(self):
        body = InstanceTarget(0, 'span_line', 2.0, 8.0, 8.0, 8.0)
        hit = hits(0, 0, 1, 1, [body], polygon=NOTCH)
        assert hit.crossing is False
        assert hit.empty is True
        assert hit.instances == ()

    def test_hits_window_keeps_the_arm_line(self):
        body = InstanceTarget(0, 'arm_line', 0.5, 8.0, 3.5, 8.0)
        hit = hits(0, 0, 1, 1, [body], polygon=NOTCH)
        assert hit.crossing is False
        assert hit.instances == ((0, 'arm_line'),)

    def test_hits_window_drops_a_face_whose_extent_is_the_notch_line(self):
        face = FaceTarget(None, 'Pad.top', 5.0, 8.0, 2.0, 8.0, 8.0, 8.0)
        hit = hits(0, 0, 1, 1, [face], polygon=NOTCH)
        assert hit.faces == ()
        assert hit.empty is True

    def test_an_unbounded_face_at_the_hole_is_not_inside(self):
        face = FaceTarget(None, 'Pad.top', 5.0, 8.0)
        assert face.box == (5.0, 8.0, 5.0, 8.0)
        hit = hits(0, 0, 1, 1, [face], polygon=NOTCH)
        assert hit.faces == ()


class TestNotchPointAndBoundaryCrossing:
    """A hole point misses; boundary corner and collinear overlap hit."""

    def test_a_point_in_the_notch_is_not_inside(self):
        assert point_in_polygon(5.0, 8.0, NOTCH) is False
        assert aabb_inside_polygon(NOTCH_HOLE_POINT, NOTCH) is False
        assert aabb_hits_polygon(NOTCH_HOLE_POINT, NOTCH) is False

    def test_a_point_in_the_mouth_of_the_c_is_not_on_the_stroke(self):
        assert aabb_inside_polygon(NOTCH_MOUTH_POINT, NOTCH) is False
        assert aabb_hits_polygon(NOTCH_MOUTH_POINT, NOTCH) is False

    def test_a_boundary_corner_is_a_crossing_hit(self):
        assert aabb_hits_polygon(NOTCH_CORNER, NOTCH) is True
        assert aabb_hits_polygon((10.0, 10.0, 10.0, 10.0), NOTCH) is True
        assert aabb_hits_polygon((6.0, 4.0, 6.0, 4.0), NOTCH) is True

    def test_a_mid_edge_point_is_a_crossing_hit(self):
        assert aabb_hits_polygon((5.0, 0.0, 5.0, 0.0), NOTCH) is True
        assert aabb_inside_polygon((5.0, 0.0, 5.0, 0.0), NOTCH) is True

    def test_collinear_overlap_of_a_line_on_an_edge_is_crossing(self):
        assert aabb_hits_polygon(NOTCH_BOUNDARY_LINE, NOTCH) is True
        # Overlap plus an outside extension: still a closed hit.
        assert aabb_hits_polygon((-5.0, 0.0, 5.0, 0.0), SQUARE) is True
        assert aabb_inside_polygon((-5.0, 0.0, 5.0, 0.0), SQUARE) is False

    def test_a_line_on_the_square_edge_is_window_and_crossing(self):
        edge = (10.0, 2.0, 10.0, 8.0)
        assert aabb_inside_polygon(edge, SQUARE) is True
        assert aabb_hits_polygon(edge, SQUARE) is True

    def test_reverse_winding_keeps_zero_area_results(self):
        rev = _rev(NOTCH)
        assert aabb_inside_polygon(NOTCH_LINE, rev) is False
        assert aabb_inside_polygon(NOTCH_ARM_LINE, rev) is True
        assert aabb_inside_polygon(NOTCH_HOLE_POINT, rev) is False
        assert aabb_hits_polygon(NOTCH_CORNER, rev) is True
        assert aabb_hits_polygon(NOTCH_BOUNDARY_LINE, rev) is True

    def test_repeated_closing_point_keeps_zero_area_results(self):
        closed = _closed(NOTCH)
        assert aabb_inside_polygon(NOTCH_LINE, closed) is False
        assert aabb_inside_polygon(NOTCH_ARM_LINE, closed) is True
        assert aabb_inside_polygon(NOTCH_HOLE_POINT, closed) is False
        assert aabb_hits_polygon(NOTCH_CORNER, closed) is True
        assert aabb_hits_polygon((-5.0, 0.0, 5.0, 0.0), _closed(SQUARE)) is True

    def test_reverse_and_closed_together(self):
        poly = _closed(_rev(NOTCH))
        assert aabb_inside_polygon(NOTCH_LINE, poly) is False
        assert aabb_hits_polygon(NOTCH_CORNER, poly) is True


class TestTranslatedAndScaled:
    """Pan and finite zoom must not invent a pixel of hit slop."""

    def test_panned_notch_line_is_still_not_inside(self):
        dx, dy = _PAN
        poly = _shift_poly(NOTCH, dx, dy)
        line = _shift_box(NOTCH_LINE, dx, dy)
        arm = _shift_box(NOTCH_ARM_LINE, dx, dy)
        hole = _shift_box(NOTCH_HOLE_POINT, dx, dy)
        corner = _shift_box(NOTCH_CORNER, dx, dy)
        assert aabb_inside_polygon(line, poly) is False
        assert aabb_inside_polygon(arm, poly) is True
        assert aabb_inside_polygon(hole, poly) is False
        assert aabb_hits_polygon(corner, poly) is True

    def test_panned_vertical_equivalent_is_still_not_inside(self):
        dx, dy = _PAN
        poly = _shift_poly(_swap_xy_poly(NOTCH), dx, dy)
        box = _shift_box(_swap_xy_box(NOTCH_LINE), dx, dy)
        assert aabb_inside_polygon(box, poly) is False

    def test_large_scale_notch_line_is_still_not_inside(self):
        scale = 1.0e6
        poly = _scale_poly(NOTCH, scale)
        line = _scale_box(NOTCH_LINE, scale)
        arm = _scale_box(NOTCH_ARM_LINE, scale)
        assert aabb_inside_polygon(line, poly) is False
        assert aabb_inside_polygon(arm, poly) is True

    def test_tiny_scale_notch_line_is_still_not_inside(self):
        scale = 1.0e-6
        poly = _scale_poly(NOTCH, scale)
        line = _scale_box(NOTCH_LINE, scale)
        arm = _scale_box(NOTCH_ARM_LINE, scale)
        hole = _scale_box(NOTCH_HOLE_POINT, scale)
        assert aabb_inside_polygon(line, poly) is False
        assert aabb_inside_polygon(arm, poly) is True
        assert aabb_inside_polygon(hole, poly) is False

    def test_almost_touching_point_below_the_square_misses(self):
        gap = _SEPARATION
        point = (5.0, -gap, 5.0, -gap)
        assert aabb_inside_polygon(point, SQUARE) is False
        assert aabb_hits_polygon(point, SQUARE) is False

    def test_almost_touching_line_below_the_square_misses(self):
        gap = _SEPARATION
        line = (2.0, -gap, 8.0, -gap)
        assert aabb_inside_polygon(line, SQUARE) is False
        assert aabb_hits_polygon(line, SQUARE) is False

    def test_panned_almost_touching_point_still_misses(self):
        dx, dy = _PAN
        gap = _SEPARATION
        poly = _shift_poly(SQUARE, dx, dy)
        point = _shift_box((5.0, -gap, 5.0, -gap), dx, dy)
        assert aabb_inside_polygon(point, poly) is False
        assert aabb_hits_polygon(point, poly) is False

    def test_near_collinear_outside_line_is_not_on_the_boundary(self):
        # Parallel to the bottom edge, 1e-6 px south: not collinear
        # contact. Inflating the area epsilon to ~1e-5 would take it.
        gap = _SEPARATION
        line = (2.0, -gap, 8.0, -gap)
        assert aabb_hits_polygon(line, SQUARE) is False
        assert aabb_inside_polygon(line, SQUARE) is False

    def test_a_true_touch_at_the_same_gap_scale_still_hits(self):
        # Control: the actual shared edge, not the offset copy.
        assert aabb_hits_polygon((2.0, 0.0, 8.0, 0.0), SQUARE) is True
        assert aabb_inside_polygon((2.0, 0.0, 8.0, 0.0), SQUARE) is True

    def test_length_eps_stays_subpixel_after_a_large_pan(self):
        mag = max(abs(_PAN[0] + 10.0), abs(_PAN[1] + 10.0))
        le = max(1e-12, 64.0 * math.ulp(mag))
        assert le < 1.0e-6
        assert le < _SEPARATION
        assert _SEPARATION > le * 10.0


class TestHitsCrossingParity:
    """Crossing still keeps a line that merely touches the stroke."""

    def test_crossing_keeps_the_notch_line(self):
        stroke = _rtl(NOTCH)
        assert is_crossing(stroke[0][0], stroke[-1][0]) is True
        body = InstanceTarget(0, 'span_line', 2.0, 8.0, 8.0, 8.0)
        hit = hits(0, 0, 1, 1, [body], polygon=stroke)
        assert hit.crossing is True
        assert hit.instances == ((0, 'span_line'),)

    def test_crossing_keeps_a_boundary_point(self):
        stroke = _rtl(SQUARE)
        assert is_crossing(stroke[0][0], stroke[-1][0]) is True
        body = InstanceTarget(0, 'corner', 0.0, 0.0, 0.0, 0.0)
        hit = hits(0, 0, 1, 1, [body], polygon=stroke)
        assert hit.crossing is True
        assert hit.instances == ((0, 'corner'),)

    def test_crossing_drops_the_hole_point(self):
        stroke = _rtl(NOTCH)
        body = InstanceTarget(0, 'hole', 5.0, 8.0, 5.0, 8.0)
        hit = hits(0, 0, 1, 1, [body], polygon=stroke)
        assert hit.crossing is True
        assert hit.instances == ()
        assert hit.empty is True

    def test_visible_only_window_still_rejects_the_notch_line(self):
        body = InstanceTarget(0, 'span_line', 2.0, 8.0, 8.0, 8.0)
        visible = PickVisible(instances=frozenset({0}))
        hit = hits(0, 0, 1, 1, [body], visible=visible, polygon=NOTCH)
        assert hit.crossing is False
        assert hit.instances == ()

    def test_select_through_window_still_rejects_the_notch_line(self):
        body = InstanceTarget(0, 'span_line', 2.0, 8.0, 8.0, 8.0)
        visible = PickVisible(instances=frozenset({0}))
        hit = hits(0, 0, 1, 1, [body], visible=visible, select_through=True,
                   polygon=NOTCH)
        assert hit.crossing is False
        assert hit.instances == ()
