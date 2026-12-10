"""Tests for the Hertzian Elastic Contact Mechanics Engine."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.hertz_contact import (
    HertzContactResult,
    analyze_cylinder_contact,
    analyze_sphere_contact,
)
from kenforma.units import degree, inch, mm


def test_zero_occ_qt_opengl_gmsh_import_probe():
    """Importing kenforma.fem.hertz_contact must pull zero OCC, PyQt6, OpenGL, or gmsh."""
    code = (
        'import sys, kenforma.fem.hertz_contact; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL", "gmsh"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_sphere_contact_scaling_concave_race_and_ratios():
    """Sphere contact obeys p_max ~ F^(1/3), p_mean/p_max == 2/3, and concave race lowers stress."""
    r_f1 = analyze_sphere_contact(10.0 * mm, None, load_n=1000.0, allowable_contact_mpa=2500.0)
    r_f8 = analyze_sphere_contact(10.0 * mm, None, load_n=8000.0, allowable_contact_mpa=2500.0)
    assert isinstance(r_f1, HertzContactResult)
    assert r_f1.geometry == 'sphere_flat'
    assert r_f1.mean_contact_pressure_mpa / r_f1.max_contact_pressure_mpa == pytest.approx(2.0 / 3.0, rel=1e-9)
    assert r_f8.max_contact_pressure_mpa / r_f1.max_contact_pressure_mpa == pytest.approx(2.0, rel=1e-9)
    assert r_f1.max_subsurface_shear_mpa == pytest.approx(0.31 * r_f1.max_contact_pressure_mpa, rel=1e-9)
    assert r_f1.subsurface_shear_depth_mm == pytest.approx(0.48 * r_f1.contact_half_dimension_mm, rel=1e-9)
    assert r_f1.safety_factor == pytest.approx(2500.0 / r_f1.max_contact_pressure_mpa, rel=1e-9)

    # Sphere-in-concave-race has larger R* and lower contact pressure than sphere-on-flat
    r_concave = analyze_sphere_contact(10.0 * mm, -15.0 * mm, load_n=1000.0)
    r_convex = analyze_sphere_contact(10.0 * mm, 15.0 * mm, load_n=1000.0)
    assert r_concave.geometry == 'sphere_concave'
    assert r_convex.geometry == 'sphere_sphere'
    assert r_concave.max_contact_pressure_mpa < r_f1.max_contact_pressure_mpa < r_convex.max_contact_pressure_mpa

    decoded = json.loads(json.dumps(r_f1.to_dict()))
    assert decoded['geometry'] == 'sphere_flat'


def test_cylinder_contact_scaling_and_ratios():
    """Cylinder line contact obeys p_max ~ F^(1/2) and p_mean/p_max == pi/4."""
    c1 = analyze_cylinder_contact(15.0 * mm, 25.0 * mm, 20.0 * mm, load_n=2000.0)
    c4 = analyze_cylinder_contact(15.0 * mm, 25.0 * mm, 20.0 * mm, load_n=8000.0)
    assert c1.geometry == 'cylinder_cylinder'
    assert c1.mean_contact_pressure_mpa / c1.max_contact_pressure_mpa == pytest.approx(math.pi / 4.0, rel=1e-9)
    assert c4.max_contact_pressure_mpa / c1.max_contact_pressure_mpa == pytest.approx(2.0, rel=1e-9)
    assert c1.max_subsurface_shear_mpa == pytest.approx(0.30 * c1.max_contact_pressure_mpa, rel=1e-9)
    assert c1.subsurface_shear_depth_mm == pytest.approx(0.78 * c1.contact_half_dimension_mm, rel=1e-9)
    assert c1.approach_deflection_mm > 0.0


def test_inch_mm_parity_and_input_refusals():
    """Inch and mm inputs match exactly; bare floats and invalid concave radii raise."""
    s_in = analyze_sphere_contact(0.5 * inch, None, load_n=1500.0)
    s_mm = analyze_sphere_contact(12.7 * mm, None, load_n=1500.0)
    assert s_in.max_contact_pressure_mpa == pytest.approx(s_mm.max_contact_pressure_mpa, rel=1e-9)

    c_in = analyze_cylinder_contact(0.5 * inch, None, 1.0 * inch, load_n=3000.0)
    c_mm = analyze_cylinder_contact(12.7 * mm, None, 25.4 * mm, load_n=3000.0)
    assert c_in.max_contact_pressure_mpa == pytest.approx(c_mm.max_contact_pressure_mpa, rel=1e-9)

    with pytest.raises(TypeError):
        analyze_sphere_contact(10.0, None, load_n=1000.0)
    with pytest.raises(TypeError):
        analyze_sphere_contact(10.0 * degree, None, load_n=1000.0)
    with pytest.raises(ValueError, match='Concave'):
        analyze_sphere_contact(10.0 * mm, -8.0 * mm, load_n=1000.0)
    with pytest.raises(ValueError):
        analyze_cylinder_contact(10.0 * mm, None, 20.0 * mm, load_n=0.0)
    with pytest.raises(ValueError):
        analyze_sphere_contact(10.0 * mm, None, load_n=1000.0, nu1=0.5)
