"""Tests for ISO 14644 cleanroom HVAC sizing, duct friction, pressure cascade & SFP."""

from __future__ import annotations

import math
import pytest

from kenforma.routing.cleanroom_hvac import (
    CleanroomSpec,
    DuctSegment,
    HepaFilterBank,
    PressureDoor,
    classify_sfp,
    compute_door_leakage,
    compute_duct_drop,
    compute_hepa_dp,
    evaluate_cleanroom_hvac,
    size_cleanroom,
    swamee_jain_friction,
)
from kenforma.units import meter, mm


def test_cleanroom_iso5_vs_iso7_sizing() -> None:
    iso5 = size_cleanroom(
        CleanroomSpec("LithoBay", iso_class=5, length=10.0 * meter, width=6.0 * meter, height=3.0 * meter)
    )
    iso7 = size_cleanroom(
        CleanroomSpec("Gowning", iso_class=7, length=10.0 * meter, width=6.0 * meter, height=3.0 * meter)
    )
    assert iso5.volume_m3 == pytest.approx(180.0)
    assert iso5.ach == pytest.approx(300.0)
    assert iso5.supply_flow_m3_s == pytest.approx(15.0)
    assert iso5.unidirectional is True
    assert iso5.filter_grade == "HEPA H14"
    assert iso5.ach_in_iso_band is True
    assert iso5.supply_flow_m3_s > iso7.supply_flow_m3_s
    assert iso7.unidirectional is False
    assert iso7.filter_grade == "HEPA H13"


def test_cleanroom_rejects_bare_float_dimensions() -> None:
    with pytest.raises(TypeError, match="pint length Quantity"):
        size_cleanroom(CleanroomSpec("Bad", iso_class=6, length=5.0, width=4.0 * meter, height=3.0 * meter))


def test_duct_round_and_rectangular_pressure_drop() -> None:
    round_seg = DuctSegment(
        name="MainTrunk",
        length=25.0 * meter,
        diameter=600.0 * mm,
        flow_m3_s=2.0,
        k_fittings=1.5,
    )
    rect_seg = DuctSegment(
        name="BranchRect",
        length=12.0 * meter,
        width=600.0 * mm,
        height=400.0 * mm,
        flow_m3_s=1.2,
        k_fittings=0.8,
    )
    r_res = compute_duct_drop(round_seg)
    rect_res = compute_duct_drop(rect_seg)
    assert r_res.velocity_m_s == pytest.approx(2.0 / (0.25 * math.pi * 0.36), rel=1e-4)
    assert r_res.reynolds > 2e5
    assert r_res.straight_dp_pa > 0.0
    assert r_res.fitting_dp_pa > 0.0
    assert r_res.total_dp_pa == pytest.approx(r_res.straight_dp_pa + r_res.fitting_dp_pa)
    assert rect_res.hydraulic_diameter_m == pytest.approx(
        1.30 * ((0.6 * 0.4) ** 0.625) / ((0.6 + 0.4) ** 0.25), rel=1e-6
    )
    assert swamee_jain_friction(1000.0, 1e-4) == pytest.approx(0.064)


def test_door_pressure_cascade_leakage() -> None:
    ok_door = PressureDoor("ISO5", "ISO7", door_width=1.0 * meter, undercut_height=10.0 * mm, delta_p_pa=15.0)
    low_door = PressureDoor("ISO7", "Corridor", door_width=1.0 * meter, undercut_height=10.0 * mm, delta_p_pa=5.0)
    res_ok = compute_door_leakage(ok_door, min_cascade_pa=10.0)
    res_low = compute_door_leakage(low_door, min_cascade_pa=10.0)
    expected_q = 0.65 * 0.01 * math.sqrt(2.0 * 15.0 / 1.204)
    assert res_ok.leakage_flow_m3_s == pytest.approx(expected_q, rel=1e-6)
    assert res_ok.cascade_compliant is True
    assert res_low.cascade_compliant is False


def test_full_cleanroom_hvac_report_and_sfp() -> None:
    rooms = [
        CleanroomSpec("Core", iso_class=6, length=8.0 * meter, width=6.0 * meter, height=3.0 * meter),
        CleanroomSpec("Airlock", iso_class=8, length=3.0 * meter, width=3.0 * meter, height=3.0 * meter),
    ]
    ducts = [
        DuctSegment("SupplyMain", length=20.0 * meter, diameter=700.0 * mm, flow_m3_s=4.5, k_fittings=2.0),
    ]
    doors = [
        PressureDoor("Core", "Airlock", door_width=0.9 * meter, undercut_height=8.0 * mm, delta_p_pa=15.0),
    ]
    bank = HepaFilterBank(grade="HEPA H14", clean_dp_pa=120.0, dirty_dp_pa=260.0, loading_fraction=0.5)
    assert compute_hepa_dp(bank) == pytest.approx(190.0)
    report = evaluate_cleanroom_hvac(rooms, ducts, doors, hepa_bank=bank)
    assert report.all_cascades_compliant is True
    assert report.fan.sfp_w_per_m3_s > 0.0
    assert report.fan.sfp_class == classify_sfp(report.fan.sfp_w_per_m3_s)
    assert report.fan.annual_kwh == pytest.approx((report.fan.electrical_power_w / 1000.0) * 8760.0)
    summary = report.to_dict()
    assert summary["all_cascades_compliant"] is True
    assert summary["rooms"] == ["Core", "Airlock"]
