"""Integration tests for Wave 2 occ_attrs monolith burn-down and TNP/dim/clip wiring."""

from __future__ import annotations

import pytest

from kenforma.drawing.binding import occ_attrs
from kenforma.drawing.binding.dim_associativity_engine import (
    AssociativeDimension,
    DrawingEntitySnapshot,
)
from kenforma.drawing.binding.view_clip_engine import ProjectedSegment2D


def test_extracted_occ_attrs_symbols_remain_reexported() -> None:
    expected = (
        "elliptic_cone_attrs",
        "elliptic_cylinder_attrs",
        "hyperbolic_cylinder_attrs",
        "parabolic_cylinder_attrs",
        "hyperbolic_cone_attrs",
        "parabolic_cone_attrs",
        "seam_split_groups",
        "_surface_identity_key",
    )
    for sym in expected:
        assert hasattr(occ_attrs, sym), f"Missing re-exported symbol {sym}"
        assert callable(getattr(occ_attrs, sym))


def test_wired_tnp_binding_v2_dim_associativity_and_view_clip() -> None:
    # 1. tnp_binding_v2 wiring
    binder = occ_attrs.build_tnp_drawing_binder("DWG-W2-001")
    eid = occ_attrs.make_tnp_entity_id("front", "Pad.top", "edge", ordinal=0)
    assert binder.drawing_id == "DWG-W2-001"
    assert "front" in eid and "Pad.top" in eid

    # 2. dim_associativity_engine wiring (Rev A -> Rev B survival)
    rep = occ_attrs.reattach_drawing_dimensions(
        [AssociativeDimension("D_H", "linear", ("Base.bot", "Base.top"), 10.0)],
        [
            DrawingEntitySnapshot("Base.bot", "plane", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            DrawingEntitySnapshot("Base.top", "plane", (0.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
        ],
        [
            DrawingEntitySnapshot("Base.bot", "plane", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            DrawingEntitySnapshot("Base.top#a", "plane", (0.0, 0.0, 14.0), (0.0, 0.0, 1.0)),
        ],
        lineage_map={"Base.top": ("Base.top#a",)},
    )
    assert rep.all_survived is True
    assert rep.outcomes[0].new_value == pytest.approx(14.0)

    # 3. view_clip_engine wiring (rect, circle, broken_x) preserving TNP IDs
    segs = [ProjectedSegment2D(eid, (0.0, 10.0), (200.0, 10.0))]
    rect_res = occ_attrs.clip_drawing_view_segments(
        segs, mode="rect", rect_bounds_mm=(20.0, -20.0, 120.0, 20.0)
    )
    assert rect_res.preserved_entity_ids == (eid,)
    assert rect_res.segments[0].length_mm == pytest.approx(100.0)

    circ_res = occ_attrs.clip_drawing_view_segments(
        segs, mode="circle", circle_center_mm=(100.0, 10.0), circle_radius_mm=15.0
    )
    assert circ_res.preserved_entity_ids == (eid,)
    assert circ_res.segments[0].length_mm == pytest.approx(30.0)

    brk_res = occ_attrs.clip_drawing_view_segments(
        segs, mode="broken_x", cut_x_range_mm=(50.0, 150.0), residual_gap_mm=10.0
    )
    assert brk_res.output_count == 2
    assert brk_res.preserved_entity_ids == (eid,)


@pytest.mark.occ
def test_occ_face_attrs_and_seam_split_groups_after_extraction() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    cyl = BRepPrimAPI_MakeCylinder(12.0, 30.0).Shape()
    faces = []
    exp = TopExp_Explorer(cyl, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()

    groups = occ_attrs.seam_split_groups(faces)
    assert isinstance(groups, list)

    cyl_attrs = [occ_attrs.occ_face_attrs(f) for f in faces]
    keys = [occ_attrs._surface_identity_key(a) for a in cyl_attrs]
    assert any(k is not None for k in keys)
