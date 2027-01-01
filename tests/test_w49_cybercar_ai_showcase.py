"""Plain-tier tests for Wave 49 PR 3/3: AI Engineering Showcase & CyberCar Benchmark CLI."""

from __future__ import annotations

import json
import re
from pathlib import Path

from scripts.run_cybercar_ai_loop_benchmark import main

REPO_ROOT = Path(__file__).resolve().parent.parent
DOC_PATH = REPO_ROOT / 'docs' / 'AI_DESIGN_LOOP_CYBERCAR.md'


def _write_box_part(path: Path, name: str, size_mm: float = 20.0) -> None:
    src = f"""# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name={name!r},
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
s = {size_mm!r} * mm
z = 0.0 * mm

@part.sketch(part.XY_plane, name='Base')
def base(sk):
    sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='outline')
    return sk

part.extrude(base, depth=s, name='Box')
"""
    path.write_text(src, encoding='utf-8')


def test_benchmark_mode_part_workers_and_out_json(tmp_path: Path) -> None:
    out_json = tmp_path / 'part_report.json'
    png_dir = tmp_path / 'pngs'

    rc = main([
        '--mode', 'part',
        '--workers', '2',
        '--max-evals', '6',
        '--method', 'coordinate',
        '--render-png', str(png_dir),
        '--out-json', str(out_json),
    ])
    assert rc == 0
    assert out_json.is_file()

    data = json.loads(out_json.read_text(encoding='utf-8'))
    assert data['mode'] == 'part'
    assert data['workers'] == 2
    assert data['feasible'] is True
    assert data['n_evals'] == 6
    assert set(data['best_params'].keys()) == {'flange_thickness', 'rib_height', 'hole_spacing'}
    assert data['rendered_pngs']['ok'] is True
    png_files = [Path(p) for p in data['rendered_pngs']['files']]
    assert len(png_files) >= 1
    for png_file in png_files:
        assert png_file.is_file()
        assert png_file.read_bytes().startswith(b'\x89PNG')


def test_benchmark_mode_assembly_on_bundled_two_part_assembly(tmp_path: Path) -> None:
    part_a = tmp_path / 'block_a.kenforma'
    part_b = tmp_path / 'block_b.kenforma'
    _write_box_part(part_a, 'block_a', 20.0)
    _write_box_part(part_b, 'block_b', 20.0)

    asm_path = tmp_path / 'two_part_asm.kenforma'
    asm_src = """# Classification: UNCONTROLLED
from pathlib import Path
from kenforma.assembly import Assembly
from kenforma.units import mm

_HERE = Path(__file__).resolve().parent
assembly = Assembly(name='TwoPartBenchmarkAsm')
inst_a = assembly.insert(_HERE / 'block_a.kenforma', name='BlockA')
inst_a.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm)
inst_b = assembly.insert(_HERE / 'block_b.kenforma', name='BlockB')
inst_b.set_pose(100.0 * mm, 0.0 * mm, 0.0 * mm)
assembly.mate_fixed(inst_a, name='FixA')
assembly.mate_fixed(inst_b, name='FixB')
"""
    asm_path.write_text(asm_src, encoding='utf-8')
    out_json = tmp_path / 'asm_report.json'

    rc = main([
        '--mode', 'assembly',
        '--source', str(asm_path),
        '--out-json', str(out_json),
    ])
    assert rc == 0
    assert out_json.is_file()

    data = json.loads(out_json.read_text(encoding='utf-8'))
    assert data['mode'] == 'assembly'
    assert data['assembly_name'] == 'TwoPartBenchmarkAsm'
    assert data['ok'] is True
    assert data['n_leaf_instances'] == 2
    assert data['n_aabb_boxes'] == 2
    assert data['n_mates'] == 2
    assert data['solve']['backend'] == 'sparse_se3'
    assert data['clash_backend'] in ('cpp_openmp', 'numpy_fallback')
    assert data['clash_pair_count'] == 0
    assert data['errors'] == []


def test_ai_design_loop_cybercar_doc_exists_and_links_resolve() -> None:
    assert DOC_PATH.is_file()
    text = DOC_PATH.read_text(encoding='utf-8')
    for required_token in (
        'Part.param',
        'run_design_loop',
        'sparse_se3',
        'inspect_part',
        'kenforma export',
        'kenforma draw',
        'CyberCar_6x4_FullVehicle',
    ):
        assert required_token in text, f'Missing expected token {required_token!r} in {DOC_PATH.name}'

    links = re.findall(r'\[[^\]]+\]\(([^)]+)\)', text)
    assert len(links) >= 2
    for target in links:
        if target.startswith(('http://', 'https://', '#')):
            continue
        resolved = (DOC_PATH.parent / target).resolve()
        assert resolved.exists(), f'Broken markdown link {target!r} in {DOC_PATH.name}'
