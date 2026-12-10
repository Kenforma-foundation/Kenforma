"""Tests for ASME B30 Wire-Rope Hoist, Sheave Fleet-Angle & Crane Drum Sizing."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.toolbox.wire_rope_hoist import (
    WIRE_ROPE_CONSTRUCTIONS,
    WireRopeHoistSpec,
    analyze_wire_rope_hoist,
    get_wire_rope_construction,
)


def test_asme_b30_hoist_closed_form_and_drum_capacity():
    assert set(WIRE_ROPE_CONSTRUCTIONS) == {
        '6x19_iwrc_eips', '6x37_iwrc_eips', '6x19_fc_ips', '8x19_iwrc_eeips',
    }
    spec = WireRopeHoistSpec(
        construction='6x19_iwrc_eips', rope_diameter_mm=16.0, hook_load_kn=100.0,
        n_parts_line=4, sheave_pitch_diameter_mm=400.0, drum_root_diameter_mm=400.0,
        drum_width_mm=380.0, lead_distance_mm=6000.0, drum_type='grooved',
        n_drum_layers=2, lift_height_m=12.0, hook_speed_m_min=6.0,
        sheave_bearing='roller', n_lead_sheaves=1,
    )
    res = analyze_wire_rope_hoist(spec)

    eta_s = 0.98
    expected_eff = ((1.0 - eta_s ** 4) / (4.0 * (1.0 - eta_s))) * eta_s
    assert res.reeving_efficiency == pytest.approx(expected_eff, rel=1e-9)
    assert res.fast_line_tension_kn == pytest.approx(100.0 / (4.0 * expected_eff), rel=1e-9)
    assert res.d_over_d_ratio == pytest.approx(25.0, rel=1e-9)
    assert res.d_over_d_ok is True
    assert res.static_safety_factor >= 5.0
    assert res.combined_safety_factor < res.static_safety_factor
    assert res.fleet_angle_deg == pytest.approx(math.degrees(math.atan(190.0 / 6000.0)), rel=1e-9)
    assert res.fleet_angle_ok is True
    assert res.drum_capacity_ok is True
    assert res.passes_asme_b30 is True
    assert res.motor_power_kw > 0.0

    blob = json.dumps(res.to_dict())
    assert '"passes_asme_b30": true' in blob


def test_6x37_flexibility_and_smooth_drum_fleet_angle_warning():
    r619 = analyze_wire_rope_hoist(
        WireRopeHoistSpec('6x19_iwrc_eips', 16.0, 80.0, sheave_pitch_diameter_mm=320.0, drum_root_diameter_mm=320.0)
    )
    r637 = analyze_wire_rope_hoist(
        WireRopeHoistSpec('6x37_iwrc_eips', 16.0, 80.0, sheave_pitch_diameter_mm=320.0, drum_root_diameter_mm=320.0)
    )
    assert r637.bending_equiv_stress_mpa < r619.bending_equiv_stress_mpa
    assert r637.d_over_d_ok is True and r619.d_over_d_ok is False

    # Smooth drum with excessive fleet angle (> 1.5 deg) & insufficient lift capacity
    bad = analyze_wire_rope_hoist(
        WireRopeHoistSpec(
            '6x37_iwrc_eips', 16.0, 80.0, drum_type='smooth',
            drum_width_mm=400.0, lead_distance_mm=4000.0, n_drum_layers=1, lift_height_m=20.0,
        )
    )
    assert bad.fleet_angle_ok is False
    assert bad.drum_capacity_ok is False
    assert bad.passes_asme_b30 is False
    assert len(bad.warnings) >= 2


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown construction'):
        get_wire_rope_construction('9x99_magic')
    with pytest.raises(ValueError, match='drum_type'):
        analyze_wire_rope_hoist(WireRopeHoistSpec('6x19_iwrc_eips', 16.0, 50.0, drum_type='helical'))
    with pytest.raises(ValueError, match='sheave_bearing'):
        analyze_wire_rope_hoist(WireRopeHoistSpec('6x19_iwrc_eips', 16.0, 50.0, sheave_bearing='magnetic'))
    with pytest.raises(ValueError, match='Drum width'):
        analyze_wire_rope_hoist(WireRopeHoistSpec('6x19_iwrc_eips', 20.0, 50.0, drum_width_mm=50.0))


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.toolbox.wire_rope_hoist; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
