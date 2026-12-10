"""Tests for kenforma.geometry.watertight_stitcher."""

from __future__ import annotations

import pytest

from kenforma.geometry.watertight_stitcher import (
    FaceLoop3D,
    analyze_shell_watertightness,
    stitch_occ_faces_to_solid,
)


def _cube_face_loops(size: float = 10.0) -> list[FaceLoop3D]:
    s = size
    return [
        FaceLoop3D("bottom", ((0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0))),
        FaceLoop3D("top", ((0, 0, s), (s, 0, s), (s, s, s), (0, s, s))),
        FaceLoop3D("front", ((0, 0, 0), (s, 0, 0), (s, 0, s), (0, 0, s))),
        FaceLoop3D("back", ((0, s, 0), (s, s, 0), (s, s, s), (0, s, s))),
        FaceLoop3D("left", ((0, 0, 0), (0, s, 0), (0, s, s), (0, 0, s))),
        FaceLoop3D("right", ((s, 0, 0), (s, s, 0), (s, s, s), (s, 0, s))),
    ]


def test_pure_python_watertight_and_open_shell_audit() -> None:
    closed_rep = analyze_shell_watertightness(_cube_face_loops(10.0))
    assert closed_rep.is_watertight is True
    assert closed_rep.n_manifold_edges == 12
    assert closed_rep.n_naked_edges == 0

    open_rep = analyze_shell_watertightness(_cube_face_loops(10.0)[:-1])
    assert open_rep.is_watertight is False
    assert open_rep.n_naked_edges == 4


@pytest.mark.occ
def test_occ_stitch_exploded_box_faces_to_valid_solid_and_step(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    box = BRepPrimAPI_MakeBox(30.0, 20.0, 10.0).Shape()  # 6000 mm3
    faces = []
    exp = TopExp_Explorer(box, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()
    assert len(faces) == 6

    res = stitch_occ_faces_to_solid(faces, sew_tol_mm=1e-2, unify_normals=True)
    assert res.success is True
    assert res.is_valid_brep is True
    assert res.is_closed_solid is True
    assert res.n_free_edges == 0
    assert res.volume_mm3 == pytest.approx(6000.0, rel=1e-4)
    assert BRepCheck_Analyzer(res.shape).IsValid()

    step_path = tmp_path / "stitched_solid.step"
    writer = STEPControl_Writer()
    writer.Transfer(res.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
