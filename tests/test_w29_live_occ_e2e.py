"""Live-OCC end-to-end integration tests for Wave 29 (#239-#242)."""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.diagnostics import diagnose_assembly_issues, diagnose_part_source, probe_max_fillet_radius
from kenforma.export.step import FeatureEvaluator, export_step
from kenforma.mcp.server import KenformaMCPServer
from kenforma.optimize import DifferentiablePart, optimize_part, sdf_box
from kenforma.parameters import parse_param_overrides
from kenforma.part import Material, Part
from kenforma.render import inspect_part_visual, render_annotated_views
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm

pytestmark = pytest.mark.occ


def _read_step_volume_and_valid(step_path: Path) -> tuple[bool, float]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader

    reader = STEPControl_Reader()
    assert reader.ReadFile(str(step_path)) == IFSelect_RetDone
    reader.TransferRoots()
    shape = reader.OneShape()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return bool(BRepCheck_Analyzer(shape).IsValid()), float(abs(props.Mass()))


def _decode_png_rgb(png_bytes: bytes) -> np.ndarray:
    assert png_bytes[:8] == b'\x89PNG\r\n\x1a\n'
    pos, w, h, idat = 8, 0, 0, bytearray()
    while pos < len(png_bytes):
        n = struct.unpack('>I', png_bytes[pos:pos + 4])[0]
        tag, data = png_bytes[pos + 4:pos + 8], png_bytes[pos + 8:pos + 8 + n]
        pos += 12 + n
        if tag == b'IHDR':
            w, h = struct.unpack('>II', data[:8])
        elif tag == b'IDAT':
            idat.extend(data)
    return np.frombuffer(zlib.decompress(bytes(idat)), dtype=np.uint8).reshape(h, 1 + w * 3)[:, 1:].reshape(h, w, 3)


def _write_part(path: Path, body: str) -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n" + body,
        encoding='utf-8',
    )
    return path


def test_a_sweepable_params_cli_export_step_live_occ(tmp_path: Path):
    """(a) Part.param() + CLI export --format step --param overrides OCC STEP volume."""
    pytest.importorskip('OCC.Core.STEPControl')
    part_file = _write_part(
        tmp_path / 'param_plate.kenforma',
        "part = Part(name='ParamPlate', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "w = part.param('width', 40.0 * mm, bounds=(20.0 * mm, 80.0 * mm))\n"
        "r = part.param('hole_r', 5.0 * mm, bounds=(2.0 * mm, 12.0 * mm))\n"
        "@part.sketch(part.XY_plane, name='base')\n"
        "def base(sk):\n"
        "    sk.polyline([(0*mm, 0*mm), (w, 0*mm), (w, 40*mm), (0*mm, 40*mm)], name='rect')\n"
        "    return sk\n"
        "part.extrude(base, depth=10.0 * mm, name='Plate')\n"
        "@part.sketch(part.offset_plane(part.XY_plane, offset=10.0 * mm), name='bore')\n"
        "def bore(sk):\n"
        "    sk.circle(sk.point(w * 0.5, 20.0 * mm), r, name='h')\n"
        "    return sk\n"
        "part.cut_extrude(bore, depth=10.0 * mm, direction='-Z', name='Hole')\n",
    )
    out_step = tmp_path / 'param_plate.step'
    proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'export', str(part_file),
         '--format', 'step', '--out', str(out_step),
         '--param', 'width=60mm', '--param', 'hole_r=8mm'],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and out_step.is_file(), proc.stderr
    valid, vol_mm3 = _read_step_volume_and_valid(out_step)
    assert valid is True and vol_mm3 == pytest.approx((60.0 * 40.0 - math.pi * 64.0) * 10.0, rel=0.01)


def test_b_differentiable_optimize_rebuilds_valid_occ_step_at_target_volume(tmp_path: Path):
    """(b) optimize_part() -> exact B-Rep Part -> STEP export matches target volume."""
    pytest.importorskip('OCC.Core.STEPControl')
    diff = DifferentiablePart(
        lambda pts, p, be: sdf_box(pts, (0.5 * p['w'], 0.015, 0.010), center=(0.5 * p['w'], 0.015, 0.010), backend=be),
        bbox=((-0.005, -0.005, -0.005), (0.075, 0.035, 0.025)), resolution=22, tau=1.2e-3,
    )

    def builder(p: dict[str, float]) -> Part:
        part = Part(name='OptBlock', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
        w_mm = p['w'] * 1000.0

        @part.sketch(part.XY_plane, name='base')
        def base(sk):
            sk.polyline([(0*mm, 0*mm), (w_mm*mm, 0*mm), (w_mm*mm, 30*mm), (0*mm, 30*mm)], name='r')
            return sk

        part.extrude(base, depth=20.0 * mm, name='Block')
        return part

    res = optimize_part(
        builder, {'w': 0.028},
        lambda p, be: ((diff.volume(p, backend=be) - 0.050 * 0.030 * 0.020) * 1e5) ** 2,
        bounds={'w': (0.015, 0.065)}, backend='numpy', max_iter=60, lr=0.002,
    )
    step_path = tmp_path / 'opt_block.step'
    exp = export_step(res.part, str(step_path))
    assert exp.success, exp.errors
    valid, vol_mm3 = _read_step_volume_and_valid(step_path)
    assert valid is True and vol_mm3 == pytest.approx(30_000.0, rel=0.05)


@pytest.mark.parametrize('rel_path,expected_face', [
    ('examples/first_hour.kenforma', 'Pad.top'),
    ('examples/filleted_block.kenforma', 'Block.bottom'),
])
def test_c_mcp_inspect_part_and_annotated_views_live_occ(rel_path: str, expected_face: str):
    """(c) MCP inspect_part & render_annotated_views(use_occ=True) on shipped parts."""
    pytest.importorskip('OCC.Core.BRepCheck')
    repo = Path(__file__).resolve().parents[1]
    srv = KenformaMCPServer(workspace=str(repo), allow_occ=True)
    views = ('iso', 'front', 'top', 'right', 'section_z')
    resp = srv.handle_request({
        'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
        'params': {
            'name': 'inspect_part',
            'arguments': {'path': rel_path, 'use_occ': True, 'views': list(views), 'width': 160, 'height': 120},
        },
    })
    assert 'error' not in resp
    data = json.loads(resp['result']['content'][0]['text'])
    assert data['brep_valid'] is True and data['volume_mm3'] > 0.0 and data['mass_kg'] > 0.0
    assert expected_face in data['named_faces']
    for view_name in views:
        rgb = _decode_png_rgb(base64.b64decode(data['views_base64'][view_name]))
        assert rgb.shape == (120, 160, 3) and float(np.std(rgb)) > 5.0
        for lbl in data['face_labels_2d'][view_name]:
            assert 0 <= lbl['x'] < 160 and 0 <= lbl['y'] < 120
    part = KenformaRunner().run(str(repo / rel_path)).part
    pngs, _labels, _bbox, used_occ = render_annotated_views(part, views=views, use_occ=True, width=120, height=90)
    assert used_occ is True and len(pngs) == 5


def test_d_live_occ_fillet_probe_and_assembly_mtv_separation(tmp_path: Path):
    """(d) Live OCC probe_max_fillet_radius + diagnose_assembly_issues MTV clash fix."""
    pytest.importorskip('OCC.Core.BRepCheck')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    part = Part(name='OverFillet', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='base')
    def base(sk):
        sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name='r')
        return sk

    part.extrude(base, depth=10.0 * mm, name='Block')
    part.fillet(part.named_face('Block.top'), radius=12.0 * mm, name='BigRound')
    hint = probe_max_fillet_radius(part, use_occ=True)
    assert hint.code == 'FILLET_RADIUS_EXCEEDS_MAX' and hint.metrics['probe_mode'] == 'occ'
    rec_mm = float(hint.metrics['recommended_radius_mm'])
    assert 0.5 < rec_mm < 10.0
    part.get_feature('BigRound').params['radius_si'] = rec_mm * 1e-3
    solid, _ = FeatureEvaluator(part).evaluate()
    assert bool(BRepCheck_Analyzer(solid).IsValid()) is True

    box_file = _write_part(
        tmp_path / 'box.kenforma',
        "part = Part(name='Cube', units=UnitSystem('mm', 'degree'), material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def s(sk):\n"
        "    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name='r')\n"
        "    return sk\n"
        "part.extrude(s, depth=20.0 * mm, name='Box')\n",
    )
    asm = Assembly(name='ClashAsm', units=UnitSystem('mm', 'degree'))
    a, b = asm.insert(str(box_file), name='A'), asm.insert(str(box_file), name='B')
    a.set_pose(0 * mm, 0 * mm, 0 * mm)
    b.set_pose(12 * mm, 0 * mm, 0 * mm)
    clash = next(h for h in diagnose_assembly_issues(asm) if h.code == 'ASSEMBLY_CLASH_PENETRATION')
    dx, dy, dz = clash.metrics['translate_mm']
    b.set_pose((12.0 + dx + 1.0) * mm, dy * mm, dz * mm)
    assert [h for h in diagnose_assembly_issues(asm) if h.code == 'ASSEMBLY_CLASH_PENETRATION'] == []


def test_e_chained_autonomous_agent_loop_live_occ(tmp_path: Path):
    """(e) End-to-end: Part.param -> optimize_part -> diagnose_part -> inspect_part -> export_step."""
    pytest.importorskip('OCC.Core.STEPControl')
    diff = DifferentiablePart(
        lambda pts, p, be: sdf_box(pts, (0.5 * p['L'], 0.010, 0.005), center=(0.5 * p['L'], 0.010, 0.005), backend=be),
        bbox=((-0.005, -0.005, -0.005), (0.055, 0.025, 0.015)), resolution=18, tau=1.0e-3,
    )
    opt = optimize_part(
        None, {'L': 0.024},
        lambda p, be: ((diff.volume(p, backend=be) - 0.040 * 0.020 * 0.010) * 1e5) ** 2,
        bounds={'L': (0.015, 0.050)}, backend='numpy', max_iter=50, lr=0.002,
    )
    l_mm = round(opt.best_params['L'] * 1000.0, 2)
    pfile = _write_part(
        tmp_path / 'agent_bracket.kenforma',
        "part = Part(name='AgentBracket', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        f"L = part.param('length', {l_mm} * mm, bounds=(15 * mm, 50 * mm))\n"
        "@part.sketch(part.XY_plane)\n"
        "def s(sk):\n"
        "    sk.polyline([(0*mm, 0*mm), (L, 0*mm), (L, 20*mm), (0*mm, 20*mm)], name='r')\n"
        "    return sk\n"
        "part.extrude(s, depth=10.0 * mm, name='Body')\n",
    )
    assert diagnose_part_source(pfile.read_text(encoding='utf-8'), use_occ=True).ok is True
    run = KenformaRunner().run(str(pfile), params=parse_param_overrides([f'length={l_mm}mm']))
    assert run.success and run.part is not None
    report = inspect_part_visual(run.part, use_occ=True, width=120, height=90)
    assert report.brep_valid is True and report.volume_mm3 > 0.0
    step_out = tmp_path / 'agent_bracket.step'
    assert export_step(run.part, str(step_out)).success
    assert _read_step_volume_and_valid(step_out)[0] is True
