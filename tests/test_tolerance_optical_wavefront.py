"""Tests for Tolerance v12: Optical Mirror Wavefront RMS, Zernike Fit & Strehl Ratio."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.tolerance.optical_wavefront import (
    NOLL_MODE_NAMES,
    analyze_optical_wavefront,
    generate_zernike_surface_map,
    marechal_strehl_ratio,
)


def test_exact_noll_zernike_recovery_and_tilt_defocus_removal():
    assert len(NOLL_MODE_NAMES) == 11
    injected = {
        'piston': 120.0,
        'tip_x': 85.0,
        'tilt_y': -60.0,
        'defocus': 45.0,
        'astigmatism_oblique': 8.0,
        'astigmatism_vertical': -6.0,
        'coma_y': 5.0,
        'coma_x': -4.0,
        'trefoil_y': 3.0,
        'trefoil_x': -2.0,
        'primary_spherical': 12.0,
    }
    samples = generate_zernike_surface_map(50.0, injected, grid_n=19, is_reflective=True)
    res = analyze_optical_wavefront(samples, aperture_radius_mm=50.0, wavelength_nm=632.8, is_reflective=True)

    for mode, expected_nm in injected.items():
        assert res.zernike_coeffs_nm[mode] == pytest.approx(expected_nm, abs=1e-8)
    assert res.fit_residual_rms_nm == pytest.approx(0.0, abs=1e-9)

    # Removing tip/tilt and then defocus strictly reduces RMS and improves Strehl
    assert res.raw_rms_nm > res.ptt_removed_rms_nm > res.pttd_removed_rms_nm > 0.0
    assert res.strehl_pttd_removed > res.strehl_ptt_removed
    assert res.strehl_pttd_removed == pytest.approx(
        math.exp(-((2.0 * math.pi * res.pttd_removed_rms_waves) ** 2)), rel=1e-9
    )
    assert res.is_diffraction_limited is True
    assert res.passes_wavefront_spec is True
    assert res.dominant_aberration_mode == 'defocus'

    blob = json.dumps(res.to_dict())
    assert '"is_diffraction_limited": true' in blob


def test_severe_spherical_aberration_fails_marechal_strehl():
    assert marechal_strehl_ratio(0.0) == pytest.approx(1.0, rel=1e-12)
    assert marechal_strehl_ratio(1.0 / 14.0) > 0.80

    samples = generate_zernike_surface_map(
        100.0, {'primary_spherical': 110.0, 'coma_x': 15.0}, grid_n=17, is_reflective=True
    )
    res = analyze_optical_wavefront(samples, aperture_radius_mm=100.0, wavelength_nm=632.8)
    assert res.dominant_aberration_mode == 'primary_spherical'
    assert res.strehl_pttd_removed < 0.80
    assert res.is_diffraction_limited is False
    assert res.passes_wavefront_spec is False


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown Zernike mode'):
        generate_zernike_surface_map(50.0, {'quadrafoil': 10.0})
    with pytest.raises(ValueError, match='At least 15 samples'):
        analyze_optical_wavefront(np.zeros((10, 3)), aperture_radius_mm=50.0)
    with pytest.raises(ValueError, match='outside aperture radius'):
        pts = generate_zernike_surface_map(60.0, {'defocus': 10.0}, grid_n=9)
        analyze_optical_wavefront(pts, aperture_radius_mm=50.0)
    with pytest.raises(ValueError, match='rms_waves'):
        marechal_strehl_ratio(-0.1)


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.tolerance.optical_wavefront; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
