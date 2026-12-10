"""Tests for Live OCC B-Rep CMM Inspection Planner & DMIS Generator."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.tolerance.coupled_cmm_planner import (
    CMMFeatureInspection,
    CMMProbeSpec,
    CMMTouchPoint,
    format_dmis_program,
    plan_brep_cmm_inspection,
)


def test_pure_dmis_formatting_and_zero_occ_import_hygiene():
    pt = CMMTouchPoint('PLN_01', 0, (10.0, 10.0, 20.0), (0.0, 0.0, 1.0), (10.0, 10.0, 25.0))
    dmis = format_dmis_program('TestPart', (CMMFeatureInspection('PLN_01', 'plane', None, True, (pt,)),), 3.0)
    assert "DMISMN/'TestPart_INSPECTION'" in dmis
    assert 'PTMEAS/CART' in dmis
    assert 'ENDFIL' in dmis

    with pytest.raises(ValueError, match='stylus_diameter_mm'):
        CMMProbeSpec(stylus_diameter_mm=0.0)

    code = (
        'import sys, kenforma.tolerance.coupled_cmm_planner; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_plate_with_bores_generates_accessible_cmm_dmis_plan():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    plate = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 80.0, 60.0, 16.0).Shape()
    for hx in (25.0, 55.0):
        hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hx, 30.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 6.0, 20.0).Shape()
        plate = BRepAlgoAPI_Cut(plate, hole).Shape()

    plan = plan_brep_cmm_inspection(plate, part_name='BorePlate', spec=CMMProbeSpec(stylus_diameter_mm=3.0))
    assert plan.feature_count >= 3
    assert plan.total_touch_points >= 16
    assert plan.all_features_accessible is True
    assert 'MEAS/CYLNDR' in plan.dmis_program
    assert json.dumps(plan.to_dict())
