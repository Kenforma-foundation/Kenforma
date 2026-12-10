"""Tests for CAM v11: Multi-Setup Tool-Reach / Holder Clearance & Gage-Length Stability."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.cam.tool_reach_collision import (
    ToolAssemblySpec,
    WallObstacleSpec,
    check_tool_reach_clearance,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing tool_reach_collision in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.cam.tool_reach_collision\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_clean_pocket_reach_with_relieved_neck_passes() -> None:
    """Relieved neck clears deep pocket wall with low L/D and zero tilt relief needed."""
    asm = ToolAssemblySpec(
        tool_diameter=10.0 * mm, flute_length=15.0 * mm,
        neck_diameter=9.2 * mm, neck_length=20.0 * mm,
        shank_diameter=10.0 * mm, stickout_length=38.0 * mm,
        holder_nose_diameter=26.0 * mm, holder_taper_deg=4.5,
        material='carbide',
    )
    obs = [WallObstacleSpec('PocketWall', radial_distance=6.0 * mm, z_bottom=0.0 * mm, z_top=32.0 * mm)]
    res = check_tool_reach_clearance(asm, obs, min_required_clearance=0.5 * mm)
    assert res.collision_detected is False
    assert res.min_clearance_mm == pytest.approx(1.0, rel=1e-9)  # 6.0 - 5.0 flute radius
    assert res.min_tilt_relief_deg == 0.0
    assert res.chatter_risk_grade == 'LOW'
    assert res.passes_check is True

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['passes_check'] is True


def test_holder_collision_triggers_required_stickout_and_5axis_tilt_relief() -> None:
    """Short stickout causes holder collision on tall wall; computes exact stickout & tilt."""
    asm = ToolAssemblySpec(
        tool_diameter=10.0 * mm, flute_length=15.0 * mm,
        stickout_length=30.0 * mm, holder_nose_diameter=32.0 * mm,
        holder_taper_deg=4.5, material='carbide',
    )
    obs = [WallObstacleSpec('TallBoss', radial_distance=10.0 * mm, z_bottom=0.0 * mm, z_top=45.0 * mm)]
    res = check_tool_reach_clearance(asm, obs, min_required_clearance=1.0 * mm, holder_axial_margin=2.0 * mm)
    assert res.collision_detected is True
    assert res.governing_segment == 'holder'
    assert res.min_clearance_mm < 0.0
    assert res.required_stickout_mm == pytest.approx(47.0, rel=1e-9)
    assert res.min_tilt_relief_deg > 0.0
    assert res.passes_check is False


def test_chatter_risk_grades_and_inch_mm_parity() -> None:
    """High L/D flags HIGH chatter risk; equivalent inch & mm inputs match identically."""
    asm_mm = ToolAssemblySpec(
        tool_diameter=12.7 * mm, flute_length=25.4 * mm, stickout_length=101.6 * mm,
        holder_nose_diameter=38.1 * mm, holder_length=50.8 * mm, material='hss',
    )
    asm_in = ToolAssemblySpec(
        tool_diameter=0.5 * inch, flute_length=1.0 * inch, stickout_length=4.0 * inch,
        holder_nose_diameter=1.5 * inch, holder_length=2.0 * inch, material='hss',
    )
    r_mm = check_tool_reach_clearance(asm_mm, [WallObstacleSpec('W', 25.4 * mm, 0.0 * mm, 76.2 * mm)])
    r_in = check_tool_reach_clearance(asm_in, [WallObstacleSpec('W', 1.0 * inch, 0.0 * inch, 3.0 * inch)])

    assert r_mm.l_over_d_ratio == pytest.approx(8.0, rel=1e-9)
    assert r_mm.chatter_risk_grade == 'HIGH'
    assert r_in.min_clearance_mm == pytest.approx(r_mm.min_clearance_mm, rel=1e-9)
    assert r_in.gage_length_mm == pytest.approx(r_mm.gage_length_mm, rel=1e-9)


def test_refusals_pint_types_and_invalid_geometry() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        ToolAssemblySpec(10.0, 15.0 * mm, 35.0 * mm)
    with pytest.raises(TypeError):
        ToolAssemblySpec(10.0 * degree, 15.0 * mm, 35.0 * mm)
    with pytest.raises(ValueError, match='stickout_length'):
        ToolAssemblySpec(10.0 * mm, 40.0 * mm, 30.0 * mm)
    with pytest.raises(ValueError, match='neck_diameter'):
        ToolAssemblySpec(10.0 * mm, 15.0 * mm, 35.0 * mm, neck_diameter=12.0 * mm)
    with pytest.raises(ValueError, match='z_top'):
        WallObstacleSpec('W', 10.0 * mm, 20.0 * mm, 10.0 * mm)
