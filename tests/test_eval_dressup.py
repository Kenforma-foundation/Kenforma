"""Tests for modular OCC dress-up evaluators (fillet, variable fillet, chamfer, shell, draft)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.export._step.eval_dressup import (
    eval_chamfer_edges,
    eval_draft_faces,
    eval_fillet_edges,
    eval_shell_solid,
    eval_thicken_face,
    eval_variable_fillet_edge,
)


def test_dressup_validation_and_zero_occ_import() -> None:
    with pytest.raises(ValueError):
        eval_fillet_edges(None, -1.0)
    with pytest.raises(ValueError):
        eval_chamfer_edges(None, 0.0)
    with pytest.raises(ValueError):
        eval_shell_solid(None, 2.0, [])

    code = (
        "import sys; import kenforma.export._step.eval_dressup as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'eval_fillet_edges')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_fillet_variable_chamfer_shell_draft_and_thicken() -> None:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 30.0, 30.0, 20.0).Shape()

    fil = eval_fillet_edges(box, 2.0, edge_indices=[0, 1])
    assert fil.is_valid and fil.volume_mm3 < 18_000.0
    assert '"op_kind": "fillet"' in json.dumps(fil.to_dict())

    vfil = eval_variable_fillet_edge(box, 0, 1.5, 4.0)
    assert vfil.is_valid and vfil.volume_mm3 < 18_000.0

    chm = eval_chamfer_edges(box, 1.5, edge_indices=[0, 1])
    assert chm.is_valid and chm.volume_mm3 < 18_000.0

    shl = eval_shell_solid(box, 2.0, removed_face_indices=[5])
    assert shl.is_valid and shl.volume_mm3 < 10_000.0

    drf = eval_draft_faces(box, 3.0, face_indices=[0, 1])
    assert drf.is_valid and drf.applied_count == 2

    poly = BRepBuilderAPI_MakePolygon()
    for pt in [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]:
        poly.Add(gp_Pnt(pt[0], pt[1], 0.0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    thk = eval_thicken_face(face, 3.0)
    assert thk.is_valid and thk.volume_mm3 == pytest.approx(300.0, rel=1e-3)
