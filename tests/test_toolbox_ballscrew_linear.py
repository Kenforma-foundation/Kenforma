"""Tests for Mechanical Toolbox: Ball-Screw, Lead-Screw & Linear-Guide Sizing."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.toolbox.ballscrew_linear import (
    BallScrewSpec,
    LinearGuideSpec,
    analyze_ball_screw,
    analyze_linear_guide,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing ballscrew_linear in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.ballscrew_linear\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ball_screw_buckling_critical_speed_l10_and_acme_self_locking() -> None:
    """Verify end-support buckling scaling, critical speed, ISO 3408 L10, and Acme lock."""
    base = BallScrewSpec(
        nominal_diameter=25.0 * mm, root_diameter=21.5 * mm, lead=10.0 * mm,
        unsupported_length=800.0 * mm, dynamic_load_rating_ca_n=18000.0,
        end_support='fixed_supported', efficiency=0.90,
    )
    ff = BallScrewSpec(
        nominal_diameter=25.0 * mm, root_diameter=21.5 * mm, lead=10.0 * mm,
        unsupported_length=800.0 * mm, dynamic_load_rating_ca_n=18000.0,
        end_support='fixed_fixed', efficiency=0.90,
    )
    r_fs = analyze_ball_screw(base, axial_load_n=3000.0, operating_rpm=1200.0)
    r_ff = analyze_ball_screw(ff, axial_load_n=3000.0, operating_rpm=1200.0)

    assert r_ff.euler_buckling_load_n == pytest.approx(2.0 * r_fs.euler_buckling_load_n, rel=1e-9)
    assert r_ff.critical_speed_rpm > r_fs.critical_speed_rpm > 1200.0
    assert r_fs.l10_revolutions == pytest.approx(((18000.0 / 3000.0) ** 3) * 1e6, rel=1e-9)
    assert r_fs.back_driving_efficiency > 0.8
    assert r_fs.self_locking is False
    assert r_fs.passes_design is True

    # Acme lead screw with small lead is self-locking
    acme = BallScrewSpec(
        nominal_diameter=25.0 * mm, root_diameter=20.0 * mm, lead=5.0 * mm,
        unsupported_length=600.0 * mm, dynamic_load_rating_ca_n=15000.0,
    )
    r_acme = analyze_ball_screw(acme, axial_load_n=2500.0, operating_rpm=300.0, is_acme_lead_screw=True, acme_friction_coeff=0.15)
    assert r_acme.self_locking is True
    assert r_acme.back_driving_efficiency == 0.0
    assert r_acme.forward_efficiency < 0.5

    payload = json.loads(json.dumps(r_fs.to_dict()))
    assert payload['passes_design'] is True


def test_linear_guide_ball_vs_roller_l10_and_moment_load() -> None:
    """Verify ball (p=3) vs roller (p=10/3) L10 travel distance, moment arm, and static SF."""
    ball = LinearGuideSpec(24000.0, 42000.0, rolling_element='ball', reference_life_km=50.0, load_factor_fw=1.2)
    roller = LinearGuideSpec(24000.0, 42000.0, rolling_element='roller', reference_life_km=50.0, load_factor_fw=1.2)

    rb = analyze_linear_guide(ball, 4000.0, lateral_load_n=1000.0, moment_load_nm=50.0, moment_arm=50.0 * mm)
    rr = analyze_linear_guide(roller, 4000.0, lateral_load_n=1000.0, moment_load_nm=50.0, moment_arm=50.0 * mm)

    # P_eq = 1.2 * (4000 + 1000 + 50/0.05) = 7200 N
    assert rb.equivalent_load_n == pytest.approx(7200.0, rel=1e-9)
    assert rb.l10_km == pytest.approx(50.0 * ((24000.0 / 7200.0) ** 3), rel=1e-9)
    assert rr.l10_km > rb.l10_km
    assert rb.passes_static is True

    # Inch / mm Pint parity
    rb_in = analyze_linear_guide(ball, 4000.0, lateral_load_n=1000.0, moment_load_nm=50.0, moment_arm=(50.0 / 25.4) * inch)
    assert rb_in.l10_km == pytest.approx(rb.l10_km, rel=1e-9)

    payload = json.loads(json.dumps(rb.to_dict()))
    assert payload['rolling_element'] == 'ball'


def test_refusals_pint_types_and_invalid_inputs() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        BallScrewSpec(25.0, 21.5 * mm, 10.0 * mm, 800.0 * mm, 18000.0)
    with pytest.raises(TypeError):
        BallScrewSpec(25.0 * degree, 21.5 * mm, 10.0 * mm, 800.0 * mm, 18000.0)
    with pytest.raises(ValueError, match='root_diameter'):
        BallScrewSpec(25.0 * mm, 26.0 * mm, 10.0 * mm, 800.0 * mm, 18000.0)
    with pytest.raises(ValueError, match='end_support'):
        BallScrewSpec(25.0 * mm, 21.5 * mm, 10.0 * mm, 800.0 * mm, 18000.0, end_support='magic')

    lg = LinearGuideSpec(20000.0, 35000.0)
    with pytest.raises(ValueError, match='moment_arm'):
        analyze_linear_guide(lg, 1000.0, moment_load_nm=20.0)
    with pytest.raises(ValueError, match='rolling_element'):
        LinearGuideSpec(20000.0, 35000.0, rolling_element='needle')
