"""Tests for Tolerance v8: 3-2-1 Kinematic Fixture-Locator Sensitivity & Pin Clearance."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.tolerance.fixture_locator_321 import (
    FeatureTargetSpec,
    FixtureLocatorSpec,
    analyze_fixture_321,
    build_round_diamond_pin_fixture,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing fixture_locator_321 in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.tolerance.fixture_locator_321\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_round_diamond_pin_fixture_exact_yaw_and_lever_arm() -> None:
    """Verify exact yaw d_theta_z = (r_clear + d_clear) / L and lever-arm amplification."""
    target_near = FeatureTargetSpec('HoleNear', (50.0, 0.0, 20.0))
    target_far = FeatureTargetSpec('HoleFar', (200.0, 0.0, 20.0))
    res = build_round_diamond_pin_fixture(
        pad_xy_mm=[(0.0, 0.0), (100.0, 0.0), (0.0, 100.0)],
        pad_tolerance=0.01 * mm,
        round_pin_xy_mm=(0.0, 0.0),
        round_pin_diametral_clearance=0.04 * mm,  # radial = 0.02 mm
        diamond_pin_xy_mm=(100.0, 0.0),
        diamond_pin_diametral_clearance=0.06 * mm,  # radial = 0.03 mm
        targets=[target_near, target_far],
    )
    # Exact WC yaw = (0.02 + 0.03) / 100.0 = 0.0005 rad = 0.5 mrad
    assert res.pose_wc_rotation_mrad[2] == pytest.approx(0.5, rel=1e-9)
    # Exact WC dy at (200, 0, 20): 0.08 mm from pin yaw + 0.004 mm from Z-pad roll (20 * 0.02/100) = 0.084 mm
    f_near, f_far = res.feature_errors
    assert f_far.wc_xyz_mm[1] == pytest.approx(0.084, rel=1e-9)
    assert f_far.wc_3d_mm > f_near.wc_3d_mm
    assert f_far.rss_3d_mm < f_far.wc_3d_mm
    assert sum(p for _, p in f_far.variance_pareto_pct) == pytest.approx(100.0, rel=1e-9)

    # Wider pin spacing strictly reduces yaw error
    wide = build_round_diamond_pin_fixture(
        pad_xy_mm=[(0.0, 0.0), (200.0, 0.0), (0.0, 100.0)],
        pad_tolerance=0.01 * mm,
        round_pin_xy_mm=(0.0, 0.0),
        round_pin_diametral_clearance=0.04 * mm,
        diamond_pin_xy_mm=(200.0, 0.0),
        diamond_pin_diametral_clearance=0.06 * mm,
        targets=[target_far],
    )
    assert wide.pose_wc_rotation_mrad[2] == pytest.approx(0.25, rel=1e-9)

    payload = json.loads(json.dumps(res.to_dict()))
    assert len(payload['feature_errors']) == 2


def test_inch_mm_pint_parity() -> None:
    """Equivalent inch and mm locator tolerances yield identical pose & feature errors."""
    r_mm = build_round_diamond_pin_fixture(
        pad_xy_mm=[(0.0, 0.0), (101.6, 0.0), (0.0, 101.6)],
        pad_tolerance=0.0254 * mm,
        round_pin_xy_mm=(0.0, 0.0),
        round_pin_diametral_clearance=0.0508 * mm,
        diamond_pin_xy_mm=(101.6, 0.0),
        diamond_pin_diametral_clearance=0.0508 * mm,
        targets=[FeatureTargetSpec('T', (127.0, 50.8, 25.4))],
    )
    r_in = build_round_diamond_pin_fixture(
        pad_xy_mm=[(0.0 * inch, 0.0 * inch), (4.0 * inch, 0.0 * inch), (0.0 * inch, 4.0 * inch)],
        pad_tolerance=0.001 * inch,
        round_pin_xy_mm=(0.0 * inch, 0.0 * inch),
        round_pin_diametral_clearance=0.002 * inch,
        diamond_pin_xy_mm=(4.0 * inch, 0.0 * inch),
        diamond_pin_diametral_clearance=0.002 * inch,
        targets=[FeatureTargetSpec('T', (5.0 * inch, 2.0 * inch, 1.0 * inch))],
    )
    assert r_in.feature_errors[0].rss_3d_mm == pytest.approx(r_mm.feature_errors[0].rss_3d_mm, rel=1e-9)
    assert r_in.pose_wc_rotation_mrad[2] == pytest.approx(r_mm.pose_wc_rotation_mrad[2], rel=1e-9)


def test_singular_layout_and_pint_type_refusals() -> None:
    """Collinear primary pads are rejected as singular; bare floats raise TypeError."""
    with pytest.raises(ValueError, match='singular'):
        build_round_diamond_pin_fixture(
            pad_xy_mm=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],  # collinear Z pads!
            pad_tolerance=0.01 * mm,
            round_pin_xy_mm=(0.0, 0.0),
            round_pin_diametral_clearance=0.04 * mm,
            diamond_pin_xy_mm=(100.0, 0.0),
            diamond_pin_diametral_clearance=0.04 * mm,
        )
    with pytest.raises(TypeError):
        FixtureLocatorSpec('L1', (0, 0, 0), (0, 0, 1), 0.01)
    with pytest.raises(TypeError):
        FixtureLocatorSpec('L1', (0, 0, 0), (0, 0, 1), 0.01 * degree)
    with pytest.raises(ValueError, match='Exactly 6'):
        analyze_fixture_321([FixtureLocatorSpec('L1', (0, 0, 0), (0, 0, 1), 0.01 * mm)])
