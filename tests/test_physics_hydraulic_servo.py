"""Tests for kenforma.physics.hydraulic_servo (hydraulic actuator & servo-valve bandwidth)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.hydraulic_servo import (
    AccumulatorAssistSpec,
    HydraulicServoSpec,
    analyze_hydraulic_servo_actuator,
    compute_effective_bulk_modulus,
    size_servo_accumulator_assist,
)
from kenforma.units import mm


def test_effective_bulk_modulus_air_and_hose_compliance() -> None:
    neat = compute_effective_bulk_modulus(20.0, air_fraction_atm=0.0, hose_volume_ratio=0.0)
    assert neat.effective_bulk_modulus_mpa == pytest.approx(1500.0, rel=1e-9)
    assert neat.reduction_pct == pytest.approx(0.0, abs=1e-9)

    aerated_low_p = compute_effective_bulk_modulus(5.0, air_fraction_atm=0.01, hose_volume_ratio=0.15)
    aerated_high_p = compute_effective_bulk_modulus(25.0, air_fraction_atm=0.01, hose_volume_ratio=0.15)
    assert aerated_low_p.effective_bulk_modulus_mpa < aerated_high_p.effective_bulk_modulus_mpa < 1500.0
    assert aerated_low_p.reduction_pct > aerated_high_p.reduction_pct > 0.0


def test_hydraulic_servo_actuator_stiffness_frequency_and_bandwidth() -> None:
    spec = HydraulicServoSpec(
        bore_diameter=63.0 * mm,
        rod_diameter=36.0 * mm,
        stroke=200.0 * mm,
        moving_mass_kg=80.0,
        supply_pressure_mpa=21.0,
        load_force_n=12_000.0,
        valve_rated_flow_lpm=45.0,
        valve_bandwidth_hz=90.0,
        target_bandwidth_hz=8.0,
        target_velocity_m_s=0.30,
    )
    res = analyze_hydraulic_servo_actuator(spec)
    assert res.oil_column_stiffness_n_per_m > 1e7
    assert res.natural_freq_hz > 40.0
    assert res.damping_ratio_zeta > 0.0
    assert res.available_valve_dp_mpa > 10.0
    assert res.max_loaded_velocity_m_s > 0.30
    assert res.meets_bandwidth is True
    assert res.meets_velocity is True
    assert res.passes_design is True
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['passes_design'] is True

    # Higher moving mass lowers natural frequency; higher leakage raises damping ratio.
    heavy = analyze_hydraulic_servo_actuator(HydraulicServoSpec(
        bore_diameter=63.0 * mm, rod_diameter=36.0 * mm, stroke=200.0 * mm,
        moving_mass_kg=320.0, leakage_coeff_lpm_per_mpa=0.25,
    ))
    assert heavy.natural_freq_hz == pytest.approx(res.natural_freq_hz * 0.5, rel=1e-6)
    assert heavy.damping_ratio_zeta > res.damping_ratio_zeta


def test_accumulator_peak_flow_assist_sizing() -> None:
    assist = size_servo_accumulator_assist(AccumulatorAssistSpec(
        peak_flow_lpm=90.0, pump_flow_lpm=30.0, burst_duration_s=2.0,
        max_pressure_mpa=21.0, min_pressure_mpa=16.0,
    ))
    assert assist.assist_needed is True
    assert assist.deficit_flow_lpm == pytest.approx(60.0, rel=1e-9)
    assert assist.required_oil_volume_l == pytest.approx(2.0, rel=1e-9)
    assert assist.recommended_standard_volume_l >= assist.min_gas_volume_l > 2.0
    payload = json.loads(json.dumps(assist.to_dict()))
    assert payload['assist_needed'] is True

    no_assist = size_servo_accumulator_assist(AccumulatorAssistSpec(
        peak_flow_lpm=25.0, pump_flow_lpm=30.0, burst_duration_s=2.0,
        max_pressure_mpa=21.0, min_pressure_mpa=16.0,
    ))
    assert no_assist.assist_needed is False
    assert no_assist.recommended_standard_volume_l == 0.0


def test_validation_refuses_bare_numbers_and_bad_geometry() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_hydraulic_servo_actuator(HydraulicServoSpec(63.0, 36.0 * mm, 200.0 * mm, 80.0))
    with pytest.raises(ValueError, match='rod_diameter'):
        analyze_hydraulic_servo_actuator(HydraulicServoSpec(50.0 * mm, 55.0 * mm, 200.0 * mm, 80.0))
    with pytest.raises(ValueError, match='oil_preset'):
        compute_effective_bulk_modulus(20.0, oil_preset='unknown_oil')


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.hydraulic_servo as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_hydraulic_servo_actuator")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
