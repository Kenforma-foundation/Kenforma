"""
tests/test_gpu_pop_metric.py
============================
Stage 3's second exit criterion, made falsifiable.

The criterion is *a part switching tiers with no visible pop*. As
written that is an opinion held by whoever is watching the screen, which
cannot be reported, regressed against, or failed. A pop is a change in
the silhouette, so it can be counted: rasterise the part's coverage from
the exact field and from the cached one at the radius where the switch
happens, and measure how far the edge moved.

Two things have to be true of a measurement like this, and both are
tested here rather than assumed:

* **It must be able to fail.** A metric that reports "fine" for every
  grid is worth nothing. A deliberately coarse grid must score badly, and
  the score must track the grid's own stated inflation.
* **It must measure the right thing.** A count of disagreeing pixels
  cannot tell a uniform sub-pixel dilation from a blob of surface
  appearing somewhere else on the part, and only one of those is a pop.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu import brick_grid as bg
from kenforma.gpu import brick_shader as bs
from kenforma.gpu import brick_texture as bt
from kenforma.gpu import pop_metric as pm
from kenforma.gpu.sdf import sdf_box, sdf_sphere, sdf_subtract

SPHERE_R = 0.04
SPHERE_BOUND = 0.05


def _sphere(r=SPHERE_R):
    return lambda p: sdf_sphere(np.asarray(p, np.float64), r)


def _shell():
    return lambda p: sdf_subtract(sdf_sphere(np.asarray(p, np.float64), 0.05),
                                  sdf_sphere(np.asarray(p, np.float64), 0.035))


def _plate():
    h = np.array([0.05, 0.03, 0.005])
    return lambda p: sdf_box(np.asarray(p, np.float64), h)


def _cached(field, lo, hi, resolution):
    """The field as the *shader* would read it — grid, pack, GLSL."""
    grid = bg.build_brick_grid(field, lo, hi, resolution=resolution)
    packed = bt.pack_brick_textures([grid])
    return bs.field_from_glsl(packed, 0), grid


# ── the rasteriser ───────────────────────────────────────────────────────────

class TestTheSilhouette:

    def test_a_sphere_covers_about_pi_r_squared(self):
        mask = pm.silhouette(_sphere(), SPHERE_BOUND, 24.0, 96)
        # The bounding sphere is 0.05 and the part is 0.04, so the
        # covered radius is 24 * 0.8 = 19.2 px.
        assert mask.sum() == pytest.approx(math.pi * 19.2 ** 2, rel=0.12)

    def test_it_grows_with_the_switch_radius(self):
        small = pm.silhouette(_sphere(), SPHERE_BOUND, 8.0, 96).sum()
        large = pm.silhouette(_sphere(), SPHERE_BOUND, 24.0, 96).sum()
        assert large == pytest.approx(9 * small, rel=0.2)

    def test_it_is_centred(self):
        mask = pm.silhouette(_sphere(), SPHERE_BOUND, 24.0, 96)
        ys, xs = np.nonzero(mask)
        assert xs.mean() == pytest.approx(48, abs=2)
        assert ys.mean() == pytest.approx(48, abs=2)

    def test_empty_space_covers_nothing(self):
        far = lambda p: np.full(np.asarray(p).shape[:-1], 1.0)   # noqa: E731
        assert pm.silhouette(far, SPHERE_BOUND, 24.0, 48).sum() == 0

    @pytest.mark.parametrize('kw', [{'size_px': 1}, {'radius_px': 0.0}])
    def test_degenerate_arguments_are_refused(self, kw):
        args = {'radius_m': SPHERE_BOUND, 'radius_px': 24.0, 'size_px': 96}
        args.update(kw)
        with pytest.raises(ValueError):
            pm.silhouette(_sphere(), args['radius_m'], args['radius_px'],
                          args['size_px'])

    def test_the_rays_are_the_shaders_rays(self):
        """Not a second projection convention. `uFov` is not the vertical
        field of view — that has cost this seat one wrong test already —
        and the way not to repeat it is to have one function that builds
        a ray. This asserts the module uses it."""
        import inspect
        src = inspect.getsource(pm.silhouette)
        assert 'camera_ray(' in src


# ── it can fail ──────────────────────────────────────────────────────────────

class TestTheMetricIsNotVacuous:
    """A measurement that reports "fine" whatever it is given is not a
    measurement. These are the tests that make the passing ones mean
    something."""

    def test_a_coarse_grid_scores_badly(self):
        field = _sphere()
        cached, _ = _cached(field, (-SPHERE_BOUND,) * 3, (SPHERE_BOUND,) * 3,
                            resolution=6)
        report = pm.compare_silhouettes(field, cached, SPHERE_BOUND, 32.0,
                                        size_px=96)
        assert report.max_displacement_px > 5.0
        assert report.disagreement_fraction > 0.3

    def test_the_score_tracks_the_grids_own_inflation(self):
        """Stage 3a says the cached isosurface sits at most (√3/2)·h
        outside the true one. Projected to pixels that predicts the
        silhouette's displacement, and this checks the prediction against
        what a rasteriser actually sees — a bound on a displacement is
        not the same as a bound on how many pixels move."""
        field = _sphere()
        px_per_m = 32.0 / SPHERE_BOUND
        for resolution in (10, 28):
            cached, grid = _cached(field, (-SPHERE_BOUND,) * 3,
                                   (SPHERE_BOUND,) * 3, resolution)
            report = pm.compare_silhouettes(field, cached, SPHERE_BOUND, 32.0,
                                            size_px=96)
            predicted = grid.inflation_m() * px_per_m
            assert report.max_displacement_px == pytest.approx(predicted,
                                                               abs=1.5)

    def test_a_displaced_blob_is_not_mistaken_for_a_dilation(self):
        """The count cannot tell these apart and the criterion depends on
        the difference: a silhouette one pixel fatter is invisible, and
        the same number of pixels appearing beside the part is not."""
        field = _sphere()
        blob = lambda p: np.minimum(                       # noqa: E731
            field(p),
            sdf_sphere(np.asarray(p, np.float64)
                       - np.array([0.045, 0.0, 0.0]), 0.004))
        report = pm.compare_silhouettes(field, blob, SPHERE_BOUND, 32.0,
                                        size_px=96)
        assert report.max_displacement_px > 2.0


# ── the criterion, measured ──────────────────────────────────────────────────

class TestTheChosenResolutionMeetsTheCriterion:
    """`resolution_for_pixels` derives a resolution from the pop budget.
    This is the consequence, measured on the shader's own output rather
    than on the derivation."""

    @pytest.mark.parametrize('name,field,lo,hi,radius_m', [
        ('sphere', _sphere(), (-0.05,) * 3, (0.05,) * 3, 0.05),
        ('shell', _shell(), (-0.06,) * 3, (0.06,) * 3, 0.06),
        ('plate', _plate(), (-0.06, -0.04, -0.015), (0.06, 0.04, 0.015), 0.06),
    ])
    @pytest.mark.parametrize('radius_px', [bg.MID_TIER_MIN_RADIUS_PX,
                                           bg.MID_TIER_MAX_RADIUS_PX])
    def test_the_silhouette_moves_at_most_one_pixel(self, name, field, lo, hi,
                                                    radius_m, radius_px):
        cached, _ = _cached(field, lo, hi,
                            bg.resolution_for_pixels(radius_px))
        report = pm.compare_silhouettes(field, cached, radius_m, radius_px,
                                        size_px=96)
        assert report.max_displacement_px <= 1.0 + 1e-9, (
            f'{name} at {radius_px} px: silhouette moved '
            f'{report.max_displacement_px:.2f} px')

    @pytest.mark.parametrize('name,field,lo,hi,radius_m', [
        ('sphere', _sphere(), (-0.05,) * 3, (0.05,) * 3, 0.05),
        ('plate', _plate(), (-0.06, -0.04, -0.015), (0.06, 0.04, 0.015), 0.06),
    ])
    def test_the_part_only_grows(self, name, field, lo, hi, radius_m):
        """Stage 3a's error is one-sided by construction — the safety
        shift moves the isosurface outward and never inward. Measured
        here rather than trusted: an eroded pixel would mean the
        reconstruction had overstated the distance somewhere, which is
        the failure the whole design exists to prevent."""
        cached, _ = _cached(field, lo, hi, bg.resolution_for_pixels(32.0))
        report = pm.compare_silhouettes(field, cached, radius_m, 32.0,
                                        size_px=96)
        assert report.eroded == 0, f'{name} lost {report.eroded} pixels'
        assert report.grown == report.disagreeing


class TestRealParts:
    """Analytic shapes are compact and well behaved. Parts someone
    modelled are neither, and the difference is where the criterion
    stops being met."""

    @staticmethod
    def _part(name):
        import contextlib
        import importlib.util
        import io
        from pathlib import Path

        from kenforma.gpu.glsl_eval import compile_part_field
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            'run_render_benchmark', root / 'scripts' / 'run_render_benchmark.py')
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part(name)
        bbox = GlslSdfCompiler()._part_world_bbox(part, np.eye(4))
        lo = np.asarray(bbox.min, float)
        hi = np.asarray(bbox.max, float)
        return compile_part_field(part), lo, hi

    def test_a_compact_part_stays_within_about_a_pixel(self):
        """The bracket — a plate with four counterbores, seen face-on.
        1.41 px, not 1.00: one disagreeing pixel sits diagonally from the
        exact silhouette rather than orthogonally. Recorded as measured
        rather than rounded down to the number the derivation predicts."""
        field, lo, hi = self._part('bracket')
        radius_m = float(np.linalg.norm(hi - lo)) * 0.5
        cached, _ = _cached(field, lo, hi, bg.resolution_for_pixels(32.0))
        report = pm.compare_silhouettes(field, cached, radius_m, 32.0,
                                        size_px=96, centre=(lo + hi) * 0.5)
        assert report.eroded == 0
        assert report.max_displacement_px <= 1.5

    def test_a_thin_part_edge_on_misses_the_criterion_badly(self):
        """The finding, kept as a test so it cannot be quietly forgotten.

        The starfighter's wing covers two pixels from +Z at an 8-pixel
        switch radius — its bounding sphere is large and its silhouette
        is a line — and the cached version covers twenty-two. The
        inflation is sized by the part's largest extent, so a wing
        inflates by an amount negligible against its span and large
        against its thickness, and edge-on the thickness is the whole
        silhouette.

        This asserts the miss, not a fix. Sizing the voxel by the
        smallest extent would cost 15,000x the memory at a 25:1 aspect
        ratio, so the answer is a tier decision — do not cache a part
        whose silhouette can be far smaller than its bounding sphere —
        and the threshold for that wants a measurement nobody has taken.
        """
        field, lo, hi = self._part('starfighter_wing')
        radius_m = float(np.linalg.norm(hi - lo)) * 0.5
        cached, _ = _cached(field, lo, hi,
                            bg.resolution_for_pixels(bg.MID_TIER_MIN_RADIUS_PX))
        report = pm.compare_silhouettes(
            field, cached, radius_m, bg.MID_TIER_MIN_RADIUS_PX,
            size_px=96, centre=(lo + hi) * 0.5)
        assert report.covered_exact < 10, (
            'the wing is no longer nearly edge-on from +Z; this test is '
            'measuring something else and its numbers below are stale')
        assert report.max_displacement_px > 5.0
        assert report.eroded == 0        # still one-sided, just large

    def test_the_same_wing_is_fine_when_it_is_large_enough_to_see(self):
        """The miss is about the *ratio* of silhouette to bounding
        sphere, not about polygon profiles being harder to cache. At the
        band's top the same wing is within a pixel."""
        field, lo, hi = self._part('starfighter_wing')
        radius_m = float(np.linalg.norm(hi - lo)) * 0.5
        cached, _ = _cached(field, lo, hi, bg.resolution_for_pixels(32.0))
        report = pm.compare_silhouettes(field, cached, radius_m, 32.0,
                                        size_px=96, centre=(lo + hi) * 0.5)
        assert report.max_displacement_px <= 1.5
        assert report.eroded == 0


# ── the report's own arithmetic ──────────────────────────────────────────────

class TestTheReport:

    def test_the_edge_fraction_uses_a_perimeter_not_an_area(self):
        """A disc of radius r has ~πr² pixels and ~2πr of edge, so an
        error of one pixel all the way round is 1.0 on perimeter and only
        2/r on area — which flatters every large part."""
        report = pm.PopReport(size_px=96, radius_px=32.0,
                              covered_exact=int(math.pi * 20 ** 2),
                              covered_cached=0, disagreeing=int(2 * math.pi * 20),
                              grown=0, eroded=0)
        assert report.edge_fraction == pytest.approx(1.0, rel=0.05)
        assert report.disagreement_fraction == pytest.approx(0.1, rel=0.1)

    def test_agreement_scores_zero(self):
        mask = pm.silhouette(_sphere(), SPHERE_BOUND, 16.0, 64)
        assert pm._max_displacement(mask, mask.copy()) == 0.0

    def test_a_cached_silhouette_where_there_is_no_part_is_maximal(self):
        """Nothing to be near, so "distance to the nearest agreeing
        pixel" has no answer; the frame is reported rather than zero."""
        empty = np.zeros((32, 32), dtype=bool)
        something = np.zeros((32, 32), dtype=bool)
        something[16, 16] = True
        assert pm._max_displacement(empty, something) == 32.0
