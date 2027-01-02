"""Wave 50 PR 2/3 tests: Direct C++20/OpenMP OCCT mass-properties & min-distance batching."""

from __future__ import annotations

import math
import re
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma._native.occ_batch import _batch_native_disabled
from kenforma._native.occ_bridge import (
    build_occ_native,
    clear_occ_native_cache,
    occ_mass_props_batch,
    occ_min_distance_batch,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_zero_eager_occ_qt_sympy_imports() -> None:
    code = (
        'import sys, kenforma._native.occ_batch, kenforma._native.occ_bridge; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL", "sympy"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_empty_batches_and_env_opt_outs(monkeypatch: pytest.MonkeyPatch) -> None:
    assert occ_mass_props_batch([]) == []
    assert occ_min_distance_batch([]) == []

    monkeypatch.setenv('KENFORMA_DISABLE_NATIVE', '1')
    assert _batch_native_disabled() is True

    monkeypatch.delenv('KENFORMA_DISABLE_NATIVE', raising=False)
    monkeypatch.setenv('KENFORMA_OCC_NATIVE', '0')
    assert _batch_native_disabled() is True

    monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
    assert _batch_native_disabled() is False


def test_cpp_openmp_loops_use_msvc_signed_int() -> None:
    src = (REPO_ROOT / 'kenforma' / '_native' / 'src' / 'occ_tessellate_bridge.cpp').read_text(
        encoding='utf-8'
    )
    assert 'kf_occ_mass_props_batch' in src
    assert 'kf_occ_min_distance_batch' in src
    # Every #pragma omp parallel for must use signed `int` for MSVC OpenMP 2.0.
    loops = re.findall(r'#pragma omp parallel for[^\n]*\n\s*for\s*\(([^;]+);', src)
    assert len(loops) >= 4
    for init_clause in loops:
        assert init_clause.strip().startswith('int '), f'Non-int OpenMP loop: {init_clause}'


@pytest.mark.occ
def test_occ_mass_props_and_min_distance_batch_exact_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    BRepPrimAPI = pytest.importorskip('OCC.Core.BRepPrimAPI')
    BRepAlgoAPI = pytest.importorskip('OCC.Core.BRepAlgoAPI')
    gp = pytest.importorskip('OCC.Core.gp')

    try:
        lib_path = build_occ_native(out_dir=tmp_path)
    except RuntimeError as exc:
        pytest.skip(f'Cannot compile occ_tessellate_bridge.cpp in this env: {exc}')

    # Build a diverse set of solids: boxes, cylinders, spheres, and a boolean cut.
    b1 = BRepPrimAPI.BRepPrimAPI_MakeBox(gp.gp_Pnt(0.0, 0.0, 0.0), 10.0, 20.0, 30.0).Shape()
    b2 = BRepPrimAPI.BRepPrimAPI_MakeBox(gp.gp_Pnt(25.0, 0.0, 0.0), 12.0, 15.0, 8.0).Shape()
    cyl = BRepPrimAPI.BRepPrimAPI_MakeCylinder(gp.gp_Ax2(gp.gp_Pnt(0.0, 40.0, 0.0), gp.gp_Dir(0, 0, 1)), 6.0, 18.0).Shape()
    sph = BRepPrimAPI.BRepPrimAPI_MakeSphere(gp.gp_Pnt(40.0, 40.0, 10.0), 7.5).Shape()
    hole = BRepPrimAPI.BRepPrimAPI_MakeCylinder(gp.gp_Ax2(gp.gp_Pnt(5.0, 10.0, -2.0), gp.gp_Dir(0, 0, 1)), 3.0, 34.0).Shape()
    cut_box = BRepAlgoAPI.BRepAlgoAPI_Cut(b1, hole).Shape()
    touch_b = BRepPrimAPI.BRepPrimAPI_MakeBox(gp.gp_Pnt(10.0, 0.0, 0.0), 5.0, 5.0, 5.0).Shape()

    shapes = [b1, b2, cyl, sph, cut_box, touch_b]
    pairs = [
        (b1, b2),
        (b1, cyl),
        (b1, sph),
        (b2, sph),
        (b1, touch_b),
        (cut_box, b2),
        (cyl, sph),
    ]

    try:
        monkeypatch.delenv('KENFORMA_DISABLE_NATIVE', raising=False)
        monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
        clear_occ_native_cache()

        native_mp = occ_mass_props_batch(shapes, lib_path=lib_path)
        native_md = occ_min_distance_batch(pairs, lib_path=lib_path)

        monkeypatch.setenv('KENFORMA_DISABLE_NATIVE', '1')
        py_mp = occ_mass_props_batch(shapes, lib_path=lib_path)
        py_md = occ_min_distance_batch(pairs, lib_path=lib_path)

        assert len(native_mp) == len(shapes)
        for nm, pm in zip(native_mp, py_mp):
            assert nm['backend'] == 'cpp-openmp'
            assert pm['backend'] == 'python-occ'
            assert nm['ok'] is True and pm['ok'] is True
            assert nm['volume'] == pytest.approx(pm['volume'], rel=1e-9, abs=1e-9)
            assert nm['area'] == pytest.approx(pm['area'], rel=1e-9, abs=1e-9)
            for a, b in zip(nm['cog'], pm['cog']):
                assert a == pytest.approx(b, rel=1e-9, abs=1e-9)
            for row_n, row_p in zip(nm['inertia'], pm['inertia']):
                for a, b in zip(row_n, row_p):
                    assert a == pytest.approx(b, rel=1e-9, abs=1e-9)

        assert len(native_md) == len(pairs)
        for nd, pd in zip(native_md, py_md):
            assert nd['backend'] == 'cpp-openmp'
            assert pd['backend'] == 'python-occ'
            assert nd['ok'] is True and pd['ok'] is True
            assert nd['distance'] == pytest.approx(pd['distance'], rel=1e-7, abs=1e-7)
            pa, pb = nd['point_a'], nd['point_b']
            pt_dist = math.dist(pa, pb)
            assert pt_dist == pytest.approx(nd['distance'], rel=1e-6, abs=1e-6)

        # Verify wired interference_audit.audit_assembly_clearances parity.
        from kenforma.assembly.interference_audit import audit_assembly_clearances

        bboxes = {
            'b1': (0.0, 0.0, 0.0, 10.0, 20.0, 30.0),
            'b2': (25.0, 0.0, 0.0, 37.0, 15.0, 8.0),
            'touch': (10.0, 0.0, 0.0, 15.0, 5.0, 5.0),
        }
        occ_map = {'b1': b1, 'b2': b2, 'touch': touch_b}

        monkeypatch.delenv('KENFORMA_DISABLE_NATIVE', raising=False)
        monkeypatch.setenv('KENFORMA_OCC_NATIVE_LIB', str(lib_path))
        clear_occ_native_cache()
        rep_native = audit_assembly_clearances(bboxes, min_required_clearance_mm=1.0, occ_shapes=occ_map)

        monkeypatch.setenv('KENFORMA_DISABLE_NATIVE', '1')
        rep_py = audit_assembly_clearances(bboxes, min_required_clearance_mm=1.0, occ_shapes=occ_map)
        assert rep_native.to_dict() == rep_py.to_dict()
    finally:
        clear_occ_native_cache()
