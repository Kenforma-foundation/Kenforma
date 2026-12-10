"""Tests for live OCC B-Rep Larson-Miller creep-rupture & Monkman-Grant engine."""
from __future__ import annotations

import pytest

from kenforma.fem.coupled_creep_brep import (
    INCONEL_718_CREEP,
    TI_64_CREEP,
    analyze_brep_creep_rupture,
    evaluate_larson_miller_creep,
)


def test_zero_occ_larson_miller_temperature_sensitivity() -> None:
    cool = evaluate_larson_miller_creep(
        section_area_mm2=200.0,
        axial_force_n=60000.0,
        temperature_c=550.0,
        design_life_hours=5000.0,
        material=INCONEL_718_CREEP,
    )
    hot = evaluate_larson_miller_creep(
        section_area_mm2=200.0,
        axial_force_n=60000.0,
        temperature_c=720.0,
        design_life_hours=5000.0,
        material=INCONEL_718_CREEP,
    )
    assert cool.rupture_life_hours > hot.rupture_life_hours
    assert cool.passed is True
    assert hot.min_creep_rate_per_hr > cool.min_creep_rate_per_hr

    ti = evaluate_larson_miller_creep(
        section_area_mm2=300.0,
        axial_force_n=45000.0,
        temperature_c=400.0,
        material=TI_64_CREEP,
    )
    assert ti.rupture_life_hours > 10000.0


@pytest.mark.occ
def test_live_occ_turbine_tie_rod_creep() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    rod = BRepPrimAPI_MakeCylinder(10.0, 120.0).Shape()
    rep = analyze_brep_creep_rupture(
        rod,
        axial_force_n=80000.0,
        temperature_c=580.0,
        design_life_hours=2000.0,
        material=INCONEL_718_CREEP,
    )
    assert abs(rep.section_area_mm2 - 314.159) < 1.0
    assert rep.passed is True
