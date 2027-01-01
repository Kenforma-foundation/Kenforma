"""Plain-tier tests for Wave 42 PR 2/2: Parallel design-loop batches & C++20 2D solver auto-wiring."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from kenforma._native.solver_bridge import (
    NATIVE_ENV,
    SOLVER_LIB_ENV,
    compile_solver_native,
    reset_solver_native_cache,
)
from kenforma.mcp.server import KenformaMCPServer
from kenforma.optimize import run_design_loop
from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver
from kenforma.units import UnitSystem, mm

REPO_ROOT = Path(__file__).resolve().parents[1]
BRACKET_EXAMPLE = REPO_ROOT / 'docs' / 'examples' / 'ai_design_loop_suspension_bracket.kenforma'


@pytest.mark.parametrize('method', ['grid', 'coordinate'])
def test_run_design_loop_parallel_workers_matches_serial_deterministically(method):
    """workers=4 yields identical best_params, best_objective, and ordered history as workers=1."""
    bounds = {
        'flange_thickness': (3.5, 10.0),
        'rib_height': (12.0, 28.0),
    }
    res_1 = run_design_loop(
        BRACKET_EXAMPLE,
        objective='mass_kg',
        param_bounds=bounds,
        max_evals=9,
        method=method,
        workers=1,
    )
    res_4 = run_design_loop(
        BRACKET_EXAMPLE,
        objective='mass_kg',
        param_bounds=bounds,
        max_evals=9,
        method=method,
        workers=4,
    )
    assert res_1.feasible is True and res_4.feasible is True
    assert res_1.n_evals == res_4.n_evals
    assert res_1.best_params == res_4.best_params
    assert res_1.best_objective == pytest.approx(res_4.best_objective, abs=1e-12)
    assert [h['params'] for h in res_1.history] == [h['params'] for h in res_4.history]
    assert [h['objective'] for h in res_1.history] == pytest.approx(
        [h['objective'] for h in res_4.history], abs=1e-12,
    )


def test_mcp_run_design_loop_accepts_workers_param(tmp_path):
    """MCP run_design_loop supports workers=2 inside the workspace jail."""
    ws_bracket = tmp_path / 'bracket.kenforma'
    shutil.copyfile(BRACKET_EXAMPLE, ws_bracket)

    server = KenformaMCPServer(workspace=tmp_path)
    resp = server.handle_request({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'tools/call',
        'params': {
            'name': 'run_design_loop',
            'arguments': {
                'path': 'bracket.kenforma',
                'objective': 'mass_kg',
                'param_bounds': {'flange_thickness': [3.5, 10.0], 'rib_height': [12.0, 28.0]},
                'max_evals': 8,
                'method': 'coordinate',
                'workers': 2,
            },
        },
    })
    assert resp['result']['isError'] is False
    payload = json.loads(resp['result']['content'][0]['text'])
    assert payload['ok'] is True
    assert payload['feasible'] is True
    assert '--param' in payload['cli_params']


def _build_and_solve_sketch() -> tuple[bool, dict[str, tuple[float, float]]]:
    sk = Sketch(name='w42_native_parity', units=UnitSystem('mm', 'degree'))
    a = sk.point(0.0 * mm, 0.0 * mm, name='a')
    b = sk.point(52.0 * mm, 3.0 * mm, name='b')
    c = sk.point(54.0 * mm, 31.0 * mm, name='c')
    d = sk.point(-2.0 * mm, 29.0 * mm, name='d')
    l1 = sk.line(a, b, name='l1')
    l2 = sk.line(b, c, name='l2')
    l3 = sk.line(c, d, name='l3')
    l4 = sk.line(d, a, name='l4')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.vertical(l2),
        sk.vertical(l4),
        sk.length(l1) == 60.0 * mm,
        sk.length(l2) == 35.0 * mm,
    )
    res = ConstraintSolver().solve(sk)
    return res.converged, {p.name: (float(p.x), float(p.y)) for p in sk._points.values()}


def test_solver_auto_wired_cpp20_native_parity_and_opt_out(tmp_path, monkeypatch):
    """ConstraintSolver auto-wires C++20 native LM when compiled and matches KENFORMA_NATIVE_SOLVER=0."""
    monkeypatch.setenv('KENFORMA_NATIVE_SOLVER', '0')
    conv_off, pos_off = _build_and_solve_sketch()
    assert conv_off is True

    if not (shutil.which('g++') or shutil.which('clang++') or shutil.which('cl')):
        pytest.skip('No C++20 compiler on PATH')

    lib_path = compile_solver_native(out_dir=tmp_path)
    monkeypatch.delenv(NATIVE_ENV, raising=False)
    monkeypatch.setenv(SOLVER_LIB_ENV, str(lib_path))
    monkeypatch.setenv('KENFORMA_NATIVE_SOLVER', '1')
    reset_solver_native_cache()
    try:
        conv_on, pos_on = _build_and_solve_sketch()
        assert conv_on is True
        for name in pos_off:
            assert pos_on[name][0] == pytest.approx(pos_off[name][0], abs=1e-9)
            assert pos_on[name][1] == pytest.approx(pos_off[name][1], abs=1e-9)
    finally:
        reset_solver_native_cache()
