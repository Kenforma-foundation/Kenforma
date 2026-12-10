"""Tests for Live OCC B-Rep Auto-Drawing Sheet Composer."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from kenforma.drawing.coupled_auto_sheet import (
    AutoSheetSpec,
    choose_optimal_scale,
    compose_auto_drawing_sheet,
)


def test_scale_selection_validation_and_zero_occ_import_hygiene():
    lbl_small, fac_small = choose_optimal_scale(20.0, 15.0, 10.0)
    lbl_large, fac_large = choose_optimal_scale(400.0, 300.0, 200.0)
    assert fac_small > fac_large
    assert ':' in lbl_small and ':' in lbl_large

    with pytest.raises(ValueError, match='Sheet dimensions'):
        AutoSheetSpec(sheet_width_mm=50.0)

    code = (
        'import sys, kenforma.drawing.coupled_auto_sheet; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_compose_auto_drawing_sheet_generates_valid_4view_svg(tmp_path: Path):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    block = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 60.0, 40.0, 20.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(30.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 24.0).Shape()
    part = BRepAlgoAPI_Cut(block, hole).Shape()

    svg_path = tmp_path / 'auto_sheet.svg'
    res = compose_auto_drawing_sheet(part, AutoSheetSpec(part_number='KF-9001'), out_svg_path=svg_path)
    assert res.solid_count == 1
    assert len(res.views) == 4
    assert all(v.edge_count > 0 for v in res.views)
    assert res.mass_kg > 0.0
    assert json.dumps(res.to_dict())

    root = ET.fromstring(svg_path.read_text(encoding='utf-8'))
    assert root.tag.endswith('svg')
    assert 'KF-9001' in res.svg_content
