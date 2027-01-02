"""Tests for Wave 51 PR 2/3: C++20/OpenMP OCCT HLR multi-view drawing projection."""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading

import pytest

from kenforma._native.occ_hlr import _hlr_native_disabled, occ_hlr_project_views
from kenforma.drawing.parallel_hlr import (
    HlrCancelledError,
    ProjectionViewSpec,
    project_occ_views_parallel,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_occ_hlr_zero_eager_imports() -> None:
    """Importing occ_hlr, occ_bridge, and parallel_hlr must not eagerly load OCC/PyQt6/OpenGL/SymPy."""
    code = (
        "import sys; "
        "import kenforma._native.occ_hlr, kenforma._native.occ_bridge, kenforma.drawing.parallel_hlr; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL', 'sympy'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_occ_hlr_empty_views_opt_out_and_cancellation(monkeypatch) -> None:
    """Empty view lists, env opt-outs, and cooperative cancellation work without OCC."""
    assert occ_hlr_project_views(None, []) == []

    monkeypatch.delenv('KENFORMA_DISABLE_NATIVE', raising=False)
    monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
    assert _hlr_native_disabled() is False

    monkeypatch.setenv('KENFORMA_DISABLE_NATIVE', '1')
    assert _hlr_native_disabled() is True

    monkeypatch.delenv('KENFORMA_DISABLE_NATIVE', raising=False)
    monkeypatch.setenv('KENFORMA_OCC_NATIVE', '0')
    assert _hlr_native_disabled() is True

    ev = threading.Event()
    ev.set()
    views = [ProjectionViewSpec('Front', (0.0, -1.0, 0.0))]
    with pytest.raises(HlrCancelledError):
        project_occ_views_parallel(None, views, cancel_event=ev)


def test_occ_hlr_cpp_openmp_signed_int_loops() -> None:
    """Every `#pragma omp parallel for` in occ_tessellate_bridge.cpp must use a signed `int` loop var (MSVC OpenMP 2.0)."""
    cpp = (REPO_ROOT / 'kenforma' / '_native' / 'src' / 'occ_tessellate_bridge.cpp').read_text(
        encoding='utf-8'
    )
    assert 'kf_occ_hlr_project_views' in cpp
    assert 'kf_occ_hlr_free' in cpp

    lines = cpp.splitlines()
    omp_loops = 0
    for idx, line in enumerate(lines):
        if '#pragma omp parallel for' in line:
            omp_loops += 1
            for follow in lines[idx + 1 : idx + 4]:
                stripped = follow.strip()
                if stripped.startswith('for'):
                    assert re.match(r'^for\s*\(\s*int\s+', stripped), (
                        f'Non-signed-int OpenMP loop at line {idx + 2}: {stripped}'
                    )
                    break
    assert omp_loops >= 3


@pytest.mark.occ
@pytest.mark.parametrize(
    'example_name',
    ['filleted_block.kenforma', 'first_hour.kenforma'],
)
def test_occ_hlr_native_vs_python_parity(tmp_path: Path, monkeypatch, example_name: str) -> None:
    """Compile occ_tessellate_bridge.cpp and verify exact 4-view HLR parity vs PythonOCC."""
    pytest.importorskip('OCC.Core.HLRBRep', reason='pythonocc-core required')
    if sys.platform != 'win32' and not (shutil.which('g++') or shutil.which('clang++')):
        pytest.skip('No C++20 compiler on PATH')

    from kenforma._native.occ_bridge import build_occ_native, clear_occ_native_cache
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.runner import KenformaRunner

    so_path = build_occ_native(out_dir=tmp_path)
    clear_occ_native_cache()

    res = KenformaRunner().run(str(REPO_ROOT / 'examples' / example_name))
    assert res.success and res.part is not None
    compound, _solids = FeatureEvaluator(res.part).evaluate(use_cache=False)

    views = [
        ProjectionViewSpec('Front', (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
        ProjectionViewSpec('Top', (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
        ProjectionViewSpec('Right', (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ProjectionViewSpec('Iso', (1.0, -1.0, 1.0), (0.0, 0.0, 1.0)),
    ]

    monkeypatch.delenv('KENFORMA_DISABLE_NATIVE', raising=False)
    monkeypatch.delenv('KENFORMA_OCC_NATIVE', raising=False)
    nat = occ_hlr_project_views(compound, views, deflection=0.05, include_hidden=True, lib_path=so_path)
    nat_batch = project_occ_views_parallel(
        compound, views, deflection=0.05, include_hidden=True, lib_path=so_path
    )

    monkeypatch.setenv('KENFORMA_DISABLE_NATIVE', '1')
    py = occ_hlr_project_views(compound, views, deflection=0.05, include_hidden=True, lib_path=so_path)
    py_batch = project_occ_views_parallel(
        compound, views, deflection=0.05, include_hidden=True, lib_path=so_path
    )

    assert len(nat) == len(py) == 4
    assert nat_batch.total_edges == py_batch.total_edges
    assert nat_batch.total_edges > 0

    for idx, (nv, pv) in enumerate(zip(nat, py)):
        assert nv['ok'] is True
        assert pv['ok'] is True
        assert nv['backend'] == 'cpp-openmp'
        assert pv['backend'] == 'python-occ'
        assert nv['visible_count'] == pv['visible_count'], f'View {idx} visible_count mismatch'
        assert nv['hidden_count'] == pv['hidden_count'], f'View {idx} hidden_count mismatch'
        assert nv['visible_count'] > 0
        for c in range(4):
            assert abs(nv['bbox_2d'][c] - pv['bbox_2d'][c]) < 1e-6, (
                f'View {idx} bbox_2d[{c}] mismatch: {nv["bbox_2d"]} vs {pv["bbox_2d"]}'
            )

    for nv_res, pv_res in zip(nat_batch.views, py_batch.views):
        assert nv_res.view_name == pv_res.view_name
        assert len(nv_res.edges) == len(pv_res.edges)
        for c in range(4):
            assert abs(nv_res.bbox_2d[c] - pv_res.bbox_2d[c]) < 1e-6

    clear_occ_native_cache()
