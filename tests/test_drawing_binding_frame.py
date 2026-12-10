"""
tests/test_drawing_binding_frame.py
====================================
Tests for ``kenforma.drawing.binding._frame`` — the sketch-2D → world-mm
conversion that every geometric prediction starts from.

Pure Python; no OCC. The conventions asserted here are the ones
``kenforma.export.step`` builds with, so a change on either side that
breaks agreement should fail here:

    XY @ off → (x, y, off)
    XZ @ off → (x, off, y)
    YZ @ off → (off, x, y)

plus the extrusion rule: a feature's ``direction`` string is resolved
against the *sketch plane's normal*, not against world axes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from kenforma.drawing.binding._frame import (
    extrude_axis,
    lift_point,
    lift_vector,
    outward_side_normal_2d,
    polygon_signed_area,
    sketch_frame,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@dataclass
class _MockPlane:
    plane: str = 'XY'
    offset: float = 0.0     # SI metres, like ReferencePlane


@dataclass
class _MockNode:
    kind: str
    params: dict
    name: str = 'sk'


class _MockPart:
    def __init__(self, **sketches):
        self._feature_index = dict(sketches)


def _part_with_sketch(plane='XY', offset_si=0.0, sketch_obj=None):
    params = {'plane_obj': _MockPlane(plane, offset_si)}
    if sketch_obj is not None:
        params['sketch'] = sketch_obj
    return _MockPart(sk0=_MockNode(kind='sketch', params=params, name='sk0'))


# ── Frame resolution ──────────────────────────────────────────────────────────

class TestSketchFrame:
    def test_xy_plane_axes(self):
        f = sketch_frame('sk0', _part_with_sketch('XY'))
        assert f.origin == (0.0, 0.0, 0.0)
        assert f.ax_x == (1.0, 0.0, 0.0)
        assert f.ax_y == (0.0, 1.0, 0.0)
        assert f.normal == (0.0, 0.0, 1.0)

    def test_xz_plane_maps_sketch_y_to_world_z(self):
        f = sketch_frame('sk0', _part_with_sketch('XZ'))
        assert f.ax_x == (1.0, 0.0, 0.0)
        assert f.ax_y == (0.0, 0.0, 1.0)
        assert f.normal == (0.0, 1.0, 0.0)

    def test_yz_plane_maps_sketch_x_to_world_y(self):
        f = sketch_frame('sk0', _part_with_sketch('YZ'))
        assert f.ax_x == (0.0, 1.0, 0.0)
        assert f.ax_y == (0.0, 0.0, 1.0)
        assert f.normal == (1.0, 0.0, 0.0)

    def test_offset_pushes_origin_along_the_normal_in_mm(self):
        # ReferencePlane.offset is SI metres; the frame works in mm.
        f = sketch_frame('sk0', _part_with_sketch('XY', offset_si=0.00635))
        assert f.origin[2] == pytest.approx(6.35)

    def test_offset_on_xz_pushes_along_world_y(self):
        f = sketch_frame('sk0', _part_with_sketch('XZ', offset_si=0.010))
        assert f.origin == pytest.approx((0.0, 10.0, 0.0))

    def test_unknown_sketch_is_none(self):
        assert sketch_frame('nope', _part_with_sketch()) is None

    def test_empty_name_is_none(self):
        assert sketch_frame('', _part_with_sketch()) is None

    def test_unsupported_plane_is_none(self):
        assert sketch_frame('sk0', _part_with_sketch('ISO')) is None

    def test_falls_back_to_the_sketch_objects_own_plane(self):
        # Sketches built by older code paths may carry no ReferencePlane.
        class _Sketch:
            class _P:
                value = 'XZ'
            _plane = _P()
        part = _MockPart(sk0=_MockNode(
            kind='sketch', params={'sketch': _Sketch()}, name='sk0'))
        f = sketch_frame('sk0', part)
        assert f.normal == (0.0, 1.0, 0.0)


# ── Lifting ───────────────────────────────────────────────────────────────────

class TestLift:
    def test_lift_point_on_xy(self):
        f = sketch_frame('sk0', _part_with_sketch('XY'))
        assert lift_point(f, 3.0, 4.0, 5.0) == pytest.approx((3.0, 4.0, 5.0))

    def test_lift_point_on_xz_swaps_y_and_z(self):
        f = sketch_frame('sk0', _part_with_sketch('XZ'))
        # sketch (3, 4) at 5 along the normal → world (3, 5, 4)
        assert lift_point(f, 3.0, 4.0, 5.0) == pytest.approx((3.0, 5.0, 4.0))

    def test_lift_point_on_yz(self):
        f = sketch_frame('sk0', _part_with_sketch('YZ'))
        assert lift_point(f, 3.0, 4.0, 5.0) == pytest.approx((5.0, 3.0, 4.0))

    def test_lift_point_includes_the_plane_offset(self):
        f = sketch_frame('sk0', _part_with_sketch('XY', offset_si=0.002))
        assert lift_point(f, 1.0, 1.0, 0.0) == pytest.approx((1.0, 1.0, 2.0))

    def test_lift_vector_ignores_origin(self):
        f = sketch_frame('sk0', _part_with_sketch('XY', offset_si=0.5))
        assert lift_vector(f, 1.0, 0.0) == pytest.approx((1.0, 0.0, 0.0))

    def test_lift_vector_on_yz(self):
        f = sketch_frame('sk0', _part_with_sketch('YZ'))
        assert lift_vector(f, 0.0, 1.0) == pytest.approx((0.0, 0.0, 1.0))


# ── Direction resolution ──────────────────────────────────────────────────────

class TestExtrudeAxis:
    def test_parallel_direction_follows_the_normal(self):
        f = sketch_frame('sk0', _part_with_sketch('XY'))
        assert extrude_axis(f, '+Z') == (0.0, 0.0, 1.0)

    def test_antiparallel_direction_flips_the_normal(self):
        f = sketch_frame('sk0', _part_with_sketch('XY'))
        assert extrude_axis(f, '-Z') == (0.0, 0.0, -1.0)

    def test_direction_is_relative_to_the_plane_not_the_world(self):
        # '+Z' on a YZ-plane sketch extrudes along world +X, because
        # that is the plane's normal. This is the case that made
        # coffee_mug's handle predict 33 mm up the world z-axis.
        f = sketch_frame('sk0', _part_with_sketch('YZ'))
        assert extrude_axis(f, '+Z') == (1.0, 0.0, 0.0)

    def test_perpendicular_direction_falls_back_to_the_normal(self):
        # FeatureEvaluator._extrude warns and builds along +normal;
        # the prediction has to agree with what actually gets built.
        f = sketch_frame('sk0', _part_with_sketch('XY'))
        assert extrude_axis(f, '+X') == (0.0, 0.0, 1.0)

    def test_unrecognised_direction_falls_back_to_the_normal(self):
        f = sketch_frame('sk0', _part_with_sketch('XZ'))
        assert extrude_axis(f, 'sideways') == (0.0, 1.0, 0.0)


# ── Polygon helpers ───────────────────────────────────────────────────────────

class TestPolygonHelpers:
    CCW_SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]

    def test_signed_area_positive_for_ccw(self):
        assert polygon_signed_area(self.CCW_SQUARE) == pytest.approx(100.0)

    def test_signed_area_negative_for_cw(self):
        assert polygon_signed_area(
            list(reversed(self.CCW_SQUARE))) == pytest.approx(-100.0)

    def test_signed_area_zero_for_degenerate(self):
        assert polygon_signed_area(
            [(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)]) == pytest.approx(0.0)

    def test_ccw_bottom_edge_points_down(self):
        # Walking (0,0) → (10,0) with the interior above, outward is -y.
        assert outward_side_normal_2d(0.0, 0.0, 10.0, 0.0,
                                      ccw=True) == pytest.approx((0.0, -1.0))

    def test_ccw_right_edge_points_right(self):
        assert outward_side_normal_2d(10.0, 0.0, 10.0, 10.0,
                                      ccw=True) == pytest.approx((1.0, 0.0))

    def test_cw_winding_flips_the_normal(self):
        assert outward_side_normal_2d(0.0, 0.0, 10.0, 0.0,
                                      ccw=False) == pytest.approx((0.0, 1.0))

    def test_normal_is_unit_length_for_a_diagonal_edge(self):
        n = outward_side_normal_2d(0.0, 0.0, 3.0, 4.0, ccw=True)
        assert math.hypot(*n) == pytest.approx(1.0)

    def test_zero_length_edge_is_none(self):
        assert outward_side_normal_2d(1.0, 1.0, 1.0, 1.0, ccw=True) is None

    def test_every_outward_normal_points_away_from_the_centroid(self):
        poly = self.CCW_SQUARE
        cx = sum(x for x, _ in poly) / len(poly)
        cy = sum(y for _, y in poly) / len(poly)
        for i in range(len(poly)):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % len(poly)]
            nx, ny = outward_side_normal_2d(x0, y0, x1, y1, ccw=True)
            mid = (0.5 * (x0 + x1), 0.5 * (y0 + y1))
            # The outward normal must have a positive component along
            # (midpoint - centroid).
            assert (mid[0] - cx) * nx + (mid[1] - cy) * ny > 0
