"""Tests for kenforma.fem.copv_netting (COPV geodesic netting & autofrettage)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.copv_netting import (
    COPV_FIBER_PRESETS,
    COPVSpec,
    analyze_copv_vessel,
)
from kenforma.units import mm


def test_copv_geodesic_netting_and_type_iii_autofrettage() -> None:
    res = analyze_copv_vessel(COPVSpec(
        fiber_preset='t1000g_carbon',
        inner_radius=150.0 * mm,
        cyl_length=450.0 * mm,
        polar_boss_radius=35.0 * mm,
        meop_mpa=35.0,
        burst_factor=2.0,
        liner_type='type_iii_al6061',
        liner_thickness=2.0 * mm,
    ))
    expected_alpha = math.degrees(math.asin(35.0 / 150.0))
    assert res.geodesic_wind_angle_deg == pytest.approx(expected_alpha, rel=1e-9)
    assert res.predicted_burst_mpa == pytest.approx(70.0, rel=1e-6)
    assert res.burst_safety_factor == pytest.approx(2.0, rel=1e-6)
    assert res.passes_burst is True
    assert res.liner_residual_stress_mpa < 0.0
    assert res.pv_over_w_km > 15.0
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['passes_burst'] is True


def test_type_iv_hdpe_has_higher_pvw_and_zero_autofrettage() -> None:
    t3 = analyze_copv_vessel(COPVSpec(
        't1000g_carbon', 150.0 * mm, 450.0 * mm, 35.0 * mm, 35.0,
        liner_type='type_iii_al6061', liner_thickness=2.5 * mm,
    ))
    t4 = analyze_copv_vessel(COPVSpec(
        't1000g_carbon', 150.0 * mm, 450.0 * mm, 35.0 * mm, 35.0,
        liner_type='type_iv_hdpe', liner_thickness=2.5 * mm,
    ))
    assert t4.autofrettage_pressure_mpa == 0.0
    assert t4.liner_residual_stress_mpa == 0.0
    assert t4.pv_over_w_km > t3.pv_over_w_km
    assert set(COPV_FIBER_PRESETS) == {'t1000g_carbon', 't700s_carbon', 'kevlar_49', 's2_glass'}


def test_underwrapped_override_fails_burst_factor() -> None:
    res = analyze_copv_vessel(COPVSpec(
        't700s_carbon', 150.0 * mm, 400.0 * mm, 30.0 * mm, 30.0, burst_factor=2.0,
        helical_thickness_override=1.0 * mm, hoop_thickness_override=1.0 * mm,
    ))
    assert res.passes_burst is False
    assert res.burst_safety_factor < 2.0


def test_validation_refuses_bare_numbers_and_oversized_boss() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_copv_vessel(COPVSpec('t1000g_carbon', 150.0, 400.0 * mm, 30.0 * mm, 30.0))
    with pytest.raises(ValueError, match='polar_boss_radius'):
        analyze_copv_vessel(COPVSpec('t1000g_carbon', 100.0 * mm, 400.0 * mm, 80.0 * mm, 30.0))
    with pytest.raises(ValueError, match='fiber_preset'):
        analyze_copv_vessel(COPVSpec('hemp', 150.0 * mm, 400.0 * mm, 30.0 * mm, 30.0))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.copv_netting as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_copv_vessel")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
