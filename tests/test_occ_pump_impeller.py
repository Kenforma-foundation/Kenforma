"""Tests for kenforma.physics.occ_pump_impeller (turbomachinery & lazy OCC B-Rep)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.occ_pump_impeller import (
    PumpImpellerSpec,
    analyze_pump_impeller,
    build_pump_impeller_occ,
)
from kenforma.units import mm


def test_pump_impeller_euler_head_slip_and_npsh() -> None:
    spec = PumpImpellerSpec(
        inlet_diameter=80.0 * mm,
        outlet_diameter=200.0 * mm,
        inlet_blade_width=24.0 * mm,
        outlet_blade_width=14.0 * mm,
        hub_diameter=42.0 * mm,
        bore_diameter=22.0 * mm,
        num_blades=7,
        outlet_blade_angle_deg=25.0,
        rpm=2900.0,
        flow_rate_m3_h=60.0,
        npsha_m=8.0,
    )
    res = analyze_pump_impeller(spec)
    assert res.u2_tip_speed_m_s > res.u1_tip_speed_m_s > 0.0
    assert 0.5 < res.slip_factor_wiesner < 1.0
    assert res.euler_head_ideal_m > res.euler_head_slip_m > res.actual_head_m > 15.0
    assert 0.65 <= res.hydraulic_efficiency <= 0.92
    assert res.shaft_power_kw > res.hydraulic_power_kw > 0.0
    assert res.specific_speed_nq > 5.0
    assert res.npshr_m > 0.0
    assert res.cavitation_ok is True
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['num_blades'] == 7


def test_more_blades_increases_wiesner_slip_factor_and_head() -> None:
    few = analyze_pump_impeller(PumpImpellerSpec(
        80.0 * mm, 200.0 * mm, 24.0 * mm, 14.0 * mm, 42.0 * mm, 22.0 * mm, num_blades=4,
    ))
    many = analyze_pump_impeller(PumpImpellerSpec(
        80.0 * mm, 200.0 * mm, 24.0 * mm, 14.0 * mm, 42.0 * mm, 22.0 * mm, num_blades=9,
    ))
    assert many.slip_factor_wiesner > few.slip_factor_wiesner
    assert many.actual_head_m > few.actual_head_m


def test_validation_refuses_bare_numbers_and_bad_diameters() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_pump_impeller(PumpImpellerSpec(80.0, 200.0 * mm, 24.0 * mm, 14.0 * mm, 42.0 * mm, 22.0 * mm))
    with pytest.raises(ValueError, match='outlet_diameter'):
        analyze_pump_impeller(PumpImpellerSpec(200.0 * mm, 150.0 * mm, 24.0 * mm, 14.0 * mm, 42.0 * mm, 22.0 * mm))
    with pytest.raises(ValueError, match='bore_diameter'):
        analyze_pump_impeller(PumpImpellerSpec(80.0 * mm, 200.0 * mm, 24.0 * mm, 14.0 * mm, 42.0 * mm, 50.0 * mm))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.occ_pump_impeller as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "build_pump_impeller_occ")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.occ
def test_build_pump_impeller_occ_valid_brep_volume_and_bbox() -> None:
    spec = PumpImpellerSpec(
        inlet_diameter=80.0 * mm,
        outlet_diameter=200.0 * mm,
        inlet_blade_width=24.0 * mm,
        outlet_blade_width=14.0 * mm,
        hub_diameter=42.0 * mm,
        bore_diameter=22.0 * mm,
        shroud_thickness=5.0 * mm,
        blade_thickness=3.5 * mm,
        num_blades=6,
    )
    built = build_pump_impeller_occ(spec)
    assert built.is_valid is True
    assert len(built.blade_shapes) == 6
    assert built.shroud_hub_volume_mm3 > 0.0
    assert built.blades_volume_mm3 > 0.0
    assert built.total_volume_mm3 == pytest.approx(built.shroud_hub_volume_mm3 + built.blades_volume_mm3, rel=1e-9)
    assert built.bbox_min_mm[0] == pytest.approx(-100.0, abs=0.5)
    assert built.bbox_max_mm[0] == pytest.approx(100.0, abs=0.5)
    assert built.bbox_min_mm[2] == pytest.approx(0.0, abs=0.2)
    assert built.bbox_max_mm[2] == pytest.approx(29.0, abs=0.2)
    payload = json.loads(json.dumps(built.to_dict()))
    assert payload['is_valid'] is True
    assert payload['num_blades'] == 6
