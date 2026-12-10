"""Tests for 3D MBD/PMI Named-Face Attachment & STEP AP242 Semantic Round-Trip."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.export.mbd_pmi_roundtrip import (
    MBDAnnotationSet,
    PMIAnnotation3D,
    export_occ_shape_with_ap242_pmi,
    inject_pmi_into_step_text,
    verify_pmi_roundtrip,
)


def _sample_pmi_set() -> MBDAnnotationSet:
    return MBDAnnotationSet(
        part_name='AeroBracket',
        revision='C',
        annotations=(
            PMIAnnotation3D('PMI-01', 'datum', 'Pad.bottom', 'A', 0.0),
            PMIAnnotation3D('PMI-02', 'gdt', 'Pad.top', 'parallelism', 0.05, 'mm', ('A',), 'RFS'),
            PMIAnnotation3D('PMI-03', 'gdt', 'Hole.cyl_0', 'position', 0.10, 'mm', ('A', 'B'), 'MMC'),
            PMIAnnotation3D('PMI-04', 'surface_finish', 'Pad.top', 'Ra', 1.6, 'um'),
            PMIAnnotation3D('PMI-05', 'dimension', 'Pad.side_0', 'length', 40.0, 'mm'),
        ),
    )


def test_pure_step_ap242_pmi_roundtrip_and_zero_occ_import_hygiene():
    pmi_set = _sample_pmi_set()
    minimal_step = 'ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n'
    enriched, count = inject_pmi_into_step_text(minimal_step, pmi_set)
    assert count == 5
    assert 'GEOMETRIC_TOLERANCE' in enriched
    assert 'SURFACE_TEXTURE_SPECIFICATION' in enriched

    report = verify_pmi_roundtrip(pmi_set, enriched, entities_written=count)
    assert report.passed is True
    assert report.source_count == 5
    assert report.parsed_count == 5
    assert report.source_sha256 == report.parsed_sha256
    assert json.dumps(report.to_dict())

    with pytest.raises(ValueError, match='kind must be one of'):
        PMIAnnotation3D('BAD', 'unknown', 'Pad.top', 'A', 0.0)
    with pytest.raises(ValueError, match='Unsupported GD&T'):
        PMIAnnotation3D('BAD', 'gdt', 'Pad.top', 'invalid_gdt', 0.1)

    code = (
        'import sys, kenforma.export.mbd_pmi_roundtrip; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_shape_step_ap242_pmi_roundtrip_export(tmp_path: Path):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 30.0, 12.0).Shape()
    out_step = tmp_path / 'aero_bracket_ap242_pmi.step'
    report = export_occ_shape_with_ap242_pmi(box, _sample_pmi_set(), out_step)
    assert report.passed is True
    assert report.step_entities_written == 5
    assert 'ISO-10303-21' in out_step.read_text(encoding='utf-8')
