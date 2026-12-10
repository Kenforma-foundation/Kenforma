"""Tests for Electrical v5: EV Battery-Pack Busbar Ampacity, I^2t & Runaway Spacing."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.battery_busbar_thermal import (
    BusbarSpec,
    ThermalBarrierSpec,
    analyze_busbar_short_circuit,
    analyze_busbar_steady_state,
    analyze_thermal_runaway_barrier,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing battery_busbar_thermal in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.routing.battery_busbar_thermal\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_busbar_steady_state_cu_vs_al_and_ac_skin_effect() -> None:
    """Copper outperforms aluminum in ampacity; high-frequency AC increases resistance."""
    cu_dc = BusbarSpec('copper_c110', 30.0 * mm, 3.0 * mm, 250.0 * mm, ambient_temp_c=40.0, max_temp_c=105.0)
    al_dc = BusbarSpec('aluminum_6101', 30.0 * mm, 3.0 * mm, 250.0 * mm, ambient_temp_c=40.0, max_temp_c=105.0)
    cu_ac = BusbarSpec('copper_c110', 30.0 * mm, 3.0 * mm, 250.0 * mm, frequency_hz=5000.0)

    r_cu = analyze_busbar_steady_state(cu_dc, current_a=250.0)
    r_al = analyze_busbar_steady_state(al_dc, current_a=250.0)
    r_ac = analyze_busbar_steady_state(cu_ac, current_a=250.0)

    assert r_cu.rated_ampacity_a > r_al.rated_ampacity_a > 0.0
    assert r_cu.temp_rise_c < r_al.temp_rise_c
    assert r_cu.skin_depth_mm is None
    assert r_ac.skin_depth_mm is not None and r_ac.skin_depth_mm < 1.5
    assert r_ac.ac_resistance_mohm > r_ac.dc_resistance_mohm

    # Evaluating right at rated ampacity hits max_temp_c
    at_limit = analyze_busbar_steady_state(cu_dc, current_a=r_cu.rated_ampacity_a)
    assert at_limit.steady_state_temp_c == pytest.approx(105.0, abs=1e-2)

    payload = json.loads(json.dumps(r_cu.to_dict()))
    assert payload['material'] == 'copper_c110'


def test_busbar_short_circuit_i2t_fusing_and_lorentz_force() -> None:
    """Verify adiabatic I^2t fusing time and 1/spacing Lorentz force scaling."""
    spec = BusbarSpec('copper_c110', 25.0 * mm, 2.0 * mm, 300.0 * mm)
    sc1 = analyze_busbar_short_circuit(spec, fault_current_a=8000.0, fault_duration_s=0.05, busbar_center_spacing=20.0 * mm)
    sc2 = analyze_busbar_short_circuit(spec, fault_current_a=8000.0, fault_duration_s=0.05, busbar_center_spacing=40.0 * mm)

    assert sc1.survived_without_melting is True
    assert sc1.fusing_time_s > 0.05
    assert sc1.lorentz_force_n_per_m == pytest.approx(2.0 * sc2.lorentz_force_n_per_m, rel=1e-9)
    assert sc1.total_lorentz_force_n == pytest.approx(sc1.lorentz_force_n_per_m * 0.3, rel=1e-9)

    # Massive fault duration melts the busbar
    melt = analyze_busbar_short_circuit(spec, fault_current_a=15000.0, fault_duration_s=5.0, busbar_center_spacing=20.0 * mm)
    assert melt.survived_without_melting is False
    assert melt.final_temp_c == pytest.approx(1085.0, rel=1e-6)


def test_thermal_runaway_barrier_aerogel_vs_mica_and_min_thickness_roundtrip() -> None:
    """Aerogel delays runaway far longer than mica; min_barrier_thickness hits target delay."""
    aero = ThermalBarrierSpec('aerogel', 2.0 * mm, cell_contact_area_mm2=8000.0, adjacent_cell_mass_kg=0.9)
    mica = ThermalBarrierSpec('mica', 2.0 * mm, cell_contact_area_mm2=8000.0, adjacent_cell_mass_kg=0.9)

    r_aero = analyze_thermal_runaway_barrier(aero, target_delay_s=300.0)
    r_mica = analyze_thermal_runaway_barrier(mica, target_delay_s=300.0)
    assert r_aero.time_to_trigger_s > r_mica.time_to_trigger_s
    assert r_aero.min_barrier_thickness_mm < r_mica.min_barrier_thickness_mm

    # Feeding min_barrier_thickness_mm back yields time_to_trigger_s == target_delay_s
    exact_spec = ThermalBarrierSpec(
        'aerogel', r_aero.min_barrier_thickness_mm * mm,
        cell_contact_area_mm2=8000.0, adjacent_cell_mass_kg=0.9,
    )
    r_exact = analyze_thermal_runaway_barrier(exact_spec, target_delay_s=300.0)
    assert r_exact.time_to_trigger_s == pytest.approx(300.0, rel=1e-6)

    # Inch / mm Pint parity
    aero_in = ThermalBarrierSpec('aerogel', (2.0 / 25.4) * inch, cell_contact_area_mm2=8000.0, adjacent_cell_mass_kg=0.9)
    assert analyze_thermal_runaway_barrier(aero_in, target_delay_s=300.0).time_to_trigger_s == pytest.approx(
        r_aero.time_to_trigger_s, rel=1e-9
    )

    payload = json.loads(json.dumps(r_aero.to_dict()))
    assert payload['barrier_material'] == 'aerogel'


def test_refusals_pint_types_and_invalid_inputs() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        BusbarSpec('copper_c110', 30.0, 3.0 * mm, 250.0 * mm)
    with pytest.raises(TypeError):
        BusbarSpec('copper_c110', 30.0 * degree, 3.0 * mm, 250.0 * mm)
    with pytest.raises(ValueError, match='Unknown material'):
        BusbarSpec('gold', 30.0 * mm, 3.0 * mm, 250.0 * mm)
    with pytest.raises(ValueError, match='max_temp_c'):
        BusbarSpec('copper_c110', 30.0 * mm, 3.0 * mm, 250.0 * mm, ambient_temp_c=80.0, max_temp_c=60.0)

    with pytest.raises(TypeError):
        ThermalBarrierSpec('aerogel', 2.0, 8000.0, 0.9)
    with pytest.raises(ValueError, match='Unknown barrier_material'):
        ThermalBarrierSpec('cardboard', 2.0 * mm, 8000.0, 0.9)
    with pytest.raises(ValueError, match='Temperatures'):
        ThermalBarrierSpec('aerogel', 2.0 * mm, 8000.0, 0.9, initial_temp_c=150.0, trigger_temp_c=130.0)
