"""Tests for Hero Assembly v6: OCC 6U CubeSat / SmallSat Spacecraft Bus Package."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.assembly.hero_cubesat_6u import (
    CubeSat6USpec,
    analyze_cubesat_6u,
    build_cubesat_6u_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing hero_cubesat_6u must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.assembly.hero_cubesat_6u as cs; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_cubesat_6u_cds_power_thermal_launch_and_bom() -> None:
    """6U CDS envelope, mass budget, LEO power/DoD, thermal, Miles vib & 8-part BOM."""
    spec = CubeSat6USpec()
    res = analyze_cubesat_6u(spec)

    assert res.cds_envelope_ok is True
    assert res.mass_ok is True
    assert res.total_mass_kg < 12.0
    assert 90.0 < res.orbit_period_min < 100.0
    assert 0.25 < res.eclipse_fraction < 0.40
    assert res.power_margin_pct > 20.0
    assert 5.0 < res.eclipse_dod_pct < 35.0
    assert res.hot_equilibrium_temp_c > res.cold_equilibrium_temp_c
    assert res.combined_launch_g > spec.quasi_static_g
    assert res.launch_structural_sf > 10.0
    assert res.passes_design is True
    assert len(res.bom) == 8
    assert res.total_bom_cost_usd == pytest.approx(sum(b.extended_cost_usd for b in res.bom))

    # Higher altitude increases orbital period and reduces eclipse fraction
    hi_alt = analyze_cubesat_6u(CubeSat6USpec(orbit_altitude_km=800.0))
    assert hi_alt.orbit_period_min > res.orbit_period_min
    assert hi_alt.eclipse_fraction < res.eclipse_fraction

    payload = json.loads(json.dumps(res.to_dict()))
    assert len(payload["bom"]) == 8
    md = res.to_markdown()
    assert "6U CubeSat Spacecraft Bus Engineering Dossier" in md
    assert "KF-6U-100" in md and "KF-6U-800" in md


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch specs match mm identically; invalid inputs raise TypeError/ValueError."""
    r_mm = analyze_cubesat_6u(CubeSat6USpec(wing_span=304.8 * mm, wing_width=203.2 * mm))
    r_in = analyze_cubesat_6u(CubeSat6USpec(wing_span=12.0 * inch, wing_width=8.0 * inch))
    assert r_in.peak_solar_power_w == pytest.approx(r_mm.peak_solar_power_w, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_cubesat_6u(CubeSat6USpec(bus_x=100.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="chassis_wall"):
        analyze_cubesat_6u(CubeSat6USpec(chassis_wall=60.0 * mm))
    with pytest.raises(ValueError, match="solar_cell_efficiency"):
        analyze_cubesat_6u(CubeSat6USpec(solar_cell_efficiency=1.2))


@pytest.mark.occ
def test_occ_cubesat_6u_compound_validity_volumes_bbox_and_step(tmp_path: Path) -> None:
    """5-solid 6U CubeSat compound is valid, matches exact analytical volumes & exports STEP."""
    spec = CubeSat6USpec()
    step_file = tmp_path / "cubesat_6u.step"
    res = build_cubesat_6u_occ(spec, step_out=step_file)

    assert res.valid is True
    assert res.solid_count == 5
    for name, exp_vol in res.sizing.analytical_occ_volumes_mm3.items():
        assert res.part_volumes_mm3[name] == pytest.approx(exp_vol, rel=1e-3)
    assert res.total_volume_mm3 == pytest.approx(
        sum(res.sizing.analytical_occ_volumes_mm3.values()), rel=1e-3
    )

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert ymax - ymin == pytest.approx(226.3 + 2.0 * 340.0, abs=0.5)
    assert zmin == pytest.approx(0.0, abs=0.2)
    assert zmax == pytest.approx(366.0 + 65.0, abs=0.5)
    assert xmin == pytest.approx(-50.0, abs=0.2)
    assert xmax == pytest.approx(50.0 + 6.0, abs=0.2)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["solid_count"] == 5
