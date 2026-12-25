"""Regression tests for Issue #231: single-part GLB exports in glTF 2.0 metres + Y-up."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct

import pytest

from kenforma.blender.launcher import export_for_blender, run_init_blender_subcommand
from kenforma.blender.sidecar import ExportConfig, KenblendConfig, load_kenblend
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

_BRACKET_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='Bracket_6x4in',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='flange_sk')
def flange_sk(sk):
    sk.polyline(
        [(0.0 * inch, 0.0 * inch), (6.0 * inch, 0.0 * inch),
         (6.0 * inch, 4.0 * inch), (0.0 * inch, 4.0 * inch)],
        name='outline',
    )
    return sk

part.extrude(flange_sk, depth=0.25 * inch, name='Flange')
"""


def _glb_bounds(glb_path: Path) -> tuple[list[float], list[float]]:
    raw = glb_path.read_bytes()
    magic, version, total_len = struct.unpack_from('<4sII', raw, 0)
    assert magic == b'glTF' and version == 2 and total_len == len(raw)
    j_len, j_type = struct.unpack_from('<II', raw, 12)
    assert j_type == 0x4E4F534A
    gltf = json.loads(raw[20 : 20 + j_len].decode('utf-8'))
    accessors = gltf['accessors']
    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    for mesh in gltf['meshes']:
        for prim in mesh['primitives']:
            acc = accessors[prim['attributes']['POSITION']]
            for ax in range(3):
                lo[ax] = min(lo[ax], float(acc['min'][ax]))
                hi[ax] = max(hi[ax], float(acc['max'][ax]))
    return lo, hi


def test_part_export_glb_plain_emits_metres_yup(tmp_path: Path) -> None:
    part = Part(
        name='Bracket_6x4in',
        units=UnitSystem('inch', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='flange_sk')
    def flange_sk(sk):
        sk.polyline(
            [(0.0 * inch, 0.0 * inch), (6.0 * inch, 0.0 * inch),
             (6.0 * inch, 4.0 * inch), (0.0 * inch, 4.0 * inch)],
            name='outline',
        )
        return sk

    part.extrude(flange_sk, depth=0.25 * inch, name='Flange')

    out_glb = tmp_path / 'bracket_plain.glb'
    part.export_glb(out_glb, use_occ=False)
    lo, hi = _glb_bounds(out_glb)
    span = [hi[i] - lo[i] for i in range(3)]
    # 6 x 0.25 x 4 in -> 0.1524 x 0.00635 x 0.1016 m (never 152.4 m)
    assert span == pytest.approx([0.1524, 0.00635, 0.1016], abs=1e-4)
    assert max(span) < 1.0


def test_init_blender_frames_small_part_in_metres(tmp_path: Path) -> None:
    part_file = tmp_path / 'bracket.kenforma'
    part_file.write_text(_BRACKET_PART_SRC, encoding='utf-8')
    sidecar = tmp_path / 'bracket.kenblend.toml'

    rc = run_init_blender_subcommand(
        argparse.Namespace(file=str(part_file), out=str(sidecar), force=True)
    )
    assert rc == 0 and sidecar.is_file()
    cfg = load_kenblend(sidecar)
    hero = cfg.views['hero']
    iso = cfg.views['iso']
    hero_dist = math.dist(hero.camera_location_m, hero.target_m)
    iso_dist = math.dist(iso.camera_location_m, iso.target_m)
    assert 0.15 < hero_dist < 0.8
    assert 0.15 < iso_dist < 0.8
    assert cfg.ground.size_m < 3.0


@pytest.mark.occ
def test_live_occ_part_and_blender_export_glb_in_metres_yup(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    part_file = tmp_path / 'bracket.kenforma'
    part_file.write_text(_BRACKET_PART_SRC, encoding='utf-8')

    glb_path = export_for_blender(
        part_file,
        config=KenblendConfig(export=ExportConfig(use_occ=True)),
        cache_dir=tmp_path / 'cache',
    )
    assert glb_path.is_file()
    lo, hi = _glb_bounds(glb_path)
    # CAD [0..152.4, 0..101.6, 0..6.35] mm -> glTF 2.0 Y-up metres:
    # X in [0, 0.1524], Y in [0, 0.00635], Z in [-0.1016, 0]
    assert lo == pytest.approx([0.0, 0.0, -0.1016], abs=5e-4)
    assert hi == pytest.approx([0.1524, 0.00635, 0.0], abs=5e-4)
