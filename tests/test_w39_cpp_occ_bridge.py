"""Tests for Wave 39 PR 3/3: direct C++20 + OpenMP OpenCASCADE tessellation bridge."""

from __future__ import annotations

import shutil
import subprocess
import sys

import numpy as np
import pytest

from kenforma._native.occ_bridge import (
    _discover_occt_dirs,
    build_occ_native,
    clear_occ_native_cache,
    is_occ_native_available,
    shape_bbox_and_faces_native,
    tessellate_shape_native,
)


def test_discover_occt_dirs_falls_back_to_base_prefix_in_venv(monkeypatch, tmp_path):
    """When running inside a venv over a conda OCC env, discover OCCT via sys.base_prefix."""
    venv_dir = tmp_path / 'venv'
    venv_dir.mkdir()
    conda_dir = tmp_path / 'conda_occ'
    inc = conda_dir / 'include' / 'opencascade'
    lib = conda_dir / 'lib'
    inc.mkdir(parents=True)
    lib.mkdir(parents=True)
    (inc / 'BRepMesh_IncrementalMesh.hxx').write_text('// stub\n', encoding='utf-8')
    (lib / 'libTKBRep.so').write_bytes(b'')

    monkeypatch.setattr(sys, 'prefix', str(venv_dir))
    monkeypatch.setattr(sys, 'base_prefix', str(conda_dir))
    monkeypatch.delenv('KF_OCC_PREFIX', raising=False)
    monkeypatch.delenv('CONDA_PREFIX', raising=False)

    found_inc, found_lib = _discover_occt_dirs()
    assert found_inc == inc
    assert found_lib == lib


def test_occ_bridge_opt_out_and_missing_lib_fallback(monkeypatch, tmp_path):
    """KENFORMA_OCC_NATIVE=0 and uncompiled paths fall back cleanly to None."""
    clear_occ_native_cache()
    monkeypatch.setenv('KENFORMA_OCC_NATIVE', '0')
    assert is_occ_native_available() is False
    assert tessellate_shape_native(object()) is None
    assert shape_bbox_and_faces_native(object()) is None

    monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
    missing = tmp_path / 'nonexistent_occ_native.so'
    assert is_occ_native_available(lib_path=missing) is False
    assert tessellate_shape_native(object(), lib_path=missing) is None
    clear_occ_native_cache()


def test_zero_occ_qt_sympy_import_hygiene_occ_bridge():
    """Importing kenforma._native.occ_bridge must not eagerly import OCC/PyQt6/SymPy."""
    code = (
        "import sys, kenforma._native.occ_bridge; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL', 'sympy'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_native_bridge_compiles_and_matches_python_tessellation(tmp_path):
    """Compile occ_tessellate_bridge.cpp against live OCCT and verify parity on box, cylinder, boolean."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    if sys.platform != 'win32' and not (shutil.which('g++') or shutil.which('clang++')):
        pytest.skip('No C++20 compiler on PATH')

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    from kenforma.geometry.step_tessellate import tessellate_shape

    lib_path = build_occ_native(out_dir=tmp_path)
    try:
        assert lib_path.is_file()
        assert is_occ_native_available(lib_path=lib_path) is True

        box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 20.0, 10.0).Shape()
        cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 10.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 6.0, 14.0).Shape()
        holed_box = BRepAlgoAPI_Cut(box, cyl).Shape()

        cases = [
            ('box', box, 6, (0.0, 0.0, 0.0), (0.04, 0.02, 0.01)),
            ('cyl', cyl, 3, (0.014, 0.004, -0.002), (0.026, 0.016, 0.012)),
            ('holed_box', holed_box, 7, (0.0, 0.0, 0.0), (0.04, 0.02, 0.01)),
        ]
        for label, shape, expected_faces, exp_lo, exp_hi in cases:
            bbox_faces = shape_bbox_and_faces_native(shape, lib_path=lib_path)
            assert bbox_faces is not None, label
            (lo, hi), n_faces = bbox_faces
            assert n_faces == expected_faces, label
            np.testing.assert_allclose(lo, exp_lo, atol=1e-4)
            np.testing.assert_allclose(hi, exp_hi, atol=1e-4)

            native_mesh = tessellate_shape_native(shape, linear_deflection=0.1, lib_path=lib_path)
            assert native_mesh is not None, label
            assert native_mesh.n_vertices > 0 and native_mesh.n_triangles > 0
            assert native_mesh.positions.shape == (native_mesh.n_vertices, 3)
            assert native_mesh.indices.shape == (native_mesh.n_triangles, 3)
            assert native_mesh.normals.shape == (native_mesh.n_triangles, 3)
            assert np.all(np.isfinite(native_mesh.positions))
            assert np.all(np.isfinite(native_mesh.normals))
            assert int(native_mesh.indices.min()) >= 0
            assert int(native_mesh.indices.max()) < native_mesh.n_vertices

            # Unit normals and bbox parity with Python tessellate_shape
            norms = np.linalg.norm(native_mesh.normals.astype(np.float64), axis=1)
            np.testing.assert_allclose(norms, 1.0, atol=1e-4)
            py_mesh = tessellate_shape(shape, deflection_mm=0.1)
            assert native_mesh.n_triangles == py_mesh.n_triangles
            np.testing.assert_allclose(native_mesh.bbox_si[0], py_mesh.bbox_si[0], atol=1e-4)
            np.testing.assert_allclose(native_mesh.bbox_si[1], py_mesh.bbox_si[1], atol=1e-4)
    finally:
        clear_occ_native_cache()
