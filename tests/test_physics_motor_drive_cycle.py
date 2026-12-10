"""Tests for kenforma.physics.motor_drive_cycle (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.motor_drive_cycle import (
    DriveCycleSegment,
    PMSMMotorSpec,
    analyze_steady_state_point,
    compute_continuous_derating_curve,
    simulate_motor_drive_cycle,
)


def _sample_motor(insulation_class: str = 'F') -> PMSMMotorSpec:
    return PMSMMotorSpec(
        torque_constant_kt_nm_per_a=0.80,
        phase_resistance_20c_ohm=0.15,
        pole_pairs=4,
        kh_hysteresis_w_per_hz=0.12,
        ke_eddy_w_per_hz2=1.5e-4,
        r_th_winding_to_housing_k_w=0.18,
        r_th_housing_to_ambient_k_w=0.22,
        c_th_winding_j_k=450.0,
        c_th_housing_j_k=1800.0,
        ambient_temp_c=40.0,
        insulation_class=insulation_class,
    )


def test_transient_rk4_converges_to_exact_steady_state() -> None:
    motor = _sample_motor('F')
    ss = analyze_steady_state_point(motor, torque_nm=10.0, rpm=3000.0)
    assert ss.thermal_runaway is False
    assert ss.passes_thermal is True
    assert ss.winding_temp_c > ss.housing_temp_c > motor.ambient_temp_c
    assert 0.80 < ss.efficiency < 0.99

    # Integrate for 10x thermal time constants -> converges to exact steady state
    sim = simulate_motor_drive_cycle(
        motor, [DriveCycleSegment('soak', torque_nm=10.0, rpm=3000.0, duration_s=6000.0)], dt_s=1.0
    )
    assert sim.final_winding_temp_c == pytest.approx(ss.winding_temp_c, abs=0.05)
    assert sim.final_housing_temp_c == pytest.approx(ss.housing_temp_c, abs=0.05)


def test_continuous_derating_curve_exact_roundtrip_and_runaway() -> None:
    motor = _sample_motor('F')
    der = compute_continuous_derating_curve(motor, [0.0, 2000.0, 5000.0, 8000.0], temp_margin_c=5.0)
    assert der.max_winding_temp_c == pytest.approx(150.0, abs=1e-12)
    # Continuous torque decreases monotonically with RPM as iron losses rise
    for i in range(len(der.continuous_torque_nm) - 1):
        assert der.continuous_torque_nm[i] > der.continuous_torque_nm[i + 1]

    # Plugging rated continuous torque back into steady-state hits exact 150 C
    check = analyze_steady_state_point(motor, der.continuous_torque_nm[2], 5000.0)
    assert check.winding_temp_c == pytest.approx(150.0, abs=1e-6)

    # Extreme overload triggers positive-feedback thermal runaway
    runaway = analyze_steady_state_point(motor, torque_nm=150.0, rpm=1000.0)
    assert runaway.thermal_runaway is True and runaway.passes_thermal is False


def test_burst_cruise_cooldown_cycle_and_insulation_classes() -> None:
    segs = [
        DriveCycleSegment('burst', torque_nm=25.0, rpm=2500.0, duration_s=30.0),
        DriveCycleSegment('cruise', torque_nm=8.0, rpm=3000.0, duration_s=120.0),
        DriveCycleSegment('idle', torque_nm=0.0, rpm=0.0, duration_s=60.0),
    ]
    res_f = simulate_motor_drive_cycle(_sample_motor('F'), segs)
    res_h = simulate_motor_drive_cycle(_sample_motor('H'), segs)

    assert res_f.segment_end_winding_c[0] > 40.0
    assert res_f.segment_end_winding_c[2] < res_f.peak_winding_temp_c
    assert res_h.thermal_margin_c == pytest.approx(res_f.thermal_margin_c + 25.0, rel=1e-12)
    assert res_f.mech_energy_wh > 0.0 and res_f.loss_energy_wh > 0.0
    assert 0.5 < res_f.cycle_efficiency < 1.0

    for obj in (
        analyze_steady_state_point(_sample_motor(), 10.0, 2000.0),
        compute_continuous_derating_curve(_sample_motor(), [0.0, 3000.0]),
        res_f,
    ):
        assert json.loads(json.dumps(obj.to_dict())) is not None


def test_refusals_and_zero_occ_qt_opengl_import_hygiene() -> None:
    with pytest.raises(ValueError, match='Unknown insulation_class'):
        analyze_steady_state_point(_sample_motor('Z'), 5.0, 1000.0)
    with pytest.raises(ValueError, match='at least one'):
        simulate_motor_drive_cycle(_sample_motor(), [])
    with pytest.raises(TypeError):
        analyze_steady_state_point(_sample_motor(), '10', 1000.0)  # type: ignore[arg-type]

    code = (
        'import sys; '
        'import kenforma.physics.motor_drive_cycle as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "simulate_motor_drive_cycle")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
