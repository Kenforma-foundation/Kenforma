"""Tests for OCC parametric NACA 4-digit wing / blade lofted airfoil builder."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.physics.occ_airfoil_wing import (
    OCCAirfoilWingResult,
    WingPlanformResult,
    airfoil_unit_area,
    build_airfoil_wing_occ,
    generate_naca4_coordinates,
    size_wing_planform,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.physics.occ_airfoil_wing import generate_naca4_coordinates, '
        'size_wing_planform, build_airfoil_wing_occ\n'
        'assert callable(build_airfoil_wing_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_naca4_coordinates_and_planform_sizing():
    sym = generate_naca4_coordinates('0012', n_points_per_surface=20)
    cam = generate_naca4_coordinates('2412', n_points_per_surface=20)
    assert len(sym) == 38
    assert airfoil_unit_area(sym) == pytest.approx(0.082, abs=0.005)
    assert max(p[1] for p in cam) > max(p[1] for p in sym)

    res = size_wing_planform(
        semi_span=600.0 * mm,
        root_chord=220.0 * mm,
        tip_chord=120.0 * mm,
        naca_code='2412',
        twist_deg=-2.0,
        airspeed_m_s=45.0,
        alpha_deg=4.0,
    )
    assert isinstance(res, WingPlanformResult)
    assert res.taper_ratio == pytest.approx(120.0 / 220.0)
    assert res.aspect_ratio > 6.0
    assert res.cl > 0.3
    assert res.l_over_d > 10.0
    assert res.root_bending_moment_nm > 0.0
    assert res.to_dict()['naca_code'] == '2412'


def test_inch_pint_parity_and_validation_refusals():
    r_mm = size_wing_planform(semi_span=508.0 * mm, root_chord=254.0 * mm, tip_chord=127.0 * mm)
    r_in = size_wing_planform(semi_span=20.0 * inch, root_chord=10.0 * inch, tip_chord=5.0 * inch)
    assert r_in.wing_area_m2 == pytest.approx(r_mm.wing_area_m2, rel=1e-6)
    assert r_in.root_bending_moment_nm == pytest.approx(r_mm.root_bending_moment_nm, rel=1e-6)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        size_wing_planform(semi_span=600.0)
    with pytest.raises(ValueError, match='4 digits'):
        generate_naca4_coordinates('24120')
    with pytest.raises(ValueError, match='thickness'):
        generate_naca4_coordinates('2400')


@pytest.mark.occ
def test_occ_airfoil_wing_loft_valid_exact_volume_and_bbox():
    res = build_airfoil_wing_occ(
        semi_span=500.0 * mm,
        root_chord=200.0 * mm,
        tip_chord=120.0 * mm,
        naca_code='2412',
        twist_deg=-2.0,
        sweep_le_deg=8.0,
        n_points_per_surface=24,
    )
    assert isinstance(res, OCCAirfoilWingResult)
    assert res.valid is True

    # Analytical frustum volume of linearly tapered airfoil loft: (L/3) * (A1 + A2 + sqrt(A1*A2))
    unit_a = airfoil_unit_area(generate_naca4_coordinates('2412', n_points_per_surface=24))
    a1 = unit_a * (200.0 ** 2)
    a2 = unit_a * (120.0 ** 2)
    expected_vol = (500.0 / 3.0) * (a1 + a2 + math.sqrt(a1 * a2))
    assert res.solid_volume_mm3 == pytest.approx(expected_vol, rel=0.03)

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (ymax - ymin) == pytest.approx(500.0, abs=1.0)
    assert (xmax - xmin) > 195.0
    assert (zmax - zmin) > 20.0
    assert res.to_dict()['valid'] is True
