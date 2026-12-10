"""Tests for Hero Assembly v4: OCC Electric Actuator / Ball-Screw Linear Stage."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.assembly.hero_linear_stage import (
    GRAVITY_M_S2,
    LinearStageSpec,
    analyze_linear_stage,
    build_linear_stage_occ,
)
from kenforma.units import inch, mm


def _default_spec(**overrides) -> LinearStageSpec:
    params = dict(
        stroke=300.0 * mm,
        screw_diameter=16.0 * mm,
        screw_lead=5.0 * mm,
        carriage_length=90.0 * mm,
        base_width=120.0 * mm,
        base_thickness=18.0 * mm,
        payload_mass_kg=25.0,
        carriage_mass_kg=2.5,
        max_velocity_m_s=0.25,
        max_accel_m_s2=2.0,
        external_thrust_n=100.0,
    )
    params.update(overrides)
    return LinearStageSpec(**params)


def test_zero_occ_qt_gl_import_probe() -> None:
    """Module must import cleanly with zero OCC, PyQt6, or OpenGL loaded."""
    code = (
        "import sys; "
        "import kenforma.assembly.hero_linear_stage as hls; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_mechatronic_sizing_forces_torque_and_bom() -> None:
    """Force balance, screw torque/RPM/power, L10 life, and 6-part BOM are exact."""
    spec = _default_spec()
    res = analyze_linear_stage(spec)

    m_tot = 27.5
    exp_f_accel = m_tot * 2.0
    exp_f_fric = 0.005 * m_tot * GRAVITY_M_S2
    exp_f_tot = exp_f_accel + exp_f_fric + 100.0
    exp_torque = (exp_f_tot * 0.005) / (2.0 * math.pi * 0.90) + 0.05
    exp_rpm = (0.25 / 0.005) * 60.0
    exp_power = exp_torque * (exp_rpm * 2.0 * math.pi / 60.0)

    assert res.accel_force_n == pytest.approx(exp_f_accel, rel=1e-12)
    assert res.friction_force_n == pytest.approx(exp_f_fric, rel=1e-12)
    assert res.gravity_force_n == pytest.approx(0.0, abs=1e-12)
    assert res.total_axial_thrust_n == pytest.approx(exp_f_tot, rel=1e-12)
    assert res.drive_torque_nm == pytest.approx(exp_torque, rel=1e-12)
    assert res.motor_rpm == pytest.approx(exp_rpm, rel=1e-12)
    assert res.peak_power_w == pytest.approx(exp_power, rel=1e-12)
    assert res.buckling_safety_factor > 5.0
    assert res.whirl_speed_margin > 1.5
    assert res.rail_l10_km > 1000.0
    assert res.rail_l10_hours > 5000.0

    assert len(res.bom) == 6
    assert res.total_assembly_mass_kg == pytest.approx(sum(b.extended_mass_kg for b in res.bom))
    assert res.total_bom_cost_usd == pytest.approx(sum(b.extended_cost_usd for b in res.bom))

    payload = json.loads(json.dumps(res.to_dict()))
    assert len(payload["bom"]) == 6
    assert payload["motor_rpm"] == pytest.approx(exp_rpm)

    md = res.to_markdown()
    assert "Ball-Screw Linear Stage Engineering Dossier" in md
    assert "KF-LS-100" in md and "KF-LS-600" in md


def test_buckling_whirling_fixity_and_incline_sensitivity() -> None:
    """Fixed-fixed beats simple-simple; vertical incline adds m*g; slender screw warns."""
    ss = analyze_linear_stage(_default_spec(end_fixity="simple_simple"))
    fs = analyze_linear_stage(_default_spec(end_fixity="fixed_simple"))
    ff = analyze_linear_stage(_default_spec(end_fixity="fixed_fixed"))

    assert ff.euler_buckling_load_n > fs.euler_buckling_load_n > ss.euler_buckling_load_n
    assert ff.critical_whirl_rpm > fs.critical_whirl_rpm > ss.critical_whirl_rpm

    vertical = analyze_linear_stage(_default_spec(incline_deg=90.0))
    assert vertical.gravity_force_n == pytest.approx(27.5 * GRAVITY_M_S2, rel=1e-12)
    assert vertical.total_axial_thrust_n > fs.total_axial_thrust_n

    slender = analyze_linear_stage(
        _default_spec(
            stroke=1200.0 * mm,
            screw_diameter=10.0 * mm,
            max_velocity_m_s=0.6,
            external_thrust_n=2500.0,
            end_fixity="simple_simple",
        )
    )
    assert any("buckling" in w.lower() for w in slender.warnings)
    assert any("whirling" in w.lower() for w in slender.warnings)


def test_pint_inch_mm_parity() -> None:
    """Specifying dimensions in inches produces identical results to millimeters."""
    s_mm = _default_spec(
        stroke=254.0 * mm,
        screw_diameter=12.7 * mm,
        screw_lead=6.35 * mm,
        carriage_length=76.2 * mm,
        base_width=101.6 * mm,
        base_thickness=12.7 * mm,
    )
    s_in = _default_spec(
        stroke=10.0 * inch,
        screw_diameter=0.5 * inch,
        screw_lead=0.25 * inch,
        carriage_length=3.0 * inch,
        base_width=4.0 * inch,
        base_thickness=0.5 * inch,
    )
    r_mm = analyze_linear_stage(s_mm)
    r_in = analyze_linear_stage(s_in)
    assert r_in.base_length_mm == pytest.approx(r_mm.base_length_mm, rel=1e-9)
    assert r_in.drive_torque_nm == pytest.approx(r_mm.drive_torque_nm, rel=1e-9)
    assert r_in.euler_buckling_load_n == pytest.approx(r_mm.euler_buckling_load_n, rel=1e-9)
    assert r_in.critical_whirl_rpm == pytest.approx(r_mm.critical_whirl_rpm, rel=1e-9)


def test_validation_refusals() -> None:
    """Bare numbers raise TypeError; invalid physical params raise ValueError."""
    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_linear_stage(_default_spec(stroke=300.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="base_width"):
        analyze_linear_stage(_default_spec(base_width=30.0 * mm))
    with pytest.raises(ValueError, match="end_fixity"):
        analyze_linear_stage(_default_spec(end_fixity="cantilever"))
    with pytest.raises(ValueError, match="screw_efficiency"):
        analyze_linear_stage(_default_spec(screw_efficiency=1.2))
    with pytest.raises(ValueError, match="carriage_position_frac"):
        build_linear_stage_occ(_default_spec(), carriage_position_frac=1.5)


@pytest.mark.occ
def test_occ_linear_stage_compound_validity_volume_and_step(tmp_path: Path) -> None:
    """Lazy OCC builder produces a valid 7-solid compound, exact volume, and STEP."""
    spec = _default_spec()
    step_file = tmp_path / "linear_stage.step"
    r0 = build_linear_stage_occ(spec, carriage_position_frac=0.0, step_out=step_file)
    r1 = build_linear_stage_occ(spec, carriage_position_frac=1.0)

    assert r0.is_valid is True
    assert r1.is_valid is True
    assert r0.solid_count == 7
    assert set(r0.part_volumes_mm3) == {
        "base_extrusion",
        "rail_left",
        "rail_right",
        "ball_screw_shaft",
        "carriage_block",
        "fixed_end_block",
        "floating_end_block",
    }

    # Analytical volume verification
    base_l = 300.0 + 90.0 + 60.0
    exp_base = base_l * 120.0 * 18.0
    exp_rail = 390.0 * 15.0 * 15.0
    exp_screw = math.pi * (8.0 ** 2) * base_l
    exp_car = 90.0 * (0.9 * 120.0) * 24.0
    exp_end = 30.0 * 120.0 * 39.0
    exp_total = exp_base + 2.0 * exp_rail + exp_screw + exp_car + 2.0 * exp_end

    assert r0.part_volumes_mm3["base_extrusion"] == pytest.approx(exp_base, rel=1e-6)
    assert r0.part_volumes_mm3["ball_screw_shaft"] == pytest.approx(exp_screw, rel=1e-4)
    assert r0.total_volume_mm3 == pytest.approx(exp_total, rel=1e-4)
    assert r1.total_volume_mm3 == pytest.approx(r0.total_volume_mm3, rel=1e-6)

    # Bounding box spans X=[0, base_l], Y=[-60, 60], Z=[0, 57]
    xmin, ymin, zmin, xmax, ymax, zmax = r0.bbox_mm
    assert xmax - xmin == pytest.approx(base_l, abs=1e-2)
    assert ymax - ymin == pytest.approx(120.0, abs=1e-2)
    assert zmax - zmin == pytest.approx(57.0, abs=1e-2)

    # Carriage travel across full 300 mm stroke
    assert r0.carriage_x_range_mm == pytest.approx((30.0, 120.0))
    assert r1.carriage_x_range_mm == pytest.approx((330.0, 420.0))

    assert step_file.exists() and step_file.stat().st_size > 1000
    payload = json.loads(json.dumps(r0.to_dict()))
    assert payload["is_valid"] is True
    assert payload["solid_count"] == 7
