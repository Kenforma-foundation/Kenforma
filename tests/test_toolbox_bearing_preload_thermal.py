"""Tests for Rolling-Element Bearing Preload, Duplex Stiffness & ISO 281 Modified Life."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.bearing_preload_thermal import (
    DuplexBearingSpec,
    analyze_bearing_system,
    analyze_bearing_thermal_clearance,
    analyze_duplex_bearing_preload,
    compute_iso281_modified_life,
    get_bearing_preload_preset,
)


def test_duplex_preload_equilibrium_unloading_and_contact_angle():
    spec = get_bearing_preload_preset('spindle_7014_db_highspeed')
    res0 = analyze_duplex_bearing_preload(spec, external_axial_load_n=0.0)
    assert res0.loaded_bearing_force_n == pytest.approx(spec.preload_force_n, rel=1e-9)
    assert res0.relieved_bearing_force_n == pytest.approx(spec.preload_force_n, rel=1e-9)
    assert res0.axial_deflection_um == pytest.approx(0.0, abs=1e-12)
    assert res0.axial_stiffness_n_per_um == pytest.approx(res0.zero_load_stiffness_n_per_um, rel=1e-9)
    assert res0.unloading_threshold_n == pytest.approx(2.0 * math.sqrt(2.0) * spec.preload_force_n, rel=1e-9)
    assert res0.is_unloaded is False

    # Partial load below unloading threshold: f1 - f2 == Fa, f2 > 0
    fa_mid = 1500.0
    res_mid = analyze_duplex_bearing_preload(spec, external_axial_load_n=fa_mid)
    assert res_mid.is_unloaded is False
    assert res_mid.relieved_bearing_force_n > 0.0
    assert res_mid.loaded_bearing_force_n - res_mid.relieved_bearing_force_n == pytest.approx(fa_mid, rel=1e-6)
    assert res_mid.operating_contact_angle_deg > res0.operating_contact_angle_deg

    # Load above unloading threshold: relieved bearing drops to 0
    fa_hi = res0.unloading_threshold_n * 1.5
    res_hi = analyze_duplex_bearing_preload(spec, external_axial_load_n=fa_hi)
    assert res_hi.is_unloaded is True
    assert res_hi.relieved_bearing_force_n == pytest.approx(0.0, abs=1e-9)
    assert res_hi.loaded_bearing_force_n == pytest.approx(fa_hi, rel=1e-6)
    assert res_hi.operating_contact_angle_deg > res_mid.operating_contact_angle_deg


def test_db_vs_df_moment_span():
    db_spec = get_bearing_preload_preset('spindle_7014_db_highspeed')
    df_spec = DuplexBearingSpec(
        bore_mm=db_spec.bore_mm, outer_diameter_mm=db_spec.outer_diameter_mm,
        ball_diameter_mm=db_spec.ball_diameter_mm, num_balls=db_spec.num_balls,
        contact_angle_deg=db_spec.contact_angle_deg, arrangement='DF',
        bearing_spacing_mm=db_spec.bearing_spacing_mm,
        dynamic_capacity_c_kn=db_spec.dynamic_capacity_c_kn,
        fatigue_limit_cu_kn=db_spec.fatigue_limit_cu_kn,
        preload_force_n=db_spec.preload_force_n,
    )
    res_db = analyze_duplex_bearing_preload(db_spec, external_axial_load_n=500.0)
    res_df = analyze_duplex_bearing_preload(df_spec, external_axial_load_n=500.0)
    assert res_db.effective_moment_span_mm > db_spec.bearing_spacing_mm
    assert res_df.effective_moment_span_mm < db_spec.bearing_spacing_mm
    assert res_db.effective_moment_span_mm > res_df.effective_moment_span_mm


def test_iso281_modified_life_viscosity_and_contamination():
    spec = get_bearing_preload_preset('spindle_7014_db_highspeed')
    # High speed (n >= 1000) vs low speed (n < 1000)
    life_hi = compute_iso281_modified_life(
        spec, speed_rpm=6000.0, radial_load_kn=3.0, axial_load_kn=1.5,
        operating_viscosity_cst=24.0, contamination_factor_ec=0.8,
    )
    dm = 0.5 * (spec.bore_mm + spec.outer_diameter_mm)
    expected_nu1_hi = 4500.0 * (6000.0 ** -0.5) * (dm ** -0.5)
    assert life_hi.reference_viscosity_nu1_cst == pytest.approx(expected_nu1_hi, rel=1e-9)
    assert life_hi.viscosity_ratio_kappa == pytest.approx(24.0 / expected_nu1_hi, rel=1e-9)
    assert life_hi.l10_mrev == pytest.approx((spec.dynamic_capacity_c_kn / life_hi.equivalent_load_kn) ** 3.0, rel=1e-9)
    assert life_hi.l10mh_hours == pytest.approx(life_hi.a_iso * life_hi.l10h_hours, rel=1e-9)

    # Low speed branch (n < 1000)
    life_lo = compute_iso281_modified_life(
        spec, speed_rpm=400.0, radial_load_kn=3.0, axial_load_kn=1.5,
        operating_viscosity_cst=12.0, contamination_factor_ec=0.3,
    )
    expected_nu1_lo = 45000.0 * (400.0 ** -0.83) * (dm ** -0.5)
    assert life_lo.reference_viscosity_nu1_cst == pytest.approx(expected_nu1_lo, rel=1e-9)
    assert life_hi.a_iso > life_lo.a_iso


def test_thermal_clearance_loss_and_preload_surge():
    spec = get_bearing_preload_preset('spindle_7014_db_highspeed')
    dm = 0.5 * (spec.bore_mm + spec.outer_diameter_mm)

    # Benign operating condition (small dT = 4 C)
    ok = analyze_bearing_thermal_clearance(
        spec, inner_ring_temp_c=54.0, outer_ring_temp_c=50.0,
        initial_radial_clearance_um=20.0, shaft_interference_um=6.0, housing_interference_um=2.0,
    )
    assert ok.fit_clearance_loss_um == pytest.approx(0.80 * 6.0 + 0.70 * 2.0, rel=1e-9)
    assert ok.thermal_clearance_loss_um == pytest.approx(spec.steel_cte_per_c * 4.0 * dm * 1e3, rel=1e-9)
    assert ok.operating_radial_clearance_um > 0.0
    assert ok.thermal_surge_warning is False
    assert ok.warning_reason == 'ok'

    # Severe thermal gradient (dT = 25 C) triggers clearance loss & preload surge warning
    hot = analyze_bearing_thermal_clearance(
        spec, inner_ring_temp_c=80.0, outer_ring_temp_c=55.0,
        initial_radial_clearance_um=15.0, shaft_interference_um=8.0,
    )
    assert hot.operating_radial_clearance_um < 0.0
    assert hot.thermal_preload_force_n > spec.preload_force_n
    assert hot.preload_surge_ratio > 2.0
    assert hot.thermal_surge_warning is True
    assert 'negative operating radial clearance' in hot.warning_reason

    # Cooler inner ring (dT < 0) produces no preload surge
    cool = analyze_bearing_thermal_clearance(spec, inner_ring_temp_c=40.0, outer_ring_temp_c=48.0)
    assert cool.preload_surge_ratio == pytest.approx(1.0, rel=1e-9)
    assert cool.thermal_surge_warning is False


def test_combined_system_presets_and_validation():
    spec = get_bearing_preload_preset('robot_7210_df_heavy')
    sys_res = analyze_bearing_system(
        spec, speed_rpm=1200.0, radial_load_kn=4.0, axial_load_kn=2.5,
        operating_viscosity_cst=32.0, contamination_factor_ec=0.7,
        inner_ring_temp_c=60.0, outer_ring_temp_c=55.0,
    )
    blob = json.dumps(sys_res.to_dict())
    assert '"arrangement": "DF"' in blob
    assert '"l10mh_hours":' in blob
    assert '"preload_surge_ratio":' in blob

    with pytest.raises(KeyError, match='Unknown preset'):
        get_bearing_preload_preset('unknown_bearing')

    with pytest.raises(ValueError, match='arrangement'):
        bad = DuplexBearingSpec(50.0, 90.0, 12.0, 14, 25.0, arrangement='DT')
        analyze_duplex_bearing_preload(bad)

    with pytest.raises(ValueError, match='radial_load_kn or axial_load_kn'):
        compute_iso281_modified_life(spec, speed_rpm=1000.0, radial_load_kn=0.0, axial_load_kn=0.0)


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.toolbox.bearing_preload_thermal; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
