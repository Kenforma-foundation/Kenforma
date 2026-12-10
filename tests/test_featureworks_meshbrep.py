"""Tests for FeatureWorks recognition, 3D heightmap textures & mesh-to-B-Rep fit (Sprint 107 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.features.featureworks_meshbrep import (
    HeightmapTextureSpec,
    fit_mesh_patch_to_surface,
    generate_heightmap_texture,
    recognize_features_from_brep,
)


@pytest.mark.parametrize('pattern', ['knurl', 'dimple', 'ribbed'])
def test_heightmap_texture_patterns(pattern: str) -> None:
    res = generate_heightmap_texture(HeightmapTextureSpec(pattern=pattern, amplitude_mm=0.8))
    assert res.pattern == pattern
    assert res.peak_to_valley_mm > 0.5
    assert res.rms_height_mm > 0.1
    assert res.added_volume_mm3 > 100.0


def test_mesh_patch_fitting_plane_and_paraboloid() -> None:
    xs = np.linspace(-10.0, 10.0, 7)
    ys = np.linspace(-10.0, 10.0, 7)
    xx, yy = np.meshgrid(xs, ys)
    # Exact plane z = 2 + 0.3x - 0.1y
    pts_plane = np.column_stack([xx.ravel(), yy.ravel(), 2.0 + 0.3 * xx.ravel() - 0.1 * yy.ravel()])
    fit_p = fit_mesh_patch_to_surface(pts_plane)
    assert fit_p.classified_surface == 'plane'
    assert fit_p.rms_error_mm < 1e-10

    # Exact paraboloid z = 0.02*(x^2 + y^2)
    pts_para = np.column_stack([xx.ravel(), yy.ravel(), 0.02 * (xx.ravel() ** 2 + yy.ravel() ** 2)])
    fit_q = fit_mesh_patch_to_surface(pts_para)
    assert fit_q.classified_surface == 'paraboloid'
    assert fit_q.rms_error_mm < 1e-10


@pytest.mark.occ
def test_featureworks_brep_recognition_and_occ_patch_fit() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    block = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 60.0, 40.0, 20.0).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(30.0, 20.0, -1.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 22.0).Shape()
    cut = BRepAlgoAPI_Cut(block, hole)
    cut.Build()

    rep = recognize_features_from_brep(cut.Shape())
    assert rep.n_planar_faces == 6
    assert rep.n_cylindrical_faces == 1
    cyl_feats = [f for f in rep.features if f.surface_type == 'cylinder']
    assert cyl_feats[0].radius_mm == pytest.approx(8.0)

    # Also test OCC BSpline face construction from point cloud
    xs = np.linspace(-10.0, 10.0, 7)
    ys = np.linspace(-10.0, 10.0, 7)
    xx, yy = np.meshgrid(xs, ys)
    pts = np.column_stack([xx.ravel(), yy.ravel(), 0.02 * (xx.ravel() ** 2 + yy.ravel() ** 2)])
    fit_occ = fit_mesh_patch_to_surface(pts, build_occ_face=True)
    assert fit_occ.occ_is_valid is True


def test_featureworks_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.featureworks_meshbrep import HeightmapTextureSpec, generate_heightmap_texture\n'
        'r = generate_heightmap_texture(HeightmapTextureSpec())\n'
        'assert r.peak_to_valley_mm > 0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
