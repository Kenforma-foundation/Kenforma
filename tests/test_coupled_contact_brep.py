"""Tests for live OCC B-Rep Hertzian contact pressure & subsurface shear engine."""
from __future__ import annotations

import pytest

from kenforma.fem.coupled_contact_brep import (
    STEEL_4340,
    TI_6AL_4V,
    analyze_brep_hertz_contact,
    solve_hertz_line_contact,
    solve_hertz_point_contact,
)


def test_zero_occ_hertz_line_and_point_contact() -> None:
    line = solve_hertz_line_contact(
        normal_force_n=2500.0,
        contact_length_mm=20.0,
        radius_a_mm=15.0,
        radius_b_mm=None,
        mat_a=STEEL_4340,
        mat_b=STEEL_4340,
    )
    assert line.contact_mode == "line_cylinder"
    assert line.max_pressure_mpa > 100.0
    assert line.max_subsurface_shear_mpa < line.max_pressure_mpa
    assert line.passed is True

    pt = solve_hertz_point_contact(
        normal_force_n=500.0,
        radius_a_mm=10.0,
        radius_b_mm=10.0,
        mat_a=STEEL_4340,
        mat_b=TI_6AL_4V,
    )
    assert pt.contact_mode == "point_sphere"
    assert abs(pt.effective_radius_mm - 5.0) < 1e-6
    assert pt.max_pressure_mpa > 500.0


@pytest.mark.occ
def test_live_occ_roller_on_flat_and_ball_contact() -> None:
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeSphere,
    )

    roller = BRepPrimAPI_MakeCylinder(12.0, 30.0).Shape()
    flat = BRepPrimAPI_MakeBox(60.0, 40.0, 10.0).Shape()
    res_line = analyze_brep_hertz_contact(roller, flat, normal_force_n=4000.0)
    assert res_line.contact_mode == "line_cylinder"
    assert abs(res_line.effective_radius_mm - 12.0) < 1e-3
    assert res_line.contact_safety_factor > 1.0

    ball = BRepPrimAPI_MakeSphere(8.0).Shape()
    res_pt = analyze_brep_hertz_contact(ball, flat, normal_force_n=300.0)
    assert res_pt.contact_mode == "point_sphere"
    assert abs(res_pt.effective_radius_mm - 8.0) < 1e-3
    assert res_pt.max_pressure_mpa > 100.0
