"""
tests/test_gpu_brick_shader.py
==============================
R1 stage 3c-2: the GLSL that reads a brick grid, checked without a GPU.

Why this file is unusual for this seat
---------------------------------------
The normal state of `kenforma/ui/gl/` is that a shader change is
unprovable until Andrew runs it: the cloud tier has no card, no display
and no driver, so the best a test can do is assert that some text is
present in some string.

This is different. Stage 3b built an evaluator for the project's own
GLSL, and it now reads texture fetches and branches, so the emitted
`brickFetch` is **executed here**, against the very arrays
`brick_texture` would upload, and compared element for element against
the Python it was transcribed from. What the laptop still has to answer
is whether it compiles and how fast it runs — not whether it is correct.

So the central test is again an equality, one level up from 3c-1's: there
the packing had to agree with the grid, here the shader has to agree with
the packing.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu import brick_grid as bg
from kenforma.gpu import brick_shader as bs
from kenforma.gpu import brick_texture as bt
from kenforma.gpu.sdf import sdf_box, sdf_sphere, sdf_subtract

REPO_ROOT = Path(__file__).resolve().parents[1]

SCENE = [
    ('sphere',
     lambda p: sdf_sphere(np.asarray(p, np.float64), 0.04),
     (-0.05,) * 3, (0.05,) * 3),
    ('box',
     lambda p: sdf_box(np.asarray(p, np.float64), np.array([0.05, 0.03, 0.02])),
     (-0.06, -0.04, -0.03), (0.06, 0.04, 0.03)),
    ('shell',
     lambda p: sdf_subtract(sdf_sphere(np.asarray(p, np.float64), 0.05),
                            sdf_sphere(np.asarray(p, np.float64), 0.035)),
     (-0.06,) * 3, (0.06,) * 3),
]


@pytest.fixture(scope='module')
def packed():
    grids = [bg.build_brick_grid(f, lo, hi, resolution=40)
             for _n, f, lo, hi in SCENE]
    return grids, bt.pack_brick_textures(grids)


def _points(grid, rng, n, pad=0.0):
    lo = grid.bbox_min - pad
    hi = grid.bbox_max + pad
    return lo + rng.random((n, 3)) * (hi - lo)


# ── the central equality ─────────────────────────────────────────────────────

class TestTheShaderAgreesWithItsSpecification:
    """`brick_texture.sample_packed` is the specification; the GLSL is its
    transcription. This runs the transcription."""

    @pytest.mark.parametrize('part', [0, 1, 2])
    def test_inside_the_grid(self, packed, part):
        grids, pk = packed
        shader = bs.field_from_glsl(pk, part)
        rng = np.random.default_rng(600 + part)
        pts = _points(grids[part], rng, 30000)
        assert np.max(np.abs(shader(pts) - bt.sample_packed(pk, part, pts))) \
            < 1e-9

    @pytest.mark.parametrize('part', [0, 1, 2])
    def test_outside_the_grid(self, packed, part):
        """The branch the specification takes when the point is outside
        the box, including the margin it subtracts there."""
        grids, pk = packed
        shader = bs.field_from_glsl(pk, part)
        rng = np.random.default_rng(700 + part)
        pts = _points(grids[part], rng, 20000, pad=0.06)
        outside = np.linalg.norm(
            pts - np.clip(pts, grids[part].bbox_min, grids[part].bbox_max),
            axis=-1) > 0
        assert outside.sum() > 2000
        p = pts[outside]
        assert np.max(np.abs(shader(p) - bt.sample_packed(pk, part, p))) < 1e-9

    def test_both_arms_of_the_brick_branch_are_exercised(self, packed):
        """A test that only ever hit stored bricks would say nothing about
        the empty-brick path, which is most of the volume a ray crosses."""
        grids, pk = packed
        grid = grids[0]
        cfg = bt.unpack_part_params(pk.params, 0)
        span = grid.brick_span_m
        empties = np.argwhere(grid.indirection < 0)
        filled = np.argwhere(grid.indirection >= 0)
        assert len(empties) and len(filled)
        shader = bs.field_from_glsl(pk, 0)
        for coords in (empties[:12], filled[:12]):
            centres = cfg['origin'] + (coords + 0.5) * span
            assert np.max(np.abs(shader(centres)
                                 - bt.sample_packed(pk, 0, centres))) < 1e-9

    @pytest.mark.parametrize('part', [0, 1, 2])
    def test_the_guarantee_survives_the_shader(self, packed, part):
        """The property the whole tier rests on, asserted against the true
        analytic field rather than against another approximation."""
        grids, pk = packed
        field = SCENE[part][1]
        shader = bs.field_from_glsl(pk, part)
        rng = np.random.default_rng(800 + part)
        pts = _points(grids[part], rng, 60000, pad=0.05)
        assert np.all(shader(pts) <= field(pts))

    def test_a_part_index_selects_that_part(self, packed):
        """The `part` argument is a uniform in the real shader, so getting
        it wrong renders a coherent shape in the right place."""
        grids, pk = packed
        rng = np.random.default_rng(900)
        pts = _points(grids[1], rng, 5000)
        for other in (0, 2):
            assert not np.allclose(bs.field_from_glsl(pk, 1)(pts),
                                   bs.field_from_glsl(pk, other)(pts),
                                   atol=1e-4)


# ── the text ─────────────────────────────────────────────────────────────────

class TestTheEmittedTextCarriesTheCurrentConstants:
    """Generated rather than written out, so a constant cannot be changed
    in Python while the shader keeps the old value — the drift that
    `test_gpu_material_texture` pins for the material channels."""

    def test_the_safety_factor_is_the_grids(self):
        assert f'{bg.SAFETY_FACTOR:.9g}' in bs.BRICK_FETCH_GLSL

    def test_the_pack_margin_factor_is_the_packers(self):
        assert bs.BRICK_FETCH_GLSL.count(f'{bt.PACK_MARGIN_FACTOR:.9g}') >= 1

    def test_float32_epsilon_matches_numpy(self):
        assert bs.EPS32 == float(np.finfo(np.float32).eps)
        assert f'{bs.EPS32:.9g}' in bs.BRICK_FETCH_GLSL

    def test_root_three_is_the_same_constant_the_packer_uses(self):
        assert f'{math.sqrt(3.0):.9g}' in bs.BRICK_FETCH_GLSL

    def test_the_empty_slot_sentinel_matches(self):
        assert f'{bt.EMPTY_SLOT:.9g}' in bs.BRICK_FETCH_GLSL

    def test_changing_a_constant_changes_the_text(self, monkeypatch):
        """Otherwise the assertions above pass on a hard-coded string that
        merely happens to agree today."""
        monkeypatch.setattr(bt, 'PACK_MARGIN_FACTOR', 9.5)
        assert '9.5' in bs.brick_fetch_glsl()

    def test_it_declares_exactly_the_three_samplers(self):
        src = bs.BRICK_FETCH_GLSL
        assert f'uniform sampler3D {bs.ATLAS_SAMPLER};' in src
        assert f'uniform sampler3D {bs.INDEX_SAMPLER};' in src
        assert f'uniform sampler2D {bs.PARAM_SAMPLER};' in src

    def test_it_reads_the_parameter_texels_the_packer_writes(self):
        src = bs.BRICK_FETCH_GLSL
        for texel in (bt.ORIGIN_TEXEL, bt.BRICK_DIMS_TEXEL, bt.ATLAS_TEXEL):
            assert f'ivec2({texel}, part)' in src

    def test_the_branch_is_a_branch_and_not_a_blend(self):
        """Deliberate: `mix` would fetch eight texels in empty space,
        where 87% of primary rays spend their time (stage 0). If someone
        rewrites it branchlessly to simplify the evaluator, this is the
        note explaining why that trade is the wrong way round."""
        src = bs.BRICK_FETCH_GLSL
        assert 'if (idx.r >' in src
        assert 'mix(' not in src


# ── a real part ──────────────────────────────────────────────────────────────

class TestARealPartThroughEveryHalf:
    """3b's evaluator supplies the field, 3a grids it, 3c-1 packs it,
    3c-2's GLSL reads it back. Four modules, one bracket."""

    @pytest.fixture(scope='class')
    @classmethod
    def bracket(cls):
        from kenforma.gpu.glsl_eval import compile_part_field
        spec = importlib.util.spec_from_file_location(
            'run_render_benchmark',
            REPO_ROOT / 'scripts' / 'run_render_benchmark.py')
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        with contextlib.redirect_stdout(io.StringIO()):
            part = bench._load_part('bracket')
        return compile_part_field(part)

    def test_the_shader_reads_back_what_was_built(self, bracket):
        grid = bg.build_brick_grid(bracket, (-0.005,) * 3,
                                   (0.158, 0.107, 0.012), resolution=48)
        pk = bt.pack_brick_textures([grid])
        shader = bs.field_from_glsl(pk, 0)
        rng = np.random.default_rng(1000)
        pts = _points(grid, rng, 30000, pad=0.01)
        assert np.max(np.abs(shader(pts) - bt.sample_packed(pk, 0, pts))) < 1e-9
        assert np.all(shader(pts) <= bracket(pts))

    def test_the_holes_survive_to_the_shader(self, bracket):
        grid = bg.build_brick_grid(bracket, (-0.005,) * 3,
                                   (0.158, 0.107, 0.012), resolution=96)
        shader = bs.field_from_glsl(bt.pack_brick_textures([grid]), 0)
        holes = np.array([[cx, 0.019050, 0.003175]
                          for cx in (0.019050, 0.057150, 0.095250, 0.133350)])
        solid = np.array([[0.038100, 0.019050, 0.003175],
                          [0.076200, 0.040000, 0.003175]])
        assert np.all(shader(holes) > 0.0)
        assert np.all(shader(solid) < 0.0)
