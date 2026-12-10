"""Tests for kenforma.physics.battery_pack_sizing (NsNp Li-ion pack & cycle life)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.battery_pack_sizing import (
    BATTERY_CELL_PRESETS,
    BatteryPackSpec,
    analyze_battery_pack,
)


def test_ev_pack_21700_electrical_thermal_and_density() -> None:
    res = analyze_battery_pack(BatteryPackSpec(
        cell_preset='cell_21700_nmc',
        n_series=96,
        n_parallel=40,
        peak_discharge_c=2.5,
        fast_charge_c=1.5,
        ambient_temp_c=25.0,
        cooling_conductance_w_per_k=250.0,
    ))
    assert res.configuration == '96S40P'
    assert res.total_cells == 3840
    assert res.nominal_voltage_v == pytest.approx(96 * 3.63, rel=1e-9)
    assert res.pack_capacity_ah == pytest.approx(200.0, rel=1e-9)
    assert res.pack_energy_kwh == pytest.approx(69.696, rel=1e-4)
    assert res.peak_voltage_sag_v > 0.0
    assert res.peak_loaded_voltage_v < res.nominal_voltage_v
    assert 150.0 < res.gravimetric_wh_per_kg < 250.0
    assert res.volumetric_wh_per_l > 300.0
    assert res.passes_design is True
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['configuration'] == '96S40P'


def test_fast_charge_thermal_limit_and_arrhenius_fade() -> None:
    well_cooled = analyze_battery_pack(BatteryPackSpec(
        cell_preset='cell_4680_high_energy', n_series=108, n_parallel=6,
        fast_charge_c=2.0, cooling_conductance_w_per_k=400.0,
    ))
    poorly_cooled = analyze_battery_pack(BatteryPackSpec(
        cell_preset='cell_4680_high_energy', n_series=108, n_parallel=6,
        fast_charge_c=2.0, cooling_conductance_w_per_k=30.0,
    ))
    assert well_cooled.thermal_ok is True
    assert poorly_cooled.thermal_ok is False
    assert poorly_cooled.fast_charge_cell_temp_c > well_cooled.fast_charge_cell_temp_c
    assert poorly_cooled.arrhenius_accel_factor > well_cooled.arrhenius_accel_factor
    assert poorly_cooled.cycles_to_80_soh < well_cooled.cycles_to_80_soh


def test_lfp_has_higher_cycle_life_and_lower_gravimetric_density_than_nmc() -> None:
    nmc = analyze_battery_pack(BatteryPackSpec('cell_21700_nmc', 96, 20, fast_charge_c=1.0, cooling_conductance_w_per_k=200.0))
    lfp = analyze_battery_pack(BatteryPackSpec('cell_lfp_prismatic', 108, 1, fast_charge_c=1.0, cooling_conductance_w_per_k=200.0))
    assert lfp.cycles_to_80_soh > nmc.cycles_to_80_soh
    assert lfp.gravimetric_wh_per_kg < nmc.gravimetric_wh_per_kg
    assert set(BATTERY_CELL_PRESETS) == {'cell_21700_nmc', 'cell_lfp_prismatic', 'cell_4680_high_energy'}


def test_validation_refuses_bad_presets_and_counts() -> None:
    with pytest.raises(ValueError, match='cell_preset'):
        analyze_battery_pack(BatteryPackSpec('lead_acid', 12, 1))
    with pytest.raises(ValueError, match='>= 1'):
        analyze_battery_pack(BatteryPackSpec('cell_21700_nmc', 0, 10))
    with pytest.raises(ValueError, match='dod_fraction'):
        analyze_battery_pack(BatteryPackSpec('cell_21700_nmc', 12, 4, dod_fraction=1.2))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.battery_pack_sizing as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_battery_pack")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
