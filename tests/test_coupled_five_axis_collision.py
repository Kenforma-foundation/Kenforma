"""Tests for live OCC B-Rep 5-axis tool-holder collision & lead/tilt solver."""
from __future__ import annotations

import pytest

from kenforma.cam.coupled_five_axis_collision import (
    FiveAxisToolSpec,
    ToolPosePoint,
    check_analytic_holder_clearance,
    check_brep_five_axis_collisions,
    tilt_tool_axis,
)


def test_zero_occ_axis_tilt_and_analytic_clearance() -> None:
    tilted = tilt_tool_axis((0.0, 0.0, 1.0), lead_deg=20.0, tilt_deg=0.0)
    assert tilted[0] > 0.3
    assert abs(tilted[1]) < 1e-9

    spec = FiveAxisToolSpec()
    pose = ToolPosePoint("P1", (10.0, 10.0, 0.0), (0.0, 0.0, 1.0))
    obstacle = ((15.0, 0.0, 20.0), (40.0, 40.0, 80.0))
    clr_vertical = check_analytic_holder_clearance(pose, obstacle, spec)
    clr_tilted = check_analytic_holder_clearance(
        pose,
        obstacle,
        spec,
        axis_override=tilt_tool_axis((0.0, 0.0, 1.0), lead_deg=-25.0, tilt_deg=0.0),
    )
    assert clr_tilted > clr_vertical


@pytest.mark.occ
def test_live_occ_wall_holder_collision_resolved_by_lead_tilt() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # Tall vertical wall at X in [10, 40], Z in [0, 80]
    wall = BRepPrimAPI_MakeBox(gp_Pnt(10.0, -20.0, 0.0), gp_Pnt(40.0, 20.0, 80.0)).Shape()
    # Tool tip close to wall base at X=2, Z=0 -> vertical holder (R=22) collides with wall!
    pose = ToolPosePoint("WALL_BASE", (2.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    rep = check_brep_five_axis_collisions(wall, [pose], FiveAxisToolSpec(min_clearance_mm=1.5))
    assert rep.initial_collisions == 1
    assert rep.all_collision_free is True
    assert rep.poses[0].lead_deg < 0.0
    assert rep.poses[0].resolved_clearance_mm >= 1.5
