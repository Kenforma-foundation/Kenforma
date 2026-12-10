"""Tests for typed C-Points, R-Points & auto-snap port pairing."""

from __future__ import annotations

import json

import pytest

from kenforma.routing.connection_points import (
    ConnectionPoint,
    RoutingPoint,
    auto_pair_cpoints,
    check_cpoint_compatibility,
    compute_cpoint_snap_transform,
)


def test_cpoint_stub_and_snap_transform() -> None:
    flange_cp = ConnectionPoint(
        cp_id="FLG_OUT",
        component_id="VALVE_1",
        discipline="pipe",
        origin_mm=(100.0, 0.0, 0.0),
        axis_dir=(1.0, 0.0, 0.0),
        nominal_diameter_mm=60.3,
        stub_length_mm=30.0,
    )
    assert flange_cp.stub_end_mm == pytest.approx((130.0, 0.0, 0.0))

    elbow_cp = ConnectionPoint(
        cp_id="ELB_IN",
        component_id="ELBOW_1",
        discipline="pipe",
        origin_mm=(120.0, 10.0, 0.0),
        axis_dir=(0.0, 1.0, 0.0),
        nominal_diameter_mm=60.3,
    )
    snap = compute_cpoint_snap_transform(elbow_cp, flange_cp)
    assert snap.compatible is True
    assert snap.snap_rotation_deg == pytest.approx(90.0, abs=1e-6)
    assert snap.snap_translation_mm == pytest.approx((-20.0, -10.0, 0.0))
    assert '"compatible": true' in json.dumps(snap.to_dict())


def test_electrical_gender_pin_matching_and_auto_pair() -> None:
    plug = ConnectionPoint(
        cp_id="J1_PLUG",
        component_id="HARNESS_A",
        discipline="electrical",
        origin_mm=(0.0, 0.0, 0.0),
        axis_dir=(1.0, 0.0, 0.0),
        nominal_diameter_mm=24.0,
        gender="male",
        pin_count=12,
    )
    receptacle_ok = ConnectionPoint(
        cp_id="P1_RECEP",
        component_id="BOX_B",
        discipline="electrical",
        origin_mm=(15.0, 0.0, 0.0),
        axis_dir=(-1.0, 0.0, 0.0),
        nominal_diameter_mm=24.0,
        gender="female",
        pin_count=12,
    )
    receptacle_wrong_pins = ConnectionPoint(
        cp_id="P2_WRONG",
        component_id="BOX_B",
        discipline="electrical",
        origin_mm=(5.0, 0.0, 0.0),
        axis_dir=(-1.0, 0.0, 0.0),
        nominal_diameter_mm=24.0,
        gender="female",
        pin_count=6,
    )
    ok_wrong, reasons = check_cpoint_compatibility(plug, receptacle_wrong_pins)
    assert ok_wrong is False
    assert any("Pin count" in r for r in reasons)

    pairs = auto_pair_cpoints([plug], [receptacle_wrong_pins, receptacle_ok], max_distance_mm=50.0)
    assert len(pairs) == 1
    assert pairs[0].cp_b_id == "P1_RECEP"

    rp = RoutingPoint(rp_id="CLIP_1", component_id="CLAMP_A", origin_mm=(50.0, 20.0, 0.0))
    assert rp.to_dict()["allow_pass_through"] is True


def test_invalid_cpoint_raises() -> None:
    with pytest.raises(ValueError):
        ConnectionPoint("X", "C", "pipe", (0, 0, 0), (0, 0, 0), 25.0)
    with pytest.raises(ValueError):
        ConnectionPoint("X", "C", "electrical", (0, 0, 0), (1, 0, 0), 20.0, pin_count=0)
