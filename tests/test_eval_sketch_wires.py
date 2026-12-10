"""Tests for kenforma.export._step.eval_sketch_wires."""

from __future__ import annotations

import pytest

from kenforma.export._step.eval_sketch_wires import (
    SketchLoop2D,
    SketchPlaneFrame,
    build_occ_faces_from_loops,
    build_occ_wire_3d,
    classify_nested_loops,
)


def _rect(loop_id: str, x0: float, y0: float, x1: float, y1: float, *, cw: bool = False, closed: bool = True) -> SketchLoop2D:
    pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    if cw:
        pts = tuple(reversed(pts))
    return SketchLoop2D(loop_id=loop_id, points_mm=pts, closed=closed)


def test_loop_orientation_and_open_closure_warning() -> None:
    cw_outer = _rect("outer", 0.0, 0.0, 100.0, 50.0, cw=True, closed=False)
    assert cw_outer.is_ccw() is False

    hierarchies, warnings = classify_nested_loops([cw_outer])
    assert len(hierarchies) == 1
    assert hierarchies[0].outer.is_ccw() is True
    assert hierarchies[0].net_area_mm2 == pytest.approx(5000.0)
    assert any("auto-closed" in w for w in warnings)


def test_nested_island_hierarchy_classification() -> None:
    outer = _rect("outer", 0.0, 0.0, 100.0, 100.0)  # area 10000
    hole = _rect("hole", 10.0, 10.0, 90.0, 90.0)  # area 6400
    island = _rect("island", 30.0, 30.0, 70.0, 70.0)  # area 1600

    hierarchies, warnings = classify_nested_loops([island, hole, outer])
    assert warnings == ()
    assert len(hierarchies) == 2
    assert hierarchies[0].outer.loop_id == "outer"
    assert len(hierarchies[0].holes) == 1
    assert hierarchies[0].holes[0].loop_id == "hole"
    assert hierarchies[0].holes[0].is_ccw() is False
    assert hierarchies[0].net_area_mm2 == pytest.approx(3600.0)
    assert hierarchies[1].outer.loop_id == "island"
    assert hierarchies[1].holes == ()
    assert hierarchies[1].net_area_mm2 == pytest.approx(1600.0)


@pytest.mark.occ
def test_occ_planar_face_with_hole_and_step_export(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    outer = _rect("outer", 0.0, 0.0, 80.0, 60.0)  # 4800 mm2
    hole = _rect("hole", 20.0, 15.0, 60.0, 45.0)  # 1200 mm2
    res = build_occ_faces_from_loops([outer, hole], plane=SketchPlaneFrame.xy(5.0))
    assert res.valid is True
    assert res.n_outer_faces == 1
    assert res.n_holes == 1
    assert res.total_area_mm2 == pytest.approx(3600.0, rel=1e-4)
    assert BRepCheck_Analyzer(res.shape).IsValid()

    step_path = tmp_path / "sketch_face_hole.step"
    writer = STEPControl_Writer()
    writer.Transfer(res.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100

    wire_3d = build_occ_wire_3d([(0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.0, 10.0, 5.0)])
    assert BRepCheck_Analyzer(wire_3d).IsValid()
