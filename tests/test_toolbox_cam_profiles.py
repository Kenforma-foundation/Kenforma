"""Tests for the Cam-Follower Profile Synthesis & S-V-A-J Kinematics Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.toolbox.cam_profiles import (
    CamProfileResult,
    CamSegment,
    synthesize_cam_profile,
)
from kenforma.units import degree, inch, mm


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.toolbox.cam_profiles must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.toolbox.cam_profiles; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize('motion_type', ['cycloidal', 'poly345'])
def test_cycloidal_and_poly345_zero_boundary_velocity_and_accel(motion_type):
    """Cycloidal and 3-4-5 polynomial segments have zero velocity and accel at dwell boundaries."""
    segs = (
        CamSegment(motion_type, 90.0, 0.0, 15.0),
        CamSegment('dwell', 90.0, 15.0, 15.0),
        CamSegment(motion_type, 90.0, 15.0, 0.0),
        CamSegment('dwell', 90.0, 0.0, 0.0),
    )
    res = synthesize_cam_profile(50.0 * mm, 10.0 * mm, segs, n_samples=360)
    assert isinstance(res, CamProfileResult)
    # Index 0 is theta=0 deg (rise start); index 90 is theta=90 deg (rise end / high dwell)
    assert abs(res.velocity_mm_per_rad[0]) < 1e-9
    assert abs(res.accel_mm_per_rad2[0]) < 1e-9
    assert abs(res.velocity_mm_per_rad[90]) < 1e-9
    assert abs(res.accel_mm_per_rad2[90]) < 1e-9
    assert max(res.lift_mm) == pytest.approx(15.0, abs=1e-6)
    assert res.pressure_angle_ok is True
    assert res.undercut_free is True

    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['pressure_angle_ok'] is True
    assert decoded['undercut_free'] is True


def test_harmonic_nonzero_boundary_accel_and_base_radius_pressure_angle_effect():
    """Harmonic has non-zero boundary accel; larger base radius reduces pressure angle; tiny triggers undercut."""
    segs = (
        CamSegment('harmonic', 90.0, 0.0, 20.0),
        CamSegment('dwell', 90.0, 20.0, 20.0),
        CamSegment('harmonic', 90.0, 20.0, 0.0),
        CamSegment('dwell', 90.0, 0.0, 0.0),
    )
    r_small = synthesize_cam_profile(12.0 * mm, 10.0 * mm, segs, n_samples=360)
    r_med = synthesize_cam_profile(40.0 * mm, 10.0 * mm, segs, n_samples=360)
    r_large = synthesize_cam_profile(80.0 * mm, 10.0 * mm, segs, n_samples=360)

    # Harmonic has non-zero acceleration right at u=0 (theta=0 deg)
    assert abs(r_med.accel_mm_per_rad2[0]) > 1.0
    # Larger base radius strictly lowers max pressure angle
    assert r_large.max_pressure_angle_deg < r_med.max_pressure_angle_deg < r_small.max_pressure_angle_deg
    # Small base radius with 20mm lift over 90 deg triggers pressure-angle & undercut flags
    assert r_small.pressure_angle_ok is False or r_small.undercut_free is False
    assert r_large.pressure_angle_ok is True and r_large.undercut_free is True


def test_inch_mm_parity_and_validation_refusals():
    """Inch and mm base/roller radii match; invalid spans, discontinuities, and bare numbers raise."""
    segs = (
        CamSegment('cycloidal', 180.0, 0.0, 10.0),
        CamSegment('cycloidal', 180.0, 10.0, 0.0),
    )
    r_in = synthesize_cam_profile(2.0 * inch, 0.5 * inch, segs, n_samples=72)
    r_mm = synthesize_cam_profile(50.8 * mm, 12.7 * mm, segs, n_samples=72)
    assert r_in.max_pressure_angle_deg == pytest.approx(r_mm.max_pressure_angle_deg, rel=1e-9)
    assert r_in.min_radius_of_curvature_mm == pytest.approx(r_mm.min_radius_of_curvature_mm, rel=1e-9)

    with pytest.raises(TypeError):
        synthesize_cam_profile(50.0, 10.0 * mm, segs)
    with pytest.raises(TypeError):
        synthesize_cam_profile(50.0 * degree, 10.0 * mm, segs)
    with pytest.raises(ValueError, match='360.0'):
        synthesize_cam_profile(50.0 * mm, 10.0 * mm, (CamSegment('dwell', 180.0, 0.0, 0.0),))
    with pytest.raises(ValueError, match='Discontinuous'):
        synthesize_cam_profile(
            50.0 * mm,
            10.0 * mm,
            (CamSegment('cycloidal', 180.0, 0.0, 10.0), CamSegment('dwell', 180.0, 5.0, 5.0)),
        )
    with pytest.raises(ValueError):
        CamSegment('dwell', 90.0, 0.0, 5.0)
