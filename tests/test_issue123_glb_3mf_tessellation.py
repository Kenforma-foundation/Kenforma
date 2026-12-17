"""Tests for Issue #123: Live-OCC B-Rep tessellation for CLI export glb|3mf and Part.export_3mf()."""

from __future__ import annotations

import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

REPO_ROOT = Path(__file__).resolve().parent.parent

_MACHINED_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='BilletUpright',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def body_sk(sk):
    sk.polyline([
        (-50.0 * mm, -80.0 * mm),
        (50.0 * mm, -80.0 * mm),
        (50.0 * mm, 80.0 * mm),
        (-50.0 * mm, 80.0 * mm),
    ], name='outline')
    return sk

part.extrude(body_sk, depth=40.0 * mm, name='Body')

@part.sketch(part.XY_plane)
def bore_sk(sk):
    sk.circle(sk.point(0.0 * mm, 0.0 * mm), 22.0 * mm, name='hub_bore')
    return sk

part.cut_extrude(bore_sk, depth=45.0 * mm, name='HubBore')

@part.sketch(part.XY_plane)
def bolts_sk(sk):
    sk.circle(sk.point(32.0 * mm, 45.0 * mm), 5.0 * mm, name='b1')
    sk.circle(sk.point(-32.0 * mm, 45.0 * mm), 5.0 * mm, name='b2')
    sk.circle(sk.point(32.0 * mm, -45.0 * mm), 5.0 * mm, name='b3')
    sk.circle(sk.point(-32.0 * mm, -45.0 * mm), 5.0 * mm, name='b4')
    return sk

part.cut_extrude(bolts_sk, depth=45.0 * mm, name='BoltHoles')
"""


def _read_glb_counts(glb_path: Path) -> tuple[int, int]:
    raw = glb_path.read_bytes()
    assert raw[:4] == b'glTF'
    chunk0_len, chunk0_type = struct.unpack_from('<II', raw, 12)
    assert chunk0_type == 0x4E4F534A  # JSON
    gltf = json.loads(raw[20 : 20 + chunk0_len].decode('utf-8'))
    accessors = gltf['accessors']
    verts = 0
    tris = 0
    for mesh in gltf['meshes']:
        for prim in mesh['primitives']:
            verts += int(accessors[prim['attributes']['POSITION']]['count'])
            tris += int(accessors[prim['indices']]['count']) // 3
    return verts, tris


def _read_3mf_counts(tmf_path: Path) -> tuple[int, int]:
    with zipfile.ZipFile(tmf_path, 'r') as zf:
        model_xml = zf.read('3D/3dmodel.model').decode('utf-8')
    root = ET.fromstring(model_xml)
    ns = {'m': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
    verts = len(root.findall('.//m:vertex', ns))
    tris = len(root.findall('.//m:triangle', ns))
    return verts, tris


def test_part_export_3mf_use_occ_false_bbox_fallback(tmp_path: Path) -> None:
    p = Part(name='Box', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())

    @p.sketch(p.XY_plane)
    def sk(s):
        s.polyline([(0 * mm, 0 * mm), (30 * mm, 0 * mm), (30 * mm, 20 * mm), (0 * mm, 20 * mm)], name='o')
        return s

    p.extrude(sk, depth=10 * mm, name='Pad')
    out_3mf = tmp_path / 'box_fallback.3mf'
    res = p.export_3mf(out_3mf, use_occ=False)
    assert out_3mf.is_file()
    assert len(res.archive_bytes) > 0
    verts, tris = _read_3mf_counts(out_3mf)
    assert (verts, tris) == (8, 12)


@pytest.mark.occ
def test_live_occ_part_export_3mf_and_cli_export_glb_3mf_tessellate_brep(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.runner import KenformaRunner

    part_file = tmp_path / 'upright.kenforma'
    part_file.write_text(_MACHINED_PART_SRC, encoding='utf-8')

    run_res = KenformaRunner().run(str(part_file))
    assert run_res.success and run_res.part is not None

    # 1. Python Part.export_3mf() tessellates live OCC B-Rep (far more than 8 verts / 12 tris)
    py_3mf = tmp_path / 'py_upright.3mf'
    res_3mf = run_res.part.export_3mf(py_3mf)
    assert len(res_3mf.archive_bytes) > 0
    v_py, t_py = _read_3mf_counts(py_3mf)
    assert v_py > 100 and t_py > 100

    # 2. CLI `kenforma export --format glb` tessellates live OCC B-Rep
    cli_glb = tmp_path / 'cli_upright.glb'
    p_glb = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'export', str(part_file), '--format', 'glb', '--out', str(cli_glb)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_glb.returncode == 0, p_glb.stderr
    v_glb, t_glb = _read_glb_counts(cli_glb)
    assert v_glb > 100 and t_glb > 100

    # 3. CLI `kenforma export --format 3mf` tessellates live OCC B-Rep
    cli_3mf = tmp_path / 'cli_upright.3mf'
    p_3mf = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'export', str(part_file), '--format', '3mf', '--out', str(cli_3mf)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_3mf.returncode == 0, p_3mf.stderr
    v_c3, t_c3 = _read_3mf_counts(cli_3mf)
    assert v_c3 > 100 and t_c3 > 100
