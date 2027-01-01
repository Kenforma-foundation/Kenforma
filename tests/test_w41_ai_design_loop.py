"""Plain-tier tests for Wave 41 PR 3/3: Closed-Loop AI Engineering Design-Loop Pipeline."""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

from kenforma.mcp.server import KenformaMCPServer
from kenforma.optimize import DesignConstraint, DesignLoopResult, run_design_loop
from kenforma.runner import KenformaRunner, kenforma_check

REPO_ROOT = Path(__file__).resolve().parents[1]
BRACKET_EXAMPLE = REPO_ROOT / 'docs' / 'examples' / 'ai_design_loop_suspension_bracket.kenforma'


def test_design_loop_zero_eager_occ_qt_imports():
    """design_loop.py imports cleanly without OCC, PyQt6, JAX, or torch."""
    mod_path = REPO_ROOT / 'kenforma' / 'optimize' / 'design_loop.py'
    saved = {k: sys.modules.get(k) for k in ('OCC', 'PyQt6', 'jax', 'torch')}
    try:
        for k in saved:
            sys.modules[k] = None  # type: ignore[assignment]
        spec = importlib.util.spec_from_file_location('_w41_design_loop_probe', mod_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules['_w41_design_loop_probe'] = mod
        spec.loader.exec_module(mod)
        assert hasattr(mod, 'run_design_loop')
    finally:
        sys.modules.pop('_w41_design_loop_probe', None)
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_showcase_bracket_check_and_design_loop_reduces_mass(tmp_path):
    """Showcase bracket passes kenforma_check cleanly and run_design_loop lowers mass."""
    assert kenforma_check([str(BRACKET_EXAMPLE)]) == 0
    chk = KenformaRunner().run(str(BRACKET_EXAMPLE))
    assert chk.success is True
    assert not chk.errors
    assert not chk.warnings

    out_json = tmp_path / 'design_loop_report.json'
    bounds = {
        'flange_thickness': (3.5, 11.0),
        'rib_height': (11.0, 32.0),
        'hole_spacing': (40.0, 65.0),
    }
    res = run_design_loop(
        BRACKET_EXAMPLE,
        objective='mass_kg',
        param_bounds=bounds,
        constraints=[DesignConstraint('min_vol', 'volume_mm3', kind='ge', limit=8000.0)],
        max_evals=16,
        method='coordinate',
        out_json=out_json,
    )
    assert isinstance(res, DesignLoopResult)
    assert res.feasible is True
    assert res.clash_count == 0
    assert res.n_evals >= 4
    # Best objective must improve over midpoint seed evaluation
    assert res.best_objective < res.history[0]['objective']
    for k, (lo, hi) in bounds.items():
        assert lo <= res.best_params[k] <= hi
    assert out_json.is_file()
    loaded = json.loads(out_json.read_text(encoding='utf-8'))
    assert loaded['feasible'] is True
    assert loaded['best_params'] == res.best_params


def test_assembly_clash_constraint_rejects_overlap_and_finds_clear_pose(tmp_path):
    """Assembly design loop rejects clashing poses and selects a clash-free minimum spacing."""
    box_file = tmp_path / 'unit_box.kenforma'
    box_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="box", units=UnitSystem("mm", "degree"), '
        'material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane, name="Sk")\n'
        'def sk_fn(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name="p")\n'
        '    return sk\n'
        'part.extrude(sk_fn, depth=20.0 * mm, name="Body")\n',
        encoding='utf-8',
    )
    asm_file = tmp_path / 'clash_asm.kenforma'
    asm_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.assembly import Assembly\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'ctrl = Part(name="ctrl", units=UnitSystem("mm", "degree"), '
        'material=Material.aluminum(), registry=ColorRegistry())\n'
        'gap_mm = ctrl.param("gap_mm", 10.0 * mm, bounds=(5.0 * mm, 40.0 * mm))\n'
        'assembly = Assembly(name="ClashAsm", units=UnitSystem("mm", "degree"))\n'
        f'assembly.insert({str(box_file)!r}, name="Left").set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n'
        f'assembly.insert({str(box_file)!r}, name="Right").set_pose(tx=gap_mm, ty=0*mm, tz=0*mm)\n',
        encoding='utf-8',
    )

    res = run_design_loop(
        asm_file,
        objective=lambda ctx: float(ctx['params']['gap_mm']),
        param_bounds={'gap_mm': (5.0, 40.0)},
        max_evals=10,
        method='grid',
        check_clashes=True,
    )
    # Clashing candidates (gap_mm < 20) must be marked infeasible; best feasible must be >= 20 mm with 0 clashes
    assert any(h['clash_count'] > 0 and not h['feasible'] for h in res.history)
    assert res.feasible is True
    assert res.clash_count == 0
    assert res.best_params['gap_mm'] >= 20.0


def test_mcp_run_design_loop_discovery_execution_and_jail(tmp_path):
    """MCP server exposes run_design_loop in ai_native_tools and enforces workspace jail."""
    ws_bracket = tmp_path / 'bracket.kenforma'
    shutil.copyfile(BRACKET_EXAMPLE, ws_bracket)

    server = KenformaMCPServer(workspace=tmp_path)
    listed = server.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}})
    ai_names = {t['name'] for t in listed['result']['ai_native_tools']}
    assert 'run_design_loop' in ai_names

    call_resp = server.handle_request({
        'jsonrpc': '2.0',
        'id': 2,
        'method': 'tools/call',
        'params': {
            'name': 'run_design_loop',
            'arguments': {
                'path': 'bracket.kenforma',
                'objective': 'mass_kg',
                'param_bounds': {'flange_thickness': [3.5, 10.0], 'rib_height': [12.0, 28.0]},
                'max_evals': 8,
                'method': 'coordinate',
                'out_json': 'loop_out.json',
            },
        },
    })
    assert call_resp['result']['isError'] is False
    payload = json.loads(call_resp['result']['content'][0]['text'])
    assert payload['ok'] is True
    assert payload['feasible'] is True
    assert 'cli_params' in payload
    assert (tmp_path / 'loop_out.json').is_file()

    # Workspace jail refusal
    escape_resp = server.handle_request({
        'jsonrpc': '2.0',
        'id': 3,
        'method': 'tools/call',
        'params': {
            'name': 'run_design_loop',
            'arguments': {
                'path': '../outside.kenforma',
                'param_bounds': {'flange_thickness': [3.5, 10.0]},
            },
        },
    })
    assert escape_resp['result']['isError'] is True
