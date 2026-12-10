"""A screw head wider than the hole's counterbore is refused.

Andrew's ruling (2026-11-28 19:31 CT, relayed by Lead 2): refuse a
fastener head wider than its counterbore, across all four catalogue
standards, and name the head diameter and the counterbore diameter.
Washers (ISO 7089 / 7092) were already refused on ``d2``; screws
(ISO 4762 / 7380) are now refused on ``dk``. Equal diameters fit,
including when Part.hole stores the counterbore a few ULP short.

No OpenCASCADE; the refusal runs before any part is inserted.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma import fasteners
from kenforma.assembly import Assembly
from kenforma.fasteners._data import CATALOG, SCREW_STANDARDS, WASHER_STANDARDS
from kenforma.hole_data import ISO_CBORE_MM
from kenforma.units import UnitSystem
from tests.test_fasteners_insert import _plate_assembly

# Kernel MED-1: Part.hole stores these a few ULP short of the chart mm.
_ISO7380_M10_INCH_CBORE_SI = 0.017499999999999996
_ISO7092_M4_MM_CBORE_SI = 0.007999999999999998


def _host(dia_mm):
    params = {} if dia_mm is None else {
        'hole_counterbore_dia_si': dia_mm * 1e-3}
    node = SimpleNamespace(params=params)
    return SimpleNamespace(part=SimpleNamespace(get_feature=lambda n: node))


def _host_si(dia_si):
    node = SimpleNamespace(params={'hole_counterbore_dia_si': dia_si})
    return SimpleNamespace(part=SimpleNamespace(get_feature=lambda n: node))


def _cbore_plate(tmp_path, *, size, units):
    if units == 'mm':
        src_units = "UnitSystem('mm', 'degree')"
        qty = 'mm'
        side, depth, cx = '40.0 * mm', '10.0 * mm', '20.0 * mm'
        asm_units = UnitSystem('mm', 'degree')
    else:
        src_units = "UnitSystem('inch', 'degree')"
        qty = 'inch'
        side, depth, cx = '2.0 * inch', '0.4 * inch', '1.0 * inch'
        asm_units = UnitSystem('inch', 'degree')
    src = tmp_path / 'plate.kenforma'
    src.write_text(
        f"""
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, {qty}

part = Part(
    name='plate',
    units={src_units},
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def plate_profile(sk):
    sk.polyline([
        (0 * {qty}, 0 * {qty}),
        ({side}, 0 * {qty}),
        ({side}, {side}),
        (0 * {qty}, {side}),
    ], name='outline')
    return sk

part.extrude(plate_profile, depth={depth}, name='Slab')
top = part.offset_plane(part.XY_plane, offset={depth})
part.hole(
    plane=top, center=({cx}, {cx}),
    kind='counterbore', size={size!r}, through=True, name='H1',
)
""",
        encoding='utf-8',
    )
    asm = Assembly(
        name='fastener_jig',
        units=asm_units,
        base_path=tmp_path,
    )
    plate = asm.insert('plate.kenforma', name='plate')
    plate.fixed()
    asm.mate_fixed(plate)
    return asm, plate


def _screw_rows():
    for std in SCREW_STANDARDS:
        for size, row in CATALOG[std].items():
            yield pytest.param(std, size, row['lengths'][0],
                               id=f'{std}-{size}')


def _label(v):
    return fasteners._mm_label(float(v))


@pytest.mark.parametrize('std,size,length', list(_screw_rows()))
def test_every_screw_head_refused_just_above_and_fits_at_dk(std, size, length):
    row = fasteners.resolve(std, size, length)
    dk = float(row['dk'])
    assert fasteners._refuse_head_wider_than_counterbore(
        row, _host(dk), 'H1') is None
    assert fasteners._refuse_head_wider_than_counterbore(
        row, _host(dk + 0.5), 'H1') is None
    small = dk - 0.1
    with pytest.raises(ValueError) as caught:
        fasteners._refuse_head_wider_than_counterbore(row, _host(small), 'H1')
    assert str(caught.value) == (
        f'{std} {size} head diameter {_label(dk)} mm exceeds '
        f'H1 counterbore diameter {_label(small)} mm.')


@pytest.mark.parametrize('std', WASHER_STANDARDS)
def test_every_washer_standard_still_refused_on_outer_diameter(std):
    # All four standards: washers keep the d2 refusal unchanged.
    row = fasteners.resolve(std, 'M3', None)
    d2 = float(row['d2'])
    with pytest.raises(ValueError, match=r'washer outer diameter'):
        fasteners._refuse_washer_wider_than_counterbore(
            row, _host(d2 - 0.1), 'H1')
    assert fasteners._refuse_head_wider_than_counterbore(
        row, _host(1.0), 'H1') is None  # no dk: never a head refusal


def test_andrews_iso7380_m12_example_text():
    # The FU case: ISO 7380 M12 button head dk 21 mm in a 20 mm cbore.
    row = {'standard': 'ISO7380', 'size': 'M12', 'kind': 'screw', 'dk': 21.0}
    with pytest.raises(ValueError) as caught:
        fasteners._refuse_head_wider_than_counterbore(row, _host(20.0), 'H1')
    assert str(caught.value) == (
        'ISO7380 M12 head diameter 21 mm exceeds '
        'H1 counterbore diameter 20 mm.')
    assert ISO_CBORE_MM[12.0][0] == 20.0


@pytest.mark.parametrize('params', [{}, {'hole_counterbore_dia_si': None}])
def test_a_hole_without_a_counterbore_never_refuses_a_head(params):
    node = SimpleNamespace(params=params)
    host = SimpleNamespace(part=SimpleNamespace(get_feature=lambda n: node))
    row = fasteners.resolve('ISO7380', 'M6', 10)
    assert fasteners._refuse_head_wider_than_counterbore(
        row, host, 'H1') is None


@pytest.mark.parametrize('std,size,length,dk', [
    ('ISO4762', 'M4', 10, '7'),
    ('ISO7380', 'M5', 10, '9.5'),
])
def test_insert_fastener_refuses_before_inserting(tmp_path, std, size,
                                                  length, dk):
    # Real M3 counterbore (6.5 mm, kenforma.hole_data) on a real part.
    asm, plate = _plate_assembly(tmp_path)
    before = (len(asm.instances), len(asm.mates))
    with pytest.raises(ValueError) as caught:
        asm.insert_fastener(std, size=size, length=length,
                            hole=(plate, 'H1'), name='screw')
    assert str(caught.value) == (
        f'{std} {size} head diameter {dk} mm exceeds '
        'H1 counterbore diameter 6.5 mm.')
    assert (len(asm.instances), len(asm.mates)) == before


def test_same_size_heads_on_main_still_fit_their_counterbore(tmp_path):
    asm, plate = _plate_assembly(tmp_path)
    for std in SCREW_STANDARDS:
        inst = asm.insert_fastener(std, size='M3', length=10,
                                   hole=(plate, 'H1'), name=f'{std}_m3')
        assert inst.name == f'{std}_m3'


def test_iso7380_m10_fits_ulp_short_counterbore():
    # Kernel MED-1: an inch-unit M10 counterbore stores
    # hole_counterbore_dia_si = 0.017499999999999996 (17.5 mm a few
    # ULP short). ISO 7380 M10 dk 17.5 must still insert.
    row = {'standard': 'ISO7380', 'size': 'M10', 'kind': 'screw', 'dk': 17.5}
    assert fasteners._refuse_head_wider_than_counterbore(
        row, _host_si(_ISO7380_M10_INCH_CBORE_SI), 'H1') is None


def test_iso7092_m4_fits_ulp_short_counterbore():
    # Same ULP on the washer d2 line: an mm-unit M4 counterbore stores
    # 0.007999999999999998 (8 mm a few ULP short of ISO 7092 d2).
    row = fasteners.resolve('ISO7092', 'M4', None)
    assert float(row['d2']) == 8.0
    assert _ISO7092_M4_MM_CBORE_SI * 1000.0 < 8.0
    assert fasteners._refuse_washer_wider_than_counterbore(
        row, _host_si(_ISO7092_M4_MM_CBORE_SI), 'H1') is None


def test_iso7092_m4_washer_inserts_in_own_counterbore(tmp_path):
    asm, plate = _cbore_plate(tmp_path, size='M4', units='mm')
    dia_si = plate.part.get_feature('H1').params['hole_counterbore_dia_si']
    assert dia_si == _ISO7092_M4_MM_CBORE_SI
    inst = asm.insert_fastener(
        'ISO7092', size='M4', hole=(plate, 'H1'), name='washer')
    assert inst.name == 'washer'


def test_inch_unit_plate_same_size_head_inserts(tmp_path):
    asm, plate = _cbore_plate(tmp_path, size='M3', units='inch')
    dia_si = plate.part.get_feature('H1').params['hole_counterbore_dia_si']
    assert dia_si is not None
    inst = asm.insert_fastener(
        'ISO7380', size='M3', length=10, hole=(plate, 'H1'), name='screw')
    assert inst.name == 'screw'
