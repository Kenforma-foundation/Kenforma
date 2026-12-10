"""Tests for Live OCC B-Rep AM Build-Orientation Optimizer."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.coupled_am_orient_brep import (
    AMOrientationSpec,
    ExtractedFacePatch,
    optimize_am_orientation_from_patches,
    optimize_brep_am_orientation,
)


def test_pure_am_orientation_and_zero_occ_import_hygiene():
    patches = (
        ExtractedFacePatch((0.0, 0.0, -1.0), (20.0, 20.0, 0.0), 1600.0),
        ExtractedFacePatch((0.0, 0.0, 1.0), (20.0, 20.0, 10.0), 1600.0),
        ExtractedFacePatch((1.0, 0.0, 0.0), (40.0, 20.0, 5.0), 400.0),
        ExtractedFacePatch((-1.0, 0.0, 0.0), (0.0, 20.0, 5.0), 400.0),
        ExtractedFacePatch((0.0, 1.0, 0.0), (20.0, 40.0, 5.0), 400.0),
        ExtractedFacePatch((0.0, -1.0, 0.0), (20.0, 0.0, 5.0), 400.0),
    )
    res = optimize_am_orientation_from_patches(patches)
    assert res.best_label in ('+Z', '-Z')
    assert res.best_overhang_area_mm2 == pytest.approx(0.0)
    assert len(res.candidates) == 6
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='critical_overhang_deg'):
        AMOrientationSpec(critical_overhang_deg=5.0)

    code = (
        'import sys, kenforma.additive.coupled_am_orient_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_t_bracket_flips_inverted_overhang_to_zero_support():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # Inverted T-bracket: narrow stem at z=0..20, wide flange at z=20..26 -> +Z has huge overhang, -Z has zero!
    stem = BRepPrimAPI_MakeBox(gp_Pnt(15.0, 0.0, 0.0), 10.0, 30.0, 20.0).Shape()
    flange = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 20.0), 40.0, 30.0, 6.0).Shape()
    t_bracket = BRepAlgoAPI_Fuse(stem, flange).Shape()

    res = optimize_brep_am_orientation(t_bracket)
    by_lbl = {c.label: c for c in res.candidates}
    assert by_lbl['+Z'].overhang_area_mm2 > 500.0
    assert by_lbl['-Z'].overhang_area_mm2 == pytest.approx(0.0)
    assert res.best_overhang_area_mm2 == pytest.approx(0.0)
