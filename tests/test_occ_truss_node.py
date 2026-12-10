"""Tests for OCC B-Rep Aerospace Space-Frame Multi-Strut Truss Node Builder."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_truss_node import (
    TrussNodeSpec,
    analyze_truss_node,
    build_truss_node_occ,
)
from kenforma.units import mm


def test_truss_node_sizing_and_validation():
    res = analyze_truss_node(TrussNodeSpec())
    assert res.n_struts == 4
    assert res.pin_shear_sf > 1.5
    assert res.clevis_bearing_sf > 1.5
    assert res.passes_sizing is True
    assert res.estimated_mass_kg > 0.0
    assert json.dumps(res.to_dict())

    with pytest.raises(TypeError, match='Pint length Quantity'):
        analyze_truss_node(TrussNodeSpec(hub_outer_diameter=64.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='n_struts'):
        analyze_truss_node(TrussNodeSpec(n_struts=1))


def test_lazy_import_hygiene_and_sketch_import():
    code = (
        'import sys, kenforma.sketch, kenforma.features.occ_truss_node; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_build_truss_node_occ_valid_and_step_export(tmp_path: Path):
    step_file = tmp_path / 'truss_node.step'
    spec = TrussNodeSpec(
        hub_outer_diameter=64.0 * mm, hub_bore_diameter=28.0 * mm, hub_height=40.0 * mm,
        n_struts=4, socket_length=32.0 * mm, socket_width=24.0 * mm, socket_height=28.0 * mm,
        pin_hole_diameter=10.0 * mm,
    )
    out = build_truss_node_occ(spec, step_out=step_file)
    assert out.is_valid is True
    assert out.volume_mm3 > 50_000.0
    assert out.mass_kg > 0.2
    assert out.bbox_max_mm[2] - out.bbox_min_mm[2] == pytest.approx(40.0, abs=1e-3)
    assert out.bbox_max_mm[0] - out.bbox_min_mm[0] == pytest.approx(64.0 + 64.0, abs=1e-2)
    assert step_file.is_file() and step_file.stat().st_size > 1000
    assert json.dumps(out.to_dict())
