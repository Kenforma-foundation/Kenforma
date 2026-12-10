"""Tests for hierarchical STEP AP242 assembly writer/reader with PMI (Sprint 118 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.export.step_ap242_assembly import (
    Ap242AssemblyNode,
    Ap242PmiCallout,
    read_step_ap242_assembly,
    write_step_ap242_assembly,
)


def _sample_assembly() -> Ap242AssemblyNode:
    return Ap242AssemblyNode(
        part_number='ASM-242-001',
        name='ActuatorAssembly',
        material='ASSEMBLY',
        children=(
            Ap242AssemblyNode(
                part_number='PRT-242-100',
                name='Housing',
                material='AL-7075-T6',
                rgba=(0.2, 0.45, 0.85, 1.0),
                translation_mm=(0.0, 0.0, 0.0),
                pmi_callouts=(
                    Ap242PmiCallout('GD1', 'FLATNESS', 0.02, (), 'Housing.top'),
                    Ap242PmiCallout('GD2', 'POSITION', 0.05, ('A', 'B'), 'Housing.bore_0'),
                ),
            ),
            Ap242AssemblyNode(
                part_number='PRT-242-200',
                name='OutputFlange',
                material='TI-6AL-4V',
                rgba=(0.65, 0.65, 0.70, 1.0),
                translation_mm=(0.0, 0.0, 42.5),
                rotation_deg=(0.0, 0.0, 30.0),
                pmi_callouts=(
                    Ap242PmiCallout('GD3', 'RUNOUT', 0.015, ('A',), 'OutputFlange.od'),
                ),
            ),
        ),
    )


def test_step_ap242_assembly_roundtrip_and_tamper_detection(tmp_path: Path) -> None:
    root = _sample_assembly()
    out_file = write_step_ap242_assembly(root, tmp_path / 'actuator_ap242.stp')
    assert out_file.exists()
    raw = out_file.read_text(encoding='utf-8')
    assert 'AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF' in raw
    assert 'NEXT_ASSEMBLY_USAGE_OCCURRENCE' in raw
    assert 'GEOMETRIC_TOLERANCE' in raw

    doc = read_step_ap242_assembly(raw)
    assert doc.total_nodes == 3
    assert doc.total_pmi_callouts == 3
    assert doc.root == root
    assert len(doc.canonical_sha256) == 64

    # Tampering with payload breaks SHA-256 verification
    tampered = raw.replace('AL-7075-T6', 'AL-6061-T6')
    with pytest.raises(ValueError, match='SHA-256'):
        read_step_ap242_assembly(tampered)


def test_step_ap242_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.export.step_ap242_assembly import Ap242AssemblyNode, format_step_ap242_assembly, read_step_ap242_assembly\n'
        'txt = format_step_ap242_assembly(Ap242AssemblyNode("P1", "Plate"))\n'
        'doc = read_step_ap242_assembly(txt)\n'
        'assert doc.total_nodes == 1\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
