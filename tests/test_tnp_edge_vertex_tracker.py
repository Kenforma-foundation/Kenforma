"""Tests for kenforma.geometry.tnp_edge_vertex_tracker."""

from __future__ import annotations

import pytest

from kenforma.geometry.tnp_edge_vertex_tracker import (
    EdgeAdjacencyKey,
    HistoryDelta,
    TnpEdgeVertexTracker,
    TrackedEdge,
    TrackedVertex,
    VertexAdjacencyKey,
    extract_occ_edge_vertex_snapshot,
)


def test_layer1_history_key_survival_across_face_split() -> None:
    tracker = TnpEdgeVertexTracker()
    e0 = TrackedEdge(
        edge_id="Box.edge_top_front",
        key=EdgeAdjacencyKey("Box.top", "Box.front", 0),
        midpoint_mm=(20.0, 0.0, 10.0),
        length_mm=40.0,
    )
    v0 = TrackedVertex(
        vertex_id="Box.vtx_0",
        key=VertexAdjacencyKey(("Box.top", "Box.front", "Box.left"), 0),
        point_mm=(0.0, 0.0, 10.0),
    )
    tracker.register_edges([e0])
    tracker.register_vertices([v0])

    # Simulate a boolean/cut splitting Box.top -> Box.top#1 and Box.top#2
    tracker.apply_history_delta(
        HistoryDelta(
            feature_name="SlotCut",
            modified_faces={"Box.top": ("Box.top#1", "Box.top#2")},
        )
    )

    new_edge = TrackedEdge(
        edge_id="New.edge_0",
        key=EdgeAdjacencyKey("Box.front", "Box.top#1", 0),
        midpoint_mm=(10.0, 0.0, 10.0),
        length_mm=20.0,
    )
    res_e = tracker.resolve_edge("Box.edge_top_front", [new_edge])
    assert res_e.tier == "HISTORY_KEY"
    assert res_e.matched_ids == ("New.edge_0",)
    assert res_e.confidence == pytest.approx(1.0)

    new_vtx = TrackedVertex(
        vertex_id="New.vtx_0",
        key=VertexAdjacencyKey(("Box.top#1", "Box.front", "Box.left"), 0),
        point_mm=(0.0, 0.0, 10.0),
    )
    res_v = tracker.resolve_vertex("Box.vtx_0", [new_vtx])
    assert res_v.tier == "HISTORY_KEY"
    assert res_v.matched_ids == ("New.vtx_0",)


def test_layer2_geometric_fallback_when_face_deleted() -> None:
    tracker = TnpEdgeVertexTracker()
    e0 = TrackedEdge(
        edge_id="Rib.edge_0",
        key=EdgeAdjacencyKey("Rib.top", "Rib.side_0", 0),
        midpoint_mm=(15.0, 5.0, 8.0),
        length_mm=30.0,
    )
    tracker.register_edges([e0])
    tracker.apply_history_delta(
        HistoryDelta(feature_name="Rebuild", deleted_faces=("Rib.top",))
    )

    cand = TrackedEdge(
        edge_id="Rebuilt.E4",
        key=EdgeAdjacencyKey("Rebuilt.F1", "Rebuilt.F2", 0),
        midpoint_mm=(15.2, 5.0, 8.1),
        length_mm=29.5,
    )
    res = tracker.resolve_edge("Rib.edge_0", [cand], pos_tol_mm=2.0)
    assert res.tier == "GEOMETRIC_FALLBACK"
    assert res.matched_ids == ("Rebuilt.E4",)
    assert res.confidence >= 0.5

    far = TrackedEdge(
        edge_id="Far.E9",
        key=EdgeAdjacencyKey("F8", "F9", 0),
        midpoint_mm=(90.0, 90.0, 90.0),
        length_mm=30.0,
    )
    res_miss = tracker.resolve_edge("Rib.edge_0", [far], pos_tol_mm=2.0)
    assert res_miss.tier == "UNRESOLVED"
    assert res_miss.matched_ids == ()


@pytest.mark.occ
def test_occ_box_fillet_edge_tracking_and_step_export(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    box = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    edges_before, verts_before = extract_occ_edge_vertex_snapshot(box)
    assert len(edges_before) == 12
    assert len(verts_before) == 8

    tracker = TnpEdgeVertexTracker()
    tracker.register_edges(edges_before)
    tracker.register_vertices(verts_before)

    # Fillet one edge of the box
    fillet = BRepFilletAPI_MakeFillet(box)
    exp = TopExp_Explorer(box, TopAbs_EDGE)
    first_edge = topods.Edge(exp.Current())
    fillet.Add(2.0, first_edge)
    fillet.Build()
    assert fillet.IsDone()
    filleted = fillet.Shape()
    assert BRepCheck_Analyzer(filleted).IsValid()

    edges_after, _ = extract_occ_edge_vertex_snapshot(filleted)
    assert len(edges_after) > 12

    # Opposite untouched edges should resolve cleanly
    resolved = sum(
        1
        for e in edges_before
        if tracker.resolve_edge(e.edge_id, edges_after).tier != "UNRESOLVED"
    )
    assert resolved >= 8

    step_path = tmp_path / "tracked_fillet_box.step"
    writer = STEPControl_Writer()
    writer.Transfer(filleted, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
