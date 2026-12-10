"""
tests/test_ui_clearance_occ.py
==============================
Clearance chrome on analytic solids. OpenCASCADE only.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.analysis import KIND_CONTACT, KIND_INTERFERENCE
from kenforma.assembly import Assembly, PartInstance
from kenforma.part import Material, Part
from kenforma.ui.clearance import live_instances, pair_rows, report_clearance
from kenforma.units import UnitSystem, mm


def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepExtrema  # noqa: F401
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed'),
]


def _box(xmin, ymin, zmin, dx=10.0, dy=10.0, dz=10.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(xmin, ymin, zmin), dx, dy, dz).Solid()


def _row(left, right, names):
    return pair_rows(report_clearance(
        left, right, names=names, units=UnitSystem('mm', 'degree'),
    ))[0]


class TestKnownGaps:
    def test_five_mm_apart(self):
        row = _row(_box(0, 0, 0), _box(15, 0, 0), ('left', 'right'))
        assert row.distance_text == '5.000 mm'
        assert row.contact_faces == ()

    def test_touching_is_zero_plus_contact(self):
        row = _row(_box(0, 0, 0), _box(10, 0, 0), ('a', 'b'))
        assert row.kind == KIND_CONTACT
        assert row.distance_text == '0.000 mm'
        assert {face.body for face in row.contact_faces} == {'a', 'b'}

    def test_overlap_lists_the_volume(self):
        row = _row(_box(0, 0, 0), _box(5, 0, 0), ('a', 'b'))
        assert row.kind == KIND_INTERFERENCE
        assert row.volume_text == '500.000 mm³'
        assert row.distance_text == '0.000 mm'

    def test_overlapping_pairs_sort_by_volume(self):
        a = _box(0, 0, 0)
        b = _box(2, 0, 0)
        c = _box(8, 0, 0)
        rows = pair_rows(report_clearance(
            a, b, c, names=('a', 'b', 'c'), units=UnitSystem('mm', 'degree'),
        ))
        assert [row.a + row.b for row in rows] == ['ab', 'bc', 'ac']
        assert rows[0].volume_text == '800.000 mm³'
        assert rows[1].volume_text == '400.000 mm³'
        assert rows[2].volume_text == '200.000 mm³'


def _units():
    return UnitSystem('mm', 'degree')


def _box_part(name: str) -> Part:
    part = Part(name=name, units=_units(), material=Material.aluminum())
    side = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def outline(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name=f'{name}_outline',
        )
        return sk

    part.extrude(outline, depth=side, name=name.title())
    return part


def _instance(name: str, part, *, tx=0.0) -> PartInstance:
    inst = PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=part,
        units=_units(),
    )
    if tx:
        inst.translate(tx * mm, 0 * mm, 0 * mm)
    return inst


class TestPlacedInstances:
    def test_a_translated_instance_and_a_suppressed_one(self):
        left = _instance('left', _box_part('left'))
        overlap = _instance('overlap', _box_part('overlap'), tx=5.0)
        overlap.suppressed = True
        right = _instance('right', _box_part('right'), tx=15.0)
        asm = Assembly(name='placed', units=_units())
        asm._instances.extend((left, overlap, right))
        assert [inst.name for inst in live_instances(asm)] == ['left', 'right']
        rows = pair_rows(report_clearance(asm, units=_units()))
        assert len(rows) == 1
        assert {rows[0].a, rows[0].b} == {'left', 'right'}
        assert rows[0].distance_text == '5.000 mm'
        assert rows[0].contact_faces == ()
