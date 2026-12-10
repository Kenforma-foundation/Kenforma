"""
tests/test_drawing_autodim_catalog.py
=====================================
Tests for Phase D4.2.a — feature catalog.

Two layers:

  1. Pure-Python tests on the grouping/detection helpers. Use synthetic
     ``cyl_attrs`` / ``plane_attrs`` lists shaped like ``occ_face_attrs``
     output, so no OCC is needed. These run in the sandbox.

  2. OCC-gated end-to-end tests that build a catalog from a real Part
     (the bracket fixture). Skipped if OCC isn't importable.
"""

from __future__ import annotations

import math
import pytest

from kenforma.drawing.autodim import (
    FeatureCatalog,
    CylindricalFeature,
    LinearEdgeFeature,
    HolePattern,
    RADIUS_TOLERANCE_MM,
    AXIS_PARALLEL_DOT,
    PATTERN_SPACING_TOLERANCE_MM,
    PATTERN_MIN_HOLES,
)
from kenforma.drawing.autodim._catalog import (
    _group_cylinders_by_radius,
    _identify_linear_edges,
    _identify_hole_patterns,
    _normalize,
    _dot,
    _axes_parallel,
    _combine_bboxes,
)


# ── Vector primitives ─────────────────────────────────────────────────────────

class TestVectorPrimitives:

    def test_normalize_unit_vector_unchanged(self):
        assert _normalize((1, 0, 0)) == (1.0, 0.0, 0.0)

    def test_normalize_scales_to_unit(self):
        result = _normalize((2, 0, 0))
        assert result == (1.0, 0.0, 0.0)

    def test_normalize_zero_vector_returns_zero(self):
        # Doesn't raise; returns the zero vector.
        assert _normalize((0, 0, 0)) == (0.0, 0.0, 0.0)

    def test_dot_orthogonal(self):
        assert _dot((1, 0, 0), (0, 1, 0)) == 0.0

    def test_dot_parallel(self):
        assert _dot((2, 0, 0), (3, 0, 0)) == 6.0

    def test_axes_parallel_same_direction(self):
        assert _axes_parallel((1, 0, 0), (1, 0, 0), AXIS_PARALLEL_DOT)

    def test_axes_parallel_opposite_direction(self):
        # Sense-agnostic: cylinder axes don't have an "outward" direction.
        assert _axes_parallel((1, 0, 0), (-1, 0, 0), AXIS_PARALLEL_DOT)

    def test_axes_parallel_perpendicular_rejected(self):
        assert not _axes_parallel((1, 0, 0), (0, 1, 0), AXIS_PARALLEL_DOT)

    def test_axes_parallel_slightly_off_rejected(self):
        # 5° off — too far for the engineering-grade threshold.
        a = (1.0, 0.0, 0.0)
        # Rotated 5° in the XY plane: (cos 5°, sin 5°, 0) ≈ (0.996, 0.087, 0)
        b = (math.cos(math.radians(5)), math.sin(math.radians(5)), 0.0)
        assert not _axes_parallel(a, b, AXIS_PARALLEL_DOT)


# ── _combine_bboxes ───────────────────────────────────────────────────────────

class TestCombineBboxes:

    def test_empty_returns_zeros(self):
        assert _combine_bboxes([]) == (0, 0, 0, 0, 0, 0)

    def test_single_bbox_passthrough(self):
        bbox = (1, 2, 3, 4, 5, 6)
        assert _combine_bboxes([bbox]) == bbox

    def test_two_bboxes_unioned(self):
        a = (0, 0, 0, 10, 10, 10)
        b = (5, -5, 5, 20, 5, 15)
        assert _combine_bboxes([a, b]) == (0, -5, 0, 20, 10, 15)

    def test_none_entries_skipped(self):
        a = (0, 0, 0, 10, 10, 10)
        assert _combine_bboxes([None, a, None]) == a


# ── _group_cylinders_by_radius ────────────────────────────────────────────────

class TestGroupCylindersByRadius:

    def _attr(self, radius, axis=(0, 0, 1), point=(0, 0, 0), bbox=(0, 0, 0, 1, 1, 1)):
        return {
            'kind': 'cylinder', 'radius': radius,
            'axis': axis, 'point': point, 'bbox': bbox,
        }

    def test_singletons_three_groups(self):
        result = _group_cylinders_by_radius([
            ('a', self._attr(3)),
            ('b', self._attr(5)),
            ('c', self._attr(7)),
        ])
        assert len(result) == 3
        assert {f.radius_mm for f in result} == {3, 5, 7}

    def test_duplicate_radii_group(self):
        result = _group_cylinders_by_radius([
            ('a', self._attr(4.7625, point=(10, 0, 0))),
            ('b', self._attr(4.7625, point=(20, 0, 0))),
            ('c', self._attr(4.7625, point=(30, 0, 0))),
            ('d', self._attr(4.7625, point=(40, 0, 0))),
        ])
        assert len(result) == 1
        assert result[0].count == 4
        assert result[0].radius_mm == 4.7625
        # Centroids preserved per face.
        assert len(result[0].centroids) == 4

    def test_radii_within_tolerance_group(self):
        # Radii differ by 1 nm — should still group.
        result = _group_cylinders_by_radius([
            ('a', self._attr(4.7625)),
            ('b', self._attr(4.7625 + 1e-9)),
        ])
        assert len(result) == 1

    def test_radii_beyond_tolerance_split(self):
        # 4.7625 vs 4.8 — clearly different features.
        result = _group_cylinders_by_radius([
            ('a', self._attr(4.7625)),
            ('b', self._attr(4.8)),
        ])
        assert len(result) == 2

    def test_perpendicular_axes_split(self):
        # Same radius, perpendicular axes → two features (a hole through
        # the X face is different from a hole through the Y face).
        result = _group_cylinders_by_radius([
            ('a', self._attr(5, axis=(1, 0, 0))),
            ('b', self._attr(5, axis=(0, 1, 0))),
        ])
        assert len(result) == 2

    def test_antiparallel_axes_group(self):
        # Same radius, anti-parallel axes (one (0,0,1), other (0,0,-1))
        # → ONE feature. Cylinder axes are sense-agnostic.
        result = _group_cylinders_by_radius([
            ('a', self._attr(5, axis=(0, 0, 1))),
            ('b', self._attr(5, axis=(0, 0, -1))),
        ])
        assert len(result) == 1

    def test_face_ids_sorted_alphabetically(self):
        # Stability: same input shape → same catalog every run.
        result = _group_cylinders_by_radius([
            ('zebra', self._attr(5)),
            ('apple', self._attr(5)),
            ('mango', self._attr(5)),
        ])
        assert result[0].named_faces == ('apple', 'mango', 'zebra')
        assert result[0].representative_face == 'apple'

    def test_centroid_order_matches_face_order(self):
        # After sorting by face_id, centroids should follow.
        result = _group_cylinders_by_radius([
            ('zebra', self._attr(5, point=(99, 0, 0))),
            ('apple', self._attr(5, point=(11, 0, 0))),
        ])
        # named_faces sorted to ('apple', 'zebra'); centroids should match.
        assert result[0].named_faces == ('apple', 'zebra')
        assert result[0].centroids[0] == (11, 0, 0)
        assert result[0].centroids[1] == (99, 0, 0)


# ── _identify_linear_edges ────────────────────────────────────────────────────

class TestIdentifyLinearEdges:

    def _plane(self, normal, point):
        return {
            'kind': 'plane',
            'normal': normal, 'point': point,
            'bbox': None,
        }

    def test_bounding_box_six_faces_three_dimensions(self):
        # A standard box: 6 planar faces, 3 axis dimensions.
        # X spans -50 to +50, Y spans -25 to +25, Z spans 0 to 10.
        plane_attrs = [
            ('Face.left',   self._plane((-1, 0, 0), (-50, 0, 5))),
            ('Face.right',  self._plane(( 1, 0, 0), ( 50, 0, 5))),
            ('Face.front',  self._plane((0, -1, 0), (0, -25, 5))),
            ('Face.back',   self._plane((0,  1, 0), (0,  25, 5))),
            ('Face.bottom', self._plane((0, 0, -1), (0, 0,  0))),
            ('Face.top',    self._plane((0, 0,  1), (0, 0, 10))),
        ]
        result = _identify_linear_edges(plane_attrs)
        assert len(result) == 3
        by_axis = {e.axis: e for e in result}
        assert by_axis['x'].distance_mm == 100.0
        assert by_axis['y'].distance_mm == 50.0
        assert by_axis['z'].distance_mm == 10.0

    def test_no_planes_no_features(self):
        assert _identify_linear_edges([]) == []

    def test_only_one_axis_has_pair(self):
        # Only X has +/- normals; no Y or Z pair → 1 feature.
        plane_attrs = [
            ('left',  self._plane((-1, 0, 0), (-10, 0, 0))),
            ('right', self._plane(( 1, 0, 0), ( 10, 0, 0))),
            # Slanted face — not parallel to any principal axis.
            ('weird', self._plane((0.7, 0.7, 0), (5, 5, 0))),
        ]
        result = _identify_linear_edges(plane_attrs)
        assert len(result) == 1
        assert result[0].axis == 'x'
        assert result[0].distance_mm == 20.0

    def test_face_ids_in_pair_geometrically_ordered(self):
        # named_faces is (low_geometric, high_geometric) — the face at
        # the smaller axis-projection comes first. This is critical for
        # pattern_position_rule which uses named_faces[0] as the
        # geometric-low datum.
        # Input: 'zebra_left' has normal=-X at point=(-10,0,0)
        #        'apple_right' has normal=+X at point=(10,0,0)
        # Geometric: zebra is the X-low face (negative projection),
        # apple is the X-high face. So the expected order is
        # ('zebra_left', 'apple_right') NOT alphabetical.
        plane_attrs = [
            ('zebra_left',  self._plane((-1, 0, 0), (-10, 0, 0))),
            ('apple_right', self._plane(( 1, 0, 0), ( 10, 0, 0))),
        ]
        result = _identify_linear_edges(plane_attrs)
        assert result[0].named_faces == ('zebra_left', 'apple_right')

    def test_face_ids_geometric_ordering_when_alpha_disagrees(self):
        # Pinning test: name 'side_1' geometrically at X-high vs 'side_3'
        # at X-low. Alphabetical: ('side_1', 'side_3'). Geometric:
        # ('side_3', 'side_1'). Geometric must win — this is what
        # pattern_position_rule needs to choose the right datum.
        plane_attrs = [
            ('side_3', self._plane((-1, 0, 0), (-10, 0, 0))),    # X-low
            ('side_1', self._plane(( 1, 0, 0), ( 10, 0, 0))),    # X-high
        ]
        result = _identify_linear_edges(plane_attrs)
        # If we'd kept alphabetical ordering, this would be
        # ('side_1', 'side_3'). Geometric gives:
        assert result[0].named_faces == ('side_3', 'side_1')

    def test_dimensionable_default_true(self):
        # All planes named → result is dimensionable.
        # 'left' has normal=-X at (-10,0,0); 'right' has normal=+X at (10,0,0).
        # Expected geometric order: ('left', 'right') — low projection first.
        plane_attrs = [
            ('left',  self._plane((-1, 0, 0), (-10, 0, 0))),
            ('right', self._plane(( 1, 0, 0), ( 10, 0, 0))),
        ]
        result = _identify_linear_edges(plane_attrs)
        assert result[0].dimensionable is True
        assert result[0].named_faces == ('left', 'right')


class TestIdentifyLinearEdgesWithUnnamed:
    """Arc B: linear edges should also be identified when the bounding
    planar faces are unnamed (NamedFace matcher couldn't assign them).
    These come through as ``dimensionable=False`` with ``named_faces=None``."""

    def _plane(self, normal, point):
        return {
            'kind': 'plane',
            'normal': normal, 'point': point,
            'bbox': None,
        }

    def test_unnamed_pair_marked_unaddressable(self):
        # No named planes; only unmatched OCC planes form the pair.
        unnamed = [
            (None, self._plane((-1, 0, 0), (0, 0, 0))),
            (None, self._plane(( 1, 0, 0), (152.4, 0, 0))),
        ]
        result = _identify_linear_edges([], unnamed)
        assert len(result) == 1
        assert result[0].axis == 'x'
        assert result[0].distance_mm == pytest.approx(152.4)
        assert result[0].dimensionable is False
        assert result[0].named_faces is None

    def test_mixed_named_z_unnamed_x(self):
        # Z bounded by named planes (dimensionable),
        # X bounded by unnamed planes (unaddressable).
        named_planes = [
            ('Boss1.bottom', self._plane((0, 0, -1), (0, 0, 0))),
            ('Boss1.top',    self._plane((0, 0,  1), (0, 0, 6.35))),
        ]
        unnamed_planes = [
            (None, self._plane((-1, 0, 0), (0, 0, 0))),
            (None, self._plane(( 1, 0, 0), (152.4, 0, 0))),
            (None, self._plane((0, -1, 0), (0, 0, 0))),
            (None, self._plane((0,  1, 0), (0, 101.6, 0))),
        ]
        result = _identify_linear_edges(named_planes, unnamed_planes)
        by_axis = {e.axis: e for e in result}
        assert by_axis['z'].dimensionable is True
        assert by_axis['z'].named_faces == ('Boss1.bottom', 'Boss1.top')
        assert by_axis['x'].dimensionable is False
        assert by_axis['x'].named_faces is None
        assert by_axis['x'].distance_mm == pytest.approx(152.4)
        assert by_axis['y'].dimensionable is False
        assert by_axis['y'].distance_mm == pytest.approx(101.6)

    def test_named_preferred_over_unnamed_at_same_projection(self):
        # If a named plane and an unnamed plane are coincident, the
        # named one wins so the resulting feature is dimensionable.
        # (Coincident-plane case is unusual but possible after booleans.)
        named_planes = [
            ('Boss1.right', self._plane(( 1, 0, 0), (10, 0, 0))),
            ('Boss1.left',  self._plane((-1, 0, 0), (-10, 0, 0))),
        ]
        unnamed_planes = [
            # Same +X extreme as Boss1.right.
            (None, self._plane(( 1, 0, 0), (10, 0, 0))),
        ]
        result = _identify_linear_edges(named_planes, unnamed_planes)
        assert len(result) == 1
        assert result[0].dimensionable is True
        assert 'Boss1.right' in result[0].named_faces

    def test_empty_unnamed_list_safe(self):
        # Passing None or [] for unnamed_plane_attrs should be safe.
        named = [
            ('left',  self._plane((-1, 0, 0), (-10, 0, 0))),
            ('right', self._plane(( 1, 0, 0), ( 10, 0, 0))),
        ]
        result_none = _identify_linear_edges(named, None)
        result_empty = _identify_linear_edges(named, [])
        assert len(result_none) == 1
        assert len(result_empty) == 1
        assert result_none[0].dimensionable is True
        assert result_empty[0].dimensionable is True


# ── _identify_hole_patterns ───────────────────────────────────────────────────

class TestIdentifyHolePatterns:

    def _cyl_feature(self, *, count, centroids, radius=4.7625, axis=(0, 0, 1)):
        return CylindricalFeature(
            named_faces=tuple(f'Hole{i}.wall' for i in range(count)),
            radius_mm=radius,
            axis=axis,
            centroids=tuple(centroids),
            bbox=(0, 0, 0, 0, 0, 0),
        )

    def test_four_holes_aligned_along_x(self):
        cyl = self._cyl_feature(
            count=4,
            centroids=[(0, 10, 0), (20, 10, 0), (40, 10, 0), (60, 10, 0)],
        )
        result = _identify_hole_patterns([cyl])
        assert len(result) == 1
        assert result[0].pattern_axis == 'x'
        assert result[0].spacings_mm == (20, 20, 20)
        assert result[0].is_evenly_spaced

    def test_uneven_spacing_still_a_pattern(self):
        # Pattern detection succeeds; is_evenly_spaced reports False.
        # (Auto-dim still wants to chain these — they're linearly arranged.)
        cyl = self._cyl_feature(
            count=3,
            centroids=[(0, 10, 0), (15, 10, 0), (45, 10, 0)],
        )
        result = _identify_hole_patterns([cyl])
        assert len(result) == 1
        assert result[0].spacings_mm == (15, 30)
        assert not result[0].is_evenly_spaced

    def test_two_hole_minimum(self):
        cyl = self._cyl_feature(count=1, centroids=[(0, 10, 0)])
        result = _identify_hole_patterns([cyl])
        assert result == []

    def test_two_holes_count_as_pattern(self):
        cyl = self._cyl_feature(
            count=2,
            centroids=[(0, 10, 0), (30, 10, 0)],
        )
        result = _identify_hole_patterns([cyl])
        assert len(result) == 1
        assert result[0].pattern_axis == 'x'
        assert result[0].spacings_mm == (30,)

    def test_a_wall_and_a_bore_on_a_row_are_one_pattern(self):
        """The 1D path collapses one stem's wall and bore.

        A row of three wizard holes is three placements, not six.
        The chain spacing is the hole spacing, and the anchor is
        ``.wall``.
        """
        faces = []
        points = []
        for x, name in ((0.0, 'H0'), (20.0, 'H1'), (40.0, 'H2')):
            for suffix in ('bore', 'wall'):
                faces.append(f'{name}.{suffix}')
                points.append((x, 10.0, 0.0))
        cyl = CylindricalFeature(
            named_faces=tuple(faces),
            radius_mm=4.7625,
            axis=(0.0, 0.0, 1.0),
            centroids=tuple(points),
            bbox=(0, 0, 0, 0, 0, 0),
        )

        result = _identify_hole_patterns([cyl])

        assert len(result) == 1
        assert result[0].pattern_axis == 'x'
        assert result[0].spacings_mm == (20.0, 20.0)
        assert result[0].count == 3
        assert result[0].cylinders[0].named_faces == (
            'H0.wall', 'H1.wall', 'H2.wall')

    def test_2d_arrangement_not_detected(self):
        # 4 holes in a 2×2 grid: off-axis spread > tolerance → no 1D
        # pattern. (2D pattern detection is deferred per design doc.)
        cyl = self._cyl_feature(
            count=4,
            centroids=[(0, 0, 0), (20, 0, 0), (0, 20, 0), (20, 20, 0)],
        )
        result = _identify_hole_patterns([cyl])
        assert result == []

    def test_pattern_axis_y(self):
        cyl = self._cyl_feature(
            count=3,
            centroids=[(10, 0, 0), (10, 15, 0), (10, 30, 0)],
        )
        result = _identify_hole_patterns([cyl])
        assert len(result) == 1
        assert result[0].pattern_axis == 'y'

    def test_pattern_axis_z(self):
        cyl = self._cyl_feature(
            count=3,
            centroids=[(10, 5, 0), (10, 5, 8), (10, 5, 16)],
        )
        result = _identify_hole_patterns([cyl])
        assert len(result) == 1
        assert result[0].pattern_axis == 'z'

    def test_spacings_sorted_ascending(self):
        # Input order shouldn't affect output: centroids out of order
        # still produce ascending-spacing output.
        cyl = self._cyl_feature(
            count=4,
            centroids=[(60, 10, 0), (0, 10, 0), (40, 10, 0), (20, 10, 0)],
        )
        result = _identify_hole_patterns([cyl])
        assert result[0].spacings_mm == (20, 20, 20)


# ── HolePattern.is_evenly_spaced ──────────────────────────────────────────────

class TestHolePatternProperties:

    def test_evenly_spaced_two_holes(self):
        # 2 holes = 1 spacing = trivially even.
        p = HolePattern(cylinders=(), pattern_axis='x', spacings_mm=(20,))
        assert p.is_evenly_spaced

    def test_evenly_spaced_three_holes_equal(self):
        p = HolePattern(cylinders=(), pattern_axis='x',
                        spacings_mm=(15, 15, 15))
        assert p.is_evenly_spaced

    def test_unequal_spacings_not_even(self):
        p = HolePattern(cylinders=(), pattern_axis='x',
                        spacings_mm=(15, 30))
        assert not p.is_evenly_spaced

    def test_within_tolerance_counts_as_even(self):
        # All within PATTERN_SPACING_TOLERANCE_MM → considered even.
        p = HolePattern(cylinders=(), pattern_axis='x',
                        spacings_mm=(15.0, 15.0 + PATTERN_SPACING_TOLERANCE_MM / 2,
                                     15.0 - PATTERN_SPACING_TOLERANCE_MM / 2))
        assert p.is_evenly_spaced


# ── FeatureCatalog basic shape ────────────────────────────────────────────────

class TestFeatureCatalogShape:

    def test_empty_catalog_constructible(self):
        c = FeatureCatalog(
            part_name='empty',
            cylinders=(), linear_edges=(), hole_patterns=(),
            bbox=(0, 0, 0, 1, 1, 1),
        )
        assert c.part_name == 'empty'
        assert c.cylinders == ()
        assert c.linear_edges == ()
        assert c.hole_patterns == ()


# ── OCC-gated end-to-end ──────────────────────────────────────────────────────

try:
    import OCC.Core  # noqa: F401
    OCC_AVAILABLE = True
except ImportError:
    OCC_AVAILABLE = False


@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestCatalogFromBracket:
    """End-to-end: build a catalog from the bracket fixture, verify
    the inventory matches the part's known geometry."""

    @pytest.fixture
    def bracket_part(self):
        # Reuse the bracket part the .kendraw tests load.
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        bracket_path = (Path(__file__).parent.parent
                        / 'examples' / 'bracket.kenforma')
        if not bracket_path.is_file():
            pytest.skip(f'bracket fixture not at {bracket_path}')
        result = KenformaRunner().run(str(bracket_path))
        if not result.success or result.part is None:
            pytest.skip(
                f'bracket fixture failed to load a Part: '
                f'errors={result.errors}'
            )
        return result.part

    def test_build_catalog_succeeds(self, bracket_part):
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        assert isinstance(catalog, FeatureCatalog)
        assert catalog.part_name == bracket_part.name

    def test_bracket_has_cylindrical_features(self, bracket_part):
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        # Bracket has 4 holes; catalog should report ≥1 cylindrical feature.
        assert len(catalog.cylinders) >= 1
        # And the cylinder count(s) should sum to 4 (4 hole walls).
        total_cyls = sum(c.count for c in catalog.cylinders)
        assert total_cyls >= 4

    def test_bracket_holes_have_consistent_radius(self, bracket_part):
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        # All 4 bracket holes are ⌀9.525 = R 4.7625. They should group
        # into ONE CylindricalFeature with count=4.
        large_groups = [c for c in catalog.cylinders if c.count >= 4]
        assert len(large_groups) >= 1, (
            f'expected at least one cylindrical feature with 4 faces; '
            f'got cylinders: {[(c.count, c.radius_mm) for c in catalog.cylinders]}'
        )

    def test_bracket_has_linear_edges(self, bracket_part):
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        # After Arc B, the catalog should find all 3 principal axes
        # (X length, Y width, Z thickness) even when some bounding
        # faces are unaddressable through named faces.
        assert len(catalog.linear_edges) == 3
        axes = {e.axis for e in catalog.linear_edges}
        assert axes == {'x', 'y', 'z'}

    def test_bracket_z_edge_is_dimensionable(self, bracket_part):
        # Z is bounded by Boss1.top and Boss1.bottom — both named.
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        z = next(e for e in catalog.linear_edges if e.axis == 'z')
        assert z.dimensionable is True
        assert z.named_faces is not None
        assert 'Boss1.top' in z.named_faces
        assert 'Boss1.bottom' in z.named_faces
        assert z.distance_mm == pytest.approx(6.35, abs=1e-3)

    def test_bracket_xy_edges_now_addressable(self, bracket_part):
        # X and Y are bounded by Boss1.side_N. After the side-face
        # geometry prediction in expected.py (resolve_extrude_side_plane
        # called from _extrude_attrs), these faces now bind to OCC
        # faces and the linear edges become dimensionable.
        #
        # This test was originally named test_bracket_xy_edges_
        # currently_unaddressable and asserted dimensionable=False.
        # The flip from False to True is the entry point of the
        # side-face geometry refinement landing.
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        for axis_name, expected in [('x', 152.4), ('y', 101.6)]:
            edge = next(e for e in catalog.linear_edges if e.axis == axis_name)
            assert edge.distance_mm == pytest.approx(expected, abs=1e-3)
            assert edge.dimensionable is True, (
                f'{axis_name} should be addressable after side-face '
                f'geometry prediction; see resolve_extrude_side_plane.'
            )
            assert edge.named_faces is not None
            # Both bounding face IDs should be Boss1.side_N (specific
            # N depends on the line-chain walk order from the user's
            # sketch).
            for fid in edge.named_faces:
                assert fid.startswith('Boss1.side_'), (
                    f'Expected Boss1.side_N IDs for X/Y bbox edges; '
                    f'got {edge.named_faces}'
                )

    def test_bracket_hole_pattern_detected(self, bracket_part):
        from kenforma.drawing.autodim import build_feature_catalog
        catalog = build_feature_catalog(bracket_part)
        # Bracket's 4 holes are aligned along one axis. Expect 1 pattern.
        assert len(catalog.hole_patterns) >= 1
        pattern = catalog.hole_patterns[0]
        # The pattern should have 1 cylindrical group (the 4 identical holes).
        assert pattern.cylinders[0].count >= 4
