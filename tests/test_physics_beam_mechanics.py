"""Tests for pure-Python + NumPy Euler-Bernoulli beam & column buckling engine."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.physics.beam_mechanics import (
    BeamAnalysisResult,
    ColumnBucklingResult,
    analyze_beam,
    analyze_column_buckling,
    circular_section,
    hollow_rect_section,
    i_beam_section,
    rect_section,
    tube_section,
)
from kenforma.units import degree, inch, mm


def test_cross_sections_and_ibeam_parallel_axis():
    rect = rect_section(20.0 * mm, 40.0 * mm)
    assert rect.area_mm2 == pytest.approx(800.0)
    assert rect.ixx_mm4 == pytest.approx((20.0 * 40.0**3) / 12.0)

    hrect = hollow_rect_section(40.0 * mm, 60.0 * mm, 5.0 * mm)
    assert hrect.area_mm2 == pytest.approx(40 * 60 - 30 * 50)

    circ = circular_section(20.0 * mm)
    assert circ.ixx_mm4 == pytest.approx(math.pi * 20.0**4 / 64.0)

    tube = tube_section(2.0 * inch, 0.25 * inch)
    assert tube.area_mm2 == pytest.approx(0.25 * math.pi * ((2.0 * 25.4) ** 2 - (1.5 * 25.4) ** 2))

    # I-beam: bf=100, h=200, tf=10, tw=8 -> hw=180
    ib = i_beam_section(100.0 * mm, 200.0 * mm, 10.0 * mm, 8.0 * mm)
    expected_ixx = (8.0 * 180.0**3) / 12.0 + 2.0 * ((100.0 * 10.0**3) / 12.0 + 1000.0 * 95.0**2)
    assert ib.ixx_mm4 == pytest.approx(expected_ixx, rel=1e-9)
    assert ib.section_modulus_x_mm3 == pytest.approx(expected_ixx / 100.0, rel=1e-9)


def test_beam_exact_analytical_formulas():
    sec = rect_section(25.0 * mm, 50.0 * mm)
    E_gpa = 200.0
    EI = E_gpa * 1000.0 * sec.ixx_mm4
    L = 1000.0
    P = 2000.0

    # 1. Cantilever point end: PL^3 / (3EI)
    c_end = analyze_beam(L * mm, sec, E_gpa, P, support_type='cantilever', load_type='point_end')
    assert isinstance(c_end, BeamAnalysisResult)
    assert c_end.max_deflection_mm == pytest.approx((P * L**3) / (3.0 * EI), rel=1e-9)
    assert c_end.max_moment_nm == pytest.approx(P * L / 1000.0, rel=1e-9)
    assert len(c_end.x_mm) == 21
    assert c_end.deflection_mm[-1] == pytest.approx(c_end.max_deflection_mm, rel=1e-9)

    # 2. Simply supported point center: PL^3 / (48EI)
    ss_mid = analyze_beam(L * mm, sec, E_gpa, P, support_type='simply_supported', load_type='point_center')
    assert ss_mid.max_deflection_mm == pytest.approx((P * L**3) / (48.0 * EI), rel=1e-9)
    assert ss_mid.max_moment_nm == pytest.approx(P * L / 4000.0, rel=1e-9)

    # 3. Simply supported uniform UDL: 5*w*L^4 / (384EI) = 5*P*L^3 / (384EI)
    ss_udl = analyze_beam(L * mm, sec, E_gpa, P, support_type='simply_supported', load_type='uniform_udl')
    assert ss_udl.max_deflection_mm == pytest.approx((5.0 * P * L**3) / (384.0 * EI), rel=1e-9)
    assert ss_udl.max_moment_nm == pytest.approx(P * L / 8000.0, rel=1e-9)
    assert ss_udl.to_dict()['support_type'] == 'simply_supported'

    with pytest.raises(ValueError, match='invalid'):
        analyze_beam(L * mm, sec, E_gpa, P, support_type='simply_supported', load_type='point_end')


def test_column_buckling_euler_vs_johnson():
    sec = circular_section(20.0 * mm)  # r = d/4 = 5 mm
    # Long slender column: L=1000 mm -> KL/r = 200 > Cc (~126 for E=200 GPa, Sy=250 MPa) -> Euler
    euler_res = analyze_column_buckling(1000.0 * mm, sec, 200.0, 250.0, 5000.0, end_condition='pinned_pinned')
    assert isinstance(euler_res, ColumnBucklingResult)
    assert euler_res.regime == 'euler'
    expected_pcr = (math.pi**2 * 200_000.0 * sec.ixx_mm4) / (1000.0**2)
    assert euler_res.critical_load_n == pytest.approx(expected_pcr, rel=1e-9)
    assert euler_res.safety_factor == pytest.approx(expected_pcr / 5000.0, rel=1e-9)

    # Short/intermediate column: L=300 mm -> KL/r = 60 < Cc -> Johnson parabolic
    john_res = analyze_column_buckling(300.0 * mm, sec, 200.0, 250.0, 20000.0, end_condition='pinned_pinned')
    assert john_res.regime == 'johnson'
    assert john_res.critical_stress_mpa < 250.0
    assert john_res.to_dict()['regime'] == 'johnson'

    # Fixed-fixed (K=0.5) has 4x higher Euler critical load than pinned-pinned (K=1.0)
    ff_res = analyze_column_buckling(1000.0 * mm, sec, 200.0, 250.0, 5000.0, end_condition='fixed_fixed')
    assert ff_res.effective_length_factor_k == pytest.approx(0.5)
    assert ff_res.critical_load_n > euler_res.critical_load_n


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        rect_section(20.0, 40.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        circular_section(20.0 * degree)
    sec = rect_section(20.0 * mm, 40.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_beam(1000.0, sec, 200.0, 1000.0)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_column_buckling(1000.0, sec, 200.0, 250.0, 1000.0)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.physics.beam_mechanics import rect_section, analyze_beam, analyze_column_buckling\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
