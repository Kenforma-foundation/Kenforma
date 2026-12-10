"""Tests for live OCC B-Rep Weibull/Arrhenius MTBF, RBD & auto-FMEA engine."""
from __future__ import annotations

import pytest

from kenforma.plm.coupled_reliability_brep import (
    SubsystemReliabilityInput,
    analyze_brep_assembly_reliability,
    arrhenius_acceleration_factor,
    evaluate_rbd_and_fmea,
)


def test_zero_occ_arrhenius_rbd_and_fmea() -> None:
    af = arrhenius_acceleration_factor(operating_temp_c=85.0, ref_temp_c=25.0)
    assert af > 10.0

    rep = evaluate_rbd_and_fmea(
        subsystems=[
            SubsystemReliabilityInput("HOUSING", "Fatigue crack", 500000.0, operating_temp_c=35.0, coupled_safety_factor=2.2, severity=7, detection=3),
            SubsystemReliabilityInput("SEAL", "O-ring extrusion", 400000.0, operating_temp_c=35.0, coupled_safety_factor=1.8, severity=6, detection=3),
        ],
        mission_hours=1000.0,
    )
    assert 0.90 < rep.system_reliability <= 1.0
    assert rep.system_mtbf_hours > 10000.0
    assert len(rep.fmea_rows) == 2
    assert rep.passed is True


@pytest.mark.occ
def test_live_occ_assembly_solid_count_reliability() -> None:
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    for _ in range(3):
        builder.Add(comp, BRepPrimAPI_MakeBox(20.0, 20.0, 20.0).Shape())

    rep = analyze_brep_assembly_reliability(
        comp,
        subsystems=[
            SubsystemReliabilityInput("PART_A", "Yield", 150000.0, operating_temp_c=35.0),
            SubsystemReliabilityInput("PART_B", "Wear", 180000.0, operating_temp_c=35.0),
        ],
        mission_hours=1000.0,
    )
    assert rep.assembly_solid_count == 3
    assert rep.passed is True
