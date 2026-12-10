"""Tests for kenforma.export._step.eval_body_ops."""

from __future__ import annotations

import pytest

from kenforma.export._step.eval_body_ops import (
    BodyFilterSpec,
    RigidPoseSpec,
    apply_body_filter,
    apply_occ_rigid_pose,
    apply_occ_uniform_scale,
    split_occ_body_by_plane,
    transform_point_4x4,
    validate_rigid_matrix_4x4,
)


def test_rigid_pose_matrix_and_shear_rejection() -> None:
    pose = RigidPoseSpec(tx_mm=10.0, ty_mm=20.0, tz_mm=30.0, rz_deg=90.0)
    mat = validate_rigid_matrix_4x4(pose.to_matrix_4x4())
    pt = transform_point_4x4((5.0, 0.0, 0.0), mat)
    assert pt[0] == pytest.approx(10.0, abs=1e-6)
    assert pt[1] == pytest.approx(25.0, abs=1e-6)
    assert pt[2] == pytest.approx(30.0, abs=1e-6)

    # Non-uniform scale / shear must be rejected
    scaled = ((2.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))
    with pytest.raises(ValueError, match="orthonormal"):
        validate_rigid_matrix_4x4(scaled)


def test_keep_and_delete_body_filters() -> None:
    bodies = {"Base": "s1", "Boss": "s2", "Rib": "s3"}
    kept, removed = apply_body_filter(bodies, BodyFilterSpec("keep", ("Base", "Rib")))
    assert sorted(kept) == ["Base", "Rib"]
    assert removed == ("Boss",)

    kept2, removed2 = apply_body_filter(bodies, BodyFilterSpec("delete", ("Rib",)))
    assert sorted(kept2) == ["Base", "Boss"]
    assert removed2 == ("Rib",)


@pytest.mark.occ
def test_occ_pose_scale_split_and_step_export(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    box = BRepPrimAPI_MakeBox(40.0, 20.0, 10.0).Shape()  # 8000 mm3

    posed = apply_occ_rigid_pose(box, RigidPoseSpec(tx_mm=15.0, rz_deg=45.0))
    assert posed.valid is True
    assert posed.volume_mm3 == pytest.approx(8000.0, rel=1e-4)

    scaled = apply_occ_uniform_scale(box, 2.0)
    assert scaled.valid is True
    assert scaled.volume_mm3 == pytest.approx(64000.0, rel=1e-4)

    split = split_occ_body_by_plane(box, origin_mm=(20.0, 0.0, 0.0), normal=(1.0, 0.0, 0.0))
    assert split.valid is True
    assert split.volume_mm3 == pytest.approx(4000.0, rel=1e-3)
    assert split.secondary_volume_mm3 == pytest.approx(4000.0, rel=1e-3)
    assert BRepCheck_Analyzer(split.shape).IsValid()

    step_path = tmp_path / "split_pos.step"
    writer = STEPControl_Writer()
    writer.Transfer(split.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
