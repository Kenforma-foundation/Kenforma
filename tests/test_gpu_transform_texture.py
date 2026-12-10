"""
tests/test_gpu_transform_texture.py
===================================
Tests for ``kenforma.gpu.transform_texture`` — the packing half of R1
stage 1b's per-instance transform texture.

Why this is worth testing without a GPU
---------------------------------------
The transform this carries used to be three folded constants inside a
per-instance GLSL function. Moving it into a texture is what lets the
scene shader stop growing with the instance count, and it introduces the
same failure mode ``test_gpu_material_texture.py`` exists for: the packer
here and the ``texelFetch`` in the emitted shader are two halves of one
layout, and when they disagree the result is not an error. It is a part
drawn somewhere else — rotated by a transposed matrix, or wearing another
instance's shape — which renders perfectly well and is wrong.

So the layout is asserted from both ends: the round trip through
``unpack_transform``, and the emitted GLSL, which is generated from the
same constants and is checked against them rather than against a copy.

Nothing here needs a GL context.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.transform_texture import (
    NO_SHAPE,
    OFFSET_TEXEL,
    ROT_COL_TEXELS,
    SHAPE_INDEX_CHANNEL,
    TEXELS_PER_INSTANCE,
    pack_transforms,
    transform_fetch_glsl,
    unpack_transform,
)


def _rotation(angle, axis=2):
    """A real rotation, so a transpose is visible."""
    c, s = np.cos(angle), np.sin(angle)
    r = np.eye(3)
    i, j = [k for k in range(3) if k != axis]
    r[i, i] = c; r[i, j] = -s
    r[j, i] = s; r[j, j] = c
    return r


class TestTheRoundTrip:

    def test_shape_and_dtype(self):
        rows = pack_transforms([(np.eye(3), (0.0, 0.0, 0.0), 0)])
        assert rows.shape == (1, TEXELS_PER_INSTANCE, 4)
        assert rows.dtype == np.float32

    def test_a_rotation_survives(self):
        r = _rotation(0.7)
        rows = pack_transforms([(r, (1.0, 2.0, 3.0), 2)])
        got_r, got_t, got_k = unpack_transform(rows, 0)
        assert got_r == pytest.approx(r, abs=1e-6)
        assert got_t == pytest.approx([1.0, 2.0, 3.0], abs=1e-6)
        assert got_k == 2

    def test_the_rotation_is_stored_by_column(self):
        """The one that a transpose would pass if it were not asserted.

        ``mat3(c0, c1, c2)`` in GLSL takes *columns*, and the folded
        literals this replaces were emitted that way. A packer that wrote
        rows would produce an inverse rotation for every non-symmetric
        transform — geometry in a plausible wrong place, not an error.
        """
        r = _rotation(0.7)
        rows = pack_transforms([(r, (0.0, 0.0, 0.0), 0)])
        for col, texel in enumerate(ROT_COL_TEXELS):
            assert rows[0, texel, 0:3] == pytest.approx(r[:, col], abs=1e-6)
        assert not np.allclose(r, r.T)      # the test would be vacuous

    def test_rows_are_indexed_by_slot(self):
        a, b = _rotation(0.3), _rotation(1.1)
        rows = pack_transforms([(a, (1, 0, 0), 0), (b, (0, 1, 0), 1)])
        assert unpack_transform(rows, 0)[2] == 0
        assert unpack_transform(rows, 1)[2] == 1
        assert unpack_transform(rows, 1)[0] == pytest.approx(b, abs=1e-6)


class TestASlotWithNoPart:
    """A part-less instance shifts the slot numbering, which is how the
    BVH path once dispatched every leaf to the wrong part. The row for
    such a slot has to be inert rather than absent."""

    def test_it_packs_to_no_shape(self):
        rows = pack_transforms([(np.eye(3), (0, 0, 0), 0), None,
                                (np.eye(3), (0, 0, 0), 0)])
        assert rows.shape[0] == 3
        assert unpack_transform(rows, 1)[2] < 0
        assert rows[1, OFFSET_TEXEL, SHAPE_INDEX_CHANNEL] == \
            pytest.approx(NO_SHAPE)

    def test_the_slots_after_it_do_not_shift(self):
        r = _rotation(0.9)
        rows = pack_transforms([None, (r, (5.0, 0, 0), 3)])
        assert unpack_transform(rows, 1)[0] == pytest.approx(r, abs=1e-6)
        assert unpack_transform(rows, 1)[2] == 3

    def test_an_empty_list_still_makes_a_texture(self):
        # glTexImage2D wants at least one row; the same rule
        # pack_materials follows.
        assert pack_transforms([]).shape == (1, TEXELS_PER_INSTANCE, 4)


class TestPrecision:
    """The claim in the module docstring, bounded rather than asserted
    away: float32 texels are *more* accurate here than the ``%.6f``
    literals they replace, not less."""

    def test_float32_holds_a_rotation_to_better_than_the_literals(self):
        r = _rotation(0.61803398875)
        rows = pack_transforms([(r, (0.0762, 0.0508, 0.003175), 0)])
        got_r, got_t, _ = unpack_transform(rows, 0)
        # %.6f on a value in [-1, 1] rounds to 5e-7 in the worst case.
        assert np.abs(got_r - r).max() < 5e-7
        assert np.abs(got_t - [0.0762, 0.0508, 0.003175]).max() < 5e-7

    def test_a_shape_index_is_exact(self):
        # Integers are exact in float32 to 2**24; MAX_PICKABLE_INSTANCES
        # is 16 777 214, one under that, so a pickable id is exact.
        rows = pack_transforms([(np.eye(3), (0, 0, 0), 65533)])
        assert unpack_transform(rows, 0)[2] == 65533


class TestTheEmittedGlsl:
    """Generated from the constants above, so a channel that moves in
    Python moves in the shader. Asserted rather than trusted, the same
    way ``node_fetch_glsl``'s is."""

    def test_it_declares_the_sampler_it_is_given(self):
        assert 'uniform sampler2D uInstanceXf;' in transform_fetch_glsl()
        assert 'uniform sampler2D uOther;' in transform_fetch_glsl('uOther')

    def test_the_offset_texel_follows_the_constant(self):
        src = transform_fetch_glsl()
        assert f'_xf(inst, {OFFSET_TEXEL}).xyz' in src

    def test_the_rotation_columns_follow_the_constants(self):
        src = transform_fetch_glsl()
        for texel in ROT_COL_TEXELS:
            assert f'_xf(inst, {texel}).xyz' in src

    def test_the_shape_index_is_read_as_a_swizzle(self):
        # `.w` rather than `[3]`: subscripting is legal GLSL and outside
        # kenforma.gpu.glsl_eval's grammar, and running this shader on
        # the CPU is how the two dispatch modes get compared.
        src = transform_fetch_glsl()
        assert 'xyzw'[SHAPE_INDEX_CHANNEL] == 'w'
        assert '.w);' in src
        assert '[3]' not in src

    def test_every_line_stays_under_the_two_thousand_char_ceiling(self):
        # The limit `tests/test_gpu_bvh_texture.py` holds every emitted
        # line to, after a 21 KB constructor line was rejected by a real
        # driver. Nothing here is data, so this is slack — but it is the
        # rule, and a rule with an exception is not one.
        assert max(len(ln) for ln in transform_fetch_glsl().splitlines()) < 2000
