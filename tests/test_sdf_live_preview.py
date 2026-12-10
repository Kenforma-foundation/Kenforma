"""Tests for Vectorized Analytic CSG/SDF Evaluator & Surface-Nets Live Preview."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.sdf_live_preview import (
    SdfBox,
    SdfCylinder,
    SdfSmoothUnion,
    SdfSphere,
    SdfSubtract,
    SdfTorus,
    evaluate_sdf,
    extract_sdf_preview_mesh,
)


def test_analytic_sdf_csg_primitives_and_smooth_union() -> None:
    box = SdfBox((0.0, 0.0, 0.0), (10.0, 10.0, 5.0))
    hole = SdfCylinder((0.0, 0.0, 0.0), radius=4.0, half_height=8.0)
    plate = SdfSubtract(box, hole)

    pts = np.array(
        [
            [0.0, 0.0, 0.0],    # inside hole -> outside plate (> 0)
            [7.0, 0.0, 0.0],    # inside solid plate (< 0)
            [20.0, 0.0, 0.0],   # outside plate (> 0)
        ],
        dtype=np.float32,
    )
    d = evaluate_sdf(plate, pts)
    assert d[0] > 0.0
    assert d[1] < 0.0
    assert d[2] > 0.0

    # Smooth union blends two spheres with smaller distance at the neck than hard union
    s1 = SdfSphere((-3.0, 0.0, 0.0), 3.0)
    s2 = SdfSphere((3.0, 0.0, 0.0), 3.0)
    su = SdfSmoothUnion(s1, s2, k=2.0)
    neck = np.array([[0.0, 0.0, 0.0]], dtype=np.float32)
    assert float(evaluate_sdf(su, neck)[0]) < 0.0


def test_surface_nets_extracts_valid_sphere_and_torus_meshes() -> None:
    sphere = SdfSphere((0.0, 0.0, 0.0), 8.0)
    mesh = extract_sdf_preview_mesh(sphere, (-12.0, -12.0, -12.0), (12.0, 12.0, 12.0), resolution=(20, 20, 20))
    assert mesh.active_cells > 100
    assert mesh.vertices.shape[0] == mesh.active_cells
    assert mesh.indices.shape[0] > 100
    assert int(mesh.indices.max()) < mesh.vertices.shape[0]
    # All extracted vertices should lie close to radius 8.0
    radii = np.linalg.norm(mesh.vertices, axis=1)
    assert float(np.mean(radii)) == pytest.approx(8.0, abs=0.6)
    assert np.allclose(np.linalg.norm(mesh.normals, axis=1), 1.0, atol=1e-4)

    torus = SdfTorus((0.0, 0.0, 0.0), major_radius=6.0, minor_radius=2.0)
    t_mesh = extract_sdf_preview_mesh(torus, (-10.0, -10.0, -4.0), (10.0, 10.0, 4.0), resolution=(18, 18, 10))
    assert t_mesh.indices.shape[0] > 50


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="resolution"):
        extract_sdf_preview_mesh(SdfSphere((0, 0, 0), 1.0), (-2, -2, -2), (2, 2, 2), resolution=(2, 10, 10))
