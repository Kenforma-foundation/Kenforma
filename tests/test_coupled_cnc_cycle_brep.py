"""Tests for live OCC B-Rep CNC cycle time, Taylor tool wear & cost estimator."""
from __future__ import annotations

import pytest

from kenforma.cam.coupled_cnc_cycle_brep import (
    MachiningParams,
    analyze_brep_cnc_cycle_cost,
    estimate_cnc_cycle_cost,
)


def test_zero_occ_cnc_cycle_and_tool_wear() -> None:
    al = estimate_cnc_cycle_cost(
        part_volume_mm3=80000.0,
        billet_volume_mm3=240000.0,
        surface_area_mm2=25000.0,
        hole_count=4,
        batch_size=20,
    )
    ti = estimate_cnc_cycle_cost(
        part_volume_mm3=80000.0,
        billet_volume_mm3=240000.0,
        surface_area_mm2=25000.0,
        hole_count=4,
        batch_size=20,
        params=MachiningParams(
            material_name="Ti-6Al-4V",
            roughing_mrr_cm3_per_min=8.0,
            finishing_area_cm2_per_min=15.0,
        ),
    )
    assert ti.total_cycle_min > al.total_cycle_min
    assert ti.total_unit_cost_usd > al.total_unit_cost_usd
    assert al.tool_wear_fraction > 0.0


@pytest.mark.occ
def test_live_occ_pocketed_drilled_part_cycle_cost() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    part = BRepPrimAPI_MakeBox(100.0, 80.0, 25.0).Shape()
    for x_pos in (20.0, 80.0):
        bore = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(x_pos, 40.0, -1.0), gp_Dir(0.0, 0.0, 1.0)),
            5.0,
            27.0,
        ).Shape()
        part = BRepAlgoAPI_Cut(part, bore).Shape()

    rep = analyze_brep_cnc_cycle_cost(part, batch_size=10)
    assert rep.hole_count == 2
    assert rep.removed_volume_cm3 > 20.0
    assert rep.total_cycle_min > 1.0
    assert rep.total_unit_cost_usd > 5.0
