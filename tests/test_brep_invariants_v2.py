"""Tests for B-Rep Invariants v2 Audit Suite (Euler-Poincare, manifoldness & tolerances)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.geometry.brep_invariants_v2 import (
    audit_brep_invariants_v2,
    compute_euler_characteristic,
    estimate_genus_from_euler,
)


def test_euler_helpers_and_zero_occ_import() -> None:
    assert compute_euler_characteristic(8, 12, 6) == 2
    assert estimate_genus_from_euler(2, 1) == 0
    assert estimate_genus_from_euler(0, 1) == 1
    with pytest.raises(ValueError):
        audit_brep_invariants_v2(None, max_tol_mm=-0.1)

    code = (
        "import sys; import kenforma.geometry.brep_invariants_v2 as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert m.compute_euler_characteristic(8, 12, 6) == 2"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_audit_box_and_open_face_invariants() -> None:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    box = BRepPrimAPI_MakeBox(20.0, 15.0, 10.0).Shape()
    rep = audit_brep_invariants_v2(box)
    assert rep.all_passed is True
    assert rep.n_vertices == 8 and rep.n_edges == 12 and rep.n_faces == 6
    assert rep.euler_characteristic == 2
    assert rep.estimated_genus == 0
    assert rep.is_manifold is True
    assert rep.is_watertight is True
    assert rep.within_tolerance_budget is True
    assert rep.volume_mm3 == pytest.approx(3000.0, rel=1e-3)
    assert '"all_passed": true' in json.dumps(rep.to_dict())

    # Open planar face is NOT watertight (4 free boundary edges)
    poly = BRepBuilderAPI_MakePolygon()
    for pt in [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]:
        poly.Add(gp_Pnt(pt[0], pt[1], 0.0))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    rep_open = audit_brep_invariants_v2(face, require_watertight=True)
    assert rep_open.is_watertight is False
    assert rep_open.free_boundary_edge_count == 4
    assert rep_open.all_passed is False
