"""
tests/test_gpu_brick_viewport.py
================================
R1 stage 3c-3: the viewport's half of the brick tier, tested without one.

The split this file exists to hold
-----------------------------------
Almost none of what the viewport added for stage 3 needs a GL context.
Deciding which instance is of which part, how large each is on screen,
which grid row each carries, and what ends up in the material rows is all
arithmetic — and it is where the mistakes live. The three
`glTexImage3D` calls are the part that needs a card, and they are kept to
one method so this file can cover everything else.

That matters more here than usual, because `hardware.yml` runs the
display tier only on a *push to main*, not on a pull request. A
display-marked test is not a pre-merge gate. Anything asserted here is,
so as much as possible is asserted here.

The methods are called unbound, against a plain stand-in with the
attributes they read. Instantiating the widget needs a context; the
arithmetic does not, and pretending otherwise would put this whole file
behind a marker that never runs before a merge.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu import brick_grid as bg
from kenforma.gpu.brick_cache import BrickCache, PartRequest
from kenforma.gpu.culling import TIER_BRICK, TIER_SKIP, TIER_TRACE
from kenforma.gpu.material_texture import NO_GRID_ROW, unpack_material
from kenforma.gpu.sdf import sdf_sphere
from kenforma.ui.gl.viewport import KenformaGLViewport


class _Part:
    """Stands in for a Part. Only its identity is used as a cache key."""

    def __init__(self, name):
        self.name = name
        self.features = []


class _Camera:
    def __init__(self, pos=(0.0, 0.0, 1.0), target=(0.0, 0.0, 0.0), fov=45.0):
        self._pos = np.asarray(pos, float)
        self.target = np.asarray(target, float)
        self.fov = fov

    def position(self):
        return self._pos


class _Stub:
    """The attributes the stage 3 methods read, and nothing else."""

    def __init__(self, parts=(), bounds=None, cache=None, camera=None):
        self._assembly_materials = list(parts)
        self._assembly_bounds = bounds
        self._brick_cache = cache
        self._camera = camera or _Camera()


def _call(name, stub, *args):
    return getattr(KenformaGLViewport, name).__get__(stub)(*args)


def _sphere(r=0.04):
    return lambda p: sdf_sphere(np.asarray(p, np.float64), r)


def _cache_with(*keys, r_px=8.0):
    cache = BrickCache()
    cache.build([PartRequest(key=k, field=_sphere(), bbox_min=(-0.05,) * 3,
                             bbox_max=(0.05,) * 3, radius_px=r_px)
                 for k in keys])
    return cache


# ── which instance is of which part ──────────────────────────────────────────

class TestPartKeys:

    def test_two_instances_of_one_part_share_a_key(self):
        """The sharing the whole tier rests on. Keyed by name instead,
        two different Parts that happen to be called 'bracket' would
        collide and one would render as the other."""
        a, b = _Part('bracket'), _Part('bracket')
        stub = _Stub(parts=[a, a, b])
        keys = _call('_instance_part_keys', stub)
        assert keys[0] == keys[1]
        assert keys[0] != keys[2]

    def test_a_part_less_instance_keys_to_none(self):
        """Assemblies carry them, and their rows must still line up with
        every other instance's."""
        a = _Part('a')
        keys = _call('_instance_part_keys', _Stub(parts=[a, None, a]))
        assert keys[1] is None
        assert keys[0] == keys[2]

    def test_no_assembly_gives_no_keys(self):
        assert _call('_instance_part_keys', _Stub()) == []

    def test_a_none_key_never_matches_a_cached_part(self):
        cache = _cache_with('x')
        keys = _call('_instance_part_keys', _Stub(parts=[None]))
        assert cache.grid_rows(keys) == [NO_GRID_ROW]


# ── how large each instance is on screen ─────────────────────────────────────

class TestInstanceRadii:

    def test_a_nearer_instance_is_larger(self):
        bounds = [((-0.01, -0.01, -0.01), (0.01, 0.01, 0.01)),
                  ((-0.01, -0.01, -5.01), (0.01, 0.01, -4.99))]
        radii = _call('instance_radii_px', _Stub(bounds=bounds), 800, 600)
        assert radii[0] > radii[1] > 0.0

    def test_a_boundless_instance_is_zero_and_not_an_error(self):
        bounds = [None, ((-0.01,) * 3, (0.01,) * 3)]
        radii = _call('instance_radii_px', _Stub(bounds=bounds), 800, 600)
        assert radii[0] == 0.0 and radii[1] > 0.0

    def test_no_bounds_gives_no_radii(self):
        assert _call('instance_radii_px', _Stub(), 800, 600) == []

    def test_it_agrees_with_the_culling_module(self):
        """Same source as instance_tiers, so the two cannot disagree
        about where an instance is — one saying visible and the other
        saying sub-pixel would tier a part that was culled."""
        from kenforma.gpu.culling import projected_radius_px
        bounds = [((-0.02, -0.02, -0.02), (0.02, 0.02, 0.02))]
        stub = _Stub(bounds=bounds)
        got = _call('instance_radii_px', stub, 800, 600)[0]
        want = projected_radius_px(bounds[0][0], bounds[0][1],
                                   stub._camera.position(), 45.0, 600)
        assert got == pytest.approx(want)

    def test_the_pixel_scale_follows_the_height(self):
        """`projected_radius_px` scales with the framebuffer height, and
        the mid tier's band is in pixels — a viewport that passed width
        would band parts differently on a wide window."""
        bounds = [((-0.02,) * 3, (0.02,) * 3)]
        stub = _Stub(bounds=bounds)
        small = _call('instance_radii_px', stub, 800, 300)[0]
        large = _call('instance_radii_px', stub, 800, 600)[0]
        assert large == pytest.approx(2 * small)


# ── the rows that reach a grid ───────────────────────────────────────────────

class TestGridRows:

    def test_no_cache_means_no_rows(self):
        """The default, and the reason the tier is safe to ship dark: an
        empty list pads every instance with NO_GRID_ROW."""
        a = _Part('a')
        assert _call('_brick_grid_rows', _Stub(parts=[a]), [id(a)]) == []

    def test_a_cached_part_gets_its_row(self):
        a, b = _Part('a'), _Part('b')
        cache = _cache_with(id(a))
        stub = _Stub(parts=[a, b], cache=cache)
        keys = _call('_instance_part_keys', stub)
        assert _call('_brick_grid_rows', stub, keys) == [0.0, NO_GRID_ROW]

    def test_the_rows_reach_the_material_texture(self):
        a = _Part('a')
        cache = _cache_with(id(a))
        stub = _Stub(parts=[a, a], cache=cache)
        keys = _call('_instance_part_keys', stub)
        rows = _call('_material_rows', stub, [None, None], [1.0, 1.0],
                     [TIER_BRICK, TIER_TRACE],
                     _call('_brick_grid_rows', stub, keys))
        assert [unpack_material(rows, i)[5] for i in range(2)] == [0, 0]
        assert [unpack_material(rows, i)[4] for i in range(2)] \
            == [TIER_BRICK, TIER_TRACE]

    def test_without_a_cache_every_row_says_trace_me(self):
        rows = _call('_material_rows', _Stub(), [None, None], [1.0, 1.0],
                     [TIER_TRACE, TIER_TRACE], [])
        assert [unpack_material(rows, i)[5] for i in range(2)] \
            == [int(NO_GRID_ROW)] * 2


# ── the tier and the row move together ───────────────────────────────────────

class TestTheTierAndTheRowAgree:
    """An instance tiered BRICK with no row, or the reverse, is the one
    inconsistency that produces a wrong picture rather than a slow one."""

    def test_every_bricked_instance_has_a_row(self):
        a, b = _Part('a'), _Part('b')
        cache = _cache_with(id(a))
        stub = _Stub(parts=[a, b], cache=cache)
        keys = _call('_instance_part_keys', stub)
        tiers = cache.tiers([TIER_TRACE, TIER_TRACE], [20.0, 20.0], keys)
        rows = _call('_brick_grid_rows', stub, keys)
        for tier, row in zip(tiers, rows):
            assert (tier == TIER_BRICK) == (row >= 0.0)

    def test_an_overflowed_cache_tiers_nothing(self):
        a = _Part('a')
        cache = BrickCache(max_edge=18)
        cache.build([PartRequest(key=id(a), field=_sphere(),
                                 bbox_min=(-0.05,) * 3, bbox_max=(0.05,) * 3,
                                 radius_px=32.0)] * 1)
        big = BrickCache(max_edge=18)
        big.build([PartRequest(key=k, field=_sphere(), bbox_min=(-0.05,) * 3,
                               bbox_max=(0.05,) * 3, radius_px=32.0)
                   for k in range(4)])
        assert big.packed is None
        stub = _Stub(parts=[a], cache=big)
        keys = _call('_instance_part_keys', stub)
        assert big.tiers([TIER_TRACE], [20.0], keys) == [TIER_TRACE]
        assert _call('_brick_grid_rows', stub, keys) == [NO_GRID_ROW]

    def test_a_culled_instance_stays_culled_and_rowless(self):
        a = _Part('a')
        cache = _cache_with(id(a))
        stub = _Stub(parts=[a], cache=cache)
        keys = _call('_instance_part_keys', stub)
        assert cache.tiers([TIER_SKIP], [20.0], keys) == [TIER_SKIP]


# ── the upload guard ─────────────────────────────────────────────────────────

class TestTheUploadIsGuarded:
    """A grid is a property of a part, not of the camera, so re-sending
    megabytes every frame would be pure waste. The material texture *does*
    change with the camera and is re-sent; these do not."""

    def test_nothing_to_upload_without_a_cache(self):
        assert _call('_upload_brick_textures', _Stub()) is False

    def test_nothing_to_upload_when_the_cache_is_empty(self):
        cache = BrickCache()
        cache.build([])
        assert _call('_upload_brick_textures', _Stub(cache=cache)) is False

    def test_the_guard_is_the_identity_of_the_packed_arrays(self):
        """Which changes exactly when the cache rebuilds — so a camera
        move re-uploads nothing and a rebuild re-uploads everything."""
        a = _Part('a')
        cache = _cache_with(id(a))
        first = cache.packed
        cache.build([PartRequest(key=id(a), field=_sphere(),
                                 bbox_min=(-0.05,) * 3, bbox_max=(0.05,) * 3,
                                 radius_px=8.0),
                     PartRequest(key='second', field=_sphere(),
                                 bbox_min=(-0.05,) * 3, bbox_max=(0.05,) * 3,
                                 radius_px=8.0)])
        assert cache.packed is not first

    def test_setting_a_cache_forces_a_re_upload(self):
        """Otherwise a viewport that had uploaded one cache would keep
        showing it after being handed another."""
        stub = _Stub()
        stub._brick_uploaded = 12345
        KenformaGLViewport.brick_cache.fset(stub, _cache_with('a'))
        assert stub._brick_uploaded is None


class TestTheTextureUnitsAreDistinct:
    """Three samplers pointed at one unit is a black fetch on a good
    driver and undefined on a real one."""

    def test_no_two_units_collide(self):
        units = {KenformaGLViewport.MATERIAL_TEXTURE_UNIT,
                 KenformaGLViewport.BRICK_ATLAS_UNIT,
                 KenformaGLViewport.BRICK_INDEX_UNIT,
                 KenformaGLViewport.BRICK_PARAM_UNIT}
        assert len(units) == 4

    def test_they_fit_the_guaranteed_unit_count(self):
        """GL 3.3 guarantees 16 fragment texture units."""
        assert max(KenformaGLViewport.MATERIAL_TEXTURE_UNIT,
                   KenformaGLViewport.BRICK_ATLAS_UNIT,
                   KenformaGLViewport.BRICK_INDEX_UNIT,
                   KenformaGLViewport.BRICK_PARAM_UNIT) < 16


# ── the shader the viewport will compile ─────────────────────────────────────

class TestTheAssembledShader:

    def test_the_brick_fetch_reaches_the_fragment_shader(self):
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
        src = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE': 'float sdf_scene(vec3 p) { return 0.0; }',
            'SDF_INSTANCE_ID_STUB': '',
            'BRICK_FETCH': BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT': face_highlight_glsl(),
            'MATERIAL_FETCH': material_fetch_glsl(),
        })
        assert 'float brickFetch(int part, vec3 p) {' in src
        assert 'float matGridRow(int i)' in src

    def test_it_is_declared_before_the_code_that_calls_it(self):
        """GLSL has no forward declarations, and `_bvh_leaf` — which is
        emitted as part of the scene SDF — calls both `brickFetch` and
        `matGridRow`. Either one landing after the scene is a compile
        error on the one machine that compiles shaders, found after a
        merge rather than before one."""
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
        src = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE': 'float sdf_scene(vec3 p) { return 0.0; }',
            'SDF_INSTANCE_ID_STUB': '',
            'BRICK_FETCH': BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT': face_highlight_glsl(),
            'MATERIAL_FETCH': material_fetch_glsl(),
        })
        assert src.index('float matGridRow') < src.index('float brickFetch')
        assert src.index('float brickFetch') < src.index('float sdf_scene')

    def test_a_bvh_scene_calls_the_leaf_that_can_reach_a_grid(self):
        from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter
        parts = [(i, AABB(min=[i, 0, 0], max=[i + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        emitter = BVHGlslEmitter(BVHBuilder().build(parts),
                                 ['return 1.0;'] * 8)
        pre, scene = emitter.emit()
        assert 'brickFetch' in pre
        assert '_bvh_leaf' in scene
        assert '_bvh_leaf' in emitter.emit_instance_id()

    def test_the_grid_row_defaults_keep_the_old_renderer(self):
        """The whole safety argument in one assertion: with no cache,
        every row is negative, so `_bvh_leaf` always falls through to the
        analytic dispatch and the frame is the stage 2 frame."""
        from kenforma.gpu.material_texture import pack_materials
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 5)
        assert np.all(rows[:, 3, 0] < 0.0)


# ── what a laptop run reports (R1 stage 3c-4) ────────────────────────────────

class TestTheTierHistogram:
    """A frame time alone cannot say why it was what it was.

    A 10 000-instance run at 30 fps means one thing if 9 000 instances
    were cached and quite another if the cull threw 9 000 away and the
    mid tier never engaged — and those are indistinguishable from the
    number, which is how a stage exits on a measurement that was really
    testing something else.
    """

    def test_it_counts_each_tier(self):
        counts = KenformaGLViewport._count_tiers(
            [TIER_TRACE, TIER_TRACE, TIER_BRICK, TIER_SKIP])
        assert counts == {'traced': 2, 'bricked': 1, 'skipped': 1, 'other': 0}

    def test_an_unknown_tier_is_counted_and_not_swallowed(self):
        """Stage 4 adds an impostor tier. A histogram that silently
        dropped it would report a total smaller than the scene."""
        counts = KenformaGLViewport._count_tiers([TIER_TRACE, 99])
        assert counts['other'] == 1
        assert sum(counts.values()) == 2

    def test_an_empty_scene_counts_nothing(self):
        assert KenformaGLViewport._count_tiers([]) == {
            'traced': 0, 'bricked': 0, 'skipped': 0, 'other': 0}

    def test_the_property_starts_empty_and_copies(self):
        stub = _Stub()
        stub._last_tier_counts = {}
        assert KenformaGLViewport.last_tier_counts.fget(stub) == {}
        stub._last_tier_counts = {'traced': 3}
        got = KenformaGLViewport.last_tier_counts.fget(stub)
        got['traced'] = 0
        assert stub._last_tier_counts['traced'] == 3

    def test_the_benchmark_reads_the_recorded_counts_not_the_cull(self):
        """The bug this replaced: the benchmark recomputed instance_tiers,
        which is the cull's answer and knows nothing about the mid tier,
        so with a cache on every cached instance was reported as traced.
        A frame time beside a wrong account of the frame is worse than a
        frame time alone."""
        import importlib.util
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            'run_render_benchmark', root / 'scripts' / 'run_render_benchmark.py')
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)

        class _View:
            last_tier_counts = {'traced': 1, 'bricked': 4,
                                'skipped': 2, 'other': 0}

            def instance_tiers(self, *_a):      # would say otherwise
                return [TIER_TRACE] * 7

            def framebuffer_size(self):
                return (800, 600)

        assert bench._tier_counts(_View())['bricked'] == 4

    def test_it_falls_back_when_the_viewport_predates_the_recording(self):
        import importlib.util
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            'run_render_benchmark', root / 'scripts' / 'run_render_benchmark.py')
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)

        class _Old:
            def instance_tiers(self, *_a):
                return [TIER_TRACE, TIER_SKIP, TIER_TRACE]

            def framebuffer_size(self):
                return (800, 600)

        assert bench._tier_counts(_Old()) == {
            'traced': 2, 'bricked': 0, 'skipped': 1, 'other': 0}
