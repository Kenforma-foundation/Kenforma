"""
tests/test_part_hole.py
=======================
``Part.hole`` — one parametric hole with type / size / thread metadata.

Composes the existing helpers (``cut_extrude``, ``thread_hole``) rather
than inventing a new feature kind or a boolean. Pure Python: reads
feature params and the feature tree. No OpenCASCADE.

Run with:
    pytest tests/test_part_hole.py -v
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.hole_slot import (
    counterbore_slot_removed_volume_mm3,
    countersink_slot_removed_volume_mm3,
    slot_params_from_dump,
    slot_removed_volume_mm3,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, execute_kenforma_source, inch, mm


def _plate(thickness_mm: float = 10.0, name: str = 'plate') -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


def _top(part: Part, thickness_mm: float = 10.0):
    return part.offset_plane(part.XY_plane, offset=thickness_mm * mm)


class TestSimpleHole:

    def test_through_clearance_stamps_wizard_fields(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='simple', size='M8', through=True,
        )
        assert node.kind == 'cut_extrude'
        assert node.params['hole_kind'] == 'simple'
        assert node.params['hole_size'] == 'M8'
        assert node.params['hole_standard'] == 'ISO'
        assert node.params['hole_fit'] == 'medium'
        assert node.params['hole_through'] is True
        assert node.params['hole_blind'] is False
        assert node.params['hole_diameter_si'] == pytest.approx(0.009, abs=1e-6)
        assert node.params['hole_role'] == 'bore'
        assert node.params['thread_spec'] == 'M8'
        assert 'thread_hand' not in node.params

    def test_custom_diameter_skips_the_chart(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), kind='simple', size=8 * mm, through=True,
        )
        assert node.params['hole_standard'] == 'custom'
        assert node.params['hole_diameter_si'] == pytest.approx(0.008, abs=1e-6)
        assert 'thread_spec' not in node.params

    def test_blind_requires_depth(self):
        part = _plate()
        with pytest.raises(ValueError, match='requires depth'):
            part.hole(plane=_top(part), kind='simple', size='M6',
                      through=False)

    def test_blind_records_the_depth(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), kind='simple', size='M6',
            through=False, depth=6 * mm,
        )
        assert node.params['hole_blind'] is True
        assert node.params['hole_through'] is False
        assert node.params['hole_depth_si'] == pytest.approx(0.006, abs=1e-9)

    def test_through_explicit_depth_does_not_add_a_half_inch(self):
        """#1496: a 10 mm plate + through=True + depth=10 mm used to
        cut 22.7 mm. The modelled cut is 11 mm; the stamp stays 10."""
        from kenforma.constants import THROUGH_CLEARANCE_SI

        part = _plate()
        node = part.hole(
            plane=_top(part), kind='simple', size='M6',
            through=True, depth=10 * mm,
        )
        assert node.params['hole_depth_si'] == pytest.approx(0.010, abs=1e-9)
        assert node.params['depth_si'] == pytest.approx(
            0.010 + THROUGH_CLEARANCE_SI)
        assert node.params['depth_si'] < 0.016


class TestTappedHole:

    def test_reuses_thread_hole(self):
        part = _plate(20.0)
        node = part.hole(
            plane=_top(part, 20.0), kind='tapped', size='M8',
            through=False, depth=12 * mm,
        )
        assert node.params['hole_kind'] == 'tapped'
        assert node.params['hole_composed'] == 'thread_hole'
        assert node.params['thread_spec'] == 'M8'
        assert node.params['thread_hand'] == 'right'
        assert node.params['thread_major_si'] == pytest.approx(0.008, abs=1e-6)
        assert node.params['thread_blind'] is True

    def test_thread_override(self):
        part = _plate(20.0)
        node = part.hole(
            plane=_top(part, 20.0), kind='tapped', size='M8',
            thread='M8x1', through=False, depth=12 * mm,
        )
        assert node.params['thread_spec'] == 'M8x1'

    def test_left_stamps_thread_hand(self):
        part = _plate(20.0)
        node = part.hole(
            plane=_top(part, 20.0), kind='tapped', size='M8',
            through=False, depth=12 * mm, hand='left',
        )
        assert node.params['hole_kind'] == 'tapped'
        assert node.params['thread_spec'] == 'M8'
        assert node.params['thread_hand'] == 'left'

    def test_left_handed_flag(self):
        part = _plate(20.0)
        node = part.hole(
            plane=_top(part, 20.0), kind='tapped', size='M8',
            through=False, depth=12 * mm, left_handed=True,
        )
        assert node.params['thread_hand'] == 'left'

    def test_invalid_hand_refused(self):
        part = _plate(20.0)
        with pytest.raises(ValueError, match="Unknown thread hand"):
            part.hole(
                plane=_top(part, 20.0), kind='tapped', size='M8',
                through=False, depth=12 * mm, hand='reverse',
            )


class TestCounterboreAndCountersink:

    def test_counterbore_cuts_two_circles(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), kind='counterbore', size='M8', through=True,
        )
        assert node.params['hole_kind'] == 'counterbore'
        assert node.params['hole_counterbore_dia_si'] == pytest.approx(
            0.014, abs=1e-6)
        cb = [f for f in part._features
              if f.kind == 'cut_extrude' and f.params.get('hole_role') == 'counterbore']
        assert len(cb) == 1
        assert cb[0].params['hole_role'] == 'counterbore'

    def test_countersink_stamps_the_cone(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), kind='countersink', size='M8', through=True,
        )
        assert node.params['hole_kind'] == 'countersink'
        assert node.params['hole_countersink_angle_deg'] == 90.0
        assert node.params['hole_countersink_modelled'] is True
        assert node.params['hole_countersink_dia_si'] == pytest.approx(
            0.016, abs=1e-6)
        assert node.params['hole_countersink_depth_si'] == pytest.approx(
            0.0035, abs=1e-6)
        assert node.kind == 'cut_extrude'
        csk = [f for f in part._features
               if f.params.get('hole_role') == 'countersink']
        assert len(csk) == 1
        assert csk[0].kind == 'cut_extrude'
        assert csk[0].params['hole_countersink_modelled'] is True
        assert csk[0].params['hole_diameter_si'] == pytest.approx(
            0.009, abs=1e-6)
        assert 'thread_chamfer_skipped_reason' not in node.params


class TestRefusals:

    def test_unknown_kind(self):
        part = _plate()
        with pytest.raises(ValueError, match='Unknown hole kind'):
            part.hole(plane=_top(part), kind='wizard', size='M8', through=True)

    def test_custom_diameter_refused_on_tapped(self):
        part = _plate()
        with pytest.raises(ValueError, match='custom diameter'):
            part.hole(plane=_top(part), kind='tapped', size=8 * mm,
                      through=False, depth=8 * mm)

    def test_through_before_a_body_needs_depth(self):
        part = Part(name='empty', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())
        with pytest.raises(ValueError, match='needs depth'):
            part.hole(plane=part.XY_plane, kind='simple', size='M8',
                      through=True)

    def test_hand_refused_on_simple(self):
        part = _plate()
        with pytest.raises(ValueError, match="only valid for kind='tapped'"):
            part.hole(plane=_top(part), kind='simple', size='M8',
                      through=True, hand='left')

    def test_slot_requires_length(self):
        part = _plate()
        with pytest.raises(ValueError, match='requires length='):
            part.hole(plane=_top(part), kind='slot', size='M8',
                      through=True)

    def test_slot_length_must_be_positive(self):
        part = _plate()
        with pytest.raises(ValueError, match='greater than 0'):
            part.hole(plane=_top(part), kind='slot', size='M8',
                      through=True, length=0 * mm)
        with pytest.raises(ValueError, match='greater than 0'):
            part.hole(plane=_top(part), kind='slot', size='M8',
                      through=True, length=-4 * mm)

    def test_length_refused_on_simple(self):
        part = _plate()
        with pytest.raises(ValueError, match='only valid for slot kinds'):
            part.hole(plane=_top(part), kind='simple', size='M8',
                      through=True, length=12 * mm)

    def test_advanced_requires_stack(self):
        part = _plate()
        with pytest.raises(ValueError, match='requires stack='):
            part.hole(plane=_top(part), kind='advanced', size='M8',
                      through=True)

    def test_no_occ_refuses_slot(self, monkeypatch):
        import kenforma.geometry.hole_slot as hole_slot

        monkeypatch.setattr(hole_slot, 'occ_available', lambda: False)
        part = _plate()
        with pytest.raises(RuntimeError, match='pythonocc-core is required'):
            part.hole(plane=_top(part), kind='slot', size='M8',
                      through=True, length=12 * mm)


class TestTappedHoleKenformaRoundTrip:

    def test_left_hole_round_trips(self):
        source = '''\
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(name='p', units=units, material=Material.aluminum(),
            registry=ColorRegistry())

@part.sketch(part.XY_plane)
def disc(sk):
    o = sk.point(0*mm, 0*mm, name='o')
    sk.circle(o, 30*mm, name='c')
    return sk
part.extrude(disc, depth=20*mm, name='Slab')
top = part.offset_plane(part.XY_plane, offset=20*mm)
part.hole(plane=top, kind='tapped', size='M8', through=False,
          depth=12*mm, hand='left', name='Tap')
'''
        first = execute_kenforma_source(source)['part']
        again = execute_kenforma_source(source)['part']
        assert first._feature_index['Tap'].params['thread_hand'] == 'left'
        assert again._feature_index['Tap'].params['thread_hand'] == 'left'
        assert first._feature_index['Tap'].params['thread_spec'] == 'M8'
        assert first._feature_index['Tap'].params['hole_kind'] == 'tapped'


class TestFitSelectsTheClearance:

    def test_m8_coarse_and_half_normal_and_a_fit_that_can_fail(self):
        part = _plate()
        coarse = part.hole(
            plane=_top(part), kind='simple', size='M8',
            through=True, fit='coarse', name='Coarse')
        assert coarse.params['hole_diameter_si'] == pytest.approx(0.010, abs=1e-6)
        inch_part = Part(name='inch', units=UnitSystem('inch', 'degree'),
                         material=Material.aluminum(), registry=ColorRegistry())

        @inch_part.sketch(inch_part.XY_plane, name='disc')
        def disc(sk):
            centre = sk.point(0 * inch, 0 * inch, name='o')
            sk.circle(centre, 2 * inch, name='c')
            return sk

        inch_part.extrude(disc, depth=0.5 * inch, name='Slab')
        top = inch_part.offset_plane(inch_part.XY_plane, offset=0.5 * inch)
        normal = inch_part.hole(
            plane=top, kind='simple', size='1/2-13', through=True, name='Half')
        loose = inch_part.hole(
            plane=top, kind='simple', size='1/2-13', through=True,
            fit='loose', name='Loose',
            center=(1 * inch, 0 * inch))
        close = inch_part.hole(
            plane=top, kind='simple', size='#10-24', through=True,
            fit='close', name='Ten',
            center=(-1 * inch, 0 * inch))
        assert normal.params['hole_diameter_si'] == pytest.approx(
            0.562 * 0.0254, abs=1e-6)
        assert loose.params['hole_diameter_si'] == pytest.approx(
            0.609 * 0.0254, abs=1e-6)
        assert close.params['hole_diameter_si'] == pytest.approx(
            0.206 * 0.0254, abs=1e-6)

    def test_omitted_fit_names_and_hash_match_today(self):
        part = _plate()
        first = part.hole(plane=_top(part), kind='simple', size='M8',
                          through=True)
        second = part.hole(
            plane=_top(part), kind='simple', size='M8', through=True,
            fit='coarse', center=(10 * mm, 0 * mm))
        assert first.name == 'Hole_M81'
        assert second.name == 'Hole_M82'
        assert first.params['hole_fit'] == 'medium'
        assert 'fit' not in first.name and 'coarse' not in second.name
        alone = _plate()
        alone.hole(plane=_top(alone), kind='simple', size='M8', through=True)
        assert alone.geometry_hash == (
            'sha256:710b435b5eb4ebe8b7b5d48ee6ec777372f7d27a'
            '4a1412bc291799bee5224b6b'
        )
        quarter = Part(name='plate', units=UnitSystem('inch', 'degree'),
                       material=Material.aluminum(), registry=ColorRegistry())

        @quarter.sketch(quarter.XY_plane, name='disc')
        def disc(sk):
            centre = sk.point(0 * inch, 0 * inch, name='o')
            sk.circle(centre, 2 * inch, name='c')
            return sk

        quarter.extrude(disc, depth=0.5 * inch, name='Slab')
        top = quarter.offset_plane(quarter.XY_plane, offset=0.5 * inch)
        node = quarter.hole(plane=top, kind='simple', size='1/4-20',
                            through=True)
        assert node.params['hole_fit'] == 'normal'
        assert quarter.geometry_hash == (
            'sha256:b21bc9478187bbbcd97317fca21a91298946c354'
            '8ffed537ab3561f71e59f1d5'
        )

    def test_tapped_explicit_fit_raises_and_the_stamp_stays(self):
        part = _plate()
        with pytest.raises(ValueError, match='tapped'):
            part.hole(plane=_top(part), kind='tapped', size='M8',
                      through=True, fit='coarse')
        node = part.hole(plane=_top(part), kind='tapped', size='M8',
                         through=True)
        assert node.params['hole_fit'] == 'medium'

    def test_a_blank_fit_on_a_quantity_is_omitted(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), kind='simple', size=8 * mm, through=True,
            fit='',
        )
        assert node.params['hole_fit'] == 'custom'
        assert node.params['hole_diameter_si'] == pytest.approx(0.008, abs=1e-6)


class TestSlotAnalyticVolumes:

    def test_countersink_slot_is_the_frustum_stadium_not_a_prism(self):
        import math

        radius_large, radius_small = 8.0, 4.5
        height, length, thick = 3.5, 16.0, 10.0
        expected = (
            (math.pi / 3.0) * height * (
                radius_large ** 2
                + radius_large * radius_small
                + radius_small ** 2
            )
            + length * height * (radius_large + radius_small)
            + (math.pi * radius_small ** 2 + 2.0 * length * radius_small)
            * (thick - height)
        )
        got = countersink_slot_removed_volume_mm3(
            9.0, length, thick, 16.0, height)
        prism = counterbore_slot_removed_volume_mm3(
            9.0, length, thick, 16.0, height)
        assert got == pytest.approx(expected, rel=1e-12, abs=1e-9)
        assert got < prism
        assert slot_removed_volume_mm3(9.0, length, thick) == pytest.approx(
            (math.pi * 4.5 * 4.5 + length * 9.0) * thick)


class TestHoleDumpDefaults:

    def test_old_simple_dump_has_no_slot_keys(self):
        part = _plate()
        node = part.hole(plane=_top(part), kind='simple', size='M8',
                         through=True)
        dumped = node.to_dict()
        assert 'hole_slot_length_si' not in node.params
        assert 'hole_slot_length_si' not in dumped['params']
        loaded = slot_params_from_dump(dumped['params'])
        assert loaded['hole_slot_length_si'] is None
        assert loaded['hole_slot_angle_deg'] == 0.0
        assert loaded['hole_stack'] is None

    def test_missing_dump_keys_default(self):
        loaded = slot_params_from_dump({})
        assert loaded['hole_slot_length_si'] is None
        assert loaded['hole_slot_angle_deg'] == 0.0
        assert loaded['hole_stack'] is None
        assert slot_params_from_dump(None)['hole_slot_angle_deg'] == 0.0


# Base a053b938 hashes of one through hole on the inch plate below.
# Head hashes differ because hole_clearance_si (taps) or hole_fit
# (the close migration) changed. The M8 tap hash did not.
_BASE_TAP_HASH = {
    '#6-32': 'sha256:dcbe88522ade4689aac019c00809da86dd8cdfd3506ca7e29eeb32b930b8c245',
    '#8-32': 'sha256:5c950a1cf77c204adf3c086c4020710120c88f1dc318fbaf24330085f6ea7bf9',
    '#10-24': 'sha256:d3e6fdea4be6a7ddee4c36ba0ed6beb5d377a7c7a424aa6382f502048185feaa',
    '#10-32': 'sha256:b9da1fdc0bfab177c7356aa7dc67e87b218c9ab8e5b43dbd9f3d64155536819e',
    '1/2-13': 'sha256:38d9311dae8e065d33de594647ea0e193d85cb826dad91554dddeb7f4aac6628',
    '5/8-11': 'sha256:d739553e6c2920d499f4214391d43190000637063e1d2691a16348120c4f72d7',
    '3/4-10': 'sha256:532b03bae2d1e72e261cd7260ac3becb5344f1cb836587b44a07384365135a48',
    '7/8-9': 'sha256:807d17e27fbc0c33a51cace90b5a40a6ac27b58aad04f5643c0f54398a8f2b51',
    '1-8': 'sha256:b6bbc1ab8de38cfeac83d6635c76a1e0d3da2073844bda5bd5b4b41347313d77',
}
_HEAD_TAP_HASH = {
    '#6-32': 'sha256:ba5f2aa2200aa654bfb6e847dce0915757061f19ada432df3a99c6b5f8241d49',
    '#8-32': 'sha256:67bd1cc9625dd827be6baec4085b931cd259e8848a8bc3e187368effed0ef7e3',
    '#10-24': 'sha256:1eb583a6c04dcc4608af43251b49272a8e0d75f8aa3345c64bde9e017f6dc560',
    '#10-32': 'sha256:661046067b32b84c64da0f26ed3d8507ba28f015f80efcbafd2e1431795682e9',
    '1/2-13': 'sha256:e905f7c563c68b8921480540a0fc0afb233fda3c2f1d4a38830e45606d58a3dc',
    '5/8-11': 'sha256:6e41907d57a9ff4005301be0322b0a4c6f7bd2634c23d67d70d0097aa523ec59',
    '3/4-10': 'sha256:aabc296d4836733cf8ddb00310dac3dfc3bd4a25ccd114dd88f91fcd574e8161',
    '7/8-9': 'sha256:52b5e15d5dc348f0ceac76591bfb4afeec85d04ba1fb314476d94de7c0711e1c',
    '1-8': 'sha256:8a6a152176558d7343d797854cc24466d25e1843bac4d318ed123e6c23eeade5',
}
_NEW_CLEARANCE_IN = {
    '#6-32': 0.170, '#8-32': 0.196, '#10-24': 0.221, '#10-32': 0.221,
    '1/2-13': 0.562, '5/8-11': 0.688, '3/4-10': 0.812, '7/8-9': 0.938,
    '1-8': 1.094,
}
_BASE_DRILL_SI = {
    '#6-32': 0.0027318890625000003,
    '#8-32': 0.0033922890625000006,
    '#10-24': 0.0037949187500000005,
    '#10-32': 0.0040526890625,
    '1/2-13': 0.010796465384615385,
    '5/8-11': 0.01362536818181818,
    '3/4-10': 0.016575405,
    '7/8-9': 0.019475450000000002,
    '1-8': 0.02230675625,
}
_BASE_SIMPLE_HASH = {
    '1/2-13': 'sha256:3e4f6be9aa20819c5cf4ae0b4a49b9d680f9d51d8eb7c477f0cf8c5ee766f07a',
    '5/8-11': 'sha256:9e694c587401b7f0945c195a6fe2e3cc4dae73be5ccd0a57b5973abcfa87b27b',
    '3/4-10': 'sha256:db81fdd533dc973e227ba2aa2edd1527553bc585d7f557cb35529efd8dc224d0',
    '7/8-9': 'sha256:831e090f863ef3cae9f30e38f7cbdb4e17fdae8a53c6177182cf2313d298abd1',
}
_HEAD_CLOSE_HASH = {
    '1/2-13': 'sha256:36cf9a96a6920cb0ed4aadf7369f956be76abdde11a93c51ce769698dc5622dc',
    '5/8-11': 'sha256:8684c2dd93fe62e70735ae3b99e289bfe43436e7115f1db2cbfef756ee91fd79',
    '3/4-10': 'sha256:143e07f51e30f40012a1eb8e5736dd667895072b1dcc0667c8758851b956e2cd',
    '7/8-9': 'sha256:86fef944fb1f250d8530f109790fd6bae7d8919f735567e54d653065fb797a37',
}
_OLD_NORMAL_IN = {
    '1/2-13': 0.531, '5/8-11': 0.656, '3/4-10': 0.781, '7/8-9': 0.906,
}
_M8_TAP_HASH = (
    'sha256:eb80e24b5c22603a0dafbe84130fffeca0cdbfbd52d614d44b3597b7ae5981e7'
)  # re-pinned for ISO tap drill D-P


def _inch_plate() -> Part:
    part = Part(name='plate', units=UnitSystem('inch', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * inch, 0 * inch, name='o')
        sk.circle(centre, 2 * inch, name='c')
        return sk

    part.extrude(disc, depth=0.5 * inch, name='Slab')
    return part


def _inch_top(part: Part):
    return part.offset_plane(part.XY_plane, offset=0.5 * inch)


class TestHashMoves:

    def test_m8_tap_hash_is_the_dp_shop_drill(self):
        part = _plate()
        node = part.hole(plane=_top(part), kind='tapped', size='M8',
                         through=True, name='Tap')
        assert node.params['hole_diameter_si'] == pytest.approx(0.0068)
        assert node.params['hole_clearance_si'] == pytest.approx(0.009)
        assert part.geometry_hash == _M8_TAP_HASH

    def test_corrected_un_taps_keep_the_drill_and_move_the_hash(self):
        for size, clearance_in in _NEW_CLEARANCE_IN.items():
            part = _inch_plate()
            node = part.hole(
                plane=_inch_top(part), kind='tapped', size=size,
                through=True, name='Tap')
            assert node.params['hole_diameter_si'] == pytest.approx(
                _BASE_DRILL_SI[size], abs=1e-12)
            assert node.params['hole_clearance_si'] == pytest.approx(
                clearance_in * 0.0254, abs=1e-9)
            assert part.geometry_hash != _BASE_TAP_HASH[size]
            assert part.geometry_hash == _HEAD_TAP_HASH[size]
        ten = _inch_plate()
        node = ten.hole(
            plane=_inch_top(ten), kind='tapped', size='#10-24',
            through=True, name='Tap')
        assert node.params['hole_clearance_si'] == pytest.approx(
            0.221 * 0.0254, abs=1e-9)

    def test_close_migration_keeps_the_diameter_and_moves_the_hash(self):
        for size, old_in in _OLD_NORMAL_IN.items():
            part = _inch_plate()
            node = part.hole(
                plane=_inch_top(part), kind='simple', size=size,
                through=True, fit='close', name='Half')
            assert node.params['hole_fit'] == 'close'
            assert node.params['hole_diameter_si'] == pytest.approx(
                old_in * 0.0254, abs=1e-9)
            assert part.geometry_hash != _BASE_SIMPLE_HASH[size]
            assert part.geometry_hash == _HEAD_CLOSE_HASH[size]
