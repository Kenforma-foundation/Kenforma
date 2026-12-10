"""Tests for electrical harness 2D flattening & nailboard drawing generator."""

from __future__ import annotations

import math
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.routing.harness import AWG_PRESETS, HarnessSegment, HarnessWire
from kenforma.routing.nailboard import (
    NailboardBranch,
    NailboardLayout,
    flatten_harness_to_nailboard,
)
from kenforma.units import mm


def _y_branch_harness():
    # 3D multi-bend trunk -> splits at (100, 50, 40) into two 3D branches (left & right)
    trunk = HarnessSegment(
        'trunk',
        [
            (0.0 * mm, 0.0 * mm, 0.0 * mm),
            (100.0 * mm, 0.0 * mm, 0.0 * mm),
            (100.0 * mm, 50.0 * mm, 0.0 * mm),
            (100.0 * mm, 50.0 * mm, 40.0 * mm),
        ],
        bend_radius=15.0 * mm,
    )
    branch_a = HarnessSegment(
        'branch_left',
        [
            (100.0 * mm, 50.0 * mm, 40.0 * mm),
            (160.0 * mm, 90.0 * mm, 40.0 * mm),
        ],
    )
    branch_b = HarnessSegment(
        'branch_right',
        [
            (100.0 * mm, 50.0 * mm, 40.0 * mm),
            (150.0 * mm, 10.0 * mm, 70.0 * mm),
        ],
    )
    wires = [
        HarnessWire('W1', AWG_PRESETS[18], ('trunk', 'branch_left'), 'RED', 'PWR & <24V>', current_a=2.0),
        HarnessWire('W2', AWG_PRESETS[22], ('trunk', 'branch_right'), 'BLU', 'CAN_H', current_a=0.5),
    ]
    return [trunk, branch_a, branch_b], wires


def test_flatten_harness_preserves_exact_3d_true_lengths_and_fans_branches():
    segments, wires = _y_branch_harness()
    layout = flatten_harness_to_nailboard(segments, wires, branch_fan_angle_deg=40.0, margin_mm=20.0)

    assert isinstance(layout, NailboardLayout)
    assert len(layout.branches) == 3
    by_id = {b.segment_id: b for b in layout.branches}

    # Verify exact 2D Euclidean length == 3D true length (< 1e-6 mm) for every branch
    for b in layout.branches:
        assert isinstance(b, NailboardBranch)
        len_2d = math.dist(b.start_xy_mm, b.end_xy_mm)
        assert abs(len_2d - b.true_length_mm) < 1e-6

    # Sibling branches fan symmetrically at +/-20 deg (40 deg separation, non-overlapping)
    ang_a = by_id['branch_left'].angle_deg
    ang_b = by_id['branch_right'].angle_deg
    assert abs(abs(ang_a - ang_b) - 40.0) < 1e-6
    assert by_id['branch_left'].start_xy_mm == pytest.approx(by_id['trunk'].end_xy_mm, abs=1e-6)
    assert by_id['branch_right'].start_xy_mm == pytest.approx(by_id['trunk'].end_xy_mm, abs=1e-6)

    # SVG is valid XML and escapes special characters cleanly
    svg = layout.to_svg()
    root = ET.fromstring(svg)
    assert root.tag.endswith('svg')
    assert '&amp;' in svg and '&lt;24V&gt;' in svg

    payload = layout.to_dict()
    assert len(payload['branches']) == 3
    assert len(payload['cut_list']) == 2
    assert payload['total_harness_length_mm'] == pytest.approx(layout.total_harness_length_mm, abs=1e-5)


def test_disconnected_and_empty_harness_refused():
    with pytest.raises(ValueError, match='non-empty'):
        flatten_harness_to_nailboard([], [])

    s1 = HarnessSegment('s1', [(0.0 * mm, 0.0 * mm, 0.0 * mm), (50.0 * mm, 0.0 * mm, 0.0 * mm)])
    s2 = HarnessSegment('s2', [(200.0 * mm, 0.0 * mm, 0.0 * mm), (250.0 * mm, 0.0 * mm, 0.0 * mm)])
    w = HarnessWire('W1', AWG_PRESETS[20], ('s1',), 'BLK', 'GND')
    with pytest.raises(ValueError, match='disconnected'):
        flatten_harness_to_nailboard([s1, s2], [w])


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.routing.nailboard import NailboardBranch, NailboardLayout, flatten_harness_to_nailboard\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
