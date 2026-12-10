"""Tests for live OCC B-Rep conjugate heat transfer (CHT) cold-plate engine."""
from __future__ import annotations

import pytest

from kenforma.physics.coupled_conjugate_ht_brep import (
    analyze_brep_conjugate_ht,
    compute_conjugate_coldplate_ht,
)


def test_zero_occ_gnielinski_and_laminar_cht() -> None:
    turb = compute_conjugate_coldplate_ht(
        heat_load_w=800.0,
        total_flow_lpm=6.0,
        channel_count=2,
        channel_diameter_mm=8.0,
        channel_length_mm=120.0,
        conduction_thickness_mm=3.0,
        footprint_area_mm2=12000.0,
    )
    assert turb.reynolds_number > 3000.0
    assert turb.nusselt_number > 20.0
    assert turb.max_surface_temp_c > turb.outlet_temp_c > 25.0
    assert turb.pressure_drop_kpa > 0.0

    lam = compute_conjugate_coldplate_ht(
        heat_load_w=100.0,
        total_flow_lpm=0.2,
        channel_count=4,
        channel_diameter_mm=6.0,
        channel_length_mm=100.0,
        conduction_thickness_mm=3.0,
        footprint_area_mm2=10000.0,
    )
    assert lam.reynolds_number < 2300.0
    assert abs(lam.nusselt_number - 4.36) < 1e-6


@pytest.mark.occ
def test_live_occ_cold_plate_channel_extraction_and_cht() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    plate = BRepPrimAPI_MakeBox(120.0, 80.0, 16.0).Shape()
    for y_pos in (25.0, 55.0):
        ax = gp_Ax2(gp_Pnt(-2.0, y_pos, 8.0), gp_Dir(1.0, 0.0, 0.0))
        bore = BRepPrimAPI_MakeCylinder(ax, 4.0, 124.0).Shape()
        plate = BRepAlgoAPI_Cut(plate, bore).Shape()

    res = analyze_brep_conjugate_ht(plate, heat_load_w=1000.0, total_flow_lpm=8.0)
    assert res.channel_count == 2
    assert abs(res.channel_diameter_mm - 8.0) < 1e-2
    assert res.max_surface_temp_c < 90.0
