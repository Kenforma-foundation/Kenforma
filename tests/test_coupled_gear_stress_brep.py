"""Tests for live OCC B-Rep ISO 6336 / AGMA 2001 gear stress & rim-backup engine."""
from __future__ import annotations

import pytest

from kenforma.toolbox.coupled_gear_stress_brep import (
    analyze_brep_gear_stress,
    evaluate_agma_gear_stress,
)


def test_zero_occ_agma_bending_pitting_and_rim_kb() -> None:
    solid_rim = evaluate_agma_gear_stress(
        torque_nm=120.0,
        module_mm=3.0,
        teeth=24,
        face_width_mm=25.0,
        bore_diameter_mm=24.0,
    )
    thin_rim = evaluate_agma_gear_stress(
        torque_nm=120.0,
        module_mm=3.0,
        teeth=24,
        face_width_mm=25.0,
        bore_diameter_mm=56.0,
    )
    assert solid_rim.rim_thickness_factor_kb == 1.0
    assert thin_rim.rim_thickness_factor_kb > 1.0
    assert thin_rim.bending_stress_mpa > solid_rim.bending_stress_mpa
    assert solid_rim.passed is True


@pytest.mark.occ
def test_live_occ_gear_blank_extraction() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # z=24, m=3 -> d_a = 78 mm (R=39), face width = 22 mm, bore = 24 mm (R=12)
    outer = BRepPrimAPI_MakeCylinder(39.0, 22.0).Shape()
    bore = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0)),
        12.0,
        24.0,
    ).Shape()
    gear = BRepAlgoAPI_Cut(outer, bore).Shape()

    rep = analyze_brep_gear_stress(gear, torque_nm=90.0, teeth=24)
    assert abs(rep.face_width_mm - 22.0) < 0.2
    assert abs(rep.module_mm - 3.0) < 0.05
    assert abs(rep.bore_diameter_mm - 24.0) < 0.2
    assert rep.passed is True
