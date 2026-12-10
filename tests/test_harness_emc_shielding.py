"""Tests for 3D cable harness EMC shielding, crosstalk, and backshell clearance."""

from __future__ import annotations

import pytest

from kenforma.routing.harness_emc_shielding import (
    BackshellSpec,
    HarnessWireRoute,
    ShieldType,
    SignalClass,
    analyze_harness_emc,
)


def test_shielded_separated_harness_passes_emc() -> None:
    pwr = HarnessWireRoute(
        wire_id="HV-BUS-1",
        signal_class=SignalClass.POWER_HV,
        points_mm=((0.0, 0.0, 0.0), (120.0, 0.0, 0.0), (240.0, 0.0, 0.0)),
        outer_diam_mm=6.0,
        shield_type=ShieldType.BRAID_95,
        voltage_v=400.0,
        current_a=45.0,
        freq_mhz=0.2,
    )
    sensor = HarnessWireRoute(
        wire_id="THERMO-1",
        signal_class=SignalClass.ANALOG_SENSITIVE,
        points_mm=((0.0, 45.0, 0.0), (120.0, 45.0, 0.0), (240.0, 45.0, 0.0)),
        outer_diam_mm=3.0,
        shield_type=ShieldType.DOUBLE_FOIL_BRAID,
        twist_turns_per_m=30.0,
    )
    bs1 = BackshellSpec("J1", "HV-BUS-1", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), keepout_radius_mm=14.0)
    bs2 = BackshellSpec("J2", "THERMO-1", (0.0, 45.0, 0.0), (1.0, 0.0, 0.0), keepout_radius_mm=10.0)
    rep = analyze_harness_emc([pwr, sensor], [bs1, bs2])
    assert rep.emc_passed is True
    assert len(rep.crosstalk_pairs) == 1
    assert rep.worst_crosstalk_db < -60.0


def test_unshielded_close_pwm_fails_separation_and_crosstalk() -> None:
    pwm = HarnessWireRoute(
        wire_id="PWM-A",
        signal_class=SignalClass.MOTOR_PWM,
        points_mm=((0.0, 0.0, 0.0), (300.0, 0.0, 0.0)),
        outer_diam_mm=4.0,
        shield_type=ShieldType.UNSHIELDED,
        current_a=30.0,
        freq_mhz=20.0,
    )
    rf = HarnessWireRoute(
        wire_id="GNSS-1",
        signal_class=SignalClass.RF_COAX,
        points_mm=((0.0, 8.0, 0.0), (300.0, 8.0, 0.0)),
        outer_diam_mm=3.0,
        shield_type=ShieldType.UNSHIELDED,
    )
    rep = analyze_harness_emc([pwm, rf])
    assert rep.emc_passed is False
    codes = {v.code for v in rep.violations}
    assert "EMC_SEPARATION_VIOLATION" in codes
    assert "EMC_CROSSTALK_EXCEEDED" in codes


def test_backshell_collision_and_short_strain_relief() -> None:
    w1 = HarnessWireRoute("W1", SignalClass.DIGITAL_HS, ((0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 20.0, 0.0)), outer_diam_mm=4.0)
    w2 = HarnessWireRoute("W2", SignalClass.DIGITAL_HS, ((0.0, 10.0, 0.0), (50.0, 10.0, 0.0)), outer_diam_mm=4.0)
    b1 = BackshellSpec("J1", "W1", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), min_straight_relief_mm=15.0, keepout_radius_mm=10.0)
    b2 = BackshellSpec("J2", "W2", (0.0, 10.0, 0.0), (1.0, 0.0, 0.0), min_straight_relief_mm=15.0, keepout_radius_mm=10.0)
    rep = analyze_harness_emc([w1, w2], [b1, b2])
    codes = {v.code for v in rep.violations}
    assert "STRAIN_RELIEF_TOO_SHORT" in codes
    assert "BACKSHELL_CLEARANCE_COLLISION" in codes
    assert "BEND_RADIUS_VIOLATION" in codes


def test_determinism_and_validation() -> None:
    w1 = HarnessWireRoute("A", SignalClass.POWER_HV, ((0.0, 0.0, 0.0), (50.0, 0.0, 0.0)))
    w2 = HarnessWireRoute("B", SignalClass.ANALOG_SENSITIVE, ((0.0, 80.0, 0.0), (50.0, 80.0, 0.0)))
    r1 = analyze_harness_emc([w1, w2])
    r2 = analyze_harness_emc([w1, w2])
    assert r1.sha256 == r2.sha256
    with pytest.raises(ValueError):
        HarnessWireRoute("BAD", SignalClass.POWER_HV, ((0.0, 0.0, 0.0),))
