"""Tests for Wave 20: 120-part large-assembly instanced GLB/STEP export & scale."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import time

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly._instanced_export import (
    export_assembly_glb_instanced,
    export_assembly_step_dedup,
)
from kenforma.assembly.clash import (
    find_clashes,
    last_broadphase_method,
    last_eval_cache_stats,
)
from kenforma.runner import run_export_subcommand
from kenforma.units import UnitSystem, degree, mm

_PART_TMPL = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='{name}',
    units=UnitSystem('mm', 'degree'),
    material=Material.{mat}(),
    registry=ColorRegistry(),
)
@part.sketch(part.XY_plane, name='prof')
def prof(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), ({w:.1f} * mm, 0.0 * mm), ({w:.1f} * mm, {d:.1f} * mm), (0.0 * mm, {d:.1f} * mm)])
    return sk
part.extrude(prof, depth={h:.1f} * mm, name='Body')
"""

_SUBASM_6_PARTS = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, degree, mm

assembly = Assembly(name='cell_6', units=UnitSystem(length=mm, angle=degree))
for idx in range(6):
    inst = assembly.insert(f'part_{idx}.kenforma', name=f'p{idx}')
    inst.translate(float(idx * 40.0) * mm, 0.0 * mm, 0.0 * mm)
"""


def _parse_glb(glb_path: Path) -> tuple[dict, bytes]:
    raw = glb_path.read_bytes()
    magic, version, total_len = struct.unpack_from('<4sII', raw, 0)
    assert magic == b'glTF'
    assert version == 2
    assert total_len == len(raw)
    j_len, j_type = struct.unpack_from('<II', raw, 12)
    assert j_type == 0x4E4F534A
    gltf = json.loads(raw[20 : 20 + j_len].decode('utf-8'))
    b_off = 20 + j_len
    b_len, b_type = struct.unpack_from('<II', raw, b_off)
    assert b_type == 0x004E4942
    bin_data = raw[b_off + 8 : b_off + 8 + b_len]
    return gltf, bin_data


def _build_120_part_assembly(tmp_path: Path, *, with_clashes: bool = False) -> Assembly:
    specs = [
        ('part_0', 'aluminum', 20.0, 20.0, 10.0),
        ('part_1', 'steel', 16.0, 16.0, 12.0),
        ('part_2', 'titanium', 14.0, 18.0, 8.0),
        ('part_3', 'aluminum', 12.0, 12.0, 14.0),
        ('part_4', 'steel', 18.0, 10.0, 10.0),
        ('part_5', 'carbon_fiber', 15.0, 15.0, 6.0),
    ]
    for name, mat, w, d, h in specs:
        (tmp_path / f'{name}.kenforma').write_text(
            _PART_TMPL.format(name=name, mat=mat, w=w, d=d, h=h),
            encoding='utf-8',
        )
    (tmp_path / 'cell_6.kenforma').write_text(_SUBASM_6_PARTS, encoding='utf-8')

    asm = Assembly(name='scale_120', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    subs = []
    # 20 nested subassemblies x 6 unique parts = 120 leaf instances
    for row in range(20):
        sub = asm.insert_assembly('cell_6.kenforma', name=f'cell_{row:02d}', flexible=(row % 4 == 1))
        sub.translate(0.0 * mm, float(row * 50.0) * mm, 0.0 * mm)
        subs.append(sub)

    if with_clashes:
        # 2 deliberate clashes between adjacent cells
        subs[1].instance('p0').translate(5.0 * mm, -45.0 * mm, 2.0 * mm)
        subs[5].instance('p2').translate(3.0 * mm, -46.0 * mm, 1.0 * mm)
    return asm


def test_120_part_instanced_glb_plain_and_cli_export(tmp_path: Path):
    """Plain-tier 120-part instanced GLB shares 6 meshes across 120 nodes + CLI export works."""
    asm = _build_120_part_assembly(tmp_path)
    out_glb = tmp_path / 'scale_120_plain.glb'
    res = export_assembly_glb_instanced(asm, out_glb, use_occ=False)

    assert res.instance_count == 120
    assert res.unique_mesh_count == 6
    assert res.used_occ is False
    assert out_glb.is_file() and out_glb.stat().st_size == res.glb_byte_length

    gltf, _bin = _parse_glb(out_glb)
    assert len(gltf['meshes']) == 6
    assert len(gltf['nodes']) == 120
    assert len(gltf['bufferViews']) == 18
    assert len(gltf['accessors']) == 18
    assert all(len(n['matrix']) == 16 and 0 <= n['mesh'] < 6 for n in gltf['nodes'])
    # Verify cell_01.p0 translation column (indices 12,13,14 in column-major matrix):
    # CAD (0, 50 mm, 0) -> glTF 2.0 metres Y-up (x, z, -y) = (0.0, 0.0, -0.05) m
    node_c1_p0 = next(n for n in gltf['nodes'] if n['name'] == 'cell_01.p0')
    assert node_c1_p0['matrix'][12:15] == pytest.approx([0.0, 0.0, -0.05], abs=1e-5)

    # CLI kenforma export <asm.kenforma> --format glb
    asm_file = tmp_path / 'cli_asm.kenforma'
    asm_file.write_text(
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, degree, mm\n"
        "assembly = Assembly(name='cli_asm', units=UnitSystem(length=mm, angle=degree))\n"
        "for k in range(3):\n"
        "    s = assembly.insert_assembly('cell_6.kenforma', name=f'c{k}')\n"
        "    s.translate(0.0 * mm, float(k * 50.0) * mm, 0.0 * mm)\n",
        encoding='utf-8',
    )
    cli_glb = tmp_path / 'cli_out.glb'
    rc = run_export_subcommand(argparse.Namespace(file=str(asm_file), format='glb', out=str(cli_glb)))
    assert rc == 0
    cli_gltf, _ = _parse_glb(cli_glb)
    assert len(cli_gltf['meshes']) == 6
    assert len(cli_gltf['nodes']) == 18


def test_zero_occ_import_hygiene_instanced_export():
    code = (
        'import sys, kenforma.assembly._instanced_export; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_120_part_instanced_glb_step_clash_and_sparse_se3(tmp_path: Path):
    """Live-OCC 120-part nested assembly: instanced GLB, deduplicated STEP, clash & sparse_se3."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    asm = _build_120_part_assembly(tmp_path, with_clashes=True)

    # 1. Live-OCC instanced GLB export
    out_glb = tmp_path / 'scale_120_occ.glb'
    t0 = time.perf_counter()
    glb_res = asm.export_glb(out_glb, use_occ=True)
    glb_ms = (time.perf_counter() - t0) * 1000.0
    assert glb_res.used_occ is True
    assert glb_res.instance_count == 120
    assert glb_res.unique_mesh_count == 6
    gltf, _ = _parse_glb(out_glb)
    assert len(gltf['meshes']) == 6
    assert len(gltf['nodes']) == 120

    # 2. Deduplicated STEP export (120 instances from 6 unique B-Rep evaluations)
    out_step = tmp_path / 'scale_120.step'
    t1 = time.perf_counter()
    step_path, n_inst, n_unique = export_assembly_step_dedup(asm, out_step)
    step_ms = (time.perf_counter() - t1) * 1000.0
    assert step_path == out_step and out_step.stat().st_size > 10_000
    assert n_inst == 120
    assert n_unique == 6

    # 3. Broad-phase GPU/vectorized clash detection on 120 parts (7,140 pairs)
    t2 = time.perf_counter()
    clashes = find_clashes(asm, broadphase='gpu_aabb')
    clash_ms = (time.perf_counter() - t2) * 1000.0
    assert last_broadphase_method() == 'gpu_aabb'
    assert len(clashes) == 2
    stats = last_eval_cache_stats()
    assert stats is not None and stats.unique_evaluations == 6 and stats.cache_hits >= 114

    # 4. sparse_se3 solve on nested rigid subassemblies
    solve_asm = Assembly(name='solve_sub', units=UnitSystem(length=mm, angle=degree), base_path=tmp_path)
    anchor = solve_asm.insert('part_0.kenforma', name='Anchor')
    anchor.fixed()
    solve_asm.mate_fixed(anchor)
    sub0 = solve_asm.insert_assembly('cell_6.kenforma', name='Sub0', flexible=False)
    solve_asm.mate_aligned(anchor.axis('X'), sub0.axis('p0', 'X'), name='AX')
    solve_asm.mate_aligned(anchor.axis('Y'), sub0.axis('p0', 'Y'), name='AY')
    solve_asm.mate_aligned(anchor.axis('Z'), sub0.axis('p0', 'Z'), name='AZ')
    solve_asm.mate_distance(anchor.face('+Y'), sub0.face('p0', '+Y'), 60.0 * mm, name='DY')
    solve_asm.mate_coincident(anchor.face('+X'), sub0.face('p0', '+X'), name='CX')
    solve_asm.mate_coincident(anchor.face('+Z'), sub0.face('p0', '+Z'), name='CZ')
    sres = solve_asm.solve(backend='sparse_se3', tol=1e-7, max_iter=100)
    assert sres.converged is True
    assert sub0.instance('p0').transform[1, 3] == pytest.approx(0.060, abs=1e-4)

    print(
        f'120-part scale: glb={glb_ms:.1f} ms ({glb_res.glb_byte_length / 1024:.1f} KB, 6 meshes/120 nodes), '
        f'step={step_ms:.1f} ms (6 evals/120 solids), clash={clash_ms:.1f} ms (2 hits/7140 pairs)'
    )
