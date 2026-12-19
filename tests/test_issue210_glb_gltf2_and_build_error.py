"""Regression tests for Issue #210: glTF 2.0 metres + Y-up and FeatureBuildError propagation."""

from __future__ import annotations

import json
from pathlib import Path
import struct

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.export._step.errors import FeatureBuildError
from kenforma.units import UnitSystem, degree, mm

_BOX_1000_200_500_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='Beam_1000x200x500',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='prof')
def prof(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (1000.0 * mm, 0.0 * mm),
         (1000.0 * mm, 200.0 * mm), (0.0 * mm, 200.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(prof, depth=500.0 * mm, name='Body')
"""

_BROKEN_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='BrokenCube',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='a_sk')
def a_sk(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
         (20.0 * mm, 20.0 * mm), (0.0 * mm, 20.0 * mm)],
        name='a_outline',
    )
    return sk

part.extrude(a_sk, depth=20.0 * mm, name='Body')
part.fillet(part.named_face('Body.top'), radius=500.0 * mm, name='ImpossibleFillet')
"""


def _parse_glb_json(glb_path: Path) -> dict:
    raw = glb_path.read_bytes()
    magic, version, total_len = struct.unpack_from('<4sII', raw, 0)
    assert magic == b'glTF' and version == 2 and total_len == len(raw)
    j_len, j_type = struct.unpack_from('<II', raw, 12)
    assert j_type == 0x4E4F534A
    return json.loads(raw[20 : 20 + j_len].decode('utf-8'))


def _position_bounds(gltf: dict) -> tuple[list[float], list[float]]:
    pos_idx = gltf['meshes'][0]['primitives'][0]['attributes']['POSITION']
    acc = gltf['accessors'][pos_idx]
    return acc['min'], acc['max']


def test_export_glb_gltf2_meters_and_yup_bounds_and_node_transform(tmp_path: Path) -> None:
    part_path = tmp_path / 'beam.kenforma'
    part_path.write_text(_BOX_1000_200_500_SRC, encoding='utf-8')

    asm = Assembly(name='Gltf2Spec', units=UnitSystem(length=mm, angle=degree))
    asm.insert(str(part_path), name='OriginBeam')
    shifted = asm.insert(str(part_path), name='ShiftedBeam')
    shifted.translate(1000.0 * mm, 200.0 * mm, 500.0 * mm)

    out_glb = tmp_path / 'beam_plain.glb'
    res = asm.export_glb(out_glb, use_occ=False)
    assert res.used_occ is False
    assert res.failed_leaves == ()

    gltf = _parse_glb_json(out_glb)
    lo, hi = _position_bounds(gltf)
    # CAD (1000, 200, 500) mm Z-up -> glTF 2.0 metres Y-up (x, z, -y)
    assert lo == pytest.approx([0.0, 0.0, -0.2], abs=1e-5)
    assert hi == pytest.approx([1.0, 0.5, 0.0], abs=1e-5)

    shifted_node = next(n for n in gltf['nodes'] if n['name'] == 'ShiftedBeam')
    assert shifted_node['matrix'][12:15] == pytest.approx([1.0, 0.5, -0.2], abs=1e-5)
    mat = np.array(shifted_node['matrix'], dtype=np.float64).reshape(4, 4).T
    assert float(np.linalg.det(mat[:3, :3])) == pytest.approx(1.0, abs=1e-6)


@pytest.mark.occ
def test_occ_export_glb_meters_yup_and_feature_build_error_handling(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    ok_path = tmp_path / 'beam.kenforma'
    ok_path.write_text(_BOX_1000_200_500_SRC, encoding='utf-8')
    asm_ok = Assembly(name='OkAsm', units=UnitSystem(length=mm, angle=degree))
    asm_ok.insert(str(ok_path), name='OriginBeam')

    out_ok = tmp_path / 'beam_occ.glb'
    res_ok = asm_ok.export_glb(out_ok, use_occ=True)
    assert res_ok.used_occ is True
    assert res_ok.failed_leaves == ()
    lo, hi = _position_bounds(_parse_glb_json(out_ok))
    assert lo == pytest.approx([0.0, 0.0, -0.2], abs=1e-4)
    assert hi == pytest.approx([1.0, 0.5, 0.0], abs=1e-4)

    bad_path = tmp_path / 'broken.kenforma'
    bad_path.write_text(_BROKEN_PART_SRC, encoding='utf-8')
    asm_bad = Assembly(name='BadAsm', units=UnitSystem(length=mm, angle=degree))
    asm_bad.insert(str(bad_path), name='BrokenLeaf')

    with pytest.raises(FeatureBuildError, match='BrokenLeaf'):
        asm_bad.export_glb(tmp_path / 'should_fail.glb', use_occ=True)

    out_fb = tmp_path / 'fallback.glb'
    with pytest.warns(RuntimeWarning, match='BrokenLeaf'):
        res_fb = asm_bad.export_glb(out_fb, use_occ=True, allow_fallback=True)
    assert out_fb.is_file()
    assert res_fb.used_occ is False
    assert len(res_fb.failed_leaves) == 1
    assert res_fb.failed_leaves[0][0] == 'BrokenLeaf'
    assert res_fb.failed_leaves[0][1]
