"""Tests for Live OCC Sheet-Metal 2D Nesting & Laser-Cut Unit Cost Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.sheet_metal.coupled_nest_cost_brep import (
    SheetBlankItem,
    SheetNestCostSpec,
    extract_blank_from_occ_sheet_body,
    nest_and_cost_blanks,
)


def test_pure_nesting_utilization_cost_and_zero_occ_import_hygiene():
    blanks = (
        SheetBlankItem('BracketA', 300.0, 200.0, quantity=12, thickness_mm=2.0),
        SheetBlankItem('CoverB', 400.0, 250.0, quantity=6, thickness_mm=2.0),
    )
    res = nest_and_cost_blanks(blanks, SheetNestCostSpec())
    assert res.total_parts == 18
    assert res.sheets_used == 1
    assert res.utilization_pct > 40.0
    assert res.unit_cost_usd > 0.0
    assert res.laser_time_min > 0.0
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='Blank width'):
        SheetBlankItem('Bad', 0.0, 100.0)

    code = (
        'import sys, kenforma.sheet_metal.coupled_nest_cost_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_sheet_blank_extraction_feeds_nesting_and_costing():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    panel = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 350.0, 220.0, 2.0).Shape()
    blank = extract_blank_from_occ_sheet_body(panel, part_id='ChassisPanel', quantity=10)
    assert blank.thickness_mm == pytest.approx(2.0, abs=0.05)
    assert blank.width_mm == pytest.approx(220.0, abs=0.1)
    assert blank.height_mm == pytest.approx(350.0, abs=0.1)

    res = nest_and_cost_blanks([blank])
    assert res.total_parts == 10
    assert res.sheets_used == 1
    assert res.unit_cost_usd > 0.0
