"""Tests for Live OCC B-Rep CAM Feature Recognizer -> 3/5-Axis Setup Plan."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.cam.coupled_cam_recognizer import recognize_brep_cam_features


def test_validation_and_zero_occ_import_hygiene():
    with pytest.raises(ValueError, match='stock_allowance_mm'):
        recognize_brep_cam_features(None, stock_allowance_mm=-1.0)
    with pytest.raises(ValueError, match='mrr_cm3_per_min'):
        recognize_brep_cam_features(None, mrr_cm3_per_min=0.0)

    code = (
        'import sys, kenforma.cam.coupled_cam_recognizer; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_recognize_pocket_and_holes_3axis_vs_multi_axis_setup():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # 80x60x20 mm billet with top pocket (40x30x8 mm) + 2 vertical holes -> 3-axis VMC
    billet = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 80.0, 60.0, 20.0).Shape()
    pocket = BRepPrimAPI_MakeBox(gp_Pnt(20.0, 15.0, 12.0), 40.0, 30.0, 10.0).Shape()
    part_3ax = BRepAlgoAPI_Cut(billet, pocket).Shape()
    for hx in (10.0, 70.0):
        hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hx, 30.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 4.0, 24.0).Shape()
        part_3ax = BRepAlgoAPI_Cut(part_3ax, hole).Shape()

    plan_3ax = recognize_brep_cam_features(part_3ax, part_name='Housing3Axis')
    assert plan_3ax.machine_class == '3_axis_vmc'
    assert plan_3ax.pocket_count >= 1
    assert plan_3ax.hole_count == 2
    assert plan_3ax.buy_to_fly_ratio > 1.0
    assert plan_3ax.estimated_cycle_time_min > 0.0
    assert json.dumps(plan_3ax.to_dict())

    # Add a cross-drilled X-axis side hole -> escalates to 3+2 indexed setup
    side_hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-2.0, 30.0, 6.0), gp_Dir(1.0, 0.0, 0.0)), 3.0, 84.0).Shape()
    part_3p2 = BRepAlgoAPI_Cut(part_3ax, side_hole).Shape()
    plan_3p2 = recognize_brep_cam_features(part_3p2, part_name='HousingIndexed')
    assert plan_3p2.machine_class == '3_plus_2_indexed'
    assert plan_3p2.hole_count == 3
