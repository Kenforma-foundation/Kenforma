"""Tests for Variable Setback Fillet, Offset-Face Chamfer, Surface Untrim & Developable Flatten."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.advanced_fillet_surface import (
    VariableFilletStation,
    build_offset_face_chamfer,
    build_variable_setback_fillet,
    export_advanced_fillet_step,
    flatten_developable_surface,
    untrim_face,
)


def test_validation_and_zero_occ_import_hygiene():
    with pytest.raises(ValueError, match='Station u'):
        VariableFilletStation(u=1.5, radius_mm=2.0)
    with pytest.raises(ValueError, match='radius_mm'):
        VariableFilletStation(u=0.5, radius_mm=0.0)
    with pytest.raises(ValueError, match='at least 2 stations'):
        build_variable_setback_fillet(None, None, [VariableFilletStation(0.0, 2.0)])
    with pytest.raises(ValueError, match='Chamfer distances'):
        build_offset_face_chamfer(None, None, None, -1.0, 2.0)

    code = (
        'import sys, kenforma.features.advanced_fillet_surface; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_variable_fillet_offset_chamfer_untrim_and_developable_flatten(tmp_path: Path):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.gp import gp_Ax2, gp_Ax3, gp_Dir, gp_Pnt
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 30.0, 20.0).Shape()
    exp_e = TopExp_Explorer(box, TopAbs_EDGE)
    first_edge = topods.Edge(exp_e.Current())
    exp_f = TopExp_Explorer(box, TopAbs_FACE)
    first_face = topods.Face(exp_f.Current())

    # 1. Multi-station variable fillet
    stations = (
        VariableFilletStation(0.0, 1.5),
        VariableFilletStation(0.5, 4.0),
        VariableFilletStation(1.0, 2.0),
    )
    vf = build_variable_setback_fillet(box, first_edge, stations)
    assert vf.is_valid is True
    assert vf.volume_after_mm3 < vf.volume_before_mm3
    assert vf.stations_applied == 3
    assert json.dumps(vf.to_dict())
    step_path = export_advanced_fillet_step(vf, tmp_path / 'var_fillet.step')
    assert 'ISO-10303-21' in step_path.read_text(encoding='utf-8', errors='ignore')

    # 2. Asymmetric offset-face chamfer
    ch = build_offset_face_chamfer(box, first_edge, first_face, 2.0, 4.5)
    assert ch.is_valid is True
    assert ch.volume_after_mm3 < ch.volume_before_mm3

    # 3. Surface untrim on a perforated planar face
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 15.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 5.0, 24.0).Shape()
    plate_with_hole = BRepAlgoAPI_Cut(box, hole).Shape()
    # Find the top planar face (z=20) which now has an inner hole trim
    top_face = None
    fexp = TopExp_Explorer(plate_with_hole, TopAbs_FACE)
    while fexp.More():
        f = topods.Face(fexp.Current())
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Plane
        surf = BRepAdaptor_Surface(f)
        if surf.GetType() == GeomAbs_Plane and abs(surf.Plane().Location().Z() - 20.0) < 1e-3:
            top_face = f
            break
        fexp.Next()
    assert top_face is not None
    ut = untrim_face(top_face)
    assert ut.is_valid is True
    assert ut.untrimmed_area_mm2 > ut.trimmed_area_mm2
    assert ut.area_recovery_ratio > 1.05

    # 4. Developable cylindrical surface flatten
    cyl_surf = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 25.0)
    cyl_face = BRepBuilderAPI_MakeFace(cyl_surf, 0.0, math.pi / 2.0, 0.0, 50.0, 1e-6).Face()
    flat = flatten_developable_surface(cyl_face)
    assert flat.is_developable is True
    assert flat.surface_kind == 'cylinder'
    assert flat.area_error_pct < 0.1
    assert json.dumps(flat.to_dict())
