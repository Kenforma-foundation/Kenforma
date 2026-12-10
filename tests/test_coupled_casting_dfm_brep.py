"""Tests for Live OCC B-Rep Casting & Mold Solidification Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.mold.coupled_casting_dfm_brep import (
    CastingDFMSpec,
    ExtractedCastingGeometry,
    analyze_brep_casting_dfm,
    solve_casting_dfm,
)


def test_pure_casting_chvorinov_and_zero_occ_import_hygiene():
    geom = ExtractedCastingGeometry(
        volume_mm3=250_000.0,
        surface_area_mm2=42_000.0,
        bbox_mm=(120.0, 80.0, 30.0),
        low_draft_faces=0,
        undercut_faces=0,
    )
    res = solve_casting_dfm(geom, CastingDFMSpec(alloy='aluminum_a356'))
    assert res.casting_modulus_cm > 0.0
    assert res.solidification_time_s > 0.0
    assert res.recommended_riser_dia_mm > 0.0
    assert 0.0 < res.casting_yield_pct < 100.0
    assert res.passes_draft_check is True
    assert json.dumps(res.to_dict())

    with pytest.raises(KeyError, match='Unknown alloy'):
        CastingDFMSpec(alloy='brass_999')

    code = (
        'import sys, kenforma.mold.coupled_casting_dfm_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_chunky_cube_solidifies_slower_than_thin_plate():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # Same volume (~64,000 mm3): 40x40x40 cube vs 80x80x10 plate
    cube = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 40.0, 40.0).Shape()
    plate = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 80.0, 80.0, 10.0).Shape()

    r_cube = analyze_brep_casting_dfm(cube, CastingDFMSpec(alloy='aluminum_a356'))
    r_plate = analyze_brep_casting_dfm(plate, CastingDFMSpec(alloy='aluminum_a356'))

    assert r_cube.casting_modulus_cm > r_plate.casting_modulus_cm
    assert r_cube.solidification_time_s > r_plate.solidification_time_s
    assert r_cube.geometry.low_draft_faces == 4
    assert r_cube.passes_draft_check is False
