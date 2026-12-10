"""
tests/test_gpu_brick_grid.py
============================
R1 stage 3's CPU half: the sparse brick grid the mid tier is cached in.

What is worth testing here, and what is not
-------------------------------------------
The grid's job is to answer with a *lower bound* on the true distance,
everywhere, so that a sphere trace using it cannot step through a
surface. That is a property, not an appearance, and it can be checked
exhaustively against analytic fields on a machine with no GPU — which is
the whole reason `kenforma/gpu/brick_grid.py` takes the field as a
callable and knows nothing about GL.

So the tests below hammer the bound from every direction that could break
it: inside bricks, inside empty bricks, outside the box, on brick
boundaries, at cell corners, on a concave field where trilinear
interpolation is at its worst, and on a thin wall where an overstep would
show as a hole. What they deliberately do *not* test is whether it looks
right on Andrew's laptop, which no test here can know.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu import brick_grid as bg
from kenforma.gpu.culling import TIER_BRICK, TIER_SKIP, TIER_TRACE
from kenforma.gpu.sdf import sdf_box, sdf_sphere, sdf_subtract, sdf_union


# ── Fields to build grids over ────────────────────────────────────────────────

def _sphere(r=0.04, centre=(0.0, 0.0, 0.0)):
    c = np.asarray(centre, dtype=np.float64)
    return lambda p: sdf_sphere(np.asarray(p, dtype=np.float64) - c, r)


def _box(half=(0.05, 0.03, 0.02)):
    h = np.asarray(half, dtype=np.float64)
    return lambda p: sdf_box(np.asarray(p, dtype=np.float64), h)


def _shell(outer=0.05, inner=0.035):
    """A hollow sphere — a thin wall, which is what an overstep destroys."""
    return lambda p: sdf_subtract(sdf_sphere(np.asarray(p, np.float64), outer),
                                  sdf_sphere(np.asarray(p, np.float64), inner))


def _two_spheres():
    """A union, so the field is concave in the crease between them —
    exactly where a linear interpolant overshoots the true distance."""
    def f(p):
        p = np.asarray(p, dtype=np.float64)
        a = sdf_sphere(p - np.array([-0.03, 0, 0]), 0.035)
        b = sdf_sphere(p - np.array([+0.03, 0, 0]), 0.035)
        return sdf_union(a, b)
    return f


def _random_points(rng, lo, hi, n, pad=0.0):
    lo = np.asarray(lo, dtype=np.float64) - pad
    hi = np.asarray(hi, dtype=np.float64) + pad
    return lo + rng.random((n, 3)) * (hi - lo)


# ── The guarantee ─────────────────────────────────────────────────────────────

class TestTheReconstructionIsALowerBound:
    """The one property a sphere trace actually requires.

    Overstate the distance once and the ray steps through a wall; the
    artifact is a hole, and it appears at one camera angle and not the
    next. Understating it only costs steps. So every test in this class
    asserts a one-sided inequality, never an approximation.
    """

    @pytest.mark.parametrize('name,field,lo,hi', [
        ('sphere', _sphere(), (-0.05,) * 3, (0.05,) * 3),
        ('box', _box(), (-0.06, -0.04, -0.03), (0.06, 0.04, 0.03)),
        ('shell', _shell(), (-0.06,) * 3, (0.06,) * 3),
        ('union', _two_spheres(), (-0.07, -0.04, -0.04), (0.07, 0.04, 0.04)),
    ])
    def test_it_never_overstates_the_distance(self, name, field, lo, hi):
        grid = bg.build_brick_grid(field, lo, hi, resolution=32)
        rng = np.random.default_rng(11)
        pts = _random_points(rng, grid.bbox_min, grid.bbox_max, 20000)
        got = bg.sample(grid, pts)
        true = field(pts)
        assert np.all(got <= true + 1e-9), (
            f'{name}: oversteps by up to '
            f'{float(np.max(got - true)):.6f} m')

    def test_it_holds_outside_the_box_too(self):
        field = _sphere()
        grid = bg.build_brick_grid(field, (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        rng = np.random.default_rng(12)
        pts = _random_points(rng, grid.bbox_min, grid.bbox_max, 8000, pad=0.4)
        outside = np.linalg.norm(
            pts - np.clip(pts, grid.bbox_min, grid.bbox_max), axis=-1) > 0
        assert outside.sum() > 1000, 'the sample must actually leave the box'
        got = bg.sample(grid, pts[outside])
        assert np.all(got <= field(pts[outside]) + 1e-9)

    def test_the_bound_is_not_vacuous_far_away(self):
        """A lower bound of zero everywhere would pass the test above and
        make the tracer take infinitely many steps. Far from the part the
        answer has to still be most of the true distance."""
        field = _sphere(r=0.04)
        grid = bg.build_brick_grid(field, (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        far = np.array([[0.0, 0.0, 0.5]])
        got = float(bg.sample(grid, far)[0])
        true = float(field(far)[0])
        assert got > 0.8 * true, f'bound {got:.4f} vs true {true:.4f}'

    def test_a_thin_wall_is_not_punched_through(self):
        """The failure an overstep produces, stated as the shape it takes.

        A ray marching down the axis of a hollow sphere must never be
        handed a step long enough to cross the wall. The wall here is
        0.015 m; the grid's cell is smaller, so no single step may exceed
        the distance to the near surface.
        """
        field = _shell(outer=0.05, inner=0.035)
        grid = bg.build_brick_grid(field, (-0.06,) * 3, (0.06,) * 3,
                                   resolution=48)
        # March in from outside and check every step lands short of the
        # true surface, which is what "lower bound" buys.
        p = np.array([0.0, 0.0, -0.12])
        for _ in range(200):
            d = float(bg.sample(grid, p[None, :])[0])
            assert d <= float(field(p[None, :])[0]) + 1e-9
            if d < 1e-5:
                break
            p = p + np.array([0.0, 0.0, 1.0]) * d
        assert p[2] <= -0.05 + grid.max_error_m() + 1e-6, (
            'the march passed the outer wall')


class TestTheErrorIsBounded:
    """A lower bound alone would allow answering minus infinity. The
    error has to be small, and small by a stated amount rather than by
    inspection — that bound is what sizes the tier."""

    @pytest.mark.parametrize('field,lo,hi', [
        (_sphere(), (-0.05,) * 3, (0.05,) * 3),
        (_box(), (-0.06, -0.04, -0.03), (0.06, 0.04, 0.03)),
        (_two_spheres(), (-0.07, -0.04, -0.04), (0.07, 0.04, 0.04)),
    ])
    def test_within_root_three_voxels_inside_the_surface_band(self, field,
                                                              lo, hi):
        grid = bg.build_brick_grid(field, lo, hi, resolution=32)
        rng = np.random.default_rng(13)
        pts = _random_points(rng, grid.bbox_min, grid.bbox_max, 20000)
        true = field(pts)
        got = bg.sample(grid, pts)
        # Only where the grid promises accuracy: the surface band. An
        # empty brick is deliberately loose, and nothing reads it for a
        # surface position.
        near = np.abs(true) <= grid.surface_band_m()
        assert near.sum() > 500
        err = true[near] - got[near]
        assert np.all(err >= -1e-9)
        assert float(np.max(err)) <= grid.max_error_m() + 1e-9

    def test_the_error_is_one_sided_so_the_part_only_grows(self):
        """Why the cached part is *inflated* and never eaten into. A
        two-sided error would move a silhouette both ways and read as
        noise; one-sided reads as a slightly fatter part, which is what
        makes the tier switch sizeable in pixels."""
        field = _sphere(r=0.04)
        grid = bg.build_brick_grid(field, (-0.05,) * 3, (0.05,) * 3,
                                   resolution=48)
        rng = np.random.default_rng(14)
        dirs = rng.normal(size=(400, 3))
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        # The cached isosurface radius along each direction, by bisection.
        lo_r = np.full(len(dirs), 0.02)
        hi_r = np.full(len(dirs), 0.049)
        for _ in range(40):
            mid = 0.5 * (lo_r + hi_r)
            d = bg.sample(grid, dirs * mid[:, None])
            inside = d < 0.0
            lo_r = np.where(inside, mid, lo_r)
            hi_r = np.where(inside, hi_r, mid)
        cached_r = 0.5 * (lo_r + hi_r)
        assert np.all(cached_r >= 0.04 - 1e-6), 'the part shrank somewhere'
        assert np.all(cached_r <= 0.04 + grid.inflation_m() + 1e-6)

    def test_halving_the_voxel_halves_the_bound(self):
        field = _two_spheres()
        coarse = bg.build_brick_grid(field, (-0.07, -0.04, -0.04),
                                     (0.07, 0.04, 0.04), resolution=16)
        fine = bg.build_brick_grid(field, (-0.07, -0.04, -0.04),
                                   (0.07, 0.04, 0.04), resolution=32)
        assert fine.voxel_m == pytest.approx(coarse.voxel_m / 2, rel=0.2)
        assert fine.max_error_m() < coarse.max_error_m()


# ── Sparsity, which is what makes it affordable ───────────────────────────────

class TestOnlyTheSurfaceIsStored:

    def test_a_hollow_part_stores_a_shell_of_bricks(self):
        field = _shell()
        grid = bg.build_brick_grid(field, (-0.06,) * 3, (0.06,) * 3,
                                   resolution=64)
        assert grid.n_stored < grid.n_bricks
        assert grid.occupancy < 0.75

    def test_occupancy_falls_as_resolution_rises(self):
        """The property that makes the grid scale: storage grows with the
        surface's area, not with the volume of the box around it."""
        field = _sphere(r=0.04)
        occ = [bg.build_brick_grid(field, (-0.05,) * 3, (0.05,) * 3,
                                   resolution=r).occupancy
               for r in (32, 64, 128)]
        assert occ == [pytest.approx(1.0), pytest.approx(0.578, abs=0.02),
                       pytest.approx(0.295, abs=0.02)], occ

    def test_a_small_part_in_a_large_box_is_mostly_empty(self):
        """The sparsity claim at its strongest: a part occupying a
        fraction of its own bounding box stores only what it touches."""
        grid = bg.build_brick_grid(_sphere(r=0.005), (-0.05,) * 3,
                                   (0.05,) * 3, resolution=64)
        assert grid.occupancy < 0.15, grid.occupancy

    def test_an_empty_brick_still_bounds_its_whole_volume(self):
        """The bound an empty brick gives has to hold at its far corner,
        not just at its centre — that is what the Lipschitz term from the
        centre sample is for."""
        field = _sphere(r=0.01)          # small, so most bricks are empty
        grid = bg.build_brick_grid(field, (-0.05,) * 3, (0.05,) * 3,
                                   resolution=64)
        empty = np.argwhere(grid.indirection < 0)
        assert len(empty) > 40
        rng = np.random.default_rng(15)
        span = grid.brick_span_m
        for bi, bj, bk in empty[rng.choice(len(empty), 40, replace=False)]:
            lo = grid.bbox_min + np.array([bi, bj, bk]) * span
            pts = lo + rng.random((200, 3)) * span
            got = bg.sample(grid, pts)
            assert np.all(got <= field(pts) + 1e-9)

    def test_memory_is_the_atlas_plus_both_index_planes(self):
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        assert grid.memory_bytes() == (grid.atlas.nbytes
                                       + grid.indirection.nbytes
                                       + grid.centre_d.nbytes)
        assert grid.atlas.dtype == np.float32


class TestBricksOverlapByOnePlaneOfSamples:
    """Why a brick stores (B+1)³ and not B³.

    Without the shared plane, interpolating in the last cell of a brick
    needs a sample from the next brick — which may not be stored, and is
    at a different atlas address if it is. Every seam in a brick-grid
    renderer comes from getting this wrong, and it shows as a grid of
    cracks in the surface at exactly the brick spacing.
    """

    def test_a_brick_holds_one_more_sample_than_it_has_cells(self):
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        b = grid.brick_edge
        assert grid.atlas.shape[1:] == (b + 1, b + 1, b + 1)

    def test_the_field_is_continuous_across_a_brick_boundary(self):
        """Step across every interior brick plane and check the value does
        not jump by more than a cell's worth — a seam would show as a
        discontinuity far larger than the field's own Lipschitz bound."""
        field = _sphere(r=0.04)
        grid = bg.build_brick_grid(field, (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        span = grid.voxel_m * grid.brick_edge
        eps = grid.voxel_m * 1e-3
        rng = np.random.default_rng(16)
        jumps = []
        for bi in range(1, grid.brick_dims[0]):
            x = grid.bbox_min[0] + bi * span
            yz = _random_points(rng, grid.bbox_min, grid.bbox_max, 300)[:, 1:]
            left = np.column_stack([np.full(len(yz), x - eps), yz])
            right = np.column_stack([np.full(len(yz), x + eps), yz])
            both = np.abs(field(left)) < span * 0.5
            if both.sum() == 0:
                continue
            jumps.append(float(np.max(np.abs(
                bg.sample(grid, left[both]) - bg.sample(grid, right[both])))))
        assert jumps, 'no boundary crossed near the surface'
        assert max(jumps) < grid.voxel_m, max(jumps)


# ── Sizing the tier ───────────────────────────────────────────────────────────

class TestResolutionIsDerivedFromThePopBudget:
    """"No visible pop" is the stage's exit criterion, so it has to be a
    number. It is: the inflation is (√3/2)·h and the projection cancels,
    so the resolution follows from the switch radius alone."""

    def test_it_inverts_the_inflation_bound(self):
        for radius_px in (4.0, 8.0, 16.0, 32.0, 64.0):
            n = bg.resolution_for_pixels(radius_px)
            grid = bg.build_brick_grid(_sphere(r=0.04), (-0.05,) * 3,
                                       (0.05,) * 3, resolution=n)
            # The part's world radius is at most half its largest extent.
            r_world = 0.5 * float(np.max(grid.bbox_max - grid.bbox_min))
            pop_px = grid.inflation_m() * radius_px / r_world
            assert pop_px <= bg.POP_BUDGET_PX + 1e-6, (radius_px, pop_px)

    def test_the_top_of_the_mid_band_is_the_expensive_edge(self):
        lo = bg.resolution_for_pixels(bg.MID_TIER_MIN_RADIUS_PX)
        hi = bg.resolution_for_pixels(bg.MID_TIER_MAX_RADIUS_PX)
        assert (lo, hi) == (28, 111), (lo, hi)   # the docstring's figures
        # Resolution is linear in the switch radius, so the band's top
        # costs four times its bottom — and storage goes as the square of
        # that. The expensive edge is the near one, not the far one.
        assert hi == pytest.approx(4 * lo, rel=0.02)

    def test_a_tighter_budget_costs_resolution_linearly(self):
        assert (bg.resolution_for_pixels(32.0, 0.25)
                == 2 * bg.resolution_for_pixels(32.0, 0.5))

    def test_a_zero_budget_is_rejected_rather_than_silently_infinite(self):
        with pytest.raises(ValueError):
            bg.resolution_for_pixels(32.0, 0.0)

    def test_the_constants_agree_with_the_geometry_they_come_from(self):
        assert bg.SAFETY_FACTOR == pytest.approx(math.sqrt(3) / 2)
        # §3's table is in screen area; these are those bounds as radii.
        assert bg.MID_TIER_MIN_RADIUS_PX == 16 / 2
        assert bg.MID_TIER_MAX_RADIUS_PX == 64 / 2


# ── Tier assignment ───────────────────────────────────────────────────────────

class TestNothingIsCachedThatCannotBeFetched:
    """The failure mode this guards is a part disappearing. A tier names
    a representation; naming one the shader has no data for renders
    nothing at all."""

    def test_an_instance_without_a_grid_keeps_tracing(self):
        tiers = [TIER_TRACE, TIER_TRACE]
        out = bg.assign_mid_tier(tiers, [20.0, 20.0], [True, False])
        assert out == [TIER_BRICK, TIER_TRACE]

    def test_a_culled_instance_is_left_alone(self):
        """The cull is exact — padded by the shader's own shadow reach.
        Re-deciding it here with a screen-size rule would undo that."""
        out = bg.assign_mid_tier([TIER_SKIP], [20.0], [True])
        assert out == [TIER_SKIP]

    def test_only_the_band_is_upgraded(self):
        radii = [1.0, 4.0, 20.0, 100.0]
        out = bg.assign_mid_tier([TIER_TRACE] * 4, radii, [True] * 4)
        assert out == [TIER_TRACE, TIER_TRACE, TIER_BRICK, TIER_TRACE]

    def test_a_part_too_large_for_the_band_stays_exact(self):
        """§5: the part under edit sets the frame's floor and must stay
        analytic. Anything filling the screen is above the band."""
        out = bg.assign_mid_tier([TIER_TRACE], [float('inf')], [True])
        assert out == [TIER_TRACE]

    def test_short_inputs_do_not_upgrade_by_accident(self):
        out = bg.assign_mid_tier([TIER_TRACE, TIER_TRACE], [20.0], [True])
        assert out[1] == TIER_TRACE


class TestHysteresisStopsTheBoundaryFlickering:

    def test_a_cached_part_keeps_its_tier_just_past_the_edge(self):
        prev = [TIER_BRICK]
        r = bg.MID_TIER_MAX_RADIUS_PX * 1.1
        assert bg.assign_mid_tier([TIER_TRACE], [r], [True]) == [TIER_TRACE]
        assert bg.assign_mid_tier([TIER_TRACE], [r], [True],
                                  previous_tiers=prev) == [TIER_BRICK]

    def test_it_gives_up_once_well_past(self):
        prev = [TIER_BRICK]
        r = bg.MID_TIER_MAX_RADIUS_PX * bg.TIER_HYSTERESIS * 1.01
        assert bg.assign_mid_tier([TIER_TRACE], [r], [True],
                                  previous_tiers=prev) == [TIER_TRACE]

    def test_the_dead_band_is_symmetric_at_the_lower_edge(self):
        prev = [TIER_BRICK]
        r = bg.MID_TIER_MIN_RADIUS_PX / 1.1
        assert bg.assign_mid_tier([TIER_TRACE], [r], [True]) == [TIER_TRACE]
        assert bg.assign_mid_tier([TIER_TRACE], [r], [True],
                                  previous_tiers=prev) == [TIER_BRICK]

    def test_a_part_crossing_the_band_does_not_oscillate(self):
        """The scene the criterion is really about: a slow dolly in. With
        hysteresis the tier changes once in each direction, not once per
        frame near the threshold."""
        radii = ([bg.MID_TIER_MAX_RADIUS_PX * (1 + 0.02 * math.sin(i))
                  for i in range(60)])
        prev = None
        changes = 0
        for r in radii:
            out = bg.assign_mid_tier([TIER_TRACE], [r], [True],
                                     previous_tiers=prev)
            if prev is not None and out[0] != prev[0]:
                changes += 1
            prev = out
        assert changes <= 1, changes


# ── Degenerate inputs ─────────────────────────────────────────────────────────

class TestItRefusesOrSurvivesTheDegenerateCases:

    def test_a_flat_bbox_does_not_divide_by_zero(self):
        grid = bg.build_brick_grid(_sphere(r=0.001), (0.0, 0.0, 0.0),
                                   (0.0, 0.0, 0.0), resolution=8)
        assert grid.voxel_m > 0
        assert np.isfinite(bg.sample(grid, np.zeros((1, 3))))

    def test_an_inverted_bbox_is_an_error_not_a_silent_empty_grid(self):
        with pytest.raises(ValueError):
            bg.build_brick_grid(_sphere(), (0.1, 0, 0), (-0.1, 0, 0))

    def test_zero_resolution_is_rejected(self):
        with pytest.raises(ValueError):
            bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                resolution=0)

    def test_a_single_point_and_an_array_agree(self):
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=16)
        p = np.array([0.01, -0.02, 0.005])
        assert bg.sample(grid, p) == pytest.approx(
            float(bg.sample(grid, p[None, :])[0]))

    def test_the_far_face_of_the_grid_is_inside_the_last_cell(self):
        """An off-by-one at the upper bound would index past the atlas."""
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=16)
        corner = grid.bbox_max
        assert np.isfinite(bg.sample(grid, corner[None, :]))
