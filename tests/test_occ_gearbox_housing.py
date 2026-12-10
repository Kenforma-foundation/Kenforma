"""Tests for OCC Planetary Gearbox Housing & Bolt-Circle Flange Assembly Builder."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.toolbox.occ_gearbox_housing import (
    GearboxHousingSpec,
    analyze_gearbox_housing,
    build_gearbox_housing_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_gearbox_housing must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.toolbox.occ_gearbox_housing as gh; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_gearbox_housing_stress_sump_and_thermal_sizing() -> None:
    """Bolt shear, flange bearing, barrel torsion, oil sump & thermal equilibrium match formulas."""
    spec = GearboxHousingSpec(
        body_od=140.0 * mm,
        body_id=116.0 * mm,
        body_length=120.0 * mm,
        flange_od=190.0 * mm,
        flange_thickness=16.0 * mm,
        bolt_circle_diameter=165.0 * mm,
        bolt_hole_diameter=11.0 * mm,
        num_bolts=8,
        bearing_bore_id=72.0 * mm,
        reaction_torque_nm=450.0,
        input_power_kw=6.0,
        gearbox_efficiency=0.95,
    )
    res = analyze_gearbox_housing(spec)

    exp_f_bolt = 450.0 / (8 * 0.0825)
    exp_j = (math.pi / 32.0) * (140.0 ** 4 - 116.0 ** 4)
    exp_tau_body = (450_000.0 * 70.0) / exp_j

    assert res.bolt_shear_force_n == pytest.approx(exp_f_bolt, rel=1e-12)
    assert res.body_polar_inertia_mm4 == pytest.approx(exp_j, rel=1e-12)
    assert res.body_torsional_stress_mpa == pytest.approx(exp_tau_body, rel=1e-12)
    assert res.bolt_shear_sf > 5.0
    assert res.flange_bearing_sf > 5.0
    assert res.body_torsional_sf > 5.0
    assert res.oil_sump_volume_liters > 0.5
    assert res.power_loss_w == pytest.approx(300.0, rel=1e-12)
    assert res.equilibrium_housing_temp_c > 25.0

    # Higher torque linearly increases stresses & twist
    hi = analyze_gearbox_housing(GearboxHousingSpec(reaction_torque_nm=900.0, input_power_kw=6.0, gearbox_efficiency=0.95))
    assert hi.bolt_shear_stress_mpa == pytest.approx(2.0 * res.bolt_shear_stress_mpa, rel=1e-12)
    assert hi.body_twist_deg == pytest.approx(2.0 * res.body_twist_deg, rel=1e-12)

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["bolt_shear_force_n"] == pytest.approx(exp_f_bolt)


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch specs match mm identically; invalid geometry raises TypeError/ValueError."""
    r_mm = analyze_gearbox_housing(
        GearboxHousingSpec(
            body_od=127.0 * mm,
            body_id=101.6 * mm,
            body_length=127.0 * mm,
            flange_od=177.8 * mm,
            flange_thickness=12.7 * mm,
            bolt_circle_diameter=152.4 * mm,
            bolt_hole_diameter=10.16 * mm,
            bearing_bore_id=63.5 * mm,
        )
    )
    r_in = analyze_gearbox_housing(
        GearboxHousingSpec(
            body_od=5.0 * inch,
            body_id=4.0 * inch,
            body_length=5.0 * inch,
            flange_od=7.0 * inch,
            flange_thickness=0.5 * inch,
            bolt_circle_diameter=6.0 * inch,
            bolt_hole_diameter=0.4 * inch,
            bearing_bore_id=2.5 * inch,
        )
    )
    assert r_in.analytical_solid_volume_mm3 == pytest.approx(r_mm.analytical_solid_volume_mm3, rel=1e-9)
    assert r_in.body_torsional_stress_mpa == pytest.approx(r_mm.body_torsional_stress_mpa, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_gearbox_housing(GearboxHousingSpec(body_od=140.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="body_od must exceed body_id"):
        analyze_gearbox_housing(GearboxHousingSpec(body_od=100.0 * mm, body_id=110.0 * mm))
    with pytest.raises(ValueError, match="bearing_bore_id"):
        analyze_gearbox_housing(GearboxHousingSpec(bearing_bore_id=120.0 * mm))
    with pytest.raises(ValueError, match="bolt_circle_diameter"):
        analyze_gearbox_housing(GearboxHousingSpec(bolt_circle_diameter=190.0 * mm))
    with pytest.raises(ValueError, match="num_bolts"):
        analyze_gearbox_housing(GearboxHousingSpec(num_bolts=2))


@pytest.mark.occ
def test_occ_gearbox_housing_validity_volume_bbox_and_step(tmp_path: Path) -> None:
    """Revolved stepped housing with 16 cut bolt holes is valid and matches exact volume."""
    spec = GearboxHousingSpec()
    step_file = tmp_path / "gearbox_housing.step"
    res = build_gearbox_housing_occ(spec, step_out=step_file)

    assert res.valid is True
    assert res.total_bolt_holes == 16
    assert res.solid_volume_mm3 == pytest.approx(res.analysis.analytical_solid_volume_mm3, rel=1e-3)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert xmax - xmin == pytest.approx(190.0, abs=0.2)
    assert ymax - ymin == pytest.approx(190.0, abs=0.2)
    assert zmin == pytest.approx(0.0, abs=0.2)
    assert zmax == pytest.approx(120.0, abs=0.2)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["total_bolt_holes"] == 16
