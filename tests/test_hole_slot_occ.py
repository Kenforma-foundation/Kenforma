"""
tests/test_hole_slot_occ.py
===========================
Hole Wizard slots and stacked (advanced) holes — OCC solid checks.

``Part.hole(..., kind='slot'|'counterbore_slot'|'countersink_slot',
length=)`` cuts a stadium. The removed volume must match the analytic
slot / counterbore-slot prism / countersink frustum-stadium. Refusals
for a slot whose **full 3D cut volume** misses the face, stack depths
measured from the entry face, and a source save/load round-trip, live
here because they need the B-rep.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for solid checks')


from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator
from kenforma.geometry.hole_slot import (
    SLOT_DOES_NOT_FIT_FACE,
    counterbore_slot_removed_volume_mm3,
    countersink_slot_removed_volume_mm3,
    slot_removed_volume_mm3,
)
from kenforma.hole import countersink_cone, hole_spec
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, execute_kenforma_source, mm


PLATE_MM = 40.0
THICK_MM = 10.0
SLOT_CC_MM = 16.0


def _plate(side_mm: float = PLATE_MM, thick_mm: float = THICK_MM) -> Part:
    part = Part(name='slot_plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        half = (side_mm / 2.0) * mm
        sk.polyline([
            (-half, -half), (half, -half), (half, half), (-half, half),
        ], name='plate')
        return sk

    part.extrude(outline, depth=thick_mm * mm, name='Plate')
    return part


def _top(part: Part, thick_mm: float = THICK_MM):
    return part.offset_plane(part.XY_plane, offset=thick_mm * mm)


def _volume_mm3(part: Part) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    shape, _ = FeatureEvaluator(part).evaluate()
    assert shape is not None
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _solid_is_valid(part: Part) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    shape, _ = FeatureEvaluator(part).evaluate()
    assert shape is not None
    return bool(BRepCheck_Analyzer(shape).IsValid())


class TestSlotSolid:

    def test_through_slot_is_a_valid_solid(self):
        part = _plate()
        node = part.hole(
            face='Plate.top', at=(0 * mm, 0 * mm),
            kind='slot', size='M8', through=True, length=SLOT_CC_MM * mm,
            name='Slot',
        )
        assert node.params['hole_kind'] == 'slot'
        assert node.params['hole_slot_length_si'] == pytest.approx(
            SLOT_CC_MM / 1000.0)
        assert node.params['hole_role'] == 'slot'
        assert _solid_is_valid(part)

    def test_removed_volume_matches_analytic_slot(self):
        part = _plate()
        full = _volume_mm3(part)
        part.hole(
            plane=_top(part), kind='slot', size='M8', through=True,
            length=SLOT_CC_MM * mm, name='Slot',
        )
        after = _volume_mm3(part)
        row = hole_spec('M8', kind='slot')
        width_mm = row.clearance_dia_mm
        expected = slot_removed_volume_mm3(width_mm, SLOT_CC_MM, THICK_MM)
        removed = full - after
        assert removed == pytest.approx(expected, rel=2e-3, abs=1.0)
        assert after < full

    def test_counterbore_slot_volume_matches_analytic(self):
        part = _plate()
        full = _volume_mm3(part)
        part.hole(
            plane=_top(part), kind='counterbore_slot', size='M8',
            through=True, length=SLOT_CC_MM * mm, name='CBoreSlot',
        )
        after = _volume_mm3(part)
        row = hole_spec('M8', kind='counterbore_slot')
        expected = counterbore_slot_removed_volume_mm3(
            row.clearance_dia_mm, SLOT_CC_MM, THICK_MM,
            row.counterbore_dia * 25.4, row.counterbore_depth * 25.4,
        )
        removed = full - after
        assert removed == pytest.approx(expected, rel=2e-3, abs=1.0)
        assert _solid_is_valid(part)

    def test_countersink_slot_volume_matches_analytic_frustum(self):
        part = _plate()
        full = _volume_mm3(part)
        node = part.hole(
            plane=_top(part), kind='countersink_slot', size='M8',
            through=True, length=SLOT_CC_MM * mm, name='CSinkSlot',
        )
        after = _volume_mm3(part)
        assert node.params['hole_kind'] == 'countersink_slot'
        assert after < full
        assert _solid_is_valid(part)
        sibling = [f for f in part._features
                   if f.params.get('hole_role') == 'slot_countersink']
        assert len(sibling) == 1
        assert sibling[0].kind == 'loft'
        assert sibling[0].params.get('hollow') is True
        row = hole_spec('M8', kind='countersink_slot')
        depth_csk, _, _ = countersink_cone(
            row.countersink_dia, row.bore_dia,
            row.countersink_angle_deg or 90.0,
        )
        expected = countersink_slot_removed_volume_mm3(
            row.clearance_dia_mm, SLOT_CC_MM, THICK_MM,
            row.countersink_dia * 25.4, depth_csk * 25.4,
        )
        prism = counterbore_slot_removed_volume_mm3(
            row.clearance_dia_mm, SLOT_CC_MM, THICK_MM,
            row.countersink_dia * 25.4, depth_csk * 25.4,
        )
        removed = full - after
        assert removed == pytest.approx(expected, rel=1e-4, abs=0.05)
        assert removed < prism - 1.0


def _c_plate() -> Part:
    """50×40 plate with a +X opening — outline can sit on the arms."""
    part = Part(name='c_plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (-25 * mm, -20 * mm), (25 * mm, -20 * mm),
            (25 * mm, -6 * mm), (0 * mm, -6 * mm),
            (0 * mm, 6 * mm), (25 * mm, 6 * mm),
            (25 * mm, 20 * mm), (-25 * mm, 20 * mm),
        ], name='c')
        return sk

    part.extrude(outline, depth=THICK_MM * mm, name='Plate')
    return part


class TestSlotRefusalsOcc:

    def test_slot_that_misses_the_face(self):
        part = _plate()
        with pytest.raises(ValueError, match=SLOT_DOES_NOT_FIT_FACE):
            part.hole(
                plane=_top(part), kind='slot', size='M8', through=True,
                length=50 * mm, name='TooLong',
            )

    def test_cut_volume_that_crosses_a_c_gap_is_refused(self):
        # Caps sit on the arms; the long-side midpoints (and the 3D
        # cut) cross the opening. Outline-only fit used to pass this.
        part = _c_plate()
        with pytest.raises(ValueError, match=SLOT_DOES_NOT_FIT_FACE):
            part.hole(
                plane=_top(part), center=(5 * mm, 0 * mm),
                kind='slot', size=8 * mm, through=True,
                length=20 * mm, angle=90.0, name='AcrossGap',
            )

    def test_slot_on_the_c_web_still_fits(self):
        part = _c_plate()
        node = part.hole(
            plane=_top(part), center=(-12 * mm, 0 * mm),
            kind='slot', size='M8', through=True,
            length=SLOT_CC_MM * mm, angle=90.0, name='OnWeb',
        )
        assert node.params['hole_kind'] == 'slot'
        assert _solid_is_valid(part)


class TestAdvancedStackedHole:

    def test_stacked_countersink_then_bore(self):
        part = _plate()
        full = _volume_mm3(part)
        node = part.hole(
            face='Plate.top', at=(0 * mm, 0 * mm),
            kind='advanced',
            stack=(
                {'kind': 'countersink', 'size': 'M8'},
                {'kind': 'simple', 'size': 'M8', 'through': True},
            ),
            name='Adv',
        )
        after = _volume_mm3(part)
        assert node.params['hole_kind'] == 'advanced'
        assert node.params['hole_stack'][0]['kind'] == 'countersink'
        assert node.params['hole_stack'][1]['kind'] == 'simple'
        assert after < full
        assert _solid_is_valid(part)

    def test_stack_depths_are_measured_from_the_entry_face(self):
        import math

        thick = 12.0
        part = _plate(thick_mm=thick)
        full = _volume_mm3(part)
        part.hole(
            plane=_top(part, thick),
            kind='advanced',
            stack=(
                {'kind': 'simple', 'size': 'M8', 'depth': 4 * mm},
                {'kind': 'simple', 'size': 'M6', 'depth': 8 * mm},
            ),
            name='AdvDepths',
        )
        row8 = hole_spec('M8', kind='simple')
        row6 = hole_spec('M6', kind='simple')
        r8 = row8.clearance_dia_mm * 0.5
        r6 = row6.clearance_dia_mm * 0.5
        # Both cylinders start at the entry face. Sequential offset
        # of the second depth would remove π r6² · 8 instead of
        # π r6² · (8 − 4).
        expected = math.pi * r8 * r8 * 4.0 + math.pi * r6 * r6 * 4.0
        sequential = math.pi * r8 * r8 * 4.0 + math.pi * r6 * r6 * 8.0
        removed = full - _volume_mm3(part)
        assert removed == pytest.approx(expected, rel=2e-3, abs=0.5)
        assert abs(removed - sequential) > 50.0
        assert _solid_is_valid(part)

    def test_refused_stack_leaves_part_and_auto_name_unchanged(self):
        part = _plate()
        before_features = [(f.name, f.kind) for f in part._features]
        before_hash = part.geometry_hash
        before_vol = _volume_mm3(part)
        expected_adv = part._next_auto_name('AdvHole')
        expected_simple = part._next_auto_name('Hole_M8')
        with pytest.raises(ValueError, match='requires length='):
            part.hole(
                plane=_top(part),
                kind='advanced',
                stack=(
                    {'kind': 'counterbore', 'size': 'M8'},
                    {'kind': 'slot', 'size': 'M8', 'through': True},
                ),
            )
        assert [(f.name, f.kind) for f in part._features] == before_features
        assert part.geometry_hash == before_hash
        assert _volume_mm3(part) == pytest.approx(before_vol)
        assert part._next_auto_name('AdvHole') == expected_adv
        assert part._next_auto_name('Hole_M8') == expected_simple
        node = part.hole(
            plane=_top(part),
            kind='advanced',
            stack=(
                {'kind': 'countersink', 'size': 'M8'},
                {'kind': 'simple', 'size': 'M8', 'through': True},
            ),
        )
        assert node.name == expected_adv
        assert _solid_is_valid(part)


class TestSlotSaveLoad:

    def test_kenforma_source_round_trip(self):
        source = '''\
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(name='p', units=units, material=Material.aluminum(),
            registry=ColorRegistry())

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (-20*mm, -20*mm), (20*mm, -20*mm),
        (20*mm, 20*mm), (-20*mm, 20*mm),
    ])
    return sk
part.extrude(outline, depth=10*mm, name='Plate')
part.hole(face='Plate.top', at=(0*mm, 0*mm), kind='slot', size='M8',
          through=True, length=16*mm, name='Slot')
'''
        first = execute_kenforma_source(source)['part']
        again = execute_kenforma_source(source)['part']
        for part in (first, again):
            node = part._feature_index['Slot']
            assert node.params['hole_kind'] == 'slot'
            assert node.params['hole_slot_length_si'] == pytest.approx(0.016)
            assert node.params['hole_slot_angle_deg'] == pytest.approx(0.0)
        assert first.geometry_hash == again.geometry_hash
        assert _solid_is_valid(again)
        full_plate = PLATE_MM * PLATE_MM * THICK_MM
        row = hole_spec('M8', kind='slot')
        expected = slot_removed_volume_mm3(
            row.clearance_dia_mm, 16.0, THICK_MM)
        assert _volume_mm3(again) == pytest.approx(
            full_plate - expected, rel=2e-3, abs=1.0)

    def test_kenforma_file_round_trip(self, tmp_path):
        source = (
            "from kenforma.units import UnitSystem, mm\n"
            "from kenforma.part import Part, Material\n"
            "from kenforma.color import ColorRegistry\n"
            "units = UnitSystem('mm', 'degree')\n"
            "part = Part(name='p', units=units, material=Material.aluminum(),\n"
            "            registry=ColorRegistry())\n"
            "@part.sketch(part.XY_plane)\n"
            "def outline(sk):\n"
            "    sk.polyline([\n"
            "        (-20*mm, -20*mm), (20*mm, -20*mm),\n"
            "        (20*mm, 20*mm), (-20*mm, 20*mm),\n"
            "    ])\n"
            "    return sk\n"
            "part.extrude(outline, depth=10*mm, name='Plate')\n"
            "part.hole(face='Plate.top', at=(0*mm, 0*mm), kind='slot',\n"
            "          size='M8', through=True, length=16*mm, name='Slot')\n"
        )
        path = tmp_path / 'slot.kenforma'
        path.write_text(source, encoding='utf-8')
        loaded = path.read_text(encoding='utf-8')
        part = execute_kenforma_source(loaded)['part']
        assert part._feature_index['Slot'].params['hole_kind'] == 'slot'
        assert _solid_is_valid(part)


class TestExistingHashesUnchanged:

    def test_m8_simple_hash_still_matches(self):
        from kenforma.units import mm as _mm
        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            centre = sk.point(0 * _mm, 0 * _mm, name='o')
            sk.circle(centre, 30 * _mm, name='c')
            return sk

        part.extrude(disc, depth=10.0 * _mm, name='Slab')
        top = part.offset_plane(part.XY_plane, offset=10.0 * _mm)
        part.hole(plane=top, kind='simple', size='M8', through=True)
        assert part.geometry_hash == (
            'sha256:710b435b5eb4ebe8b7b5d48ee6ec777372f7d27a'
            '4a1412bc291799bee5224b6b'
        )
