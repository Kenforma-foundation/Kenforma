"""Tests for Issue #145: Part.export_step(..., pmi=True) AP242 PMI round-trip & SheetMetalPart.export_dxf()."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export.dxf_cam_layers import audit_dxf_cam_layers
from kenforma.export.mbd_pmi_roundtrip import parse_pmi_from_step_text
from kenforma.part import Material, Part
from kenforma.sheet_metal import SheetMetalPart
from kenforma.units import UnitSystem, degree, mm


def test_sheet_metal_part_and_flat_pattern_export_dxf(tmp_path: Path) -> None:
    sm = SheetMetalPart(thickness=2.0 * mm, bend_radius=3.0 * mm, k_factor=0.44, name='BracketSM')
    sm.base_flange(width=120.0 * mm, length=80.0 * mm)
    sm.edge_flange(edge='left', length=35.0 * mm, angle_deg=90.0 * degree, direction='up')
    sm.edge_flange(edge='right', length=35.0 * mm, angle_deg=90.0 * degree, direction='down')

    fp = sm.unfold()
    fp_dxf = tmp_path / 'flat_pattern.dxf'
    fp_res = fp.export_dxf(fp_dxf)
    assert fp_dxf.is_file()
    assert fp_res.total_cut_length_mm > 0.0

    sm_dxf = tmp_path / 'sheet_metal_part.dxf'
    sm_res = sm.export_dxf(sm_dxf)
    assert sm_dxf.is_file()
    assert sm_res.dxf_text == fp_res.dxf_text

    audit = audit_dxf_cam_layers(sm_dxf.read_text(encoding='utf-8'))
    assert audit.acad_version == 'AC1027'
    assert audit.insunits == 4
    assert audit.has_required_layers is True
    assert audit.entity_counts_by_layer.get('CUT_OUTER', 0) >= 1
    assert audit.entity_counts_by_layer.get('BEND_UP', 0) >= 1
    assert audit.entity_counts_by_layer.get('BEND_DOWN', 0) >= 1
    assert audit.entity_counts_by_layer.get('ETCH_TEXT', 0) >= 1


@pytest.mark.occ
def test_part_export_step_pmi_true_roundtrips_ap242_pmi_on_occ_8012(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.drawing.annotation.gdt import Characteristic, ToleranceZone

    part = Part(
        name='PMIBracket',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def sk(s):
        s.polyline(
            [(0.0 * mm, 0.0 * mm), (80.0 * mm, 0.0 * mm), (80.0 * mm, 50.0 * mm), (0.0 * mm, 50.0 * mm)],
            name='outline',
        )
        return s

    part.extrude(sk, depth=16.0 * mm, name='Pad')
    part.named_face('Pad.bottom').as_datum('A')
    part.named_face('Pad.side_0').as_datum('B')
    part.named_face('Pad.top').tolerance(Characteristic.FLATNESS, ToleranceZone(0.05))
    part.named_face('Pad.side_1').tolerance(Characteristic.PERPENDICULARITY, ToleranceZone(0.10), datums=['A'])

    step_path = tmp_path / 'pmi_bracket.step'
    res = part.export_step(step_path, pmi=True)
    assert res.success is True, res.errors
    assert step_path.is_file() and step_path.stat().st_size > 1000

    step_text = step_path.read_text(encoding='utf-8', errors='ignore')
    assert 'ISO-10303-21' in step_text
    parsed_set, recorded_sha = parse_pmi_from_step_text(step_text)
    assert parsed_set.sha256_digest() == recorded_sha
    ids = {a.pmi_id for a in parsed_set.annotations}
    assert 'DATUM-A' in ids
    assert 'DATUM-B' in ids
    gdt_chars = {a.characteristic for a in parsed_set.annotations if a.kind == 'gdt'}
    assert 'flatness' in gdt_chars
    assert 'perpendicularity' in gdt_chars
