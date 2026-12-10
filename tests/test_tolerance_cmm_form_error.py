"""Tests for CMM Sampling Plan & Least-Squares Circle/Plane/Cylinder Form-Error Engine."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.tolerance.cmm_form_error import (
    audit_cmm_form_inspection,
    check_cmm_sampling_adequacy,
    fit_circle_roundness,
    fit_cylinder_cylindricity,
    fit_plane_flatness,
)


def test_nyquist_sampling_adequacy():
    ok = check_cmm_sampling_adequacy(15, max_lobe_harmonic=7)
    assert ok.min_points_nyquist == 15
    assert ok.nyquist_adequate is True
    assert ok.aliasing_risk is False
    assert ok.angular_step_deg == pytest.approx(24.0, rel=1e-9)

    bad = check_cmm_sampling_adequacy(14, max_lobe_harmonic=7)
    assert bad.nyquist_adequate is False
    assert bad.aliasing_risk is True


def test_circle_roundness_exact_and_lobed():
    theta = np.linspace(0.0, 2.0 * math.pi, 36, endpoint=False)
    cx_true, cy_true, r_true = 12.5, -7.25, 25.0
    pts_exact = np.column_stack([cx_true + r_true * np.cos(theta), cy_true + r_true * np.sin(theta)])
    res_exact = fit_circle_roundness(pts_exact, tolerance_mm=0.02, max_lobe_harmonic=7)
    assert res_exact.center_mm == pytest.approx((cx_true, cy_true), abs=1e-9)
    assert res_exact.radius_mm == pytest.approx(r_true, abs=1e-9)
    assert res_exact.roundness_error_mm == pytest.approx(0.0, abs=1e-9)
    assert res_exact.passes_tolerance is True
    assert res_exact.sampling.nyquist_adequate is True

    # 3-lobe error with amplitude 0.015 mm -> peak-to-valley 0.030 mm
    amp = 0.015
    r_lobed = r_true + amp * np.cos(3.0 * theta)
    pts_lobed = np.column_stack([cx_true + r_lobed * np.cos(theta), cy_true + r_lobed * np.sin(theta)])
    res_fail = fit_circle_roundness(pts_lobed, tolerance_mm=0.02, max_lobe_harmonic=5, feature_name='bore_A')
    assert res_fail.roundness_error_mm == pytest.approx(2.0 * amp, abs=1e-4)
    assert res_fail.passes_tolerance is False
    assert res_fail.utilization_ratio == pytest.approx(1.5, abs=1e-2)


def test_plane_flatness_tilted_with_ripple():
    xs = np.linspace(-20.0, 20.0, 5)
    ys = np.linspace(-15.0, 15.0, 5)
    gx, gy = np.meshgrid(xs, ys)
    x_flat, y_flat = gx.ravel(), gy.ravel()
    # Plane normal proportional to (-0.2, 0.1, 1.0)
    n_true = np.array([-0.2, 0.1, 1.0])
    n_true = n_true / np.linalg.norm(n_true)
    z_base = 5.0 + 0.2 * x_flat - 0.1 * y_flat
    base_pts = np.column_stack([x_flat, y_flat, z_base])
    # Add alternating +/- 0.012 mm normal ripple -> flatness = 0.024 mm
    signs = np.where((np.arange(len(x_flat)) % 2) == 0, 1.0, -1.0)
    pts = base_pts + np.outer(0.012 * signs, n_true)

    res = fit_plane_flatness(pts, tolerance_mm=0.03, feature_name='datum_A')
    assert abs(float(np.dot(res.normal, n_true))) == pytest.approx(1.0, abs=1e-5)
    assert res.flatness_error_mm == pytest.approx(0.024, abs=1e-4)
    assert res.passes_tolerance is True


def test_cylinder_cylindricity_tilted_and_axis_guided():
    # Build tilted cylinder along normalized axis (0.1, -0.05, 1.0), length 60 mm, radius 15 mm
    axis_true = np.array([0.1, -0.05, 1.0])
    axis_true = axis_true / np.linalg.norm(axis_true)
    u = np.cross(axis_true, np.array([1.0, 0.0, 0.0]))
    u /= np.linalg.norm(u)
    v = np.cross(axis_true, u)
    p0 = np.array([3.0, -2.0, 1.0])

    r_true = 15.0
    amp = 0.010
    pts_list = []
    for z_val in np.linspace(-30.0, 30.0, 4):
        for th in np.linspace(0.0, 2.0 * math.pi, 20, endpoint=False):
            r = r_true + amp * math.cos(2.0 * th)
            pt = p0 + z_val * axis_true + r * (math.cos(th) * u + math.sin(th) * v)
            pts_list.append(pt)
    pts = np.array(pts_list)

    res_free = fit_cylinder_cylindricity(pts, tolerance_mm=0.025, feature_name='journal_1')
    assert abs(float(np.dot(res_free.axis_direction, axis_true))) == pytest.approx(1.0, abs=1e-5)
    assert res_free.radius_mm == pytest.approx(r_true, abs=1e-4)
    assert res_free.axial_span_mm == pytest.approx(60.0, abs=1e-2)
    assert res_free.cylindricity_error_mm == pytest.approx(2.0 * amp, abs=1e-4)
    assert res_free.passes_tolerance is True

    res_hint = fit_cylinder_cylindricity(pts, tolerance_mm=0.015, axis_hint=axis_true, feature_name='journal_tight')
    assert res_hint.cylindricity_error_mm == pytest.approx(2.0 * amp, abs=1e-4)
    assert res_hint.passes_tolerance is False


def test_audit_dossier_and_validation_guards():
    th = np.linspace(0.0, 2.0 * math.pi, 20, endpoint=False)
    c_ok = fit_circle_roundness(np.column_stack([10.0 * np.cos(th), 10.0 * np.sin(th)]), tolerance_mm=0.02, feature_name='c1')
    p_ok = fit_plane_flatness([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0.005]], tolerance_mm=0.02, feature_name='p1')
    dossier = audit_cmm_form_inspection([c_ok, p_ok])
    assert dossier.n_features == 2
    assert dossier.all_passed is True
    assert dossier.all_sampling_adequate is True
    assert dossier.worst_feature == 'p1'
    blob = json.dumps(dossier.to_dict())
    assert '"all_passed": true' in blob

    with pytest.raises(ValueError, match='collinear'):
        fit_circle_roundness([[0.0, 0.0], [1.0, 1.0], [2.0, 2.0]])
    with pytest.raises(ValueError, match='collinear'):
        fit_plane_flatness([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
    with pytest.raises(ValueError, match='at least 5'):
        fit_cylinder_cylindricity([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    with pytest.raises(ValueError, match='non-empty'):
        audit_cmm_form_inspection([])


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.tolerance.cmm_form_error; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
