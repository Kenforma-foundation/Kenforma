"""Tests for 3D electrical wire harness spline routing & nailboard (Sprint 114 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.routing.harness_3d_router import (
    HarnessSegment3D,
    HarnessWireSpec,
    route_3d_harness,
)


def test_3d_harness_routing_bend_compliance_and_nailboard() -> None:
    segments = [
        HarnessSegment3D(
            segment_id='Trunk_1',
            waypoints_mm=((0.0, 0.0, 0.0), (150.0, 0.0, 0.0), (260.0, 40.0, 10.0), (360.0, 120.0, 20.0)),
            clip_count=4,
            splice_node_id='SP_1',
        ),
        HarnessSegment3D(
            segment_id='Branch_A',
            waypoints_mm=((360.0, 120.0, 20.0), (460.0, 160.0, 20.0)),
            clip_count=2,
        ),
        HarnessSegment3D(
            segment_id='Branch_B',
            waypoints_mm=((360.0, 120.0, 20.0), (440.0, 60.0, 50.0)),
            clip_count=2,
        ),
    ]
    wires = [
        HarnessWireSpec('W1', 16, 'J1-1', 'J2-1', ('Trunk_1', 'Branch_A'), 'RED'),
        HarnessWireSpec('W2', 16, 'J1-2', 'J2-2', ('Trunk_1', 'Branch_A'), 'BLK'),
        HarnessWireSpec('W3', 20, 'J1-3', 'J3-1', ('Trunk_1', 'Branch_B'), 'BLU'),
        HarnessWireSpec('W4', 20, 'J1-4', 'J3-2', ('Trunk_1', 'Branch_B'), 'WHT'),
    ]
    rep = route_3d_harness('Avionics_Main', segments, wires)
    assert rep.all_bend_radii_ok is True
    assert rep.total_clips == 8
    assert rep.splice_nodes == ('SP_1',)
    assert len(rep.wire_cut_list) == 4
    assert rep.segments[0].bundle_od_mm > 5.0
    assert len(rep.nailboard_branches) == 3
    # Nailboard preserves exact 3D segment arc length
    assert rep.nailboard_branches[0].length_mm == pytest.approx(rep.segments[0].length_mm)


def test_3d_harness_tight_bend_violation_and_zero_occ_probe() -> None:
    tight = [
        HarnessSegment3D(
            segment_id='Tight',
            waypoints_mm=((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.0, 10.0, 0.0)),
            min_bend_factor=5.0,
        ),
    ]
    wires = [HarnessWireSpec('W1', 12, 'A-1', 'B-1', ('Tight',))]
    rep = route_3d_harness('TightTest', tight, wires)
    assert rep.all_bend_radii_ok is False
    assert len(rep.warnings) == 1

    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.routing.harness_3d_router import AWG_WIRE_CATALOG\n'
        'assert 16 in AWG_WIRE_CATALOG\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
