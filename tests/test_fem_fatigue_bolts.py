"""Tests for Sprint 18 Track 3 — FEM v3 Fatigue S-N Life & Bolted Joint Engine.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-gmsh import probe
- Basquin S-N curve monotonicity & endurance limit infinite-life detection
- Mean-stress correction ordering (Gerber < Goodman < Soderberg equiv. stress)
- Multi-block Palmgren-Miner cumulative damage ``D = sum(n_i / N_i)``
- Bolted joint stiffness constant ``C``, load sharing, separation, proof-yield,
  and friction-slip margins
- Strict Pint ``TypeError`` refusals on bare floats
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.fem import (
    SN_MATERIALS,
    BoltedJointResult,
    BoltedJointSpec,
    FatigueResult,
    SNMaterialCurve,
    StressCycleBlock,
    analyze_bolted_joint,
    analyze_fatigue,
)
from kenforma.units import mm


def test_fem_fatigue_bolts_zero_occ_qt_gmsh_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL", "gmsh"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.fem import (\n'
        '    SNMaterialCurve, StressCycleBlock, FatigueResult, analyze_fatigue,\n'
        '    BoltedJointSpec, BoltedJointResult, analyze_bolted_joint,\n'
        ')\n'
        'assert callable(analyze_fatigue) and callable(analyze_bolted_joint)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_basquin_sn_monotonicity_and_infinite_life():
    al = SNMaterialCurve.aluminum_6061_t6()
    assert 'steel_4140' in SN_MATERIALS and 'titanium_ti6al4v' in SN_MATERIALS
    assert math.isinf(al.cycles_to_failure(80.0))
    assert math.isinf(al.cycles_to_failure(al.endurance_limit_mpa))

    n_low = al.cycles_to_failure(120.0)
    n_mid = al.cycles_to_failure(180.0)
    n_high = al.cycles_to_failure(240.0)
    assert n_low > n_mid > n_high > 0.0

    # Endurance-limit block yields infinite life & zero damage
    res_inf = analyze_fatigue([StressCycleBlock('cruise', 60.0, -60.0, 1e7)], al)
    assert isinstance(res_inf, FatigueResult)
    assert res_inf.infinite_life is True
    assert res_inf.failed is False
    assert res_inf.total_damage == 0.0
    assert res_inf.safety_factor == pytest.approx(al.endurance_limit_mpa / 60.0)


def test_goodman_gerber_soderberg_ordering_and_miner_damage():
    steel = SNMaterialCurve.steel_4140()
    # Tensile mean stress: sigma_max = 600, sigma_min = 0 -> sigma_a = 300, sigma_m = 300
    blk = StressCycleBlock('load', 600.0, 0.0, 5e4)

    r_ger = analyze_fatigue([blk], steel, correction='gerber')
    r_goo = analyze_fatigue([blk], steel, correction='goodman')
    r_sod = analyze_fatigue([blk], steel, correction='soderberg')

    # Equivalent reversed stress ordering: Gerber < Goodman < Soderberg
    assert r_ger.blocks[0].sigma_ar_mpa < r_goo.blocks[0].sigma_ar_mpa < r_sod.blocks[0].sigma_ar_mpa
    # Cycles-to-failure ordering: Gerber > Goodman > Soderberg
    assert r_ger.blocks[0].cycles_to_failure > r_goo.blocks[0].cycles_to_failure > r_sod.blocks[0].cycles_to_failure

    # Palmgren-Miner multi-block cumulative damage == sum(n_i / N_i)
    b1 = StressCycleBlock('high', 220.0, -220.0, 1.0e4)
    b2 = StressCycleBlock('med', 160.0, -160.0, 5.0e5)
    al = SNMaterialCurve.aluminum_6061_t6()
    res = analyze_fatigue([b1, b2], al, correction='goodman')
    expected_d = 1.0e4 / al.cycles_to_failure(220.0) + 5.0e5 / al.cycles_to_failure(160.0)
    assert res.total_damage == pytest.approx(expected_d, rel=1e-9)
    assert res.remaining_life_factor == pytest.approx(1.0 / expected_d, rel=1e-9)
    assert res.to_dict()['material_name'] == 'aluminum_6061_t6'


def test_bolted_joint_load_sharing_separation_and_slip():
    # Explicit stiffnesses: kb = 200 kN/mm, km = 600 kN/mm -> C = 0.25
    spec = BoltedJointSpec(
        bolt_diameter=10.0 * mm,
        grip_length=30.0 * mm,
        preload_n=25_000.0,
        external_tensile_n=10_000.0,
        external_shear_n=3_000.0,
        bolt_proof_strength_mpa=650.0,
        friction_coeff=0.25,
        bolt_stiffness_n_per_mm=200_000.0,
        member_stiffness_n_per_mm=600_000.0,
    )
    res = analyze_bolted_joint(spec)
    assert isinstance(res, BoltedJointResult)
    assert res.joint_stiffness_constant_c == pytest.approx(0.25)
    assert res.bolt_load_n == pytest.approx(25_000.0 + 0.25 * 10_000.0)
    assert res.residual_clamp_load_n == pytest.approx(25_000.0 - 0.75 * 10_000.0)
    assert res.joint_separated is False
    assert res.separation_safety_factor == pytest.approx(25_000.0 / 7_500.0)
    assert res.slip_resistance_n == pytest.approx(0.25 * 17_500.0)
    assert res.friction_slip_safety_factor == pytest.approx(4_375.0 / 3_000.0)
    assert res.passed is True
    assert res.to_dict()['passed'] is True

    # Overload causes joint separation (F_clamp <= 0 -> slip resistance drops to 0)
    spec_sep = BoltedJointSpec(
        bolt_diameter=10.0 * mm,
        grip_length=30.0 * mm,
        preload_n=10_000.0,
        external_tensile_n=20_000.0,
        external_shear_n=1_000.0,
        bolt_stiffness_n_per_mm=200_000.0,
        member_stiffness_n_per_mm=600_000.0,
    )
    res_sep = analyze_bolted_joint(spec_sep)
    assert res_sep.joint_separated is True
    assert res_sep.residual_clamp_load_n == 0.0
    assert res_sep.passed is False


def test_bolted_joint_and_fatigue_refusals():
    with pytest.raises(TypeError):
        BoltedJointSpec(bolt_diameter=10.0, grip_length=30.0 * mm, preload_n=10_000.0)
    with pytest.raises(TypeError):
        BoltedJointSpec(bolt_diameter=10.0 * mm, grip_length=30.0, preload_n=10_000.0)
    with pytest.raises(ValueError):
        analyze_fatigue([StressCycleBlock('b', 100.0, -100.0, 1000.0)], 'steel_4140', correction='invalid')
