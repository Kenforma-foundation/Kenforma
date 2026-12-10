"""Tests for FEM v7: Linear Elastic Fracture Mechanics (LEFM) & Paris Law Engine."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.fracture_mechanics import (
    FRACTURE_PRESETS,
    ParisLifeResult,
    SIFResult,
    compute_stress_intensity_factor,
    integrate_paris_crack_growth,
)
from kenforma.units import degree, inch, mm


def test_import_hygiene_zero_occ_qt_opengl_gmsh() -> None:
    """Importing kenforma.fem.fracture_mechanics pulls ZERO OCC/PyQt6/OpenGL/gmsh."""
    code = (
        'import sys\n'
        'import kenforma.fem.fracture_mechanics as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL", "gmsh"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "compute_stress_intensity_factor")\n'
        'assert hasattr(m, "integrate_paris_crack_growth")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_infinite_plate_geometry_limits_and_stress_scaling() -> None:
    """Edge crack Y -> 1.1215 and center crack Y -> 1.0 as a/W -> 0; K_I scales linearly."""
    edge = compute_stress_intensity_factor(
        stress_mpa=200.0,
        crack_length=0.1 * mm,
        plate_width=1000.0 * mm,
        geometry='edge_crack',
        material='steel_4340',
    )
    assert isinstance(edge, SIFResult)
    assert edge.geometry_factor_y == pytest.approx(1.1215, rel=1e-3)
    assert edge.safe is True

    center = compute_stress_intensity_factor(
        stress_mpa=200.0,
        crack_length=0.1 * mm,
        plate_width=1000.0 * mm,
        geometry='center_crack',
        material='steel_4340',
    )
    assert center.geometry_factor_y == pytest.approx(1.0, rel=1e-4)

    # K_I scales linearly with applied stress
    edge_2x = compute_stress_intensity_factor(
        stress_mpa=400.0,
        crack_length=0.1 * mm,
        plate_width=1000.0 * mm,
        geometry='edge_crack',
        material='steel_4340',
    )
    assert edge_2x.k_i_mpa_sqrt_m == pytest.approx(2.0 * edge.k_i_mpa_sqrt_m, rel=1e-9)

    # Critical crack length self-consistency: K_I(a_crit) == K_IC
    finite = compute_stress_intensity_factor(
        stress_mpa=300.0,
        crack_length=2.0 * mm,
        plate_width=80.0 * mm,
        geometry='edge_crack',
        material='aluminum_7075_t6',
    )
    at_crit = compute_stress_intensity_factor(
        stress_mpa=300.0,
        crack_length=finite.critical_crack_mm * mm,
        plate_width=80.0 * mm,
        geometry='edge_crack',
        material='aluminum_7075_t6',
    )
    assert at_crit.k_i_mpa_sqrt_m == pytest.approx(finite.k_ic_mpa_sqrt_m, rel=1e-5)

    # Semi-elliptical surface flaw
    semi = compute_stress_intensity_factor(
        stress_mpa=250.0,
        crack_length=2.0 * mm,
        plate_width=50.0 * mm,
        geometry='semi_elliptical',
        material='titanium_ti6al4v',
    )
    assert 0.5 < semi.geometry_factor_y < 1.5
    assert '"geometry": "semi_elliptical"' in json.dumps(semi.to_dict())


def test_paris_law_analytical_check_and_monotonicity() -> None:
    """Paris life matches analytical infinite-plate m=3 solution & decreases monotonically."""
    mat = FRACTURE_PRESETS['steel_4340']  # m = 3.0
    a_i_m, a_f_m = 0.001, 0.010
    d_sigma = 150.0
    # Exact infinite-plate center-crack (Y=1, m=3) integral:
    # N = [2 / (C * (dS * sqrt(pi))^3)] * (1/sqrt(a_i) - 1/sqrt(a_f))
    expected_n = (2.0 / (mat.paris_c * ((d_sigma * math.sqrt(math.pi)) ** 3))) * (
        (1.0 / math.sqrt(a_i_m)) - (1.0 / math.sqrt(a_f_m))
    )

    res = integrate_paris_crack_growth(
        initial_crack=1.0 * mm,
        final_crack=10.0 * mm,
        delta_stress_mpa=d_sigma,
        plate_width=10000.0 * mm,
        geometry='center_crack',
        material='steel_4340',
        steps=400,
    )
    assert isinstance(res, ParisLifeResult)
    assert res.cycles_to_failure == pytest.approx(expected_n, rel=5e-3)
    assert 1.0 < res.half_life_crack_mm < 10.0
    assert '"cycles_to_failure":' in json.dumps(res.to_dict())

    # Higher delta_stress strictly reduces fatigue life
    res_high_s = integrate_paris_crack_growth(
        initial_crack=1.0 * mm,
        final_crack=10.0 * mm,
        delta_stress_mpa=220.0,
        plate_width=10000.0 * mm,
        geometry='center_crack',
        material='steel_4340',
    )
    assert res_high_s.cycles_to_failure < res.cycles_to_failure

    # Larger initial crack strictly reduces fatigue life
    res_big_a = integrate_paris_crack_growth(
        initial_crack=3.0 * mm,
        final_crack=10.0 * mm,
        delta_stress_mpa=d_sigma,
        plate_width=10000.0 * mm,
        geometry='center_crack',
        material='steel_4340',
    )
    assert res_big_a.cycles_to_failure < res.cycles_to_failure


def test_inch_mm_parity_and_pint_domain_refusals() -> None:
    """Inch/mm equivalence holds; bare floats and invalid domains raise TypeError/ValueError."""
    r_mm = compute_stress_intensity_factor(200.0, 2.54 * mm, 101.6 * mm, 'edge_crack', 'steel_4340')
    r_in = compute_stress_intensity_factor(200.0, 0.1 * inch, 4.0 * inch, 'edge_crack', 'steel_4340')
    assert r_in.k_i_mpa_sqrt_m == pytest.approx(r_mm.k_i_mpa_sqrt_m, rel=1e-6)
    assert r_in.critical_crack_mm == pytest.approx(r_mm.critical_crack_mm, rel=1e-6)

    with pytest.raises(TypeError, match='crack_length'):
        compute_stress_intensity_factor(200.0, 2.0, 100.0 * mm)
    with pytest.raises(TypeError, match='plate_width'):
        compute_stress_intensity_factor(200.0, 2.0 * mm, 100.0)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_stress_intensity_factor(200.0, 20.0 * degree, 100.0 * mm)
    with pytest.raises(TypeError, match='initial_crack'):
        integrate_paris_crack_growth(1.0, 10.0 * mm, 150.0, 100.0 * mm)

    with pytest.raises(ValueError, match='geometry'):
        compute_stress_intensity_factor(200.0, 2.0 * mm, 100.0 * mm, geometry='zigzag')
    with pytest.raises(ValueError, match='Unknown fracture material'):
        compute_stress_intensity_factor(200.0, 2.0 * mm, 100.0 * mm, material='glass')
    with pytest.raises(ValueError, match='final_crack'):
        integrate_paris_crack_growth(5.0 * mm, 5.0 * mm, 150.0, 100.0 * mm)
