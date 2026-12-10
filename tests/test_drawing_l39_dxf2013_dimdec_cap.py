"""DXF R2013 DIMENSION dimdec stays in the DIMDEC range 0-8 (#4520 UXC LOW).

``_override`` passed the primary precision (or the tolerance-bumped
printed places) straight to ``dimdec``, so ``primary_precision=10`` or a
2e-07 inch tolerance wrote dimdec 10 or 9, outside AutoCAD's 0-8.
The printed overlay text is unchanged; only the entity's dimdec clamps.
"""
from __future__ import annotations

import pytest

pytest.importorskip('ezdxf')

from kenforma.drawing.annotation._dxf2013_helpers import _dimdec  # noqa: E402
from kenforma.drawing.annotation.tolerance import BilateralTol  # noqa: E402
from kenforma.drawing.annotation.units import DimUnits  # noqa: E402
from tests.test_drawing_dxf_r2013 import _dim_get  # noqa: E402
from tests.test_drawing_l39_dxf2013_dim_units import _entity  # noqa: E402


@pytest.mark.parametrize('primary', ['inch', 'mm'])
def test_a_ten_place_primary_writes_dimdec_8(tmp_path, primary):
    entity = _entity(
        tmp_path, units=DimUnits(primary=primary, primary_precision=10))
    assert int(_dim_get(entity, 'dimdec')) == 8


def test_a_tiny_inch_tolerance_bump_writes_dimdec_8(tmp_path):
    entity = _entity(tmp_path, units=DimUnits(primary='inch'),
                     length=10.0, tolerance=BilateralTol(0.0000002))
    assert int(_dim_get(entity, 'dimdec')) == 8


def test_eight_places_is_kept(tmp_path):
    entity = _entity(
        tmp_path, units=DimUnits(primary='inch', primary_precision=8))
    assert int(_dim_get(entity, 'dimdec')) == 8


@pytest.mark.parametrize('places, expected', [
    (-1, 0), (0, 0), (3, 3), (8, 8), (9, 8), (12, 8),
])
def test_dimdec_clamps_to_0_8(places, expected):
    assert _dimdec(places) == expected
