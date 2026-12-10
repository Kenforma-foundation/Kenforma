"""Tests for the End-to-End Engineering Drawing Sheet SVG Composer."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.gdt_symbols import (
    DatumRef,
    FeatureControlFrame,
    GDTCharacteristic,
    MaterialModifier,
    SurfaceFinishSymbol,
    WeldSymbol,
)
from kenforma.drawing.package_composer import (
    SHEET_SIZES_MM,
    DrawingSheetResult,
    TitleBlockMetadata,
    compose_engineering_sheet_svg,
)
from kenforma.drawing.tables import (
    BOMRow,
    BOMTable,
    HoleTable,
    HoleTableEntry,
    RevisionEntry,
    RevisionTable,
)
from kenforma.units import g, mm


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.drawing.package_composer pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.drawing.package_composer as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "compose_engineering_sheet_svg")\n'
        'assert "A3" in m.SHEET_SIZES_MM and "ANSI_D" in m.SHEET_SIZES_MM\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_full_engineering_sheet_composition_xml_and_write(tmp_path) -> None:
    """Compose A2 sheet with BOM, Revision, Hole, GD&T, Weld, Surface Finish & Notes."""
    tb = TitleBlockMetadata(
        title='PLANETARY GEARBOX HOUSING',
        part_number='KF-4200-01',
        revision='B',
        material='6061-T6 ALUMINUM',
        scale='1:1',
        drawn_by='A. ENGINEER',
        date='2026-12-05',
        units='MM',
        projection='third_angle',
    )
    bom = BOMTable(
        rows=(
            BOMRow.from_quantity(1, 'Housing Body', '6061-T6', 1, 420.0 * g),
            BOMRow.from_quantity(2, 'Sun Gear 18T', '4140 Steel', 1, 85.0 * g),
            BOMRow.from_quantity(3, 'Planet Gear 12T', '4140 Steel', 3, 42.0 * g),
        ),
        mass_unit='g',
    )
    rev = RevisionTable(
        entries=(
            RevisionEntry('A', 'Initial release', 'AE', '2026-11-01', 'QA', 'B4'),
            RevisionEntry('B', 'Tightened bore runout', 'AE', '2026-12-05', 'QA', 'C2'),
        ),
        order='top_down',
    )
    holes = HoleTable(
        entries=(
            HoleTableEntry.create('A1', 15.0 * mm, 15.0 * mm, 6.6 * mm, through=True, callout='Ø6.6 THRU'),
            HoleTableEntry.create('A2', 85.0 * mm, 15.0 * mm, 6.6 * mm, through=True, callout='Ø6.6 THRU'),
        ),
        datum_label='DATUM A',
    )
    gdt = (
        FeatureControlFrame(
            GDTCharacteristic.POSITION,
            0.05 * mm,
            diameter_zone=True,
            modifier=MaterialModifier.MMC,
            datums=(DatumRef('A'), DatumRef('B'), DatumRef('C')),
        ),
        FeatureControlFrame(GDTCharacteristic.FLATNESS, 0.02 * mm),
    )
    welds = (
        WeldSymbol('fillet', 4.0 * mm, all_around=True, tail_note='GMAW'),
    )
    surfs = (
        SurfaceFinishSymbol(ra_um=1.6, machining_required=True),
    )
    notes = (
        'BREAK ALL SHARP EDGES 0.5 MAX.',
        'ANODIZE CLEAR PER MIL-A-8625 TYPE II.',
    )

    res = compose_engineering_sheet_svg(
        'A2',
        tb,
        bom_table=bom,
        revision_table=rev,
        hole_table=holes,
        gdt_frames=gdt,
        weld_symbols=welds,
        surface_symbols=surfs,
        general_notes=notes,
    )
    assert isinstance(res, DrawingSheetResult)
    assert res.sheet_size == 'A2'
    assert res.width_mm == 594.0
    assert res.height_mm == 420.0
    assert res.element_counts == {
        'bom_rows': 3,
        'revision_entries': 2,
        'hole_entries': 2,
        'gdt_frames': 2,
        'weld_symbols': 1,
        'surface_symbols': 1,
        'general_notes': 2,
    }

    # Strict XML validity
    root = ET.fromstring(res.svg)
    assert root.tag.endswith('svg')
    assert 'PLANETARY GEARBOX HOUSING' in res.svg
    assert 'KF-4200-01' in res.svg
    assert 'kenforma-bom-table' in res.svg
    assert 'kenforma-revision-table' in res.svg
    assert 'kenforma-hole-table' in res.svg
    assert 'kenforma-callout-strip' in res.svg
    assert 'NOTES:' in res.svg

    # Determinism
    res2 = compose_engineering_sheet_svg(
        'A2', tb, bom_table=bom, revision_table=rev, hole_table=holes,
        gdt_frames=gdt, weld_symbols=welds, surface_symbols=surfs, general_notes=notes,
    )
    assert res.svg == res2.svg

    # JSON serialization & file output
    assert '"sheet_size": "A2"' in json.dumps(res.to_dict())
    out_file = res.write_svg(tmp_path / 'out' / 'gearbox_sheet.svg')
    assert out_file.exists()
    parsed = ET.fromstring(out_file.read_text(encoding='utf-8'))
    assert parsed.tag.endswith('svg')


def test_xml_escaping_special_characters_and_first_angle_projection() -> None:
    """Special XML characters (&, <, >) are escaped and first_angle renders validly."""
    tb = TitleBlockMetadata(
        title='VALVE & MANIFOLD <A>',
        part_number='PN-1<2>&3',
        material='304 SS & PTFE',
        projection='first_angle',
        tolerance_note='TOL < ±0.05 & > 0',
    )
    res = compose_engineering_sheet_svg(
        'ANSI_B',
        tb,
        general_notes=('TEMP < 120°C & PRESSURE > 5 BAR',),
    )
    root = ET.fromstring(res.svg)
    assert root.tag.endswith('svg')
    assert 'VALVE &amp; MANIFOLD &lt;A&gt;' in res.svg
    assert 'FIRST ANGLE' in res.svg


def test_all_sheet_sizes_and_invalid_inputs_refused() -> None:
    """Every declared SHEET_SIZES_MM key renders validly; invalid args raise."""
    tb = TitleBlockMetadata(title='TEST PART', part_number='TP-001')
    for size_key, (w, h) in SHEET_SIZES_MM.items():
        res = compose_engineering_sheet_svg(size_key, tb)
        assert res.width_mm == w
        assert res.height_mm == h
        assert ET.fromstring(res.svg).tag.endswith('svg')

    with pytest.raises(ValueError, match='Unknown sheet_size'):
        compose_engineering_sheet_svg('A0_INVALID', tb)
    with pytest.raises(TypeError, match='TitleBlockMetadata'):
        compose_engineering_sheet_svg('A4', {'title': 'bad'})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='projection'):
        TitleBlockMetadata(title='X', part_number='Y', projection='second_angle')
    with pytest.raises(ValueError, match='title'):
        TitleBlockMetadata(title='   ', part_number='Y')
