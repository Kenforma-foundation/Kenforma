"""Tests for Involute Splines (ISO 4156 / DIN 5480) & Shaft Couplings Toolbox."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.splines_couplings import (
    FlangedCouplingSpec,
    FlexibleCouplingSpec,
    InvoluteSplineSpec,
    analyze_flanged_coupling,
    analyze_flexible_coupling,
    analyze_involute_spline,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing splines_couplings in a fresh process must pull zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.splines_couplings\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_involute_spline_geometry_stresses_and_safety_factors() -> None:
    """Verify ISO 4156 / DIN 5480 30-deg involute spline diameters, shear, and bearing."""
    spec = InvoluteSplineSpec(
        module=2.0 * mm,
        z_teeth=18,
        engagement_length=30.0 * mm,
        pressure_angle_deg=30.0,
        load_distribution_factor=1.3,
    )
    res = analyze_involute_spline(spec, torque_nm=250.0, allowable_shear_mpa=120.0, allowable_bearing_mpa=40.0)

    expected_dp = 36.0
    expected_ft = (2000.0 * 250.0) / expected_dp
    expected_sp = 0.5 * math.pi * 2.0
    expected_hw = 0.90 * 2.0
    expected_tau = 1.3 * expected_ft / (18 * 30.0 * expected_sp)
    expected_bear = 1.3 * expected_ft / (18 * 30.0 * expected_hw)

    assert res.pitch_diameter_mm == pytest.approx(36.0, rel=1e-9)
    assert res.major_diameter_mm == pytest.approx(38.0, rel=1e-9)
    assert res.minor_diameter_mm == pytest.approx(33.6, rel=1e-9)
    assert res.active_tooth_height_mm == pytest.approx(1.8, rel=1e-9)
    assert res.tooth_shear_stress_mpa == pytest.approx(expected_tau, rel=1e-9)
    assert res.flank_bearing_stress_mpa == pytest.approx(expected_bear, rel=1e-9)
    assert res.shear_safety_factor == pytest.approx(120.0 / expected_tau, rel=1e-9)
    assert res.wear_safety_factor == pytest.approx(40.0 / expected_bear, rel=1e-9)
    assert res.passed is True

    # Overload torque should fail wear safety factor
    overload = analyze_involute_spline(spec, torque_nm=1200.0, allowable_bearing_mpa=40.0)
    assert overload.wear_safety_factor < 1.0
    assert overload.passed is False

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['z_teeth'] == 18
    assert payload['passed'] is True


def test_involute_spline_inch_mm_parity_and_pressure_angles() -> None:
    """Equivalent inch and mm spline specs yield identical results; 37.5 & 45 deg work."""
    s_mm = InvoluteSplineSpec(2.54 * mm, 16, 25.4 * mm, pressure_angle_deg=37.5)
    s_in = InvoluteSplineSpec(0.1 * inch, 16, 1.0 * inch, pressure_angle_deg=37.5)
    r_mm = analyze_involute_spline(s_mm, torque_nm=180.0)
    r_in = analyze_involute_spline(s_in, torque_nm=180.0)
    assert r_in.flank_bearing_stress_mpa == pytest.approx(r_mm.flank_bearing_stress_mpa, rel=1e-9)
    assert r_in.tooth_shear_stress_mpa == pytest.approx(r_mm.tooth_shear_stress_mpa, rel=1e-9)

    s45 = InvoluteSplineSpec(1.5 * mm, 24, 20.0 * mm, pressure_angle_deg=45.0)
    assert s45.active_tooth_height_mm == pytest.approx(0.70 * 1.5, rel=1e-9)


def test_flanged_rigid_coupling_bolt_flange_and_keyway() -> None:
    """Verify bolt shear, flange bearing, hub keyway stresses, and governing mode."""
    spec = FlangedCouplingSpec(
        shaft_diameter=40.0 * mm,
        bolt_circle_diameter=110.0 * mm,
        bolt_diameter=10.0 * mm,
        num_bolts=6,
        flange_thickness=14.0 * mm,
        hub_length=50.0 * mm,
        key_width=12.0 * mm,
        key_height=8.0 * mm,
    )
    res = analyze_flanged_coupling(spec, torque_nm=400.0)

    expected_fb = (2000.0 * 400.0) / (6 * 110.0)
    expected_tau_b = expected_fb / (0.25 * math.pi * 100.0)
    expected_sig_f = expected_fb / (10.0 * 14.0)
    expected_fk = (2000.0 * 400.0) / 40.0
    expected_tau_k = expected_fk / (12.0 * 50.0)
    expected_sig_k = expected_fk / (4.0 * 50.0)

    assert res.bolt_force_n == pytest.approx(expected_fb, rel=1e-9)
    assert res.bolt_shear_stress_mpa == pytest.approx(expected_tau_b, rel=1e-9)
    assert res.flange_bearing_stress_mpa == pytest.approx(expected_sig_f, rel=1e-9)
    assert res.key_shear_stress_mpa == pytest.approx(expected_tau_k, rel=1e-9)
    assert res.key_bearing_stress_mpa == pytest.approx(expected_sig_k, rel=1e-9)
    assert res.governing_mode == 'key_bearing'
    assert res.passed is True

    # High torque fails key bearing
    fail_res = analyze_flanged_coupling(spec, torque_nm=600.0)
    assert fail_res.key_bearing_sf < 1.0
    assert fail_res.passed is False

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['governing_mode'] == 'key_bearing'


def test_flexible_coupling_service_factor_peak_and_misalignment() -> None:
    """Verify service-factored torque, peak torque, speed, and combined misalignment."""
    spec = FlexibleCouplingSpec(
        nominal_torque_nm=300.0,
        max_peak_torque_nm=600.0,
        max_angular_misalignment_deg=1.0,
        max_parallel_misalignment=0.4 * mm,
        max_rpm=3600.0,
        service_factor=1.5,
    )
    ok = analyze_flexible_coupling(
        spec,
        operating_torque_nm=160.0,
        operating_rpm=1800.0,
        peak_torque_nm=450.0,
        angular_misalignment_deg=0.4,
        parallel_misalignment=0.2 * mm,
    )
    assert ok.design_torque_nm == pytest.approx(240.0, rel=1e-9)
    assert ok.nominal_torque_utilization == pytest.approx(0.8, rel=1e-9)
    assert ok.peak_torque_utilization == pytest.approx(0.75, rel=1e-9)
    assert ok.combined_misalignment_ratio == pytest.approx(0.9, rel=1e-9)
    assert ok.passed is True

    # Combined misalignment > 1.0 fails even if each individual ratio < 1.0
    bad_misalign = analyze_flexible_coupling(
        spec,
        operating_torque_nm=150.0,
        angular_misalignment_deg=0.6,
        parallel_misalignment=0.25 * mm,
    )
    assert bad_misalign.angular_misalignment_ratio < 1.0
    assert bad_misalign.parallel_misalignment_ratio < 1.0
    assert bad_misalign.combined_misalignment_ratio > 1.0
    assert bad_misalign.misalignment_ok is False
    assert bad_misalign.passed is False

    # Overspeed and peak torque failure
    bad_peak = analyze_flexible_coupling(
        spec,
        operating_torque_nm=150.0,
        operating_rpm=4200.0,
        peak_torque_nm=700.0,
    )
    assert bad_peak.speed_ok is False
    assert bad_peak.peak_ok is False
    assert bad_peak.passed is False

    payload = json.loads(json.dumps(ok.to_dict()))
    assert payload['passed'] is True


def test_refusals_pint_types_and_invalid_geometry() -> None:
    """Verify strict Pint TypeError and ValueError refusals across all 3 calculators."""
    with pytest.raises(TypeError):
        InvoluteSplineSpec(2.0, 18, 30.0 * mm)  # bare float module
    with pytest.raises(TypeError):
        InvoluteSplineSpec(2.0 * degree, 18, 30.0 * mm)  # non-length Quantity
    with pytest.raises(ValueError, match='pressure_angle_deg'):
        InvoluteSplineSpec(2.0 * mm, 18, 30.0 * mm, pressure_angle_deg=20.0)
    with pytest.raises(ValueError, match='load_distribution_factor'):
        InvoluteSplineSpec(2.0 * mm, 18, 30.0 * mm, load_distribution_factor=0.8)

    with pytest.raises(TypeError):
        FlangedCouplingSpec(40.0, 110.0 * mm, 10.0 * mm, 6, 14.0 * mm, 50.0 * mm, 12.0 * mm, 8.0 * mm)
    with pytest.raises(ValueError, match='bolt_circle_diameter'):
        FlangedCouplingSpec(40.0 * mm, 45.0 * mm, 10.0 * mm, 6, 14.0 * mm, 50.0 * mm, 12.0 * mm, 8.0 * mm)

    with pytest.raises(TypeError):
        FlexibleCouplingSpec(300.0, 600.0, 1.0, 0.4)  # bare float misalignment
    with pytest.raises(ValueError, match='max_peak_torque_nm'):
        FlexibleCouplingSpec(300.0, 200.0, 1.0, 0.4 * mm)
    with pytest.raises(ValueError, match='service_factor'):
        FlexibleCouplingSpec(300.0, 600.0, 1.0, 0.4 * mm, service_factor=0.9)
