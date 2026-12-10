"""Tests for kenforma.assembly.mate_graph_analyzer."""

from __future__ import annotations

import pytest

from kenforma.assembly.mate_graph_analyzer import (
    AssemblyBodyNode,
    AssemblyMateEdge,
    analyze_mate_graph,
)


def test_open_revolute_chain_mobility_and_no_loops() -> None:
    bodies = [
        AssemblyBodyNode("Base", grounded=True),
        AssemblyBodyNode("Link1"),
        AssemblyBodyNode("Link2"),
    ]
    mates = [
        AssemblyMateEdge("M1", "Base", "Link1", "revolute"),
        AssemblyMateEdge("M2", "Link1", "Link2", "revolute"),
    ]
    report = analyze_mate_graph(bodies, mates)
    assert report.n_bodies == 3
    assert report.n_grounded == 1
    # 2 movable bodies * 6 - 2 revolutes * 5 = 2 DOF
    assert report.grubler_mobility == 2
    assert report.kinematic_loops == ()
    assert report.redundant_mates == ()
    assert report.is_overconstrained is False
    assert len(report.rigid_clusters) == 3


def test_four_bar_loop_and_redundant_rigid_cluster_detection() -> None:
    bodies = [
        AssemblyBodyNode("Frame", grounded=True),
        AssemblyBodyNode("BracketA"),
        AssemblyBodyNode("BracketB"),
    ]
    mates = [
        AssemblyMateEdge("M1", "Frame", "BracketA", "rigid"),
        AssemblyMateEdge("M2", "BracketA", "BracketB", "rigid"),
        AssemblyMateEdge("M3", "Frame", "BracketB", "rigid"),  # redundant rigid loop
    ]
    report = analyze_mate_graph(bodies, mates)
    assert report.grubler_mobility == -6
    assert len(report.kinematic_loops) == 1
    assert set(report.kinematic_loops[0]) == {"Frame", "BracketA", "BracketB"}
    assert len(report.redundant_mates) == 1
    assert report.redundant_mates[0].mate_id == "M3"
    assert report.is_overconstrained is True
    # All 3 bodies condense into 1 grounded rigid cluster
    assert len(report.rigid_clusters) == 1
    assert report.rigid_clusters[0].grounded is True
    assert report.rigid_clusters[0].members == ("BracketA", "BracketB", "Frame")


def test_parallel_overconstraint_and_unknown_body_error() -> None:
    bodies = [
        AssemblyBodyNode("Ground", grounded=True),
        AssemblyBodyNode("Slider"),
    ]
    mates = [
        AssemblyMateEdge("M1", "Ground", "Slider", "concentric"),  # 4 DOF
        AssemblyMateEdge("M2", "Ground", "Slider", "planar"),  # +3 = 7 > 6
    ]
    report = analyze_mate_graph(bodies, mates)
    assert report.is_overconstrained is True
    assert any(r.mate_id == "M2" for r in report.redundant_mates)

    with pytest.raises(KeyError):
        analyze_mate_graph(bodies, [AssemblyMateEdge("Bad", "Ground", "Ghost", "rigid")])
