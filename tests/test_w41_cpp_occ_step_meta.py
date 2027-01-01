"""Tests for Wave 41 PR 1/3: C++20/OpenMP OCCT face fingerprints & STEP metadata reader."""

from __future__ import annotations

import shutil
import sys

import numpy as np
import pytest

from kenforma._native.occ_bridge import (
    build_occ_native,
    clear_occ_native_cache,
    extract_face_fingerprints_native,
    read_step_bbox_and_faces_native,
)


def test_face_fingerprints_and_step_meta_opt_out_and_missing_lib(monkeypatch, tmp_path):
    """KENFORMA_OCC_NATIVE=0 and missing lib fall back cleanly to None."""
    clear_occ_native_cache()
    monkeypatch.setenv('KENFORMA_OCC_NATIVE', '0')
    assert extract_face_fingerprints_native(object()) is None
    assert read_step_bbox_and_faces_native(tmp_path / 'a.step') is None

    monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
    missing = tmp_path / 'missing_occ_native.so'
    assert extract_face_fingerprints_native(object(), lib_path=missing) is None
    assert read_step_bbox_and_faces_native(tmp_path / 'a.step', lib_path=missing) is None
    clear_occ_native_cache()


@pytest.mark.occ
def test_occ_native_face_fingerprints_and_step_reader_parity(monkeypatch, tmp_path):
    """Compiled C++20/OpenMP fingerprints match Python face_sort_key & named_import_face_pairs."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    if sys.platform != 'win32' and not (shutil.which('g++') or shutil.which('clang++')):
        pytest.skip('No C++20 compiler on PATH')

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    from kenforma.geometry.step_import import (
        face_sort_key,
        iter_faces,
        named_import_face_pairs,
        shape_bbox_si,
        surface_kind_name,
        _surface_kind_table,
    )

    lib_path = build_occ_native(out_dir=tmp_path)
    try:
        box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 20.0, 10.0).Shape()
        cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 10.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 6.0, 14.0).Shape()
        holed = BRepAlgoAPI_Cut(box, cyl).Shape()

        py_faces = iter_faces(holed)
        fp = extract_face_fingerprints_native(holed, lib_path=lib_path)
        assert fp is not None
        assert fp['n_faces'] == len(py_faces) == 7
        assert fp['surf_types'].shape == (7,)
        assert fp['props'].shape == (7, 10)
        assert fp['n_edges'].shape == (7,)

        kind_table = _surface_kind_table()
        for idx, face in enumerate(py_faces):
            assert kind_table.get(int(fp['surf_types'][idx]), 'other') == surface_kind_name(face)
            area, cx, cy, cz = face_sort_key(face)
            np.testing.assert_allclose(fp['props'][idx, :4], [area, cx, cy, cz], rtol=1e-9, atol=1e-9)
            assert int(fp['n_edges'][idx]) >= 1

        # Verify named_import_face_pairs produces identical ordering with native ON vs OFF
        monkeypatch.setenv('KENFORMA_OCC_NATIVE', '0')
        clear_occ_native_cache()
        py_pairs = [name for name, _ in named_import_face_pairs(holed, 'PartA')]

        monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
        monkeypatch.setenv('KENFORMA_OCC_NATIVE_LIB', str(lib_path))
        clear_occ_native_cache()
        native_pairs = [name for name, _ in named_import_face_pairs(holed, 'PartA')]
        assert native_pairs == py_pairs

        # Verify direct C++ STEP reader bbox & face count parity
        step_file = tmp_path / 'holed_box.step'
        writer = STEPControl_Writer()
        writer.Transfer(holed, STEPControl_AsIs)
        writer.Write(str(step_file))
        step_meta = read_step_bbox_and_faces_native(step_file, lib_path=lib_path)
        if step_meta is not None:
            (lo, hi), n_faces = step_meta
            py_lo, py_hi = shape_bbox_si(holed)
            assert n_faces == 7
            np.testing.assert_allclose(lo, py_lo, atol=1e-4)
            np.testing.assert_allclose(hi, py_hi, atol=1e-4)
    finally:
        clear_occ_native_cache()
