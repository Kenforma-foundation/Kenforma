"""Tests for binary STL & 3MF mesh exporter + OCC TopoDS_Shape tessellation bridge."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.additive import estimate_am_build
from kenforma.additive.export_3mf_stl import (
    export_3mf,
    export_binary_stl,
    read_3mf_summary,
    read_binary_stl,
    tessellate_occ_shape,
)


def _unit_cube_mesh(size_mm: float = 20.0):
    s = float(size_mm)
    verts = np.array([
        [0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0],
        [0, 0, s], [s, 0, s], [s, s, s], [0, s, s],
    ], dtype=np.float64)
    tris = np.array([
        [0, 2, 1], [0, 3, 2],  # bottom (-Z)
        [4, 5, 6], [4, 6, 7],  # top (+Z)
        [0, 1, 5], [0, 5, 4],  # front (-Y)
        [2, 3, 7], [2, 7, 6],  # back (+Y)
        [0, 4, 7], [0, 7, 3],  # left (-X)
        [1, 2, 6], [1, 6, 5],  # right (+X)
    ], dtype=np.int64)
    return verts, tris


def test_binary_stl_roundtrip_on_cube(tmp_path):
    verts, tris = _unit_cube_mesh(20.0)
    stl_path = tmp_path / 'cube.stl'
    res = export_binary_stl(verts, tris, stl_path, header_text='Kenforma Cube Test')

    assert res.triangle_count == 12
    assert res.byte_count == 84 + 50 * 12
    assert res.to_dict()['triangle_count'] == 12

    parsed = read_binary_stl(stl_path)
    assert parsed['header_text'] == 'Kenforma Cube Test'
    assert parsed['triangle_count'] == 12
    assert parsed['byte_count'] == 684
    assert parsed['triangle_vertices'].shape == (12, 3, 3)
    # All unit normals have length 1.0
    norms = np.linalg.norm(parsed['normals'], axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)


def test_3mf_zip_xml_roundtrip_and_escaping(tmp_path):
    verts, tris = _unit_cube_mesh(10.0)
    out_3mf = tmp_path / 'part.3mf'
    res = export_3mf(
        verts,
        tris,
        out_3mf,
        part_name='Bracket & Mount <Rev A>',
        unit='millimeter',
        metadata={'Designer': 'Kenforma', 'Notes': 'A < B & C > D'},
    )
    assert res.vertex_count == 8
    assert res.triangle_count == 12

    summary = read_3mf_summary(out_3mf)
    assert summary.part_name == 'Bracket & Mount <Rev A>'
    assert summary.unit == 'millimeter'
    assert summary.vertex_count == 8
    assert summary.triangle_count == 12
    assert summary.metadata['Designer'] == 'Kenforma'
    assert summary.metadata['Notes'] == 'A < B & C > D'
    assert summary.to_dict()['triangle_count'] == 12


def test_invalid_mesh_and_unit_refusals(tmp_path):
    verts, tris = _unit_cube_mesh(10.0)
    with pytest.raises(ValueError, match='shape'):
        export_binary_stl(verts[:2], tris, tmp_path / 'bad.stl')
    with pytest.raises(ValueError, match='out of bounds'):
        export_binary_stl(verts, np.array([[0, 1, 99]]), tmp_path / 'bad2.stl')
    with pytest.raises(ValueError, match='Unsupported 3MF unit'):
        export_3mf(verts, tris, tmp_path / 'bad.3mf', unit='furlong')
    with pytest.raises(ValueError, match='must not be None'):
        tessellate_occ_shape(None)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.additive.export_3mf_stl import export_binary_stl, export_3mf, tessellate_occ_shape\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


@pytest.mark.occ
def test_occ_box_tessellate_export_and_am_build_estimate(tmp_path):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    verts, tris = tessellate_occ_shape(box, linear_deflection_mm=0.2)

    assert verts.ndim == 2 and verts.shape[1] == 3
    assert tris.shape[0] >= 12
    assert np.min(verts, axis=0) == pytest.approx([0.0, 0.0, 0.0], abs=1e-6)
    assert np.max(verts, axis=0) == pytest.approx([40.0, 30.0, 20.0], abs=1e-6)

    stl_res = export_binary_stl(verts, tris, tmp_path / 'occ_box.stl')
    assert read_binary_stl(tmp_path / 'occ_box.stl')['triangle_count'] == stl_res.triangle_count

    mf_res = export_3mf(verts, tris, tmp_path / 'occ_box.3mf', part_name='OCC_Box_40x30x20')
    mf_back = read_3mf_summary(tmp_path / 'occ_box.3mf')
    assert mf_back.vertex_count == mf_res.vertex_count
    assert mf_back.triangle_count == mf_res.triangle_count

    # Bridge directly into estimate_am_build
    est = estimate_am_build(verts, tris, process='fdm_pla', infill_ratio=0.2)
    assert est.part_mass_g > 0.0
    assert est.build_time_hr > 0.0
