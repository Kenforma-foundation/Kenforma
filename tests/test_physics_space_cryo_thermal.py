"""Tests for kenforma.physics.space_cryo_thermal (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.space_cryo_thermal import (
    CryoTankSpec,
    SpacecraftThermalSpec,
    analyze_cryo_tank_boiloff,
    analyze_orbital_thermal_balance,
    size_spacecraft_radiator_area,
)
from kenforma.units import inch, mm


def test_orbital_thermal_balance_coatings_and_radiator_sizing() -> None:
    white = analyze_orbital_thermal_balance(
        SpacecraftThermalSpec(
            radiating_area_m2=6.0, solar_projected_area_m2=1.5, earth_projected_area_m2=1.5,
            coating='white_paint_z93', internal_power_hot_w=300.0, internal_power_cold_w=30.0,
        )
    )
    polished = analyze_orbital_thermal_balance(
        SpacecraftThermalSpec(
            radiating_area_m2=6.0, solar_projected_area_m2=1.5, earth_projected_area_m2=1.5,
            coating='polished_aluminum', internal_power_hot_w=300.0, internal_power_cold_w=30.0,
        )
    )
    assert white.hot_case_temp_k > white.cold_case_temp_k > 3.0
    assert white.hot_case_temp_c < polished.hot_case_temp_c
    assert white.survival_heater_power_w > 0.0

    # Radiator sizing roundtrip at 40 C rejecting 500 W with white paint
    area = size_spacecraft_radiator_area(500.0, max_temp_c=40.0, coating='white_paint_z93')
    check = analyze_orbital_thermal_balance(
        SpacecraftThermalSpec(
            radiating_area_m2=area, solar_projected_area_m2=0.0, earth_projected_area_m2=0.0,
            coating='white_paint_z93', internal_power_hot_w=500.0, internal_power_cold_w=500.0,
        )
    )
    assert check.hot_case_temp_c == pytest.approx(40.0, abs=1e-6)


@pytest.mark.parametrize('cryo', ['lh2', 'lox', 'ln2', 'lhe'])
def test_cryo_tank_boiloff_presets_and_mli_scaling(cryo: str) -> None:
    res = analyze_cryo_tank_boiloff(
        CryoTankSpec(
            tank_diameter=2000.0 * mm,
            tank_cyl_length=1500.0 * mm,
            cryogen=cryo,
            hot_boundary_temp_k=250.0,
            mli_layers=40,
            n_struts=6,
            strut_diameter=20.0 * mm,
            strut_length=400.0 * mm,
        )
    )
    assert res.mli_heat_leak_w > 0.0 and res.strut_heat_leak_w > 0.0
    assert res.total_heat_leak_w == pytest.approx(res.mli_heat_leak_w + res.strut_heat_leak_w, rel=1e-12)
    assert res.daily_boiloff_pct > 0.0 and res.days_to_empty > 0.0
    assert json.loads(json.dumps(res.to_dict()))['cryogen_name'] == res.cryogen_name


def test_mli_layer_reduction_pint_parity_and_refusals() -> None:
    t20 = analyze_cryo_tank_boiloff(CryoTankSpec(1500.0 * mm, 0.0 * mm, 'lh2', mli_layers=20, n_struts=0))
    t60 = analyze_cryo_tank_boiloff(CryoTankSpec(1500.0 * mm, 0.0 * mm, 'lh2', mli_layers=60, n_struts=0))
    assert t60.mli_heat_leak_w < t20.mli_heat_leak_w
    assert t60.daily_boiloff_pct < t20.daily_boiloff_pct

    # Inch/mm Pint parity
    r_mm = analyze_cryo_tank_boiloff(
        CryoTankSpec(1016.0 * mm, 508.0 * mm, 'lox', strut_diameter=25.4 * mm, strut_length=254.0 * mm)
    )
    r_in = analyze_cryo_tank_boiloff(
        CryoTankSpec(40.0 * inch, 20.0 * inch, 'lox', strut_diameter=1.0 * inch, strut_length=10.0 * inch)
    )
    assert r_in.daily_boiloff_kg == pytest.approx(r_mm.daily_boiloff_kg, rel=1e-12)

    with pytest.raises(TypeError):
        analyze_cryo_tank_boiloff(CryoTankSpec(1500.0, 0.0 * mm, 'lh2'))
    with pytest.raises(ValueError, match='Unknown coating'):
        analyze_orbital_thermal_balance(SpacecraftThermalSpec(4.0, 1.0, 1.0, coating='vantablack_bad'))
    with pytest.raises(ValueError, match='Unknown cryogen'):
        analyze_cryo_tank_boiloff(CryoTankSpec(1000.0 * mm, 0.0 * mm, 'liquid_gold'))
    with pytest.raises(ValueError, match='absorbed environment flux'):
        size_spacecraft_radiator_area(100.0, max_temp_c=-200.0, absorbed_env_flux_w_m2=500.0)

    code = (
        'import sys; '
        'import kenforma.physics.space_cryo_thermal as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_cryo_tank_boiloff")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
