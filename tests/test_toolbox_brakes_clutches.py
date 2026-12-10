"""Tests for Mechanical Toolbox: Plate/Cone Clutches & Disc/Drum Brakes."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.brakes_clutches import (
    DiscBrakeSpec,
    DrumShoeBrakeSpec,
    PlateClutchSpec,
    analyze_disc_brake,
    analyze_drum_shoe_brake,
    analyze_plate_clutch,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing brakes_clutches in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.brakes_clutches\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_plate_and_cone_clutch_uniform_wear_vs_pressure_and_thermal() -> None:
    """Verify uniform-wear vs uniform-pressure formulas, cone amplification, and heating."""
    uw = PlateClutchSpec(
        outer_radius=120.0 * mm, inner_radius=70.0 * mm, friction_coeff=0.30,
        max_pressure_mpa=0.40, num_friction_surfaces=2, model='uniform_wear',
    )
    up = PlateClutchSpec(
        outer_radius=120.0 * mm, inner_radius=70.0 * mm, friction_coeff=0.30,
        max_pressure_mpa=0.40, num_friction_surfaces=2, model='uniform_pressure',
    )
    r_uw = analyze_plate_clutch(uw, inertia_kg_m2=0.8, delta_omega_rad_s=100.0, thermal_mass_kg=3.0)
    r_up = analyze_plate_clutch(up, inertia_kg_m2=0.8, delta_omega_rad_s=100.0, thermal_mass_kg=3.0)

    expected_f_uw = 2.0 * math.pi * 0.40 * 70.0 * (120.0 - 70.0)
    expected_t_uw = 2 * 0.30 * expected_f_uw * 95.0 / 1000.0
    assert r_uw.actuation_force_n == pytest.approx(expected_f_uw, rel=1e-9)
    assert r_uw.torque_capacity_nm == pytest.approx(expected_t_uw, rel=1e-9)
    assert r_up.torque_capacity_nm > r_uw.torque_capacity_nm
    assert r_uw.engagement_energy_j == pytest.approx(4000.0, rel=1e-9)
    assert r_uw.bulk_temp_rise_c == pytest.approx(4000.0 / (3.0 * 460.0), rel=1e-9)
    assert r_uw.flash_temp_rise_c > r_uw.bulk_temp_rise_c

    # Cone clutch (12 deg half-angle) amplifies torque for the same axial force
    cone = PlateClutchSpec(
        outer_radius=120.0 * mm, inner_radius=70.0 * mm, friction_coeff=0.30,
        max_pressure_mpa=0.40, num_friction_surfaces=1, cone_half_angle_deg=12.0,
        model='uniform_wear',
    )
    r_cone = analyze_plate_clutch(cone)
    assert r_cone.actuation_force_n == pytest.approx(expected_f_uw, rel=1e-9)
    assert r_cone.normal_force_n == pytest.approx(expected_f_uw / math.sin(math.radians(12.0)), rel=1e-9)

    payload = json.loads(json.dumps(r_uw.to_dict()))
    assert payload['model'] == 'uniform_wear'


def test_caliper_disc_brake_torque_stopping_time_and_inch_parity() -> None:
    """Verify caliper disc brake torque, stopping time, rotor dT, and inch/mm parity."""
    spec_mm = DiscBrakeSpec(
        outer_radius=152.4 * mm, inner_radius=101.6 * mm, pad_angle_deg=45.0,
        friction_coeff=0.35, max_pressure_mpa=1.2, num_pad_pairs=1,
        model='uniform_wear', rotor_mass_kg=6.0,
    )
    spec_in = DiscBrakeSpec(
        outer_radius=6.0 * inch, inner_radius=4.0 * inch, pad_angle_deg=45.0,
        friction_coeff=0.35, max_pressure_mpa=1.2, num_pad_pairs=1,
        model='uniform_wear', rotor_mass_kg=6.0,
    )
    r_mm = analyze_disc_brake(spec_mm, inertia_kg_m2=2.5, initial_rpm=1200.0)
    r_in = analyze_disc_brake(spec_in, inertia_kg_m2=2.5, initial_rpm=1200.0)

    assert r_in.total_braking_torque_nm == pytest.approx(r_mm.total_braking_torque_nm, rel=1e-9)
    assert r_in.stopping_time_s == pytest.approx(r_mm.stopping_time_s, rel=1e-9)
    assert r_mm.total_braking_torque_nm > 0.0
    assert r_mm.stopping_time_s > 0.0
    assert r_mm.rotor_bulk_temp_rise_c > 0.0

    # Uniform pressure gives higher torque than uniform wear at same max pressure
    spec_up = DiscBrakeSpec(
        outer_radius=152.4 * mm, inner_radius=101.6 * mm, pad_angle_deg=45.0,
        friction_coeff=0.35, max_pressure_mpa=1.2, num_pad_pairs=1,
        model='uniform_pressure', rotor_mass_kg=6.0,
    )
    assert analyze_disc_brake(spec_up).total_braking_torque_nm > r_mm.total_braking_torque_nm


def test_drum_shoe_brake_self_energizing_and_self_locking() -> None:
    """Verify Shigley Ch. 16 drum shoe moments, self-energizing ratio, and self-locking."""
    spec = DrumShoeBrakeSpec(
        drum_radius=150.0 * mm, pivot_radius=110.0 * mm, shoe_width=40.0 * mm,
        actuation_arm=200.0 * mm, theta_1_deg=10.0, theta_2_deg=120.0,
        friction_coeff=0.32, max_pressure_mpa=1.0,
    )
    res = analyze_drum_shoe_brake(spec)
    assert res.self_locking is False
    assert res.normal_moment_nmm > res.friction_moment_nmm > 0.0
    assert res.actuation_force_n == pytest.approx((res.normal_moment_nmm - res.friction_moment_nmm) / 200.0, rel=1e-9)
    assert res.self_energizing_torque_nm > res.de_energizing_torque_nm > 0.0
    assert res.total_braking_torque_nm == pytest.approx(
        res.self_energizing_torque_nm + res.de_energizing_torque_nm, rel=1e-9
    )

    # Excessively high friction triggers self-locking (M_f >= M_N)
    lock_spec = DrumShoeBrakeSpec(
        drum_radius=150.0 * mm, pivot_radius=110.0 * mm, shoe_width=40.0 * mm,
        actuation_arm=200.0 * mm, theta_1_deg=10.0, theta_2_deg=120.0,
        friction_coeff=1.5, max_pressure_mpa=1.0,
    )
    lock_res = analyze_drum_shoe_brake(lock_spec)
    assert lock_res.self_locking is True
    assert lock_res.actuation_force_n == 0.0

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['self_locking'] is False


def test_refusals_pint_types_and_invalid_geometry() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        PlateClutchSpec(120.0, 70.0 * mm, 0.3, 0.4)
    with pytest.raises(TypeError):
        PlateClutchSpec(120.0 * degree, 70.0 * mm, 0.3, 0.4)
    with pytest.raises(ValueError, match='inner_radius'):
        PlateClutchSpec(70.0 * mm, 120.0 * mm, 0.3, 0.4)
    with pytest.raises(ValueError, match='model'):
        PlateClutchSpec(120.0 * mm, 70.0 * mm, 0.3, 0.4, model='magic')

    with pytest.raises(TypeError):
        DiscBrakeSpec(150.0, 100.0 * mm, 45.0, 0.35, 1.0)
    with pytest.raises(ValueError, match='pad_angle_deg'):
        DiscBrakeSpec(150.0 * mm, 100.0 * mm, 210.0, 0.35, 1.0)

    with pytest.raises(ValueError, match='pivot_radius'):
        DrumShoeBrakeSpec(150.0 * mm, 160.0 * mm, 40.0 * mm, 200.0 * mm, 10.0, 120.0, 0.3, 1.0)
    with pytest.raises(ValueError, match='Shoe angles'):
        DrumShoeBrakeSpec(150.0 * mm, 110.0 * mm, 40.0 * mm, 200.0 * mm, 130.0, 120.0, 0.3, 1.0)
