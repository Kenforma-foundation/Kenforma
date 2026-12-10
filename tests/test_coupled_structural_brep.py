"""Tests for Live OCC B-Rep Structural FEA Bridge."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.coupled_structural_brep import (
    ExtractedSectionProps,
    StructuralLoadSpec,
    analyze_brep_structural,
    compute_fillet_kt,
    solve_coupled_structural,
)


def test_pure_structural_solve_and_zero_occ_import_hygiene():
    assert compute_fillet_kt(1.0, 20.0) > compute_fillet_kt(5.0, 20.0) > 1.0
    sec = ExtractedSectionProps(
        span_mm=150.0, width_mm=30.0, height_mm=20.0, area_mm2=600.0,
        i_xx_mm4=20000.0, i_yy_mm4=45000.0, j_torsion_mm4=45000.0,
        min_fillet_radius_mm=3.0, kt_bending=1.45, volume_mm3=90000.0,
    )
    res = solve_coupled_structural(sec, StructuralLoadSpec(material='steel_4140', tip_bending_force_n=1000.0))
    assert res.passes_structural_gate is True
    assert res.yield_sf > 1.5
    assert res.buckling_sf > 1.5
    assert res.tip_deflection_mm > 0.0
    assert json.dumps(res.to_dict())

    with pytest.raises(KeyError, match='Unknown material'):
        StructuralLoadSpec(material='wood')

    code = (
        'import sys, kenforma.fem.coupled_structural_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_beam_stiffness_scales_with_depth():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    thin_beam = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 160.0, 25.0, 10.0).Shape()
    deep_beam = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 160.0, 25.0, 20.0).Shape()
    loads = StructuralLoadSpec(material='aluminum_6061', tip_bending_force_n=800.0, applied_torque_nm=15.0)

    r_thin = analyze_brep_structural(thin_beam, loads)
    r_deep = analyze_brep_structural(deep_beam, loads)
    assert r_deep.section.i_xx_mm4 > 6.0 * r_thin.section.i_xx_mm4
    assert r_deep.tip_deflection_mm < 0.2 * r_thin.tip_deflection_mm
    assert r_deep.yield_sf > r_thin.yield_sf
