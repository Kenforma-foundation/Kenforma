"""Tests for kenforma.geometry.sliver_face_cleaner."""

from __future__ import annotations

import pytest

from kenforma.geometry.sliver_face_cleaner import (
    EdgeMetricSample,
    FaceMetricSample,
    audit_and_clean_occ_slivers,
    detect_sliver_anomalies,
)


def test_detect_micro_edges_and_sliver_faces() -> None:
    faces = [
        FaceMetricSample(1, area_mm2=400.0, perimeter_mm=80.0),  # aspect = 1.0 (clean)
        FaceMetricSample(2, area_mm2=1.0, perimeter_mm=40.0),  # aspect = 100.0 (sliver)
        FaceMetricSample(3, area_mm2=0.01, perimeter_mm=0.4),  # tiny area (sliver)
    ]
    edges = [
        EdgeMetricSample(1, length_mm=20.0),
        EdgeMetricSample(2, length_mm=0.01),  # micro-edge
    ]
    rep = detect_sliver_anomalies(faces, edges, min_edge_mm=0.05, min_face_area_mm2=0.05, max_aspect_ratio=25.0)
    assert rep.is_clean is False
    assert rep.micro_edge_indices == (2,)
    assert rep.sliver_face_indices == (2, 3)


@pytest.mark.occ
def test_occ_sliver_cleaner_preserves_volume_and_step_export(tmp_path) -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.gp import gp_Pnt

    # Two fused boxes offset by 0.02 mm create a sliver step face
    b1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 30.0, 20.0).Shape()
    b2 = BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.02, 0.0), 20.0, 30.0, 20.0).Shape()
    fused = BRepAlgoAPI_Fuse(b1, b2).Shape()

    res = audit_and_clean_occ_slivers(fused, min_edge_mm=0.05, max_tol_mm=0.1)
    assert res.before_audit.is_clean is False
    assert res.is_valid_brep is True
    assert res.volume_preserved is True
    assert BRepCheck_Analyzer(res.shape).IsValid()

    step_path = tmp_path / "cleaned_solid.step"
    writer = STEPControl_Writer()
    writer.Transfer(res.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
