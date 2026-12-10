"""Tests for Additive v12: Direct Energy Deposition (WAAM/DED) Bead, t_8/5 & Cost."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.waam_ded_process import (
    WAAM_ALLOYS,
    WAAMProcessSpec,
    analyze_waam_ded_process,
    get_waam_alloy,
)


def test_parabolic_bead_conservation_and_rosenthal_2d_vs_3d():
    assert set(WAAM_ALLOYS) == {'er70s6_steel', 'ti_6al_4v', 'al_4043', 'in625'}
    thin = analyze_waam_ded_process(
        WAAMProcessSpec(
            alloy='er70s6_steel', arc_voltage_v=22.0, arc_current_a=200.0,
            travel_speed_mm_s=6.0, wire_diameter_mm=1.2, wire_feed_speed_m_min=7.0,
            preheat_interpass_temp_c=100.0, wall_thickness_mm=6.0,
        )
    )
    assert thin.linear_heat_input_j_mm == pytest.approx(0.80 * 22.0 * 200.0 / 6.0, rel=1e-9)
    assert (2.0 / 3.0) * thin.bead_width_mm * thin.bead_height_mm == pytest.approx(thin.bead_area_mm2, rel=1e-9)
    assert thin.optimal_stepover_mm == pytest.approx((2.0 / 3.0) * thin.bead_width_mm, rel=1e-9)
    assert thin.rosenthal_regime == 'thin_wall_2d'
    assert thin.governing_t85_s == pytest.approx(thin.t85_2d_s, rel=1e-9)
    assert thin.deposition_rate_kg_hr > 2.0

    thick = analyze_waam_ded_process(
        WAAMProcessSpec(
            alloy='er70s6_steel', arc_voltage_v=22.0, arc_current_a=200.0,
            travel_speed_mm_s=6.0, wire_diameter_mm=1.2, wire_feed_speed_m_min=7.0,
            preheat_interpass_temp_c=100.0, wall_thickness_mm=40.0,
        )
    )
    assert thick.rosenthal_regime == 'thick_plate_3d'
    assert thick.governing_t85_s == pytest.approx(thick.t85_3d_s, rel=1e-9)
    assert thick.governing_t85_s < thin.governing_t85_s

    blob = json.dumps(thin.to_dict())
    assert '"rosenthal_regime": "thin_wall_2d"' in blob


def test_ti64_high_buy_to_fly_cost_savings_vs_billet_cnc():
    res = analyze_waam_ded_process(
        WAAMProcessSpec(
            alloy='ti_6al_4v', arc_voltage_v=20.0, arc_current_a=160.0,
            travel_speed_mm_s=7.0, wire_diameter_mm=1.2, wire_feed_speed_m_min=5.5,
            final_part_mass_kg=10.0, cnc_billet_mass_kg=100.0, waam_machining_allowance_frac=0.25,
        )
    )
    assert res.cnc_buy_to_fly == pytest.approx(10.0, rel=1e-9)
    assert res.waam_buy_to_fly == pytest.approx(1.25, rel=1e-9)
    assert res.material_savings_kg == pytest.approx(87.5, rel=1e-9)
    assert res.waam_cheaper_than_cnc is True
    assert res.cost_savings_usd > 0.0


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown alloy'):
        get_waam_alloy('adamantium')
    with pytest.raises(ValueError, match='preheat_interpass_temp_c'):
        analyze_waam_ded_process(WAAMProcessSpec('er70s6_steel', preheat_interpass_temp_c=500.0))
    with pytest.raises(ValueError, match='cnc_billet_mass_kg'):
        analyze_waam_ded_process(WAAMProcessSpec('er70s6_steel', final_part_mass_kg=20.0, cnc_billet_mass_kg=10.0))
    with pytest.raises(ValueError, match='duty_cycle_fraction'):
        analyze_waam_ded_process(WAAMProcessSpec('er70s6_steel', duty_cycle_fraction=1.2))


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.additive.waam_ded_process; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
