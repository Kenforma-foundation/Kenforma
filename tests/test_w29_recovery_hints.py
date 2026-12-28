"""Tests for Wave 29 PR 4/4: actionable JSON recovery hints & MCP diagnostics tools."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.diagnostics import (
    DiagnosticReport,
    RecoveryHint,
    diagnose_assembly_issues,
    diagnose_boolean_failure,
    diagnose_part_source,
    diagnose_sketch_errors,
    probe_max_fillet_radius,
)
from kenforma.mcp.diagnostics_tools import (
    DIAGNOSTICS_TOOL_NAMES,
    diagnostics_tool_definitions,
    dispatch_diagnostics_tool,
)
from kenforma.mcp.tool_catalog import classify_tool
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_box_part(size_mm: float = 10.0) -> Part:
    part = Part(
        name='Box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def prof(sk):
        s = size_mm * mm
        z = 0.0 * mm
        sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='rect')
        return sk

    part.extrude(prof, depth=size_mm * mm, name='Block')
    return part


def test_probe_max_fillet_radius_exceeded_and_ok():
    part = _make_box_part(10.0)
    part.fillet(part.named_face('Block.top'), radius=8.0 * mm, name='BigRound')
    hint = probe_max_fillet_radius(part, feature_name='BigRound')
    assert hint.code == 'FILLET_RADIUS_EXCEEDS_MAX'
    assert hint.severity == 'error'
    assert hint.metrics['max_valid_radius_mm'] == pytest.approx(4.5, abs=1e-3)
    assert hint.metrics['recommended_radius_mm'] < 4.5
    assert 'part.fillet(' in hint.patch_snippet

    ok_hint = probe_max_fillet_radius(part, feature_name='BigRound', requested_radius_mm=2.0)
    assert ok_hint.code == 'FILLET_RADIUS_OK'
    assert ok_hint.severity == 'info'


def test_diagnose_boolean_failure_coplanar_and_missing_cut():
    part = _make_box_part(20.0)
    plane_hi = part.offset_plane(part.XY_plane, 30.0 * mm, name='HighPlane')

    @part.sketch(plane_hi)
    def cut_sk(sk):
        sk.polyline([(2 * mm, 2 * mm), (8 * mm, 2 * mm), (8 * mm, 8 * mm), (2 * mm, 8 * mm)], name='c')
        return sk

    part.cut_extrude(cut_sk, depth=5.0 * mm, direction='+Z', name='MissCut')
    hints = diagnose_boolean_failure(
        part,
        error_message="BooleanBuildError: 'Join1': union failed (coplanar faces)",
    )
    codes = {h.code for h in hints}
    assert 'BOOLEAN_TANGENT_COPLANAR' in codes
    assert 'BOOLEAN_NON_OVERLAPPING_CUT' in codes
    cut_hint = next(h for h in hints if h.code == 'BOOLEAN_NON_OVERLAPPING_CUT' and h.feature == 'MissCut')
    assert cut_hint.metrics['gap_mm'] == pytest.approx(10.0, abs=1e-2)
    assert cut_hint.metrics['suggested_direction'] == '-Z'


def test_diagnose_assembly_issues_clash_and_mate_residual(tmp_path):
    box_file = tmp_path / 'box.kenforma'
    box_file.write_text(
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='B', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm), (0*mm, 10*mm)], name='r')\n"
        "    return s\n"
        "part.extrude(sk, depth=10*mm, name='Pad')\n",
        encoding='utf-8',
    )
    asm = Assembly(name='clash_asm', units=UnitSystem('mm', 'degree'))
    a = asm.insert(str(box_file), name='A')
    b = asm.insert(str(box_file), name='B')
    # Overlap by 4 mm along X (A is [0,10], B is [6,16])
    b.set_pose(6 * mm, 0 * mm, 0 * mm)
    asm.mate_coincident(b.face('Pad.bottom'), a.face('Pad.top'), name='UnmetMate')

    hints = diagnose_assembly_issues(asm)
    clash = next(h for h in hints if h.code == 'ASSEMBLY_CLASH_PENETRATION')
    assert clash.metrics['penetration_mm'] == pytest.approx(4.0, abs=1e-3)
    np.testing.assert_allclose(clash.metrics['separation_dir'], [1.0, 0.0, 0.0])
    assert 'B.translate(4.000 * mm' in clash.patch_snippet

    mate_hint = next(h for h in hints if h.code == 'ASSEMBLY_MATE_RESIDUAL')
    assert mate_hint.feature == 'UnmetMate'
    assert mate_hint.metrics['residual_mm'] == pytest.approx(10.0, abs=1e-2)


def test_diagnose_sketch_errors_unit_over_and_under():
    unit_hints = diagnose_sketch_errors(
        error_message='SketchPoint(x, y) requires length Quantities (e.g. 0.0 * inch), got float.',
    )
    assert any(h.code == 'BARE_FLOAT_UNIT_ERROR' for h in unit_hints)

    over_hints = diagnose_sketch_errors(
        error_message='Sketch may be overconstrained (estimated 2 redundant constraint(s))',
    )
    assert any(h.code == 'SKETCH_OVERCONSTRAINED' and h.metrics['estimated_redundant'] == 2 for h in over_hints)

    under_hints = diagnose_sketch_errors(
        error_message='3 degree(s) of freedom remaining — sketch is underconstrained',
    )
    assert any(h.code == 'SKETCH_UNDERCONSTRAINED' and h.metrics['dof'] == 3 for h in under_hints)


def test_mcp_diagnostics_tools_and_catalog_dispatch():
    defs = diagnostics_tool_definitions()
    assert tuple(d['name'] for d in defs) == DIAGNOSTICS_TOOL_NAMES
    assert classify_tool('diagnose_part') == 'cad_core'
    assert classify_tool('diagnose_assembly') == 'cad_core'

    bad_src = (
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='Bad', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 10*mm), (0*mm, 10*mm)], name='r')\n"
        "    return s\n"
        "part.extrude(sk, depth=10.0, name='Block')\n"
    )
    report = diagnose_part_source(bad_src)
    assert isinstance(report, DiagnosticReport)
    parsed = json.loads(report.to_json())
    assert parsed['ok'] is False
    assert any(h['code'] == 'BARE_FLOAT_UNIT_ERROR' for h in parsed['hints'])

    mcp_out = dispatch_diagnostics_tool('diagnose_part', {'source': bad_src})
    assert mcp_out['ok'] is False
    assert mcp_out['n_hints'] >= 1
    assert isinstance(RecoveryHint(**mcp_out['hints'][0]), RecoveryHint)


def test_zero_occ_import_hygiene_diagnostics():
    code = (
        "import sys, kenforma.diagnostics, kenforma.mcp.diagnostics_tools; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
