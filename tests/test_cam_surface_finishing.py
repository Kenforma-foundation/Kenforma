"""Tests for Sprint 21 Track 2: 3-Axis Ball-Endmill Surface Finishing & Rest-Machining.

Covers:
- Exact ball-cusp scallop height / stepover round-trip (mm & inch)
- Flat & domed/curved heightfield 3-axis raster finishing + mathematical
  gouge-free verification (every ball center >= R from every surface sample)
- Rest-machining concave pocket corner detection (rough vs finish ball cutter)
- Strict Pint ``TypeError`` refusals & validation
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.cam import CuttingParams, EndMillTool
from kenforma.cam.surface_finishing import (
    compute_scallop_height,
    compute_scallop_stepover,
    detect_rest_machining_regions,
    generate_3axis_raster_finishing,
)
from kenforma.units import inch, mm


def _ball_tool(d_mm: float = 6.0) -> EndMillTool:
    return EndMillTool('ball', d_mm * mm, 20.0 * mm, flutes=2, tool_number=5)


def _params() -> CuttingParams:
    return CuttingParams(
        spindle_rpm=15000.0,
        feed_rate_mm_min=1500.0,
        plunge_rate_mm_min=300.0,
        stepdown=1.0 * mm,
        stepover_ratio=0.25,
        clearance_z=25.0 * mm,
        stock_to_leave=0.0 * mm,
    )


class TestSurfaceFinishingAndRestMachining:
    """Scallop math, 3-axis drop-cutter raster finishing, and rest-machining tests."""

    def test_scallop_stepover_and_height_exact_roundtrip(self):
        r = 5.0 * mm
        h_target = 0.05 * mm
        s = compute_scallop_stepover(r, h_target)
        h_back = compute_scallop_height(r, s)
        assert math.isclose(h_back.to(mm).magnitude, 0.05, rel_tol=1e-12)
        # Analytical: s = 2 * sqrt(2*5*0.05 - 0.05^2) = 2 * sqrt(0.4975) ~= 1.41067 mm
        assert math.isclose(s.to(mm).magnitude, 2.0 * math.sqrt(0.4975), rel_tol=1e-12)

        # Works seamlessly with inch Quantities
        s_in = compute_scallop_stepover(0.25 * inch, 0.002 * inch)
        assert math.isclose(compute_scallop_height(0.25 * inch, s_in).to(inch).magnitude, 0.002, rel_tol=1e-12)

    def test_3axis_raster_finishing_on_curved_dome_is_gouge_free(self):
        xs = np.linspace(0.0, 20.0, 21)
        ys = np.linspace(0.0, 10.0, 11)
        X, Y = np.meshgrid(xs, ys)
        # Smooth convex dome peaking at z = 8 mm in the center
        Z = 8.0 * np.exp(-((X - 10.0) ** 2 + (Y - 5.0) ** 2) / 30.0)

        ball = _ball_tool(d_mm=6.0)
        res = generate_3axis_raster_finishing(
            Z, xs, ys, ball, _params(), target_scallop_height=0.1 * mm, raster_axis='x'
        )
        assert res.pass_count >= 5
        assert res.max_scallop_mm <= 0.1 + 1e-6
        assert res.cycle_time_s > 0.5
        assert res.gcode is not None and 'G01 ' in res.gcode
        assert res.to_dict()['has_gcode'] is True

        # Mathematical gouge-free guarantee: every cutting move's ball center (x, y, z_tip + R)
        # must stay at distance >= R - 1e-5 from every surface sample point (X, Y, Z)
        r_mm = ball.radius_mm
        surf_pts = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
        for mv in res.operation.moves:
            if mv.kind == 'linear':
                center = np.array([mv.x_mm, mv.y_mm, mv.z_mm + r_mm])
                min_dist = float(np.min(np.linalg.norm(surf_pts - center, axis=1)))
                assert min_dist >= r_mm - 1e-5, f'Gouge detected: min_dist={min_dist} < R={r_mm}'

    def test_rest_machining_detects_concave_pocket_but_not_flat_surface(self):
        # 1. Flat surface -> zero rest stock
        z_flat = np.zeros((15, 15), dtype=float)
        r_flat = detect_rest_machining_regions(z_flat, 1.0, 1.0, 12.0 * mm, 4.0 * mm)
        assert r_flat.rest_cell_count == 0
        assert math.isclose(r_flat.max_rest_stock_mm, 0.0, abs_tol=1e-9)

        # 2. Concave 6 mm deep V-trough / narrow pocket -> 12 mm roughing ball cannot reach bottom,
        #    while 2 mm finishing ball reaches deep into the trough -> strong rest stock detected!
        z_pocket = np.full((15, 15), 6.0, dtype=float)
        z_pocket[5:10, 5:10] = 0.0
        r_pock = detect_rest_machining_regions(z_pocket, 1.0, 1.0, 12.0 * mm, 2.0 * mm)
        assert r_pock.rest_cell_count > 0
        assert r_pock.rest_area_mm2 > 0.0
        assert r_pock.max_rest_stock_mm > 1.0
        assert r_pock.to_dict()['rest_cell_count'] == r_pock.rest_cell_count

    def test_pint_and_validation_refusals(self):
        with pytest.raises(TypeError):
            compute_scallop_stepover(3.0, 0.05 * mm)
        with pytest.raises(TypeError):
            compute_scallop_height(3.0 * mm, 1.0)
        with pytest.raises(ValueError):
            compute_scallop_stepover(3.0 * mm, 5.0 * mm)

        flat_tool = EndMillTool('flat', 6.0 * mm, 20.0 * mm)
        z = np.zeros((5, 5), dtype=float)
        with pytest.raises(ValueError, match="tool_type='ball'"):
            generate_3axis_raster_finishing(z, np.arange(5.0), np.arange(5.0), flat_tool, _params(), 0.1 * mm)
        with pytest.raises(TypeError):
            detect_rest_machining_regions(z, 1.0, 1.0, 10.0, 4.0 * mm)
        with pytest.raises(ValueError, match='must exceed'):
            detect_rest_machining_regions(z, 1.0, 1.0, 4.0 * mm, 6.0 * mm)


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.cam.surface_finishing\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") '
        'or m == "PyQt6" or m.startswith("PyQt6.")]\n'
        'assert not bad, f"Unexpected OCC/PyQt6 imports: {bad}"\n'
        'print("ZERO_OCC_QT_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_OK' in proc.stdout
