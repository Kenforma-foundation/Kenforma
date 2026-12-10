"""
tests/test_drawing_binding_match.py
====================================
Tests for ``kenforma.drawing.binding.match``. Pure-Python; runs in
the sandbox.

Synthetic expected + actual attribute dicts; we verify scoring + the
assignment logic with confidence gating.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from kenforma.drawing.binding.match import (
    score_match,
    assign_matches,
    assign_matches_multi,
    _canal_aabb,
    _pipe_aabb,
    _loft_aabb,
    _with_canal_laterals,
    _with_pipe_laterals,
    _with_loft_laterals,
    _with_chain_laterals,
    _with_plane_cap_remnants,
    _with_shell_inners,
    ABS_THRESHOLD,
    GAP_THRESHOLD,
)


# ── score_match ───────────────────────────────────────────────────────────────

class TestScoreMatch:
    # Kind mismatches always return inf

    def test_plane_vs_cylinder_inf(self):
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a = {'kind': 'cylinder'}
        assert score_match(e, a) == float('inf')

    def test_cylinder_vs_plane_inf(self):
        e = {'kind': 'cylinder', 'axis': (0, 0, 1), 'radius': 5,
             'point': (0, 0, 0)}
        a = {'kind': 'plane'}
        assert score_match(e, a) == float('inf')

    def test_unknown_kind_inf(self):
        e = {'kind': 'unknown'}
        a = {'kind': 'plane'}
        assert score_match(e, a) == float('inf')

    def test_nonexistent_kind_inf(self):
        e = {'kind': 'nonexistent'}
        a = {'kind': 'plane'}
        assert score_match(e, a) == float('inf')

    # Plane scoring

    def test_perfect_plane_match(self):
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        assert score_match(e, a) == pytest.approx(0.0)

    def test_plane_antiparallel_normal_accepted(self):
        # Anti-parallel normals are fine (OCC orientation can flip)
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a = {'kind': 'plane', 'normal': (0, 0, -1), 'point': (0, 0, 0)}
        assert score_match(e, a) == pytest.approx(0.0)

    def test_plane_perpendicular_normal_penalized(self):
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a = {'kind': 'plane', 'normal': (1, 0, 0), 'point': (0, 0, 0)}
        # Dot = 0 → score adds 1.0
        assert score_match(e, a) == pytest.approx(1.0)

    def test_plane_position_penalty_perpendicular(self):
        # Position penalty is PERPENDICULAR distance to the plane,
        # not Euclidean to the anchor. Two points 5 mm apart in z
        # on z-normal planes are 5 mm perpendicularly apart.
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        assert score_match(e, a) == pytest.approx(5.0)

    def test_plane_in_plane_zero_penalty(self):
        # Two coplanar points (same plane, different XY offsets) should
        # score 0 for position — they're on the same plane. OCC's
        # plane anchor location is arbitrary along the plane; we only
        # care whether the expected point lies ON the plane.
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (100, 200, 5)}
        # Both at z=5, on the z=5 plane. Perpendicular dist = 0.
        assert score_match(e, a) == pytest.approx(0.0)

    # Cylinder scoring

    def test_perfect_cylinder_match(self):
        e = {'kind': 'cylinder', 'point': (10, 20, 0),
             'axis': (0, 0, 1), 'radius': 5.0}
        a = {'kind': 'cylinder', 'point': (10, 20, 0),
             'axis': (0, 0, 1), 'radius': 5.0}
        assert score_match(e, a) == pytest.approx(0.0)

    def test_cylinder_anchor_along_axis_doesnt_penalize(self):
        # Anchor moved 100 mm along the axis (z); perpendicular distance
        # stays 0, so score should stay 0.
        e = {'kind': 'cylinder', 'point': (10, 20, 0),
             'axis': (0, 0, 1), 'radius': 5.0}
        a = {'kind': 'cylinder', 'point': (10, 20, 100),
             'axis': (0, 0, 1), 'radius': 5.0}
        assert score_match(e, a) == pytest.approx(0.0)

    def test_cylinder_anchor_perpendicular_penalized(self):
        # Anchor moved 3 mm in x (perpendicular to z axis) → score 3.
        e = {'kind': 'cylinder', 'point': (10, 20, 0),
             'axis': (0, 0, 1), 'radius': 5.0}
        a = {'kind': 'cylinder', 'point': (13, 20, 0),
             'axis': (0, 0, 1), 'radius': 5.0}
        assert score_match(e, a) == pytest.approx(3.0, rel=1e-3)

    def test_cylinder_radius_difference_amplified(self):
        # Radius differences are amplified ×10 because radius is a strong
        # discriminator.
        e = {'kind': 'cylinder', 'point': (0, 0, 0),
             'axis': (0, 0, 1), 'radius': 5.0}
        a = {'kind': 'cylinder', 'point': (0, 0, 0),
             'axis': (0, 0, 1), 'radius': 6.0}
        # |6-5| * 10 = 10
        assert score_match(e, a) == pytest.approx(10.0, rel=1e-3)

    def test_cylinder_axis_antiparallel_accepted(self):
        # Axis (0,0,1) vs (0,0,-1): anti-parallel is fine
        e = {'kind': 'cylinder', 'point': (0, 0, 0),
             'axis': (0, 0, 1), 'radius': 5}
        a = {'kind': 'cylinder', 'point': (0, 0, 0),
             'axis': (0, 0, -1), 'radius': 5}
        assert score_match(e, a) == pytest.approx(0.0)

    # Revolution-surface flexibility

    def test_revolution_surface_matches_cylinder(self):
        e = {'kind': 'revolution_surface', 'axis_point': (0, 0, 0),
             'axis': (0, 0, 1)}
        a = {'kind': 'cylinder', 'point': (0, 0, 0),
             'axis': (0, 0, 1), 'radius': 5}
        # Should not be inf
        s = score_match(e, a)
        assert s != float('inf')

    def test_revolution_surface_rejects_plane(self):
        e = {'kind': 'revolution_surface'}
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        assert score_match(e, a) == float('inf')

    def test_countersink_cone_scores_against_a_cone_not_a_cylinder(self):
        """#656 stamps predict a cone. A cylinder of the large-end
        radius is the old wrong answer and must stay ``inf``.
        """
        e = {
            'kind':       'cone',
            'apex':       (0.0, 0.0, 2.0),
            'axis':       (0.0, 0.0, -1.0),
            'half_angle': -math.pi / 4.0,
        }
        a = dict(e)
        assert score_match(e, a) == pytest.approx(0.0)
        cyl = {
            'kind':   'cylinder',
            'axis':   (0.0, 0.0, -1.0),
            'radius': 8.0,
            'point':  (0.0, 0.0, 10.0),
        }
        assert score_match(e, cyl) == float('inf')

    def test_drafted_cylinder_cone_scores_against_a_cone_not_a_cylinder(self):
        """Part.draft of a cylinder writes a cone. The un-drafted
        cylinder is the old wrong answer and must stay ``inf``.
        """
        angle = math.radians(5.0)
        e = {
            'kind':       'cone',
            'apex':       (0.0, 0.0, 10.0 / math.tan(angle)),
            'axis':       (0.0, 0.0, 1.0),
            'half_angle': -angle,
        }
        a = dict(e)
        assert score_match(e, a) == pytest.approx(0.0)
        cyl = {
            'kind':   'cylinder',
            'axis':   (0.0, 0.0, 1.0),
            'radius': 10.0,
            'point':  (0.0, 0.0, 0.0),
        }
        assert score_match(e, cyl) == float('inf')
        assert score_match(cyl, e) == float('inf')

    def test_rim_fillet_torus_scores_against_itself_not_a_cylinder(self):
        """Hole-rim fillet predicts a torus. The hole cylinder is
        the old wrong answer and must stay ``inf``. Two equal-radius
        rims at different centres must not both score 0.0.
        """
        e = {
            'kind':         'torus',
            'center':       (20.0, 0.0, 8.0),
            'axis':         (0.0, 0.0, 1.0),
            'major_radius': 7.0,
            'minor_radius': 2.0,
        }
        a = dict(e)
        assert score_match(e, a) == pytest.approx(0.0)
        flipped = dict(e)
        flipped['axis'] = (0.0, 0.0, -1.0)
        assert score_match(e, flipped) == pytest.approx(0.0)
        other = dict(e)
        other['center'] = (-20.0, 0.0, 8.0)
        assert score_match(e, other) == pytest.approx(40.0)
        cyl = {
            'kind':   'cylinder',
            'axis':   (0.0, 0.0, 1.0),
            'radius': 5.0,
            'point':  (20.0, 0.0, 10.0),
        }
        assert score_match(e, cyl) == float('inf')
        assert score_match(cyl, e) == float('inf')

    def test_rim_chamfer_cone_scores_against_itself_not_a_cylinder(self):
        """Hole-rim chamfer predicts a cone. The hole cylinder is
        the old wrong answer and must stay ``inf``. Two equal-angle
        rims at different apexes must not both score 0.0.
        """
        e = {
            'kind':       'cone',
            'apex':       (20.0, 0.0, 3.0),
            'axis':       (0.0, 0.0, -1.0),
            'half_angle': -math.pi / 4,
        }
        a = dict(e)
        assert score_match(e, a) == pytest.approx(0.0)
        flipped = dict(e)
        flipped['axis'] = (0.0, 0.0, 1.0)
        flipped['half_angle'] = math.pi / 4
        assert score_match(e, flipped) == pytest.approx(0.0)
        other = dict(e)
        other['apex'] = (-20.0, 0.0, 3.0)
        assert score_match(e, other) == pytest.approx(40.0)
        cyl = {
            'kind':   'cylinder',
            'axis':   (0.0, 0.0, -1.0),
            'radius': 5.0,
            'point':  (20.0, 0.0, 10.0),
        }
        assert score_match(e, cyl) == float('inf')
        assert score_match(cyl, e) == float('inf')

    def test_revolution_surface_matches_revolved_ellipse(self):
        """S1 occ_face_attrs now names a revolved oval; do not inf it."""
        e = {'kind': 'revolution_surface', 'axis_point': (0, 0, 0),
             'axis': (0, 0, 1)}
        a = {'kind': 'revolved_ellipse', 'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0), 'axis_point': (0.0, 0.0, 0.0),
             'major_dir': (1.0, 0.0, 0.0), 'major': 10.0, 'minor': 4.0}
        assert score_match(e, a) != float('inf')

    def test_revolved_ellipse_rejects_plane(self):
        e = {'kind': 'revolved_ellipse', 'center': (15.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0)}
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        assert score_match(e, a) == float('inf')

    def test_canal_rejects_torus_and_plane(self):
        e = _canal_expected()
        assert score_match(e, {
            'kind': 'torus', 'center': (0, 0, 0), 'axis': (0, 0, 1),
            'major_radius': 25.4, 'minor_radius': 6.35,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_canal_matches_canal_fields(self):
        e = _canal_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_canal_matches_other_on_the_pipe_bbox(self):
        e = _canal_expected()
        box = _canal_aabb(e)
        assert box is not None
        s = score_match(e, {'kind': 'other', 'bbox': box})
        assert s != float('inf')
        assert s <= ABS_THRESHOLD

    def test_canal_rejects_a_distant_other(self):
        e = _canal_expected()
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                         210.0, 210.0, 210.0)}
        s = score_match(e, far)
        assert s == float('inf') or s > ABS_THRESHOLD

    def test_canal_matches_a_wave162_bspline_surface_on_the_pipe_bbox(self):
        # Wave 163 residual: #1028 may report the pipe as
        # bspline_surface. Canal matching must still bind.
        e = _canal_expected()
        box = _canal_aabb(e)
        assert box is not None
        s = score_match(e, {'kind': 'bspline_surface', 'bbox': box})
        assert s != float('inf')
        assert s <= ABS_THRESHOLD

    def test_canal_offset_is_another_surface(self):
        e = _canal_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) > ABS_THRESHOLD or (
            score_match(left, right) != pytest.approx(0.0))

    def test_pipe_rejects_torus_canal_and_plane(self):
        e = _pipe_expected()
        assert score_match(e, {
            'kind': 'torus', 'center': (0, 0, 0), 'axis': (0, 0, 1),
            'major_radius': 25.4, 'minor_radius': 6.35,
        }) == float('inf')
        assert score_match(e, _canal_expected()) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_pipe_matches_pipe_fields(self):
        e = _pipe_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_pipe_matches_other_on_the_pipe_bbox(self):
        e = _pipe_expected()
        box = _pipe_aabb(e)
        assert box is not None
        s = score_match(e, {'kind': 'other', 'bbox': box})
        assert s != float('inf')
        assert s <= ABS_THRESHOLD

    def test_pipe_rejects_a_distant_other(self):
        e = _pipe_expected()
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                         210.0, 210.0, 210.0)}
        s = score_match(e, far)
        assert s == float('inf') or s > ABS_THRESHOLD

    def test_pipe_matches_a_wave162_bspline_surface_on_the_pipe_bbox(self):
        # Wave 164 residual: #1028 may report the pipe as
        # bspline_surface. Pipe matching must still bind.
        e = _pipe_expected()
        box = _pipe_aabb(e)
        assert box is not None
        s = score_match(e, {'kind': 'bspline_surface', 'bbox': box})
        assert s != float('inf')
        assert s <= ABS_THRESHOLD

    def test_pipe_offset_is_another_surface(self):
        e = _pipe_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) > ABS_THRESHOLD or (
            score_match(left, right) != pytest.approx(0.0))

    def test_loft_rejects_pipe_canal_and_plane(self):
        e = _loft_expected()
        assert score_match(e, _pipe_expected()) == float('inf')
        assert score_match(e, _canal_expected()) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_loft_matches_loft_fields(self):
        e = _loft_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_loft_matches_other_on_the_loft_bbox(self):
        e = _loft_expected()
        box = _loft_aabb(e)
        assert box is not None
        s = score_match(e, {'kind': 'other', 'bbox': box})
        assert s != float('inf')
        assert s <= ABS_THRESHOLD

    def test_loft_rejects_a_distant_other(self):
        e = _loft_expected()
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                         210.0, 210.0, 210.0)}
        s = score_match(e, far)
        assert s == float('inf') or s > ABS_THRESHOLD

    def test_loft_matches_a_wave162_bspline_surface_on_the_loft_bbox(self):
        # Wave 165 residual: #1028 may report the loft as
        # bspline_surface. Loft matching must still bind.
        e = _loft_expected()
        box = _loft_aabb(e)
        assert box is not None
        s = score_match(e, {'kind': 'bspline_surface', 'bbox': box})
        assert s != float('inf')
        assert s <= ABS_THRESHOLD

    def test_loft_offset_is_another_surface(self):
        e = _loft_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) > ABS_THRESHOLD or (
            score_match(left, right) != pytest.approx(0.0))

    def test_nested_offset_cylinder_offset_is_another_surface(self):
        # Wave 166: leftover offset is an identity field.
        # Do not invent a grown radius.
        e = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0), 'radius': 10.0, 'offset': 3.5}
        other = dict(e, offset=5.5)
        grown = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
                 'axis': (0.0, 0.0, 1.0), 'radius': 13.5}
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, other) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_hyperboloid_rejects_cylinder_cone_and_revolved_hyperbola(self):
        e = _hyperboloid_expected()
        assert score_match(e, {
            'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'radius': 10.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'cone', 'apex': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'half_angle': 0.3,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'revolved_hyperbola',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'major': 10.0, 'minor': 6.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_hyperboloid_matches_hyperboloid_fields(self):
        e = _hyperboloid_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_hyperboloid_offset_is_another_surface(self):
        e = _hyperboloid_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e, radius=11.5)
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_paraboloid_rejects_revolved_parabola_and_hyperboloid(self):
        e = _paraboloid_expected()
        assert score_match(e, {
            'kind':       'revolved_parabola',
            'center':     (15.0, 0.0, 0.0),
            'axis':       (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir':  (1.0, 0.0, 0.0),
            'focal':      6.0,
        }) == float('inf')
        assert score_match(e, {
            'kind':   'hyperboloid',
            'point':  (0.0, 0.0, 0.0),
            'axis':   (0.0, 0.0, 1.0),
            'radius': 10.0,
            'slant':  0.8,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'radius': 6.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_paraboloid_matches_paraboloid_fields(self):
        e = _paraboloid_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_paraboloid_offset_is_another_surface(self):
        e = _paraboloid_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e, focal=8.0)
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_ellipsoid_rejects_revolved_ellipse_and_paraboloid(self):
        e = _ellipsoid_expected()
        assert score_match(e, {
            'kind':       'revolved_ellipse',
            'center':     (15.0, 0.0, 0.0),
            'axis':       (0.0, 0.0, 1.0),
            'axis_point': (0.0, 0.0, 0.0),
            'major_dir':  (1.0, 0.0, 0.0),
            'major':      10.0, 'minor': 4.0,
        }) == float('inf')
        assert score_match(e, {
            'kind':  'paraboloid',
            'point': (0.0, 0.0, 0.0),
            'axis':  (0.0, 0.0, 1.0),
            'focal': 6.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'sphere', 'center': (0.0, 0.0, 0.0), 'radius': 10.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_ellipsoid_matches_ellipsoid_fields(self):
        e = _ellipsoid_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_ellipsoid_offset_is_another_surface(self):
        e = _ellipsoid_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e, major=12.0)
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_elliptic_paraboloid_rejects_bezier_and_paraboloid(self):
        e = _elliptic_paraboloid_expected()
        assert score_match(e, {
            'kind': 'bezier_surface',
            'center': (-10.0, -10.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, -10.0, 0.0), (0.0, -10.0, 2.0), (10.0, -10.0, 0.0)),
                ((-10.0, 0.0, 2.0), (0.0, 0.0, 8.0), (10.0, 0.0, 2.0)),
                ((-10.0, 10.0, 0.0), (0.0, 10.0, 2.0), (10.0, 10.0, 0.0)),
            ),
            'u_degree': 2, 'v_degree': 2,
        }) == float('inf')
        assert score_match(e, {
            'kind':      'paraboloid',
            'point':     (0.0, 0.0, 0.0),
            'axis':      (0.0, 0.0, 1.0),
            'focal':     4.0,
        }) == float('inf')
        assert score_match(e, {
            'kind':      'hyperbolic_paraboloid',
            'center':    (0.0, 0.0, 2.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
                ((-10.0, 10.0, 0.0), (10.0, 10.0, 8.0)),
            ),
            'span': 15.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_elliptic_paraboloid_matches_elliptic_paraboloid_fields(self):
        e = _elliptic_paraboloid_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_elliptic_paraboloid_offset_is_another_surface(self):
        e = _elliptic_paraboloid_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-10.0, -6.0, 5.25), (0.0, -6.0, 1.25), (10.0, -6.0, 5.25)),
            ((-10.0, 0.0, 2.75), (0.0, 0.0, -1.25), (10.0, 0.0, 2.75)),
            ((-10.0, 6.0, 5.25), (0.0, 6.0, 1.25), (10.0, 6.0, 5.25)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_elliptic_cone_rejects_cone_and_bezier(self):
        e = _elliptic_cone_expected()
        assert score_match(e, {
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'bezier_surface',
            'center': (-10.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': e['poles'],
            'u_degree': 2, 'v_degree': 1,
        }) == float('inf')
        assert score_match(e, {
            'kind':      'elliptic_paraboloid',
            'center':    (0.0, 0.0, 0.0),
            'axis':      (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, -6.0, 3.25), (0.0, -6.0, -0.75), (10.0, -6.0, 3.25)),
                ((-10.0, 0.0, 0.75), (0.0, 0.0, -3.25), (10.0, 0.0, 0.75)),
                ((-10.0, 6.0, 3.25), (0.0, 6.0, -0.75), (10.0, 6.0, 3.25)),
            ),
            'span': 12.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_elliptic_cone_matches_elliptic_cone_fields(self):
        e = _elliptic_cone_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_elliptic_cone_offset_is_another_surface(self):
        e = _elliptic_cone_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-12.0, 0.0, 0.0), (0.0, 5.0, 0.0), (12.0, 0.0, 0.0)),
            ((-4.8, 0.0, 12.0), (0.0, 2.0, 12.0), (4.8, 0.0, 12.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_elliptic_cylinder_rejects_cylinder_and_cone(self):
        e = _elliptic_cylinder_expected()
        assert score_match(e, {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cone',
            'apex': (0.0, 0.0, 20.0),
            'center': (0.0, 1.0, 6.0),
            'axis': (0.0, 0.0, -1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_paraboloid',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, -6.0, 3.25), (0.0, -6.0, -0.75), (10.0, -6.0, 3.25)),
                ((-10.0, 0.0, 0.75), (0.0, 0.0, -3.25), (10.0, 0.0, 0.75)),
                ((-10.0, 6.0, 3.25), (0.0, 6.0, -0.75), (10.0, 6.0, 3.25)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'hyperbolic_cylinder',
            'center': (0.0, 16.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
                ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'parabolic_cylinder',
            'center': (20.0 / 3.0, 32.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (5.0 / (41.0 ** 0.5), 4.0 / (41.0 ** 0.5), 0.0),
            'poles': (
                ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
                ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
            ),
        }) == float('inf')

    def test_elliptic_cylinder_matches_elliptic_cylinder_fields(self):
        e = _elliptic_cylinder_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_elliptic_cylinder_offset_is_another_surface(self):
        e = _elliptic_cylinder_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-12.0, 0.0, 0.0), (0.0, 4.0, 0.0), (12.0, 0.0, 0.0)),
            ((-12.0, 0.0, 20.0), (0.0, 4.0, 20.0), (12.0, 0.0, 20.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_hyperbolic_cylinder_rejects_cylinder_and_cone(self):
        e = _hyperbolic_cylinder_expected()
        assert score_match(e, {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cylinder',
            'center': (0.0, 4.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cone',
            'apex': (0.0, 0.0, 20.0),
            'center': (0.0, 1.0, 6.0),
            'axis': (0.0, 0.0, -1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_paraboloid',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, -6.0, 3.25), (0.0, -6.0, -0.75), (10.0, -6.0, 3.25)),
                ((-10.0, 0.0, 0.75), (0.0, 0.0, -3.25), (10.0, 0.0, 0.75)),
                ((-10.0, 6.0, 3.25), (0.0, 6.0, -0.75), (10.0, 6.0, 3.25)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'parabolic_cylinder',
            'center': (20.0 / 3.0, 32.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (5.0 / (41.0 ** 0.5), 4.0 / (41.0 ** 0.5), 0.0),
            'poles': (
                ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
                ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
            ),
        }) == float('inf')

    def test_hyperbolic_cylinder_matches_hyperbolic_cylinder_fields(self):
        e = _hyperbolic_cylinder_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_hyperbolic_cylinder_offset_is_another_surface(self):
        e = _hyperbolic_cylinder_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-12.0, 0.0, 0.0), (0.0, 16.0, 0.0), (12.0, 0.0, 0.0)),
            ((-12.0, 0.0, 20.0), (0.0, 16.0, 20.0), (12.0, 0.0, 20.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_parabolic_cylinder_rejects_cylinder_and_cone(self):
        e = _parabolic_cylinder_expected()
        assert score_match(e, {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 10.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cylinder',
            'center': (0.0, 4.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'hyperbolic_cylinder',
            'center': (0.0, 16.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
                ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cone',
            'apex': (0.0, 0.0, 20.0),
            'center': (0.0, 1.0, 6.0),
            'axis': (0.0, 0.0, -1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_parabolic_cylinder_matches_parabolic_cylinder_fields(self):
        e = _parabolic_cylinder_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_parabolic_cylinder_offset_is_another_surface(self):
        e = _parabolic_cylinder_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (24.0, 16.0, 0.0)),
            ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (24.0, 16.0, 20.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_hyperbolic_cone_rejects_cone_and_bezier(self):
        e = _hyperbolic_cone_expected()
        assert score_match(e, {
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cone',
            'apex': (0.0, 0.0, 20.0),
            'center': (0.0, 1.0, 6.0),
            'axis': (0.0, 0.0, -1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'bezier_surface',
            'center': (-10.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': e['poles'],
            'u_degree': 2, 'v_degree': 1,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'parabolic_cylinder',
            'center': (20.0 / 3.0, 32.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (5.0 / (41.0 ** 0.5), 4.0 / (41.0 ** 0.5), 0.0),
            'poles': (
                ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
                ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_hyperbolic_cone_matches_hyperbolic_cone_fields(self):
        e = _hyperbolic_cone_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_hyperbolic_cone_offset_is_another_surface(self):
        e = _hyperbolic_cone_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-12.0, 0.0, 0.0), (0.0, 20.0, 0.0), (12.0, 0.0, 0.0)),
            ((-4.8, 0.0, 12.0), (0.0, 8.0, 12.0), (4.8, 0.0, 12.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_parabolic_cone_rejects_cone_and_bezier(self):
        e = _parabolic_cone_expected()
        assert score_match(e, {
            'kind': 'cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'half_angle': 0.4,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'hyperbolic_cone',
            'apex': (0.0, 0.0, 20.0),
            'center': (0.0, 22.4 / 6.0, 6.0),
            'axis': (0.0, 0.0, -1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (0.0, 6.4, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'elliptic_cone',
            'apex': (0.0, 0.0, 20.0),
            'center': (0.0, 1.0, 6.0),
            'axis': (0.0, 0.0, -1.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'bezier_surface',
            'center': (-10.0, 0.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': e['poles'],
            'u_degree': 2, 'v_degree': 1,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'parabolic_cylinder',
            'center': (20.0 / 3.0, 32.0 / 3.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'major_dir': (5.0 / (41.0 ** 0.5), 4.0 / (41.0 ** 0.5), 0.0),
            'poles': (
                ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
                ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
            ),
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_parabolic_cone_matches_parabolic_cone_fields(self):
        e = _parabolic_cone_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_parabolic_cone_offset_is_another_surface(self):
        e = _parabolic_cone_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-12.0, 0.0, 0.0), (7.2, 9.6, 0.0), (12.0, 0.0, 0.0)),
            ((-4.8, 0.0, 12.0), (2.88, 3.84, 12.0), (4.8, 0.0, 12.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)

    def test_other_leftover_matches_other_on_bbox(self):
        e = _other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        box = e['bbox']
        s = score_match(e, {'kind': 'other', 'bbox': box, 'offset': 1.5})
        assert s == pytest.approx(0.0)

    def test_other_leftover_offset_is_another_surface(self):
        e = _other_leftover_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 1.5}
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, far) != pytest.approx(0.0)

    def test_other_leftover_rejects_named_analytics(self):
        e = _other_leftover_expected()
        # Scoring still runs (other is the catch-all); a
        # named analytic is not this leftover's identity.
        assert score_match(e, {
            'kind': 'parabolic_cone',
            'apex': (0.0, 0.0, 20.0),
            'axis': (0.0, 0.0, -1.0),
            'poles': (
                ((-10.0, 0.0, 0.0), (6.0, 8.0, 0.0), (10.0, 0.0, 0.0)),
                ((-4.0, 0.0, 12.0), (2.4, 3.2, 12.0), (4.0, 0.0, 12.0)),
            ),
        }) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_nested_offset_other_leftover_matches_on_offset(self):
        e = _nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=4.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 3.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_triple_nested_offset_other_leftover_matches_on_offset(self):
        e = _triple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=5.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 4.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_quadruple_nested_offset_other_leftover_matches_on_offset(self):
        e = _quadruple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=6.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 5.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_quintuple_nested_offset_other_leftover_matches_on_offset(self):
        e = _quintuple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=7.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 6.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_sextuple_nested_offset_other_leftover_matches_on_offset(self):
        e = _sextuple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=8.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 7.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_septuple_nested_offset_other_leftover_matches_on_offset(self):
        e = _septuple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=9.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 8.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_octuple_nested_offset_other_leftover_matches_on_offset(self):
        e = _octuple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=10.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 9.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_nonuple_nested_offset_other_leftover_matches_on_offset(self):
        e = _nonuple_nested_offset_other_leftover_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)
        assert score_match(e, dict(e, offset=11.5)) != pytest.approx(0.0)
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                        220.0, 216.0, 212.0),
               'offset': 10.5}
        assert score_match(e, far) != pytest.approx(0.0)
        assert score_match(e, {
            'kind': 'canal',
            'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'major_radius': 10.0,
            'minor0': 2.0,
            'minor1': 4.0,
        }) != pytest.approx(0.0)

    def test_hyperbolic_paraboloid_rejects_bezier_and_plane(self):
        e = _hyperbolic_paraboloid_expected()
        assert score_match(e, {
            'kind': 'bezier_surface',
            'center': (-10.0, -10.0, 0.0),
            'major_dir': (1.0, 0.0, 0.0),
            'poles': (
                ((-10.0, -10.0, 0.0), (0.0, -10.0, 2.0), (10.0, -10.0, 0.0)),
                ((-10.0, 0.0, 2.0), (0.0, 0.0, 8.0), (10.0, 0.0, 2.0)),
                ((-10.0, 10.0, 0.0), (0.0, 10.0, 2.0), (10.0, 10.0, 0.0)),
            ),
            'u_degree': 2, 'v_degree': 2,
        }) == float('inf')
        assert score_match(e, {
            'kind':   'hyperboloid',
            'point':  (0.0, 0.0, 0.0),
            'axis':   (0.0, 0.0, 1.0),
            'radius': 10.0,
            'slant':  0.8,
        }) == float('inf')
        assert score_match(e, {
            'kind':      'paraboloid',
            'point':     (0.0, 0.0, 0.0),
            'axis':      (0.0, 0.0, 1.0),
            'focal':     4.0,
        }) == float('inf')
        assert score_match(e, {
            'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0),
        }) == float('inf')

    def test_hyperbolic_paraboloid_matches_hyperbolic_paraboloid_fields(self):
        e = _hyperbolic_paraboloid_expected()
        assert score_match(e, dict(e)) == pytest.approx(0.0)

    def test_hyperbolic_paraboloid_offset_is_another_surface(self):
        e = _hyperbolic_paraboloid_expected()
        left = dict(e, offset=1.5)
        right = dict(e, offset=2.5)
        grown = dict(e)
        grown['poles'] = (
            ((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
            ((-10.0, 10.0, 0.0), (10.0, 10.0, 12.0)),
        )
        assert score_match(left, left) == pytest.approx(0.0)
        assert score_match(left, right) != pytest.approx(0.0)
        assert score_match(e, grown) != pytest.approx(0.0)


# ── assign_matches ────────────────────────────────────────────────────────────

@dataclass
class _NF:
    """Lightweight stand-in for NamedFace — only needs identity for dict keys.
    Real NamedFace is hashable by identifier; this matches that."""
    identifier: str
    def __hash__(self): return hash(self.identifier)


class TestAssignMatches:
    def test_basic_assignment(self):
        nf = _NF('A.top')
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 10)}
        a_match  = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 10)}
        a_other  = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}

        result = assign_matches(
            [(nf, e)],
            [('occ_a', a_match), ('occ_b', a_other)],
        )
        assert result == {nf: 'occ_a'}

    def test_unknown_expected_skipped(self):
        nf = _NF('A.weird')
        result = assign_matches(
            [(nf, {'kind': 'unknown'})],
            [('occ_a', {'kind': 'plane', 'normal': (0,0,1), 'point': (0,0,0)})],
        )
        assert result == {}

    def test_nonexistent_expected_skipped(self):
        nf = _NF('A.through_cut_bottom')
        result = assign_matches(
            [(nf, {'kind': 'nonexistent'})],
            [('occ_a', {'kind': 'plane', 'normal': (0,0,1), 'point': (0,0,0)})],
        )
        assert result == {}

    def test_best_of_bad_skipped(self):
        # Winner exists but absolute score is over the threshold
        nf = _NF('A.top')
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a_far = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 100)}
        # Score = 100 > ABS_THRESHOLD; reject
        result = assign_matches([(nf, e)], [('occ_a', a_far)])
        assert result == {}

    def test_ambiguous_skipped(self):
        # Two equally-good candidates — gap is zero
        nf = _NF('A.top')
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a1 = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a2 = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        result = assign_matches(
            [(nf, e)], [('occ_a', a1), ('occ_b', a2)],
        )
        # Score 0 for both, gap = 0; should reject
        assert result == {}

    def test_kind_mismatch_no_match(self):
        nf = _NF('A.wall')
        e = {'kind': 'cylinder', 'point': (0, 0, 0),
             'axis': (0, 0, 1), 'radius': 5}
        # Only planes available — no kind-compatible candidate
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        result = assign_matches([(nf, e)], [('occ_a', a)])
        assert result == {}

    def test_multiple_named_faces(self):
        # Two NamedFaces, two OCC faces, each prefers a different one
        nf_top = _NF('A.top')
        nf_bot = _NF('A.bottom')
        e_top = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 10)}
        e_bot = {'kind': 'plane', 'normal': (0, 0, -1), 'point': (0, 0, 0)}
        a_top = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 10)}
        a_bot = {'kind': 'plane', 'normal': (0, 0, -1), 'point': (0, 0, 0)}
        result = assign_matches(
            [(nf_top, e_top), (nf_bot, e_bot)],
            [('occ_top', a_top), ('occ_bot', a_bot)],
        )
        assert result == {nf_top: 'occ_top', nf_bot: 'occ_bot'}

    def test_named_face_can_claim_via_kind_distinction(self):
        # cylinder NamedFace vs plane NamedFace each pick their kind
        nf_wall = _NF('A.wall')
        nf_cap = _NF('A.top')
        e_wall = {'kind': 'cylinder', 'point': (0, 0, 0),
                  'axis': (0, 0, 1), 'radius': 5}
        e_cap = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        a_cyl = {'kind': 'cylinder', 'point': (0, 0, 0),
                 'axis': (0, 0, 1), 'radius': 5}
        a_cap = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        result = assign_matches(
            [(nf_wall, e_wall), (nf_cap, e_cap)],
            [('occ_cyl', a_cyl), ('occ_cap', a_cap)],
        )
        assert result == {nf_wall: 'occ_cyl', nf_cap: 'occ_cap'}

    def test_runner_at_inf_allows_match(self):
        # Only one kind-compatible OCC face — gap to "inf runner-up"
        # should not reject if the absolute score is good
        nf = _NF('A.top')
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        a_match = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        a_wrong = {'kind': 'cylinder', 'point': (0, 0, 0),
                   'axis': (0, 0, 1), 'radius': 1}    # inf score
        result = assign_matches(
            [(nf, e)], [('occ_a', a_match), ('occ_b', a_wrong)],
        )
        # The plane should match; the cylinder gets inf and doesn't count
        # toward the runner-up
        assert result == {nf: 'occ_a'}

    def test_thresholds_are_configurable(self):
        # Lower abs_threshold should reject what default accepted
        nf = _NF('A.top')
        e = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        # Default: score 5 < 10 threshold → match
        r1 = assign_matches([(nf, e)], [('occ', a)])
        assert r1 == {nf: 'occ'}
        # Custom: score 5 > 3 threshold → no match
        r2 = assign_matches([(nf, e)], [('occ', a)], abs_threshold=3.0)
        assert r2 == {}


# ── Threshold constants ──────────────────────────────────────────────────────

class TestThresholds:
    def test_abs_threshold_is_positive(self):
        assert ABS_THRESHOLD > 0

    def test_gap_threshold_is_positive(self):
        assert GAP_THRESHOLD > 0


# ── line-chain .lateral (several cylinders, one name) ─────────────────────────


def _chain_expected():
    """Two-segment L-bend: +X then +Y, r = 6.35 mm."""
    seg0 = {
        'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
        'axis': (1.0, 0.0, 0.0), 'radius': 6.35,
        'extent': 25.4, 'axial_center': (12.7, 0.0, 0.0),
    }
    seg1 = {
        'kind': 'cylinder', 'point': (25.4, 0.0, 0.0),
        'axis': (0.0, 1.0, 0.0), 'radius': 6.35,
        'extent': 25.4, 'axial_center': (25.4, 12.7, 0.0),
    }
    expected = dict(seg0)
    expected['chain_segments'] = [seg0, seg1]
    return expected, seg0, seg1


class TestChainLaterals:
    """Constant-section line-chain ``.lateral`` owns both cylinders.

    Without ``chain_segments`` the two faces are a gap-0 pair against
    a single-axis prediction, or one of them stays unbound. The
    grouping is the product answer (D1: one name, several faces).
    Plane-phantom 0: this path never emits or consumes a plane.
    """

    def test_multi_owns_both_cylinders(self):
        nf = _NF('Bend.lateral')
        expected, seg0, seg1 = _chain_expected()
        a0 = dict(seg0)
        a1 = dict(seg1)
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('cyl_x', a0), ('cyl_y', a1)],
        )
        assert set(assigned[nf]) == {'cyl_x', 'cyl_y'}

    def test_single_returns_a_representative(self):
        nf = _NF('Bend.lateral')
        expected, seg0, seg1 = _chain_expected()
        a0 = dict(seg0)
        a1 = dict(seg1)
        assigned = assign_matches(
            [(nf, expected)],
            [('cyl_x', a0), ('cyl_y', a1)],
        )
        assert assigned[nf] in ('cyl_x', 'cyl_y')

    def test_caps_stay_exclusive(self):
        nf_lat = _NF('Bend.lateral')
        nf_bot = _NF('Bend.bottom')
        expected, seg0, seg1 = _chain_expected()
        cap = {'kind': 'plane', 'normal': (-1.0, 0.0, 0.0),
               'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35}
        assigned = assign_matches_multi(
            [(nf_lat, expected), (nf_bot, cap)],
            [('cyl_x', dict(seg0)), ('cyl_y', dict(seg1)),
             ('cap', cap)],
        )
        assert set(assigned[nf_lat]) == {'cyl_x', 'cyl_y'}
        assert assigned[nf_bot] == ('cap',)

    def test_without_chain_segments_two_cylinders_are_ambiguous(self):
        nf = _NF('Bend.lateral')
        _, seg0, seg1 = _chain_expected()
        # Two coaxial same-radius cylinders, no axial_center: both
        # score 0.0 (perp distance is 0 on a shared axis) and the
        # gap gate refuses. That is the behaviour chain_segments
        # exists to replace.
        e = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
             'axis': (1.0, 0.0, 0.0), 'radius': 6.35}
        a0 = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
              'axis': (1.0, 0.0, 0.0), 'radius': 6.35}
        a1 = {'kind': 'cylinder', 'point': (50.0, 0.0, 0.0),
              'axis': (1.0, 0.0, 0.0), 'radius': 6.35}
        assigned = assign_matches([(nf, e)], [('a', a0), ('b', a1)])
        assert assigned == {}

    def test_unrelated_cylinder_is_not_claimed(self):
        nf = _NF('Bend.lateral')
        expected, seg0, seg1 = _chain_expected()
        other = {
            'kind': 'cylinder', 'point': (0.0, 0.0, 100.0),
            'axis': (0.0, 0.0, 1.0), 'radius': 20.0,
        }
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('cyl_x', dict(seg0)), ('cyl_y', dict(seg1)),
             ('hub', other)],
        )
        assert set(assigned[nf]) == {'cyl_x', 'cyl_y'}

    def test_grouping_does_not_fire_for_a_plane(self):
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35,
            'chain_segments': [
                {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
                 'axis': (1.0, 0.0, 0.0), 'radius': 6.35},
                {'kind': 'cylinder', 'point': (25.4, 0.0, 0.0),
                 'axis': (0.0, 1.0, 0.0), 'radius': 6.35},
            ],
        }
        candidates = [
            (('cyl',), {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
                        'axis': (1.0, 0.0, 0.0), 'radius': 6.35}),
        ]
        assert _with_chain_laterals(plane, candidates) is candidates

    def test_plane_cap_remnants_is_unchanged(self):
        # The plane-phantom helper is a different function. This
        # slice does not rewrite it.
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35,
        }
        candidates = [
            (('a',), {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                      'point': (0.0, 0.0, 0.0)}),
        ]
        assert _with_plane_cap_remnants(plane, candidates) is candidates


# ── tapered line-chain .lateral (several cones, one name) ─────────────────────


def _tapered_chain_expected():
    """Two-segment L-bend taper: +X then +Y, 6.35 → 3.175 mm."""
    half = math.atan(0.0625)
    seg0 = {
        'kind': 'cone', 'apex': (101.6, 0.0, 0.0),
        'axis': (1.0, 0.0, 0.0), 'half_angle': -half,
    }
    seg1 = {
        'kind': 'cone', 'apex': (25.4, 76.2, 0.0),
        'axis': (0.0, 1.0, 0.0), 'half_angle': -half,
    }
    expected = dict(seg0)
    expected['chain_segments'] = [seg0, seg1]
    return expected, seg0, seg1


class TestTaperedChainLaterals:
    """Tapered line-chain ``.lateral`` owns both cones.

    Without ``chain_segments`` the two faces are a gap-0 pair
    against a single-axis prediction, or one of them stays
    unbound. The grouping is the product answer (D1: one name,
    several faces). Not one frustum for the whole walk.
    Plane-phantom 0: this path never emits or consumes a plane.
    """

    def test_multi_owns_both_cones(self):
        nf = _NF('TaperBend.lateral')
        expected, seg0, seg1 = _tapered_chain_expected()
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('cone_x', dict(seg0)), ('cone_y', dict(seg1))],
        )
        assert set(assigned[nf]) == {'cone_x', 'cone_y'}

    def test_single_returns_a_representative(self):
        nf = _NF('TaperBend.lateral')
        expected, seg0, seg1 = _tapered_chain_expected()
        assigned = assign_matches(
            [(nf, expected)],
            [('cone_x', dict(seg0)), ('cone_y', dict(seg1))],
        )
        assert assigned[nf] in ('cone_x', 'cone_y')

    def test_caps_stay_exclusive(self):
        nf_lat = _NF('TaperBend.lateral')
        nf_bot = _NF('TaperBend.bottom')
        expected, seg0, seg1 = _tapered_chain_expected()
        cap = {'kind': 'plane', 'normal': (-1.0, 0.0, 0.0),
               'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35}
        assigned = assign_matches_multi(
            [(nf_lat, expected), (nf_bot, cap)],
            [('cone_x', dict(seg0)), ('cone_y', dict(seg1)),
             ('cap', cap)],
        )
        assert set(assigned[nf_lat]) == {'cone_x', 'cone_y'}
        assert assigned[nf_bot] == ('cap',)

    def test_unrelated_cone_is_not_claimed(self):
        nf = _NF('TaperBend.lateral')
        expected, seg0, seg1 = _tapered_chain_expected()
        other = {
            'kind': 'cone', 'apex': (0.0, 0.0, 200.0),
            'axis': (0.0, 0.0, 1.0), 'half_angle': 0.3,
        }
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('cone_x', dict(seg0)), ('cone_y', dict(seg1)),
             ('hub', other)],
        )
        assert set(assigned[nf]) == {'cone_x', 'cone_y'}

    def test_grouping_does_not_fire_for_a_plane(self):
        _, seg0, seg1 = _tapered_chain_expected()
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35,
            'chain_segments': [seg0, seg1],
        }
        candidates = [
            (('cone',), dict(seg0)),
        ]
        assert _with_chain_laterals(plane, candidates) is candidates

    def test_plane_cap_remnants_is_unchanged(self):
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35,
        }
        candidates = [
            (('a',), {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                      'point': (0.0, 0.0, 0.0)}),
        ]
        assert _with_plane_cap_remnants(plane, candidates) is candidates


# ── tapered-arc .lateral (canal, not a torus) ─────────────────────────────────


def _canal_expected():
    """90° XY elbow: major 25.4, minor 6.35 → 3.175 mm."""
    return {
        'kind':         'canal',
        'center':       (0.0, 0.0, 0.0),
        'axis':         (0.0, 0.0, 1.0),
        'major_radius': 25.4,
        'minor_start':  6.35,
        'minor_end':    3.175,
        'start':        (25.4, 0.0, 0.0),
        'end':          (0.0, 25.4, 0.0),
        'sweep_angle':  math.pi / 2,
    }


def _hyperboloid_expected():
    """Tilted-skew line revolution leftover — Wave 167."""
    return {
        'kind':   'hyperboloid',
        'point':  (0.0, 0.0, 0.0),
        'axis':   (0.0, 0.0, 1.0),
        'radius': 10.0,
        'slant':  2.0 / math.sqrt(5.0),
    }


def _paraboloid_expected():
    """On-axis parabola revolution leftover — Wave 168."""
    return {
        'kind':  'paraboloid',
        'point': (0.0, 0.0, 0.0),
        'axis':  (0.0, 0.0, 1.0),
        'focal': 6.0,
    }


def _ellipsoid_expected():
    """On-axis ellipse revolution leftover — Wave 169."""
    return {
        'kind':      'ellipsoid',
        'center':    (0.0, 0.0, 0.0),
        'axis':      (0.0, 0.0, 1.0),
        'major_dir': (0.0, 0.0, 1.0),
        'major':     10.0,
        'minor':     4.0,
    }


def _hyperbolic_paraboloid_expected():
    """Bilinear saddle leftover — Wave 170."""
    poles = (
        ((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0)),
        ((-10.0, 10.0, 0.0), (10.0, 10.0, 8.0)),
    )
    return {
        'kind':      'hyperbolic_paraboloid',
        'center':    (0.0, 0.0, 2.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles':     poles,
        'span':      15.362291496739873,
    }


def _elliptic_paraboloid_expected():
    """Degree-2 elliptic-paraboloid leftover — Wave 171."""
    poles = (
        ((-10.0, -6.0, 3.25), (0.0, -6.0, -0.75), (10.0, -6.0, 3.25)),
        ((-10.0, 0.0, 0.75), (0.0, 0.0, -3.25), (10.0, 0.0, 0.75)),
        ((-10.0, 6.0, 3.25), (0.0, 6.0, -0.75), (10.0, 6.0, 3.25)),
    )
    return {
        'kind':      'elliptic_paraboloid',
        'center':    (0.0, 0.0, 0.0),
        'axis':      (0.0, 0.0, 1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'poles':     poles,
        'span':      12.1063,
    }


def _elliptic_cone_expected():
    """Degree 2×1 elliptic-cone leftover — Wave 172."""
    poles = (
        ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
        ((-4.0, 0.0, 12.0), (0.0, 1.6, 12.0), (4.0, 0.0, 12.0)),
    )
    return {
        'kind':      'elliptic_cone',
        'apex':      (0.0, 0.0, 20.0),
        'center':    (0.0, 0.9333333333333332, 6.0),
        'axis':      (0.0, 0.0, -1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'major':     10.0,
        'minor':     4.0,
        'poles':     poles,
        'span':      11.699192754678037,
    }


def _elliptic_cylinder_expected():
    """Degree 2×1 elliptic-cylinder leftover — Wave 173."""
    poles = (
        ((-10.0, 0.0, 0.0), (0.0, 4.0, 0.0), (10.0, 0.0, 0.0)),
        ((-10.0, 0.0, 20.0), (0.0, 4.0, 20.0), (10.0, 0.0, 20.0)),
    )
    return {
        'kind':      'elliptic_cylinder',
        'center':    (0.0, 4.0 / 3.0, 10.0),
        'axis':      (0.0, 0.0, 1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'major':     10.0,
        'minor':     4.0,
        'poles':     poles,
        'span':      14.142135623730951,
    }


def _hyperbolic_cylinder_expected():
    """Degree 2×1 hyperbolic-cylinder leftover — Wave 174."""
    poles = (
        ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
        ((-10.0, 0.0, 20.0), (0.0, 16.0, 20.0), (10.0, 0.0, 20.0)),
    )
    return {
        'kind':      'hyperbolic_cylinder',
        'center':    (0.0, 16.0 / 3.0, 10.0),
        'axis':      (0.0, 0.0, 1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'major':     16.0,
        'minor':     10.0,
        'poles':     poles,
        'span':      (10.0 ** 2 + (16.0 / 3.0) ** 2 + 10.0 ** 2) ** 0.5,
    }


def _other_leftover_expected():
    """Offset of an other leftover — Wave 178. Bbox-only."""
    return {
        'kind':   'other',
        'bbox':   (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset': 1.5,
    }


def _nested_offset_other_leftover_expected():
    """Offset of a nested Offset-of-other leftover — Wave 179."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   3.5,
    }


def _triple_nested_offset_other_leftover_expected():
    """Offset of a triple-nested Offset-of-other leftover — Wave 180."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   4.5,
    }


def _quadruple_nested_offset_other_leftover_expected():
    """Offset of a quadruple-nested Offset-of-other leftover — Wave 181."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   5.5,
    }


def _quintuple_nested_offset_other_leftover_expected():
    """Offset of a quintuple-nested Offset-of-other leftover — Wave 182."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   6.5,
    }


def _sextuple_nested_offset_other_leftover_expected():
    """Offset of a sextuple-nested Offset-of-other leftover — Wave 183."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   7.5,
    }


def _septuple_nested_offset_other_leftover_expected():
    """Offset of a septuple-nested Offset-of-other leftover — Wave 184."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   8.5,
    }


def _octuple_nested_offset_other_leftover_expected():
    """Offset of an octuple-nested Offset-of-other leftover — Wave 185."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   9.5,
    }


def _nonuple_nested_offset_other_leftover_expected():
    """Offset of a nonuple-nested Offset-of-other leftover — Wave 186."""
    return {
        'kind':     'other',
        'leftover': 'extrusion',
        'center':   (0.0, 0.0, 0.0),
        'axis':     (4.0 / 13.0, 0.0, 12.0 / 13.0),
        'circle_axis': (0.0, 0.0, 1.0),
        'radius':   10.0,
        'bbox':     (0.0, 0.0, 0.0, 20.0, 16.0, 12.0),
        'offset':   10.5,
    }


def _parabolic_cone_expected():
    """Degree 2×1 parabolic-cone leftover — Wave 177."""
    from kenforma.drawing.binding.occ_attrs import parabolic_cone_attrs
    poles = (
        ((-10.0, 0.0, 0.0), (6.0, 8.0, 0.0), (10.0, 0.0, 0.0)),
        ((-4.0, 0.0, 12.0), (2.4, 3.2, 12.0), (4.0, 0.0, 12.0)),
    )
    return parabolic_cone_attrs(poles)


def _hyperbolic_cone_expected():
    """Degree 2×1 hyperbolic-cone leftover — Wave 176."""
    poles = (
        ((-10.0, 0.0, 0.0), (0.0, 16.0, 0.0), (10.0, 0.0, 0.0)),
        ((-4.0, 0.0, 12.0), (0.0, 6.4, 12.0), (4.0, 0.0, 12.0)),
    )
    return {
        'kind':      'hyperbolic_cone',
        'apex':      (0.0, 0.0, 20.0),
        'center':    (0.0, 22.4 / 6.0, 6.0),
        'axis':      (0.0, 0.0, -1.0),
        'major_dir': (1.0, 0.0, 0.0),
        'major':     16.0,
        'minor':     10.0,
        'poles':     poles,
        'span':      13.655442545414306,
    }


def _parabolic_cylinder_expected():
    """Degree 2×1 parabolic-cylinder leftover — Wave 175."""
    poles = (
        ((0.0, 0.0, 0.0), (0.0, 16.0, 0.0), (20.0, 16.0, 0.0)),
        ((0.0, 0.0, 20.0), (0.0, 16.0, 20.0), (20.0, 16.0, 20.0)),
    )
    return {
        'kind':      'parabolic_cylinder',
        'center':    (20.0 / 3.0, 32.0 / 3.0, 10.0),
        'axis':      (0.0, 0.0, 1.0),
        'major_dir': (5.0 / (41.0 ** 0.5), 4.0 / (41.0 ** 0.5), 0.0),
        'major':     (164.0 ** 0.5),
        'minor':     (164.0 ** 0.5),
        'poles':     poles,
        'span':      (2756.0 ** 0.5) / 3.0,
    }


def _loft_expected():
    """ThruSections leftover: elliptical sections along a polyline."""
    stations = (
        (20.0, 0.0, 0.0),
        (20.0, 12.0, 0.0),
        (12.0, 24.0, 0.0),
        (0.0, 24.0, 0.0),
    )
    majors = (10.0, 8.0, 7.0, 5.0)
    minors = (6.0, 4.0, 5.0, 3.0)
    sections = []
    length = 0.0
    for j, ctr in enumerate(stations):
        if j == 0:
            d = tuple(stations[1][i] - stations[0][i] for i in range(3))
        elif j == 3:
            d = tuple(stations[3][i] - stations[2][i] for i in range(3))
        else:
            d = tuple(stations[j + 1][i] - stations[j - 1][i] for i in range(3))
        n = math.sqrt(sum(c * c for c in d))
        axis = tuple(c / n for c in d)
        # major_dir is axis × +Z; fall back to axis × +X
        # when the tangent is vertical (same as the
        # leftover pole grid).
        side = (axis[1], -axis[0], 0.0)
        sl = math.sqrt(sum(c * c for c in side))
        if sl <= 1e-12:
            side = (0.0, axis[2], -axis[1])
            sl = math.sqrt(sum(c * c for c in side))
        major_dir = tuple(c / sl for c in side)
        sections.append((ctr, axis, major_dir, majors[j], minors[j]))
        if j:
            length += math.dist(stations[j - 1], stations[j])
    return {
        'kind':       'loft',
        'start':      stations[0],
        'end':        stations[3],
        'start_axis': sections[0][1],
        'end_axis':   sections[-1][1],
        'sections':   tuple(sections),
        'span':       length,
    }


def _pipe_expected():
    """Planar non-circular-spine pipe: minor 6.0 → 3.0 mm."""
    stations = (
        (20.0, 0.0, 0.0),
        (20.0, 12.0, 0.0),
        (12.0, 24.0, 0.0),
        (0.0, 24.0, 0.0),
    )
    length = (
        math.dist(stations[0], stations[1])
        + math.dist(stations[1], stations[2])
        + math.dist(stations[2], stations[3])
    )
    d0 = tuple(stations[1][i] - stations[0][i] for i in range(3))
    d1 = tuple(stations[3][i] - stations[2][i] for i in range(3))
    n0 = math.sqrt(sum(c * c for c in d0))
    n1 = math.sqrt(sum(c * c for c in d1))
    return {
        'kind':        'pipe',
        'start':       stations[0],
        'end':         stations[3],
        'start_axis':  tuple(c / n0 for c in d0),
        'end_axis':    tuple(c / n1 for c in d1),
        'minor_start': 6.0,
        'minor_end':   3.0,
        'length':      length,
        'stations':    stations,
    }


class TestCanalLaterals:
    """Tapered-arc ``.lateral`` owns the canal, not a torus.

    OCC leaves the pipe as ``other`` (BSpline), Wave 162
    ``bspline_surface``, or Wave 163 ``canal``. One name may own
    several pieces if a seam split them. Caps stay exclusive.
    Plane-phantom 0: this path never emits or consumes a plane.
    """

    def test_other_on_the_pipe_binds(self):
        nf = _NF('Taper.lateral')
        expected = _canal_expected()
        box = _canal_aabb(expected)
        assigned = assign_matches(
            [(nf, expected)],
            [('pipe', {'kind': 'other', 'bbox': box})],
        )
        assert assigned[nf] == 'pipe'

    def test_seam_split_bspline_surfaces_are_one_name(self):
        nf = _NF('Taper.lateral')
        expected = _canal_expected()
        box = _canal_aabb(expected)
        mid_x = 0.5 * (box[0] + box[3])
        left = (box[0], box[1], box[2], mid_x, box[4], box[5])
        right = (mid_x, box[1], box[2], box[3], box[4], box[5])
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('a', {'kind': 'bspline_surface', 'bbox': left}),
             ('b', {'kind': 'bspline_surface', 'bbox': right})],
        )
        assert set(assigned[nf]) == {'a', 'b'}

    def test_seam_split_others_are_one_name(self):
        nf = _NF('Taper.lateral')
        expected = _canal_expected()
        box = _canal_aabb(expected)
        # Two halves that still sit inside the predicted pipe.
        mid_x = 0.5 * (box[0] + box[3])
        left = (box[0], box[1], box[2], mid_x, box[4], box[5])
        right = (mid_x, box[1], box[2], box[3], box[4], box[5])
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('a', {'kind': 'other', 'bbox': left}),
             ('b', {'kind': 'other', 'bbox': right})],
        )
        assert set(assigned[nf]) == {'a', 'b'}

    def test_caps_stay_exclusive(self):
        nf_lat = _NF('Taper.lateral')
        nf_bot = _NF('Taper.bottom')
        expected = _canal_expected()
        box = _canal_aabb(expected)
        cap = {'kind': 'plane', 'normal': (0.0, -1.0, 0.0),
               'point': (25.4, 0.0, 0.0), 'outer_radius': 6.35}
        assigned = assign_matches_multi(
            [(nf_lat, expected), (nf_bot, cap)],
            [('pipe', {'kind': 'other', 'bbox': box}),
             ('cap', cap)],
        )
        assert assigned[nf_lat] == ('pipe',)
        assert assigned[nf_bot] == ('cap',)

    def test_torus_is_not_claimed(self):
        nf = _NF('Taper.lateral')
        expected = _canal_expected()
        torus = {
            'kind': 'torus', 'center': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0), 'major_radius': 25.4,
            'minor_radius': 6.35,
        }
        assigned = assign_matches([(nf, expected)], [('tor', torus)])
        assert assigned == {}

    def test_distant_other_is_not_claimed(self):
        nf = _NF('Taper.lateral')
        expected = _canal_expected()
        far = {'kind': 'other', 'bbox': (200.0, 200.0, 200.0,
                                         210.0, 210.0, 210.0)}
        assigned = assign_matches([(nf, expected)], [('blob', far)])
        assert assigned == {}

    def test_grouping_does_not_fire_for_a_plane(self):
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35,
        }
        candidates = [
            (('pipe',), {'kind': 'other', 'bbox': (0.0, 0.0, 0.0,
                                                   1.0, 1.0, 1.0)}),
        ]
        assert _with_canal_laterals(plane, candidates) is candidates

    def test_plane_cap_remnants_is_unchanged(self):
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.35,
        }
        candidates = [
            (('a',), {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                      'point': (0.0, 0.0, 0.0)}),
        ]
        assert _with_plane_cap_remnants(plane, candidates) is candidates


class TestPipeLaterals:
    """Non-circular-spine ``.lateral`` owns the pipe, not a canal.

    OCC leaves the pipe as ``other`` (BSpline), Wave 162
    ``bspline_surface``, or Wave 164 ``pipe``. One name may own
    several pieces if a seam split them. Caps stay exclusive.
    Plane-phantom 0: this path never emits or consumes a plane.
    """

    def test_other_on_the_pipe_binds(self):
        nf = _NF('Hose.lateral')
        expected = _pipe_expected()
        box = _pipe_aabb(expected)
        assigned = assign_matches(
            [(nf, expected)],
            [('pipe', {'kind': 'other', 'bbox': box})],
        )
        assert assigned[nf] == 'pipe'

    def test_seam_split_bspline_surfaces_are_one_name(self):
        nf = _NF('Hose.lateral')
        expected = _pipe_expected()
        box = _pipe_aabb(expected)
        mid_x = 0.5 * (box[0] + box[3])
        left = (box[0], box[1], box[2], mid_x, box[4], box[5])
        right = (mid_x, box[1], box[2], box[3], box[4], box[5])
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('a', {'kind': 'bspline_surface', 'bbox': left}),
             ('b', {'kind': 'bspline_surface', 'bbox': right})],
        )
        assert set(assigned[nf]) == {'a', 'b'}

    def test_caps_stay_exclusive(self):
        nf_lat = _NF('Hose.lateral')
        nf_bot = _NF('Hose.bottom')
        expected = _pipe_expected()
        box = _pipe_aabb(expected)
        cap = {'kind': 'plane', 'normal': (0.0, -1.0, 0.0),
               'point': (0.0, 0.0, 0.0), 'outer_radius': 6.0}
        assigned = assign_matches_multi(
            [(nf_lat, expected), (nf_bot, cap)],
            [('pipe', {'kind': 'other', 'bbox': box}),
             ('cap', cap)],
        )
        assert assigned[nf_lat] == ('pipe',)
        assert assigned[nf_bot] == ('cap',)

    def test_canal_is_not_claimed(self):
        nf = _NF('Hose.lateral')
        expected = _pipe_expected()
        assigned = assign_matches(
            [(nf, expected)], [('can', _canal_expected())])
        assert assigned == {}

    def test_grouping_does_not_fire_for_a_plane(self):
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.0,
        }
        candidates = [
            (('pipe',), {'kind': 'other', 'bbox': (0.0, 0.0, 0.0,
                                                   1.0, 1.0, 1.0)}),
        ]
        assert _with_pipe_laterals(plane, candidates) is candidates


class TestLoftLaterals:
    """ThruSections ``.lateral`` owns the loft, not a pipe.

    OCC leaves the loft as ``other`` (BSpline), Wave 162
    ``bspline_surface``, or Wave 165 ``loft``. One name may own
    several pieces if a seam split them. Caps stay exclusive.
    Plane-phantom 0: this path never emits or consumes a plane.
    """

    def test_other_on_the_loft_binds(self):
        nf = _NF('Duct.lateral')
        expected = _loft_expected()
        box = _loft_aabb(expected)
        assigned = assign_matches(
            [(nf, expected)],
            [('loft', {'kind': 'other', 'bbox': box})],
        )
        assert assigned[nf] == 'loft'

    def test_seam_split_bspline_surfaces_are_one_name(self):
        nf = _NF('Duct.lateral')
        expected = _loft_expected()
        box = _loft_aabb(expected)
        mid_x = 0.5 * (box[0] + box[3])
        left = (box[0], box[1], box[2], mid_x, box[4], box[5])
        right = (mid_x, box[1], box[2], box[3], box[4], box[5])
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('a', {'kind': 'bspline_surface', 'bbox': left}),
             ('b', {'kind': 'bspline_surface', 'bbox': right})],
        )
        assert set(assigned[nf]) == {'a', 'b'}

    def test_caps_stay_exclusive(self):
        nf_lat = _NF('Duct.lateral')
        nf_bot = _NF('Duct.bottom')
        expected = _loft_expected()
        box = _loft_aabb(expected)
        cap = {'kind': 'plane', 'normal': (0.0, -1.0, 0.0),
               'point': (0.0, 0.0, 0.0), 'outer_radius': 6.0}
        assigned = assign_matches_multi(
            [(nf_lat, expected), (nf_bot, cap)],
            [('loft', {'kind': 'other', 'bbox': box}),
             ('cap', cap)],
        )
        assert assigned[nf_lat] == ('loft',)
        assert assigned[nf_bot] == ('cap',)

    def test_pipe_is_not_claimed(self):
        nf = _NF('Duct.lateral')
        expected = _loft_expected()
        assigned = assign_matches(
            [(nf, expected)], [('pipe', _pipe_expected())])
        assert assigned == {}

    def test_grouping_does_not_fire_for_a_plane(self):
        plane = {
            'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'outer_radius': 6.0,
        }
        candidates = [
            (('loft',), {'kind': 'other', 'bbox': (0.0, 0.0, 0.0,
                                                   1.0, 1.0, 1.0)}),
        ]
        assert _with_loft_laterals(plane, candidates) is candidates


# ── shell .inner (offset planes / cylinder, one name) ─────────────────────────


class TestShellInners:
    """A polygonal shell ``.inner`` owns every offset cavity face.

    One name, several planes — not a seam split. Host outers stay
    exclusive. A pipe (one inner cylinder, no list) does not take
    this path.
    """

    def _inner_expected(self):
        floor = {
            'kind': 'plane', 'normal': (0.0, 0.0, -1.0),
            'point': (5.0, 5.0, 2.0),
        }
        side = {
            'kind': 'plane', 'normal': (1.0, 0.0, 0.0),
            'point': (8.0, 5.0, 5.0),
        }
        return {
            **floor,
            'shell_inner_segments': [floor, side],
        }

    def test_two_offset_planes_are_one_name(self):
        nf = _NF('Skin.inner')
        expected = self._inner_expected()
        floor = {'kind': 'plane', 'normal': (0.0, 0.0, -1.0),
                 'point': (5.0, 5.0, 2.0),
                 'bbox': (2.0, 2.0, 1.9, 8.0, 8.0, 2.1)}
        side = {'kind': 'plane', 'normal': (1.0, 0.0, 0.0),
                'point': (8.0, 5.0, 5.0),
                'bbox': (7.9, 2.0, 2.0, 8.1, 8.0, 8.0)}
        assigned = assign_matches_multi(
            [(nf, expected)],
            [('floor', floor), ('side', side)],
        )
        assert set(assigned[nf]) == {'floor', 'side'}

    def test_host_outer_stays_exclusive(self):
        nf_inner = _NF('Skin.inner')
        nf_host = _NF('Boss.bottom')
        expected = self._inner_expected()
        host = {'kind': 'plane', 'normal': (0.0, 0.0, -1.0),
                'point': (5.0, 5.0, 0.0),
                'bbox': (0.0, 0.0, -0.1, 10.0, 10.0, 0.1)}
        floor = {'kind': 'plane', 'normal': (0.0, 0.0, -1.0),
                 'point': (5.0, 5.0, 2.0),
                 'bbox': (2.0, 2.0, 1.9, 8.0, 8.0, 2.1)}
        side = {'kind': 'plane', 'normal': (1.0, 0.0, 0.0),
                'point': (8.0, 5.0, 5.0),
                'bbox': (7.9, 2.0, 2.0, 8.1, 8.0, 8.0)}
        assigned = assign_matches_multi(
            [(nf_inner, expected),
             (nf_host, {'kind': 'plane', 'normal': (0.0, 0.0, -1.0),
                        'point': (5.0, 5.0, 0.0)})],
            [('host', host), ('floor', floor), ('side', side)],
        )
        assert 'host' in assigned[nf_host]
        assert 'host' not in assigned[nf_inner]
        assert set(assigned[nf_inner]) == {'floor', 'side'}

    def test_a_pipe_without_segments_does_not_fire(self):
        cyl = {
            'kind': 'cylinder', 'axis': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0), 'radius': 8.0,
        }
        candidates = [
            (('inner',), cyl),
            (('outer',), {**cyl, 'radius': 10.0}),
        ]
        assert _with_shell_inners(cyl, candidates) is candidates
