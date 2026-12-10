"""Tests for CAM v13: 4-Axis Wire-EDM Taper (XY/UV), Multi-Skim Finish & Flushing."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.cam.wire_edm_4axis import (
    WEDM_MATERIALS,
    WireEDM4AxisSpec,
    analyze_wire_edm_4axis,
    compute_4axis_uv_taper,
    get_wedm_material,
)


def test_4axis_uv_taper_kinematics_exact():
    taper = compute_4axis_uv_taper(
        workpiece_height_mm=50.0, taper_angle_deg=15.0,
        lower_guide_gap_mm=5.0, upper_guide_gap_mm=10.0, program_plane_z_mm=20.0,
    )
    h_guide = 50.0 + 5.0 + 10.0
    tan15 = math.tan(math.radians(15.0))
    assert taper.guide_span_mm == pytest.approx(h_guide, rel=1e-9)
    assert taper.uv_total_offset_mm == pytest.approx(h_guide * tan15, rel=1e-9)
    assert taper.u_upper_mm - taper.u_lower_mm == pytest.approx(taper.uv_total_offset_mm, rel=1e-9)
    assert taper.effective_cut_height_mm == pytest.approx(50.0 / math.cos(math.radians(15.0)), rel=1e-9)
    assert taper.within_uv_travel is True
    assert taper.within_taper_limit is True

    # Exceeds UV travel & taper limit
    steep = compute_4axis_uv_taper(
        workpiece_height_mm=180.0, taper_angle_deg=35.0, max_uv_travel_mm=80.0, max_taper_deg=30.0,
    )
    assert steep.within_uv_travel is False
    assert steep.within_taper_limit is False


def test_multi_skim_offset_ra_progression_and_materials():
    assert len(WEDM_MATERIALS) == 6
    spec = WireEDM4AxisSpec(
        material='d2_tool_steel', workpiece_height_mm=40.0, contour_length_mm=120.0,
        wire_diameter_mm=0.25, n_skim_passes=4, taper_angle_deg=5.0, target_ra_um=0.25,
    )
    res = analyze_wire_edm_4axis(spec)
    assert res.n_total_passes == 5
    assert res.passes[0].pass_kind == 'rough'
    assert res.passes[-1].pass_kind == 'skim_4'

    offsets = [p.wire_offset_mm for p in res.passes]
    ras = [p.surface_finish_ra_um for p in res.passes]
    gaps = [p.spark_gap_mm for p in res.passes]
    assert all(offsets[i] > offsets[i + 1] for i in range(4))
    assert all(ras[i] > ras[i + 1] for i in range(4))
    assert all(gaps[i] > gaps[i + 1] for i in range(4))
    assert res.meets_ra_target is True
    assert res.wire_break_risk_tier == 'LOW'
    assert res.total_cycle_time_min == pytest.approx(sum(p.pass_time_min for p in res.passes), rel=1e-9)
    assert res.wire_mass_kg > 0.0
    assert res.wire_cost_usd > 0.0

    # Material cutting-speed ordering: Al > D2 > Tungsten Carbide
    al_res = analyze_wire_edm_4axis(WireEDM4AxisSpec('al_6061_t6', 40.0, 120.0, n_skim_passes=2))
    wc_res = analyze_wire_edm_4axis(WireEDM4AxisSpec('tungsten_carbide', 40.0, 120.0, n_skim_passes=2))
    d2_res = analyze_wire_edm_4axis(WireEDM4AxisSpec('d2_tool_steel', 40.0, 120.0, n_skim_passes=2))
    assert al_res.total_cycle_time_min < d2_res.total_cycle_time_min < wc_res.total_cycle_time_min


def test_open_flushing_high_wire_break_risk_and_json():
    risky = WireEDM4AxisSpec(
        material='inconel_718', workpiece_height_mm=160.0, contour_length_mm=100.0,
        wire_diameter_mm=0.10, n_skim_passes=0, taper_angle_deg=25.0,
        upper_guide_gap_mm=20.0, lower_guide_gap_mm=10.0, target_ra_um=0.5,
    )
    res = analyze_wire_edm_4axis(risky)
    assert res.flushing_efficiency < 0.55
    assert res.wire_break_risk_tier == 'HIGH'
    assert res.meets_ra_target is False
    assert len(res.warnings) >= 2

    blob = json.dumps(res.to_dict())
    assert '"wire_break_risk_tier": "HIGH"' in blob


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown material'):
        get_wedm_material('unobtanium')
    with pytest.raises(ValueError, match='wire_diameter_mm'):
        analyze_wire_edm_4axis(WireEDM4AxisSpec('d2_tool_steel', 40.0, 100.0, wire_diameter_mm=0.5))
    with pytest.raises(ValueError, match='n_skim_passes'):
        analyze_wire_edm_4axis(WireEDM4AxisSpec('d2_tool_steel', 40.0, 100.0, n_skim_passes=6))
    with pytest.raises(ValueError, match='program_plane_z_mm'):
        compute_4axis_uv_taper(40.0, 10.0, program_plane_z_mm=50.0)


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.cam.wire_edm_4axis; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
