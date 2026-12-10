"""Tests for multi-branch route sub-assembly, auto-fittings, spooling, BOM & clashes."""

from __future__ import annotations

import json

import pytest

from kenforma.routing.route_assembly import RouteBranchSpec, build_route_assembly


def test_route_assembly_inserts_elbows_tees_spools_and_bom() -> None:
    header = RouteBranchSpec(
        branch_id="HDR_MAIN",
        waypoints_mm=((0.0, 0.0, 0.0), (2000.0, 0.0, 0.0), (2000.0, 2200.0, 0.0)),
        od_mm=88.9,
        wall_mm=5.49,
        bend_radius_mm=133.0,
    )
    branch = RouteBranchSpec(
        branch_id="BR_1",
        waypoints_mm=((1000.0, 0.0, 0.0), (1000.0, 0.0, 800.0), (1600.0, 0.0, 800.0)),
        od_mm=60.3,
        wall_mm=3.91,
        bend_radius_mm=90.0,
    )
    res = build_route_assembly(
        "Coolant_Header_SubAsm",
        [header, branch],
        max_spool_length_mm=2500.0,
        min_clearance_mm=15.0,
    )
    assert res.branch_count == 2
    assert res.total_pipe_length_mm == pytest.approx(5600.0)
    assert res.clash_free is True
    kinds = [f.kind for f in res.fittings]
    assert kinds.count("elbow_90") == 2
    assert kinds.count("tee") == 1
    assert kinds.count("flange_pair") >= 1
    assert len(res.spools) >= 3
    assert res.total_mass_kg > 20.0
    assert '"clash_free": true' in json.dumps(res.to_dict())


def test_route_assembly_detects_pipe_clash() -> None:
    line_a = RouteBranchSpec(
        branch_id="LINE_A",
        waypoints_mm=((0.0, 0.0, 0.0), (1000.0, 0.0, 0.0)),
        od_mm=60.3,
    )
    line_b = RouteBranchSpec(
        branch_id="LINE_B",
        waypoints_mm=((500.0, -400.0, 20.0), (500.0, 400.0, 20.0)),
        od_mm=60.3,
    )
    res = build_route_assembly("Clashing_Lines", [line_a, line_b], min_clearance_mm=10.0)
    assert res.clash_free is False
    assert len(res.clashes) == 1
    assert res.clashes[0].surface_clearance_mm < 0.0


def test_route_assembly_validation() -> None:
    with pytest.raises(ValueError):
        build_route_assembly("Empty", [])
    with pytest.raises(ValueError):
        RouteBranchSpec("BAD", ((0.0, 0.0, 0.0),)).validate()
