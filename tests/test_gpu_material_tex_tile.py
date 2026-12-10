"""
tests/test_gpu_material_tex_tile.py
===================================
Instance material table past the GL 3.3 1024-row 2-D ceiling.

The material texture has been one ``RGBA32F`` row per instance since
the uniform arrays left. Sized against the guaranteed 1024 that is
**1 024 instances**. #610 tiled the transform table the same way;
this is that slice for the material table.

Past the 2-D size the same four texels per instance live in a
``sampler2DArray``, 256 instances per row so each layer stays
inside the guaranteed 1024. Small emit stays the shipping
``sampler2D`` text (``ivec2(texel, i)``). Cloud-tier: no card,
no paint, no invented laptop fps.
"""

from __future__ import annotations

import inspect
import re
import types
from pathlib import Path

import functools
import numpy as np
import pytest

from kenforma.gpu import material_texture as mt
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
from kenforma.ui.gl.viewport import KenformaGLViewport


def _entry(i=0):
    return ((i / 1000.0, 0.1, 0.2), i / 2000.0, 1.0 - i / 1000.0)


def _entries(n):
    return [_entry(i) for i in range(n)]


def _alphas(n):
    return [1.0 - i / 2000.0 for i in range(n)]


@functools.lru_cache(maxsize=1)
def _bracket():
    from kenforma.runner import KenformaRunner
    path = Path(__file__).resolve().parents[1] / 'examples' / 'bracket.kenforma'
    result = KenformaRunner().run(str(path))
    assert result.part is not None, result.errors
    return result.part


def _grid(part, n):
    insts = []
    for k in range(n):
        T = np.eye(4)
        T[0, 3] = 0.13 * k
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return types.SimpleNamespace(instances=insts, name=f'grid-{n}')


def _assembled(n_instances=0):
    from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
    from kenforma.gpu.face_highlight import face_highlight_glsl
    return apply_frag_template(_FRAG_TEMPLATE, {
        'SDF_SCENE': 'float sdf_scene(vec3 p) { return 0.0; }',
        'SDF_INSTANCE_ID_STUB': '',
        'BRICK_FETCH': BRICK_FETCH_GLSL,
        'FACE_HIGHLIGHT': face_highlight_glsl(),
        'MATERIAL_FETCH': mt.material_fetch_glsl(n_instances=n_instances),
    })


class TestTheCeilings:
    def test_one_2d_texture_is_still_1024_rows(self):
        assert mt.TEXELS_PER_INSTANCE == 4
        assert mt.MAX_TEXTURE_EDGE == 1024
        assert mt.MAX_INSTANCES == 1024
        assert mt.INSTANCES_PER_ROW == 256
        assert mt.INSTANCES_PER_TILE == mt.INSTANCES_PER_ROW * mt.MAX_TEXTURE_EDGE
        assert mt.INSTANCES_PER_TILE == 262_144

    def test_one_million_instances_need_four_layers(self):
        n = 1_000_000
        assert mt.tile_count(n) == 4
        assert mt.needs_tiles(n) is True
        assert n < mt.MAX_TILED_INSTANCES

    def test_just_under_the_2d_ceiling_is_one_layer(self):
        assert mt.tile_count(mt.MAX_INSTANCES) == 1
        assert mt.needs_tiles(mt.MAX_INSTANCES) is False
        assert mt.tile_count(mt.MAX_INSTANCES + 1) == 1
        assert mt.needs_tiles(mt.MAX_INSTANCES + 1) is True
        assert mt.tile_count(mt.INSTANCES_PER_TILE + 1) == 2

    def test_the_tiled_ceiling_is_the_float32_index(self):
        """Instance indices travel as the same id the pick pixel
        carries. 2^24 is tighter than 256 layers × 262 144."""
        assert mt.MAX_TILED_INSTANCES == 1 << 24
        assert mt.MAX_TILED_INSTANCES < mt.INSTANCES_PER_TILE * mt.MAX_ARRAY_LAYERS
        assert mt.tile_count(mt.MAX_TILED_INSTANCES) <= mt.MAX_ARRAY_LAYERS


class TestSmallEmitIsUnchanged:
    def test_default_fetch_is_still_sampler2d(self):
        src = mt.material_fetch_glsl()
        assert 'uniform sampler2D uMaterialTex;' in src
        assert 'sampler2DArray' not in src
        assert 'ivec2(0, i)' in src
        assert '_MAT_TILE' not in src

    def test_thirteen_and_a_thousand_still_emit_sampler2d(self):
        for n in (13, 1000):
            src = mt.material_fetch_glsl(n_instances=n)
            assert 'uniform sampler2D uMaterialTex;' in src
            assert 'sampler2DArray' not in src
            assert 'ivec2(0, i)' in src
            assembled = _assembled(n)
            assert 'uniform sampler2D uMaterialTex;' in assembled
            assert 'uniform sampler2DArray uMaterialTex;' not in assembled
            assert 'matAlbedo(int i)' in assembled
            assert 'matSkipped(int i)' in assembled

    def test_a_starfighter_scale_compile_stays_sampler2d(self):
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(_grid(_bracket(), 13))
        assembled = _assembled(13)
        assert src  # compile still runs; fetch is in the fragment template
        assert 'uniform sampler2D uMaterialTex;' in assembled
        assert 'uniform sampler2DArray uMaterialTex;' not in assembled
        assert 'ivec2(0, i)' in assembled


class TestTiledEmit:
    def test_past_the_2d_ceiling_emits_a_2d_array(self):
        src = mt.material_fetch_glsl(n_instances=mt.MAX_INSTANCES + 1)
        assert 'uniform sampler2DArray uMaterialTex;' in src
        assert 'ivec3(col * _MAT_TPI + texel, row, layer)' in src
        assert 'vec3  matAlbedo(int i)' in src
        assert 'bool  matSkipped(int i)' in src
        assert 'float matGridRow(int i)' in src
        assert f'const int _MAT_TILE = {mt.INSTANCES_PER_TILE};' in src
        assert 'const int _MAT_TILES = 1;' in src

    def test_a_million_instances_emit_four_layers(self):
        src = mt.material_fetch_glsl(n_instances=1_000_000)
        assert 'uniform sampler2DArray uMaterialTex;' in src
        assert 'const int _MAT_TILES = 4;' in src

    def test_the_assembled_shader_uses_the_array_past_the_ceiling(self):
        src = _assembled(mt.MAX_INSTANCES + 1)
        assert 'uniform sampler2DArray uMaterialTex;' in src
        assert 'sampler2D uMaterialTex;' not in src
        assert 'matAlbedo(int i)' in src
        assert 'matSkipped(int i)' in src


class TestThePacking:
    def test_a_monkeypatched_tile_round_trips_across_the_boundary(
            self, monkeypatch):
        """Same layout, a tile small enough to pack in the cloud tier."""
        monkeypatch.setattr(mt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(mt, 'MAX_INSTANCES', 4)
        monkeypatch.setattr(mt, 'INSTANCES_PER_ROW', 2)
        monkeypatch.setattr(mt, 'INSTANCES_PER_TILE', 2 * 4)
        n = mt.INSTANCES_PER_TILE + 3
        rows = mt.pack_materials(_entries(n), _alphas(n))
        assert rows.ndim == 4
        assert rows.shape == (
            2, 4, mt.INSTANCES_PER_ROW * mt.TEXELS_PER_INSTANCE, 4)
        spec = mt.upload_spec(rows)
        assert spec['target'] == '2d_array'
        assert spec['layers'] == 2
        assert spec['height'] == 4
        assert spec['width'] == mt.INSTANCES_PER_ROW * mt.TEXELS_PER_INSTANCE
        for i in (0, mt.INSTANCES_PER_TILE - 1, mt.INSTANCES_PER_TILE, n - 1):
            albedo, rough, metal, alpha, _t, _g = mt.unpack_material(rows, i)
            exp_a, exp_r, exp_m = _entry(i)
            assert albedo == pytest.approx(exp_a, abs=1e-6)
            assert rough == pytest.approx(exp_r, abs=1e-6)
            assert metal == pytest.approx(exp_m, abs=1e-6)
            assert alpha == pytest.approx(_alphas(n)[i], abs=1e-6)

    def test_small_pack_is_still_2d(self):
        rows = mt.pack_materials(_entries(50), _alphas(50))
        assert rows.ndim == 3
        assert mt.upload_spec(rows)['target'] == '2d'
        assert rows.shape == (50, mt.TEXELS_PER_INSTANCE, 4)

    def test_a_no_part_slot_survives_tiling(self, monkeypatch):
        monkeypatch.setattr(mt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(mt, 'MAX_INSTANCES', 4)
        monkeypatch.setattr(mt, 'INSTANCES_PER_ROW', 2)
        monkeypatch.setattr(mt, 'INSTANCES_PER_TILE', 8)
        mats = [_entry(0), None, _entry(2), _entry(3), _entry(4)]
        rows = mt.pack_materials(mats)
        assert rows.ndim == 4
        assert mt.unpack_material(rows, 1)[0] == pytest.approx(
            mt.FALLBACK_ALBEDO, abs=1e-6)
        assert mt.unpack_material(rows, 4)[0] == pytest.approx(
            _entry(4)[0], abs=1e-6)

    def test_each_layer_stays_inside_the_guaranteed_size(self):
        src = mt.material_fetch_glsl(n_instances=1_000_000)
        assert 'sampler2DArray' in src
        assert (mt.INSTANCES_PER_ROW * mt.TEXELS_PER_INSTANCE
                <= mt.MAX_TEXTURE_EDGE)
        spec = mt.upload_spec(mt.pack_materials(_entries(50)))
        assert spec['width'] <= mt.MAX_TEXTURE_EDGE
        assert spec['height'] <= mt.MAX_TEXTURE_EDGE

    def test_the_tiled_ceiling_is_a_number_and_not_a_driver_message(self):
        class _Huge:
            def __len__(self):
                return mt.MAX_TILED_INSTANCES + 1

            def __getitem__(self, i):
                raise AssertionError('must refuse before iterating')

        with pytest.raises(ValueError, match='exceeds'):
            mt.pack_materials(_Huge())


class TestTheTexelArithmetic:
    def test_the_tiled_formula_matches_divmod(self):
        src = mt.material_fetch_glsl(n_instances=mt.MAX_INSTANCES + 1)
        m = re.search(
            r'int local = \(inst & (\d+)\);\s*'
            r'int layer = \(inst >> (\d+)\);\s*'
            r'int col = \(local & (\d+)\);\s*'
            r'int row = \(local >> (\d+)\);',
            src)
        assert m, 'the tiled shader no longer indexes the way the packer lays out'
        tile_mask, tile_shift, row_mask, row_shift = (
            int(g) for g in m.groups())
        assert tile_mask == mt.INSTANCES_PER_TILE - 1
        assert 1 << tile_shift == mt.INSTANCES_PER_TILE
        assert row_mask == mt.INSTANCES_PER_ROW - 1
        assert 1 << row_shift == mt.INSTANCES_PER_ROW
        for inst in (0, 1, 255, 256, mt.MAX_INSTANCES - 1, mt.MAX_INSTANCES,
                     mt.MAX_INSTANCES + 1, 1_000_000):
            tile, local = divmod(inst, mt.INSTANCES_PER_TILE)
            r, c = divmod(local, mt.INSTANCES_PER_ROW)
            assert (inst & tile_mask, inst >> tile_shift) == (local, tile)
            assert (local & row_mask, local >> row_shift) == (c, r)


class TestTheUploadPicksTheTarget:
    def test_the_viewport_uses_the_shared_2d_or_array_helper(self):
        src = inspect.getsource(KenformaGLViewport._upload_material_texture)
        assert '_upload_rgba32_table' in src
        assert '_material_tex_target' in src
        helper = inspect.getsource(KenformaGLViewport._upload_rgba32_table)
        assert 'glTexImage2D' in helper
        assert 'glTexImage3D' in helper
        assert '2d_array' in helper


class TestCrossingTheCeilingRebuilds:
    """Spawn-refit cannot splice sampler2DArray into a tall-2-D shader."""

    def test_growing_past_the_ceiling_re_emits(self, monkeypatch):
        monkeypatch.setattr(mt, 'MAX_INSTANCES', 4)
        monkeypatch.setattr(mt, 'INSTANCES_PER_TILE', 8)
        monkeypatch.setattr(mt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(mt, 'INSTANCES_PER_ROW', 2)
        compiler = GlslSdfCompiler()
        src1 = compiler.compile_assembly(_grid(_bracket(), 4))
        fetch1 = mt.material_fetch_glsl(n_instances=4)
        assert 'uniform sampler2D uMaterialTex;' in fetch1
        assert 'sampler2DArray' not in fetch1
        src2 = compiler.update_assembly(_grid(_bracket(), 5))
        fetch2 = mt.material_fetch_glsl(n_instances=5)
        assert 'uniform sampler2DArray uMaterialTex;' in fetch2
        assert src2 != src1
        assert compiler.last_compile_stats.emitted is True
