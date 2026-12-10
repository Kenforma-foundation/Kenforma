"""Tests for Jeffcott / Multi-Disk Rotordynamics, Gyroscopic Whirl & ISO 1940-1."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.physics.rotordynamics_campbell import (
    RotorCampbellSpec,
    analyze_rotordynamics_campbell,
    compute_iso1940_unbalance,
)


def test_campbell_gyroscopic_split_log_dec_and_iso1940():
    spec = RotorCampbellSpec(
        rotor_mass_kg=25.0, shaft_stiffness_n_per_m=4.0e7,
        polar_inertia_ip_kg_m2=0.12, transverse_inertia_id_kg_m2=0.20,
        angular_stiffness_n_m_per_rad=2.5e5, operating_rpm=6000.0,
        damping_ratio_zeta=0.06, iso_balance_grade_g=2.5, correction_radius_mm=100.0,
    )
    res = analyze_rotordynamics_campbell(spec)

    # Gyroscopic forward whirl > zero-spin > backward whirl
    assert res.forward_critical_1x_rpm > res.zero_spin_tilt_rpm > res.backward_critical_1x_rpm
    assert res.campbell_curve[-1].forward_whirl_rpm > res.campbell_curve[-1].backward_whirl_rpm
    assert res.log_decrement_delta == pytest.approx(2.0 * math.pi * 0.06 / math.sqrt(1.0 - 0.06 ** 2), rel=1e-9)
    assert res.is_stable is True

    u_per, m_per = compute_iso1940_unbalance(25.0, 6000.0, 2.5, correction_radius_mm=100.0)
    assert res.permissible_unbalance_g_mm == pytest.approx(u_per, rel=1e-9)
    assert res.permissible_balance_mass_g == pytest.approx(m_per, rel=1e-9)
    assert json.dumps(res.to_dict())

    # Operating right on Jeffcott critical triggers separation warning
    bad = analyze_rotordynamics_campbell(
        RotorCampbellSpec(25.0, 4.0e7, 0.12, 0.20, 2.5e5, operating_rpm=res.jeffcott_critical_rpm, damping_ratio_zeta=0.01)
    )
    assert bad.separation_ok is False
    assert bad.is_stable is False
    assert len(bad.warnings) == 2


def test_validation_and_import_hygiene():
    with pytest.raises(ValueError, match='damping_ratio_zeta'):
        analyze_rotordynamics_campbell(RotorCampbellSpec(20.0, 1e7, 0.1, 0.2, 1e5, 3000.0, damping_ratio_zeta=1.2))
    code = (
        'import sys, kenforma.physics.rotordynamics_campbell; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
