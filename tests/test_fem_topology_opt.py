"""Tests for the 2D SIMP Topology Optimization Engine."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.fem.topology_opt import (
    TopologyOptResult,
    TopologyOptSpec,
    run_simp_topology_opt,
)


def test_zero_occ_qt_opengl_gmsh_import_probe():
    """Importing kenforma.fem.topology_opt must pull zero OCC, PyQt6, OpenGL, or gmsh."""
    code = (
        'import sys, kenforma.fem.topology_opt; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL", "gmsh"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    'support,nx,ny,volfrac',
    [
        ('mbb_beam', 18, 6, 0.4),
        ('cantilever', 16, 8, 0.45),
    ],
)
def test_simp_compliance_reduction_volfrac_and_svg_export(support, nx, ny, volfrac):
    """SIMP reduces compliance, enforces exact volume fraction, and emits valid SVG/JSON."""
    spec = TopologyOptSpec(
        nx=nx,
        ny=ny,
        volfrac=volfrac,
        penal=3.0,
        rmin=1.5,
        max_iter=20,
        support=support,
    )
    res = run_simp_topology_opt(spec)
    assert isinstance(res, TopologyOptResult)
    assert res.density_grid.shape == (ny, nx)
    assert float(res.density_grid.min()) >= 0.0
    assert float(res.density_grid.max()) <= 1.0
    assert res.final_compliance < res.initial_compliance
    assert res.compliance_reduction_pct > 20.0
    assert abs(res.final_volfrac - volfrac) < 1e-2
    assert len(res.compliance_history) == res.iterations

    # XML-valid grayscale SVG heatmap
    svg = res.to_svg(cell_px=8.0)
    root = ET.fromstring(svg)
    assert root.tag.endswith('svg')

    # JSON-serializable .to_dict() roundtrip
    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['nx'] == nx and decoded['ny'] == ny
    assert decoded['final_compliance'] < decoded['initial_compliance']


def test_invalid_topology_opt_spec_refusals():
    """Invalid grid dimensions, volume fractions, penalization, or support raise ValueError."""
    with pytest.raises(ValueError):
        TopologyOptSpec(nx=2)
    with pytest.raises(ValueError):
        TopologyOptSpec(ny=1)
    with pytest.raises(ValueError):
        TopologyOptSpec(volfrac=0.01)
    with pytest.raises(ValueError):
        TopologyOptSpec(volfrac=0.99)
    with pytest.raises(ValueError):
        TopologyOptSpec(penal=0.5)
    with pytest.raises(ValueError):
        TopologyOptSpec(rmin=0.5)
    with pytest.raises(ValueError):
        TopologyOptSpec(support='invalid_bc')
    with pytest.raises(ValueError):
        TopologyOptSpec(poisson_ratio=0.5)
    with pytest.raises(TypeError):
        TopologyOptSpec(nx=True)
