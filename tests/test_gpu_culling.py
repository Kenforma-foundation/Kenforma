"""
tests/test_gpu_culling.py
=========================
Tests for ``kenforma.gpu.culling`` — R1 stage 2's CPU half.

The two things that can go wrong
--------------------------------
**The frustum can disagree with the shader.** ``uFov`` is not the
vertical field of view: the shader builds its ray from
``uv = (fragCoord - resolution*0.5) / resolution.y``, so ``uv.y`` runs to
±0.5 and the visible half-angle is ``atan(0.5 * tan(uFov/2))``. That
factor of two has already cost this seat one wrong test. So the frustum
is checked against ``kenforma.gpu.face_pick.camera_ray``, which mirrors
the shader's ray generation — not against a restatement of the same
arithmetic.

**The cull can be too aggressive.** ``sdf_scene`` is read by more than
the primary ray, and an instance removed from it stops casting shadows
and stops occluding ambient light. A missing shadow reads as a bug, not
as a level of detail. The pad that prevents it is the shader's own
shadow ``tmax``, and a test pins the two together.

Nothing here needs a GPU or a display.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu.culling import (
    AO_REACH_M,
    KEY_LIGHT_DIR,
    SHADOW_REACH_M,
    SUBPIXEL_RADIUS_PX,
    TIER_SKIP,
    TIER_TRACE,
    aabb_visible,
    frustum_planes,
    projected_radius_px,
    select_tiers,
    tier_report,
)
from kenforma.gpu.face_pick import camera_ray

CAM = (0.4, 0.5, 3.0)
TGT = (0.0, 0.0, 0.0)
FOV = 45.0
W, H = 1600, 1000


def _inside(planes, p, eps=1e-9):
    return all(float(np.dot(n, np.asarray(p))) + d >= -eps
               for n, d in planes)


class TestTheFrustumIsTheShadersFrustum:
    """Checked against the ray generator that mirrors the shader, so a
    change to either has to be made to both."""

    def _planes(self, pad=0.0):
        return frustum_planes(CAM, TGT, FOV, W, H, near=0.0, far=20.0,
                              pad_m=pad)

    @pytest.mark.parametrize('px,py', [
        (0.5, 0.5), (W - 0.5, 0.5), (0.5, H - 0.5), (W - 0.5, H - 0.5),
        (W / 2, H / 2), (W / 2, 0.5), (0.5, H / 2), (W - 0.5, H / 2),
    ])
    @pytest.mark.parametrize('t', [0.01, 0.5, 1.0, 3.0, 10.0, 19.5])
    def test_every_pixel_ray_stays_inside(self, px, py, t):
        planes = self._planes()
        o, rd = camera_ray(px, py, W, H, CAM, TGT, FOV)
        p = np.asarray(o) + np.asarray(rd) * t
        assert _inside(planes, p), f'pixel ({px}, {py}) at t={t} was culled'

    @pytest.mark.parametrize('px,py', [
        (-0.35 * W, H / 2), (1.35 * W, H / 2),
        (W / 2, -0.35 * H), (W / 2, 1.35 * H),
    ])
    def test_a_ray_well_off_screen_is_outside(self, px, py):
        """Otherwise the frustum is so loose it culls nothing."""
        planes = self._planes()
        o, rd = camera_ray(px, py, W, H, CAM, TGT, FOV)
        assert not _inside(planes, np.asarray(o) + np.asarray(rd) * 3.0)

    def test_behind_the_camera_is_outside(self):
        planes = self._planes()
        assert not _inside(planes, (0.4, 0.5, 6.0))

    def test_past_max_dist_is_outside(self):
        """far defaults to the shader's MAX_DIST; a ray that has gone
        that far has already given up."""
        planes = self._planes()
        fwd = np.asarray(TGT) - np.asarray(CAM)
        fwd = fwd / np.linalg.norm(fwd)
        assert not _inside(planes, np.asarray(CAM) + fwd * 25.0)

    def test_the_aspect_ratio_is_read_the_shaders_way(self):
        """uv.x runs to ±aspect/2, so a wide window sees more sideways
        and exactly as much vertically."""
        wide = frustum_planes(CAM, TGT, FOV, 3200, 1000, pad_m=0.0)
        tall = frustum_planes(CAM, TGT, FOV, 1000, 1000, pad_m=0.0)
        o, rd = camera_ray(3199.5, 500, 3200, 1000, CAM, TGT, FOV)
        p = np.asarray(o) + np.asarray(rd) * 3.0
        assert _inside(wide, p)
        assert not _inside(tall, p)

    def test_the_vertical_extent_does_not_depend_on_width(self):
        wide = frustum_planes(CAM, TGT, FOV, 3200, 1000, pad_m=0.0)
        tall = frustum_planes(CAM, TGT, FOV, 1000, 1000, pad_m=0.0)
        o, rd = camera_ray(500, 999.5, 1000, 1000, CAM, TGT, FOV)
        p = np.asarray(o) + np.asarray(rd) * 3.0
        assert _inside(tall, p) and _inside(wide, p)


class TestTheCullIsConservative:
    """A false negative deletes geometry. A false positive costs a
    little work."""

    def test_a_box_straddling_a_plane_is_kept(self):
        planes = frustum_planes(CAM, TGT, FOV, W, H, pad_m=0.0)
        o, rd = camera_ray(0.5, H / 2, W, H, CAM, TGT, FOV)
        edge = np.asarray(o) + np.asarray(rd) * 3.0
        assert aabb_visible(planes, edge - 0.2, edge + 0.2)

    def test_a_box_containing_the_whole_frustum_is_kept(self):
        planes = frustum_planes(CAM, TGT, FOV, W, H, pad_m=0.0)
        assert aabb_visible(planes, (-50, -50, -50), (50, 50, 50))

    def test_a_box_far_to_one_side_is_dropped(self):
        planes = frustum_planes(CAM, TGT, FOV, W, H, pad_m=0.0)
        assert not aabb_visible(planes, (-100, -0.1, -0.1), (-99, 0.1, 0.1))

    def test_a_degenerate_box_is_handled(self):
        """A flat or zero-volume instance bbox is a real state."""
        planes = frustum_planes(CAM, TGT, FOV, W, H, pad_m=0.0)
        assert aabb_visible(planes, (0, 0, 0), (0, 0, 0))


class TestThePadIsTheShadersShadowReach:
    """An instance removed from sdf_scene stops casting shadows and
    stops occluding ambient light. The pad is what makes the cull exact
    rather than approximate."""

    def test_the_constant_matches_the_shader(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        assert f'0.01, {SHADOW_REACH_M}, 12.0' in _FRAG_TEMPLATE

    def test_the_key_light_matches_the_shader(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        x, y, z = KEY_LIGHT_DIR
        assert f'normalize(vec3({x:.1f}, {y:.1f}, {z:.1f}))' in _FRAG_TEMPLATE

    def test_the_ao_reach_matches_the_shader(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        fn = _FRAG_TEMPLATE.split('float calcAO', 1)[1].split(
            'float softShadow', 1)[0]
        assert '0.005' in fn
        assert '0.08 * float(i) / 5.0' in fn
        assert AO_REACH_M == pytest.approx(0.005 + 0.08)

    def test_the_shadow_reach_covers_the_ao_reach(self):
        assert SHADOW_REACH_M > AO_REACH_M

    def test_an_occluder_just_outside_the_view_is_kept(self):
        """The case the pad exists for: off to the side, but close
        enough to a visible surface to cast into it."""
        padded = frustum_planes(CAM, TGT, FOV, W, H)
        bare = frustum_planes(CAM, TGT, FOV, W, H, pad_m=0.0)
        o, rd = camera_ray(0.5, H / 2, W, H, CAM, TGT, FOV)
        edge = np.asarray(o) + np.asarray(rd) * 3.0
        # Half a metre beyond the left edge — inside the shadow reach.
        # Screen-right is the camera basis (world +Z), the same one
        # the frustum uses.
        from kenforma.gpu.view_basis import pole_safe_basis
        _f, right, _u = pole_safe_basis(CAM, TGT)
        just_outside = edge - right * 0.5
        assert not aabb_visible(bare, just_outside - 0.01,
                                just_outside + 0.01)
        assert aabb_visible(padded, just_outside - 0.01,
                            just_outside + 0.01)

    def test_an_occluder_far_beyond_the_reach_is_dropped(self):
        planes = frustum_planes(CAM, TGT, FOV, W, H)
        assert not aabb_visible(planes, (-100, -0.1, -0.1), (-99, 0.1, 0.1))

    def test_the_pad_is_applied_to_every_plane(self):
        """Including near and far: a shadow caster behind the camera can
        still reach a surface in front of it."""
        bare = frustum_planes(CAM, TGT, FOV, W, H, pad_m=0.0)
        padded = frustum_planes(CAM, TGT, FOV, W, H, pad_m=1.0)
        for (n0, d0), (n1, d1) in zip(bare, padded):
            assert np.allclose(n0, n1)
            assert d1 == pytest.approx(d0 + 1.0)


class TestProjectedSize:

    def test_a_closer_box_is_larger(self):
        near = projected_radius_px((-0.1,) * 3, (0.1,) * 3, (0, 0, 1.0),
                                   FOV, H)
        far = projected_radius_px((-0.1,) * 3, (0.1,) * 3, (0, 0, 10.0),
                                  FOV, H)
        assert near > far

    def test_it_scales_inversely_with_distance(self):
        a = projected_radius_px((-0.1,) * 3, (0.1,) * 3, (0, 0, 2.0), FOV, H)
        b = projected_radius_px((-0.1,) * 3, (0.1,) * 3, (0, 0, 4.0), FOV, H)
        assert a == pytest.approx(2 * b, rel=1e-6)

    def test_it_scales_with_resolution(self):
        a = projected_radius_px((-0.1,) * 3, (0.1,) * 3, (0, 0, 3.0), FOV, 500)
        b = projected_radius_px((-0.1,) * 3, (0.1,) * 3, (0, 0, 3.0), FOV, 1000)
        assert b == pytest.approx(2 * a, rel=1e-6)

    def test_it_uses_the_shaders_scale_factor(self):
        """One uv unit is height_px pixels, and a world offset r at
        distance d is r / (d * tan(uFov/2)) of uv."""
        r, d = 0.1, 3.0
        want = (r * math.sqrt(3)) / (d * math.tan(math.radians(FOV) / 2)) * H
        got = projected_radius_px((-r,) * 3, (r,) * 3, (0, 0, d), FOV, H)
        assert got == pytest.approx(want, rel=1e-9)

    def test_a_box_around_the_camera_is_infinite(self):
        assert projected_radius_px((-5,) * 3, (5,) * 3, (0, 0, 0),
                                   FOV, H) == float('inf')

    def test_the_subpixel_threshold_is_a_radius_not_a_diameter(self):
        assert 0 < SUBPIXEL_RADIUS_PX < 1


class TestTierSelection:

    def _bounds(self, n, spread=0.3):
        return [((i * spread - 0.1, -0.1, -0.1),
                 (i * spread + 0.1, 0.1, 0.1)) for i in range(n)]

    def test_instances_in_view_are_traced(self):
        tiers = select_tiers(self._bounds(1), CAM, TGT, FOV, W, H)
        assert tiers == [TIER_TRACE]

    def test_instances_far_away_are_skipped(self):
        bounds = [((-500, -0.1, -0.1), (-499, 0.1, 0.1))]
        assert select_tiers(bounds, CAM, TGT, FOV, W, H) == [TIER_SKIP]

    def test_a_part_less_instance_is_skipped(self):
        """Nothing to contribute, and its row must still exist so the
        ids either side do not shift."""
        tiers = select_tiers([None] + self._bounds(1), CAM, TGT, FOV, W, H)
        assert tiers[0] == TIER_SKIP
        assert tiers[1] == TIER_TRACE
        assert len(tiers) == 2

    def test_one_tier_per_instance_in_order(self):
        bounds = self._bounds(20, spread=2.0)
        tiers = select_tiers(bounds, CAM, TGT, FOV, W, H)
        assert len(tiers) == 20
        assert set(tiers) <= {TIER_TRACE, TIER_SKIP}

    def test_turning_the_camera_changes_what_is_traced(self):
        """The exit criterion's demonstration, in the cull itself."""
        bounds = self._bounds(40, spread=1.0)
        facing = select_tiers(bounds, (0, 0, 3), (0, 0, 0), FOV, W, H)
        away = select_tiers(bounds, (0, 0, 3), (0, 0, 6), FOV, W, H)
        assert sum(1 for t in away if t == TIER_SKIP) > \
            sum(1 for t in facing if t == TIER_SKIP)

    def test_a_thousand_instances(self):
        bounds = self._bounds(1000, spread=0.05)
        tiers = select_tiers(bounds, CAM, TGT, FOV, W, H)
        assert len(tiers) == 1000


class TestTheReport:

    def test_it_counts_both_tiers(self):
        bounds = [((-0.1, -0.1, -0.1), (0.1, 0.1, 0.1)),
                  ((-500, -0.1, -0.1), (-499, 0.1, 0.1))]
        r = tier_report(bounds, CAM, TGT, FOV, W, H)
        assert r['n'] == 2
        assert r['n_traced'] == 1
        assert r['n_skipped'] == 1
        assert r['n_traced'] + r['n_skipped'] == r['n']

    def test_it_reports_a_radius_per_instance(self):
        bounds = [((-0.1, -0.1, -0.1), (0.1, 0.1, 0.1))] * 3
        r = tier_report(bounds, CAM, TGT, FOV, W, H)
        assert len(r['radii_px']) == 3
        assert all(x > 0 for x in r['radii_px'])

    def test_a_part_less_instance_has_no_radius(self):
        r = tier_report([None], CAM, TGT, FOV, W, H)
        assert r['radii_px'] == [0.0]
        assert r['n_traced'] == 0

    def test_subpixel_instances_are_counted(self):
        tiny = ((-1e-4, -1e-4, -1e-4), (1e-4, 1e-4, 1e-4))
        big = ((-0.1, -0.1, -0.1), (0.1, 0.1, 0.1))
        r = tier_report([tiny, big], CAM, TGT, FOV, W, H)
        assert r['n_subpixel'] == 1

    def test_nothing_visible_is_not_an_error(self):
        r = tier_report([((-500, 0, 0), (-499, 1, 1))], CAM, TGT, FOV, W, H)
        assert r['n_traced'] == 0
        assert r['max_radius_px'] == 0.0
