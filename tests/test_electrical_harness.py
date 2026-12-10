"""Tests for pure-Python + NumPy electrical wire & cable harness routing engine."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.routing.harness import (
    AWG_PRESETS,
    HarnessAuditResult,
    HarnessSegment,
    HarnessWire,
    SegmentAudit,
    WireCutItem,
    WireGaugeSpec,
    analyze_harness,
)
from kenforma.units import degree, inch, mm


def test_3d_arc_length_slack_cut_list_and_clean_pass():
    # 90-deg 3D L-bend: (0,0,0) -> (100,0,0) -> (100,100,0) with R=25 mm fillet
    # Exact arc-adjusted length = 200 - 2*25 + (pi/2)*25 = 150 + 12.5*pi mm
    seg_a = HarnessSegment(
        'trunk',
        [(0.0 * mm, 0.0 * mm, 0.0 * mm), (100.0 * mm, 0.0 * mm, 0.0 * mm), (100.0 * mm, 100.0 * mm, 0.0 * mm)],
        conduit_inner_diameter=12.0 * mm,
        min_bend_radius_factor=6.0,
        bend_radius=25.0 * mm,
    )
    # Straight 2-inch branch = 50.8 mm
    seg_b = HarnessSegment(
        'branch',
        [(0.0 * inch, 0.0 * inch, 0.0 * inch), (0.0 * inch, 0.0 * inch, 2.0 * inch)],
        conduit_inner_diameter=8.0 * mm,
    )

    w1 = HarnessWire('W1', AWG_PRESETS[18], ('trunk', 'branch'), 'RED', 'PWR_24V', current_a=4.0, slack_pct=5.0)
    w2 = HarnessWire('W2', 22, ('trunk',), 'BLK', 'GND', current_a=1.0, slack_pct=10.0)

    res = analyze_harness([seg_a, seg_b], [w1, w2], supply_voltage_v=24.0)
    assert isinstance(res, HarnessAuditResult)
    assert res.passed is True
    assert res.violations == ()

    expected_trunk = 200.0 - 50.0 + 25.0 * (math.pi / 2.0)
    sa = res.segments[0]
    assert isinstance(sa, SegmentAudit)
    assert sa.path_length_mm == pytest.approx(expected_trunk, abs=1e-6)
    assert sa.max_bend_angle_deg == pytest.approx(90.0, abs=1e-6)
    assert sa.bend_radius_violation is False
    assert sa.conduit_fill_violation is False
    assert sa.conduit_fill_ratio is not None and sa.conduit_fill_ratio < 0.40

    cut_by_id = {c.wire_id: c for c in res.cut_list}
    assert isinstance(cut_by_id['W1'], WireCutItem)
    expected_w1_routed = expected_trunk + 50.8
    assert cut_by_id['W1'].routed_length_mm == pytest.approx(expected_w1_routed, abs=1e-6)
    assert cut_by_id['W1'].cut_length_mm == pytest.approx(expected_w1_routed * 1.05, abs=1e-6)
    assert cut_by_id['W2'].cut_length_mm == pytest.approx(expected_trunk * 1.10, abs=1e-6)
    assert res.total_wire_length_mm == pytest.approx(
        cut_by_id['W1'].cut_length_mm + cut_by_id['W2'].cut_length_mm, abs=1e-6
    )

    payload = res.to_dict()
    assert payload['passed'] is True
    assert len(payload['cut_list']) == 2


def test_nec_40_percent_conduit_fill_violation():
    # Three AWG 12 wires (OD=3.70 mm each) inside a 9.0 mm ID conduit:
    # Fill ratio = (3 * 3.70^2) / 9.0^2 = 41.07 / 81.0 = 50.7% > 40%
    seg = HarnessSegment(
        'tight_conduit',
        [(0.0 * mm, 0.0 * mm, 0.0 * mm), (200.0 * mm, 0.0 * mm, 0.0 * mm)],
        conduit_inner_diameter=9.0 * mm,
    )
    wires = [
        HarnessWire(f'P{i}', AWG_PRESETS[12], ('tight_conduit',), 'RED', f'PHASE_{i}', current_a=5.0)
        for i in range(1, 4)
    ]
    res = analyze_harness([seg], wires, supply_voltage_v=24.0)

    assert res.passed is False
    assert res.segments[0].conduit_fill_violation is True
    assert res.segments[0].conduit_fill_ratio == pytest.approx((3 * 3.70**2) / 81.0, abs=1e-6)
    assert any('conduit fill' in v for v in res.violations)


def test_tight_bend_radius_violation():
    # AWG 10 wire (OD=4.5 mm), factor=6.0 -> requires 27.0 mm bend radius; routed at 10.0 mm
    seg = HarnessSegment(
        'sharp_turn',
        [(0.0 * mm, 0.0 * mm, 0.0 * mm), (80.0 * mm, 0.0 * mm, 0.0 * mm), (80.0 * mm, 80.0 * mm, 0.0 * mm)],
        min_bend_radius_factor=6.0,
        bend_radius=10.0 * mm,
    )
    w = HarnessWire('W_PWR', AWG_PRESETS[10], ('sharp_turn',), 'RED', 'MAIN_BUS', current_a=10.0)
    res = analyze_harness([seg], [w])

    assert res.passed is False
    assert res.segments[0].bend_radius_violation is True
    assert res.segments[0].required_min_bend_radius_mm == pytest.approx(27.0, abs=1e-6)
    assert any('bend radius' in v for v in res.violations)


def test_ampacity_and_voltage_drop_violations():
    # Long 10 m straight run with thin AWG 24 (ampacity 3.5 A, 84.22 ohm/km) carrying 4.0 A on 12 V
    seg = HarnessSegment(
        'long_run',
        [(0.0 * mm, 0.0 * mm, 0.0 * mm), (10000.0 * mm, 0.0 * mm, 0.0 * mm)],
    )
    w = HarnessWire('W_OVER', AWG_PRESETS[24], ('long_run',), 'YEL', 'HEATER', current_a=4.0, slack_pct=0.0)
    res = analyze_harness([seg], [w], supply_voltage_v=12.0, max_voltage_drop_pct=3.0)

    assert res.passed is False
    item = res.cut_list[0]
    assert item.ampacity_violation is True
    assert item.voltage_drop_violation is True
    assert item.resistance_ohm == pytest.approx(0.8422, abs=1e-6)
    assert item.voltage_drop_v == pytest.approx(4.0 * 0.8422, abs=1e-6)
    assert any('ampacity' in v for v in res.violations)
    assert any('voltage drop' in v for v in res.violations)


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        HarnessSegment('bad_wp', [(0.0, 0.0, 0.0), (10.0 * mm, 0.0 * mm, 0.0 * mm)])
    with pytest.raises(TypeError, match='length Quantity'):
        HarnessSegment(
            'bad_conduit',
            [(0.0 * mm, 0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm, 0.0 * mm)],
            conduit_inner_diameter=10.0,
        )
    with pytest.raises(TypeError, match='length Quantity'):
        HarnessSegment(
            'bad_dim',
            [(0.0 * mm, 0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm, 0.0 * mm)],
            bend_radius=15.0 * degree,
        )
    with pytest.raises(ValueError, match='Unsupported AWG'):
        WireGaugeSpec.from_awg(99)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.routing.harness import WireGaugeSpec, HarnessSegment, HarnessWire, analyze_harness\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
