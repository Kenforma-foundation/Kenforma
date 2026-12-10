"""Tests for OCC B-Rep curved pipe-run swept solid and Darcy-Weisbach hydraulic bridge."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.routing.occ_pipe_builder import PipeRunBRepResult, build_pipe_run_and_analyze
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.routing.occ_pipe_builder import PipeRunBRepResult, build_pipe_run_and_analyze\n'
        'assert PipeRunBRepResult is not None and callable(build_pipe_run_and_analyze)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_pint_and_geometry_validation_refusals():
    pts = [(0.0, 0.0, 0.0), (200.0, 0.0, 0.0), (200.0, 200.0, 0.0)]
    with pytest.raises(TypeError, match='Pint length Quantity'):
        build_pipe_run_and_analyze(pts, 25.0, 2.5 * mm, 20.0)
    with pytest.raises(TypeError, match='Pint length Quantity'):
        build_pipe_run_and_analyze(pts, 25.0 * mm, 2.5, 20.0)
    with pytest.raises(ValueError, match='wall_thickness'):
        build_pipe_run_and_analyze(pts, 25.0 * mm, 12.5 * mm, 20.0)
    with pytest.raises(ValueError, match='at least 2 waypoints'):
        build_pipe_run_and_analyze([(0.0, 0.0, 0.0)], 25.0 * mm, 2.5 * mm, 20.0)
    with pytest.raises(ValueError, match='bend_radius'):
        build_pipe_run_and_analyze(pts, 25.0 * mm, 2.5 * mm, 20.0, bend_radius=10.0 * mm)
    with pytest.raises(ValueError, match='too short'):
        build_pipe_run_and_analyze([(0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (20.0, 20.0, 0.0)], 25.0 * mm, 2.5 * mm, 20.0)


@pytest.mark.occ
def test_occ_l_shaped_pipe_run_valid_volume_and_hydraulics():
    pts = [(0.0, 0.0, 0.0), (200.0, 0.0, 0.0), (200.0, 200.0, 0.0)]
    od = 25.0 * mm
    wall = 2.5 * mm
    bend_r = 40.0 * mm

    res = build_pipe_run_and_analyze(
        waypoints_mm=pts,
        outer_diameter=od,
        wall_thickness=wall,
        flow_rate_lpm=30.0,
        fluid='water_20c',
        bend_radius=bend_r,
    )
    assert isinstance(res, PipeRunBRepResult)
    assert res.valid is True

    # Exact centerline length = (200 - 40) + (pi/2 * 40) + (200 - 40)
    expected_len = 320.0 + 0.5 * math.pi * 40.0
    assert res.centerline_length_mm == pytest.approx(expected_len, rel=1e-6)

    # Exact analytical hollow pipe volume by Pappus's theorem
    r_out, r_in = 12.5, 10.0
    expected_vol = math.pi * (r_out ** 2 - r_in ** 2) * expected_len
    assert res.solid_volume_mm3 == pytest.approx(expected_vol, rel=0.02)
    assert res.internal_fluid_volume_mm3 == pytest.approx(math.pi * (r_in ** 2) * expected_len, rel=1e-6)

    hyd = res.hydraulic_result
    assert hyd.total_pressure_drop_kpa > 0.0
    assert hyd.major_loss_kpa > 0.0
    assert hyd.minor_loss_kpa > 0.0
    assert hyd.max_reynolds > 0.0

    d = res.to_dict()
    assert d['valid'] is True
    assert d['hydraulic_result']['total_pressure_drop_kpa'] > 0.0


@pytest.mark.occ
def test_occ_pipe_run_inch_pint_parity():
    pts = [(0.0, 0.0, 0.0), (254.0, 0.0, 0.0)]
    r_mm = build_pipe_run_and_analyze(pts, 25.4 * mm, 2.54 * mm, 20.0)
    r_in = build_pipe_run_and_analyze(pts, 1.0 * inch, 0.1 * inch, 20.0)
    assert r_in.valid is True
    assert r_in.solid_volume_mm3 == pytest.approx(r_mm.solid_volume_mm3, rel=1e-5)
    assert r_in.hydraulic_result.total_pressure_drop_kpa == pytest.approx(
        r_mm.hydraulic_result.total_pressure_drop_kpa, rel=1e-6
    )
