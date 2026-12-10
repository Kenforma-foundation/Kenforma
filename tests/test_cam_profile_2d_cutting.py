"""Tests for 2D laser, waterjet, and wire-EDM kerf-compensated profile cutting."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.cam.profile_2d_cutting import (
    Profile2DCutResult,
    ProfileCutParams,
    generate_2d_profile_cut,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.cam.profile_2d_cutting import ProfileCutParams, generate_2d_profile_cut\n'
        'assert ProfileCutParams is not None and callable(generate_2d_profile_cut)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_square_outside_cut_expands_by_half_kerf():
    square = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
    params = ProfileCutParams(
        process='laser',
        kerf_width=2.0 * mm,
        feed_rate_mm_min=1200.0,
        lead_in_length=4.0 * mm,
        pierce_dwell_s=0.5,
    )
    res = generate_2d_profile_cut(square, params, cut_side='outside', program_number=7001)
    assert isinstance(res, Profile2DCutResult)
    assert res.kerf_offset_mm == pytest.approx(1.0)
    pts = np.asarray(res.compensated_polygon_xy_mm)
    assert pts[:, 0].min() == pytest.approx(-1.0)
    assert pts[:, 0].max() == pytest.approx(101.0)
    assert pts[:, 1].min() == pytest.approx(-1.0)
    assert pts[:, 1].max() == pytest.approx(101.0)
    # Perimeter = 4 * 102 = 408 mm, plus lead-in (4) + lead-out (4) = 416 mm
    assert res.cut_length_mm == pytest.approx(416.0)
    assert res.cycle_time_s == pytest.approx(0.5 + (416.0 / 1200.0) * 60.0)
    assert 'O7001' in res.gcode
    assert 'G04 P0.500' in res.gcode
    assert 'M03' in res.gcode and 'M05' in res.gcode
    assert res.to_dict()['has_gcode'] is True


def test_square_inside_hole_cut_shrinks_by_half_kerf():
    # Clockwise input should be normalized identically to CCW
    square_cw = [(0.0, 0.0), (0.0, 50.0), (50.0, 50.0), (50.0, 0.0)]
    params = ProfileCutParams(
        process='waterjet',
        kerf_width=1.0 * mm,
        feed_rate_mm_min=600.0,
        lead_in_length=2.5 * mm,
        pierce_dwell_s=1.2,
    )
    res = generate_2d_profile_cut(square_cw, params, cut_side='inside', program_number=7002)
    assert res.kerf_offset_mm == pytest.approx(0.5)
    pts = np.asarray(res.compensated_polygon_xy_mm)
    assert pts[:, 0].min() == pytest.approx(0.5)
    assert pts[:, 0].max() == pytest.approx(49.5)
    assert pts[:, 1].min() == pytest.approx(0.5)
    assert pts[:, 1].max() == pytest.approx(49.5)
    # Perimeter = 4 * 49 = 196 mm, plus 2 * 2.5 = 201 mm
    assert res.cut_length_mm == pytest.approx(201.0)
    assert 'WATERJET' in res.gcode
    assert 'M03' in res.gcode and 'M05' in res.gcode


def test_all_three_processes_gcode_tokens_and_wire_edm_mcodes():
    tri = [(0.0, 0.0), (40.0, 0.0), (20.0, 30.0)]
    for proc, on_tok, off_tok in [
        ('laser', 'M03', 'M05'),
        ('waterjet', 'M03', 'M05'),
        ('wire_edm', 'M60', 'M61'),
    ]:
        p = ProfileCutParams(
            process=proc,
            kerf_width=0.3 * mm,
            feed_rate_mm_min=300.0,
            lead_in_length=2.0 * mm,
            pierce_dwell_s=0.25,
        )
        res = generate_2d_profile_cut(tri, p, cut_side='outside')
        assert res.process == proc
        assert proc.upper() in res.gcode
        assert on_tok in res.gcode
        assert off_tok in res.gcode
        assert 'G04 P0.250' in res.gcode
        assert 'G00 ' in res.gcode and 'G01 ' in res.gcode


def test_inch_mm_pint_parity():
    square = [(0.0, 0.0), (80.0, 0.0), (80.0, 60.0), (0.0, 60.0)]
    r_mm = generate_2d_profile_cut(
        square,
        ProfileCutParams(process='wire_edm', kerf_width=2.54 * mm, feed_rate_mm_min=200.0, lead_in_length=5.08 * mm),
        cut_side='outside',
    )
    r_in = generate_2d_profile_cut(
        square,
        ProfileCutParams(process='wire_edm', kerf_width=0.1 * inch, feed_rate_mm_min=200.0, lead_in_length=0.2 * inch),
        cut_side='outside',
    )
    assert r_in.kerf_offset_mm == pytest.approx(r_mm.kerf_offset_mm, rel=1e-9)
    assert r_in.cut_length_mm == pytest.approx(r_mm.cut_length_mm, rel=1e-9)
    assert r_in.cycle_time_s == pytest.approx(r_mm.cycle_time_s, rel=1e-9)


def test_validation_refusals():
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    with pytest.raises(TypeError, match='Pint length Quantity'):
        ProfileCutParams(kerf_width=0.2)
    with pytest.raises(TypeError, match='Pint length Quantity'):
        ProfileCutParams(lead_in_length=3.0)
    with pytest.raises(ValueError, match='process'):
        ProfileCutParams(process='plasma')
    with pytest.raises(ValueError, match='feed_rate_mm_min'):
        ProfileCutParams(feed_rate_mm_min=0.0)
    with pytest.raises(ValueError, match='pierce_dwell_s'):
        ProfileCutParams(pierce_dwell_s=-0.1)

    p = ProfileCutParams(kerf_width=0.2 * mm, lead_in_length=1.0 * mm)
    with pytest.raises(ValueError, match='cut_side'):
        generate_2d_profile_cut(square, p, cut_side='center')
    with pytest.raises(ValueError, match='collapses'):
        generate_2d_profile_cut(square, ProfileCutParams(kerf_width=12.0 * mm), cut_side='inside')
    with pytest.raises(ValueError, match='3 distinct'):
        generate_2d_profile_cut([(0.0, 0.0), (10.0, 0.0)], p)
