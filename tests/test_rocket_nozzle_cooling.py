"""Tests for De Laval rocket nozzle & Bartz regenerative cooling (Sprint 86 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.physics.rocket_nozzle_cooling import (
    RocketNozzleCoolingSpec,
    analyze_rocket_nozzle_cooling,
    solve_isentropic_mach,
)
from kenforma.units import mm


def test_isentropic_mach_subsonic_and_supersonic() -> None:
    m_sub = solve_isentropic_mach(4.0, 1.4, supersonic=False)
    m_sup = solve_isentropic_mach(4.0, 1.4, supersonic=True)
    assert 0.14 < m_sub < 0.16
    assert 2.90 < m_sup < 2.98
    assert solve_isentropic_mach(1.0, 1.4) == pytest.approx(1.0)


def test_rocket_nozzle_cooling_physics() -> None:
    spec = RocketNozzleCoolingSpec(
        throat_radius=30.0 * mm,
        chamber_radius=55.0 * mm,
        exit_radius=95.0 * mm,
        chamber_pressure_mpa=6.5,
        chamber_temp_k=3450.0,
        coolant_mass_flow_kg_s=3.5,
    )
    res = analyze_rocket_nozzle_cooling(spec)
    assert res.expansion_ratio == pytest.approx((95.0 / 30.0) ** 2, rel=1e-4)
    assert 1500.0 < res.c_star_m_s < 2000.0
    assert 2.8 < res.exit_mach < 3.6
    assert res.cf_vacuum > res.cf_sea_level > 1.3
    assert res.thrust_vac_kn > res.thrust_sl_kn > 20.0
    assert 280.0 < res.isp_vac_s < 370.0
    assert res.throat_h_gas_w_m2k > 5_000.0
    assert res.throat_heat_flux_mw_m2 > 5.0
    assert res.throat_t_wall_hot_k > res.throat_t_wall_cold_k > spec.coolant_inlet_temp_k
    assert res.coolant_reynolds > 10_000.0
    assert res.coolant_dp_mpa > 0.01
    assert res.coolant_temp_rise_k > 10.0
    assert len(res.stations) == 3
    # Throat heat flux exceeds chamber and exit heat fluxes
    assert res.stations[1].heat_flux_mw_m2 > res.stations[0].heat_flux_mw_m2
    assert res.stations[1].heat_flux_mw_m2 > res.stations[2].heat_flux_mw_m2


def test_rocket_nozzle_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_rocket_nozzle_cooling(RocketNozzleCoolingSpec(throat_radius=30.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='area_ratio'):
        solve_isentropic_mach(0.8, 1.4)


def test_rocket_nozzle_zero_occ_probe() -> None:
    code = (
        'import sys\n'
        'from kenforma.physics.rocket_nozzle_cooling import RocketNozzleCoolingSpec, analyze_rocket_nozzle_cooling\n'
        'r = analyze_rocket_nozzle_cooling(RocketNozzleCoolingSpec())\n'
        'assert r.isp_vac_s > 250.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
