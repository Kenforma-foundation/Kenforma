"""Tests for kenforma.export._step.eval_datum_refs."""

from __future__ import annotations

import pytest

from kenforma.export._step.eval_datum_refs import (
    DatumPlaneSpec,
    axis_from_two_points,
    build_coordinate_system,
    build_occ_datum_plane_face,
    build_occ_projected_wire_on_plane,
    intersect_plane_with_axis,
    offset_datum_plane,
    plane_from_three_points,
    project_points_onto_plane,
    split_polyline_by_plane,
)


def test_datum_plane_axis_csys_and_projection() -> None:
    p_xy = plane_from_three_points("XY", (0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0))
    p_top = offset_datum_plane(p_xy, "Top25", 25.0)
    axis = axis_from_two_points("Z", (5.0, 7.0, 0.0), (5.0, 7.0, 100.0))
    hit = intersect_plane_with_axis(p_top, axis)
    assert hit == pytest.approx((5.0, 7.0, 25.0))

    csys = build_coordinate_system("CS1", (10.0, 20.0, 30.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0))
    w = csys.local_to_world((4.0, 2.0, 1.0))
    assert csys.world_to_local(w) == pytest.approx((4.0, 2.0, 1.0))

    proj = project_points_onto_plane([(0.0, 0.0, 50.0), (30.0, 40.0, 10.0)], p_top)
    assert proj[0] == pytest.approx((0.0, 0.0, 25.0))
    assert proj[1] == pytest.approx((30.0, 40.0, 25.0))

    pos, neg = split_polyline_by_plane([(0.0, 0.0, 0.0), (0.0, 0.0, 50.0)], p_top)
    assert pos[0] == pytest.approx((0.0, 0.0, 25.0))
    assert neg[-1] == pytest.approx((0.0, 0.0, 25.0))


@pytest.mark.occ
def test_occ_datum_plane_and_projected_wire_step(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    pln = DatumPlaneSpec("P1", (0.0, 0.0, 10.0), (0.0, 0.0, 1.0))
    res_face = build_occ_datum_plane_face(pln, half_size_mm=20.0)
    assert res_face.valid is True
    assert res_face.length_or_area == pytest.approx(1600.0, rel=1e-4)

    res_wire = build_occ_projected_wire_on_plane(
        [(0.0, 0.0, 30.0), (30.0, 0.0, 40.0), (30.0, 40.0, 20.0)],
        pln,
    )
    assert res_wire.valid is True
    assert res_wire.length_or_area == pytest.approx(70.0, rel=1e-4)
    assert BRepCheck_Analyzer(res_face.shape).IsValid()

    step_path = tmp_path / "datum_plane.step"
    writer = STEPControl_Writer()
    writer.Transfer(res_face.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
