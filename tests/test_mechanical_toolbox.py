"""Tests for Sprint 19 Track 3 — Mechanical Power Transmission Toolbox.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL import probe
- Involute spur & helical gear geometry, center distance, transverse contact
  ratio, undercut detection (`z < 17`), Lewis bending & Hertzian contact stress
- Compression spring index, Wahl factor, rate, deflection, solid height,
  shear stress, and buckling slenderness flag
- ISO 281 ball (`p=3`) vs roller (`p=10/3`) bearing L10 & L10h life
- Strict Pint ``TypeError`` refusals on bare floats & inch/mm equivalence
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.toolbox import (
    BearingLifeResult,
    CompressionSpringResult,
    SpurGearPairResult,
    compute_bearing_l10_life,
    design_compression_spring,
    design_spur_gear_pair,
)
from kenforma.units import inch, mm


def test_toolbox_zero_occ_qt_opengl_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.toolbox import (\n'
        '    design_spur_gear_pair, design_compression_spring, compute_bearing_l10_life,\n'
        ')\n'
        'assert callable(design_spur_gear_pair)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_spur_and_helical_gear_pair_geometry_and_stresses():
    res = design_spur_gear_pair(2.0 * mm, 20, 40, 20.0 * mm, torque_nm=50.0)
    assert isinstance(res, SpurGearPairResult)
    assert res.pitch_diameter_1_mm == pytest.approx(40.0)
    assert res.pitch_diameter_2_mm == pytest.approx(80.0)
    assert res.center_distance_mm == pytest.approx(60.0)
    assert res.gear_ratio == pytest.approx(2.0)
    assert res.z_min_undercut == 18  # ceil(2 / sin^2(20 deg)) = ceil(17.097) = 18
    assert res.undercut_risk is False
    assert 1.4 < res.transverse_contact_ratio < 1.8
    assert res.tangential_load_n == pytest.approx(2500.0)
    assert res.lewis_bending_stress_mpa > 0.0
    assert res.hertz_contact_stress_mpa > res.lewis_bending_stress_mpa
    assert res.to_dict()['gear_ratio'] == 2.0

    # Pinion with 12 teeth triggers undercut warning
    undercut_res = design_spur_gear_pair(2.0 * mm, 12, 36, 15.0 * mm, torque_nm=20.0)
    assert undercut_res.undercut_risk is True

    # Helical gear increases transverse module & center distance by 1/cos(beta)
    hel = design_spur_gear_pair(2.0 * mm, 20, 40, 20.0 * mm, torque_nm=50.0, helix_angle_deg=20.0)
    assert hel.center_distance_mm == pytest.approx(60.0 / math.cos(math.radians(20.0)))


def test_compression_spring_rate_wahl_solid_height_and_buckling():
    res = design_compression_spring(
        2.0 * mm, 16.0 * mm, active_coils=8.0, free_length=50.0 * mm, load_n=80.0
    )
    assert isinstance(res, CompressionSpringResult)
    assert res.spring_index_c == pytest.approx(8.0)
    expected_kw = (32.0 - 1.0) / (32.0 - 4.0) + 0.615 / 8.0
    assert res.wahl_factor_kw == pytest.approx(expected_kw)
    expected_k = (79_300.0 * (2.0 ** 4)) / (8.0 * (16.0 ** 3) * 8.0)
    assert res.spring_rate_n_per_mm == pytest.approx(expected_k)
    assert res.deflection_mm == pytest.approx(80.0 / expected_k)
    assert res.total_coils == pytest.approx(10.0)
    assert res.solid_height_mm == pytest.approx(20.0)
    assert res.buckling_risk is False
    assert res.coil_bind is False
    assert res.to_dict()['spring_index_c'] == pytest.approx(8.0)

    # Tall slender spring (L0 / D = 80 / 16 = 5.0 > 4.0) flags buckling_risk
    tall = design_compression_spring(
        2.0 * mm, 16.0 * mm, active_coils=12.0, free_length=80.0 * mm, load_n=40.0
    )
    assert tall.buckling_risk is True

    # Mixed inch/mm units produce identical spring index
    inch_res = design_compression_spring(
        (2.0 / 25.4) * inch, (16.0 / 25.4) * inch, active_coils=8.0, free_length=50.0 * mm, load_n=80.0
    )
    assert inch_res.spring_index_c == pytest.approx(8.0, rel=1e-6)


def test_bearing_l10_life_ball_vs_roller_and_pint_refusals():
    ball = compute_bearing_l10_life(20.0, 4.0, rpm=1500.0, bearing_type='ball')
    roller = compute_bearing_l10_life(20.0, 4.0, rpm=1500.0, bearing_type='roller')
    assert isinstance(ball, BearingLifeResult)
    assert ball.l10_million_revs == pytest.approx(5.0 ** 3.0)
    assert ball.l10h_hours == pytest.approx((1e6 / (60.0 * 1500.0)) * 125.0)
    assert roller.l10_million_revs == pytest.approx(5.0 ** (10.0 / 3.0))
    assert roller.l10h_hours > ball.l10h_hours
    assert ball.to_dict()['bearing_type'] == 'ball'

    with pytest.raises(TypeError):
        design_spur_gear_pair(2.0, 20, 40, 20.0 * mm, torque_nm=50.0)
    with pytest.raises(TypeError):
        design_compression_spring(2.0, 16.0 * mm, 8.0, 50.0 * mm, 80.0)
    with pytest.raises(ValueError):
        compute_bearing_l10_life(20.0, 4.0, rpm=1500.0, bearing_type='magnetic')
