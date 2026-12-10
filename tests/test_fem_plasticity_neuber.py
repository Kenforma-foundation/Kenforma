"""Tests for FEM v9: Nonlinear Ramberg-Osgood & Neuber/Glinka Notch-Strain Analysis."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.plasticity_neuber import (
    RO_MATERIAL_PRESETS,
    NeuberNotchResult,
    RambergOsgoodMaterial,
    RambergOsgoodResult,
    evaluate_ramberg_osgood,
    solve_neuber_notch,
)


def test_import_hygiene_zero_occ_qt_opengl_gmsh() -> None:
    """Importing kenforma.fem.plasticity_neuber pulls ZERO OCC/PyQt6/OpenGL/gmsh."""
    code = (
        'import sys\n'
        'import kenforma.fem.plasticity_neuber as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL", "gmsh"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "evaluate_ramberg_osgood")\n'
        'assert hasattr(m, "solve_neuber_notch")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_ramberg_osgood_constitutive_and_moduli() -> None:
    """Ramberg-Osgood strain split, secant/tangent moduli & monotonicity."""
    zero = evaluate_ramberg_osgood(0.0, 'steel_4140')
    assert isinstance(zero, RambergOsgoodResult)
    assert zero.total_strain == 0.0
    assert zero.secant_modulus_mpa == pytest.approx(207000.0)
    assert zero.tangent_modulus_mpa == pytest.approx(207000.0)
    assert zero.yielded is False

    high = evaluate_ramberg_osgood(750.0, 'steel_4140')
    assert high.total_strain == pytest.approx(high.elastic_strain + high.plastic_strain, rel=1e-12)
    assert high.plastic_strain > 0.002
    assert high.tangent_modulus_mpa < high.secant_modulus_mpa < 207000.0
    assert high.yielded is True
    assert '"yielded": true' in json.dumps(high.to_dict())


def test_neuber_and_glinka_notch_residuals_and_ordering() -> None:
    """Exact Neuber residual < 1e-8, local stress < Kt*S after yield, Glinka <= Neuber."""
    mat = RO_MATERIAL_PRESETS['steel_4140']
    s_nom = 400.0
    kt = 2.5
    rhs = ((kt * s_nom) ** 2) / mat.e_mpa

    neub = solve_neuber_notch(s_nom, kt, mat, method='neuber')
    assert isinstance(neub, NeuberNotchResult)
    assert abs(neub.local_stress_mpa * neub.local_total_strain - rhs) < 1e-8
    assert neub.residual < 1e-8
    assert neub.local_stress_mpa < kt * s_nom
    assert neub.yielded is True
    assert '"method": "neuber"' in json.dumps(neub.to_dict())

    glinka = solve_neuber_notch(s_nom, kt, mat, method='glinka')
    assert glinka.residual < 1e-8
    assert glinka.local_stress_mpa <= neub.local_stress_mpa
    assert glinka.local_total_strain <= neub.local_total_strain

    # Low-stress elastic limit: sigma_local -> Kt * S
    low = solve_neuber_notch(20.0, 2.0, 'aluminum_7075_t6', method='neuber')
    assert low.local_stress_mpa == pytest.approx(40.0, rel=1e-4)
    assert low.yielded is False


def test_invalid_inputs_refused() -> None:
    """Bad stresses, kt < 1, unknown material/method, and bad material constants raise."""
    with pytest.raises(ValueError, match='stress_mpa'):
        evaluate_ramberg_osgood(-10.0)
    with pytest.raises(ValueError, match='nominal_stress_mpa'):
        solve_neuber_notch(0.0, 2.0)
    with pytest.raises(ValueError, match='kt'):
        solve_neuber_notch(100.0, 0.8)
    with pytest.raises(ValueError, match='method'):
        solve_neuber_notch(100.0, 2.0, method='magic')
    with pytest.raises(ValueError, match='Unknown Ramberg-Osgood material'):
        solve_neuber_notch(100.0, 2.0, material='wood')
    with pytest.raises(ValueError, match='n_prime'):
        RambergOsgoodMaterial('bad', 200000.0, 400.0, 900.0, 1.2)
