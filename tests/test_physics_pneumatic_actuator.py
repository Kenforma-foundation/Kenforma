"""Tests for kenforma.physics.pneumatic_actuator (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.physics.pneumatic_actuator import (
    PneumaticCylinderSpec,
    analyze_iso6358_valve_flow,
    analyze_pneumatic_cylinder,
)
from kenforma.units import inch, mm


def test_iso6358_choked_and_subsonic_flow() -> None:
    # Choked: p2/p1 = 0.2 <= b = 0.35 -> exact q_nl_s = C * p1_bar at 20 C
    chk1 = analyze_iso6358_valve_flow(3.0, 0.35, p1_abs_kpa=700.0, p2_abs_kpa=140.0, temp_c=20.0)
    chk2 = analyze_iso6358_valve_flow(3.0, 0.35, p1_abs_kpa=700.0, p2_abs_kpa=100.0, temp_c=20.0)
    assert chk1.is_choked is True
    assert chk1.flow_nl_s == pytest.approx(3.0 * 7.0, rel=1e-12)
    assert chk1.flow_nl_s == pytest.approx(chk2.flow_nl_s, rel=1e-12)
    assert chk1.flow_nl_min == pytest.approx(60.0 * chk1.flow_nl_s, rel=1e-12)
    assert chk1.flow_scfm == pytest.approx(chk1.flow_nl_min / 28.316846592, rel=1e-9)

    # Subsonic: p2/p1 = 0.7 > b = 0.35
    sub = analyze_iso6358_valve_flow(3.0, 0.35, p1_abs_kpa=700.0, p2_abs_kpa=490.0, temp_c=20.0)
    expected_factor = math.sqrt(1.0 - ((0.7 - 0.35) / (1.0 - 0.35)) ** 2)
    assert sub.is_choked is False
    assert sub.flow_nl_s == pytest.approx(chk1.flow_nl_s * expected_factor, rel=1e-12)


def test_pneumatic_cylinder_forces_cushioning_and_air_consumption() -> None:
    spec = PneumaticCylinderSpec(
        bore_diameter=50.0 * mm,
        rod_diameter=20.0 * mm,
        stroke=200.0 * mm,
        supply_gauge_kpa=600.0,
        back_pressure_gauge_kpa=50.0,
        seal_friction_fraction=0.10,
        moving_mass_kg=4.0,
        target_velocity_m_s=0.5,
        cushion_length=20.0 * mm,
        cycles_per_min=30.0,
    )
    res = analyze_pneumatic_cylinder(spec)
    a_ext = 0.25 * math.pi * 2500.0
    a_ret = 0.25 * math.pi * (2500.0 - 400.0)
    assert res.extend_force_theoretical_n == pytest.approx(0.6 * a_ext, rel=1e-12)
    assert res.retract_force_theoretical_n == pytest.approx(0.6 * a_ret, rel=1e-12)
    assert res.extend_force_effective_n < res.extend_force_theoretical_n
    assert res.extend_force_effective_n > res.retract_force_effective_n
    assert res.kinetic_energy_j == pytest.approx(0.5 * 4.0 * 0.25, rel=1e-12)
    assert res.cushioning_ok is True
    assert res.extend_fill_time_s > res.retract_fill_time_s > 0.0
    assert res.air_consumption_nl_min == pytest.approx(30.0 * res.free_air_per_cycle_nl, rel=1e-12)
    assert res.air_consumption_scfm > 0.0

    # Heavy fast load overwhelms cushion
    heavy = PneumaticCylinderSpec(
        bore_diameter=32.0 * mm, rod_diameter=12.0 * mm, stroke=200.0 * mm,
        moving_mass_kg=40.0, target_velocity_m_s=2.0, cushion_length=15.0 * mm,
    )
    assert analyze_pneumatic_cylinder(heavy).cushioning_ok is False


def test_inch_mm_parity_json_refusals_and_zero_occ_import_hygiene() -> None:
    r_mm = analyze_pneumatic_cylinder(PneumaticCylinderSpec(50.8 * mm, 25.4 * mm, 254.0 * mm, cushion_length=25.4 * mm))
    r_in = analyze_pneumatic_cylinder(PneumaticCylinderSpec(2.0 * inch, 1.0 * inch, 10.0 * inch, cushion_length=1.0 * inch))
    assert r_in.extend_force_effective_n == pytest.approx(r_mm.extend_force_effective_n, rel=1e-12)
    assert r_in.air_consumption_nl_min == pytest.approx(r_mm.air_consumption_nl_min, rel=1e-12)

    for obj in (r_mm, analyze_iso6358_valve_flow(2.0, 0.3, 600.0, 200.0)):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(TypeError):
        analyze_pneumatic_cylinder(PneumaticCylinderSpec(50.0, 20.0 * mm, 200.0 * mm))
    with pytest.raises(ValueError, match='rod_diameter'):
        analyze_pneumatic_cylinder(PneumaticCylinderSpec(50.0 * mm, 50.0 * mm, 200.0 * mm))
    with pytest.raises(ValueError, match='strictly less'):
        analyze_iso6358_valve_flow(2.0, 0.3, 500.0, 500.0)
    with pytest.raises(ValueError, match='cannot exceed stroke'):
        analyze_pneumatic_cylinder(PneumaticCylinderSpec(50.0 * mm, 20.0 * mm, 50.0 * mm, cushion_length=60.0 * mm))

    code = (
        'import sys; '
        'import kenforma.physics.pneumatic_actuator as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_pneumatic_cylinder")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
