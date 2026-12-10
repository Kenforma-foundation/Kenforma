"""
tests/test_gpu_material_texture.py
==================================
Tests for ``kenforma.gpu.material_texture`` — the packing half of the
per-instance material texture.

Why this is worth testing without a GPU
---------------------------------------
The four uniform arrays it replaces had a 255-instance ceiling: about 4N
fragment uniform vectors against GL 3.3's guaranteed 1 024. R1 stage 2's
exit criterion is a 1 000-instance assembly, so the arrays had to go.

What replaced them is a layout, and a layout has two halves that must
agree — the packer here and the ``texelFetch`` in the shader. When they
disagree every material is *plausible* and wrong: a roughness read as a
metalness still renders. That is the failure this file exists to catch,
and it is exactly the shape of the 8-instance ceiling and the dpr
mismatch before it.

Nothing here needs a GL context. The upload is a ``glTexImage2D`` in the
viewport; everything that can be wrong about the interpretation is here.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.material_texture import (
    ALBEDO_TEXEL,
    DETAIL_TEXEL,
    FALLBACK_ALBEDO,
    FALLBACK_METALNESS,
    FALLBACK_ROUGHNESS,
    FALLBACK_TRANSPARENCY,
    METALNESS_CHANNEL,
    ROUGHNESS_CHANNEL,
    TEXELS_PER_INSTANCE,
    TRANSPARENCY_CHANNEL,
    pack_materials,
    unpack_material,
)


class TestTheRoundTrip:

    def test_one_instance(self):
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)], [0.6])
        albedo, rough, metal, alpha, tier, grid = unpack_material(rows, 0)
        assert albedo == pytest.approx((0.1, 0.2, 0.3), abs=1e-6)
        assert rough == pytest.approx(0.4, abs=1e-6)
        assert metal == pytest.approx(0.5, abs=1e-6)
        assert alpha == pytest.approx(0.6, abs=1e-6)

    def test_many_instances_keep_their_own_values(self):
        """The whole point of a row per instance: no fold, no clamp."""
        mats = [((i / 1000, 0.0, 0.0), i / 2000, 1 - i / 1000)
                for i in range(1000)]
        alphas = [1.0 - i / 2000 for i in range(1000)]
        rows = pack_materials(mats, alphas)
        for i in (0, 1, 7, 8, 254, 255, 256, 999):
            albedo, rough, metal, alpha, _t, _g = unpack_material(rows, i)
            assert albedo[0] == pytest.approx(i / 1000, abs=1e-6)
            assert rough == pytest.approx(i / 2000, abs=1e-6)
            assert metal == pytest.approx(1 - i / 1000, abs=1e-6)
            assert alpha == pytest.approx(1.0 - i / 2000, abs=1e-6)

    def test_the_index_is_the_instance_index(self):
        """Row i is instance i — the same number the pick pixel carries,
        so the material an instance wears and the identity a click
        reports come from one index."""
        rows = pack_materials([((1.0, 0, 0), 0, 0), ((0, 1.0, 0), 0, 0),
                               ((0, 0, 1.0), 0, 0)])
        assert unpack_material(rows, 0)[0][0] == 1.0
        assert unpack_material(rows, 1)[0][1] == 1.0
        assert unpack_material(rows, 2)[0][2] == 1.0


class TestTheShape:

    def test_it_is_a_float32_texture(self):
        """RGBA32F, not RGBA8: a normalised format would silently clamp a
        value that ever left [0, 1], and the whole point of moving off the
        uniform arrays was to stop having silent ceilings."""
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)])
        assert rows.dtype == np.float32
        assert rows.shape == (1, TEXELS_PER_INSTANCE, 4)
        # Four since R1 stage 3 added the grid row. Pinned rather than
        # derived so that widening the row is a deliberate edit here as
        # well as there — the shader's accessors are indexed literals.
        assert TEXELS_PER_INSTANCE == 4

    def test_a_thousand_instances(self):
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 1000,
                              [1.0] * 1000)
        assert rows.shape == (1000, TEXELS_PER_INSTANCE, 4)
        assert rows.nbytes == 1000 * TEXELS_PER_INSTANCE * 4 * 4

    def test_an_empty_assembly_still_makes_a_texture(self):
        """A zero-height texture is not a texture. One fallback row."""
        rows = pack_materials([])
        assert rows.shape == (1, TEXELS_PER_INSTANCE, 4)

    def test_it_is_contiguous(self):
        """glTexImage2D reads it as a flat buffer."""
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 5)
        assert rows.flags['C_CONTIGUOUS']


class TestTheFallbacks:

    def test_a_part_less_instance_gets_the_fallback(self):
        """Assemblies carry instances with no part, and their row still
        has to exist — the ids either side of it must not shift."""
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5), None,
                               ((0.7, 0.8, 0.9), 0.1, 0.2)])
        assert unpack_material(rows, 1) == (
            pytest.approx(FALLBACK_ALBEDO, abs=1e-6),
            pytest.approx(FALLBACK_ROUGHNESS, abs=1e-6),
            pytest.approx(FALLBACK_METALNESS, abs=1e-6),
            pytest.approx(FALLBACK_TRANSPARENCY, abs=1e-6),
            0,
            -1,
        )
        assert unpack_material(rows, 2)[0] == pytest.approx((0.7, 0.8, 0.9),
                                                            abs=1e-6)

    def test_a_short_transparency_list_pads_opaque(self):
        """It has always been allowed to be shorter than the materials."""
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 3, [0.5])
        assert unpack_material(rows, 0)[3] == pytest.approx(0.5)
        assert unpack_material(rows, 1)[3] == FALLBACK_TRANSPARENCY
        assert unpack_material(rows, 2)[3] == FALLBACK_TRANSPARENCY

    def test_no_transparency_list_at_all(self):
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)])
        assert unpack_material(rows, 0)[3] == FALLBACK_TRANSPARENCY

    def test_the_fallbacks_are_what_the_uniform_path_padded_with(self):
        """Chosen so nothing that already renders changes appearance."""
        assert FALLBACK_ALBEDO == (0.7, 0.73, 0.77)
        assert FALLBACK_ROUGHNESS == 0.28
        assert FALLBACK_METALNESS == 0.85
        assert FALLBACK_TRANSPARENCY == 1.0


class TestTheChannelsAreWhereTheShaderLooks:
    """Both halves of one layout, checked against each other. The shader
    side is pinned in tests/test_gpu_face_pick.py; this is the packer's."""

    def test_roughness_is_the_alpha_of_the_first_texel(self):
        rows = pack_materials([((0.0, 0.0, 0.0), 0.42, 0.0)])
        assert rows[0, ALBEDO_TEXEL, ROUGHNESS_CHANNEL] == pytest.approx(0.42)

    def test_metalness_is_the_red_of_the_second(self):
        rows = pack_materials([((0.0, 0.0, 0.0), 0.0, 0.42)])
        assert rows[0, DETAIL_TEXEL, METALNESS_CHANNEL] == pytest.approx(0.42)

    def test_transparency_is_the_green_of_the_second(self):
        rows = pack_materials([((0.0, 0.0, 0.0), 0.0, 0.0)], [0.42])
        assert rows[0, DETAIL_TEXEL, TRANSPARENCY_CHANNEL] \
            == pytest.approx(0.42)

    def test_the_spare_channels_are_zero(self):
        """Not garbage: a later reader taking one of them should find a
        defined value, not whatever the allocation held."""
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)], [0.6])
        assert rows[0, DETAIL_TEXEL, 2] == 0.0
        assert rows[0, DETAIL_TEXEL, 3] == 0.0

    def test_albedo_takes_exactly_three_channels(self):
        """A four-component albedo would silently overwrite roughness."""
        rows = pack_materials([((0.1, 0.2, 0.3, 0.9), 0.4, 0.5)])
        assert rows[0, ALBEDO_TEXEL, ROUGHNESS_CHANNEL] == pytest.approx(0.4)


class TestTheViewportAdaptor:
    """The viewport's half is one line of adaptation; the packing is
    shared. Static checks only — constructing the widget aborts the
    interpreter under the offscreen platform plugin."""

    def test_it_calls_the_shared_packer(self):
        import inspect
        from kenforma.ui.gl.viewport import KenformaGLViewport
        src = inspect.getsource(KenformaGLViewport._material_rows)
        assert 'pack_materials' in src

    def test_the_upload_sends_the_whole_texture(self):
        """Not a diff. 32 bytes per instance, and a partial update with a
        wrong row index shows as one part wearing another's colour."""
        import inspect
        from kenforma.ui.gl.viewport import KenformaGLViewport
        src = inspect.getsource(KenformaGLViewport._upload_material_texture)
        assert '_upload_rgba32_table' in src
        helper = inspect.getsource(KenformaGLViewport._upload_rgba32_table)
        assert 'glTexImage2D' in helper
        assert 'GL_RGBA32F' in helper

    def test_the_texture_handle_starts_empty(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport
        assert '_material_tex' in KenformaGLViewport.__init__.__code__.co_names


class TestTheTierTexel:
    """R1 stage 2's per-instance tier rides in the same rows.

    It is here rather than in a texture of its own because that was the
    argument for choosing a texture at all: the tier is per-instance data
    of the same kind as the material, and so is everything stages 3-5
    will attach to an instance."""

    def test_the_default_is_trace_not_skip(self):
        """An instance whose tier has not been decided must be drawn.
        The other default loses geometry silently, which is the failure
        every ceiling in this renderer has had."""
        from kenforma.gpu.culling import TIER_TRACE
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 3)
        assert [unpack_material(rows, i)[4] for i in range(3)] \
            == [TIER_TRACE] * 3

    def test_a_short_tier_list_pads_with_trace(self):
        from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
        rows = pack_materials([((0, 0, 0), 0, 0)] * 3, (), [TIER_SKIP])
        assert unpack_material(rows, 0)[4] == TIER_SKIP
        assert unpack_material(rows, 1)[4] == TIER_TRACE
        assert unpack_material(rows, 2)[4] == TIER_TRACE

    def test_tiers_land_on_their_own_rows(self):
        from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
        want = [TIER_TRACE, TIER_SKIP, TIER_SKIP, TIER_TRACE]
        rows = pack_materials([((0, 0, 0), 0, 0)] * 4, (), want)
        assert [unpack_material(rows, i)[4] for i in range(4)] == want

    def test_the_tier_does_not_disturb_the_material(self):
        from kenforma.gpu.culling import TIER_SKIP
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)], [0.6],
                              [TIER_SKIP])
        albedo, rough, metal, alpha, tier, grid = unpack_material(rows, 0)
        assert albedo == pytest.approx((0.1, 0.2, 0.3), abs=1e-6)
        assert (rough, metal) == (pytest.approx(0.4), pytest.approx(0.5))
        assert alpha == pytest.approx(0.6)
        assert tier == TIER_SKIP

class TestTheGridRowTexel:
    """R1 stage 3's per-instance addition: which brick grid, if any, an
    instance's part was cached into."""

    def test_the_default_is_no_grid(self):
        """The load-bearing default. Every instance carries "trace me"
        until something deliberately caches its part, so a cache that is
        off, that failed to build or that overflowed the atlas leaves the
        renderer exactly as it was before the mid tier existed."""
        from kenforma.gpu.material_texture import NO_GRID_ROW
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 3)
        assert [unpack_material(rows, i)[5] for i in range(3)] \
            == [int(NO_GRID_ROW)] * 3

    def test_rows_are_per_instance_and_not_per_part(self):
        """Two instances of one part share a grid row; that is the whole
        economy of the tier, and getting it backwards would build one
        grid per instance."""
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 4,
                              grid_rows=[0, 1, 0, -1])
        assert [unpack_material(rows, i)[5] for i in range(4)] == [0, 1, 0, -1]

    def test_a_short_list_pads_with_no_grid(self):
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 3,
                              grid_rows=[2])
        assert [unpack_material(rows, i)[5] for i in range(3)] == [2, -1, -1]

    def test_it_does_not_disturb_the_tier_or_the_material(self):
        from kenforma.gpu.culling import TIER_BRICK
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)], [0.6],
                              [TIER_BRICK], [7])
        albedo, rough, metal, alpha, tier, grid = unpack_material(rows, 0)
        assert albedo == pytest.approx((0.1, 0.2, 0.3), abs=1e-6)
        assert (rough, metal, alpha) == (pytest.approx(0.4),
                                         pytest.approx(0.5),
                                         pytest.approx(0.6))
        assert (tier, grid) == (TIER_BRICK, 7)

    def test_the_shader_reads_the_texel_the_packer_writes(self):
        from kenforma.gpu import material_texture as mt
        src = mt.material_fetch_glsl()
        assert mt.GRID_TEXEL == 3 and mt.GRID_ROW_CHANNEL == 0
        assert 'texelFetch(uMaterialTex, ivec2(3, i), 0)' in src
        assert 'float matGridRow(int i)      { return _mat3(i).r; }' in src

    def test_the_row_width_grew_with_it(self):
        """TEXELS_PER_INSTANCE is what the upload uses for the texture's
        width. Adding a texel and not the width writes past the row."""
        from kenforma.gpu.material_texture import TEXELS_PER_INSTANCE
        assert TEXELS_PER_INSTANCE == 4
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 2)
        assert rows.shape == (2, 4, 4)


class TestTheChannelsAreWhereTheShaderLooksStill:

    def test_the_shader_reads_the_channel_the_packer_writes(self):
        from kenforma.gpu import material_texture as mt
        src = mt.material_fetch_glsl()
        assert mt.TIER_TEXEL == 2 and mt.TIER_CHANNEL == 0
        assert 'texelFetch(uMaterialTex, ivec2(2, i), 0)' in src
        assert 'matSkipped(int i)      { return abs(_mat2(i).r - 1.0) < 0.5; }' \
            in src
        assert 'matHidden(int i)       { return _mat2(i).g > 0.5; }' in src

    def test_product_hide_writes_the_unused_g_and_not_the_tier(self):
        """S1. Hide is its own bit. A frustum-skipped visible
        instance and a hidden TIER_TRACE instance must not share a
        channel, or secondary rays that ignore matSkipped would
        also ignore hide."""
        from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
        from kenforma.gpu.material_texture import HIDE_CHANNEL, TIER_TEXEL
        rows = pack_materials(
            [((0.1, 0.2, 0.3), 0.4, 0.5)] * 2,
            tiers=[TIER_SKIP, TIER_TRACE],
            hidden=[False, True])
        assert rows[0, TIER_TEXEL, 0] == pytest.approx(float(TIER_SKIP))
        assert rows[0, TIER_TEXEL, HIDE_CHANNEL] == pytest.approx(0.0)
        assert rows[1, TIER_TEXEL, 0] == pytest.approx(float(TIER_TRACE))
        assert rows[1, TIER_TEXEL, HIDE_CHANNEL] == pytest.approx(1.0)
        albedo, rough, metal, alpha, tier, grid = unpack_material(rows, 1)
        assert albedo == pytest.approx((0.1, 0.2, 0.3), abs=1e-6)
        assert tier == TIER_TRACE

    def test_the_shader_tests_the_skip_tier_and_not_merely_non_zero(self):
        """The tier is an enumeration, and it stopped being a boolean the
        moment stage 3 added a third value.

        `_mat2(i).r > 0.5` reads any tier above trace as "skipped", so the
        first instance handed TIER_BRICK would have been dropped from
        sdf_scene *and* sdf_instance_id — geometry gone, no warning, and a
        cull that the module docstring calls exact turned inexact by a
        comparison written for two values. Pinned here because the failure
        is invisible in a scene that has no cached instances, which is
        every scene until stage 3's GL half lands."""
        from kenforma.gpu.culling import TIER_BRICK, TIER_SKIP, TIER_TRACE
        from kenforma.gpu.material_texture import material_fetch_glsl
        import re

        m = re.search(r'bool\s+matSkipped\(int i\)\s*\{([^}]*)\}',
                      material_fetch_glsl())
        assert m, 'matSkipped must exist'
        body = m.group(1)

        # Evaluate the GLSL body as Python for each tier value. The two
        # languages agree on abs() and on float comparison, which is all
        # this expression uses.
        expr = body.replace('return', '').replace(';', '').strip()
        expr = expr.replace('_mat2(i).r', 'tier')

        def skipped(tier):
            return bool(eval(expr, {'abs': abs}, {'tier': float(tier)}))

        assert not skipped(TIER_TRACE)
        assert skipped(TIER_SKIP)
        assert not skipped(TIER_BRICK), \
            'a brick-tier instance must still be drawn'

    def test_the_traversals_both_honour_it(self):
        """sdf_scene and sdf_instance_id read the same tree. If only one
        skipped, a click could name an instance that was not drawn."""
        from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter
        parts = [(i, AABB(min=[i, 0, 0], max=[i + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        emitter = BVHGlslEmitter(BVHBuilder().build(parts),
                                 ['return 1.0;'] * 8)
        pre, scene = emitter.emit()
        # sdf_scene goes through _bvh_leaf_or_box, which is the one
        # matSkipped on the distance path; identity still tests inline.
        assert 'matSkipped(_id)' in pre
        assert 'matHidden(_id)' in pre
        assert '_bvh_leaf_or_box(_pi,' in scene
        assert 'matSkipped(_pi)' in emitter.emit_instance_id()
        assert 'matHidden(_pi)' in emitter.emit_instance_id()
