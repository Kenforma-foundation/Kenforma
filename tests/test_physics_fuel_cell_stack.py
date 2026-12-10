"""Tests for kenforma.physics.fuel_cell_stack (PEMFC polarization, BoP & heat)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.fuel_cell_stack import (
    PEMFuelCellSpec,
    analyze_pem_fuel_cell_stack,
    generate_polarization_curve,
)


def test_pem_fuel_cell_stack_voltage_power_bop_and_heat() -> None:
    spec = PEMFuelCellSpec(
        n_cells=200,
        active_area_cm2=300.0,
        current_density_a_cm2=0.80,
        operating_temp_c=80.0,
        p_h2_bar=2.5,
        p_air_bar=2.5,
    )
    res = analyze_pem_fuel_cell_stack(spec)
    assert 1.15 < res.nernst_ocv_v < 1.25
    assert 0.55 < res.cell_voltage_v < 0.85
    assert res.stack_voltage_v == pytest.approx(200.0 * res.cell_voltage_v, rel=1e-9)
    assert res.gross_power_kw > res.net_power_kw > 20.0
    assert 0.40 < res.efficiency_lhv < 0.70
    assert res.efficiency_hhv < res.efficiency_lhv
    assert res.h2_supplied_g_s == pytest.approx(res.h2_consumed_g_s * 1.20, rel=1e-9)
    assert res.air_supplied_g_s > res.water_produced_g_s > res.h2_consumed_g_s > 0.0
    assert res.waste_heat_lhv_kw > 15.0
    assert res.coolant_flow_lpm > 20.0
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['n_cells'] == 200


def test_polarization_curve_monotone_voltage_and_pressure_boost() -> None:
    low_p = PEMFuelCellSpec(100, 250.0, 0.70, p_h2_bar=1.0, p_air_bar=1.0)
    high_p = PEMFuelCellSpec(100, 250.0, 0.70, p_h2_bar=3.0, p_air_bar=3.0)
    r_low = analyze_pem_fuel_cell_stack(low_p)
    r_high = analyze_pem_fuel_cell_stack(high_p)
    assert r_high.nernst_ocv_v > r_low.nernst_ocv_v
    assert r_high.net_power_kw > r_low.net_power_kw

    curve = generate_polarization_curve(low_p, n_points=20)
    assert len(curve) == 20
    assert all(curve[i].cell_voltage_v >= curve[i + 1].cell_voltage_v for i in range(len(curve) - 1))


def test_validation_refuses_exceeding_limiting_current_and_bad_stoich() -> None:
    with pytest.raises(ValueError, match='limiting_current'):
        analyze_pem_fuel_cell_stack(PEMFuelCellSpec(100, 200.0, current_density_a_cm2=2.0, limiting_current_jl_a_cm2=1.8))
    with pytest.raises(ValueError, match='h2_stoich'):
        analyze_pem_fuel_cell_stack(PEMFuelCellSpec(100, 200.0, h2_stoich=0.8))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.fuel_cell_stack as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_pem_fuel_cell_stack")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
