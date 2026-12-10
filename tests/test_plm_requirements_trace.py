"""Tests for PLM v5 digital thread traceability, impact analysis & compliance dossier."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm.requirements_trace import (
    Requirement,
    TraceLink,
    TraceabilityMatrix,
    evaluate_digital_thread,
)


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.plm.requirements_trace import Requirement, TraceLink, evaluate_digital_thread\n'
        'assert callable(evaluate_digital_thread)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_fully_compliant_digital_thread_and_impact_graph():
    reqs = [
        Requirement('REQ-01', 'Bracket yield SF >= 2.0', 'structural', 'critical', 'analysis', 'SF >= 2.0', 2.0),
        Requirement('REQ-02', 'Mass <= 0.45 kg', 'mass', 'high', 'analysis', '<= 0.45 kg', 0.45, 'kg'),
        Requirement('REQ-03', 'Mounting hole H7 fit', 'tolerance', 'medium', 'inspection', 'H7/g6'),
    ]
    links = [
        TraceLink('REQ-01', ('BasePad', 'Rib1', 'RootFillet'), 'FEM-STATIC-01', 'pass', margin_pct=35.0),
        TraceLink('REQ-02', ('BasePad', 'PocketCut'), 'MASS-AUDIT-01', 'pass', margin_pct=12.0),
        TraceLink('REQ-03', ('MountHoles',), 'CMM-INSP-03', 'pass', margin_pct=20.0),
    ]
    mat = evaluate_digital_thread('Turbopump Bracket', 'C', reqs, links)
    assert isinstance(mat, TraceabilityMatrix)
    assert mat.compliant is True
    assert mat.coverage_pct == pytest.approx(100.0)
    assert mat.verification_pass_pct == pytest.approx(100.0)
    assert mat.orphan_requirement_ids == ()
    assert mat.failing_requirement_ids == ()
    assert mat.impacted_requirements(['BasePad']) == ('REQ-01', 'REQ-02')
    assert mat.impacted_requirements(['MountHoles']) == ('REQ-03',)

    md = mat.to_markdown()
    assert 'COMPLIANT' in md
    assert 'Turbopump Bracket' in md
    assert '`BasePad` -> REQ-01, REQ-02' in md

    parsed = json.loads(json.dumps(mat.to_dict()))
    assert parsed['compliant'] is True
    assert parsed['coverage_pct'] == pytest.approx(100.0)


def test_detects_orphans_negative_margins_pending_and_dangling_links():
    reqs = [
        Requirement('REQ-10', 'Bolt preload', 'structural', 'critical', 'analysis'),
        Requirement('REQ-11', 'Thermal fin temp', 'thermal', 'high', 'analysis'),
        Requirement('REQ-12', 'Surface finish Ra 1.6', 'manufacturing', 'medium', 'inspection'),
        Requirement('REQ-13', 'Unlinked EMI req', 'electrical', 'low', 'test'),
    ]
    links = [
        TraceLink('REQ-10', ('FlangeBolts',), 'BOLT-01', 'pass', margin_pct=-5.2),
        TraceLink('REQ-11', ('FinArray',), 'THERM-02', 'pending'),
        TraceLink('REQ-12', ('SealFace',), 'SURF-03', 'pass', margin_pct=18.0),
        TraceLink('REQ-99', ('GhostFeature',), 'GHOST-01', 'pass'),
    ]
    mat = evaluate_digital_thread('Inverter Housing', 'A', reqs, links)
    assert mat.compliant is False
    assert mat.orphan_requirement_ids == ('REQ-13',)
    assert mat.failing_requirement_ids == ('REQ-10',)
    assert mat.dangling_link_req_ids == ('REQ-99',)
    assert mat.pending_count == 1
    assert mat.verified_passing == 1
    assert mat.coverage_pct == pytest.approx(75.0)
    assert mat.verification_pass_pct == pytest.approx(25.0)
    assert 'NON-COMPLIANT' in mat.to_markdown()


def test_validation_refusals():
    r1 = Requirement('REQ-1', 'Test')
    with pytest.raises(ValueError, match='priority'):
        Requirement('REQ-1', 'Test', priority='urgent')
    with pytest.raises(ValueError, match='feature_names'):
        TraceLink('REQ-1', (), 'V-1')
    with pytest.raises(ValueError, match='status'):
        TraceLink('REQ-1', ('Pad',), 'V-1', status='unknown')
    with pytest.raises(ValueError, match='Duplicate req_id'):
        evaluate_digital_thread('Proj', 'A', [r1, r1], [])
    with pytest.raises(ValueError, match='non-empty'):
        evaluate_digital_thread('Proj', 'A', [], [])
