"""Tests for Sheet-Metal v8 multi-stage deep-draw redraw, blank-holder & ironing."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.sheet_metal.deep_draw_multistage import (
    DEEP_DRAW_MATERIALS,
    DeepDrawSpec,
    plan_multistage_deep_draw,
)
from kenforma.units import inch, mm


def test_single_stage_blank_conservation_and_siebel_force() -> None:
    res = plan_multistage_deep_draw(
        DeepDrawSpec(
            cup_diameter=60.0 * mm,
            cup_height=30.0 * mm,
            blank_thickness=1.0 * mm,
            bottom_corner_radius=0.0 * mm,
            trim_allowance=0.0 * mm,
            material='dqsk_steel',
        )
    )
    # Exact area conservation: D0 = sqrt(60^2 + 4*60*30) = sqrt(10800)
    assert res.blank_diameter_mm == pytest.approx(math.sqrt(10800.0), rel=1e-9)
    assert res.num_stages == 1
    assert res.stages[0].stage_kind == 'first_draw'
    assert res.stages[0].blank_holder_force_kn > 0.0
    assert res.stages[0].siebel_draw_force_kn > 0.0
    assert res.stages[0].tearing_safety_factor > 1.15
    assert res.is_feasible


def test_multistage_redraw_schedule_honors_ldr_limits() -> None:
    mat = DEEP_DRAW_MATERIALS['dqsk_steel']
    res = plan_multistage_deep_draw(
        DeepDrawSpec(
            cup_diameter=40.0 * mm,
            cup_height=90.0 * mm,
            blank_thickness=1.2 * mm,
            bottom_corner_radius=4.0 * mm,
            trim_allowance=2.0 * mm,
            material='dqsk_steel',
            ldr_margin=0.95,
        )
    )
    assert res.num_stages >= 3
    assert res.stages[0].stage_draw_ratio <= mat.ldr_first + 1e-9
    for st in res.stages[1:]:
        assert st.stage_draw_ratio <= mat.ldr_redraw + 1e-9
    # Product of stage draw ratios equals total draw ratio exactly
    prod_beta = math.prod(st.stage_draw_ratio for st in res.stages)
    assert prod_beta == pytest.approx(res.total_draw_ratio, rel=1e-9)
    assert res.stages[-1].outlet_diameter_mm == pytest.approx(40.0, rel=1e-9)
    assert any('annealing' in w for w in res.warnings)


def test_optional_wall_ironing_feasible_vs_excessive() -> None:
    ok_iron = plan_multistage_deep_draw(
        DeepDrawSpec(
            cup_diameter=50.0 * mm,
            cup_height=45.0 * mm,
            blank_thickness=1.0 * mm,
            target_wall_thickness=0.75 * mm,
            material='al_3003_o',
        )
    )
    assert ok_iron.ironing is not None
    assert ok_iron.ironing.wall_reduction_pct == pytest.approx(25.0, rel=1e-9)
    assert ok_iron.ironing.ironing_force_kn > 0.0
    assert ok_iron.ironing.is_feasible

    bad_iron = plan_multistage_deep_draw(
        DeepDrawSpec(
            cup_diameter=50.0 * mm,
            cup_height=45.0 * mm,
            blank_thickness=1.0 * mm,
            target_wall_thickness=0.45 * mm,
            material='al_3003_o',
        )
    )
    assert bad_iron.ironing is not None
    assert not bad_iron.ironing.is_feasible
    assert not bad_iron.is_feasible
    assert any('Single-pass ironing reduction' in w for w in bad_iron.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    r_mm = plan_multistage_deep_draw(
        DeepDrawSpec(50.8 * mm, 76.2 * mm, 1.27 * mm, 2.54 * mm, 2.54 * mm, target_wall_thickness=1.016 * mm)
    )
    r_in = plan_multistage_deep_draw(
        DeepDrawSpec(2.0 * inch, 3.0 * inch, 0.05 * inch, 0.1 * inch, 0.1 * inch, target_wall_thickness=0.04 * inch)
    )
    assert r_mm.blank_diameter_mm == pytest.approx(r_in.blank_diameter_mm, rel=1e-9)
    assert r_mm.peak_press_tonnage_tonnes == pytest.approx(r_in.peak_press_tonnage_tonnes, rel=1e-9)

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert len(payload['stages']) == r_mm.num_stages
    assert payload['ironing'] is not None
    assert len(DEEP_DRAW_MATERIALS) >= 6

    with pytest.raises(TypeError):
        plan_multistage_deep_draw(DeepDrawSpec(50.0, 40.0 * mm, 1.0 * mm))
    with pytest.raises(ValueError):
        plan_multistage_deep_draw(
            DeepDrawSpec(50.0 * mm, 40.0 * mm, 1.0 * mm, target_wall_thickness=1.2 * mm)
        )
    with pytest.raises(ValueError):
        plan_multistage_deep_draw(
            DeepDrawSpec(50.0 * mm, 40.0 * mm, 1.0 * mm, flange_diameter=45.0 * mm)
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.sheet_metal.deep_draw_multistage\n'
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
