"""Tests for Tolerance v7: Differential Thermal-Expansion Stack-Up & Clearance."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.tolerance.thermal_stackup import (
    MATERIAL_CTE_PRESETS,
    ThermalContributor,
    analyze_cylindrical_thermal_fit,
    analyze_thermal_bolt_preload,
    analyze_thermal_stackup,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing thermal_stackup in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.tolerance.thermal_stackup\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_multi_material_thermal_stackup_cold_and_hot_corners() -> None:
    """Aluminum housing around steel shaft tightens at cold soak and opens at hot soak."""
    cte_al, _ = MATERIAL_CTE_PRESETS['aluminum_6061']
    cte_st, _ = MATERIAL_CTE_PRESETS['steel_4140']
    chain = [
        ThermalContributor('al_housing', 100.0 * mm, 0.05 * mm, cte_al, sensitivity=1.0),
        ThermalContributor('steel_shaft', 99.8 * mm, 0.03 * mm, cte_st, sensitivity=-1.0),
    ]
    res = analyze_thermal_stackup(chain, t_min_c=-40.0, t_ref_c=20.0, t_max_c=120.0)

    assert res.reference.nominal_gap_mm == pytest.approx(0.20, rel=1e-9)
    assert res.thermal_drift_cold_mm < 0.0
    assert res.thermal_drift_hot_mm > 0.0
    assert res.min_clearance_corner == 'cold_soak'
    assert res.max_clearance_corner == 'hot_soak'
    assert res.overall_rss_min_gap_mm > res.overall_wc_min_gap_mm

    expected_hot = 100.0 * (1.0 + cte_al * 1e-6 * 100.0) - 99.8 * (1.0 + cte_st * 1e-6 * 100.0)
    assert res.hot_soak.nominal_gap_mm == pytest.approx(expected_hot, rel=1e-9)

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['min_clearance_corner'] == 'cold_soak'
    assert payload['max_clearance_corner'] == 'hot_soak'


def test_cylindrical_thermal_fit_interference_and_inch_parity() -> None:
    """Steel shaft in Al bore tightens into interference at -40 C; inch/mm parity holds."""
    cte_al, _ = MATERIAL_CTE_PRESETS['aluminum_6061']
    cte_st, _ = MATERIAL_CTE_PRESETS['steel_4140']
    fit_mm = analyze_cylindrical_thermal_fit(
        housing_bore_nom=50.8 * mm, housing_bore_tol=0.0254 * mm, housing_cte_ppm_per_k=cte_al,
        shaft_od_nom=50.7492 * mm, shaft_od_tol=0.0127 * mm, shaft_cte_ppm_per_k=cte_st,
        t_min_c=-40.0, t_ref_c=20.0, t_max_c=120.0,
    )
    fit_in = analyze_cylindrical_thermal_fit(
        housing_bore_nom=2.0 * inch, housing_bore_tol=0.001 * inch, housing_cte_ppm_per_k=cte_al,
        shaft_od_nom=1.998 * inch, shaft_od_tol=0.0005 * inch, shaft_cte_ppm_per_k=cte_st,
        t_min_c=-40.0, t_ref_c=20.0, t_max_c=120.0,
    )
    assert fit_in.nominal_clearance_cold_mm == pytest.approx(fit_mm.nominal_clearance_cold_mm, rel=1e-9)
    assert fit_in.diametral_shift_hot_mm == pytest.approx(fit_mm.diametral_shift_hot_mm, rel=1e-9)
    assert fit_mm.diametral_shift_cold_mm < 0.0
    assert fit_mm.interference_at_cold is True
    assert fit_mm.interference_at_hot is False


def test_thermal_bolt_preload_steel_in_aluminum_flange() -> None:
    """Steel bolt in Al flange gains preload at hot soak and loses preload at cold soak."""
    res = analyze_thermal_bolt_preload(
        grip_length=40.0 * mm,
        bolt_diameter=10.0 * mm,
        flange_effective_area_mm2=250.0,
        initial_preload_n=18000.0,
        t_min_c=-40.0,
        t_ref_c=20.0,
        t_max_c=120.0,
    )
    assert res.delta_preload_hot_n > 0.0
    assert res.delta_preload_cold_n < 0.0
    assert res.preload_hot_n > res.initial_preload_n > res.preload_cold_n > 0.0
    assert res.separation_risk is False
    assert res.proof_exceeded is False

    # Verify exact series stiffness k_eff = k_b * k_m / (k_b + k_m)
    a_b = 0.25 * math.pi * 100.0
    expected_kb = (205000.0 * a_b) / 40.0
    expected_km = (68900.0 * 250.0) / 40.0
    assert res.effective_stiffness_n_per_mm == pytest.approx(
        (expected_kb * expected_km) / (expected_kb + expected_km), rel=1e-9
    )

    # Low initial preload triggers cold separation risk
    low_pre = analyze_thermal_bolt_preload(
        grip_length=40.0 * mm, bolt_diameter=10.0 * mm, flange_effective_area_mm2=250.0,
        initial_preload_n=1000.0, t_min_c=-60.0, t_ref_c=20.0, t_max_c=120.0,
    )
    assert low_pre.separation_risk is True

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['separation_risk'] is False


def test_refusals_pint_types_and_invalid_envelope() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        ThermalContributor('a', 100.0, 0.05 * mm, 12.0)
    with pytest.raises(TypeError):
        ThermalContributor('a', 100.0 * degree, 0.05 * mm, 12.0)
    with pytest.raises(ValueError, match='sensitivity'):
        ThermalContributor('a', 100.0 * mm, 0.05 * mm, 12.0, sensitivity=0.0)

    c = [ThermalContributor('a', 100.0 * mm, 0.05 * mm, 12.0)]
    with pytest.raises(ValueError, match='Temperature envelope'):
        analyze_thermal_stackup(c, t_min_c=30.0, t_ref_c=20.0, t_max_c=100.0)
    with pytest.raises(TypeError):
        analyze_thermal_bolt_preload(40.0, 10.0 * mm, 250.0, 15000.0)
