"""Tests for OCC harmonic-drive flexspline & circular spline (Sprint 84 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_harmonic_flexspline import (
    HarmonicFlexsplineSpec,
    analyze_harmonic_flexspline,
    build_harmonic_flexspline_brep,
    export_harmonic_flexspline_step,
)
from kenforma.units import mm


def test_harmonic_flexspline_analysis() -> None:
    spec = HarmonicFlexsplineSpec(
        module=0.6 * mm,
        z_flex=80,
        z_circular=82,
        output_torque_nm=80.0,
        input_rpm=2000.0,
    )
    ana = analyze_harmonic_flexspline(spec)
    assert ana.reduction_ratio == pytest.approx(40.0)
    assert ana.flex_pitch_diameter_mm == pytest.approx(48.0)
    assert ana.circular_pitch_diameter_mm == pytest.approx(49.2)
    assert ana.radial_deflection_w0_mm == pytest.approx(0.6)
    assert ana.output_rpm == pytest.approx(50.0)
    assert ana.cup_bending_stress_mpa > 100.0
    assert ana.cup_torsional_shear_mpa > 5.0
    assert ana.yield_safety_factor > 1.5
    assert ana.torsional_stiffness_nm_rad > 1e4


def test_harmonic_flexspline_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_harmonic_flexspline(HarmonicFlexsplineSpec(module=0.6))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='even integer'):
        analyze_harmonic_flexspline(HarmonicFlexsplineSpec(z_flex=80, z_circular=81))


@pytest.mark.occ
def test_harmonic_flexspline_brep_and_step(tmp_path: Path) -> None:
    spec = HarmonicFlexsplineSpec(module=0.8 * mm, z_flex=48, z_circular=50, circular_spline_od=64.0 * mm)
    res = build_harmonic_flexspline_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 2
    assert res.flex_volume_mm3 > 5_000.0
    assert res.circular_volume_mm3 > 10_000.0
    assert res.total_mass_kg > 0.12

    step_file = export_harmonic_flexspline_step(res, tmp_path / 'harmonic_drive.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 15_000


def test_harmonic_flexspline_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.occ_harmonic_flexspline import HarmonicFlexsplineSpec, analyze_harmonic_flexspline\n'
        'ana = analyze_harmonic_flexspline(HarmonicFlexsplineSpec())\n'
        'assert ana.reduction_ratio == 40.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
