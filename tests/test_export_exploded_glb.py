"""Tests for Real OCC B-Rep Exploded Assembly -> Multi-Node glTF/GLB & OBJ Exporter."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.assembly.exploded_view import ExplodeStep
from kenforma.color import ColorRegistry
from kenforma.export.exploded_export import (
    ExplodedExportResult,
    export_exploded_assembly,
)
from kenforma.export.gltf import GltfMeshInstance, read_glb_summary
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _unit_cube_mesh(size_mm: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    s = float(size_mm)
    verts = np.array(
        [
            [0.0, 0.0, 0.0], [s, 0.0, 0.0], [s, s, 0.0], [0.0, s, 0.0],
            [0.0, 0.0, s], [s, 0.0, s], [s, s, s], [0.0, s, s],
        ],
        dtype=np.float32,
    )
    tris = np.array(
        [
            [0, 2, 1], [0, 3, 2],
            [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4],
            [2, 3, 7], [2, 7, 6],
            [1, 2, 6], [1, 6, 5],
            [3, 0, 4], [3, 4, 7],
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
    s, z = size_mm * mm, 0.0 * mm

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
    """Importing kenforma.export.exploded_export pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.export.exploded_export as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "export_exploded_assembly")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_plain_auto_explosion_glb_and_obj_progress_0_vs_1(tmp_path: Path) -> None:
    """Auto-explosion separates stacked cubes at progress=1.0 in both GLB and OBJ+MTL."""
    verts, tris = _unit_cube_mesh(10.0)
    t_top = np.eye(4, dtype=np.float64)
    t_top[:3, 3] = [0.0, 0.0, 10.0]  # touching at z=10 mm

    instances = [
        GltfMeshInstance(name='base', vertices=verts, triangles=tris, color_rgba=(0.7, 0.7, 0.7, 1.0)),
        GltfMeshInstance(name='lid', vertices=verts, triangles=tris, transform_4x4=t_top, color_rgba=(0.2, 0.6, 0.9, 1.0)),
    ]

    # progress=0.0 -> touching (not separated)
    r0 = export_exploded_assembly(instances, tmp_path / 'asm_0.glb', fmt='glb', progress=0.0, gap_mm=20.0)
    assert isinstance(r0, ExplodedExportResult)
    assert r0.separated_all_pairs is False
    assert r0.instance_count == 2
    assert r0.byte_length > 100

    # progress=1.0 -> cleanly separated by >= 20 mm
    r1 = export_exploded_assembly(instances, tmp_path / 'asm_1.glb', fmt='glb', progress=1.0, gap_mm=20.0)
    assert r1.separated_all_pairs is True
    assert r1.min_gap_mm >= 19.9
    assert len(r1.trails) >= 1
    assert '"separated_all_pairs": true' in json.dumps(r1.to_dict())

    s0 = read_glb_summary(tmp_path / 'asm_0.glb')
    s1 = read_glb_summary(tmp_path / 'asm_1.glb')
    assert s0['node_names'] == ['base', 'lid']
    assert s1['node_names'] == ['base', 'lid']
    assert s1['byte_count'] == r1.byte_length

    # OBJ + MTL export at progress=1.0
    r_obj = export_exploded_assembly(instances, tmp_path / 'asm_1.obj', fmt='obj', progress=1.0, gap_mm=20.0)
    assert r_obj.format == 'obj'
    assert r_obj.separated_all_pairs is True
    assert Path(r_obj.out_path).exists()
    assert Path(r_obj.out_path).with_suffix('.mtl').exists()
    obj_text = Path(r_obj.out_path).read_text(encoding='utf-8')
    assert 'o base' in obj_text and 'o lid' in obj_text
    # Lid base shifted from z=10 to z=30 (gap=20 mm)
    assert '30.000000' in obj_text


def test_custom_explode_step_and_invalid_args_refused(tmp_path: Path) -> None:
    """Custom ExplodeStep scales linearly with progress; bad fmt/progress raise."""
    verts, tris = _unit_cube_mesh(10.0)
    instances = [
        GltfMeshInstance(name='p1', vertices=verts, triangles=tris),
        GltfMeshInstance(name='p2', vertices=verts, triangles=tris),
    ]
    steps = [ExplodeStep(instance_names=('p2',), direction=(1.0, 0.0, 0.0), distance=40.0 * mm)]

    r_half = export_exploded_assembly(instances, tmp_path / 'half.glb', fmt='glb', steps=steps, progress=0.5)
    assert r_half.separated_all_pairs is True
    assert r_half.min_gap_mm == pytest.approx(10.0, abs=1e-3)

    with pytest.raises(ValueError, match='fmt'):
        export_exploded_assembly(instances, tmp_path / 'bad.stl', fmt='stl')
    with pytest.raises(ValueError, match='progress'):
        export_exploded_assembly(instances, tmp_path / 'bad.glb', progress=1.5)
    with pytest.raises(TypeError, match='progress'):
        export_exploded_assembly(instances, tmp_path / 'bad.glb', progress=True)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Real OCC Assembly test
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_real_assembly_exploded_glb_export(tmp_path: Path) -> None:
    """Real Kenforma OCC Assembly -> exploded multi-node GLB with separated_all_pairs."""
    units = UnitSystem('mm', 'degree')
    part_a = _make_box_part('lower_housing', size_mm=20.0)
    part_b = _make_box_part('upper_cap', size_mm=20.0)

    asm = Assembly('stacked_box_asm', units, base_path=tmp_path)
    i1 = PartInstance(name='lower_housing', source_path=Path('a.kenforma'), part=part_a, units=units)
    i2 = PartInstance(name='upper_cap', source_path=Path('b.kenforma'), part=part_b, units=units)
    T_top = np.eye(4, dtype=float)
    T_top[:3, 3] = [0.0, 0.0, 0.020]  # touching at z = 20 mm (0.020 m)
    i2.transform = T_top
    asm._instances.extend([i1, i2])

    res = export_exploded_assembly(
        asm,
        tmp_path / 'exploded_occ.glb',
        fmt='glb',
        progress=1.0,
        primary_axis=(0.0, 0.0, 1.0),
        gap_mm=25.0,
    )
    assert res.format == 'glb'
    assert res.instance_count == 2
    assert res.separated_all_pairs is True
    assert res.min_gap_mm >= 24.9
    summary = read_glb_summary(res.out_path)
    assert summary['node_names'] == ['lower_housing', 'upper_cap']
    assert summary['total_triangles'] >= 24
