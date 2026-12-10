"""Tests for topological & geometric B-Rep semantic diff & PMI impact analysis."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.geometry.brep_semantic_diff import diff_face_signature_sets, diff_occ_shapes
from kenforma.geometry.tnp_unified_graph import FaceGeomSignature


def test_face_signature_diff_and_zero_occ_import() -> None:
    rev_a = {
        "Pad.top": FaceGeomSignature(1000.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0), "plane"),
        "Pad.bot": FaceGeomSignature(1000.0, (20.0, 20.0, 0.0), (0.0, 0.0, -1.0), "plane"),
    }
    rev_b = {
        "Pad.top": FaceGeomSignature(920.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0), "plane"),
        "Pad.bot": FaceGeomSignature(1000.0, (20.0, 20.0, 0.0), (0.0, 0.0, -1.0), "plane"),
        "Hole.wall": FaceGeomSignature(314.16, (20.0, 20.0, 5.0), (1.0, 0.0, 0.0), "cylinder"),
    }
    diff = diff_face_signature_sets(
        rev_a, rev_b, volume_a_mm3=10_000.0, volume_b_mm3=9_200.0, pmi_bound_face_ids=("Pad.top",)
    )
    assert diff.unchanged_count == 1
    assert diff.modified_count == 1
    assert diff.added_count == 1
    assert diff.removed_count == 0
    assert diff.impacted_pmi_face_ids == ("Pad.top",)
    assert diff.delta_volume_pct == pytest.approx(-8.0)
    assert '"added_count": 1' in json.dumps(diff.to_dict())

    code = (
        "import sys; import kenforma.geometry.brep_semantic_diff as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'diff_occ_shapes')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_diff_occ_shapes_detects_added_hole_and_volume_drop() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    rev_a = BRepPrimAPI_MakeBox(40.0, 40.0, 10.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 5.0, 14.0).Shape()
    rev_b = BRepAlgoAPI_Cut(rev_a, hole).Shape()

    same = diff_occ_shapes(rev_a, rev_a)
    assert same.is_geometrically_identical is True

    diff = diff_occ_shapes(rev_a, rev_b)
    assert diff.is_geometrically_identical is False
    assert diff.added_count >= 1
    assert diff.delta_volume_mm3 < -700.0
