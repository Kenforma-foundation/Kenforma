"""Tests for kenforma.cam.swarf_5axis (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.cam.swarf_5axis import (
    generate_5axis_swarf_toolpath,
    smooth_tool_axes_slerp,
)
from kenforma.units import degree, inch, mm


def _conical_arc_curves(n: int = 17, r_bot: float = 40.0, r_top: float = 30.0, height: float = 25.0):
    """Quarter-circle conical ruled flank (developable, zero twist gouge)."""
    angles = np.linspace(0.0, 0.5 * math.pi, n)
    lower = np.column_stack([r_bot * np.cos(angles), r_bot * np.sin(angles), np.zeros(n)])
    upper = np.column_stack([r_top * np.cos(angles), r_top * np.sin(angles), np.full(n, height)])
    return lower, upper


class TestSwarf5AxisToolpath:
    def test_conical_flank_offset_rtcp_gcode_and_kinematics(self) -> None:
        lower, upper = _conical_arc_curves(n=17, r_bot=40.0, r_top=30.0, height=25.0)
        res = generate_5axis_swarf_toolpath(
            lower,
            upper,
            tool_diameter=10.0 * mm,
            flute_length=35.0 * mm,
            side='right',
            kinematics='trunnion_AC',
            smoothing_passes=0,
        )
        assert len(res.points) == 17
        assert res.gouge_free is True
        assert res.flute_coverage_ok is True
        assert res.rotary_limit_ok is True
        assert res.warnings == ()

        # Every axis is unit-norm and every tip is offset outward by R = 5.0 mm
        expected_ruling = math.hypot(10.0, 25.0)
        for pt, lo in zip(res.points, lower):
            assert math.sqrt(sum(c * c for c in pt.axis)) == pytest.approx(1.0, abs=1e-9)
            offset_dist = math.dist(pt.tip_mm, tuple(lo))
            assert offset_dist == pytest.approx(5.0, abs=1e-6)
            assert pt.ruling_length_mm == pytest.approx(expected_ruling, rel=1e-6)

        # RTCP G-code tokens
        assert 'G43.4 H01' in res.gcode
        assert 'G49' in res.gcode
        assert 'M30' in res.gcode
        assert 'A' in res.gcode and 'C' in res.gcode

        # head_BC uses B/C rotary axes and continuous C unwrapping
        res_bc = generate_5axis_swarf_toolpath(
            lower, upper, 10.0 * mm, 35.0 * mm, kinematics='head_BC', smoothing_passes=0,
        )
        assert 'B' in res_bc.gcode and 'C' in res_bc.gcode

        # JSON roundtrip
        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_slerp_smoothing_reduces_angular_step_and_preserves_endpoints(self) -> None:
        # Step-kinked tool axis sequence
        raw = np.array([
            [0.0, 0.0, 1.0],
            [0.0, 0.0, 1.0],
            [0.5, 0.0, math.sqrt(0.75)],
            [0.5, 0.0, math.sqrt(0.75)],
            [0.5, 0.0, math.sqrt(0.75)],
        ])
        smoothed = smooth_tool_axes_slerp(raw, passes=4, weight=0.6)
        assert np.allclose(smoothed[0], raw[0], atol=1e-12)
        assert np.allclose(smoothed[-1], raw[-1], atol=1e-12)
        norms = np.linalg.norm(smoothed, axis=1)
        assert np.allclose(norms, 1.0, atol=1e-12)
        raw_step = float(np.max(np.degrees(np.arccos(np.clip(np.sum(raw[:-1] * raw[1:], axis=1), -1.0, 1.0)))))
        sm_step = float(np.max(np.degrees(np.arccos(np.clip(np.sum(smoothed[:-1] * smoothed[1:], axis=1), -1.0, 1.0)))))
        assert sm_step < raw_step

    def test_flute_short_and_rotary_limit_warnings_and_pint_refusals(self) -> None:
        lower, upper = _conical_arc_curves(n=9, r_bot=40.0, r_top=30.0, height=30.0)
        warned = generate_5axis_swarf_toolpath(
            lower,
            upper,
            tool_diameter=10.0 * mm,
            flute_length=15.0 * mm,  # shorter than ~31.6 mm ruling
            feed_mm_min=6000.0,
            max_rotary_deg_per_sec=10.0,  # artificially tight rotary limit
        )
        assert warned.flute_coverage_ok is False
        assert warned.rotary_limit_ok is False
        assert any('Flute length' in w for w in warned.warnings)
        assert any('rotary velocity' in w for w in warned.warnings)

        # Inch/mm Pint parity
        r_in = generate_5axis_swarf_toolpath(lower, upper, 0.5 * inch, 2.0 * inch)
        r_mm = generate_5axis_swarf_toolpath(lower, upper, 12.7 * mm, 50.8 * mm)
        assert r_in.total_path_length_mm == pytest.approx(r_mm.total_path_length_mm, rel=1e-9)

        with pytest.raises(TypeError, match='Pint length Quantity'):
            generate_5axis_swarf_toolpath(lower, upper, 10.0, 35.0 * mm)
        with pytest.raises(TypeError, match='length dimensionality'):
            generate_5axis_swarf_toolpath(lower, upper, 10.0 * degree, 35.0 * mm)
        with pytest.raises(ValueError, match='kinematics'):
            generate_5axis_swarf_toolpath(lower, upper, 10.0 * mm, 35.0 * mm, kinematics='xyz_only')
        with pytest.raises(ValueError, match='same shape'):
            generate_5axis_swarf_toolpath(lower, upper[:-1], 10.0 * mm, 35.0 * mm)


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.cam.swarf_5axis import generate_5axis_swarf_toolpath; "
            "from kenforma.units import mm; "
            "r = generate_5axis_swarf_toolpath([[0,0,0],[20,0,0]], [[0,0,15],[20,0,15]], 8.0*mm, 20.0*mm); "
            "assert 'G43.4' in r.gcode; "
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
