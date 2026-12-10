"""Tests for kenforma.sketch.constraint_graph_decomp."""

from __future__ import annotations

import pytest

from kenforma.sketch.constraint_graph_decomp import (
    SketchConstraintEdge,
    SketchEntityNode,
    decompose_constraint_graph,
)


def test_truss_triangle_chain_decomposes_to_single_rigid_cluster() -> None:
    # 4-point triangulated quad (P0-P1-P2 triangle + P1-P2-P3 triangle)
    entities = [
        SketchEntityNode("P0", grounded=True),
        SketchEntityNode("P1"),
        SketchEntityNode("P2"),
        SketchEntityNode("P3"),
    ]
    constraints = [
        SketchConstraintEdge("d01", "P0", "P1", 1),
        SketchConstraintEdge("d12", "P1", "P2", 1),
        SketchConstraintEdge("d20", "P2", "P0", 1),
        SketchConstraintEdge("d13", "P1", "P3", 1),
        SketchConstraintEdge("d23", "P2", "P3", 1),
    ]
    rep = decompose_constraint_graph(entities, constraints)
    assert rep.fully_decomposed is True
    assert len(rep.final_clusters) == 1
    assert rep.final_clusters[0].members == ("P0", "P1", "P2", "P3")
    assert rep.final_clusters[0].grounded is True
    assert any(s.action == "MERGE_TRIANGLE" for s in rep.plan_steps)


def test_underconstrained_open_quad_falls_back_to_global() -> None:
    # 4-bar linkage without diagonal is underconstrained -> cannot merge to 1 cluster
    entities = [SketchEntityNode(f"P{i}") for i in range(4)]
    constraints = [
        SketchConstraintEdge("d01", "P0", "P1", 1),
        SketchConstraintEdge("d12", "P1", "P2", 1),
        SketchConstraintEdge("d23", "P2", "P3", 1),
        SketchConstraintEdge("d30", "P3", "P0", 1),
    ]
    rep = decompose_constraint_graph(entities, constraints)
    assert rep.fully_decomposed is False
    assert len(rep.final_clusters) > 1
    assert rep.plan_steps[-1].action == "GLOBAL_FALLBACK"

    with pytest.raises(KeyError):
        decompose_constraint_graph(entities, [SketchConstraintEdge("bad", "P0", "NOPE", 1)])
