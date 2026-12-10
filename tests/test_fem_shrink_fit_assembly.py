"""Tests for kenforma.fem.shrink_fit_assembly (Lamé shrink-fit & spin loosening)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.shrink_fit_assembly import (
    SHRINK_FIT_MATERIALS,
    ShrinkFitSpec,
    analyze_shrink_fit_assembly,
)
from kenforma.units import mm


def test_static_shrink_fit_lame_pressure_torque_and_dt() -> None:
    res = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=50.0 * mm,
        hub_outer_diameter=90.0 * mm,
        hub_length=60.0 * mm,
        diametral_interference=0.05 * mm,
        shaft_material='steel_4140',
        hub_material='steel_4140',
        friction_coeff=0.15,
        operating_rpm=0.0,
        applied_torque_nm=600.0,
    ))
    assert res.static_interface_pressure_mpa > 50.0
    assert res.operating_interface_pressure_mpa == pytest.approx(res.static_interface_pressure_mpa, rel=1e-9)
    assert res.hub_bore_hoop_stress_mpa > res.static_interface_pressure_mpa
    assert res.press_fit_force_n > 50_000.0
    assert res.slip_torque_capacity_nm > 600.0
    assert res.required_hub_heating_dt_c > 50.0
    assert res.passes_design is True
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['passes_design'] is True


def test_centrifugal_spin_loosening_and_critical_separation_rpm() -> None:
    static_res = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=60.0 * mm,
        hub_outer_diameter=140.0 * mm,
        hub_length=40.0 * mm,
        diametral_interference=0.04 * mm,
        shaft_material='steel_4140',
        hub_material='steel_4140',
        operating_rpm=0.0,
    ))
    spin_res = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=60.0 * mm,
        hub_outer_diameter=140.0 * mm,
        hub_length=40.0 * mm,
        diametral_interference=0.04 * mm,
        shaft_material='steel_4140',
        hub_material='steel_4140',
        operating_rpm=15_000.0,
    ))
    assert spin_res.spin_radial_loss_mm > 0.0
    assert spin_res.operating_interface_pressure_mpa < static_res.static_interface_pressure_mpa
    assert spin_res.slip_torque_capacity_nm < static_res.slip_torque_capacity_nm

    overspeed = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=60.0 * mm,
        hub_outer_diameter=140.0 * mm,
        hub_length=40.0 * mm,
        diametral_interference=0.04 * mm,
        shaft_material='steel_4140',
        hub_material='steel_4140',
        operating_rpm=spin_res.critical_separation_rpm * 1.05,
    ))
    assert overspeed.operating_interface_pressure_mpa == pytest.approx(0.0, abs=1e-9)
    assert overspeed.passes_design is False


def test_multi_material_hollow_shaft_compliance() -> None:
    solid = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=50.0 * mm, hub_outer_diameter=85.0 * mm,
        hub_length=45.0 * mm, diametral_interference=0.05 * mm,
        shaft_material='steel_4140', hub_material='al_6061_t6',
    ))
    hollow = analyze_shrink_fit_assembly(ShrinkFitSpec(
        interface_diameter=50.0 * mm, hub_outer_diameter=85.0 * mm,
        hub_length=45.0 * mm, diametral_interference=0.05 * mm,
        shaft_bore_diameter=25.0 * mm,
        shaft_material='steel_4140', hub_material='al_6061_t6',
    ))
    assert hollow.static_interface_pressure_mpa < solid.static_interface_pressure_mpa
    assert solid.required_hub_heating_dt_c < solid.required_shaft_cryo_dt_c
    assert 'ti_6al_4v' in SHRINK_FIT_MATERIALS


def test_validation_refuses_bare_numbers_and_bad_geometry() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_shrink_fit_assembly(ShrinkFitSpec(50.0, 90.0 * mm, 60.0 * mm, 0.05 * mm))
    with pytest.raises(ValueError, match='hub_outer_diameter'):
        analyze_shrink_fit_assembly(ShrinkFitSpec(50.0 * mm, 45.0 * mm, 60.0 * mm, 0.05 * mm))
    with pytest.raises(ValueError, match='shaft_material'):
        analyze_shrink_fit_assembly(ShrinkFitSpec(50.0 * mm, 90.0 * mm, 60.0 * mm, 0.05 * mm, shaft_material='wood'))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.shrink_fit_assembly as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_shrink_fit_assembly")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
