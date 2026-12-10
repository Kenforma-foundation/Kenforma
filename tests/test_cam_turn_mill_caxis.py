"""Tests for CAM v14 turn-mill C-axis polar (G12.1) & cylindrical (G07.1)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.cam.turn_mill_caxis import (
    TURNMILL_MATERIALS,
    CylindricalWrapSpec,
    PolarPolygonSpec,
    plan_cylindrical_wrap_milling,
    plan_polar_polygon_milling,
)
from kenforma.units import inch, mm


def test_polar_g12_1_hex_and_wrench_flats() -> None:
    hex_res = plan_polar_polygon_milling(
        PolarPolygonSpec(
            stock_diameter=30.0 * mm,
            across_flats=22.0 * mm,
            flat_length=12.0 * mm,
            cutter_diameter=10.0 * mm,
            n_sides=6,
            flutes=4,
            axial_passes=2,
            material='al_6061_t6',
        )
    )
    assert hex_res.circumscribed_diameter_mm == pytest.approx(22.0 / math.cos(math.pi / 6.0), rel=1e-9)
    assert len(hex_res.physical_xc_waypoints) == 7
    assert any('G12.1' in line for line in hex_res.gcode_lines)
    assert any('G13.1' in line for line in hex_res.gcode_lines)
    assert hex_res.estimated_cycle_time_s > 0.0

    # Parallel wrench flats (n_sides=2)
    flat_res = plan_polar_polygon_milling(
        PolarPolygonSpec(
            stock_diameter=25.0 * mm,
            across_flats=19.0 * mm,
            flat_length=10.0 * mm,
            cutter_diameter=8.0 * mm,
            n_sides=2,
            material='steel_1045',
        )
    )
    assert len(flat_res.physical_xc_waypoints) == 4

    # Aggressive stainless cut with low power/C-axis cap triggers warnings
    over = plan_polar_polygon_milling(
        PolarPolygonSpec(
            stock_diameter=40.0 * mm,
            across_flats=26.0 * mm,
            flat_length=25.0 * mm,
            cutter_diameter=12.0 * mm,
            n_sides=4,
            material='stainless_316',
            live_tool_max_power_kw=1.0,
            max_c_axis_deg_s=10.0,
        )
    )
    assert not over.is_within_live_tool_limits
    assert any('exceeds live-tool limit' in w for w in over.warnings)
    assert any('Peak C-axis rate' in w for w in over.warnings)


def test_cylindrical_wrap_g07_1_mapping_and_gcode() -> None:
    r_cyl = 25.0  # D = 50 mm
    quarter_arc = 0.5 * math.pi * r_cyl
    waypoints = [(0.0, 0.0), (-20.0, 0.0), (-20.0, quarter_arc), (-40.0, quarter_arc)]
    res = plan_cylindrical_wrap_milling(
        CylindricalWrapSpec(
            cylinder_diameter=50.0 * mm,
            cutter_diameter=8.0 * mm,
            slot_depth=4.0 * mm,
            planar_waypoints_mm=waypoints,
            radial_passes=2,
            material='al_6061_t6',
        )
    )
    assert res.cylinder_radius_mm == pytest.approx(25.0, rel=1e-9)
    assert res.slot_bottom_diameter_mm == pytest.approx(42.0, rel=1e-9)
    # Unwrapped arc of pi*R/2 maps exactly to C = 90.0 deg
    assert res.zc_waypoints[2][1] == pytest.approx(90.0, rel=1e-9)
    assert res.total_c_sweep_deg == pytest.approx(90.0, rel=1e-9)
    assert res.total_path_length_mm == pytest.approx(40.0 + quarter_arc, rel=1e-9)
    assert any('G07.1 C25.000' in line for line in res.gcode_lines)
    assert any('G07.1 C0' in line for line in res.gcode_lines)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    p_mm = plan_polar_polygon_milling(
        PolarPolygonSpec(25.4 * mm, 19.05 * mm, 12.7 * mm, 6.35 * mm, n_sides=6)
    )
    p_in = plan_polar_polygon_milling(
        PolarPolygonSpec(1.0 * inch, 0.75 * inch, 0.5 * inch, 0.25 * inch, n_sides=6)
    )
    assert p_mm.cutting_power_kw == pytest.approx(p_in.cutting_power_kw, rel=1e-9)
    assert p_mm.peak_c_axis_deg_s == pytest.approx(p_in.peak_c_axis_deg_s, rel=1e-9)

    c_mm = plan_cylindrical_wrap_milling(
        CylindricalWrapSpec(50.8 * mm, 6.35 * mm, 2.54 * mm, [(0.0, 0.0), (-10.0, 10.0)])
    )
    c_in = plan_cylindrical_wrap_milling(
        CylindricalWrapSpec(2.0 * inch, 0.25 * inch, 0.1 * inch, [(0.0, 0.0), (-10.0, 10.0)])
    )
    assert c_mm.total_c_sweep_deg == pytest.approx(c_in.total_c_sweep_deg, rel=1e-9)

    for obj in (p_mm, c_mm):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['gcode_lines'], list)
        assert isinstance(payload['warnings'], list)
    assert len(TURNMILL_MATERIALS) >= 6

    with pytest.raises(TypeError):
        plan_polar_polygon_milling(PolarPolygonSpec(30.0, 22.0 * mm, 10.0 * mm, 8.0 * mm))
    with pytest.raises(ValueError):
        plan_polar_polygon_milling(PolarPolygonSpec(20.0 * mm, 22.0 * mm, 10.0 * mm, 8.0 * mm))
    with pytest.raises(ValueError):
        plan_cylindrical_wrap_milling(
            CylindricalWrapSpec(20.0 * mm, 6.0 * mm, 12.0 * mm, [(0.0, 0.0), (-5.0, 5.0)])
        )
    with pytest.raises(ValueError):
        plan_cylindrical_wrap_milling(
            CylindricalWrapSpec(40.0 * mm, 6.0 * mm, 2.0 * mm, [(0.0, 0.0)])
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.cam.turn_mill_caxis\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
