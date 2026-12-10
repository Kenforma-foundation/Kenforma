"""Tests for Live OCC B-Rep Buckling Engine (Euler/Johnson & NASA SP-8007)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.coupled_buckling_brep import (
    BucklingSpec,
    ExtractedBucklingGeometry,
    analyze_brep_buckling,
    nasa_sp8007_knockdown,
    solve_coupled_buckling,
)


def test_pure_buckling_sp8007_and_zero_occ_import_hygiene():
    assert 0.2 < nasa_sp8007_knockdown(100.0) < nasa_sp8007_knockdown(20.0) < 1.0
    shell = ExtractedBucklingGeometry('cylindrical_shell', 400.0, 50.0, 2.0, 615.75, 740_000.0, 34.67)
    res = solve_coupled_buckling(shell, BucklingSpec(applied_axial_load_n=40_000.0))
    assert res.governing_critical_load_n > 40_000.0
    assert res.passes_buckling_gate is True
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='applied_axial_load_n'):
        BucklingSpec(applied_axial_load_n=0.0)

    code = (
        'import sys, kenforma.fem.coupled_buckling_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_thin_cylindrical_shell_vs_thick_tube_buckling():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    def make_tube(r_out: float, r_in: float, h: float):
        o = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), r_out, h).Shape()
        i = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), r_in, h + 4.0).Shape()
        return BRepAlgoAPI_Cut(o, i).Shape()

    thin = make_tube(50.0, 48.5, 300.0)
    thick = make_tube(50.0, 45.0, 300.0)

    r_thin = analyze_brep_buckling(thin, BucklingSpec(applied_axial_load_n=20_000.0))
    r_thick = analyze_brep_buckling(thick, BucklingSpec(applied_axial_load_n=20_000.0))
    assert r_thin.geometry.geometry_kind == 'cylindrical_shell'
    assert r_thick.governing_critical_load_n > 3.0 * r_thin.governing_critical_load_n
