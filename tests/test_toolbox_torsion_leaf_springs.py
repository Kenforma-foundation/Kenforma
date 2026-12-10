"""Tests for the Helical Torsion & Multi-Leaf Spring Design Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.toolbox.torsion_leaf_springs import (
    LeafSpringResult,
    TorsionSpringResult,
    design_multi_leaf_spring,
    design_torsion_spring,
)
from kenforma.units import degree, inch, mm


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.toolbox.torsion_leaf_springs must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.toolbox.torsion_leaf_springs; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_torsion_spring_rate_scaling_wahl_factor_and_windup():
    """Torsion spring obeys k_theta ~ d^4 / (D * N_a), K_i > 1, and reduces D on wind-up."""
    r1 = design_torsion_spring(2.0 * mm, 20.0 * mm, active_coils=6.0, torque_nm=1.5)
    r_2d = design_torsion_spring(4.0 * mm, 20.0 * mm, active_coils=6.0, torque_nm=1.5)
    r_2n = design_torsion_spring(2.0 * mm, 20.0 * mm, active_coils=12.0, torque_nm=1.5)
    assert isinstance(r1, TorsionSpringResult)
    assert r1.wahl_factor_ki > 1.0
    assert r1.coil_diameter_reduction_mm > 0.0
    assert r1.loaded_mean_diameter_mm < r1.mean_diameter_mm

    # Doubling wire diameter scales k_theta by 2^4 = 16; doubling active coils halves k_theta
    assert r_2d.angular_rate_nm_per_deg / r1.angular_rate_nm_per_deg == pytest.approx(16.0, rel=1e-9)
    assert r_2n.angular_rate_nm_per_deg / r1.angular_rate_nm_per_deg == pytest.approx(0.5, rel=1e-9)

    decoded = json.loads(json.dumps(r1.to_dict()))
    assert decoded['spring_index_c'] == pytest.approx(10.0, rel=1e-4)


def test_multi_leaf_spring_rate_scaling_and_beam_limit():
    """Multi-leaf spring scales stiffness with (3*n_f + 2*n_g) and matches beam formula at n_g=0."""
    l_base = design_multi_leaf_spring(1000.0 * mm, 60.0 * mm, 8.0 * mm, n_full_leaves=2, n_graduated_leaves=0, central_load_n=4000.0)
    l_more = design_multi_leaf_spring(1000.0 * mm, 60.0 * mm, 8.0 * mm, n_full_leaves=2, n_graduated_leaves=6, central_load_n=4000.0)
    assert isinstance(l_base, LeafSpringResult)
    # Effective stiffness ratio: (3*2 + 2*6) / (3*2) = 18 / 6 = 3.0
    assert l_more.spring_rate_n_per_mm / l_base.spring_rate_n_per_mm == pytest.approx(3.0, rel=1e-9)
    assert l_more.central_deflection_mm == pytest.approx(l_base.central_deflection_mm / 3.0, rel=1e-9)
    assert l_more.max_bending_stress_mpa == pytest.approx(l_base.max_bending_stress_mpa / 3.0, rel=1e-9)
    assert l_more.passes is True

    decoded = json.loads(json.dumps(l_more.to_dict()))
    assert decoded['total_leaves'] == 8


def test_inch_mm_parity_and_pint_refusals():
    """Inch and mm dimensions yield identical results; bare numbers and invalid specs raise."""
    t_in = design_torsion_spring(0.1 * inch, 1.0 * inch, 5.0, 2.0, arm1_length=1.0 * inch)
    t_mm = design_torsion_spring(2.54 * mm, 25.4 * mm, 5.0, 2.0, arm1_length=25.4 * mm)
    assert t_in.max_bending_stress_mpa == pytest.approx(t_mm.max_bending_stress_mpa, rel=1e-9)
    assert t_in.angular_rate_nm_per_deg == pytest.approx(t_mm.angular_rate_nm_per_deg, rel=1e-9)

    l_in = design_multi_leaf_spring(40.0 * inch, 2.0 * inch, 0.25 * inch, 2, 4, 3000.0)
    l_mm = design_multi_leaf_spring(1016.0 * mm, 50.8 * mm, 6.35 * mm, 2, 4, 3000.0)
    assert l_in.spring_rate_n_per_mm == pytest.approx(l_mm.spring_rate_n_per_mm, rel=1e-9)

    with pytest.raises(TypeError):
        design_torsion_spring(2.0, 20.0 * mm, 5.0, 1.0)
    with pytest.raises(TypeError):
        design_torsion_spring(2.0 * degree, 20.0 * mm, 5.0, 1.0)
    with pytest.raises(ValueError, match='Spring index'):
        design_torsion_spring(10.0 * mm, 12.0 * mm, 5.0, 1.0)
    with pytest.raises(TypeError):
        design_multi_leaf_spring(1000.0, 50.0 * mm, 8.0 * mm, 2, 2, 1000.0)
    with pytest.raises(ValueError):
        design_multi_leaf_spring(1000.0 * mm, 50.0 * mm, 8.0 * mm, 0, 2, 1000.0)
