"""Tests for the Centrifugal Pump Curve, System Curve & NPSH Cavitation Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.pump_system_curve import (
    CentrifugalPumpCurve,
    PumpOperatingPointResult,
    SystemCurveSpec,
    scale_pump_affinity_laws,
    solve_pump_operating_point,
)


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.physics.pump_system_curve must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.physics.pump_system_curve; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_operating_point_exact_intersection_and_affinity_laws():
    """Exact quadratic intersection and 2x RPM affinity scaling (2x Q, 4x H, 8x P)."""
    pump = CentrifugalPumpCurve(
        shutoff_head_m=40.0,
        head_coeff_k=0.0005,
        bep_flow_lpm=200.0,
        bep_efficiency=0.80,
        npshr_at_bep_m=3.0,
    )
    # Zero static head system so pure quadratic friction obeys exact affinity scaling
    sys_curve = SystemCurveSpec(static_head_m=0.0, friction_coeff_k=0.0005)
    r1 = solve_pump_operating_point(pump, sys_curve)
    assert isinstance(r1, PumpOperatingPointResult)
    # 40 - 0.0005 Q^2 = 0.0005 Q^2 -> Q = sqrt(40000) = 200 LPM, H = 20 m
    assert r1.operating_flow_lpm == pytest.approx(200.0, rel=1e-9)
    assert r1.operating_head_m == pytest.approx(20.0, rel=1e-9)
    assert r1.efficiency == pytest.approx(0.80, rel=1e-9)
    assert r1.cavitation_safe is True

    # 2x RPM -> 2x Q, 4x H, 8x hydraulic & shaft power
    pump_2x = scale_pump_affinity_laws(pump, rpm_ratio=2.0)
    r2 = solve_pump_operating_point(pump_2x, sys_curve)
    assert r2.operating_flow_lpm == pytest.approx(2.0 * r1.operating_flow_lpm, rel=1e-9)
    assert r2.operating_head_m == pytest.approx(4.0 * r1.operating_head_m, rel=1e-9)
    assert r2.hydraulic_power_w == pytest.approx(8.0 * r1.hydraulic_power_w, rel=1e-9)
    assert r2.shaft_power_w == pytest.approx(8.0 * r1.shaft_power_w, rel=1e-9)

    decoded = json.loads(json.dumps(r1.to_dict()))
    assert decoded['cavitation_safe'] is True
    assert decoded['operating_flow_lpm'] == pytest.approx(200.0, abs=1e-3)


def test_cavitation_unsafe_and_high_static_head_refusals():
    """Low suction pressure triggers cavitation_safe=False; static_head >= shutoff raises."""
    pump = CentrifugalPumpCurve(30.0, 0.0004, 150.0, bep_efficiency=0.75, npshr_at_bep_m=4.5)
    low_suction = SystemCurveSpec(
        static_head_m=10.0,
        friction_coeff_k=0.0005,
        suction_pressure_kpa=45.0,
        suction_static_head_m=-2.0,
        suction_loss_m=1.5,
        vapor_pressure_kpa=12.0,
    )
    res = solve_pump_operating_point(pump, low_suction)
    assert res.npsh_margin_m < 0.0
    assert res.cavitation_safe is False

    too_high = SystemCurveSpec(static_head_m=35.0, friction_coeff_k=0.0005)
    with pytest.raises(ValueError, match='shutoff_head_m'):
        solve_pump_operating_point(pump, too_high)

    with pytest.raises(ValueError):
        CentrifugalPumpCurve(30.0, 0.0004, 150.0, bep_efficiency=1.2)
    with pytest.raises(ValueError):
        scale_pump_affinity_laws(pump, rpm_ratio=0.0)
    with pytest.raises(TypeError):
        CentrifugalPumpCurve(True, 0.0004, 150.0)
