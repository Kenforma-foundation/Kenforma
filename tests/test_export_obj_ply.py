"""Tests for Per-Instance Wavefront OBJ (+MTL) & Binary PLY Mesh Exporters."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.color import ColorRegistry
from kenforma.export.gltf import GltfMeshInstance
from kenforma.export.obj_ply import (
    ObjExportResult,
    PlyExportResult,
    export_binary_ply,
    export_obj,
    export_ply,
    read_binary_ply_summary,
)
from kenforma.export.step import ITARViolationError
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _tetra_mesh() -> tuple[np.ndarray, np.ndarray]:
    verts = np.array(
        [
            [0.0, 0.0, 0.0],
            [10.0, 0.0, 0.0],
            [0.0, 10.0, 0.0],
            [0.0, 0.0, 10.0],
        ],
        dtype=np.float32,
    )
    tris = np.array(
        [
            [0, 2, 1],
            [0, 1, 3],
            [1, 2, 3],
            [2, 0, 3],
        ],
        dtype=np.uint32,
    )
    return verts, tris


def _make_box_part(name: str, size_mm: float = 20.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    s = size_mm * mm
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='outline')
        return sk

    part.extrude(profile, depth=size_mm * mm, name='Block')
    return part


# ---------------------------------------------------------------------------
# Plain (non-OCC) tests
# ---------------------------------------------------------------------------


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.export.obj_ply pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.export.obj_ply as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "export_obj") and hasattr(m, "export_binary_ply")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_multi_instance_obj_mtl_roundtrip_and_transforms(tmp_path: Path) -> None:
    """Multi-instance OBJ+MTL writes grouped objects, Kd colors & world-shifted vertices."""
    verts, tris = _tetra_mesh()
    shift = np.eye(4, dtype=np.float64)
    shift[:3, 3] = [100.0, 25.0, -5.0]

    inst_a = GltfMeshInstance(
        name='housing_a',
        vertices=verts,
        triangles=tris,
        color_rgba=(0.8, 0.2, 0.1, 1.0),
        material_name='red_anodize',
    )
    inst_b = GltfMeshInstance(
        name='cover_b',
        vertices=verts,
        triangles=tris,
        color_rgba=(0.1, 0.5, 0.9, 1.0),
        transform_4x4=shift,
        material_name='blue_anodize',
    )

    obj_path = tmp_path / 'assembly.obj'
    res = export_obj([inst_a, inst_b], obj_path, write_mtl=True)
    assert isinstance(res, ObjExportResult)
    assert res.object_names == ('housing_a', 'cover_b')
    assert res.material_names == ('red_anodize', 'blue_anodize')
    assert res.total_vertices == 8
    assert res.total_triangles == 8
    assert res.mtl_path is not None and Path(res.mtl_path).exists()
    assert '"total_triangles": 8' in json.dumps(res.to_dict())

    obj_text = obj_path.read_text(encoding='utf-8')
    assert 'mtllib assembly.mtl' in obj_text
    assert 'o housing_a' in obj_text
    assert 'o cover_b' in obj_text
    assert 'usemtl red_anodize' in obj_text
    assert 'usemtl blue_anodize' in obj_text
    # Second instance vertex 0 is shifted to (100, 25, -5) and 1-indexed faces start at 5
    assert 'v 100.000000 25.000000 -5.000000' in obj_text
    assert 'f 5//5 7//7 6//6' in obj_text

    mtl_text = Path(res.mtl_path).read_text(encoding='utf-8')
    assert 'newmtl red_anodize' in mtl_text
    assert 'Kd 0.800000 0.200000 0.100000' in mtl_text
    assert 'newmtl blue_anodize' in mtl_text
    assert 'Kd 0.100000 0.500000 0.900000' in mtl_text

    # Without MTL
    no_mtl_res = export_obj([inst_a], tmp_path / 'plain.obj', write_mtl=False)
    assert no_mtl_res.mtl_path is None
    assert no_mtl_res.mtl_byte_count == 0
    assert 'mtllib' not in (tmp_path / 'plain.obj').read_text(encoding='utf-8')


def test_binary_ply_with_and_without_colors_and_truncation_check(tmp_path: Path) -> None:
    """Binary PLY writes exact little-endian header & payload with/without RGB colors."""
    verts, tris = _tetra_mesh()

    # Without colors
    p_plain = tmp_path / 'plain.ply'
    r_plain = export_binary_ply(verts, tris, p_plain)
    assert isinstance(r_plain, PlyExportResult)
    assert r_plain.has_vertex_colors is False
    s_plain = read_binary_ply_summary(p_plain)
    assert s_plain['format'] == 'binary_little_endian 1.0'
    assert s_plain['vertex_count'] == 4
    assert s_plain['triangle_count'] == 4
    assert s_plain['has_vertex_colors'] is False
    assert s_plain['payload_bytes'] == 4 * 12 + 4 * 13
    assert s_plain['byte_count'] == r_plain.byte_count

    # With per-vertex RGB colors
    colors = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255], [200, 200, 50]], dtype=np.uint8)
    p_col = tmp_path / 'colored.ply'
    r_col = export_binary_ply(verts, tris, p_col, colors_rgb=colors)
    assert r_col.has_vertex_colors is True
    s_col = read_binary_ply_summary(p_col)
    assert s_col['has_vertex_colors'] is True
    assert s_col['payload_bytes'] == 4 * 15 + 4 * 13
    assert '"has_vertex_colors": true' in json.dumps(r_col.to_dict())

    # Truncated binary PLY is rejected
    p_bad = tmp_path / 'truncated.ply'
    p_bad.write_bytes(p_col.read_bytes()[:-5])
    with pytest.raises(ValueError, match='payload size mismatch'):
        read_binary_ply_summary(p_bad)


def test_itar_gate_refuses_controlled_part(tmp_path: Path) -> None:
    """ITAR-classified Part is refused by export_obj unless allow_itar=True."""
    part = _make_box_part('itar_part')
    part._classification = 'ITAR'
    with pytest.raises(ITARViolationError):
        export_obj(part, tmp_path / 'blocked.obj')


# ---------------------------------------------------------------------------
# Real OCC Part & Assembly tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_part_and_assembly_export_obj_mtl_and_ply(tmp_path: Path) -> None:
    """Export real OCC Part & multi-instance Assembly to OBJ+MTL and binary PLY."""
    part = _make_box_part('bracket_block', size_mm=20.0)

    part_obj = export_obj(part, tmp_path / 'part.obj', write_mtl=True)
    assert part_obj.total_vertices >= 8
    assert part_obj.total_triangles >= 12
    assert part_obj.object_names == ('bracket_block',)
    assert Path(part_obj.obj_path).exists()
    assert part_obj.mtl_path is not None and Path(part_obj.mtl_path).exists()

    # Multi-instance Assembly
    units = UnitSystem('mm', 'degree')
    asm = Assembly('pair_asm', units, base_path=tmp_path)
    i1 = PartInstance(name='left_block', source_path=Path('block.kenforma'), part=part, units=units)
    i2 = PartInstance(name='right_block', source_path=Path('block.kenforma'), part=part, units=units)
    T = np.eye(4, dtype=float)
    T[:3, 3] = [0.05, 0.0, 0.0]  # 50 mm shift in SI metres
    i2.transform = T
    asm._instances.extend([i1, i2])

    asm_obj = export_obj(asm, tmp_path / 'asm.obj', write_mtl=True)
    assert asm_obj.object_names == ('left_block', 'right_block')
    assert asm_obj.total_triangles == 2 * part_obj.total_triangles
    obj_text = (tmp_path / 'asm.obj').read_text(encoding='utf-8')
    assert 'o left_block' in obj_text
    assert 'o right_block' in obj_text

    asm_ply = export_ply(asm, tmp_path / 'asm.ply')
    summary = read_binary_ply_summary(asm_ply.path)
    assert summary['vertex_count'] == asm_obj.total_vertices
    assert summary['triangle_count'] == asm_obj.total_triangles
    assert summary['has_vertex_colors'] is True
