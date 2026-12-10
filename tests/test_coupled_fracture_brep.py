"""Tests for live OCC B-Rep fracture mechanics & Paris-law crack growth engine."""
from __future__ import annotations

import math

import pytest

from kenforma.fem.coupled_fracture_brep import (
    AL_7075_T6,
    INCONEL_718,
    analyze_brep_fracture_lbb,
    evaluate_paris_crack_growth,
    mode_i_stress_intensity,
)


def test_zero_occ_paris_law_and_lbb_margin() -> None:
    ki = mode_i_stress_intensity(200.0, 1.0)
    assert ki > 10.0

    rep_hi = evaluate_paris_crack_growth(
        section_thickness_mm=4.0,
        sigma_max_mpa=220.0,
        sigma_min_mpa=20.0,
        initial_crack_mm=0.5,
        material=AL_7075_T6,
    )
    assert rep_hi.above_threshold is True
    assert rep_hi.cycles_to_failure > 1000.0
    assert rep_hi.critical_crack_mm > rep_hi.initial_crack_mm
    assert rep_hi.leak_before_break_ok is True

    rep_th = evaluate_paris_crack_growth(
        section_thickness_mm=6.0,
        sigma_max_mpa=40.0,
        sigma_min_mpa=10.0,
        initial_crack_mm=0.3,
        material=INCONEL_718,
    )
    assert rep_th.above_threshold is False
    assert math.isinf(rep_th.cycles_to_failure)


@pytest.mark.occ
def test_live_occ_thin_wall_fracture_lbb() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    plate = BRepPrimAPI_MakeBox(100.0, 80.0, 3.0).Shape()
    rep = analyze_brep_fracture_lbb(
        plate,
        sigma_max_mpa=250.0,
        sigma_min_mpa=0.0,
        initial_crack_mm=0.4,
        material=INCONEL_718,
    )
    assert 2.0 <= rep.section_thickness_mm <= 3.1
    assert rep.leak_before_break_ok is True
    assert rep.fracture_safety_factor > 5.0
