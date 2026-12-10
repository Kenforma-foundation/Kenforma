"""Tests for Class-A NURBS zebra, curvature combs, degree elevation & fairing (Sprint 111 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.features.nurbs_class_a import (
    analyze_class_a_surface,
    build_class_a_occ_surface,
    elevate_bezier_degree,
    evaluate_bezier_curve,
    fair_control_polygon,
    insert_bspline_knot,
)


def _sample_dome_grid(nu: int = 11, nv: int = 11) -> np.ndarray:
    u = np.linspace(-25.0, 25.0, nu)
    v = np.linspace(-20.0, 20.0, nv)
    uu, vv = np.meshgrid(u, v, indexing='ij')
    zz = 12.0 * np.cos(uu * 0.04) * np.cos(vv * 0.05)
    return np.stack([uu, vv, zz], axis=-1)


def test_bezier_degree_elevation_knot_insertion_and_fairing() -> None:
    ctrl = np.array([[0.0, 0.0, 0.0], [10.0, 15.0, 0.0], [25.0, 12.0, 0.0], [40.0, 0.0, 0.0]])
    elev = elevate_bezier_degree(ctrl)
    assert elev.shape == (5, 3)
    ts = np.linspace(0.0, 1.0, 9)
    assert np.allclose(evaluate_bezier_curve(ctrl, ts), evaluate_bezier_curve(elev, ts), atol=1e-10)

    knots = (0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0)
    new_pts, new_knots = insert_bspline_knot(ctrl, knots, degree=3, u_new=0.5)
    assert new_pts.shape == (5, 3)
    assert len(new_knots) == 9

    noisy = np.array([
        [0.0, 0.0], [10.0, 0.0], [20.0, 4.0], [30.0, -3.0], [40.0, 3.0], [50.0, 0.0], [60.0, 0.0],
    ])
    faired, e0, e1 = fair_control_polygon(noisy, iterations=10, alpha=0.3, clamp_tangents=True)
    assert e1 < 0.25 * e0
    assert np.allclose(faired[:2], noisy[:2])
    assert np.allclose(faired[-2:], noisy[-2:])


def test_class_a_curvature_and_zebra_reflection() -> None:
    grid = _sample_dome_grid()
    rep = analyze_class_a_surface(grid, n_zebra_stripes=12)
    assert rep.surface_area_mm2 > 2000.0
    assert rep.max_gaussian_k > 0.0
    assert 0.0 < rep.zebra_continuity_score <= 1.0
    assert rep.max_comb_magnitude > 0.0


@pytest.mark.occ
def test_class_a_occ_bspline_surface() -> None:
    res = build_class_a_occ_surface(_sample_dome_grid(9, 9))
    assert res.is_valid is True
    assert res.u_degree == 3 and res.v_degree == 3
    assert res.surface_area_mm2 == pytest.approx(res.report.surface_area_mm2, rel=0.05)


def test_nurbs_class_a_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'import numpy as np\n'
        'from kenforma.features.nurbs_class_a import elevate_bezier_degree\n'
        'e = elevate_bezier_degree(np.array([[0.0, 0.0], [1.0, 1.0], [2.0, 0.0]]))\n'
        'assert e.shape == (4, 2)\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
