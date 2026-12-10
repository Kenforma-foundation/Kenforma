"""Tests for OCC axial-flow compressor rotor blisk (Sprint 82 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_axial_compressor import (
    AxialCompressorSpec,
    analyze_axial_compressor,
    build_axial_compressor_blisk_brep,
    export_axial_compressor_step,
)
from kenforma.units import mm


def test_axial_compressor_analysis_physics() -> None:
    spec = AxialCompressorSpec(
        r_hub=45.0 * mm,
        r_tip=95.0 * mm,
        r_bore=18.0 * mm,
        hub_length=36.0 * mm,
        n_blades=12,
        rpm=14000.0,
    )
    ana = analyze_axial_compressor(spec)
    assert ana.blade_span_mm == pytest.approx(50.0)
    assert ana.hub_tip_ratio == pytest.approx(45.0 / 95.0)
    assert 130.0 < ana.tip_speed_m_s < 145.0
    assert 0.35 < ana.tip_mach_number < 0.45
    assert ana.stage_pressure_ratio > 1.02
    assert ana.blade_root_cf_stress_mpa > 10.0
    assert ana.root_stress_safety_factor > 5.0
    assert ana.estimated_mass_kg > 0.5
    assert ana.polar_inertia_kg_m2 > 0.0


def test_axial_compressor_rejects_bare_float_and_bad_geometry() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_axial_compressor(AxialCompressorSpec(r_hub=45.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='r_tip > r_hub'):
        analyze_axial_compressor(AxialCompressorSpec(r_hub=80.0 * mm, r_tip=70.0 * mm))


@pytest.mark.occ
def test_axial_compressor_blisk_brep_and_step(tmp_path: Path) -> None:
    spec = AxialCompressorSpec(
        r_hub=45.0 * mm,
        r_tip=95.0 * mm,
        r_bore=18.0 * mm,
        hub_length=36.0 * mm,
        n_blades=8,
    )
    res = build_axial_compressor_blisk_brep(spec, fuse_blades=True)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.n_blades == 8
    assert res.volume_mm3 > 150_000.0
    assert res.surface_area_mm2 > 25_000.0
    assert res.mass_kg > 0.7
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) > 180.0
    assert (ymax - ymin) > 180.0
    assert (zmax - zmin) >= 35.9

    step_file = export_axial_compressor_step(res, tmp_path / 'blisk.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 10_000


def test_axial_compressor_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.occ_axial_compressor import AxialCompressorSpec, analyze_axial_compressor\n'
        'ana = analyze_axial_compressor(AxialCompressorSpec())\n'
        'assert ana.stage_pressure_ratio > 1.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
