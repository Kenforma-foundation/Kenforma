"""Tests for live OCC B-Rep VDI 2230 bolted flange joint engine."""
from __future__ import annotations

import math

import pytest

from kenforma.fem.coupled_bolted_joint_brep import (
    BoltedJointSpec,
    analyze_brep_bolted_flange,
    evaluate_vdi2230_bolted_joint,
)


def test_zero_occ_vdi2230_stiffness_and_margins() -> None:
    res = evaluate_vdi2230_bolted_joint(
        clamp_thickness_mm=24.0,
        bolt_count=6,
        external_axial_load_n=40000.0,
        external_shear_load_n=12000.0,
        spec=BoltedJointSpec(bolt_nominal_dia_mm=10.0),
    )
    assert 0.05 < res.stiffness_ratio_phi < 0.5
    assert res.effective_preload_per_bolt_n < res.initial_preload_per_bolt_n
    assert res.separation_sf > 1.5
    assert res.slip_sf > 1.5
    assert res.passed is True


@pytest.mark.occ
def test_live_occ_flange_bolt_circle_extraction() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    flange = BRepPrimAPI_MakeCylinder(60.0, 12.0).Shape()
    for i in range(4):
        ang = i * 0.5 * math.pi
        hx, hy = 42.0 * math.cos(ang), 42.0 * math.sin(ang)
        hole = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(hx, hy, -1.0), gp_Dir(0.0, 0.0, 1.0)),
            5.5,
            14.0,
        ).Shape()
        flange = BRepAlgoAPI_Cut(flange, hole).Shape()

    rep = analyze_brep_bolted_flange(flange, external_axial_load_n=25000.0, external_shear_load_n=6000.0)
    assert rep.bolt_count == 4
    assert abs(rep.clamp_thickness_mm - 24.0) < 0.2
    assert rep.passed is True
