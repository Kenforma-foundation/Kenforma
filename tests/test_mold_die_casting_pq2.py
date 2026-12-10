"""Tests for Mold v3 HPDC gate velocity, cavity fill & NADCA P-Q^2 window."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.mold.die_casting_pq2 import (
    HPDC_ALLOYS,
    DieCastingPQ2Spec,
    analyze_die_casting_pq2,
)
from kenforma.units import inch, mm


def test_a380_pq2_intersection_identity_and_nadca_window() -> None:
    spec = DieCastingPQ2Spec(
        wall_thickness=2.5 * mm,
        cavity_volume_cm3=220.0,
        projected_area_cm2=250.0,
        plunger_diameter=60.0 * mm,
        shot_sleeve_length=280.0 * mm,
        machine_static_pressure_mpa=15.0,
        machine_dry_shot_speed_m_s=4.5,
        machine_clamp_tonnes=450.0,
        alloy='a380_al',
    )
    res = analyze_die_casting_pq2(spec)
    # Exact P-Q^2 machine line identity at operating point
    p_mach_at_op = res.machine_static_pressure_mpa * (
        1.0 - (res.operating_flow_l_s / res.machine_dry_flow_l_s) ** 2
    )
    assert res.operating_pressure_mpa == pytest.approx(p_mach_at_op, rel=1e-9)
    assert res.in_sleeve_fill_window
    assert res.is_clamp_sufficient
    assert len(res.pq2_curve_flow_l_s) == 6
    assert res.pq2_machine_pressure_mpa[0] == pytest.approx(15.0)
    assert res.pq2_machine_pressure_mpa[-1] == pytest.approx(0.0, abs=1e-9)

    # Alloy comparison: AZ91D Mg fills faster than A380 Al; Zamak 3 needs less clamp force
    mg = analyze_die_casting_pq2(
        DieCastingPQ2Spec(
            2.5 * mm, 220.0, 250.0, 60.0 * mm, 280.0 * mm, alloy='az91d_mg'
        )
    )
    zn = analyze_die_casting_pq2(
        DieCastingPQ2Spec(
            2.5 * mm, 220.0, 250.0, 60.0 * mm, 280.0 * mm, alloy='zamak_3_zn'
        )
    )
    assert mg.target_fill_time_ms < res.target_fill_time_ms
    assert zn.required_clamp_tonnes < res.required_clamp_tonnes


def test_out_of_window_warnings_cold_shut_flashing_and_sleeve_fill() -> None:
    bad = analyze_die_casting_pq2(
        DieCastingPQ2Spec(
            wall_thickness=2.0 * mm,
            cavity_volume_cm3=100.0,
            projected_area_cm2=400.0,
            plunger_diameter=90.0 * mm,
            shot_sleeve_length=450.0 * mm,
            machine_static_pressure_mpa=10.0,
            machine_dry_shot_speed_m_s=2.0,
            machine_clamp_tonnes=200.0,
            gate_area_mm2=600.0,
            alloy='a380_al',
        )
    )
    assert not bad.is_in_nadca_window
    assert not bad.in_gate_velocity_window
    assert not bad.in_sleeve_fill_window
    assert not bad.is_clamp_sufficient
    assert any('cold-shut' in w for w in bad.warnings)
    assert any('Low shot-sleeve fill' in w for w in bad.warnings)
    assert any('flashing' in w for w in bad.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    r_mm = analyze_die_casting_pq2(
        DieCastingPQ2Spec(2.54 * mm, 200.0, 220.0, 50.8 * mm, 254.0 * mm)
    )
    r_in = analyze_die_casting_pq2(
        DieCastingPQ2Spec(0.1 * inch, 200.0, 220.0, 2.0 * inch, 10.0 * inch)
    )
    assert r_mm.operating_gate_velocity_m_s == pytest.approx(r_in.operating_gate_velocity_m_s, rel=1e-9)
    assert r_mm.shot_sleeve_fill_pct == pytest.approx(r_in.shot_sleeve_fill_pct, rel=1e-9)

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert isinstance(payload['warnings'], list)
    assert len(HPDC_ALLOYS) >= 5

    with pytest.raises(TypeError):
        analyze_die_casting_pq2(DieCastingPQ2Spec(2.5, 200.0, 220.0, 60.0 * mm, 280.0 * mm))
    with pytest.raises(ValueError):
        analyze_die_casting_pq2(
            DieCastingPQ2Spec(2.5 * mm, 200.0, 220.0, 60.0 * mm, 280.0 * mm, alloy='lead')
        )
    with pytest.raises(ValueError):
        analyze_die_casting_pq2(
            DieCastingPQ2Spec(2.5 * mm, -10.0, 220.0, 60.0 * mm, 280.0 * mm)
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.mold.die_casting_pq2\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
