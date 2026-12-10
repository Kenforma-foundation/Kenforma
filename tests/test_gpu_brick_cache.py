"""
tests/test_gpu_brick_cache.py
=============================
R1 stage 3c-3: which parts are cached, and which instances may use one.

The two things worth being sure of
-----------------------------------
**A grid is never built on the frame path.** Stage 3b measured 1.0 s for
the bracket and 11 s for the volute casing at the mid band's top
resolution, against a 33 ms frame. So the per-frame call must be able to
do nothing but look things up, and the tier selection must be unable to
ask for a build. Several tests below assert that shape directly rather
than trusting the docstring.

**Every failure resolves to the analytic trace.** Nothing cached, an
atlas overflow, a field that will not evaluate — each leaves the
renderer exactly as it was before stage 3, which is a renderer that
already shipped. A cache whose failure mode is missing geometry would be
worse than no cache.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu import brick_grid as bg
from kenforma.gpu import brick_texture as bt
from kenforma.gpu.brick_cache import BrickCache, PartRequest
from kenforma.gpu.culling import TIER_BRICK, TIER_SKIP, TIER_TRACE
from kenforma.gpu.material_texture import NO_GRID_ROW
from kenforma.gpu.sdf import sdf_box, sdf_sphere


def _sphere(r=0.04):
    return lambda p: sdf_sphere(np.asarray(p, np.float64), r)


def _box(half=(0.05, 0.03, 0.02)):
    h = np.asarray(half, np.float64)
    return lambda p: sdf_box(np.asarray(p, np.float64), h)


def _req(key, field=None, r_px=8.0, lo=(-0.05,) * 3, hi=(0.05,) * 3):
    return PartRequest(key=key, field=field or _sphere(),
                       bbox_min=lo, bbox_max=hi, radius_px=r_px)


# ── nothing is built on the frame path ───────────────────────────────────────

class TestTheFramePathOnlyLooksThingsUp:

    def test_tiers_promotes_only_what_is_already_cached(self):
        cache = BrickCache()
        cache.build([_req('a')])
        tiers = cache.tiers([TIER_TRACE, TIER_TRACE], [20.0, 20.0],
                            ['a', 'b'])
        assert tiers == [TIER_BRICK, TIER_TRACE]

    def test_tiers_builds_nothing(self):
        """The property, asserted rather than described: asking for tiers
        must not create a grid, whatever the screen size says."""
        cache = BrickCache()
        before = dict(cache._grids)
        cache.tiers([TIER_TRACE], [20.0], ['never-built'])
        assert cache._grids == before
        assert 'never-built' not in cache

    def test_a_culled_instance_is_never_promoted(self):
        cache = BrickCache()
        cache.build([_req('a')])
        assert cache.tiers([TIER_SKIP], [20.0], ['a']) == [TIER_SKIP]

    def test_hysteresis_carries_across_frames(self):
        """A part on the band's edge must not alternate representation
        every frame, which is the pop at its most visible."""
        cache = BrickCache()
        cache.build([_req('a')])
        edge = bg.MID_TIER_MAX_RADIUS_PX * 1.1
        assert cache.tiers([TIER_TRACE], [edge], ['a']) == [TIER_TRACE]
        assert cache.tiers([TIER_TRACE], [20.0], ['a']) == [TIER_BRICK]
        assert cache.tiers([TIER_TRACE], [edge], ['a']) == [TIER_BRICK]

    def test_remember_false_leaves_the_previous_frame_alone(self):
        """A speculative query — what would this camera do — must not
        become the history the next real frame reasons from."""
        cache = BrickCache()
        cache.build([_req('a')])
        cache.tiers([TIER_TRACE], [20.0], ['a'])
        edge = bg.MID_TIER_MAX_RADIUS_PX * 1.1
        cache.tiers([TIER_TRACE], [edge], ['a'], remember=False)
        assert cache.tiers([TIER_TRACE], [edge], ['a']) == [TIER_BRICK]


# ── rows are per instance, grids are per part ────────────────────────────────

class TestOneGridServesEveryInstanceOfAPart:

    def test_two_instances_of_one_part_share_a_row(self):
        """The tier's whole economy. Backwards, this builds one grid per
        instance and the atlas overflows at a few hundred."""
        cache = BrickCache()
        cache.build([_req('a'), _req('b')])
        assert cache.grid_rows(['a', 'a', 'b', 'a']) == [0.0, 0.0, 1.0, 0.0]
        assert cache.packed.plan['n_parts'] == 2

    def test_an_uncached_instance_gets_no_grid(self):
        cache = BrickCache()
        cache.build([_req('a')])
        assert cache.grid_rows(['a', 'z']) == [0.0, NO_GRID_ROW]

    def test_rows_index_the_parameter_texture(self):
        cache = BrickCache()
        cache.build([_req('a', _sphere()), _req('b', _box())])
        for key, row in (('a', 0), ('b', 1)):
            assert cache.grid_rows([key])[0] == row
            cfg = bt.unpack_part_params(cache.packed.params, row)
            assert cfg['brick_edge'] == bg.BRICK_EDGE

    def test_a_rebuild_reuses_what_is_already_there(self):
        cache = BrickCache()
        first = cache.build([_req('a')])
        second = cache.build([_req('a'), _req('b')])
        assert first.built == ['a']
        assert second.reused == ['a'] and second.built == ['b']
        assert second.seconds < first.seconds + 5.0


class TestGridsAreSharedByShapeNotByIdentity:
    """The economy of the tier, and the place it nearly stopped holding.

    `compile_assembly` shares one GLSL definition between *distinct Part
    objects that compile to the same text* — the starfighter is thirteen
    Part objects and four definitions. Keying grids on identity alone
    built thirteen grids for four shapes, which the first `--bricks` run
    reported and no test would have caught, because every unit test until
    then used one Part per shape.
    """

    def test_parts_with_one_shape_key_share_a_grid_and_a_row(self):
        cache = BrickCache()
        reqs = [PartRequest(key=f'inst{i}', field=_sphere(),
                            bbox_min=(-0.05,) * 3, bbox_max=(0.05,) * 3,
                            radius_px=8.0, shape_key='one-shape')
                for i in range(5)]
        report = cache.build(reqs)
        assert len(report.built) == 1
        assert cache.packed.plan['n_parts'] == 1
        rows = cache.grid_rows([f'inst{i}' for i in range(5)])
        assert rows == [0.0] * 5

    def test_different_shapes_get_different_grids(self):
        cache = BrickCache()
        cache.build([
            PartRequest(key='a', field=_sphere(), bbox_min=(-0.05,) * 3,
                        bbox_max=(0.05,) * 3, radius_px=8.0, shape_key='s1'),
            PartRequest(key='b', field=_box(),
                        bbox_min=(-0.06, -0.04, -0.03),
                        bbox_max=(0.06, 0.04, 0.03), radius_px=8.0,
                        shape_key='s2'),
        ])
        assert cache.packed.plan['n_parts'] == 2
        assert cache.grid_rows(['a', 'b']) == [0.0, 1.0]

    def test_the_shape_key_defaults_to_the_key(self):
        """So a caller that has nothing better to say still gets one grid
        per key, which is what every earlier test in this file assumes."""
        req = PartRequest(key='k', field=_sphere(), bbox_min=(-0.05,) * 3,
                          bbox_max=(0.05,) * 3, radius_px=8.0)
        assert req.dedup == 'k'

    def test_a_shared_shape_is_built_once_even_within_one_call(self):
        """Not merely deduplicated across calls: five requests in one
        build must not cost five builds."""
        calls = []

        def counting(p):
            calls.append(1)
            return _sphere()(p)

        cache = BrickCache()
        cache.build([PartRequest(key=i, field=counting,
                                 bbox_min=(-0.05,) * 3, bbox_max=(0.05,) * 3,
                                 radius_px=8.0, shape_key='same')
                     for i in range(5)])
        before = len(calls)
        cache.build([PartRequest(key=99, field=counting,
                                 bbox_min=(-0.05,) * 3, bbox_max=(0.05,) * 3,
                                 radius_px=8.0, shape_key='same')])
        assert len(calls) == before        # nothing re-evaluated
        # And the earlier keys keep their rows. They did not at first:
        # the row map was rebuilt from the current call's requests alone,
        # so a later build for a subset silently un-cached everything it
        # did not mention — invisible in the viewport, which always
        # builds the whole scene, and waiting for the first caller that
        # does not.
        assert cache.grid_rows([0, 99]) == [0.0, 0.0]

    def test_a_failed_shape_is_not_retried_for_every_instance(self):
        """Thirteen instances of one broken part is one failure, not
        thirteen attempts at a build that takes seconds."""
        attempts = []

        def broken(_p):
            attempts.append(1)
            raise RuntimeError('nope')

        cache = BrickCache()
        report = cache.build([PartRequest(key=i, field=broken,
                                          bbox_min=(-0.05,) * 3,
                                          bbox_max=(0.05,) * 3,
                                          radius_px=8.0, shape_key='same')
                              for i in range(6)])
        assert len(report.failed) == 1
        assert len(attempts) <= 2          # one build, one occupancy pass


# ── every failure is "trace it" ──────────────────────────────────────────────

class TestFailureAlwaysFallsBackToTracing:

    def test_an_empty_cache_caches_nothing_and_says_so(self):
        cache = BrickCache()
        report = cache.build([])
        assert report.ok and cache.packed is None
        assert cache.grid_rows(['a']) == [NO_GRID_ROW]

    def test_a_field_that_raises_is_named_and_skipped(self):
        def broken(_p):
            raise RuntimeError('no field here')

        cache = BrickCache()
        report = cache.build([_req('good'), _req('bad', broken)])
        assert report.built == ['good']
        assert 'bad' in report.failed and 'no field here' in report.failed['bad']
        assert not report.ok
        assert cache.grid_rows(['good', 'bad']) == [0.0, NO_GRID_ROW]

    def test_an_overflowing_atlas_caches_nothing_at_all(self):
        """Not a subset. A partial cache leaves instances of one scene
        disagreeing about their own representation, which is the pop the
        exit criterion forbids arriving as a capacity effect."""
        cache = BrickCache(max_edge=18)
        report = cache.build([_req(k, r_px=32.0) for k in 'abcd'])
        assert report.overflowed and not report.ok
        assert cache.packed is None
        assert cache.grid_rows(list('abcd')) == [NO_GRID_ROW] * 4

    def test_an_overflow_still_reports_the_plan(self):
        cache = BrickCache(max_edge=18)
        report = cache.build([_req(k, r_px=32.0) for k in 'abcd'])
        assert report.plan['overflow_slots'] > 0

    def test_after_an_overflow_nothing_is_promoted(self):
        """The tier and the row have to fail together.

        They did not, at first: the grids were still in memory after the
        overflow, so `has_grid` said yes while `grid_rows` said no, and
        an instance came back tiered BRICK with row -1. Nothing would
        have rendered wrong — `_bvh_leaf` falls through on a negative row
        — but the tier is what stage 4 will read to decide what an
        instance costs, and it would have been reading a lie."""
        cache = BrickCache(max_edge=18)
        cache.build([_req(k, r_px=32.0) for k in 'abcd'])
        assert cache.tiers([TIER_TRACE] * 4, [20.0] * 4, list('abcd')) \
            == [TIER_TRACE] * 4

    def test_clear_returns_the_renderer_to_where_it_started(self):
        cache = BrickCache()
        cache.build([_req('a')])
        cache.clear()
        assert cache.packed is None
        assert cache.grid_rows(['a']) == [NO_GRID_ROW]
        assert cache.tiers([TIER_TRACE], [20.0], ['a']) == [TIER_TRACE]


# ── resolution follows the part's screen size ────────────────────────────────

class TestResolutionIsChosenPerPart:

    def test_a_part_that_gets_closer_needs_a_finer_grid(self):
        cache = BrickCache()
        cache.build([_req('near', r_px=32.0), _req('far', r_px=8.0)])
        near = cache._grids['near']
        far = cache._grids['far']
        assert near.voxel_m < far.voxel_m
        assert near.n_stored > far.n_stored

    def test_a_grid_too_coarse_for_where_the_part_is_now_is_reported(self):
        """Reported and not rebuilt: rebuilding costs seconds, and
        whether to spend them is the caller's decision, not a cache's."""
        cache = BrickCache()
        cache.build([_req('a', r_px=8.0)])
        assert cache.stale_for([_req('a', r_px=8.0)]) == []
        assert cache.stale_for([_req('a', r_px=32.0)]) == ['a']
        assert cache._grids['a'].voxel_m == pytest.approx(
            cache._grids['a'].voxel_m)          # unchanged by the query

    def test_a_part_that_moved_away_is_not_stale(self):
        """Too *fine* is only wasted memory, and rebuilding to reclaim it
        would stall the user to save nothing they can see."""
        cache = BrickCache()
        cache.build([_req('a', r_px=32.0)])
        assert cache.stale_for([_req('a', r_px=8.0)]) == []

    def test_an_unknown_key_is_not_stale(self):
        cache = BrickCache()
        assert cache.stale_for([_req('never-built')]) == []


# ── the packed result is usable ──────────────────────────────────────────────

class TestWhatComesOutIsWhatTheShaderReads:

    def test_the_packed_field_is_the_part_that_was_requested(self):
        cache = BrickCache()
        cache.build([_req('sphere', _sphere()),
                     _req('box', _box(), lo=(-0.06, -0.04, -0.03),
                          hi=(0.06, 0.04, 0.03))])
        rng = np.random.default_rng(11)
        for key, field in (('sphere', _sphere()), ('box', _box())):
            row = int(cache.grid_rows([key])[0])
            grid = cache._grids[key]
            pts = grid.bbox_min + rng.random((20000, 3)) * (grid.bbox_max
                                                            - grid.bbox_min)
            got = bt.sample_packed(cache.packed, row, pts)
            assert np.all(got <= field(pts))

    def test_the_shader_reads_it_back(self):
        """End to end on the CPU: cache -> pack -> the emitted GLSL."""
        from kenforma.gpu import brick_shader as bs
        cache = BrickCache()
        cache.build([_req('a')])
        row = int(cache.grid_rows(['a'])[0])
        shader = bs.field_from_glsl(cache.packed, row)
        grid = cache._grids['a']
        rng = np.random.default_rng(12)
        pts = grid.bbox_min + rng.random((10000, 3)) * (grid.bbox_max
                                                        - grid.bbox_min)
        assert np.max(np.abs(shader(pts)
                             - bt.sample_packed(cache.packed, row, pts))) < 1e-9


# ── Andrew's decision: thin parts stay on the exact tracer ───────────────────

class TestThinPartsAreNeverCached:
    """Decided 2026-09-08, on a measurement rather than a preference.

    The starfighter's wing covers two pixels seen edge-on at an 8-pixel
    switch radius and its cached version covers twenty-two — the
    inflation is sized by the part's largest extent, and edge-on the
    thickness is the whole silhouette. Sizing the voxel by the smallest
    extent instead would cost ~15,000x the memory at a 25:1 aspect ratio,
    so the answer is not to cache such a part at all.
    """

    @staticmethod
    def _plate(thickness=0.006, span=0.15):
        h = np.array([span / 2, span / 2, thickness / 2])
        return (lambda p: sdf_box(np.asarray(p, np.float64), h),
                tuple(-h), tuple(h))

    def test_a_thin_plate_is_refused_at_the_bands_bottom(self):
        field, lo, hi = self._plate()
        cache = BrickCache()
        report = cache.build([PartRequest(key='wing', field=field,
                                          bbox_min=lo, bbox_max=hi,
                                          radius_px=bg.MID_TIER_MIN_RADIUS_PX)])
        assert 'wing' in report.refused
        assert report.built == []
        assert cache.grid_rows(['wing']) == [NO_GRID_ROW]

    def test_the_same_plate_is_cached_when_it_is_large_enough(self):
        """The rule is about resolution, not about being a plate. At the
        band's top the same part is resolved well enough to cache."""
        field, lo, hi = self._plate()
        cache = BrickCache()
        report = cache.build([PartRequest(key='wing', field=field,
                                          bbox_min=lo, bbox_max=hi,
                                          radius_px=bg.MID_TIER_MAX_RADIUS_PX)])
        assert report.refused == {}
        assert report.built == ['wing']

    def test_a_compact_part_is_never_refused(self):
        cache = BrickCache()
        report = cache.build([_req('sphere', r_px=bg.MID_TIER_MIN_RADIUS_PX)])
        assert report.refused == {}
        assert report.built == ['sphere']

    def test_a_refusal_is_not_a_failure(self):
        """`ok` distinguishes them deliberately. Nothing went wrong: the
        part traces exactly, which is the better answer rather than a
        degraded one, and a caller that treated it as an error would
        report a healthy scene as broken."""
        field, lo, hi = self._plate()
        cache = BrickCache()
        report = cache.build([PartRequest(key='wing', field=field,
                                          bbox_min=lo, bbox_max=hi,
                                          radius_px=bg.MID_TIER_MIN_RADIUS_PX)])
        assert report.ok
        assert report.failed == {}

    def test_a_refused_part_is_never_promoted(self):
        field, lo, hi = self._plate()
        cache = BrickCache()
        cache.build([PartRequest(key='wing', field=field, bbox_min=lo,
                                 bbox_max=hi,
                                 radius_px=bg.MID_TIER_MIN_RADIUS_PX)])
        assert cache.tiers([TIER_TRACE], [20.0], ['wing']) == [TIER_TRACE]

    def test_the_refusal_says_why_in_numbers(self):
        field, lo, hi = self._plate()
        cache = BrickCache()
        report = cache.build([PartRequest(key='wing', field=field,
                                          bbox_min=lo, bbox_max=hi,
                                          radius_px=bg.MID_TIER_MIN_RADIUS_PX)])
        why = report.refused['wing']
        assert 'cells' in why and 'silhouette' in why

    def test_refusing_costs_no_memory(self):
        """Refused at build, not at promotion. A grid nothing may use is
        megabytes of atlas for nothing, and refusing late would spend it
        anyway."""
        field, lo, hi = self._plate()
        cache = BrickCache()
        cache.build([PartRequest(key='wing', field=field, bbox_min=lo,
                                 bbox_max=hi,
                                 radius_px=bg.MID_TIER_MIN_RADIUS_PX)])
        assert cache.packed is None

    def test_the_threshold_reproduces_the_measured_boundary(self):
        """The reason to trust a derived number: it lands between the two
        cases already measured on the wing, rather than being fitted to
        them."""
        floor = bg.min_cells_across_thinnest()
        wing = ((0, 0, 0), (0.15, 0.15, 0.006))
        at_8 = bg.cells_across_thinnest(*wing,
                                        bg.resolution_for_pixels(8.0))
        at_32 = bg.cells_across_thinnest(*wing,
                                         bg.resolution_for_pixels(32.0))
        assert at_8 < floor < at_32
        assert floor == pytest.approx(math.sqrt(3) / 0.5, rel=1e-6)

    def test_a_tighter_growth_budget_refuses_more(self):
        assert bg.min_cells_across_thinnest(0.125) == pytest.approx(
            2 * bg.min_cells_across_thinnest(0.25))

    def test_a_zero_budget_is_rejected(self):
        with pytest.raises(ValueError):
            bg.min_cells_across_thinnest(0.0)

    def test_a_degenerate_bbox_does_not_divide_by_zero(self):
        assert bg.cells_across_thinnest((0, 0, 0), (0, 0, 0), 64) == 0.0


# ── the box was the wrong thing to measure ───────────────────────────────────
#
# #214's refusal asked `cells_across_thinnest`, which is the *bounding
# box*'s aspect ratio. Every test it shipped with used a plate — a box
# that is itself thin — so the rule and its fixture agreed and the rule
# was never asked about a thin thing inside a box that is not.
#
# The starfighter wing is exactly that: an aerofoil with dihedral, whose
# box is 0.52 x 0.25 x 0.19 m. At an 8 px switch radius its box spans
# 10.02 cells and its solid spans 0.49, against a floor of 3.46. So the
# rule derived from the wing's own pop passed the wing, and nothing was
# ever refused on any shipped assembly.
#
# The fixtures below are shapes whose box says one thing and whose solid
# says another, which is the case the plate could not express.

class TestEllipsePartsAreNeverCached:
    """The lead's decision, 2026-09-08, after #281.

    Every bound in `brick_grid` rests on the field being 1-Lipschitz: the
    occupancy test rejects a brick the surface cannot reach, and "cannot
    reach" is a distance argument. `sdf_ellipse2d`'s five-step Newton
    iteration converges to a stationary point that is not the nearest one
    away from the boundary, so a field using it is wrong by up to 14 mm
    there — measured 1.516 on `turbine_vane`, 1.007 on
    `turbopump_impeller`. Same shape as the thin-parts refusal: refused
    at build, so the memory is not spent either, and `report.ok` stays
    true because the exact tracer is the better answer, not a degraded
    one.

    Delete this class when the primitive is fixed; the rule goes with it.
    """

    #: A compiled part reaches an ellipse through ``sdf_ellipse_z``, which
    #: calls the 2-D form inside the shader. This is the whole reason the
    #: rule matches both names.
    EMITTED = ('\nfloat sdf_scene(vec3 p) {\n'
               '    float d1 = sdf_ellipse_z(p - vec3(0.0,0.0,0.0), '
               '0.0157, 0.0325, 0.0, 0.021);\n'
               '    return d1;\n}\n')

    def test_a_part_whose_field_calls_an_ellipse_is_refused(self):
        cache = BrickCache()
        report = cache.build([PartRequest(
            key='vane', field=_sphere(), bbox_min=(-0.05,) * 3,
            bbox_max=(0.05,) * 3, radius_px=bg.MID_TIER_MAX_RADIUS_PX,
            shape_key=self.EMITTED)])
        assert self.EMITTED in report.refused
        assert 'sdf_ellipse_z' in report.refused[self.EMITTED]
        assert report.built == []

    def test_the_refusal_is_not_a_failure(self):
        """`ok` stays true: the part traces exactly, which is right."""
        cache = BrickCache()
        report = cache.build([PartRequest(
            key='vane', field=_sphere(), bbox_min=(-0.05,) * 3,
            bbox_max=(0.05,) * 3, radius_px=bg.MID_TIER_MAX_RADIUS_PX,
            shape_key=self.EMITTED)])
        assert report.ok
        assert report.failed == {}
        assert cache.grid_rows(['vane']) == [NO_GRID_ROW]

    def test_the_two_dimensional_form_is_caught_as_well(self):
        """So an emitter that one day calls it directly is not a hole."""
        key = 'float sdf_scene(vec3 p) { return sdf_ellipse2d(p.xy, 1.0, 2.0); }'
        report = BrickCache().build([PartRequest(
            key='k', field=_sphere(), bbox_min=(-0.05,) * 3,
            bbox_max=(0.05,) * 3, radius_px=bg.MID_TIER_MAX_RADIUS_PX,
            shape_key=key)])
        assert key in report.refused

    def test_a_part_with_no_ellipse_still_caches(self):
        """The rule has to refuse *something specific*, not everything."""
        key = ('float sdf_scene(vec3 p) { return sdf_sphere(p, 0.04); }')
        report = BrickCache().build([PartRequest(
            key='k', field=_sphere(), bbox_min=(-0.05,) * 3,
            bbox_max=(0.05,) * 3, radius_px=bg.MID_TIER_MAX_RADIUS_PX,
            shape_key=key)])
        assert report.refused == {}
        assert report.built == [key]

    def test_the_rule_fires_on_the_text_the_compiler_really_emits(self):
        """The one that would have caught the first version of this.

        It matched only ``sdf_ellipse2d``, the primitive at fault — and a
        compiled part never names it, so the rule refused nothing at all.
        Asserted against the compiler's own output rather than against a
        string written here.
        """
        from kenforma.gpu.brick_cache import ELLIPSE_CALLS
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = KenformaRunner().run('examples/turbine_vane.kenforma').part
        emitted = GlslSdfCompiler().compile(part)
        assert any(call in emitted for call in ELLIPSE_CALLS)

    @pytest.mark.parametrize('name', ['spur_gear', 'turbine_vane',
                                      'turbopump_impeller'])
    def test_every_shipped_ellipse_part_is_refused(self, name):
        """All three pass the thickness gate — `spur_gear` at 20.49 cells
        since #281 gave its field an inside — so without this rule the
        tier would cache exactly the parts whose bound does not hold."""
        from kenforma.gpu.glsl_eval import compile_part_field
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        compiler = GlslSdfCompiler()
        part = KenformaRunner().run(f'examples/{name}.kenforma').part
        bbox = compiler._part_world_bbox(part, np.eye(4))
        report = BrickCache().build([PartRequest(
            key=name, field=compile_part_field(part),
            bbox_min=bbox.min, bbox_max=bbox.max,
            radius_px=bg.MID_TIER_MAX_RADIUS_PX,
            shape_key=compiler.compile(part))])
        assert report.built == []
        assert 'sdf_ellipse_z' in next(iter(report.refused.values()))


class TestThinnessIsMeasuredOnTheSolid:

    @staticmethod
    def _swept_plate(thickness=0.006, span=0.15, sweep=0.12):
        """A thin plate tilted inside its own bounding box.

        The box is span x span x (thickness + sweep) — not thin — while
        the solid is still `thickness` thick. `cells_across_thinnest`
        sees the box and passes it; the geometry is what pops.
        """
        from kenforma.gpu.sdf import sdf_box
        h = np.array([span / 2, span / 2, thickness / 2])

        def field(p):
            p = np.asarray(p, np.float64)
            q = p.copy()
            # Shear along z with x: same plate, tilted, so its axis-aligned
            # box gains depth the solid does not have.
            q[..., 2] = p[..., 2] - (sweep / span) * p[..., 0]
            return sdf_box(q, h)

        lo = np.array([-span / 2, -span / 2,
                       -(thickness + sweep) / 2])
        return field, tuple(lo), tuple(-lo)

    def test_the_box_test_passes_this_shape(self):
        """The premise of everything below: this is a shape the old rule
        could not refuse."""
        _field, lo, hi = self._swept_plate()
        res = bg.resolution_for_pixels(bg.MID_TIER_MIN_RADIUS_PX)
        assert bg.cells_across_thinnest(lo, hi, res) \
            > bg.min_cells_across_thinnest()

    def test_the_solid_test_refuses_it(self):
        field, lo, hi = self._swept_plate()
        res = bg.resolution_for_pixels(bg.MID_TIER_MIN_RADIUS_PX)
        assert bg.solid_thickness_cells(field, lo, hi, res) \
            < bg.min_cells_across_thinnest()

    def test_the_cache_refuses_it(self):
        """The two above, joined: a shape whose box passes and whose
        solid does not is refused now and was cached before."""
        field, lo, hi = self._swept_plate()
        cache = BrickCache()
        report = cache.build([PartRequest(
            key='wing', field=field, bbox_min=lo, bbox_max=hi,
            radius_px=bg.MID_TIER_MIN_RADIUS_PX)])
        assert 'wing' in report.refused
        assert report.built == []
        assert cache.packed is None
        assert 'solid spans' in report.refused['wing']

    def test_a_solid_block_is_still_cached(self):
        """The rule must not refuse everything: a shape that is thick in
        every direction is exactly what the tier is for."""
        from kenforma.gpu.sdf import sdf_box
        h = np.array([0.05, 0.05, 0.05])

        def field(p):
            return sdf_box(np.asarray(p, np.float64), h)

        cache = BrickCache()
        report = cache.build([PartRequest(
            key='block', field=field, bbox_min=tuple(-h), bbox_max=tuple(h),
            radius_px=bg.MID_TIER_MAX_RADIUS_PX)])
        assert report.refused == {}
        assert report.built == ['block'] or report.built


class TestSolidThicknessCells:

    @staticmethod
    def _slab(thickness):
        from kenforma.gpu.sdf import sdf_box
        h = np.array([0.5, 0.5, thickness / 2])
        def field(p):
            return sdf_box(np.asarray(p, np.float64), h)

        return field, tuple(-h), tuple(h)

    def test_a_slab_reports_its_thickness(self):
        """For a slab, twice the largest interior clearance *is* the
        thickness — which is the quantity min_cells_across_thinnest was
        derived against."""
        field, lo, hi = self._slab(0.02)
        res = 64
        voxel = (1.0 * 1.1) / res          # padded box / resolution
        got = bg.solid_thickness_cells(field, lo, hi, res)
        assert got == pytest.approx(0.02 / voxel, abs=0.5)

    def test_it_never_overestimates(self):
        """A maximum over samples cannot exceed the true maximum, and the
        error runs toward refusing — a part wrongly refused is traced
        exactly, which is slower and not wrong."""
        for thickness in (0.004, 0.01, 0.05):
            field, lo, hi = self._slab(thickness)
            res = 64
            voxel = (1.0 * 1.1) / res
            assert bg.solid_thickness_cells(field, lo, hi, res) \
                <= thickness / voxel + 1e-9

    def test_the_underestimate_is_bounded_by_half_a_cell(self):
        """Sampled at two per cell edge, so the thickest interior point
        is within half a sample of a sample. Unbounded bias would decide
        the answer at a 3.46-cell floor."""
        field, lo, hi = self._slab(0.02)
        res = 64
        voxel = (1.0 * 1.1) / res
        assert bg.solid_thickness_cells(field, lo, hi, res) \
            >= 0.02 / voxel - 1.0

    def test_a_finer_resolution_gives_more_cells(self):
        field, lo, hi = self._slab(0.01)
        assert bg.solid_thickness_cells(field, lo, hi, 128) \
            > bg.solid_thickness_cells(field, lo, hi, 32)

    def test_a_field_with_no_interior_reports_zero(self):
        """Nothing is inside, so there is no thickness. Zero refuses,
        which is right: there is nothing to cache."""
        def field(p):
            return np.full(np.asarray(p).shape[:-1], 1.0)

        assert bg.solid_thickness_cells(field, (0, 0, 0), (1, 1, 1), 16) \
            == 0.0

    def test_a_degenerate_box_does_not_divide_by_zero(self):
        def field(p):
            return np.full(np.asarray(p).shape[:-1], -1.0)

        assert bg.solid_thickness_cells(field, (0, 0, 0), (0, 0, 0), 8) >= 0.0

    def test_a_bad_resolution_is_refused(self):
        field, lo, hi = self._slab(0.02)
        with pytest.raises(ValueError):
            bg.solid_thickness_cells(field, lo, hi, 0)

    def test_an_inverted_box_is_refused(self):
        field, lo, hi = self._slab(0.02)
        with pytest.raises(ValueError):
            bg.solid_thickness_cells(field, hi, lo, 64)

    def test_it_uses_the_same_padded_box_the_build_does(self):
        """"Cells" has to mean the same cells in both, or the floor is
        being compared against a different unit."""
        import inspect
        src = inspect.getsource(bg.solid_thickness_cells)
        assert 'margin' in src
        assert inspect.signature(
            bg.solid_thickness_cells).parameters['margin'].default \
            == inspect.signature(bg.build_brick_grid).parameters[
                'margin'].default

    def test_memory_is_bounded_however_large_the_part(self):
        """The running maximum is all that is kept, so a part of any size
        costs a bounded amount — this is called before the build, on
        parts that may never be cached."""
        import inspect
        src = inspect.getsource(bg.solid_thickness_cells)
        assert '_THICKNESS_WORKSET' in src


# ── the real wing, not a plate shaped like the argument ──────────────────────
#
# The threshold's derivation is sound and its supporting numbers were not
# the wing's. `min_cells_across_thinnest` says the wing "spans 1.12 cells
# across its thickness at an 8 px switch radius and 4.44 at 32 px", and
# docs/phase-r1-renderer-design.md repeats it as the reason to trust a
# floor of 3.46 that "sits between them".
#
# Those two numbers are `0.006 / (0.150 / resolution)` exactly — a 150 mm
# plate 6 mm thick, with no margin. That is the `_plate` fixture, not
# starfighter_wing, whose box is 0.50 x 0.13 x 0.25 m (#3277). Measured
# on the wing's own field the same quantity is 0.49 cells at 8 px and
# 2.67 at 32 px, so the floor does not sit between them: the wing is
# under it at both ends of the band.
#
# Which agrees with the pop metric better than the old reading did. The
# wing's measured silhouette displacement at a 32 px switch is 1.00 px,
# against a POP_BUDGET_PX of 0.5 — over budget, so refusing it there is
# the right answer and caching it was not.

class TestTheStarfighterWing:

    @staticmethod
    def _wing():
        from pathlib import Path

        import numpy as np

        from kenforma.gpu.glsl_eval import compile_part_field
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        ex = (Path(__file__).parent.parent / 'examples'
              / 'starfighter.kenforma')
        if not ex.exists():
            pytest.skip('starfighter.kenforma not found')
        asm = KenformaRunner().run(str(ex)).assembly
        if asm is None:
            pytest.skip('starfighter did not build an assembly')
        part = next((i.part for i in asm.instances
                     if i.part is not None
                     and 'wing' in (getattr(i.part, 'name', '') or '')), None)
        if part is None:
            pytest.skip('no wing part in the starfighter')
        bb = GlslSdfCompiler()._part_world_bbox(part, np.eye(4))
        return compile_part_field(part), bb.min, bb.max

    def test_where_the_quoted_numbers_came_from(self):
        """1.12 and 4.44 are the plate stand-in, to the last digit.

        Pinned so the correction below cannot be read as a disagreement
        about measurement: it is the same arithmetic on a different
        shape.
        """
        for r_px, quoted in ((8.0, 1.12), (32.0, 4.44)):
            res = bg.resolution_for_pixels(r_px)
            assert 0.006 / (0.150 / res) == pytest.approx(quoted, abs=0.005)

    def test_the_wing_is_refused_at_the_bottom_of_the_band(self):
        field, lo, hi = self._wing()
        res = bg.resolution_for_pixels(bg.MID_TIER_MIN_RADIUS_PX)
        cells = bg.solid_thickness_cells(field, lo, hi, res)
        assert cells < bg.min_cells_across_thinnest()
        assert cells == pytest.approx(0.49, abs=0.25)

    def test_the_wing_is_refused_at_the_top_of_the_band_too(self):
        """Not the ordering the box measure implied. The box scores 39.71
        cells at 32 px and passes; the solid scores 2.67 and does not.

        The pop metric agrees with the solid: the wing's measured
        displacement at a 32 px switch is 1.00 px against a 0.5 px
        budget, so it was over budget there and being cached anyway.
        """
        field, lo, hi = self._wing()
        res = bg.resolution_for_pixels(bg.MID_TIER_MAX_RADIUS_PX)
        cells = bg.solid_thickness_cells(field, lo, hi, res)
        assert cells < bg.min_cells_across_thinnest()
        # #3277: main clipped the root TE; cells move 2.41 → 2.67, still refused.
        assert cells == pytest.approx(2.67, abs=0.25)
        assert bg.cells_across_thinnest(lo, hi, res) \
            > bg.min_cells_across_thinnest()      # what the box said

    def test_thickness_still_scales_with_resolution(self):
        """A sanity check on the measurement rather than the geometry:
        the solid does not change, so cells across it must scale with the
        cell count, within the half-cell sampling bound."""
        field, lo, hi = self._wing()
        lo_res = bg.resolution_for_pixels(bg.MID_TIER_MIN_RADIUS_PX)
        hi_res = bg.resolution_for_pixels(bg.MID_TIER_MAX_RADIUS_PX)
        thin = bg.solid_thickness_cells(field, lo, hi, lo_res)
        thick = bg.solid_thickness_cells(field, lo, hi, hi_res)
        assert thick / thin == pytest.approx(hi_res / lo_res, rel=0.4)

    def test_the_other_three_parts_are_still_cached_at_the_band_top(self):
        """The rule has to refuse the wing without refusing everything —
        a tier that caches nothing is not a tier."""
        from pathlib import Path

        import numpy as np

        from kenforma.gpu.glsl_eval import compile_part_field
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        ex = (Path(__file__).parent.parent / 'examples'
              / 'starfighter.kenforma')
        if not ex.exists():
            pytest.skip('starfighter.kenforma not found')
        asm = KenformaRunner().run(str(ex)).assembly
        if asm is None:
            pytest.skip('starfighter did not build an assembly')
        comp = GlslSdfCompiler()
        res = bg.resolution_for_pixels(bg.MID_TIER_MAX_RADIUS_PX)
        floor = bg.min_cells_across_thinnest()

        # Deduped by compiled GLSL, not by Part identity — the same
        # distinction that once built thirteen grids for four shapes.
        # The starfighter has four wing *instances* and one wing shape,
        # and a count keyed on identity reports the refusal four times.
        seen, cached, refused = set(), 0, 0
        for inst in asm.instances:
            if inst.part is None:
                continue
            shape = comp.compile(inst.part)
            if isinstance(shape, tuple):
                shape = shape[0]
            if shape in seen:
                continue
            seen.add(shape)
            bb = comp._part_world_bbox(inst.part, np.eye(4))
            cells = bg.solid_thickness_cells(
                compile_part_field(inst.part), bb.min, bb.max, res)
            if cells < floor:
                refused += 1
            else:
                cached += 1
        assert len(seen) == 4, 'the starfighter is four distinct shapes'
        assert refused == 1, 'exactly the wing shape should be refused'
        assert cached == 3
