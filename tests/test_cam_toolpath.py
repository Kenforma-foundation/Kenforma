"""Tests for Sprint 16 Track 2: 2.5D/3-Axis CAM Toolpath & ISO G-Code Foundation.

Covers:
- Facing (bidirectional zigzag), outside/inside contouring, and pocket clearing
- Cycle-time estimation and gouge-free verification + gouge refusal
- Fanuc/GRBL ISO G-code emission in ``mm`` (G21) and ``inch`` (G20)
- Strict Pint ``TypeError`` refusals and geometric validation
- Fresh-subprocess zero-OCC import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.cam import (
    CuttingParams,
    EndMillTool,
    ToolpathMove,
    ToolpathOperation,
    compute_cycle_time_s,
    emit_gcode,
    generate_contour_toolpath,
    generate_facing_toolpath,
    generate_pocket_toolpath,
    verify_gouge_free,
)
from kenforma.units import inch, mm


def _tool() -> EndMillTool:
    return EndMillTool(
        tool_type='flat',
        diameter=6.0 * mm,
        flute_length=18.0 * mm,
        flutes=3,
        tool_number=2,
    )


def _params() -> CuttingParams:
    return CuttingParams(
        spindle_rpm=12000.0,
        feed_rate_mm_min=1200.0,
        plunge_rate_mm_min=300.0,
        stepdown=2.0 * mm,
        stepover_ratio=0.5,
        clearance_z=10.0 * mm,
        stock_to_leave=0.0 * mm,
    )


class TestCamToolpathGenerators:
    """Deterministic 2.5D/3-axis CAM toolpath & G-code tests."""

    def test_facing_zigzag_passes_cycle_time_and_gouge_check(self):
        op = generate_facing_toolpath(
            stock_x=40.0 * mm,
            stock_y=12.0 * mm,
            top_z=0.0 * mm,
            target_z=-4.0 * mm,
            tool=_tool(),
            params=_params(),
            name='FaceTop',
        )
        assert op.kind == 'facing'
        assert len(op.moves) > 10
        # Two Z levels (-2 mm and -4 mm)
        cut_zs = sorted({round(m.z_mm, 4) for m in op.moves if m.kind == 'linear'})
        assert cut_zs == [-4.0, -2.0]
        assert verify_gouge_free(op, -4.0 * mm) is True
        assert verify_gouge_free(op, -3.5 * mm) is False
        assert compute_cycle_time_s(op) > 1.0

    def test_contour_outside_and_inside_offset_geometry(self):
        square = [
            (0.0 * mm, 0.0 * mm),
            (30.0 * mm, 0.0 * mm),
            (30.0 * mm, 30.0 * mm),
            (0.0 * mm, 30.0 * mm),
        ]
        op_out = generate_contour_toolpath(
            square, 0.0 * mm, -2.0 * mm, _tool(), _params(), side='outside'
        )
        xs_out = [m.x_mm for m in op_out.moves if m.kind == 'linear']
        # Tool radius = 3 mm -> outside loop spans [-3, 33]
        assert math.isclose(min(xs_out), -3.0, abs_tol=1e-6)
        assert math.isclose(max(xs_out), 33.0, abs_tol=1e-6)

        op_in = generate_contour_toolpath(
            square, 0.0 * mm, -2.0 * mm, _tool(), _params(), side='inside'
        )
        xs_in = [m.x_mm for m in op_in.moves if m.kind == 'linear']
        # Inside loop spans [3, 27]
        assert math.isclose(min(xs_in), 3.0, abs_tol=1e-6)
        assert math.isclose(max(xs_in), 27.0, abs_tol=1e-6)
        assert verify_gouge_free(op_in, -2.0 * mm) is True

    def test_pocket_clearing_respects_bounds_and_stock_to_leave(self):
        params = CuttingParams(
            spindle_rpm=10000.0,
            feed_rate_mm_min=900.0,
            plunge_rate_mm_min=250.0,
            stepdown=2.5 * mm,
            stepover_ratio=0.5,
            clearance_z=15.0 * mm,
            stock_to_leave=0.5 * mm,
        )
        op = generate_pocket_toolpath(
            (0.0 * mm, 0.0 * mm),
            (30.0 * mm, 20.0 * mm),
            top_z=0.0 * mm,
            target_z=-5.0 * mm,
            tool=_tool(),
            params=params,
            name='MainPocket',
        )
        # Inset = radius (3.0) + stock_to_leave (0.5) = 3.5 mm -> X in [3.5, 26.5], Y in [3.5, 16.5]
        lin = [m for m in op.moves if m.kind == 'linear']
        assert math.isclose(min(m.x_mm for m in lin), 3.5, abs_tol=1e-6)
        assert math.isclose(max(m.x_mm for m in lin), 26.5, abs_tol=1e-6)
        assert math.isclose(min(m.y_mm for m in lin), 3.5, abs_tol=1e-6)
        assert math.isclose(max(m.y_mm for m in lin), 16.5, abs_tol=1e-6)
        # Floor stays at target_z + stock_to_leave = -4.5 mm
        assert verify_gouge_free(op, -4.5 * mm) is True
        assert verify_gouge_free(op, -4.0 * mm) is False

    def test_emit_gcode_mm_and_inch_headers_and_footers(self):
        op = generate_facing_toolpath(
            1.0 * inch, 0.5 * inch, 0.0 * mm, -2.0 * mm, _tool(), _params(), name='FaceInch'
        )
        g_mm = emit_gcode([op], program_number=2025, units='mm')
        assert g_mm.startswith('%\nO2025\nG21 G90 G17 G40 G49 G80\n')
        assert 'T2 M06' in g_mm
        assert 'M03 S12000' in g_mm
        assert 'G00 ' in g_mm and 'G01 ' in g_mm
        assert g_mm.endswith('M05\nM30\n%\n')

        g_in = emit_gcode(op, program_number=1001, units='inch')
        assert 'G20 G90 G17 G40 G49 G80' in g_in

    def test_gouge_detection_catches_rogue_move(self):
        bad_op = ToolpathOperation(
            name='Bad',
            kind='facing',
            tool=_tool(),
            params=_params(),
            moves=(
                ToolpathMove('rapid', 0.0, 0.0, 10.0),
                ToolpathMove('plunge', 0.0, 0.0, -5.2, 300.0),
            ),
            target_z_mm=-5.0,
            floor_z_mm=-5.0,
        )
        assert verify_gouge_free(bad_op, -5.0 * mm) is False

    def test_pint_and_validation_refusals(self):
        with pytest.raises(TypeError):
            EndMillTool('flat', 6.0, 18.0 * mm)
        with pytest.raises(ValueError):
            EndMillTool('tapered', 6.0 * mm, 18.0 * mm)
        with pytest.raises(TypeError):
            CuttingParams(10000, 1000, 300, 2.0, 0.5, 10.0 * mm)
        with pytest.raises(ValueError):
            CuttingParams(10000, 1000, 300, 2.0 * mm, 1.5, 10.0 * mm)
        with pytest.raises(ValueError, match='exceeds pocket bounds'):
            generate_pocket_toolpath(
                (0 * mm, 0 * mm), (4 * mm, 4 * mm), 0 * mm, -2 * mm, _tool(), _params()
            )
        with pytest.raises(TypeError):
            verify_gouge_free(
                generate_facing_toolpath(20 * mm, 10 * mm, 0 * mm, -2 * mm, _tool(), _params()),
                -2.0,
            )


def test_fresh_subprocess_zero_occ_import_probe():
    code = (
        'import sys\n'
        'import kenforma.cam\n'
        'occ_loaded = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
        'assert not occ_loaded, f"Unexpected OCC imports: {occ_loaded}"\n'
        'print("ZERO_OCC_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_OK' in proc.stdout
