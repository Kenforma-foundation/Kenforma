"""Tests for live OCC B-Rep sheet-metal enclosure EMC shielding engine."""
from __future__ import annotations

import pytest

from kenforma.routing.coupled_enclosure_emc_brep import (
    AL_6061_SHIELD,
    STEEL_CRS_SHIELD,
    analyze_brep_enclosure_emc,
    evaluate_enclosure_emc,
)


def test_zero_occ_schelkunoff_and_slot_resonance() -> None:
    small_slot = evaluate_enclosure_emc(
        wall_thickness_mm=1.5,
        aperture_lengths_mm=[10.0],
        frequency_mhz=1000.0,
        target_se_db=20.0,
        material=AL_6061_SHIELD,
    )
    large_slot = evaluate_enclosure_emc(
        wall_thickness_mm=1.5,
        aperture_lengths_mm=[60.0],
        frequency_mhz=1000.0,
        target_se_db=20.0,
        material=STEEL_CRS_SHIELD,
    )
    assert small_slot.effective_se_db > large_slot.effective_se_db
    assert small_slot.first_slot_resonance_ghz > 10.0
    assert small_slot.passed_target is True
    assert large_slot.passed_target is False


@pytest.mark.occ
def test_live_occ_slotted_housing_panel_emc() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    panel = BRepPrimAPI_MakeBox(160.0, 120.0, 2.0).Shape()
    slot = BRepPrimAPI_MakeBox(gp_Pnt(50.0, 55.0, -1.0), gp_Pnt(80.0, 61.0, 3.0)).Shape()
    slotted = BRepAlgoAPI_Cut(panel, slot).Shape()

    rep = analyze_brep_enclosure_emc(slotted, frequency_mhz=500.0, target_se_db=15.0)
    assert abs(rep.wall_thickness_mm - 2.0) < 1e-2
    assert rep.aperture_count == 1
    assert abs(rep.max_slot_length_mm - 30.0) < 0.5
    assert abs(rep.first_slot_resonance_ghz - 5.0) < 0.2
