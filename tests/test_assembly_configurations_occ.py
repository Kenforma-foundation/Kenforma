"""Two assembly configurations produce different B-rep volumes and bboxes.

Requires pythonocc-core. The plain-tier table, undo, and save/load
tests live in ``tests/test_assembly_configurations.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, degree, mm

pytestmark = pytest.mark.occ


_PART = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
part.add_configuration('Thin')
part.configure('Thin', overrides={'Pad': {'depth': 4.0 * mm}})
"""


def _volume_mm3(part) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    if not shapes:
        return 0.0
    return FeatureEvaluator._solid_volume(shapes[0])


def _assembly_volume_mm3(assembly) -> float:
    total = 0.0
    for inst in assembly.instances:
        if inst.suppressed or inst.part is None:
            continue
        total += _volume_mm3(inst.part)
    return total


def _assembly_bbox_mm(assembly):
    """World AABB of unsuppressed instances from the placed OCC solids."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from kenforma.assembly.clash import _gp_trsf, _transform_mm
    from kenforma.export.step import FeatureEvaluator

    box = Bnd_Box()
    found = False
    for inst in assembly.instances:
        if inst.suppressed or inst.part is None:
            continue
        _compound, shapes = FeatureEvaluator(inst.part).evaluate()
        if not shapes:
            continue
        placed = BRepBuilderAPI_Transform(
            shapes[0], _gp_trsf(_transform_mm(inst.transform)), True,
        ).Shape()
        brepbndlib.Add(placed, box)
        found = True
    if not found or box.IsVoid():
        return None
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return ((xmin, ymin, zmin), (xmax, ymax, zmax))


def _stack(tmp_path: Path) -> Assembly:
    part_path = tmp_path / 'block.kenforma'
    part_path.write_text(_PART, encoding='utf-8')
    asm = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
        base_path=tmp_path,
    )
    first = asm.insert('block.kenforma', name='block_1')
    first.fixed()
    second = asm.insert('block.kenforma', name='block_2')
    second.translate(20.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm


class TestBrepHonoursTheActiveConfiguration:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_two_configs_have_different_volumes_and_bboxes(self, tmp_path):
        asm = _stack(tmp_path)
        full = _assembly_volume_mm3(asm)
        assert full == pytest.approx(2000.0, rel=1e-6)
        full_box = _assembly_bbox_mm(asm)
        assert full_box is not None
        (x0, y0, z0), (x1, y1, z1) = full_box
        assert x1 - x0 == pytest.approx(30.0, rel=1e-6)
        assert z1 - z0 == pytest.approx(10.0, rel=1e-6)

        asm.add_configuration('Collapsed')
        asm.configure(
            'Collapsed',
            components={'block_1': 'Thin'},
            suppress=['block_2'],
        )
        asm.activate_configuration('Collapsed')
        thin = _assembly_volume_mm3(asm)
        assert thin == pytest.approx(400.0, rel=1e-6)
        assert thin != pytest.approx(full, rel=1e-6)
        thin_box = _assembly_bbox_mm(asm)
        assert thin_box is not None
        (tx0, ty0, tz0), (tx1, ty1, tz1) = thin_box
        assert tx1 - tx0 == pytest.approx(10.0, rel=1e-6)
        assert tz1 - tz0 == pytest.approx(4.0, rel=1e-6)

        asm.activate_configuration('Default')
        assert _assembly_volume_mm3(asm) == pytest.approx(full, rel=1e-6)
        back = _assembly_bbox_mm(asm)
        assert back[1][0] - back[0][0] == pytest.approx(30.0, rel=1e-6)
        assert back[1][2] - back[0][2] == pytest.approx(10.0, rel=1e-6)

    def test_volume_and_bbox_rebuild_are_deterministic(self, tmp_path):
        asm = _stack(tmp_path)
        asm.add_configuration('Collapsed')
        asm.set_component_configuration('Collapsed', 'block_1', 'Thin')
        asm.set_configuration_suppressed('Collapsed', 'block_2', True)
        volumes = []
        spans = []
        for _ in range(3):
            asm.activate_configuration('Collapsed')
            volumes.append(_assembly_volume_mm3(asm))
            box = _assembly_bbox_mm(asm)
            spans.append((box[1][0] - box[0][0], box[1][2] - box[0][2]))
            asm.activate_configuration('Default')
            volumes.append(_assembly_volume_mm3(asm))
            box = _assembly_bbox_mm(asm)
            spans.append((box[1][0] - box[0][0], box[1][2] - box[0][2]))
        assert volumes[0] == pytest.approx(400.0, rel=1e-6)
        assert volumes[1] == pytest.approx(2000.0, rel=1e-6)
        assert volumes[::2] == [pytest.approx(400.0)] * 3
        assert volumes[1::2] == [pytest.approx(2000.0)] * 3
        assert spans[::2] == [(pytest.approx(10.0), pytest.approx(4.0))] * 3
        assert spans[1::2] == [(pytest.approx(30.0), pytest.approx(10.0))] * 3

    def test_step_export_skips_suppressed_instances(self, tmp_path):
        from kenforma.export import export_step

        asm = _stack(tmp_path)
        full = export_step(asm, tmp_path / 'full.step')
        assert full.success
        assert full.n_shapes == 2
        asm.add_configuration('Collapsed')
        asm.configure('Collapsed', suppress=['block_2'])
        asm.activate_configuration('Collapsed')
        collapsed = export_step(asm, tmp_path / 'collapsed.step')
        assert collapsed.success
        assert collapsed.n_shapes == 1

    def test_clash_skips_suppressed_instances(self, tmp_path):
        part_path = tmp_path / 'block.kenforma'
        part_path.write_text(_PART, encoding='utf-8')
        asm = Assembly(
            name='overlap',
            units=UnitSystem(length=mm, angle=degree),
            base_path=tmp_path,
        )
        asm.insert('block.kenforma', name='block_1')
        asm.insert('block.kenforma', name='block_2')
        hits = asm.clashes()
        assert hits
        assert {(hit.a, hit.b) for hit in hits} == {('block_1', 'block_2')}
        asm.add_configuration('Clear')
        asm.set_configuration_suppressed('Clear', 'block_2', True)
        asm.activate_configuration('Clear')
        assert asm.clashes() == []
