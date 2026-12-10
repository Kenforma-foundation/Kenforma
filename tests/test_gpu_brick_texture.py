"""
tests/test_gpu_brick_texture.py
===============================
R1 stage 3c's CPU half: a scene's brick grids packed into the three
textures the shader will read.

The one question worth asking of a packing
-------------------------------------------
Does a fetch find what was put there? Every other property of stage 3 is
already established — `brick_grid` proves the reconstruction is a lower
bound, `glsl_eval` proves the field is the one the tracer marches — and
all of it is undone by an addressing mistake that puts part 2's bricks
where part 1's should be, or transposes an axis. That failure renders as
the wrong shape in the right place, which reads as a modelling bug.

So the central test is an equality: :func:`brick_texture.sample_packed`,
which reads only what a shader can read, must agree with
:func:`brick_grid.sample`, which reads the grid it was built from. Where
those two disagree, the packing is wrong, and nothing else catches it
without a GPU.

The second group is the guarantee surviving the texture format. Textures
are float32 and a grid's origin is float64, so packing perturbs the
addressing by a few nanometres — enough to turn "never oversteps" into
"almost never oversteps" if nothing is done about it. Something is: the
packer subtracts a bound on that error. These tests assert the strict
inequality that buys, and that the margin is not merely large enough by
accident.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu import brick_grid as bg
from kenforma.gpu import brick_texture as bt
from kenforma.gpu.sdf import sdf_box, sdf_sphere, sdf_subtract

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sphere(r=0.04):
    return lambda p: sdf_sphere(np.asarray(p, np.float64), r)


def _box(half=(0.05, 0.03, 0.02)):
    h = np.asarray(half, np.float64)
    return lambda p: sdf_box(np.asarray(p, np.float64), h)


def _shell(outer=0.05, inner=0.035):
    return lambda p: sdf_subtract(sdf_sphere(np.asarray(p, np.float64), outer),
                                  sdf_sphere(np.asarray(p, np.float64), inner))


SCENE = [
    (_sphere(), (-0.05,) * 3, (0.05,) * 3),
    (_box(), (-0.06, -0.04, -0.03), (0.06, 0.04, 0.03)),
    (_shell(), (-0.06,) * 3, (0.06,) * 3),
]


@pytest.fixture(scope='module')
def scene():
    grids = [bg.build_brick_grid(f, lo, hi, resolution=40)
             for f, lo, hi in SCENE]
    return grids, bt.pack_brick_textures(grids)


def _points(grid, rng, n, pad=0.0):
    lo = grid.bbox_min - pad
    hi = grid.bbox_max + pad
    return lo + rng.random((n, 3)) * (hi - lo)


# ── the central question ─────────────────────────────────────────────────────

class TestAFetchFindsWhatWasPackedThere:

    @pytest.mark.parametrize('part', [0, 1, 2])
    def test_the_packed_field_matches_the_grid_it_came_from(self, scene, part):
        grids, packed = scene
        rng = np.random.default_rng(100 + part)
        pts = _points(grids[part], rng, 60000)
        direct = bg.sample(grids[part], pts)
        through_textures = bt.sample_packed(packed, part, pts)
        # Not exact: the parameter texture is float32 and the grid's
        # origin is float64. The bound on that is the packer's own
        # margin, and this asserts the difference stays inside a small
        # multiple of it rather than merely being "small".
        margin = bt._pack_margin(grids[part])
        assert np.max(np.abs(direct - through_textures)) < 4 * margin

    @pytest.mark.parametrize('part', [0, 1, 2])
    def test_it_matches_outside_the_grid_too(self, scene, part):
        grids, packed = scene
        rng = np.random.default_rng(200 + part)
        pts = _points(grids[part], rng, 20000, pad=0.05)
        outside = np.linalg.norm(
            pts - np.clip(pts, grids[part].bbox_min, grids[part].bbox_max),
            axis=-1) > 0
        assert outside.sum() > 2000
        margin = bt._pack_margin(grids[part])
        assert np.max(np.abs(bg.sample(grids[part], pts[outside])
                             - bt.sample_packed(packed, part, pts[outside]))
                      ) < 4 * margin

    def test_the_parts_do_not_read_each_others_bricks(self, scene):
        """The addressing mistake with the least obvious symptom. Part 1
        reading part 0's slots renders a coherent shape in the right
        place — the wrong one — and no bound is violated, so nothing
        below this test would notice."""
        grids, packed = scene
        rng = np.random.default_rng(300)
        for part, (field, _lo, _hi) in enumerate(SCENE):
            pts = _points(grids[part], rng, 20000)
            mine = bt.sample_packed(packed, part, pts)
            for other in range(len(SCENE)):
                if other == part:
                    continue
                theirs = bt.sample_packed(packed, other, pts)
                assert not np.allclose(mine, theirs, atol=1e-4), (
                    f'part {part} and {other} return the same field')
            # And it is its own field, checked where the grid promises
            # accuracy: inside the surface band. Outside it the bound is
            # deliberately loose and says nothing about the shape.
            true = field(pts)
            near = np.abs(true) <= grids[part].surface_band_m()
            assert near.sum() > 200
            assert np.max(np.abs(mine[near] - true[near])) \
                < grids[part].max_error_m()

    def test_the_axes_are_not_transposed(self, scene):
        """A grid whose x and z were swapped at upload would still be a
        valid field of the *transposed* part. The box is 0.05 x 0.03 x
        0.02, so a swap moves its faces, and asking on each axis catches
        it where a symmetric test shape never could."""
        grids, packed = scene
        half = np.array([0.05, 0.03, 0.02])
        for axis in range(3):
            probe = np.zeros((2, 3))
            probe[0, axis] = half[axis] * 0.5      # inside
            probe[1, axis] = half[axis] * 1.5      # outside
            got = bt.sample_packed(packed, 1, probe)
            assert got[0] < 0.0, f'axis {axis}: inside read as outside'
            assert got[1] > 0.0, f'axis {axis}: outside read as inside'


# ── the guarantee, across the texture boundary ───────────────────────────────

class TestTheLowerBoundSurvivesFloat32:

    @pytest.mark.parametrize('part', [0, 1, 2])
    def test_the_packed_field_never_oversteps(self, scene, part):
        grids, packed = scene
        field = SCENE[part][0]
        rng = np.random.default_rng(400 + part)
        pts = _points(grids[part], rng, 150000, pad=0.05)
        assert np.all(bt.sample_packed(packed, part, pts) <= field(pts))

    def test_the_margin_is_derived_from_the_values_not_chosen(self):
        """A margin that happened to be big enough for these shapes would
        stop being big enough for a part modelled a metre from the
        origin, where float32's absolute precision is a hundred times
        coarser. It scales with the origin, so it does not."""
        near = bt.pack_margin(np.array([0.05, 0.05, 0.05]), 1e-3, (64, 64, 64))
        far = bt.pack_margin(np.array([5.0, 5.0, 5.0]), 1e-3, (64, 64, 64))
        assert far > 50 * near

    def test_the_margin_is_negligible_beside_the_grids_own_error(self):
        """It must be big enough to matter to the guarantee and small
        enough not to matter to the picture. Nine orders apart."""
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=40)
        assert bt._pack_margin(grid) < 1e-4 * grid.max_error_m()

    def test_the_shader_can_recompute_it_from_the_parameter_texture(self,
                                                                    scene):
        """It is derived from origin, voxel size and cell count rather
        than stored, so there is no fourth texel to fall out of step with
        the first three. This asserts the values a fetch has are enough
        to reproduce it."""
        grids, packed = scene
        for part, grid in enumerate(grids):
            cfg = bt.unpack_part_params(packed.params, part)
            cells = np.asarray(cfg['brick_dims']) * cfg['brick_edge']
            from_texture = bt.pack_margin(cfg['origin'], cfg['voxel_m'], cells)
            assert from_texture == pytest.approx(bt._pack_margin(grid),
                                                 rel=1e-5)


# ── layout and capacity ──────────────────────────────────────────────────────

class TestTheLayout:

    def test_the_parameter_texel_layout_is_what_it_says(self, scene):
        grids, packed = scene
        assert packed.params.shape == (3, bt.PARAM_TEXELS, 4)
        for part, grid in enumerate(grids):
            cfg = bt.unpack_part_params(packed.params, part)
            assert np.allclose(cfg['origin'], grid.origin, atol=1e-6)
            assert cfg['voxel_m'] == pytest.approx(grid.voxel_m, rel=1e-6)
            assert cfg['brick_dims'] == grid.brick_dims
            assert cfg['brick_edge'] == grid.brick_edge

    def test_the_z_offsets_partition_the_index_texture(self, scene):
        """Overlapping offsets would have one part's bricks silently
        overwrite another's — the same failure as sharing slots, one
        level up."""
        grids, packed = scene
        offsets = [bt.unpack_part_params(packed.params, i)['z_offset']
                   for i in range(len(grids))]
        assert offsets[0] == 0
        for i in range(1, len(grids)):
            assert offsets[i] == offsets[i - 1] + grids[i - 1].brick_dims[2]
        assert (offsets[-1] + grids[-1].brick_dims[2]
                == packed.index.shape[0])

    def test_slot_indices_are_unique_across_parts(self, scene):
        _grids, packed = scene
        used = packed.index[..., 0]
        used = used[used >= 0].astype(np.int64)
        assert len(used) == len(np.unique(used))

    def test_an_empty_brick_is_marked_and_carries_its_centre(self, scene):
        grids, packed = scene
        cfg = bt.unpack_part_params(packed.params, 0)
        grid = grids[0]
        empties = np.argwhere(grid.indirection < 0)
        assert len(empties) > 0
        for bx, by, bz in empties[:20]:
            texel = packed.index[cfg['z_offset'] + bz, by, bx]
            assert texel[0] == bt.EMPTY_SLOT
            # The centre bound is the grid's, less the packing margin.
            assert texel[1] <= float(grid.centre_d[bx, by, bz]) + 1e-9

    def test_the_atlas_stays_within_the_guaranteed_texture_size(self, scene):
        _grids, packed = scene
        assert max(packed.plan['atlas_voxels']) <= bt.MAX_ATLAS_EDGE

    def test_the_atlas_is_roughly_cubic_rather_than_a_strip(self):
        """A strip of 21 952 slots would need an axis of 197 568 voxels,
        which no driver allows. The arrangement has to spread."""
        plan = bt.plan_atlas([bg.build_brick_grid(_sphere(), (-0.05,) * 3,
                                                  (0.05,) * 3,
                                                  resolution=64)])
        sx, sy, sz = plan['atlas_slots']
        assert max(sx, sy, sz) <= 3 * min(sx, sy, sz)


class TestCapacityIsReportedAndNeverTruncated:
    """A truncated atlas renders parts as empty space, which reads as a
    modelling bug and sends someone to the wrong file for a day."""

    def test_a_scene_that_does_not_fit_is_refused(self):
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        with pytest.raises(ValueError, match='exceed'):
            bt.pack_brick_textures([grid] * 4, max_edge=18)

    def test_the_plan_says_by_how_much(self):
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=32)
        plan = bt.plan_atlas([grid] * 4, max_edge=18)
        assert not plan['fits']
        assert plan['overflow_slots'] > 0

    def test_the_ceiling_is_distinct_parts_and_not_instances(self):
        """The claim stage 3 rests on, as a number. One grid serves any
        number of instances, so what the atlas holds is parts."""
        grid = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                   resolution=111)
        per_axis = bt.MAX_ATLAS_EDGE // (grid.brick_edge + 1)
        capacity = per_axis ** 3
        parts = capacity // grid.n_stored
        assert 15 <= parts <= 40, parts     # ~25 at the mid band's top

    def test_grids_must_agree_on_the_brick_edge(self):
        """One slot size for the whole atlas. Mixed edges would need a
        slot size per part, and the fetch would have to read it before it
        could address anything."""
        a = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                resolution=32)
        b = bg.build_brick_grid(_sphere(), (-0.05,) * 3, (0.05,) * 3,
                                resolution=32, brick_edge=4)
        with pytest.raises(ValueError, match='brick_edge'):
            bt.pack_brick_textures([a, b])

    def test_an_empty_scene_packs_to_something_uploadable(self):
        packed = bt.pack_brick_textures([])
        assert packed.atlas.size and packed.index.size and packed.params.size


# ── the joint test: a real part, through both halves ─────────────────────────

class TestARealPartSurvivesTheWholePipeline:
    """Stage 3b's evaluator supplies the field, 3a grids it, 3c packs it.
    Each half is tested on its own; this is the one place all three run
    against a part someone actually modelled, which is where a mismatch
    in conventions between them would show.
    """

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

    def test_the_bound_holds_through_the_textures(self, bracket):
        grid = bg.build_brick_grid(bracket, (-0.005,) * 3,
                                   (0.158, 0.107, 0.012), resolution=48)
        packed = bt.pack_brick_textures([grid])
        rng = np.random.default_rng(500)
        pts = _points(grid, rng, 60000, pad=0.01)
        assert np.all(bt.sample_packed(packed, 0, pts) <= bracket(pts))

    def test_the_holes_are_still_holes(self, bracket):
        """A bracket cached without its four counterbores is a plausible
        picture of the wrong part. The centres are 19.05 mm apart in x at
        y = 19.05 mm, and each is 9.5 mm across."""
        grid = bg.build_brick_grid(bracket, (-0.005,) * 3,
                                   (0.158, 0.107, 0.012), resolution=96)
        packed = bt.pack_brick_textures([grid])
        centres = np.array([[cx, 0.019050, 0.003175]
                            for cx in (0.019050, 0.057150,
                                       0.095250, 0.133350)])
        assert np.all(bt.sample_packed(packed, 0, centres) > 0.0), \
            'a hole centre reads as solid'
        solid = np.array([[0.038100, 0.019050, 0.003175],
                          [0.076200, 0.040000, 0.003175]])
        assert np.all(bt.sample_packed(packed, 0, solid) < 0.0), \
            'solid material reads as empty'

    def test_build_scene_grids_sizes_each_part_for_its_own_screen_size(
            self, bracket):
        grids, plan = bt.build_scene_grids(
            [bracket, bracket], [((-0.005,) * 3, (0.158, 0.107, 0.012))] * 2,
            [bg.MID_TIER_MIN_RADIUS_PX, bg.MID_TIER_MAX_RADIUS_PX])
        assert grids[1].voxel_m < grids[0].voxel_m
        assert grids[1].n_stored > grids[0].n_stored
        assert plan['n_parts'] == 2
