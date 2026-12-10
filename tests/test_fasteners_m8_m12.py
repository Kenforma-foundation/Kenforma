"""
tests/test_fasteners_m8_m12.py
==============================
M8 / M10 / M12 rows in the fastener catalogue (ISO 4762, ISO 7089,
ISO 7092), the ISO 7380 refusal above M6, a build of each new row at
its shortest and longest length, and counterbore seating at M10 / M12.

ISO 7380 stops at M6 on purpose: the ISO 7380-1 length ranges for
M8–M12 were not taken from a 7380-1 source, so those sizes raise.

Run with:
    pytest tests/test_fasteners_m8_m12.py -q
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.fasteners import CATALOG, SIZES, fastener_path
from kenforma.fasteners._data import (
    PREFERRED_LENGTHS,
    SIZES_BY_STANDARD,
    resolve,
)
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem


_NEW = ('M8', 'M10', 'M12')

# ISO 4762:2004 Table 1: d, dk max, k max, s nom, b ref, l range.
_ISO_4762 = {
    'M8':  (8.0, 13.0, 8.0, 6.0, 28.0, (12, 80)),
    'M10': (10.0, 16.0, 10.0, 8.0, 32.0, (16, 100)),
    'M12': (12.0, 18.0, 12.0, 10.0, 36.0, (20, 120)),
}
# ISO 888 preferred lengths, written out (not derived from the module).
_ISO_4762_LENGTHS = {
    'M8': (12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 80),
    'M10': (16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 80, 90,
            100),
    'M12': (20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 80, 90, 100,
            110, 120),
}
# ISO 7089:2000 / ISO 7092:2000 Table 1: d1, d2, h.
_ISO_7089 = {
    'M8': (8.4, 16.0, 1.6), 'M10': (10.5, 20.0, 2.0), 'M12': (13.0, 24.0, 2.5),
}
_ISO_7092 = {
    'M8': (8.4, 15.0, 1.6), 'M10': (10.5, 18.0, 1.6), 'M12': (13.0, 20.0, 2.0),
}


class TestRows:

    def test_sizes_and_per_standard_lists(self):
        assert SIZES[-3:] == _NEW
        for standard in ('ISO4762', 'ISO7089', 'ISO7092'):
            assert SIZES_BY_STANDARD[standard] == SIZES
            assert tuple(CATALOG[standard])[-3:] == _NEW
        assert SIZES_BY_STANDARD['ISO7380'] == (
            'M2', 'M2.5', 'M3', 'M4', 'M5', 'M6')
        for size in _NEW:
            assert size not in CATALOG['ISO7380']

    @pytest.mark.parametrize('size', _NEW)
    def test_iso_4762(self, size):
        row = CATALOG['ISO4762'][size]
        d, dk, k, s, b, (lo, hi) = _ISO_4762[size]
        assert (row['d'], row['dk'], row['k'], row['s'], row['b']) == (
            d, dk, k, s, b)
        assert row['lengths'] == _ISO_4762_LENGTHS[size]
        assert row['lengths'][0] == lo and row['lengths'][-1] == hi
        assert row['cited'] == 'ISO 4762:2004 Table 1'

    @pytest.mark.parametrize('size', _NEW)
    def test_iso_7089(self, size):
        row = CATALOG['ISO7089'][size]
        assert (row['d1'], row['d2'], row['h']) == _ISO_7089[size]
        assert row['cited'] == 'ISO 7089:2000 Table 1'

    @pytest.mark.parametrize('size', _NEW)
    def test_iso_7092(self, size):
        row = CATALOG['ISO7092'][size]
        assert (row['d1'], row['d2'], row['h']) == _ISO_7092[size]
        assert row['cited'] == 'ISO 7092:2000 Table 1'

    def test_m2_m6_rows_keep_their_lengths(self):
        # The extended ISO 888 series must not lengthen any old row.
        assert PREFERRED_LENGTHS[-7:] == (65, 70, 80, 90, 100, 110, 120)
        assert CATALOG['ISO4762']['M6']['lengths'][-1] == 60
        assert CATALOG['ISO7380']['M6']['lengths'][-1] == 60
        assert CATALOG['ISO4762']['M5']['lengths'][-1] == 50


class TestRefusals:

    @pytest.mark.parametrize('size', _NEW)
    def test_iso_7380_above_m6_raises(self, size):
        with pytest.raises(ValueError) as caught:
            resolve('ISO7380', size, 20)
        assert str(caught.value) == (
            f"Unknown size '{size}' for ISO7380. "
            "Valid values: M2, M2.5, M3, M4, M5, M6."
        )

    def test_iso_4762_m8_length_outside_range(self):
        with pytest.raises(ValueError) as caught:
            resolve('ISO4762', 'M8', 10)
        assert str(caught.value) == (
            "Unknown length 10 for ISO4762 M8. Valid values: "
            "12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 80."
        )

    def test_unknown_size_lists_all_nine(self):
        with pytest.raises(ValueError) as caught:
            resolve('ISO7089', 'M14')
        assert str(caught.value) == (
            "Unknown size 'M14' for ISO7089. "
            "Valid values: M2, M2.5, M3, M4, M5, M6, M8, M10, M12."
        )

    def test_lowercase_alias(self):
        assert resolve('iso 4762', 'm10', 50)['size'] == 'M10'


class TestCatalogueFilesBuild:

    @pytest.mark.parametrize('size', _NEW)
    @pytest.mark.parametrize('end', (0, -1))
    def test_iso_4762_shortest_and_longest(self, size, end):
        length = _ISO_4762_LENGTHS[size][end]
        result = KenformaRunner().run(
            str(fastener_path('ISO4762')),
            parameters={'size': size, 'length': length})
        assert result.success, result.errors
        part = result.part
        assert part.has_named_face('under_head')
        assert part.has_named_face('tip')
        assert 'axis' in part._datum_axes

    @pytest.mark.parametrize('standard', ('ISO7089', 'ISO7092'))
    @pytest.mark.parametrize('size', _NEW)
    def test_washers(self, standard, size):
        result = KenformaRunner().run(
            str(fastener_path(standard)), parameters={'size': size})
        assert result.success, result.errors
        assert result.part.has_named_face('bottom')
        assert result.part.has_named_face('top')

    @pytest.mark.occ
    def test_m10x50_volume_matches_analytic(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for solid volume')
        from kenforma.export.step import FeatureEvaluator
        result = KenformaRunner().run(
            str(fastener_path('ISO4762')),
            parameters={'size': 'M10', 'length': 50})
        assert result.success, result.errors
        shape, _ = FeatureEvaluator(result.part).evaluate()
        got = FeatureEvaluator._solid_volume(shape)
        expected = (math.pi * 8.0 ** 2 * 10.0) + (math.pi * 5.0 ** 2 * 50.0)
        assert got == pytest.approx(expected, rel=1e-3)


_PLATE = """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def plate_profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (60 * mm, 0 * mm),
        (60 * mm, 60 * mm),
        (0 * mm, 60 * mm),
    ], name='outline')
    return sk

part.extrude(plate_profile, depth=30 * mm, name='Slab')
top = part.offset_plane(part.XY_plane, offset=30 * mm)
part.hole(
    plane=top, center=(30 * mm, 30 * mm),
    kind='counterbore', size='SIZE', through=True, name='H1',
)
"""

# kenforma.hole_data.ISO_CBORE_MM: M10 17.5 x 10.6, M12 20.0 x 13.0.
_CBORE = {'M10': (17.5, 10.6), 'M12': (20.0, 13.0)}


def _plate(tmp_path, size):
    src = tmp_path / 'plate.kenforma'
    src.write_text(_PLATE.replace('SIZE', size), encoding='utf-8')
    asm = Assembly(name='jig', units=UnitSystem('mm', 'degree'),
                   base_path=tmp_path)
    plate = asm.insert('plate.kenforma', name='plate')
    plate.fixed()
    asm.mate_fixed(plate)
    return asm, plate


def _xy_mm(axis):
    return np.asarray(axis.point_world, float)[:2] * 1000.0


class TestSeating:

    def test_m10_screw_seats_on_counterbore_floor(self, tmp_path):
        asm, plate = _plate(tmp_path, 'M10')
        screw = asm.insert_fastener(
            'ISO4762', size='M10', length=50, hole=(plate, 'H1'),
            name='screw')
        result = asm.solve(backend='sparse')
        assert result.converged, result.message
        floor = (30.0 - _CBORE['M10'][1]) * 1e-3
        assert float(screw.face('under_head').point_world[2]) == (
            pytest.approx(floor, abs=1e-9))
        assert _xy_mm(screw.axis('axis')) == pytest.approx(
            (30.0, 30.0), abs=1e-6)

    @pytest.mark.parametrize('standard,d2', (('ISO7092', '18'),
                                             ('ISO7089', '20')))
    def test_m10_washers_wider_than_counterbore_refused(
            self, tmp_path, standard, d2):
        asm, plate = _plate(tmp_path, 'M10')
        with pytest.raises(ValueError) as caught:
            asm.insert_fastener(standard, size='M10', hole=(plate, 'H1'))
        assert str(caught.value) == (
            f'{standard} M10 washer outer diameter {d2} mm exceeds H1 '
            'counterbore diameter 17.5 mm.'
        )

    def test_m12_small_washer_then_screw(self, tmp_path):
        asm, plate = _plate(tmp_path, 'M12')
        washer = asm.insert_fastener(
            'ISO7092', size='M12', hole=(plate, 'H1'), name='washer')
        screw = asm.insert_fastener(
            'ISO4762', size='M12', length=40, hole=(plate, 'H1'),
            name='screw')
        result = asm.solve(backend='sparse')
        assert result.converged, result.message
        floor = (30.0 - _CBORE['M12'][1]) * 1e-3
        assert float(washer.face('bottom').point_world[2]) == (
            pytest.approx(floor, abs=1e-9))
        assert float(screw.face('under_head').point_world[2]) == (
            pytest.approx(floor + 2.0e-3, abs=1e-9))
