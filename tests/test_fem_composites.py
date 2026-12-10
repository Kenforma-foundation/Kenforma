"""Tests for Sprint 21 Track 3 — FEM v4 Composite Laminate CLT Engine.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL / zero-gmsh probe
- 0-deg unidirectional exact analytical ``Ex == E1``, ``Ey == E2``, ``Gxy == G12``
- Symmetric ``[0/90/90/0]`` zero B-matrix coupling & ``is_symmetric == True``
- Quasi-isotropic ``[0/45/-45/90]s`` in-plane isotropy (``Ex == Ey``)
- Tsai-Wu & Max-Stress Reserve Factor exact inverse-linear scaling with load
- Pint ``TypeError`` refusals on bare floats & invalid preset/material errors
"""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.fem.composites import (
    COMPOSITE_PRESETS,
    LaminatePly,
    LaminateResult,
    OrthotropicPlyMaterial,
    analyze_laminate,
)
from kenforma.units import mm


def test_composites_zero_occ_qt_gmsh_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL", "gmsh"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.fem.composites import (\n'
        '    OrthotropicPlyMaterial, COMPOSITE_PRESETS, LaminatePly, analyze_laminate,\n'
        ')\n'
        'assert "carbon_epoxy_t300" in COMPOSITE_PRESETS\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_unidirectional_0deg_exact_analytical_moduli():
    mat = COMPOSITE_PRESETS['carbon_epoxy_t300']
    plies = [LaminatePly(0.0, 0.25 * mm, mat) for _ in range(4)]
    res = analyze_laminate(plies, force_n_per_mm=(100.0, 0.0, 0.0))
    assert isinstance(res, LaminateResult)
    assert res.total_thickness_mm == pytest.approx(1.0)
    assert res.is_symmetric is True
    assert res.is_balanced is True
    assert res.effective_ex_mpa == pytest.approx(mat.e1_mpa, rel=1e-9)
    assert res.effective_ey_mpa == pytest.approx(mat.e2_mpa, rel=1e-9)
    assert res.effective_gxy_mpa == pytest.approx(mat.g12_mpa, rel=1e-9)
    assert res.effective_nuxy == pytest.approx(mat.nu12, rel=1e-9)
    # 100 N/mm on 1 mm thickness -> sigma1 == 100 MPa
    assert res.plies[0].sigma1_mpa == pytest.approx(100.0, rel=1e-9)
    assert res.plies[0].max_stress_rf == pytest.approx(mat.xt_mpa / 100.0, rel=1e-9)


def test_symmetric_cross_ply_and_quasi_isotropic_laminates():
    # Symmetric [0/90/90/0] has identically zero B-matrix coupling
    cp = [LaminatePly(a, 0.125 * mm, 'e_glass_epoxy') for a in (0.0, 90.0, 90.0, 0.0)]
    res_cp = analyze_laminate(cp, force_n_per_mm=(50.0, 0.0, 0.0))
    assert res_cp.is_symmetric is True
    assert res_cp.is_balanced is True
    assert np.allclose(res_cp.b_matrix, 0.0, atol=1e-9)

    # Unsymmetric [0/90] has non-zero B-matrix coupling
    unsym = [LaminatePly(0.0, 0.2 * mm, 'carbon_epoxy_t300'), LaminatePly(90.0, 0.2 * mm, 'carbon_epoxy_t300')]
    res_u = analyze_laminate(unsym, force_n_per_mm=(50.0, 0.0, 0.0))
    assert res_u.is_symmetric is False
    assert np.max(np.abs(res_u.b_matrix)) > 1.0

    # Quasi-isotropic [0/45/-45/90]s has Ex == Ey and Gxy == Ex / (2*(1 + nuxy))
    angles_qi = (0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0)
    qi = [LaminatePly(a, 0.125 * mm, 'carbon_epoxy_t300') for a in angles_qi]
    res_qi = analyze_laminate(qi, force_n_per_mm=(100.0, 0.0, 0.0))
    assert res_qi.is_symmetric is True
    assert res_qi.is_balanced is True
    assert res_qi.effective_ex_mpa == pytest.approx(res_qi.effective_ey_mpa, rel=1e-6)
    expected_g = res_qi.effective_ex_mpa / (2.0 * (1.0 + res_qi.effective_nuxy))
    assert res_qi.effective_gxy_mpa == pytest.approx(expected_g, rel=1e-6)


def test_tsai_wu_and_max_stress_reserve_factor_scales_linearly_with_load():
    plies = [LaminatePly(a, 0.125 * mm, 'carbon_epoxy_t300') for a in (0.0, 90.0, 90.0, 0.0)]
    r1 = analyze_laminate(plies, force_n_per_mm=(50.0, 10.0, 5.0), moment_n_mm_per_mm=(2.0, 0.0, 0.0))
    r2 = analyze_laminate(plies, force_n_per_mm=(100.0, 20.0, 10.0), moment_n_mm_per_mm=(4.0, 0.0, 0.0))

    # Doubling all loads halves both Tsai-Wu and Max-Stress Reserve Factors!
    assert r2.min_tsai_wu_rf == pytest.approx(0.5 * r1.min_tsai_wu_rf, rel=1e-6)
    assert r2.min_max_stress_rf == pytest.approx(0.5 * r1.min_max_stress_rf, rel=1e-6)
    assert r2.to_dict()['n_plies'] == 4


def test_composites_pint_and_validation_refusals():
    with pytest.raises(TypeError):
        LaminatePly(0.0, 0.125, 'carbon_epoxy_t300')
    with pytest.raises(ValueError):
        LaminatePly(0.0, 0.125 * mm, 'unobtainium')
    with pytest.raises(ValueError):
        analyze_laminate([])
    with pytest.raises(ValueError):
        OrthotropicPlyMaterial('bad', -100.0, 10.0, 5.0, 0.3, 100.0, 100.0, 10.0, 10.0, 10.0, 1500.0)
