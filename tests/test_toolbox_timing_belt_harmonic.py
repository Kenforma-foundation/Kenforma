"""Tests for Synchronous Timing-Belt Drive (GT2/HTD) & Harmonic-Drive Reducer."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.timing_belt_harmonic import (
    HarmonicDriveSpec,
    TIMING_BELT_PROFILES,
    TimingBeltSpec,
    analyze_harmonic_drive,
    analyze_timing_belt_drive,
    get_timing_belt_profile,
)


def test_timing_belt_center_distance_roundtrip_tim_and_vibration():
    assert set(TIMING_BELT_PROFILES) == {'GT2_2M', 'HTD_3M', 'HTD_5M', 'HTD_8M'}
    spec_cd = TimingBeltSpec(
        profile='HTD_5M', driver_teeth=24, driven_teeth=48, belt_width_mm=25.0,
        driver_rpm=1500.0, driver_torque_nm=8.0, target_center_distance_mm=180.0,
    )
    res_cd = analyze_timing_belt_drive(spec_cd)
    assert res_cd.gear_ratio == pytest.approx(2.0, rel=1e-9)
    assert res_cd.center_distance_mm == pytest.approx(180.0, abs=3.0)
    assert res_cd.tim_adequate is True
    assert res_cd.teeth_in_mesh >= 6
    assert res_cd.passes_design is True

    # Explicit belt_teeth reproduces exact center distance
    spec_zb = TimingBeltSpec(
        profile='HTD_5M', driver_teeth=24, driven_teeth=48, belt_width_mm=25.0,
        driver_rpm=1500.0, driver_torque_nm=8.0, belt_teeth=res_cd.belt_teeth,
    )
    res_zb = analyze_timing_belt_drive(spec_zb)
    assert res_zb.center_distance_mm == pytest.approx(res_cd.center_distance_mm, rel=1e-9)

    # Verify span natural frequency closed form: fn = 1/(2*L) * sqrt(T_install / m')
    m_per_m = get_timing_belt_profile('HTD_5M').mass_kg_per_m_per_mm_width * 25.0
    expected_fn = (1.0 / (2.0 * res_cd.span_length_mm * 1e-3)) * math.sqrt(res_cd.installation_tension_n / m_per_m)
    assert res_cd.span_natural_freq_hz == pytest.approx(expected_fn, rel=1e-9)

    # High ratio + short CD triggers TIM < 6 warning
    low_tim = analyze_timing_belt_drive(
        TimingBeltSpec(
            profile='GT2_2M', driver_teeth=12, driven_teeth=96, belt_width_mm=6.0,
            driver_rpm=1000.0, driver_torque_nm=0.4, target_center_distance_mm=45.0,
        )
    )
    assert low_tim.teeth_in_mesh < 6
    assert low_tim.tim_adequate is False
    assert low_tim.passes_design is False
    assert json.dumps(res_cd.to_dict())


def test_harmonic_drive_piecewise_stiffness_and_l10h():
    # Low torque (<= t1=7 Nm): k1 governs
    r_lo = analyze_harmonic_drive(HarmonicDriveSpec(flexspline_teeth=200, circular_spline_teeth=202, output_torque_nm=5.0))
    assert r_lo.gear_ratio == pytest.approx(100.0, rel=1e-9)
    assert r_lo.tangent_stiffness_nm_per_arcmin == pytest.approx(4.7, rel=1e-9)
    assert r_lo.windup_angle_arcmin == pytest.approx(5.0 / 4.7, rel=1e-9)
    assert r_lo.total_positioning_error_arcmin == pytest.approx(5.0 / 4.7 + 0.5, rel=1e-9)

    # Mid torque (t1 < T <= t2): k1 + k2
    r_mid = analyze_harmonic_drive(HarmonicDriveSpec(output_torque_nm=20.0))
    assert r_mid.tangent_stiffness_nm_per_arcmin == pytest.approx(6.1, rel=1e-9)
    assert r_mid.windup_angle_arcmin == pytest.approx(7.0 / 4.7 + 13.0 / 6.1, rel=1e-9)
    assert r_mid.passes_design is True

    # High torque (> t2=25 Nm, > rated=40 Nm): k1 + k2 + k3, fatigue fails
    r_hi = analyze_harmonic_drive(HarmonicDriveSpec(output_torque_nm=50.0))
    assert r_hi.tangent_stiffness_nm_per_arcmin == pytest.approx(7.1, rel=1e-9)
    assert r_hi.windup_angle_arcmin == pytest.approx(7.0 / 4.7 + 18.0 / 6.1 + 25.0 / 7.1, rel=1e-9)
    assert r_hi.passes_design is False
    assert r_hi.wave_gen_l10h_hours < r_mid.wave_gen_l10h_hours
    assert json.dumps(r_mid.to_dict())


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown profile'):
        get_timing_belt_profile('T10')
    with pytest.raises(ValueError, match='Specify either'):
        analyze_timing_belt_drive(TimingBeltSpec('HTD_5M', 20, 40, 15.0, 1000.0, 5.0))
    with pytest.raises(ValueError, match='positive even integer'):
        analyze_harmonic_drive(HarmonicDriveSpec(flexspline_teeth=200, circular_spline_teeth=201))
    with pytest.raises(ValueError, match='t2_nm'):
        analyze_harmonic_drive(HarmonicDriveSpec(t1_nm=20.0, t2_nm=10.0))


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.toolbox.timing_belt_harmonic; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
