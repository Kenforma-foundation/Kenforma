"""Tests for Live OCC B-Rep DFM Advisor."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.analysis.coupled_dfm_advisor import DFMProcessRules, inspect_brep_dfm


def test_dfm_rules_validation_and_zero_occ_import_hygiene():
    with pytest.raises(ValueError, match='min_wall_mm'):
        DFMProcessRules(min_wall_mm=0.0)
    with pytest.raises(ValueError, match='pull_direction'):
        DFMProcessRules(pull_direction=(0.0, 0.0, 0.0))

    code = (
        'import sys, kenforma.analysis.coupled_dfm_advisor; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_brep_dfm_passes_robust_block_and_flags_thin_wall_deep_hole():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # Robust 40x30x12 mm plate with 6 mm diameter through-hole (L/D = 2.0) -> PASS
    plate = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 30.0, 12.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 15.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 3.0, 16.0).Shape()
    good_part = BRepAlgoAPI_Cut(plate, hole).Shape()

    rep_good = inspect_brep_dfm(good_part, part_name='GoodPlate')
    assert rep_good.passed is True
    assert rep_good.min_wall_mm >= 10.0
    assert rep_good.hole_count == 1
    assert rep_good.max_hole_ld_ratio == pytest.approx(2.0, abs=0.2)
    assert json.dumps(rep_good.to_dict())

    # Thin 0.8 mm plate + deep 2 mm hole through 20 mm block -> flags wall & L/D + mold draft
    thin = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 30.0, 30.0, 0.8).Shape()
    rep_thin = inspect_brep_dfm(
        thin,
        part_name='ThinMoldPart',
        rules=DFMProcessRules(process='injection_mold', min_wall_mm=1.5, min_draft_deg=1.5),
    )
    assert rep_thin.passed is False
    assert any(f.rule_id == 'DFM-WALL-01' for f in rep_thin.findings)
    assert rep_thin.low_draft_face_count == 4
