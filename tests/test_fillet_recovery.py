"""Tests for kenforma.geometry.fillet_recovery."""

from __future__ import annotations

import pytest

from kenforma.geometry.fillet_recovery import (
    partition_tangent_chains,
    recover_occ_fillet,
    run_progressive_recovery,
)


def test_tangent_chain_partition_and_reduced_radius_recovery() -> None:
    adj = {1: [2], 2: [1, 3], 3: [2], 7: [8], 8: [7]}
    chains = partition_tangent_chains([8, 2, 1, 7, 3], adj)
    assert chains == ((1, 2, 3), (7, 8))

    # Feasible only up to radius <= 2.25 mm
    def _mock_apply(edges, radius_mm):
        if radius_mm <= 2.25:
            return True, ("solid", tuple(edges), radius_mm)
        return False, None

    rep = run_progressive_recovery(
        [1, 2, 3],
        _mock_apply,
        target_radius_mm=5.0,
        min_radius_mm=0.1,
        max_iters=10,
    )
    assert rep.status == "REDUCED_RADIUS"
    assert rep.achieved_radius_mm == pytest.approx(2.25, abs=0.05)
    assert rep.applied_edge_indices == (1, 2, 3)
    assert rep.blamed_edge_indices == ()


def test_partial_chain_split_isolates_blamed_edge() -> None:
    # Edge 5 fails at ALL radii; edges 1, 2 succeed at target radius
    def _mock_apply(edges, radius_mm):
        if 5 in edges:
            return False, None
        return True, ("partial", tuple(edges), radius_mm)

    rep = run_progressive_recovery(
        [1, 2, 5],
        _mock_apply,
        target_radius_mm=3.0,
        min_radius_mm=0.2,
        adjacency={1: [2], 2: [1], 5: []},
    )
    assert rep.status == "PARTIAL_CHAIN"
    assert rep.applied_edge_indices == (1, 2)
    assert rep.blamed_edge_indices == (5,)
    assert 5 in rep.blame_reasons


@pytest.mark.occ
def test_occ_fillet_binary_search_recovery_and_step_export(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    # Thin plate: 40 x 30 x 4 mm -> filleting all 12 edges at radius 5.0 mm
    # exceeds half the 4 mm thickness, so binary search recovers < 2.0 mm.
    plate = BRepPrimAPI_MakeBox(40.0, 30.0, 4.0).Shape()
    rep = recover_occ_fillet(
        plate,
        edge_indices=list(range(1, 13)),
        target_radius_mm=5.0,
        min_radius_mm=0.2,
        max_iters=8,
    )
    assert rep.status == "REDUCED_RADIUS"
    assert 0.2 <= rep.achieved_radius_mm < 2.0
    assert rep.shape is not None
    assert BRepCheck_Analyzer(rep.shape).IsValid()

    step_path = tmp_path / "recovered_fillet.step"
    writer = STEPControl_Writer()
    writer.Transfer(rep.shape, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
