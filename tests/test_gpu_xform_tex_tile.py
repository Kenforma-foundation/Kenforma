"""
tests/test_gpu_xform_tex_tile.py
================================
Instance transform table past the GL 3.3 1024-row 2-D ceiling.

Stage 1b put the table in one ``RGBA32F`` texture, one row per
instance. Sized against the guaranteed 1024 that is **1 024
instances**. #603 tiled the BVH node table the same way; this is
that slice for the transform table.

Past the 2-D size the same four texels per instance live in a
``sampler2DArray``, 256 instances per row so each layer stays
inside the guaranteed 1024. Small emit stays the shipping
``sampler2D`` text (``ivec2(texel, inst)``). Cloud-tier: no card,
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

from kenforma.gpu import transform_texture as tt
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.viewport import KenformaGLViewport


def _rotation(angle, axis=2):
    c, s = np.cos(angle), np.sin(angle)
    r = np.eye(3)
    i, j = [k for k in range(3) if k != axis]
    r[i, i] = c
    r[i, j] = -s
    r[j, i] = s
    r[j, j] = c
    return r


def _entry(i=0):
    return (_rotation(0.3 * (i + 1)), (float(i), 0.5, -0.25), i % 4)


def _entries(n):
    return [_entry(i) for i in range(n)]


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


class TestTheCeilings:
    def test_one_2d_texture_is_still_1024_rows(self):
        assert tt.TEXELS_PER_INSTANCE == 4
        assert tt.MAX_TEXTURE_EDGE == 1024
        assert tt.MAX_INSTANCES == 1024
        assert tt.INSTANCES_PER_ROW == 256
        assert tt.INSTANCES_PER_TILE == tt.INSTANCES_PER_ROW * tt.MAX_TEXTURE_EDGE
        assert tt.INSTANCES_PER_TILE == 262_144

    def test_one_million_instances_need_four_layers(self):
        n = 1_000_000
        assert tt.tile_count(n) == 4
        assert tt.needs_tiles(n) is True
        assert n < tt.MAX_TILED_INSTANCES

    def test_just_under_the_2d_ceiling_is_one_layer(self):
        assert tt.tile_count(tt.MAX_INSTANCES) == 1
        assert tt.needs_tiles(tt.MAX_INSTANCES) is False
        assert tt.tile_count(tt.MAX_INSTANCES + 1) == 1
        assert tt.needs_tiles(tt.MAX_INSTANCES + 1) is True
        assert tt.tile_count(tt.INSTANCES_PER_TILE + 1) == 2

    def test_the_tiled_ceiling_is_the_float32_index(self):
        """Shape indices travel as float32. 2^24 is tighter than
        256 layers × 262 144."""
        assert tt.MAX_TILED_INSTANCES == 1 << 24
        assert tt.MAX_TILED_INSTANCES < tt.INSTANCES_PER_TILE * tt.MAX_ARRAY_LAYERS
        assert tt.tile_count(tt.MAX_TILED_INSTANCES) <= tt.MAX_ARRAY_LAYERS


class TestSmallEmitIsUnchanged:
    def test_default_fetch_is_still_sampler2d(self):
        src = tt.transform_fetch_glsl()
        assert 'uniform sampler2D uInstanceXf;' in src
        assert 'sampler2DArray' not in src
        assert 'ivec2(texel, inst)' in src
        assert '_XF_TILE' not in src

    def test_thirteen_and_a_thousand_still_emit_sampler2d(self):
        for n in (13, 1000):
            src = tt.transform_fetch_glsl(n_instances=n)
            assert 'uniform sampler2D uInstanceXf;' in src
            assert 'sampler2DArray' not in src
            assert 'ivec2(texel, inst)' in src
            pre = GlslSdfCompiler._shape_dispatch_glsl(1, n)
            assert 'uniform sampler2D uInstanceXf;' in pre
            assert 'sampler2DArray' not in pre
            assert 'xfRot(_id)' in pre
            assert 'xfOffset(_id)' in pre
            assert 'xfShape(_id)' in pre

    def test_a_starfighter_scale_compile_stays_sampler2d(self):
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(_grid(_bracket(), 13))
        assert 'uniform sampler2D uInstanceXf;' in src
        assert 'sampler2DArray' not in src
        assert 'ivec2(texel, inst)' in src


class TestTiledEmit:
    def test_past_the_2d_ceiling_emits_a_2d_array(self):
        src = tt.transform_fetch_glsl(n_instances=tt.MAX_INSTANCES + 1)
        assert 'uniform sampler2DArray uInstanceXf;' in src
        assert 'ivec3(col * _XF_TPI + texel, row, layer)' in src
        assert 'mat3  xfRot(int inst)' in src
        assert 'vec3  xfOffset(int inst)' in src
        assert 'int   xfShape(int inst)' in src
        assert f'const int _XF_TILE = {tt.INSTANCES_PER_TILE};' in src
        assert 'const int _XF_TILES = 1;' in src

    def test_a_million_instances_emit_four_layers(self):
        src = tt.transform_fetch_glsl(n_instances=1_000_000)
        assert 'uniform sampler2DArray uInstanceXf;' in src
        assert 'const int _XF_TILES = 4;' in src

    def test_the_dispatch_uses_the_array_past_the_ceiling(self):
        pre = GlslSdfCompiler._shape_dispatch_glsl(1, tt.MAX_INSTANCES + 1)
        assert 'uniform sampler2DArray uInstanceXf;' in pre
        assert 'sampler2D uInstanceXf;' not in pre
        assert 'xfRot(_id)' in pre
        assert 'xfShape(_id)' in pre


class TestThePacking:
    def test_a_monkeypatched_tile_round_trips_across_the_boundary(
            self, monkeypatch):
        """Same layout, a tile small enough to pack in the cloud tier."""
        monkeypatch.setattr(tt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(tt, 'MAX_INSTANCES', 4)
        monkeypatch.setattr(tt, 'INSTANCES_PER_ROW', 2)
        monkeypatch.setattr(tt, 'INSTANCES_PER_TILE', 2 * 4)
        n = tt.INSTANCES_PER_TILE + 3
        rows = tt.pack_transforms(_entries(n))
        assert rows.ndim == 4
        assert rows.shape == (
            2, 4, tt.INSTANCES_PER_ROW * tt.TEXELS_PER_INSTANCE, 4)
        spec = tt.upload_spec(rows)
        assert spec['target'] == '2d_array'
        assert spec['layers'] == 2
        assert spec['height'] == 4
        assert spec['width'] == tt.INSTANCES_PER_ROW * tt.TEXELS_PER_INSTANCE
        for i in (0, tt.INSTANCES_PER_TILE - 1, tt.INSTANCES_PER_TILE, n - 1):
            got_r, got_t, got_k = tt.unpack_transform(rows, i)
            exp_r, exp_t, exp_k = _entry(i)
            assert got_r == pytest.approx(exp_r, abs=1e-6)
            assert got_t == pytest.approx(exp_t, abs=1e-6)
            assert got_k == exp_k

    def test_small_pack_is_still_2d(self):
        rows = tt.pack_transforms(_entries(50))
        assert rows.ndim == 3
        assert tt.upload_spec(rows)['target'] == '2d'
        assert rows.shape == (50, tt.TEXELS_PER_INSTANCE, 4)

    def test_a_no_part_slot_survives_tiling(self, monkeypatch):
        monkeypatch.setattr(tt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(tt, 'MAX_INSTANCES', 4)
        monkeypatch.setattr(tt, 'INSTANCES_PER_ROW', 2)
        monkeypatch.setattr(tt, 'INSTANCES_PER_TILE', 8)
        entries = [_entry(0), None, _entry(2), _entry(3), _entry(4)]
        rows = tt.pack_transforms(entries)
        assert rows.ndim == 4
        assert tt.unpack_transform(rows, 1)[2] < 0
        assert tt.unpack_transform(rows, 4)[2] == 0

    def test_each_layer_stays_inside_the_guaranteed_size(self):
        src = tt.transform_fetch_glsl(n_instances=1_000_000)
        assert 'sampler2DArray' in src
        assert (tt.INSTANCES_PER_ROW * tt.TEXELS_PER_INSTANCE
                <= tt.MAX_TEXTURE_EDGE)
        spec = tt.upload_spec(tt.pack_transforms(_entries(50)))
        assert spec['width'] <= tt.MAX_TEXTURE_EDGE
        assert spec['height'] <= tt.MAX_TEXTURE_EDGE

    def test_the_tiled_ceiling_is_a_number_and_not_a_driver_message(self):
        class _Huge:
            def __len__(self):
                return tt.MAX_TILED_INSTANCES + 1

            def __getitem__(self, i):
                raise AssertionError('must refuse before iterating')

        with pytest.raises(ValueError, match='exceeds'):
            tt.pack_transforms(_Huge())


class TestTheTexelArithmetic:
    def test_the_tiled_formula_matches_divmod(self):
        src = tt.transform_fetch_glsl(n_instances=tt.MAX_INSTANCES + 1)
        m = re.search(
            r'int local = \(inst & (\d+)\);\s*'
            r'int layer = \(inst >> (\d+)\);\s*'
            r'int col = \(local & (\d+)\);\s*'
            r'int row = \(local >> (\d+)\);',
            src)
        assert m, 'the tiled shader no longer indexes the way the packer lays out'
        tile_mask, tile_shift, row_mask, row_shift = (
            int(g) for g in m.groups())
        assert tile_mask == tt.INSTANCES_PER_TILE - 1
        assert 1 << tile_shift == tt.INSTANCES_PER_TILE
        assert row_mask == tt.INSTANCES_PER_ROW - 1
        assert 1 << row_shift == tt.INSTANCES_PER_ROW
        for inst in (0, 1, 255, 256, tt.MAX_INSTANCES - 1, tt.MAX_INSTANCES,
                     tt.MAX_INSTANCES + 1, 1_000_000):
            tile, local = divmod(inst, tt.INSTANCES_PER_TILE)
            r, c = divmod(local, tt.INSTANCES_PER_ROW)
            assert (inst & tile_mask, inst >> tile_shift) == (local, tile)
            assert (local & row_mask, local >> row_shift) == (c, r)


class TestTheUploadPicksTheTarget:
    def test_the_viewport_uses_the_shared_2d_or_array_helper(self):
        src = inspect.getsource(KenformaGLViewport._upload_transform_texture)
        assert '_upload_rgba32_table' in src
        assert '_transform_tex_target' in src
        helper = inspect.getsource(KenformaGLViewport._upload_rgba32_table)
        assert 'glTexImage2D' in helper
        assert 'glTexImage3D' in helper
        assert '2d_array' in helper


class TestCrossingTheCeilingRebuilds:
    """Spawn-refit cannot splice sampler2DArray into a tall-2-D shader."""

    def test_growing_past_the_ceiling_re_emits(self, monkeypatch):
        monkeypatch.setattr(tt, 'MAX_INSTANCES', 4)
        monkeypatch.setattr(tt, 'INSTANCES_PER_TILE', 8)
        monkeypatch.setattr(tt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(tt, 'INSTANCES_PER_ROW', 2)
        compiler = GlslSdfCompiler()
        src1 = compiler.compile_assembly(_grid(_bracket(), 4))
        assert 'uniform sampler2D uInstanceXf;' in src1
        assert 'sampler2DArray' not in src1
        src2 = compiler.update_assembly(_grid(_bracket(), 5))
        assert 'uniform sampler2DArray uInstanceXf;' in src2
        assert src2 != src1
        assert compiler.last_compile_stats.emitted is True
