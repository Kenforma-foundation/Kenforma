"""
tests/test_fasteners_catalog.py
==============================
ISO fastener catalogue rows vs the cited standards, and a build of
every catalogue file at one length per size.

The volume check for M3×10 ISO 4762 is analytic (two cylinders:
head dk×k plus shank d×L) at relative 1e-3 and needs pythonocc-core.

Run with:
    pytest tests/test_fasteners_catalog.py -q -m "not display"
"""

from __future__ import annotations

import math

import pytest

from kenforma.fasteners import CATALOG, SIZES, STANDARDS, fastener_path
from kenforma.fasteners._data import (
    SCREW_STANDARDS,
    SIZES_BY_STANDARD,
    WASHER_STANDARDS,
)
from kenforma.runner import KenformaRunner


# ISO 4762:2004 Table 1 — dk max, k max, s nom, b ref. Millimetres.
_ISO_4762_TABLE1 = {
    'M2':   (3.8, 2.0, 1.5, 16.0),
    'M2.5': (4.5, 2.5, 2.0, 17.0),
    'M3':   (5.5, 3.0, 2.5, 18.0),
    'M4':   (7.0, 4.0, 3.0, 20.0),
    'M5':   (8.5, 5.0, 4.0, 22.0),
    'M6':   (10.0, 6.0, 5.0, 24.0),
}

# ISO 7380-1:2011 Table 1 dk max / k max. M2 / M2.5: Bossard BN 8699.
_ISO_7380_DK_K = {
    'M2':   (3.5, 1.3),
    'M2.5': (4.7, 1.5),
    'M3':   (5.70, 1.65),
    'M4':   (7.60, 2.20),
    'M5':   (9.50, 2.75),
    'M6':   (10.50, 3.30),
}

# ISO 7089:2000 Table 1 — d1 nom (min), d2 nom (max), h nom.
_ISO_7089_TABLE1 = {
    'M2':   (2.2, 5.0, 0.3),
    'M2.5': (2.7, 6.0, 0.5),
    'M3':   (3.2, 7.0, 0.5),
    'M4':   (4.3, 9.0, 0.8),
    'M5':   (5.3, 10.0, 1.0),
    'M6':   (6.4, 12.0, 1.6),
}

# ISO 7092:2000 Table 1 — d1 nom (min), d2 nom (max), h nom.
_ISO_7092_TABLE1 = {
    'M2':   (2.2, 4.5, 0.3),
    'M2.5': (2.7, 5.0, 0.5),
    'M3':   (3.2, 6.0, 0.5),
    'M4':   (4.3, 8.0, 0.5),
    'M5':   (5.3, 9.0, 1.0),
    'M6':   (6.4, 11.0, 1.6),
}

_ONE_LENGTH = 10

# The M2–M6 rows pinned here; M8–M12 are pinned in
# tests/test_fasteners_m8_m12.py.
_M2_M6 = ('M2', 'M2.5', 'M3', 'M4', 'M5', 'M6')


class TestCatalogRowsMatchTheStandards:

    def test_every_size_is_in_every_standard(self):
        assert STANDARDS == ('ISO4762', 'ISO7380', 'ISO7089', 'ISO7092')
        assert SIZES == _M2_M6 + ('M8', 'M10', 'M12')
        for standard in STANDARDS:
            assert tuple(CATALOG[standard]) == SIZES_BY_STANDARD[standard]

    @pytest.mark.parametrize('size', _M2_M6)
    def test_iso_4762_dk_k_s_b(self, size):
        row = CATALOG['ISO4762'][size]
        dk, k, s, b = _ISO_4762_TABLE1[size]
        assert row['dk'] == dk
        assert row['k'] == k
        assert row['s'] == s
        assert row['b'] == b
        assert row['d'] == float(size[1:])
        assert row['cited'] == 'ISO 4762:2004 Table 1'
        assert _ONE_LENGTH in row['lengths']

    @pytest.mark.parametrize('size', _M2_M6)
    def test_iso_7380_dk_k(self, size):
        row = CATALOG['ISO7380'][size]
        dk, k = _ISO_7380_DK_K[size]
        assert row['dk'] == dk
        assert row['k'] == k
        assert row['d'] == float(size[1:])
        assert _ONE_LENGTH in row['lengths']
        if size in ('M2', 'M2.5'):
            assert 'not in ISO 7380-1:2011' in row['cited']
        else:
            assert row['cited'] == 'ISO 7380-1:2011 Table 1'

    @pytest.mark.parametrize('size', _M2_M6)
    def test_iso_7089_d1_d2_h(self, size):
        row = CATALOG['ISO7089'][size]
        d1, d2, h = _ISO_7089_TABLE1[size]
        assert row['d1'] == d1
        assert row['d2'] == d2
        assert row['h'] == h
        assert row['cited'] == 'ISO 7089:2000 Table 1'

    @pytest.mark.parametrize('size', _M2_M6)
    def test_iso_7092_d1_d2_h(self, size):
        row = CATALOG['ISO7092'][size]
        d1, d2, h = _ISO_7092_TABLE1[size]
        assert row['d1'] == d1
        assert row['d2'] == d2
        assert row['h'] == h
        assert row['cited'] == 'ISO 7092:2000 Table 1'


class TestCatalogueFilesBuild:

    @pytest.mark.parametrize('standard', STANDARDS)
    @pytest.mark.parametrize('size', _M2_M6)
    def test_every_size_at_one_length(self, standard, size):
        params = {'size': size}
        if standard in SCREW_STANDARDS:
            params['length'] = _ONE_LENGTH
        result = KenformaRunner().run(
            str(fastener_path(standard)), parameters=params)
        assert result.success, result.errors
        part = result.part
        assert part is not None
        assert 'axis' in part._datum_axes
        if standard in SCREW_STANDARDS:
            assert part.has_named_face('under_head')
            assert part.has_named_face('tip')
        else:
            assert part.has_named_face('bottom')
            assert part.has_named_face('top')
            assert standard in WASHER_STANDARDS


def _analytic_iso4762_mm3(size: str, length: float) -> float:
    row = CATALOG['ISO4762'][size]
    head = math.pi * (row['dk'] / 2.0) ** 2 * row['k']
    shank = math.pi * (row['d'] / 2.0) ** 2 * length
    return head + shank


class TestIso4762Volume:

    @pytest.mark.occ
    def test_m3x10_matches_analytic(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for solid volume')
        from kenforma.export.step import FeatureEvaluator

        result = KenformaRunner().run(
            str(fastener_path('ISO4762')),
            parameters={'size': 'M3', 'length': 10},
        )
        assert result.success, result.errors
        shape, _ = FeatureEvaluator(result.part).evaluate()
        got = FeatureEvaluator._solid_volume(shape)
        expected = _analytic_iso4762_mm3('M3', 10)
        assert got == pytest.approx(expected, rel=1e-3)
