"""Tests for Routing v7 water-hammer & bladder accumulator sizing."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.water_hammer_surge import (
    FLUID_PRESETS,
    PIPE_MATERIALS,
    PipeLineSpec,
    analyze_water_hammer,
    size_bladder_accumulator,
    sweep_valve_closure_curve,
)
from kenforma.units import inch, meter, mm


def test_korteweg_wave_speed_and_restraint_ordering() -> None:
    line = PipeLineSpec(
        pipe_length=150.0 * meter,
        inner_diameter=100.0 * mm,
        wall_thickness=6.0 * mm,
        restraint='anchored_throughout',
    )
    res_steel = analyze_water_hammer(line, fluid='water', pipe_material='carbon_steel')
    res_al = analyze_water_hammer(line, fluid='water', pipe_material='aluminum_6061')
    res_hdpe = analyze_water_hammer(line, fluid='water', pipe_material='hdpe_pe100')

    # Stiffer pipe wall yields higher Korteweg wave speed
    assert 1200.0 < res_steel.wave_speed_m_s < 1450.0
    assert res_steel.wave_speed_m_s > res_al.wave_speed_m_s > res_hdpe.wave_speed_m_s

    # Restraint factor psi (for nu < 0.5): 1 - nu/2 < 1 - nu^2 < 1.0
    r_up = analyze_water_hammer(
        PipeLineSpec(150.0 * meter, 100.0 * mm, 6.0 * mm, restraint='anchored_upstream'),
        fluid='water',
        pipe_material='carbon_steel',
    )
    r_exp = analyze_water_hammer(
        PipeLineSpec(150.0 * meter, 100.0 * mm, 6.0 * mm, restraint='expansion_joints'),
        fluid='water',
        pipe_material='carbon_steel',
    )
    assert r_up.restraint_psi < res_steel.restraint_psi < r_exp.restraint_psi
    assert r_up.wave_speed_m_s > res_steel.wave_speed_m_s > r_exp.wave_speed_m_s


def test_rapid_vs_slow_closure_and_pipe_rating_checks() -> None:
    line = PipeLineSpec(
        pipe_length=200.0 * meter,
        inner_diameter=80.0 * mm,
        wall_thickness=4.0 * mm,
    )
    rapid = analyze_water_hammer(
        line,
        fluid='water',
        pipe_material='carbon_steel',
        initial_velocity_m_s=3.0,
        valve_closure_time_s=0.05,
        operating_pressure_bar=6.0,
    )
    assert rapid.closure_regime == 'rapid'
    assert rapid.effective_surge_bar == pytest.approx(rapid.joukowsky_surge_bar, rel=1e-9)
    assert any('Rapid closure' in w for w in rapid.warnings)
    assert any('cavitation' in w for w in rapid.warnings)

    # Slow closure at 2 * T_c cuts effective surge exactly in half
    slow = analyze_water_hammer(
        line,
        fluid='water',
        pipe_material='carbon_steel',
        initial_velocity_m_s=3.0,
        valve_closure_time_s=2.0 * rapid.critical_closure_time_s,
        operating_pressure_bar=6.0,
    )
    assert slow.closure_regime == 'slow'
    assert slow.effective_surge_bar == pytest.approx(0.5 * rapid.joukowsky_surge_bar, rel=1e-9)

    # Low pipe rating triggers rating violation
    over = analyze_water_hammer(
        line,
        initial_velocity_m_s=3.0,
        valve_closure_time_s=0.05,
        operating_pressure_bar=6.0,
        pipe_pressure_rating_bar=20.0,
    )
    assert not over.is_within_pipe_rating
    assert over.pressure_margin_bar < 0.0
    assert any('exceeds pipe rating' in w for w in over.warnings)

    curve = sweep_valve_closure_curve(line, initial_velocity_m_s=2.5)
    assert len(curve) == 7
    assert curve[0]['closure_regime'] == 'rapid'
    assert curve[-1]['closure_regime'] == 'slow'
    assert curve[-1]['effective_surge_bar'] < curve[0]['effective_surge_bar']


def test_bladder_accumulator_sizing_and_polytropic_behavior() -> None:
    line = PipeLineSpec(
        pipe_length=120.0 * meter,
        inner_diameter=100.0 * mm,
        wall_thickness=5.0 * mm,
    )
    acc_ad = size_bladder_accumulator(
        line,
        fluid='water',
        velocity_change_m_s=2.5,
        operating_pressure_bar=5.0,
        target_max_pressure_bar=9.0,
        polytropic_exponent=1.4,
    )
    acc_iso = size_bladder_accumulator(
        line,
        fluid='water',
        velocity_change_m_s=2.5,
        operating_pressure_bar=5.0,
        target_max_pressure_bar=9.0,
        polytropic_exponent=1.0,
    )
    acc_tight = size_bladder_accumulator(
        line,
        fluid='water',
        velocity_change_m_s=2.5,
        operating_pressure_bar=5.0,
        target_max_pressure_bar=7.0,
        polytropic_exponent=1.4,
    )

    assert acc_ad.fluid_kinetic_energy_j > 0.0
    assert acc_ad.recommended_standard_volume_l >= acc_ad.required_nominal_volume_l
    # Adiabatic compression is stiffer than isothermal -> requires larger gas volume
    assert acc_ad.required_nominal_volume_l > acc_iso.required_nominal_volume_l
    # Tighter max surge cap requires larger accumulator volume
    assert acc_tight.required_nominal_volume_l > acc_ad.required_nominal_volume_l


def test_pint_unit_parity_and_json_roundtrip() -> None:
    line_si = PipeLineSpec(
        pipe_length=25.4 * meter,
        inner_diameter=50.8 * mm,
        wall_thickness=2.54 * mm,
    )
    line_imp = PipeLineSpec(
        pipe_length=1000.0 * inch,
        inner_diameter=2.0 * inch,
        wall_thickness=0.1 * inch,
    )
    r_si = analyze_water_hammer(line_si, initial_velocity_m_s=2.0, valve_closure_time_s=0.01)
    r_imp = analyze_water_hammer(line_imp, initial_velocity_m_s=2.0, valve_closure_time_s=0.01)
    assert r_si.wave_speed_m_s == pytest.approx(r_imp.wave_speed_m_s, rel=1e-9)
    assert r_si.peak_pressure_bar == pytest.approx(r_imp.peak_pressure_bar, rel=1e-9)

    a_si = size_bladder_accumulator(line_si, velocity_change_m_s=2.0)
    a_imp = size_bladder_accumulator(line_imp, velocity_change_m_s=2.0)
    assert a_si.required_nominal_volume_l == pytest.approx(
        a_imp.required_nominal_volume_l, rel=1e-9
    )

    for obj in (r_si, a_si):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['warnings'], list)
    assert len(FLUID_PRESETS) >= 5
    assert len(PIPE_MATERIALS) >= 6


def test_validation_refusals() -> None:
    bad_bare = PipeLineSpec(100.0, 50.0 * mm, 4.0 * mm)
    with pytest.raises(TypeError):
        analyze_water_hammer(bad_bare)

    good = PipeLineSpec(100.0 * meter, 50.0 * mm, 4.0 * mm)
    with pytest.raises(ValueError):
        analyze_water_hammer(good, fluid='mercury')
    with pytest.raises(ValueError):
        analyze_water_hammer(good, pipe_material='wood')
    with pytest.raises(ValueError):
        analyze_water_hammer(good, initial_velocity_m_s=1.0, final_velocity_m_s=2.0)
    with pytest.raises(ValueError):
        size_bladder_accumulator(
            good, operating_pressure_bar=10.0, target_max_pressure_bar=8.0
        )
    with pytest.raises(ValueError):
        size_bladder_accumulator(
            good, operating_pressure_bar=5.0, precharge_pressure_bar=6.0
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.routing.water_hammer_surge\n'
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
