"""Tests for parametric sheet-metal forming die tools and punch tables."""

from __future__ import annotations

import pytest

from kenforma.sheet_metal.forming_die_tools import (
    FormingToolKind,
    FormingToolSpec,
    SheetMaterialSpec,
    compute_springback_deg,
    evaluate_forming_die_plan,
)


def test_forming_plan_passes_for_well_spaced_tools() -> None:
    mat = SheetMaterialSpec(name="AL-5052-H32", thickness_mm=1.5)
    tools = [
        FormingToolSpec("LVR-1", FormingToolKind.LOUVER, (40.0, 40.0), 30.0, 10.0, 4.0, die_radius_mm=3.0),
        FormingToolSpec("LNC-1", FormingToolKind.LANCE, (110.0, 40.0), 20.0, 8.0, 4.0, die_radius_mm=3.0),
        FormingToolSpec("EMB-1", FormingToolKind.EMBOSS, (40.0, 100.0), 24.0, 24.0, 3.0, die_radius_mm=4.0),
        FormingToolSpec("DMP-1", FormingToolKind.DIMPLE, (110.0, 100.0), 16.0, 16.0, 2.5, die_radius_mm=4.0),
        FormingToolSpec("BRL-1", FormingToolKind.BRIDGE_LANCE, (160.0, 75.0), 25.0, 10.0, 4.5, die_radius_mm=3.0),
    ]
    plan = evaluate_forming_die_plan(tools, mat, blank_size_mm=(200.0, 150.0))
    assert plan.dfm_passed is True
    assert len(plan.rows) == 5
    assert plan.total_tonnage_kn > 5.0
    csv_text = plan.to_csv()
    assert "LVR-1,louver,LVR-30x10-H4" in csv_text
    assert "BRL-1,bridge_lance,BRL-25x10-H4" in csv_text or "BRL-1,bridge_lance,BRL-25x10-H5" in csv_text


def test_springback_scales_with_yield_and_radius() -> None:
    soft = SheetMaterialSpec(name="SoftAl", thickness_mm=1.5, yield_strength_mpa=90.0)
    hard = SheetMaterialSpec(name="SS304", thickness_mm=1.5, yield_strength_mpa=290.0, youngs_modulus_gpa=193.0)
    sb_soft = compute_springback_deg(90.0, 3.0, soft)
    sb_large_r = compute_springback_deg(90.0, 8.0, soft)
    sb_hard = compute_springback_deg(90.0, 3.0, hard)
    assert sb_large_r > sb_soft > 0.0
    assert sb_hard > 0.0


def test_dfm_catches_small_radius_excessive_height_and_edge_clearance() -> None:
    mat = SheetMaterialSpec(thickness_mm=2.0, elongation_pct=10.0)
    bad_tools = [
        FormingToolSpec("BAD-R", FormingToolKind.LOUVER, (5.0, 5.0), 20.0, 8.0, 14.0, die_radius_mm=1.0),
    ]
    plan = evaluate_forming_die_plan(bad_tools, mat, blank_size_mm=(100.0, 100.0))
    assert plan.dfm_passed is False
    codes = {v.code for v in plan.violations}
    assert "DIE_RADIUS_TOO_SMALL" in codes
    assert "FORM_HEIGHT_EXCESSIVE" in codes
    assert "EDGE_CLEARANCE_LOW" in codes


def test_pairwise_spacing_warning_and_determinism() -> None:
    mat = SheetMaterialSpec(thickness_mm=1.5)
    close_tools = [
        FormingToolSpec("T1", FormingToolKind.DIMPLE, (50.0, 50.0), 14.0, 14.0, 2.0, die_radius_mm=3.0),
        FormingToolSpec("T2", FormingToolKind.DIMPLE, (60.0, 50.0), 14.0, 14.0, 2.0, die_radius_mm=3.0),
    ]
    p1 = evaluate_forming_die_plan(close_tools, mat)
    p2 = evaluate_forming_die_plan(close_tools, mat)
    assert p1.sha256 == p2.sha256
    assert any(v.code == "TOOL_TO_TOOL_SPACING" for v in p1.violations)


def test_invalid_specs_raise() -> None:
    with pytest.raises(ValueError):
        SheetMaterialSpec(thickness_mm=0.0)
    with pytest.raises(ValueError):
        FormingToolSpec("", FormingToolKind.LOUVER, (10.0, 10.0), 10.0, 5.0, 2.0)
    with pytest.raises(ValueError):
        FormingToolSpec("T", FormingToolKind.LOUVER, (10.0, 10.0), 10.0, 5.0, 2.0, wall_angle_deg=95.0)
