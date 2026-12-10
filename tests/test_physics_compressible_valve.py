"""Tests for kenforma.physics.compressible_valve (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.compressible_valve import (
    analyze_fanno_flow,
    analyze_isentropic_nozzle,
    analyze_normal_shock,
    area_mach_ratio,
    size_gas_control_valve,
    size_liquid_control_valve,
    solve_mach_from_area_ratio,
)
from kenforma.units import inch, mm


def test_isentropic_area_mach_and_nozzle_choking() -> None:
    assert area_mach_ratio(1.0, 1.4) == pytest.approx(1.0, abs=1e-12)
    assert area_mach_ratio(2.0, 1.4) == pytest.approx(1.6875, rel=1e-6)
    assert solve_mach_from_area_ratio(1.6875, 1.4, supersonic=True) == pytest.approx(2.0, rel=1e-6)
    m_sub = solve_mach_from_area_ratio(1.6875, 1.4, supersonic=False)
    assert 0.0 < m_sub < 1.0
    assert area_mach_ratio(m_sub, 1.4) == pytest.approx(1.6875, rel=1e-6)

    # Choked converging-diverging nozzle (p_back/p0 = 0.2 < 0.52828)
    choked_1 = analyze_isentropic_nozzle(20.0 * mm, 500.0, 300.0, 100.0, exit_diameter=30.0 * mm)
    choked_2 = analyze_isentropic_nozzle(20.0 * mm, 500.0, 300.0, 50.0, exit_diameter=30.0 * mm)
    unchoked = analyze_isentropic_nozzle(20.0 * mm, 500.0, 300.0, 400.0)

    assert choked_1.critical_pressure_ratio == pytest.approx(0.5282817877, rel=1e-6)
    assert choked_1.is_choked is True
    assert choked_1.throat_mach == pytest.approx(1.0, abs=1e-12)
    assert choked_1.mass_flow_kg_s == pytest.approx(choked_2.mass_flow_kg_s, rel=1e-12)
    assert unchoked.is_choked is False
    assert 0.0 < unchoked.mass_flow_kg_s < choked_1.mass_flow_kg_s
    assert choked_1.design_supersonic_exit_mach is not None
    assert choked_1.design_supersonic_exit_mach > 2.0
    assert choked_1.design_supersonic_exit_pressure_kpa is not None
    assert choked_1.design_supersonic_exit_pressure_kpa < 500.0


def test_normal_shock_textbook_relations() -> None:
    s1 = analyze_normal_shock(1.0, 1.4)
    assert s1.m2 == pytest.approx(1.0, abs=1e-12)
    assert s1.p2_over_p1 == pytest.approx(1.0, abs=1e-12)
    assert s1.p02_over_p01 == pytest.approx(1.0, abs=1e-12)
    assert s1.entropy_rise_over_r == pytest.approx(0.0, abs=1e-12)

    s2 = analyze_normal_shock(2.0, 1.4)
    assert s2.m2 == pytest.approx(0.577350269, rel=1e-6)
    assert s2.p2_over_p1 == pytest.approx(4.5, rel=1e-6)
    assert s2.t2_over_t1 == pytest.approx(1.6875, rel=1e-6)
    assert s2.p02_over_p01 == pytest.approx(0.72087386, rel=1e-5)
    assert s2.entropy_rise_over_r > 0.0


def test_fanno_adiabatic_frictional_duct_flow() -> None:
    f_sonic = analyze_fanno_flow(1.0, 50.0 * mm, 0.02, 1.4)
    assert f_sonic.fanno_4fL_star_over_D == pytest.approx(0.0, abs=1e-12)
    assert f_sonic.choking_length_m == pytest.approx(0.0, abs=1e-12)

    f_half = analyze_fanno_flow(0.5, 50.0 * mm, 0.02, 1.4)
    assert f_half.fanno_4fL_star_over_D == pytest.approx(1.0690603, rel=1e-5)
    assert f_half.choking_length_m == pytest.approx(1.0690603 * 0.05 / (4.0 * 0.02), rel=1e-5)
    assert f_half.p_over_p_star > 1.0
    assert f_half.p0_over_p0_star > 1.0


def test_iec_60534_liquid_and_gas_control_valve_sizing() -> None:
    # Liquid: non-cavitating
    liq_ok = size_liquid_control_valve(20.0, p1_kpa=600.0, p2_kpa=400.0, pv_kpa=2.34, fl=0.85)
    assert liq_ok.regime == 'non_cavitating'
    assert liq_ok.is_choked is False
    assert liq_ok.kv_m3_hr == pytest.approx(20.0 / (2.0 ** 0.5), rel=1e-6)
    assert liq_ok.cv_gpm == pytest.approx(liq_ok.kv_m3_hr * 1.156099, rel=1e-6)

    # Liquid: choked cavitation (p2 > pv but dp > dp_choked)
    liq_cav = size_liquid_control_valve(20.0, p1_kpa=600.0, p2_kpa=50.0, pv_kpa=2.34, fl=0.70)
    assert liq_cav.is_choked is True
    assert liq_cav.is_flashing is False
    assert liq_cav.regime == 'cavitating_choked'
    assert liq_cav.dp_effective_kpa == pytest.approx(liq_cav.dp_choked_kpa, rel=1e-12)

    # Liquid: flashing (p2 <= pv)
    liq_flash = size_liquid_control_valve(20.0, p1_kpa=600.0, p2_kpa=2.0, pv_kpa=2.34, fl=0.85)
    assert liq_flash.is_flashing is True
    assert liq_flash.regime == 'flashing'

    # Gas: unchoked vs choked (Y = 2/3 at choking)
    gas_sub = size_gas_control_valve(500.0, p1_kpa=500.0, p2_kpa=400.0, t1_k=300.0, gas='air', xt=0.72)
    assert gas_sub.is_choked is False
    assert (2.0 / 3.0) < gas_sub.expansion_factor_y < 1.0

    gas_chk = size_gas_control_valve(500.0, p1_kpa=500.0, p2_kpa=100.0, t1_k=300.0, gas='air', xt=0.72)
    assert gas_chk.is_choked is True
    assert gas_chk.expansion_factor_y == pytest.approx(2.0 / 3.0, rel=1e-12)
    assert gas_chk.cv_gpm > 0.0 and gas_chk.kv_m3_hr > 0.0


def test_inch_mm_parity_json_roundtrip_and_refusals() -> None:
    n_mm = analyze_isentropic_nozzle(25.4 * mm, 500.0, 300.0, 100.0)
    n_in = analyze_isentropic_nozzle(1.0 * inch, 500.0, 300.0, 100.0)
    assert n_in.mass_flow_kg_s == pytest.approx(n_mm.mass_flow_kg_s, rel=1e-12)

    f_mm = analyze_fanno_flow(0.4, 50.8 * mm, 0.015)
    f_in = analyze_fanno_flow(0.4, 2.0 * inch, 0.015)
    assert f_in.choking_length_m == pytest.approx(f_mm.choking_length_m, rel=1e-12)

    for obj in (
        n_mm,
        analyze_normal_shock(1.8),
        f_mm,
        size_liquid_control_valve(10.0, 400.0, 300.0, 2.34),
        size_gas_control_valve(200.0, 400.0, 300.0, 300.0),
    ):
        assert json.loads(json.dumps(obj.to_dict())) is not None

    with pytest.raises(TypeError):
        analyze_isentropic_nozzle(20.0, 500.0, 300.0, 100.0)
    with pytest.raises(TypeError):
        analyze_fanno_flow(0.5, 50.0, 0.02)
    with pytest.raises(ValueError, match='>= 1.0'):
        analyze_normal_shock(0.8)
    with pytest.raises(ValueError, match='strictly less'):
        size_liquid_control_valve(10.0, 300.0, 350.0, 2.34)
    with pytest.raises(ValueError, match='strictly less'):
        size_gas_control_valve(100.0, 300.0, 300.0, 300.0)


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.compressible_valve as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "size_gas_control_valve")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
