"""Tests for the Generative Design (SIMP) -> Additive Manufacturing Mesh/STL/3MF Bridge."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.additive.export_3mf_stl import read_3mf_summary, read_binary_stl
from kenforma.fem.topology_opt import TopologyOptSpec, run_simp_topology_opt
from kenforma.fem.topopt_export import (
    TopOptMeshExportResult,
    export_topopt_for_am,
    extrude_topopt_to_mesh,
)
from kenforma.physics.mass_properties import compute_mesh_mass_properties


def test_zero_occ_qt_opengl_gmsh_import_probe():
    """Importing kenforma.fem.topopt_export must pull zero OCC, PyQt6, OpenGL, or gmsh."""
    code = (
        'import sys, kenforma.fem.topopt_export; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL", "gmsh"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_simp_to_watertight_mesh_stl_3mf_and_am_build_estimate(tmp_path):
    """End-to-end SIMP -> watertight mesh -> exact signed volume -> STL/3MF -> AM build estimate."""
    spec = TopologyOptSpec(nx=14, ny=6, volfrac=0.45, penal=3.0, rmin=1.5, max_iter=12, support='mbb_beam')
    opt = run_simp_topology_opt(spec)

    cell_mm = 2.5
    depth_mm = 8.0
    thresh = 0.5
    verts, tris = extrude_topopt_to_mesh(opt, cell_size_mm=cell_mm, extrusion_depth_mm=depth_mm, density_threshold=thresh)
    n_solid = int(np.sum(opt.density_grid >= thresh))
    expected_vol = n_solid * (cell_mm ** 2) * depth_mm

    # Exact signed-tetrahedron volume proves watertightness and outward orientation
    mp = compute_mesh_mass_properties(verts, tris, density_kg_m3=1240.0)
    assert mp.volume_mm3 == pytest.approx(expected_vol, rel=1e-6)
    # Adjacent solid cells omit internal shared faces, so triangle count < 12 * n_solid
    assert tris.shape[0] < 12 * n_solid

    res = export_topopt_for_am(
        opt,
        tmp_path,
        stem='mbb_bracket',
        cell_size_mm=cell_mm,
        extrusion_depth_mm=depth_mm,
        density_threshold=thresh,
        am_process='fdm_pla',
    )
    assert isinstance(res, TopOptMeshExportResult)
    assert res.solid_cell_count == n_solid
    assert res.volume_mm3 == pytest.approx(expected_vol, rel=1e-6)
    assert res.surface_area_mm2 > 0.0
    assert res.build_estimate.total_mass_g > 0.0
    assert res.build_estimate.material_cost_usd > 0.0
    assert res.build_estimate.build_time_hr > 0.0

    # Verify binary STL and OPC/ZIP .3mf roundtrips
    stl_info = read_binary_stl(res.stl_path)
    assert stl_info['triangle_count'] == res.triangle_count
    mf_summary = read_3mf_summary(res.threemf_path)
    assert mf_summary.triangle_count == res.triangle_count
    assert mf_summary.vertex_count == res.vertex_count

    # JSON serialization roundtrip
    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['solid_cell_count'] == n_solid
    assert decoded['triangle_count'] == res.triangle_count


def test_empty_threshold_and_invalid_arg_refusals():
    """Threshold exceeding all cell densities or invalid dimensions raise ValueError/TypeError."""
    grid = np.full((4, 6), 0.25, dtype=np.float64)
    with pytest.raises(ValueError, match='No solid cells'):
        extrude_topopt_to_mesh(grid, density_threshold=0.5)
    with pytest.raises(ValueError):
        extrude_topopt_to_mesh(grid, cell_size_mm=0.0, density_threshold=0.1)
    with pytest.raises(ValueError):
        extrude_topopt_to_mesh(grid, extrusion_depth_mm=-2.0, density_threshold=0.1)
    with pytest.raises(ValueError):
        extrude_topopt_to_mesh(grid, density_threshold=1.5)
    with pytest.raises(TypeError):
        extrude_topopt_to_mesh(grid, cell_size_mm=True, density_threshold=0.1)
