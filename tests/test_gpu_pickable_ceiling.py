"""
tests/test_gpu_pickable_ceiling.py
==================================
The 16-bit pick-id ceiling (MAX_PICKABLE_INSTANCES ≈ 65 534).

#610 / #612 / #623 packed the 1M-ladder tables past their 2-D
ceilings and named this as the next one. The pick pixel stays
RGBA8 — a 32-bit attachment would be a product call. Small scenes
keep the shipping 16-bit pack. Past 65 535 instances the same
pixel carries 24 bits (green is the high byte) so N ≫ 65k can be
addressed. The new ceiling is 16 777 214, one under the float32-
exact 2²⁴ the tiled tables already refuse at.

Cloud-tier: no card, no paint, no invented laptop fps.
"""

from __future__ import annotations

import inspect

import pytest

from kenforma.gpu.face_pick import (
    DEPTH_FULL_SCALE_WIDE, MAX_PICKABLE_INSTANCES,
    MISS_ID, MISS_ID_WIDE, PICK_ID_BITS_SMALL, PICK_ID_BITS_WIDE,
    PICK_ID_SMALL_COUNT, PICK_ID_SMALL_MAX, decode_instance_id,
    decode_pick_pixel, encode_depth, encode_instance_id, encode_pick_pixel,
    instance_ids_from_rgba, miss_id_for_bits, needs_wide_pick_id,
    pick_id_bits_for_count, unique_pick_hits,
)
from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
from kenforma.ui.gl.viewport import KenformaGLViewport


class TestTheCeilings:
    def test_the_sixteen_bit_pack_still_stops_at_65534(self):
        assert PICK_ID_SMALL_MAX == 65534
        assert PICK_ID_SMALL_COUNT == 65535
        assert MISS_ID == 65535
        assert KenformaGLViewport.PICK_ID_SMALL_MAX == PICK_ID_SMALL_MAX

    def test_the_new_ceiling_is_one_under_float32_exact(self):
        assert MAX_PICKABLE_INSTANCES == (1 << 24) - 2
        assert MAX_PICKABLE_INSTANCES == 16_777_214
        assert MISS_ID_WIDE == (1 << 24) - 1
        assert KenformaGLViewport.MAX_PICKABLE_INSTANCES == MAX_PICKABLE_INSTANCES

    def test_one_million_fits_and_the_last_16bit_index_still_does(self):
        assert not needs_wide_pick_id(13)
        assert not needs_wide_pick_id(PICK_ID_SMALL_COUNT)
        assert needs_wide_pick_id(PICK_ID_SMALL_COUNT + 1)
        assert needs_wide_pick_id(1_000_000)
        assert 1_000_000 <= MAX_PICKABLE_INSTANCES

    def test_the_switch_is_the_count_not_the_last_small_index(self):
        """65 535 instances: last index 65 534, still 16-bit.
        65 536 instances: index 65 535 would wear the miss."""
        assert pick_id_bits_for_count(PICK_ID_SMALL_COUNT) == PICK_ID_BITS_SMALL
        assert pick_id_bits_for_count(PICK_ID_SMALL_COUNT + 1) == PICK_ID_BITS_WIDE
        assert pick_id_bits_for_count(1_000_000) == PICK_ID_BITS_WIDE


class TestOverflowRefuses:
    def test_the_sixteen_bit_encoder_refuses_the_miss_and_past_it(self):
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(MISS_ID)
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(70_000)
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(1_000_000)

    def test_the_wide_encoder_names_ids_the_sixteen_bit_path_refused(self):
        for want in (65_535, 70_000, 1_000_000, MAX_PICKABLE_INSTANCES):
            r, g, a = encode_instance_id(want, bits=24)
            assert decode_instance_id((r, g, 0x40, a), bits=24) == want

    def test_past_the_wide_ceiling_refuses(self):
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(MAX_PICKABLE_INSTANCES + 1, bits=24)
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(MISS_ID_WIDE, bits=24)
        with pytest.raises(ValueError, match='exceeds'):
            pick_id_bits_for_count(MAX_PICKABLE_INSTANCES + 2)

    def test_a_count_at_the_ceiling_is_the_last_usable_index_plus_one(self):
        assert pick_id_bits_for_count(MAX_PICKABLE_INSTANCES + 1) == 24


class TestTheSixteenBitPathIsUnchanged:
    @pytest.mark.parametrize('want', [0, 1, 7, 254, 255, 256, 999, 1000,
                                      4095, 65533, 65534])
    def test_the_round_trip(self, want):
        r, a = encode_instance_id(want)
        assert decode_instance_id((r, 0x11, 0x22, a)) == want

    def test_red_is_the_low_byte_and_alpha_the_high(self):
        assert encode_instance_id(0x1234) == (0x34, 0x12)

    def test_the_miss_id_is_reserved(self):
        assert decode_instance_id((255, 0, 0, 255)) == MISS_ID
        idx, dist, why = decode_pick_pixel((255, 0x40, 0, 255), 1.0)
        assert idx == -1 and dist is None and why

    def test_instance_255_is_still_not_a_miss(self):
        r, a = encode_instance_id(255)
        assert (r, a) == (255, 0)
        idx, _, _ = decode_pick_pixel((r, 0x40, 0x00, a), 1.0)
        assert idx == 255

    def test_the_shader_still_writes_the_shipping_sixteen_bit_pack(self):
        assert 'vec4(id_lo / 255.0, hi / 255.0, lo / 255.0,' in _FRAG_TEMPLATE
        assert 'id_hi / 255.0);' in _FRAG_TEMPLATE
        assert 'vec4(1.0, 0.0, 0.0, 1.0);  // miss sentinel' in _FRAG_TEMPLATE
        assert 'uNumInstances > 65535' in _FRAG_TEMPLATE


class TestTheTwentyFourBitPack:
    def test_red_is_low_alpha_mid_green_high(self):
        assert encode_instance_id(0x123456, bits=24) == (0x56, 0x12, 0x34)

    def test_a_million_round_trips(self):
        pix = encode_pick_pixel(1_000_000, 0.5, 1.0, bits=24)
        idx, dist, why = decode_pick_pixel(pix, 1.0, bits=24)
        assert idx == 1_000_000
        assert why is None
        assert dist == pytest.approx(0.5, abs=1.0 / DEPTH_FULL_SCALE_WIDE)

    def test_the_first_wide_id_is_the_old_miss(self):
        """Index 65 535 is a real instance once the pack is 24-bit."""
        r, g, a = encode_instance_id(65_535, bits=24)
        assert decode_instance_id((r, g, 0x20, a), bits=24) == 65_535
        assert decode_instance_id((r, g, 0x20, a), bits=16) == 65_535

    def test_the_wide_miss_is_all_id_bytes_set(self):
        assert miss_id_for_bits(24) == MISS_ID_WIDE
        idx, dist, why = decode_pick_pixel((255, 255, 0, 255), 1.0, bits=24)
        assert idx == -1 and dist is None and why

    def test_the_sixteen_bit_miss_is_not_a_wide_miss(self):
        """(255, 0, 0, 255) is id 65 535 on the 24-bit path."""
        idx, _, why = decode_pick_pixel((255, 0, 0, 255), 1.0, bits=24)
        assert idx == 65_535
        assert why == 'no depth was written for this pixel'

    def test_depth_lives_in_blue_only(self):
        (b,) = encode_depth(0.25, 1.0, bits=24)
        r, g, a = encode_instance_id(70_000, bits=24)
        idx, dist, why = decode_pick_pixel((r, g, b, a), 1.0, bits=24)
        assert idx == 70_000
        assert why is None
        assert dist == pytest.approx(0.25, abs=1.0 / DEPTH_FULL_SCALE_WIDE)

    def test_a_saturated_wide_depth_refuses(self):
        r, g, a = encode_instance_id(70_000, bits=24)
        _, dist, why = decode_pick_pixel((r, g, 255, a), 1.0, bits=24)
        assert dist is None
        assert 'beyond' in why

    def test_the_shader_writes_the_24bit_pack_behind_the_count(self):
        assert 'id_lo24' in _FRAG_TEMPLATE
        assert 'id_hi24' in _FRAG_TEMPLATE
        assert 'id_mid24' in _FRAG_TEMPLATE
        assert 'vec4(1.0, 1.0, 0.0, 1.0);  // 24-bit miss' in _FRAG_TEMPLATE
        assert '* 255.0 + 0.5)' in _FRAG_TEMPLATE

    def test_box_select_skips_the_wide_miss(self):
        r, g, a = encode_instance_id(70_000, bits=24)
        miss = (255, 255, 0, 255)
        pixels = [(r, g, 0x10, a), miss]
        assert instance_ids_from_rgba(pixels, bits=24) == frozenset({70_000})

    def test_unique_hits_use_the_8bit_depth_code(self):
        pix = encode_pick_pixel(70_000, 0.5, 1.0, bits=24)
        hits = unique_pick_hits([pix, pix], 1.0, bits=24)
        assert len(hits) == 1
        assert hits[0][0] == 70_000


class TestTheViewportReadsTheCount:
    def test_pick_at_asks_the_count_for_the_width(self):
        src = inspect.getsource(KenformaGLViewport.pick_at)
        assert 'pick_id_bits_for_count' in src
        assert 'decode_instance_id' in src

    def test_pick_face_at_and_box_select_share_the_width(self):
        face = inspect.getsource(KenformaGLViewport.pick_face_at)
        box = inspect.getsource(KenformaGLViewport._pick_visible_for_box)
        sets = inspect.getsource(KenformaGLViewport._visible_sets)
        faces = inspect.getsource(KenformaGLViewport._faces_from_pick_rect)
        assert 'pick_id_bits_for_count' in face
        assert '_visible_sets' in box
        assert 'pick_id_bits_for_count' in sets
        assert 'pick_id_bits_for_count' in faces
        assert 'bits=bits' in face
        assert 'bits=bits' in sets
        assert 'bits=bits' in faces

    def test_the_class_ceiling_matches_the_encoder(self):
        assert (KenformaGLViewport.MAX_PICKABLE_INSTANCES
                == MAX_PICKABLE_INSTANCES)
        assert KenformaGLViewport.PICK_ID_SMALL_MAX == PICK_ID_SMALL_MAX
