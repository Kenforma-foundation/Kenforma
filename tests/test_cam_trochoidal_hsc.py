"""Tests for kenforma.cam.trochoidal_hsc (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.cam.trochoidal_hsc import (
    generate_trochoidal_slot_toolpath,
    optimize_radial_chip_thinning,
)
from kenforma.units import degree, inch, mm


class TestRadialChipThinning:
    def test_engagement_angle_chip_thinning_and_deflection(self) -> None:
        # 10% radial engagement: a_e = 1.0 mm on D = 10.0 mm
        res = optimize_radial_chip_thinning(
            tool_diameter=10.0 * mm,
            radial_doc=1.0 * mm,
            axial_doc=15.0 * mm,
            tool_stickout=28.0 * mm,
            flutes=5,
            material='steel_4140',
        )
        expected_theta = math.degrees(math.acos(1.0 - 0.2))
        expected_rctf = 10.0 / (2.0 * math.sqrt(1.0 * 9.0))
        assert res.engagement_angle_deg == pytest.approx(expected_theta, rel=1e-9)
        assert res.chip_thinning_factor == pytest.approx(expected_rctf, rel=1e-9)
        assert res.adjusted_feed_mm_min == pytest.approx(
            res.nominal_feed_mm_min * expected_rctf, rel=1e-9
        )
        assert res.mrr_cm3_min > 0.0
        assert res.spindle_power_kw > 0.0
        assert res.deflection_ok is True
        assert res.warnings == ()

        # At 50%+ radial engagement (a_e = 6 mm on D = 10 mm), RCTF == 1.0
        heavy = optimize_radial_chip_thinning(
            tool_diameter=10.0 * mm,
            radial_doc=6.0 * mm,
            axial_doc=15.0 * mm,
            tool_stickout=28.0 * mm,
            flutes=5,
        )
        assert heavy.chip_thinning_factor == pytest.approx(1.0, rel=1e-9)

        # Long stickout triggers deflection warning
        long_tool = optimize_radial_chip_thinning(
            tool_diameter=6.0 * mm,
            radial_doc=1.0 * mm,
            axial_doc=12.0 * mm,
            tool_stickout=65.0 * mm,
            flutes=4,
            material='stainless_316l',
        )
        assert long_tool.deflection_ok is False
        assert any('deflection' in w for w in long_tool.warnings)

        # Inch/mm Pint parity
        r_in = optimize_radial_chip_thinning(0.5 * inch, 0.05 * inch, 0.5 * inch, 1.5 * inch, 4)
        r_mm = optimize_radial_chip_thinning(12.7 * mm, 1.27 * mm, 12.7 * mm, 38.1 * mm, 4)
        assert r_in.adjusted_feed_mm_min == pytest.approx(r_mm.adjusted_feed_mm_min, rel=1e-9)
        assert r_in.tool_deflection_mm == pytest.approx(r_mm.tool_deflection_mm, rel=1e-9)

        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_chip_thinning_refusals(self) -> None:
        with pytest.raises(TypeError, match='Pint length Quantity'):
            optimize_radial_chip_thinning(10.0, 1.0 * mm, 10.0 * mm, 30.0 * mm, 4)
        with pytest.raises(TypeError, match='length dimensionality'):
            optimize_radial_chip_thinning(10.0 * degree, 1.0 * mm, 10.0 * mm, 30.0 * mm, 4)
        with pytest.raises(ValueError, match='cannot exceed tool_diameter'):
            optimize_radial_chip_thinning(10.0 * mm, 12.0 * mm, 10.0 * mm, 30.0 * mm, 4)
        with pytest.raises(ValueError, match='Unknown HSC material'):
            optimize_radial_chip_thinning(10.0 * mm, 1.0 * mm, 10.0 * mm, 30.0 * mm, 4, material='mithril')


class TestTrochoidalSlotToolpath:
    def test_climb_and_conventional_gcode_and_loop_geometry(self) -> None:
        climb = generate_trochoidal_slot_toolpath(
            slot_length=60.0 * mm,
            slot_width=16.0 * mm,
            slot_depth=12.0 * mm,
            tool_diameter=10.0 * mm,
            stepover=1.5 * mm,
            axial_doc=6.0 * mm,
            climb=True,
        )
        assert climb.trochoid_radius_mm == pytest.approx(3.0, rel=1e-9)
        assert climb.n_z_levels == 2
        assert climb.total_loops == climb.n_z_levels * climb.n_loops_per_level
        assert 'G03 ' in climb.gcode
        assert 'G01 ' in climb.gcode
        assert 'M30' in climb.gcode

        conv = generate_trochoidal_slot_toolpath(
            slot_length=60.0 * mm,
            slot_width=16.0 * mm,
            slot_depth=12.0 * mm,
            tool_diameter=10.0 * mm,
            stepover=1.5 * mm,
            axial_doc=6.0 * mm,
            climb=False,
        )
        assert 'G02 ' in conv.gcode

        with pytest.raises(ValueError, match='must exceed tool_diameter'):
            generate_trochoidal_slot_toolpath(50 * mm, 10 * mm, 10 * mm, 10 * mm, 1 * mm, 5 * mm)

        payload = climb.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.cam.trochoidal_hsc import "
            "optimize_radial_chip_thinning, generate_trochoidal_slot_toolpath; "
            "from kenforma.units import mm; "
            "assert 'G03' in generate_trochoidal_slot_toolpath(40*mm, 14*mm, 8*mm, 8*mm, 1*mm, 8*mm).gcode; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
