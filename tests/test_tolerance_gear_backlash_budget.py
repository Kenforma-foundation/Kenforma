"""Tests for kenforma.tolerance.gear_backlash_budget (multi-stage backlash & Pareto)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.tolerance.gear_backlash_budget import (
    GearStageBacklashSpec,
    analyze_gear_train_backlash_budget,
)
from kenforma.units import mm


def test_single_stage_exact_center_distance_and_tooth_backlash() -> None:
    st = GearStageBacklashSpec(
        name='Output',
        module=2.0 * mm,
        z_pinion=20,
        z_gear=60,
        center_distance_tol=0.025 * mm,
        pinion_tooth_thinning=0.015 * mm,
        gear_tooth_thinning=0.015 * mm,
        pinion_runout=0.01 * mm,
        gear_runout=0.01 * mm,
        bearing_radial_clearance=0.005 * mm,
        pressure_angle_deg=20.0,
    )
    res = analyze_gear_train_backlash_budget([st], max_allowed_backlash_arcmin=10.0)
    assert res.total_gear_ratio == pytest.approx(3.0, rel=1e-9)
    s0 = res.stages[0]
    expected_cd = 2.0 * 0.025 * math.tan(math.radians(20.0))
    assert s0.linear_cd_mm == pytest.approx(expected_cd, rel=1e-9)
    assert s0.linear_tooth_mm == pytest.approx(0.030, rel=1e-9)
    assert res.total_rss_output_arcmin < res.total_wc_output_arcmin
    assert sum(c.variance_pct for c in res.pareto_contributors) == pytest.approx(100.0, rel=1e-6)
    assert res.passes_wc is True and res.passes_rss is True
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['n_stages'] == 1


def test_two_stage_reflection_attenuates_input_stage_and_ranks_pareto() -> None:
    s1 = GearStageBacklashSpec(
        name='Input', module=1.5 * mm, z_pinion=18, z_gear=54,
        center_distance_tol=0.03 * mm, pinion_tooth_thinning=0.02 * mm,
        gear_tooth_thinning=0.02 * mm, pinion_runout=0.015 * mm,
        gear_runout=0.015 * mm, bearing_radial_clearance=0.01 * mm,
    )
    s2 = GearStageBacklashSpec(
        name='Output', module=2.0 * mm, z_pinion=20, z_gear=80,
        center_distance_tol=0.03 * mm, pinion_tooth_thinning=0.02 * mm,
        gear_tooth_thinning=0.02 * mm, pinion_runout=0.015 * mm,
        gear_runout=0.015 * mm, bearing_radial_clearance=0.01 * mm,
    )
    res = analyze_gear_train_backlash_budget([s1, s2])
    assert res.total_gear_ratio == pytest.approx(12.0, rel=1e-9)
    assert res.stages[0].downstream_ratio == pytest.approx(4.0, rel=1e-9)
    assert res.stages[1].downstream_ratio == pytest.approx(1.0, rel=1e-9)
    assert res.stages[1].output_wc_arcmin > res.stages[0].output_wc_arcmin
    # Output stage contributor should top the variance Pareto.
    assert res.pareto_contributors[0].stage_name == 'Output'


def test_thermal_expansion_and_cold_binding_risk() -> None:
    hot = GearStageBacklashSpec(
        name='Hot', module=2.0 * mm, z_pinion=20, z_gear=60,
        center_distance_tol=0.01 * mm, pinion_tooth_thinning=0.005 * mm,
        gear_tooth_thinning=0.005 * mm, pinion_runout=0.0 * mm,
        gear_runout=0.0 * mm, bearing_radial_clearance=0.0 * mm,
        delta_temp_c=60.0,
    )
    cold_bind = GearStageBacklashSpec(
        name='Cold', module=2.0 * mm, z_pinion=20, z_gear=60,
        center_distance_tol=0.01 * mm, pinion_tooth_thinning=0.002 * mm,
        gear_tooth_thinning=0.002 * mm, pinion_runout=0.0 * mm,
        gear_runout=0.0 * mm, bearing_radial_clearance=0.0 * mm,
        delta_temp_c=-60.0,
    )
    res_hot = analyze_gear_train_backlash_budget([hot])
    res_cold = analyze_gear_train_backlash_budget([cold_bind])
    assert res_hot.thermal_shift_output_arcmin > 0.0
    assert res_hot.thermal_binding_risk is False
    assert res_cold.thermal_binding_risk is True
    assert res_cold.passes_wc is False


def test_validation_refuses_empty_stages_and_bare_numbers() -> None:
    with pytest.raises(ValueError, match='at least one'):
        analyze_gear_train_backlash_budget([])
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_gear_train_backlash_budget([GearStageBacklashSpec(
            'Bad', 2.0, 20, 60, 0.01 * mm, 0.01 * mm, 0.01 * mm, 0.0 * mm, 0.0 * mm, 0.0 * mm,
        )])


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.tolerance.gear_backlash_budget as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_gear_train_backlash_budget")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
