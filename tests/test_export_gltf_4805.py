"""Tests for per-instance glTF 2.0 / GLB mesh exporter (Issue #4805)."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.export import (
    GltfExportResult,
    GltfMeshInstance,
    ITARViolationError,
    export_glb,
    export_gltf,
    read_glb_summary,
)


def _cube_mesh(size: float = 0.02):
    s = float(size)
    verts = np.array([
        [0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0],
        [0, 0, s], [s, 0, s], [s, s, s], [0, s, s],
    ], dtype=np.float32)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],
        [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6],
        [0, 4, 7], [0, 7, 3],
        [1, 2, 6], [1, 6, 5],
    ], dtype=np.uint32)
    return verts, tris


def test_pure_python_per_instance_glb_and_gltf_roundtrip(tmp_path):
    verts, tris = _cube_mesh(0.05)
    t_shifted = np.eye(4, dtype=np.float64)
    t_shifted[:3, 3] = [0.10, 0.20, 0.30]

    instances = [
        GltfMeshInstance(
            name='base_plate',
            vertices=verts,
            triangles=tris,
            color_rgba=(0.8, 0.2, 0.2, 1.0),
            metallic=0.9,
            roughness=0.3,
            transform_4x4=np.eye(4),
            material_name='red_anodized',
        ),
        {
            'name': 'cover_lens',
            'vertices': verts,
            'triangles': tris,
            'color_rgba': (0.2, 0.6, 0.9, 0.5),
            'metallic': 0.0,
            'roughness': 0.1,
            'transform_4x4': t_shifted,
            'material_name': 'clear_pc',
        },
    ]

    glb_path = tmp_path / 'assembly.glb'
    res = export_glb(instances, glb_path)
    assert isinstance(res, GltfExportResult)
    assert res.format == 'glb'
    assert res.node_names == ('base_plate', 'cover_lens')
    assert res.node_count == 2
    assert res.material_count == 2
    assert res.total_vertices == 16
    assert res.total_triangles == 24
    assert res.byte_count % 4 == 0
    assert res.to_dict()['node_count'] == 2

    parsed = read_glb_summary(glb_path)
    assert parsed['format'] == 'glb'
    assert parsed['version'] == '2.0'
    assert parsed['node_names'] == ['base_plate', 'cover_lens']
    assert 'matrix' not in parsed['nodes'][0]  # identity omitted
    # Column-major translation sits at indices 12, 13, 14
    assert parsed['nodes'][1]['matrix'][12:15] == pytest.approx([0.10, 0.20, 0.30], abs=1e-6)
    assert parsed['materials'][0]['pbrMetallicRoughness']['baseColorFactor'] == pytest.approx([0.8, 0.2, 0.2, 1.0])
    assert parsed['materials'][1]['alphaMode'] == 'BLEND'

    # Embedded JSON .gltf roundtrip
    gltf_path = tmp_path / 'assembly.gltf'
    res_json = export_gltf(instances, gltf_path)
    assert res_json.format == 'gltf'
    parsed_json = read_glb_summary(gltf_path)
    assert parsed_json['format'] == 'gltf'
    assert parsed_json['node_names'] == ['base_plate', 'cover_lens']


def test_invalid_inputs_refused(tmp_path):
    with pytest.raises(TypeError, match='Expected Assembly, Part'):
        export_glb(12345, tmp_path / 'bad.glb')
    with pytest.raises(ValueError, match='deflection_mm'):
        export_glb([], tmp_path / 'bad.glb', deflection_mm=-1.0)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.export.gltf import GltfMeshInstance, export_glb, export_gltf, read_glb_summary\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


@pytest.mark.occ
def test_occ_part_assembly_and_itar_gate_export_glb(tmp_path):
    from kenforma.assembly import Assembly
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    def _make_box(name: str, mat: Material, size_mm: float):
        p = Part(name=name, units=UnitSystem('mm', 'degree'), material=mat, registry=ColorRegistry())

        @p.sketch(p.XY_plane)
        def prof(sk):
            s = size_mm * mm
            sk.polyline([(0 * mm, 0 * mm), (s, 0 * mm), (s, s), (0 * mm, s)], name='o')
            return sk

        p.extrude(prof, depth=size_mm * mm, name='Box')
        return p

    p_al = _make_box('housing', Material.aluminum(), 20.0)

    # 1. Single Part export
    part_glb = tmp_path / 'housing.glb'
    res_part = export_glb(p_al, part_glb, deflection_mm=0.2)
    assert res_part.node_names == ('housing',)
    assert res_part.total_triangles >= 12

    # 2. Multi-instance Assembly export preserving instance names, colors & transforms
    p_al_file = tmp_path / 'housing.kenforma'
    p_al_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="housing", units=UnitSystem("mm", "degree"), material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def prof(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(prof, depth=20*mm, name="Box")\n',
        encoding='utf-8',
    )
    p_st_file = tmp_path / 'shaft_block.kenforma'
    p_st_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="shaft_block", units=UnitSystem("mm", "degree"), material=Material.steel(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def prof(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm), (0*mm, 10*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(prof, depth=10*mm, name="Box")\n',
        encoding='utf-8',
    )

    asm = Assembly(name='demo_asm')
    i1 = asm.insert(str(p_al_file), name='housing_left')
    i2 = asm.insert(str(p_st_file), name='block_right')
    t2 = np.eye(4, dtype=np.float64)
    t2[:3, 3] = [0.05, 0.0, 0.0]  # 50 mm in SI meters
    i2.transform = t2
    _ = i1

    asm_glb = tmp_path / 'demo_asm.glb'
    res_asm = export_glb(asm, asm_glb, deflection_mm=0.2, units='m')
    assert res_asm.node_names == ('housing_left', 'block_right')
    summary = read_glb_summary(asm_glb)
    assert summary['node_names'] == ['housing_left', 'block_right']
    assert summary['nodes'][1]['matrix'][12:15] == pytest.approx([0.05, 0.0, 0.0], abs=1e-6)
    assert summary['materials'][0]['name'] != summary['materials'][1]['name']

    # 3. ITAR gate enforced
    p_al._classification = 'ITAR'
    with pytest.raises(ITARViolationError):
        export_glb(p_al, tmp_path / 'blocked.glb')
    res_override = export_glb(p_al, tmp_path / 'allowed.glb', allow_itar=True)
    assert res_override.node_count == 1
