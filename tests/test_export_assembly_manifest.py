"""Tests for Export v5: Assembly Metadata Manifest, BOM Flattener & PMI Summary."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.export.assembly_manifest import (
    AssemblyNode,
    PMICallout,
    build_assembly_manifest,
    write_assembly_manifest_bundle,
)


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing assembly_manifest in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.export.assembly_manifest\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_multilevel_bom_flattening_parallel_axis_and_pmi_bundle(tmp_path: Path) -> None:
    """Verify 3-level BOM rollup, exact parallel-axis inertia, PMI summary, and file bundle."""
    bolt = AssemblyNode(
        'FAST-M6', 'M6x20 SHCS', 'A', 'Steel 12.9', 'McMaster',
        unit_mass_kg=0.01, cg_mm=(0.0, 0.0, 0.0), quantity=4,
    )
    bracket_l = AssemblyNode(
        'BRK-100', 'Side Bracket', 'B', 'Al 6061-T6', 'Internal',
        unit_mass_kg=1.0, cg_mm=(-50.0, 0.0, 0.0), inertia_kg_mm2=(100.0, 200.0, 300.0, 0.0, 0.0, 0.0),
        pmi_callouts=(
            PMICallout('PMI-1', 'flatness', '0.05', feature_ref='MountFace'),
            PMICallout('PMI-2', 'position', '0.10 MMC', datum_refs=('A', 'B'), feature_ref='BoltPattern'),
        ),
    )
    bracket_r = AssemblyNode(
        'BRK-100', 'Side Bracket', 'B', 'Al 6061-T6', 'Internal',
        unit_mass_kg=1.0, cg_mm=(50.0, 0.0, 0.0), inertia_kg_mm2=(100.0, 200.0, 300.0, 0.0, 0.0, 0.0),
    )
    sub_left = AssemblyNode('SUB-L', 'Left Subassembly', quantity=1, children=(bracket_l, bolt))
    sub_right = AssemblyNode('SUB-R', 'Right Subassembly', quantity=1, children=(bracket_r, bolt))
    root = AssemblyNode(
        'ASM-001', 'Actuator Frame', 'C', children=(sub_left, sub_right),
        pmi_callouts=(PMICallout('PMI-3', 'surface_finish', 'Ra 1.6'),),
    )

    m1 = build_assembly_manifest(root)
    m2 = build_assembly_manifest(root)
    assert m1.to_json() == m2.to_json()  # deterministic

    bom_map = {b.part_number: b for b in m1.bom_lines}
    assert bom_map['BRK-100'].total_qty == 2
    assert bom_map['FAST-M6'].total_qty == 8
    assert m1.mass_properties.total_mass_kg == pytest.approx(2.08, rel=1e-9)
    assert m1.mass_properties.cg_mm == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)

    # Parallel-axis Iyy = 2 * (200 + 1.0 * 50^2) = 5400 kg*mm^2
    assert m1.mass_properties.inertia_about_cg_kg_mm2[1] == pytest.approx(5400.0, rel=1e-9)
    assert m1.mass_properties.inertia_about_cg_kg_mm2[0] == pytest.approx(200.0, rel=1e-9)

    assert m1.pmi_summary.total_callouts == 3
    assert m1.pmi_summary.counts_by_kind['position'] == 1
    assert m1.pmi_summary.counts_by_kind['flatness'] == 1

    # CSV, JSON, Markdown bundle export
    files = write_assembly_manifest_bundle(m1, tmp_path / 'out')
    parsed_json = json.loads(files['json'].read_text(encoding='utf-8'))
    assert parsed_json['assembly_part_number'] == 'ASM-001'
    rows = list(csv.DictReader(io.StringIO(files['csv'].read_text(encoding='utf-8'))))
    assert len(rows) == 2
    assert '# Assembly Manifest: ASM-001' in files['markdown'].read_text(encoding='utf-8')


def test_validation_refusals() -> None:
    """Invalid part numbers, negative mass, negative inertia, and bad PMI kinds fail."""
    with pytest.raises(ValueError, match='part_number'):
        AssemblyNode('', 'Blank')
    with pytest.raises(ValueError, match='unit_mass_kg'):
        AssemblyNode('P1', 'Part', unit_mass_kg=-1.0)
    with pytest.raises(ValueError, match='Principal diagonal inertias'):
        AssemblyNode('P1', 'Part', inertia_kg_mm2=(-5.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match='quantity'):
        AssemblyNode('P1', 'Part', quantity=0)
    with pytest.raises(ValueError, match='kind'):
        PMICallout('C1', 'unknown_kind', '0.1')
