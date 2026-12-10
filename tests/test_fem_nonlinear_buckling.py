"""Tests for NonlinearStaticStudy (elastoplasticity) and BucklingStudy (Euler buckling)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem import (
    ALUMINUM_6061_T6,
    BUCKLING_K_FACTORS,
    STEEL_1018,
    BucklingResult,
    BucklingStudy,
    ElastoplasticResult,
    FixedDisplacementBC,
    NonlinearStaticStudy,
    SurfaceTractionBC,
)
from kenforma.units import _ureg, mm

MPa = _ureg.megapascal
N = _ureg.newton


# ── Nonlinear Static (Elastoplasticity) ──────────────────────────────────────

def test_nonlinear_static_moose_deck_and_uniaxial_elastoplastic():
    study = NonlinearStaticStudy(
        'landing_gear_strut',
        material=ALUMINUM_6061_T6,
        yield_strength=276.0 * MPa,
        hardening_modulus=3000.0 * MPa,
        n_load_steps=20,
        fixed_displacements=[FixedDisplacementBC('Strut.base')],
        tractions=[SurfaceTractionBC('Strut.top', 150.0 * MPa)],
    )
    deck = study.generate_moose_deck()
    assert deck == study.generate_moose_deck()
    assert 'strain = FINITE' in deck
    assert 'type = ComputeFiniteStrain' in deck
    assert 'type = IsotropicPlasticityStressUpdate' in deck
    assert 'yield_stress = 2.76e+08' in deck
    assert 'dt = 0.05' in deck
    assert "boundary = 'Strut.base'" in deck

    # Elastic regime
    el = study.solve_uniaxial_elastoplastic(applied_strain=0.002)
    assert isinstance(el, ElastoplasticResult)
    assert el.yielded is False
    assert el.plastic_strain == 0.0
    assert el.stress_pa == pytest.approx(ALUMINUM_6061_T6.youngs_modulus_pa * 0.002, rel=1e-9)
    assert el.safety_factor > 1.0

    # Plastic regime (strain > yield_strain)
    pl = study.solve_uniaxial_elastoplastic(applied_strain=0.01)
    assert pl.yielded is True
    E = ALUMINUM_6061_T6.youngs_modulus_pa
    H = 3.0e9
    e_tan = (E * H) / (E + H)
    eps_y = 276.0e6 / E
    expected_sigma = 276.0e6 + e_tan * (0.01 - eps_y)
    assert pl.stress_pa == pytest.approx(expected_sigma, rel=1e-9)
    assert pl.plastic_strain == pytest.approx((expected_sigma - 276.0e6) / H, rel=1e-9)
    assert pl.safety_factor < 1.0

    # Force-driven check
    f_res = study.solve_uniaxial_elastoplastic(
        applied_force=30000.0 * N, cross_section_area=100.0 * (mm ** 2)
    )
    assert f_res.stress_pa == pytest.approx(300.0e6, rel=1e-9)
    assert f_res.yielded is True
    assert f_res.plastic_strain == pytest.approx((300.0e6 - 276.0e6) / H, rel=1e-9)

    payload = json.loads(json.dumps(study.to_dict()))
    assert payload['study_kind'] == 'nonlinear_static'
    assert payload['n_load_steps'] == 20


def test_nonlinear_static_pint_refusals():
    with pytest.raises(TypeError):
        NonlinearStaticStudy('bad', yield_strength=276.0)
    with pytest.raises(TypeError):
        NonlinearStaticStudy('bad', hardening_modulus=3000.0)
    with pytest.raises(TypeError):
        SurfaceTractionBC('Face.top', 100.0)


# ── Linear Eigenvalue Buckling ───────────────────────────────────────────────

@pytest.mark.parametrize('end_cond,k_expected', list(BUCKLING_K_FACTORS.items()))
def test_buckling_all_four_end_conditions_exact_euler(end_cond, k_expected):
    study = BucklingStudy(
        'column',
        material=STEEL_1018,
        n_modes=3,
        applied_load=10000.0 * N,
        end_condition=end_cond,
        fixed_displacements=[FixedDisplacementBC('Col.bottom')],
    )
    L_m = 1.0
    w_m = 0.02
    h_m = 0.02
    I_m4 = (w_m * (h_m ** 3)) / 12.0
    expected_pcr1 = (math.pi ** 2) * STEEL_1018.youngs_modulus_pa * I_m4 / ((k_expected * L_m) ** 2)

    res = study.solve_euler_column_analytic(1000.0 * mm, width=20.0 * mm, height=20.0 * mm)
    assert isinstance(res, BucklingResult)
    assert res.end_condition == end_cond
    assert res.k_factor == pytest.approx(k_expected)
    assert len(res.critical_loads_n) == 3
    assert res.critical_loads_n[0] == pytest.approx(expected_pcr1, rel=1e-9)
    assert res.critical_loads_n[1] == pytest.approx(4.0 * expected_pcr1, rel=1e-9)
    assert res.critical_loads_n[2] == pytest.approx(9.0 * expected_pcr1, rel=1e-9)
    assert res.load_factors[0] == pytest.approx(expected_pcr1 / 10000.0, rel=1e-9)
    assert res.buckles is (expected_pcr1 <= 10000.0)


def test_buckling_moose_deck_json_and_pint_refusals():
    study = BucklingStudy(
        'slender_rod',
        material=STEEL_1018,
        n_modes=4,
        applied_load=5000.0 * N,
        end_condition='fixed_free',
        fixed_displacements=[FixedDisplacementBC('Rod.base')],
    )
    deck = study.generate_moose_deck()
    assert deck == study.generate_moose_deck()
    assert 'type = Eigenvalue' in deck
    assert 'n_eigen_pairs = 4' in deck
    assert 'End condition: fixed_free (K = 2.0)' in deck

    payload = json.loads(json.dumps(study.to_dict()))
    assert payload['study_kind'] == 'linear_buckling'
    assert payload['k_factor'] == 2.0

    with pytest.raises(TypeError):
        BucklingStudy('bad', applied_load=5000.0)
    with pytest.raises(TypeError):
        study.solve_euler_column_analytic(1000.0, width=20.0 * mm, height=20.0 * mm)
    with pytest.raises(ValueError):
        BucklingStudy('bad', applied_load=5000.0 * N, end_condition='unknown')


def test_zero_occ_gmsh_imports_in_fresh_subprocess():
    code = (
        'import sys\n'
        'from kenforma.fem import NonlinearStaticStudy, BucklingStudy, SurfaceTractionBC, '
        'ElastoplasticResult, BucklingResult, BUCKLING_K_FACTORS, YIELD_STRENGTH_PA\n'
        'forbidden = ("OCC", "gmsh")\n'
        'bad = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]\n'
        'assert not bad, f"forbidden imports loaded: {bad}"\n'
        'print("ZERO_OCC_GMSH_OK")\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert 'ZERO_OCC_GMSH_OK' in proc.stdout
