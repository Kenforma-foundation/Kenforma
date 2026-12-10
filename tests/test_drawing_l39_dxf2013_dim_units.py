"""DXF R2013 DIMENSION entities follow Drawing(units=DimUnits(...)) (#4489 body NIT).

The MTEXT overlay already prints the DimUnits string. A CAD reader that
re-measures the DIMENSION entity instead used the sheet's MM scale and
``dimdec`` 3, so an inch primary on an MM sheet read as millimetres. The
entity now takes ``dimlfac`` / ``dimzin`` / ``dimdec`` from the same
``dim_units_for`` the printed text uses. Angular dimensions are unchanged.
"""
from __future__ import annotations

import pytest

pytest.importorskip('ezdxf')

from kenforma.drawing import Sheet  # noqa: E402
from kenforma.drawing.annotation.angular import AngularDimension  # noqa: E402
from kenforma.drawing.annotation.dimension import LinearDimension  # noqa: E402
from kenforma.drawing.annotation.tolerance import BilateralTol  # noqa: E402
from kenforma.drawing.annotation.units import DimUnits  # noqa: E402
from kenforma.drawing.layout.sheet_format import SheetFormat  # noqa: E402
from tests.test_drawing_dxf_r2013 import (  # noqa: E402
    _dim_get, _dims, _drawing, _export, _l_view, _measurement, _read, _view,
)


def _entity(tmp_path, *, sheet=None, units=None, dim_units=None, length=25.4,
            tolerance=None):
    view, face = _view(length, scale='1:1', hidden=False)
    kwargs = {} if dim_units is None else {'units': dim_units}
    if tolerance is not None:
        kwargs['tolerance'] = tolerance
    dim = LinearDimension(
        from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_1'),
        pos=(80.0, 90.0), **kwargs,
    )
    drawing = _drawing(view, sheet=sheet, annotations=[dim])
    if units is not None:
        drawing.units = units
    return _dims(_read(_export(drawing, tmp_path)))[0]


def test_inch_primary_on_an_mm_sheet_measures_inches(tmp_path):
    entity = _entity(tmp_path, units=DimUnits(primary='inch', secondary='mm'))
    assert float(_dim_get(entity, 'dimlfac')) == pytest.approx(1 / 25.4)
    assert int(_dim_get(entity, 'dimdec')) == 4
    assert int(_dim_get(entity, 'dimzin')) == 4
    assert _measurement(entity) == pytest.approx(1.0, abs=1e-4)


def test_explicit_mm_on_an_inch_drawing_measures_millimetres(tmp_path):
    inch_sheet = Sheet.B(scale='1:1', sheet_format=SheetFormat(linear_unit='IN'))
    entity = _entity(
        tmp_path, sheet=inch_sheet, units=DimUnits(primary='inch'),
        dim_units='mm')
    assert float(_dim_get(entity, 'dimlfac')) == pytest.approx(1.0)
    assert int(_dim_get(entity, 'dimdec')) == 3
    assert int(_dim_get(entity, 'dimzin')) == 8
    assert _measurement(entity) == pytest.approx(25.4, abs=1e-4)


def test_an_explicit_inch_precision_reaches_dimdec(tmp_path):
    entity = _entity(
        tmp_path, units=DimUnits(primary='inch', primary_precision=5))
    assert int(_dim_get(entity, 'dimdec')) == 5


def test_plain_mm_unchanged_and_plain_inch_takes_four_places(tmp_path):
    mm = _entity(tmp_path)
    assert float(_dim_get(mm, 'dimlfac')) == pytest.approx(1.0)
    assert int(_dim_get(mm, 'dimdec')) == 3
    inch_sheet = Sheet.B(scale='1:1', sheet_format=SheetFormat(linear_unit='IN'))
    inch = _entity(tmp_path, sheet=inch_sheet)
    assert float(_dim_get(inch, 'dimlfac')) == pytest.approx(1 / 25.4)
    assert int(_dim_get(inch, 'dimzin')) == 4
    # #4504 LOW-2: a plain INCH sheet's dimdec follows the 4-place
    # printed text (was the sheet default 3).
    assert int(_dim_get(inch, 'dimdec')) == 4
    assert _measurement(inch) == pytest.approx(1.0, abs=1e-4)


@pytest.mark.parametrize('tol, places', [
    (BilateralTol(0.002), 5),
    (BilateralTol(0.013), 4),
])
def test_dimdec_takes_the_bumped_inch_places(tmp_path, tol, places):
    # #4504 x #4505: the DXF re-measures with the printed nominal's places
    # (.39370 when the tolerance needs a fifth place, as SVG/PDF print).
    entity = _entity(tmp_path, units=DimUnits(primary='inch'),
                     length=10.0, tolerance=tol)
    assert int(_dim_get(entity, 'dimdec')) == places


def test_angular_on_an_inch_drawing_keeps_its_own_places(tmp_path):
    # #4504 LOW-1: angular passes length=False, so DimUnits(inch) does
    # not reach dimdec/dimzin.
    view, face = _l_view()
    vertex = view.endpoint(face, at='corner_1')
    vx, vy = view.to_sheet(vertex.resolve())
    dim = AngularDimension(
        vertex=vertex, from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_2'),
        pos=(vx - 8.0, vy + 8.0), precision=1,
    )
    drawing = _drawing(view, annotations=[dim])
    drawing.units = DimUnits(primary='inch')
    entity = _dims(_read(_export(drawing, tmp_path)))[0]
    assert int(_dim_get(entity, 'dimdec')) == 1
    assert int(_dim_get(entity, 'dimzin')) == 8
