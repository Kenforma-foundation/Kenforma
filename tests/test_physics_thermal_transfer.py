"""Tests for pure-Python + NumPy 1D thermal heat-transfer engine."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.physics.thermal_transfer import (
    STEFAN_BOLTZMANN,
    CompositeWallResult,
    FinAnalysisResult,
    RadiationResult,
    ThermalLayer,
    analyze_composite_wall,
    analyze_cooling_fin,
    compute_radiation_heat_transfer,
)
from kenforma.units import degree, inch, mm


def test_composite_wall_series_resistance_and_monotonic_temps():
    # 10 mm steel (k=50) + 25 mm insulation (k=0.05) + 5 mm aluminum (k=200)
    layers = [
        ThermalLayer('steel', 10.0 * mm, 50.0),
        ThermalLayer('insulation', 25.0 * mm, 0.05),
        ThermalLayer('aluminum', 5.0 * mm, 200.0),
    ]
    res = analyze_composite_wall(
        layers, area_mm2=1_000_000.0, t_hot_c=120.0, t_cold_c=20.0, h_hot_w_m2k=50.0, h_cold_w_m2k=10.0
    )
    assert isinstance(res, CompositeWallResult)
    # R_hot = 1/50 = 0.02, R_steel = 0.01/50 = 0.0002, R_ins = 0.025/0.05 = 0.50, R_al = 0.005/200 = 0.000025, R_cold = 0.10
    expected_rtot = 0.02 + 0.0002 + 0.50 + 0.000025 + 0.10
    assert res.total_resistance_k_w == pytest.approx(expected_rtot, rel=1e-9)
    assert res.heat_transfer_w == pytest.approx(100.0 / expected_rtot, rel=1e-9)
    assert res.heat_flux_w_m2 == pytest.approx(res.heat_transfer_w, rel=1e-9)

    # Interface temperatures strictly decrease from hot face to cold face
    assert len(res.interface_temps_c) == 4
    assert all(res.interface_temps_c[i] > res.interface_temps_c[i + 1] for i in range(3))
    assert res.interface_temps_c[0] < 120.0 and res.interface_temps_c[-1] > 20.0
    assert res.to_dict()['total_resistance_k_w'] == pytest.approx(expected_rtot, abs=1e-5)


def test_cooling_fin_insulated_vs_convective_and_inch_units():
    ins = analyze_cooling_fin(
        length=30.0 * mm,
        thickness=2.0 * mm,
        width=50.0 * mm,
        conductivity_w_mk=200.0,
        h_conv_w_m2k=25.0,
        t_base_c=85.0,
        t_ambient_c=25.0,
        tip_condition='insulated',
    )
    conv = analyze_cooling_fin(
        length=30.0 * mm,
        thickness=2.0 * mm,
        width=50.0 * mm,
        conductivity_w_mk=200.0,
        h_conv_w_m2k=25.0,
        t_base_c=85.0,
        t_ambient_c=25.0,
        tip_condition='convective',
    )
    assert isinstance(ins, FinAnalysisResult)
    assert 0.0 < ins.efficiency <= 1.0
    assert 0.0 < conv.efficiency <= 1.0
    # Convective tip dissipates slightly more heat than insulated tip
    assert conv.heat_dissipated_w > ins.heat_dissipated_w > 0.0
    assert ins.effectiveness > 1.0

    # Inch conversion matches mm exactly
    ins_in = analyze_cooling_fin(
        length=(30.0 / 25.4) * inch,
        thickness=(2.0 / 25.4) * inch,
        width=(50.0 / 25.4) * inch,
        conductivity_w_mk=200.0,
        h_conv_w_m2k=25.0,
        t_base_c=85.0,
        t_ambient_c=25.0,
        tip_condition='insulated',
    )
    assert ins_in.heat_dissipated_w == pytest.approx(ins.heat_dissipated_w, rel=1e-9)
    assert ins.to_dict()['tip_condition'] == 'insulated'


def test_stefan_boltzmann_radiation_exact():
    res = compute_radiation_heat_transfer(area_mm2=100_000.0, emissivity=0.85, t_surface_c=100.0, t_ambient_c=25.0)
    assert isinstance(res, RadiationResult)
    ts, ta = 373.15, 298.15
    expected_q = STEFAN_BOLTZMANN * 0.85 * 0.1 * (ts**4 - ta**4)
    assert res.heat_transfer_w == pytest.approx(expected_q, rel=1e-9)
    assert res.h_rad_w_m2k == pytest.approx(expected_q / (0.1 * (100.0 - 25.0)), rel=1e-9)
    assert res.to_dict()['emissivity'] == pytest.approx(0.85)


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        ThermalLayer('wall', 10.0, 50.0)
    with pytest.raises(TypeError, match='length Quantity'):
        ThermalLayer('wall', 10.0 * degree, 50.0)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_cooling_fin(30.0, 2.0 * mm, 50.0 * mm, 200.0, 25.0, 80.0, 25.0)
    with pytest.raises(ValueError, match='emissivity'):
        compute_radiation_heat_transfer(1000.0, 1.5, 100.0, 25.0)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.physics.thermal_transfer import ThermalLayer, analyze_composite_wall, analyze_cooling_fin, compute_radiation_heat_transfer\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
