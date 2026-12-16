"""Tests for Issue #108: flatten_harness_to_nailboard() mid-segment T-splice waypoints."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from kenforma.routing.harness import AWG_PRESETS, HarnessSegment, HarnessWire, analyze_harness
from kenforma.routing.nailboard import flatten_harness_to_nailboard
from kenforma.units import mm


def _make_24v_tsplice_harness() -> tuple[list[HarnessSegment], list[HarnessWire]]:
    trunk = HarnessSegment(
        segment_id='TRUNK_MAIN',
        waypoints=[
            (2400.0 * mm, 0.0 * mm, 460.0 * mm),
            (1400.0 * mm, 0.0 * mm, 460.0 * mm),
            (400.0 * mm, 0.0 * mm, 460.0 * mm),
        ],
    )
    br_console = HarnessSegment(
        segment_id='BR_CONSOLE',
        waypoints=[
            (1400.0 * mm, 0.0 * mm, 460.0 * mm),
            (1400.0 * mm, 350.0 * mm, 680.0 * mm),
        ],
    )
    br_front = HarnessSegment(
        segment_id='BR_FRONT_LIGHTS',
        waypoints=[
            (400.0 * mm, 0.0 * mm, 460.0 * mm),
            (100.0 * mm, 400.0 * mm, 460.0 * mm),
        ],
    )
    wires = [
        HarnessWire('W1', AWG_PRESETS[16], ('TRUNK_MAIN', 'BR_CONSOLE'), 'RED', '24V_CONSOLE'),
        HarnessWire('W2', AWG_PRESETS[18], ('TRUNK_MAIN', 'BR_FRONT_LIGHTS'), 'YEL', '24V_LIGHTS'),
    ]
    return [trunk, br_console, br_front], wires


def test_tsplice_at_intermediate_waypoint_flattens_cleanly() -> None:
    segments, wires = _make_24v_tsplice_harness()
    audit = analyze_harness(segments, wires)
    assert audit.violations == ()

    layout = flatten_harness_to_nailboard(segments, wires)
    branch_ids = [b.segment_id for b in layout.branches]
    assert 'TRUNK_MAIN_S1' in branch_ids
    assert 'TRUNK_MAIN_S2' in branch_ids
    assert 'BR_CONSOLE' in branch_ids
    assert 'BR_FRONT_LIGHTS' in branch_ids

    # Exact total true length preserved across auto-split trunk + branches
    expected_len = sum(s.path_length_mm for s in audit.segments)
    assert layout.total_harness_length_mm == pytest.approx(expected_len, abs=1e-6)

    # Trunk stays straight at 0 deg; BR_CONSOLE fans off at 35 deg
    by_id = {b.segment_id: b for b in layout.branches}
    assert by_id['TRUNK_MAIN_S1'].angle_deg == pytest.approx(0.0, abs=1e-6)
    assert by_id['TRUNK_MAIN_S2'].angle_deg == pytest.approx(0.0, abs=1e-6)
    assert abs(by_id['BR_CONSOLE'].angle_deg) == pytest.approx(35.0, abs=1e-6)

    # SVG output is valid XML
    svg = layout.to_svg()
    root = ET.fromstring(svg)
    assert root.tag.endswith('svg')
    assert 'BR_CONSOLE' in svg


def test_multiple_mid_segment_tees_along_single_trunk() -> None:
    trunk = HarnessSegment(
        segment_id='TRUNK',
        waypoints=[
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (1000.0 * mm, 0.0 * mm, 0.0 * mm),
        ],
    )
    # Two branches teeing off interior points (not explicit waypoints!) of TRUNK
    tee_a = HarnessSegment(
        segment_id='TEE_A',
        waypoints=[
            (300.0 * mm, 0.0 * mm, 0.0 * mm),
            (300.0 * mm, 200.0 * mm, 0.0 * mm),
        ],
    )
    tee_b = HarnessSegment(
        segment_id='TEE_B',
        waypoints=[
            (700.0 * mm, 0.0 * mm, 0.0 * mm),
            (700.0 * mm, -250.0 * mm, 0.0 * mm),
        ],
    )
    wires = [
        HarnessWire('W_A', AWG_PRESETS[18], ('TRUNK', 'TEE_A'), 'BLU', 'SIG_A'),
        HarnessWire('W_B', AWG_PRESETS[18], ('TRUNK', 'TEE_B'), 'GRN', 'SIG_B'),
    ]
    layout = flatten_harness_to_nailboard([trunk, tee_a, tee_b], wires)
    ids = {b.segment_id for b in layout.branches}
    assert {'TRUNK_S1', 'TRUNK_S2', 'TRUNK_S3', 'TEE_A', 'TEE_B'} == ids
    assert layout.total_harness_length_mm == pytest.approx(1000.0 + 200.0 + 250.0, abs=1e-6)


def test_genuinely_disconnected_segment_still_raises_value_error() -> None:
    trunk = HarnessSegment(
        segment_id='TRUNK',
        waypoints=[(0.0 * mm, 0.0 * mm, 0.0 * mm), (500.0 * mm, 0.0 * mm, 0.0 * mm)],
    )
    island = HarnessSegment(
        segment_id='ISLAND_SEG',
        waypoints=[(0.0 * mm, 500.0 * mm, 0.0 * mm), (200.0 * mm, 500.0 * mm, 0.0 * mm)],
    )
    wires = [HarnessWire('W1', AWG_PRESETS[18], ('TRUNK',), 'BLK', 'SIG')]
    with pytest.raises(ValueError, match='disconnected.*ISLAND_SEG'):
        flatten_harness_to_nailboard([trunk, island], wires)
