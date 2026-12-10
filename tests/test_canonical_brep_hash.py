"""Tests for kenforma.geometry.canonical_brep_hash."""

from __future__ import annotations

import pytest

from kenforma.geometry.canonical_brep_hash import (
    EdgeInvariant,
    FaceInvariant,
    compute_canonical_brep_fingerprint,
    compute_occ_canonical_brep_hash,
)


def test_fingerprint_is_permutation_invariant() -> None:
    faces = [
        FaceInvariant("plane", 100.0, (5.0, 5.0, 0.0), (0.0, 0.0, -1.0), 4),
        FaceInvariant("plane", 100.0, (5.0, 5.0, 10.0), (0.0, 0.0, 1.0), 4),
        FaceInvariant("cylinder", 314.159, (5.0, 5.0, 5.0), (0.0, 0.0, 1.0), 2),
    ]
    edges = [
        EdgeInvariant("line", 10.0, (0.0, 5.0, 0.0)),
        EdgeInvariant("circle", 31.416, (5.0, 5.0, 10.0)),
    ]

    fp1 = compute_canonical_brep_fingerprint(
        faces, edges, n_vertices=8, volume_mm3=1000.0, surface_area_mm2=514.159
    )
    fp2 = compute_canonical_brep_fingerprint(
        list(reversed(faces)),
        list(reversed(edges)),
        n_vertices=8,
        volume_mm3=1000.0,
        surface_area_mm2=514.159,
    )
    assert fp1.canonical_sha256 == fp2.canonical_sha256
    assert fp1.face_bag_sha256 == fp2.face_bag_sha256
    assert fp1.edge_bag_sha256 == fp2.edge_bag_sha256

    # Changing volume must change canonical_sha256
    fp3 = compute_canonical_brep_fingerprint(
        faces, edges, n_vertices=8, volume_mm3=1005.0, surface_area_mm2=514.159
    )
    assert fp3.canonical_sha256 != fp1.canonical_sha256


@pytest.mark.occ
def test_occ_canonical_hash_order_invariance_and_step(tmp_path) -> None:
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt

    b1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 15.0, 10.0).Shape()
    b2 = BRepPrimAPI_MakeBox(gp_Pnt(40.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()

    # Compound A: b1 then b2; Compound B: b2 then b1
    c_ab = TopoDS_Compound()
    builder_ab = BRep_Builder()
    builder_ab.MakeCompound(c_ab)
    builder_ab.Add(c_ab, b1)
    builder_ab.Add(c_ab, b2)

    c_ba = TopoDS_Compound()
    builder_ba = BRep_Builder()
    builder_ba.MakeCompound(c_ba)
    builder_ba.Add(c_ba, b2)
    builder_ba.Add(c_ba, b1)

    h_ab = compute_occ_canonical_brep_hash(c_ab)
    h_ba = compute_occ_canonical_brep_hash(c_ba)
    assert h_ab.canonical_sha256 == h_ba.canonical_sha256
    assert h_ab.n_faces == 12
    assert h_ab.volume_mm3 == pytest.approx(4000.0, rel=1e-4)
    assert BRepCheck_Analyzer(c_ab).IsValid()

    step_path = tmp_path / "canonical_compound.step"
    writer = STEPControl_Writer()
    writer.Transfer(c_ab, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
