"""Tests for OCC cryogenic globe valve with extended bonnet (Sprint 83 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_cryo_valve import (
    CryoValveSpec,
    analyze_cryo_valve,
    build_cryo_valve_brep,
    export_cryo_valve_step,
)
from kenforma.units import mm


def test_cryo_valve_analysis_thermal_and_wall_margin() -> None:
    spec = CryoValveSpec(
        nominal_bore=25.0 * mm,
        bonnet_length=260.0 * mm,
        fluid_temp_k=77.0,
        design_pressure_mpa=4.0,
    )
    ana = analyze_cryo_valve(spec)
    assert ana.wall_safety_factor > 5.0
    assert ana.bonnet_heat_leak_w > 0.0
    assert ana.packing_gland_temp_k > 200.0
    assert ana.valve_cv_gpm_sqrt_psi == pytest.approx(10.0)
    assert ana.estimated_mass_kg > 2.0

    # Longer bonnet warms the packing gland monotonically
    long_ana = analyze_cryo_valve(CryoValveSpec(bonnet_length=450.0 * mm))
    assert long_ana.packing_gland_temp_k > ana.packing_gland_temp_k
    assert long_ana.packing_above_freezing is True


def test_cryo_valve_rejects_invalid_inputs() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_cryo_valve(CryoValveSpec(nominal_bore=25.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='fluid_temp_k'):
        analyze_cryo_valve(CryoValveSpec(fluid_temp_k=310.0, ambient_temp_k=293.0))


@pytest.mark.occ
def test_cryo_valve_brep_and_step(tmp_path: Path) -> None:
    spec = CryoValveSpec()
    res = build_cryo_valve_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 1
    assert res.volume_mm3 > 300_000.0
    assert res.surface_area_mm2 > 60_000.0
    assert res.mass_kg > 2.5
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) == pytest.approx(160.0, rel=1e-2)
    assert (ymax - ymin) == pytest.approx(115.0, rel=1e-2)
    assert zmax == pytest.approx(260.0, rel=1e-2)

    step_file = export_cryo_valve_step(res, tmp_path / 'cryo_valve.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 10_000


def test_cryo_valve_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.occ_cryo_valve import CryoValveSpec, analyze_cryo_valve\n'
        'ana = analyze_cryo_valve(CryoValveSpec())\n'
        'assert ana.valve_cv_gpm_sqrt_psi > 0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
