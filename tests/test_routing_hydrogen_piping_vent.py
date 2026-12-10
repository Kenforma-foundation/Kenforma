"""Tests for Routing v10 ASME B31.12 high-pressure hydrogen piping & relief vent."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.hydrogen_piping_vent import (
    B3112_MATERIALS,
    POLYMER_LINERS,
    abel_noble_h2_state,
    analyze_hydrogen_piping,
    size_hydrogen_relief_vent,
)
from kenforma.units import inch, meter, mm


def test_abel_noble_real_gas_h2_eos_up_to_70mpa() -> None:
    st_low = abel_noble_h2_state(0.1, temperature_c=20.0)
    st_70 = abel_noble_h2_state(70.0, temperature_c=20.0)

    assert st_low.compressibility_z == pytest.approx(1.0, abs=1e-3)
    # At 70 MPa, 20 C: Z ~ 1.445 and real density ~ 40 kg/m^3 (well below ideal ~ 58 kg/m^3)
    assert 1.40 < st_70.compressibility_z < 1.49
    assert 38.0 < st_70.density_kg_m3 < 42.0
    assert st_70.density_kg_m3 < st_70.ideal_density_kg_m3
    assert st_70.speed_of_sound_m_s > st_low.speed_of_sound_m_s


def test_b3112_wall_thickness_hf_knockdown_and_permeation() -> None:
    ss = analyze_hydrogen_piping(
        25.4 * mm, 35.0, material='ss_316l', liner_material='hdpe', liner_thickness=3.0 * mm
    )
    cs = analyze_hydrogen_piping(
        25.4 * mm, 35.0, material='a106_b', liner_material='pa6_nylon', liner_thickness=3.0 * mm
    )
    evoh = analyze_hydrogen_piping(
        25.4 * mm, 35.0, material='ss_316l', liner_material='evoh_barrier', liner_thickness=3.0 * mm
    )
    # Carbon steel A106B has H_f=0.72 knockdown above 13.8 MPa -> thicker min wall than 316L
    assert ss.material_performance_hf == pytest.approx(1.0)
    assert cs.material_performance_hf == pytest.approx(0.72)
    assert cs.min_required_wall_mm > ss.min_required_wall_mm
    assert any('embrittlement' in w for w in cs.warnings)

    # Barrier permeation ordering: HDPE > PA6 > EVOH
    assert ss.permeation_rate_ncc_hr is not None
    assert cs.permeation_rate_ncc_hr is not None
    assert evoh.permeation_rate_ncc_hr is not None
    assert ss.permeation_rate_ncc_hr > cs.permeation_rate_ncc_hr > evoh.permeation_rate_ncc_hr

    # Higher temperature increases Arrhenius permeation rate
    ss_hot = analyze_hydrogen_piping(
        25.4 * mm, 35.0, temperature_c=60.0, material='ss_316l', liner_material='hdpe', liner_thickness=3.0 * mm
    )
    assert ss_hot.permeation_rate_ncc_hr is not None
    assert ss_hot.permeation_rate_ncc_hr > ss.permeation_rate_ncc_hr


def test_choked_relief_vent_and_flame_clearance() -> None:
    vent_2mm = size_hydrogen_relief_vent(70.0, 2.0 * mm, temperature_c=20.0)
    vent_4mm = size_hydrogen_relief_vent(70.0, 4.0 * mm, temperature_c=20.0)
    assert vent_2mm.is_choked
    # Mass flow scales exactly with orifice area (d^2 -> 4x)
    assert vent_4mm.mass_flow_rate_kg_s == pytest.approx(4.0 * vent_2mm.mass_flow_rate_kg_s, rel=1e-9)
    assert vent_4mm.recommended_safety_clearance_m >= 1.5 * vent_4mm.estimated_flame_length_m

    subsonic = size_hydrogen_relief_vent(0.12, 5.0 * mm, back_pressure_mpa=0.101325)
    assert not subsonic.is_choked
    assert any('subsonic' in w for w in subsonic.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    p_mm = analyze_hydrogen_piping(25.4 * mm, 35.0, wall_thickness=5.08 * mm, pipe_length=2.54 * meter)
    p_in = analyze_hydrogen_piping(1.0 * inch, 35.0, wall_thickness=0.2 * inch, pipe_length=100.0 * inch)
    assert p_mm.min_required_wall_mm == pytest.approx(p_in.min_required_wall_mm, rel=1e-9)

    v_mm = size_hydrogen_relief_vent(35.0, 6.35 * mm)
    v_in = size_hydrogen_relief_vent(35.0, 0.25 * inch)
    assert v_mm.mass_flow_rate_kg_s == pytest.approx(v_in.mass_flow_rate_kg_s, rel=1e-9)

    for obj in (p_mm, v_mm):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['warnings'], list)
    assert len(B3112_MATERIALS) >= 5 and len(POLYMER_LINERS) >= 4

    with pytest.raises(TypeError):
        analyze_hydrogen_piping(25.4, 35.0)
    with pytest.raises(ValueError):
        analyze_hydrogen_piping(25.4 * mm, 35.0, liner_material='hdpe', liner_thickness=None)
    with pytest.raises(ValueError):
        size_hydrogen_relief_vent(0.05, 3.0 * mm, back_pressure_mpa=0.101325)


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.routing.hydrogen_piping_vent\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
