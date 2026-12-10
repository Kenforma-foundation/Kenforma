"""Tests for pure-Python production engineering drawing tables (kenforma.drawing.tables)."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing import (
    BOMTable,
    HoleTable,
    HoleTableEntry,
    RevisionEntry,
    RevisionTable,
)
from kenforma.drawing.tables import BOMRow
from kenforma.units import degree, g, inch, kg, mm


def test_bom_table_grouping_mass_rollup_and_svg():
    items = [
        {'part_name': 'M6 Bolt', 'material': '316 SS', 'unit_mass': 12.5 * g, 'quantity': 2},
        {'part_name': 'Housing', 'material': '6061-T6', 'unit_mass': 0.45 * kg, 'quantity': 1},
        {'part_name': 'M6 Bolt', 'material': '316 SS', 'unit_mass': 12.5 * g, 'quantity': 4},
        {'part_name': 'Gasket & Seal <A>', 'material': 'Viton', 'unit_mass': 5.0 * g, 'quantity': 1},
    ]
    bom = BOMTable.from_assembly_items(items, title='SUB-ASSEMBLY BOM', mass_unit='g')

    assert len(bom.rows) == 3
    assert [r.item_no for r in bom.rows] == [1, 2, 3]
    assert [r.part_name for r in bom.rows] == ['Gasket & Seal <A>', 'Housing', 'M6 Bolt']
    assert bom.rows[2].quantity == 6
    assert bom.rows[2].total_mass_g == pytest.approx(75.0)
    assert bom.total_quantity == 8
    assert bom.total_mass_g == pytest.approx(530.0)
    assert bom.total_mass_kg == pytest.approx(0.53)

    data = bom.to_dict()
    assert data['total_quantity'] == 8
    assert data['total_mass_g'] == pytest.approx(530.0)
    assert len(data['rows']) == 3

    svg = bom.to_svg(10.0, 20.0)
    root = ET.fromstring(svg)
    assert root.tag == 'g'
    assert 'translate(10.000,20.000)' in root.attrib['transform']
    texts = [el.text for el in root.findall('text')]
    assert 'SUB-ASSEMBLY BOM' in texts
    assert 'Gasket & Seal <A>' in texts
    assert '&amp;' in svg and '&lt;A&gt;' in svg

    # Verify kg display mode
    bom_kg = BOMTable.from_assembly_items(items, mass_unit='kg')
    svg_kg = bom_kg.to_svg(0.0 * mm, 0.0 * mm)
    root_kg = ET.fromstring(svg_kg)
    assert 'UNIT (kg)' in [el.text for el in root_kg.findall('text')]


def test_revision_table_top_down_and_bottom_up():
    entries = (
        RevisionEntry('A', 'Initial release', 'A. Engineer', '2026-10-01', 'Lead'),
        RevisionEntry('B', 'Added fillet & chamfer <R2>', 'B. Designer', '2026-11-15', 'QA'),
        RevisionEntry('C', 'Updated hole callout', 'A. Engineer', '2026-12-04', 'Lead'),
    )

    iso_tbl = RevisionTable(entries=entries, order='top_down')
    assert [e.rev for e in iso_tbl.ordered_entries()] == ['A', 'B', 'C']
    iso_svg = iso_tbl.to_svg(5.0, 15.0)
    iso_root = ET.fromstring(iso_svg)
    iso_texts = [el.text for el in iso_root.findall('text')]
    assert iso_texts[0] == 'REVISION HISTORY'
    assert iso_texts.index('A') < iso_texts.index('C')

    asme_tbl = RevisionTable(entries=entries, order='bottom_up')
    assert [e.rev for e in asme_tbl.ordered_entries()] == ['C', 'B', 'A']
    assert [e['rev'] for e in asme_tbl.to_dict()['entries']] == ['C', 'B', 'A']
    asme_svg = asme_tbl.to_svg(5.0, 15.0)
    asme_root = ET.fromstring(asme_svg)
    asme_texts = [el.text for el in asme_root.findall('text')]
    # In ASME bottom-up, newest revision C is topmost and title banner is at the bottom
    assert asme_texts.index('C') < asme_texts.index('A') < asme_texts.index('REVISION HISTORY')
    assert '&amp;' in asme_svg and '&lt;R2&gt;' in asme_svg

    with pytest.raises(ValueError, match="order must be"):
        RevisionTable(entries=entries, order='sideways')


def test_hole_table_natural_sort_units_and_svg():
    tbl = HoleTable.from_holes(
        [
            {'tag': 'A10', 'x': 100.0 * mm, 'y': 20.0 * mm, 'diameter': 6.5 * mm},
            {'tag': 'B1', 'x': 1.0 * inch, 'y': 2.0 * inch, 'diameter': 0.25 * inch, 'depth': 0.5 * inch},
            {'tag': 'A2', 'x': 20.0 * mm, 'y': 10.0 * mm, 'diameter': 6.5 * mm, 'callout': 'M8x1.25 THRU'},
            HoleTableEntry.create('A1', 10.0 * mm, 10.0 * mm, 6.5 * mm),
        ],
        datum_label='DATUM A',
    )

    assert [e.tag for e in tbl.entries] == ['A1', 'A2', 'A10', 'B1']
    assert tbl.entries[0].callout == 'Ø6.50 THRU'
    assert tbl.entries[1].callout == 'M8x1.25 THRU'
    assert tbl.entries[3].through is False
    assert tbl.entries[3].x_mm == pytest.approx(25.4, abs=1e-6)
    assert tbl.entries[3].depth_mm == pytest.approx(12.7, abs=1e-6)
    assert 'DEEP' in tbl.entries[3].callout

    payload = tbl.to_dict()
    assert [e['tag'] for e in payload['entries']] == ['A1', 'A2', 'A10', 'B1']

    svg = tbl.to_svg(0.0, 0.0)
    root = ET.fromstring(svg)
    assert root.tag == 'g'
    texts = [el.text for el in root.findall('text')]
    assert 'HOLE TABLE (DATUM A)' in texts
    assert texts.index('A1') < texts.index('A2') < texts.index('A10') < texts.index('B1')

    with pytest.raises(ValueError, match='Duplicate hole tag'):
        HoleTable.from_holes([
            {'tag': 'A1', 'x': 0.0 * mm, 'y': 0.0 * mm, 'diameter': 5.0 * mm},
            {'tag': 'A1', 'x': 10.0 * mm, 'y': 0.0 * mm, 'diameter': 5.0 * mm},
        ])


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='mass Quantity'):
        BOMTable.from_assembly_items([{'part_name': 'Pin', 'unit_mass': 10.0}])
    with pytest.raises(TypeError, match='mass Quantity'):
        BOMTable.from_assembly_items([{'part_name': 'Pin', 'unit_mass': 10.0 * mm}])
    with pytest.raises(TypeError, match='mass Quantity'):
        BOMRow.from_quantity(1, 'Pin', 'Steel', 1, 5.0)

    with pytest.raises(TypeError, match='length Quantity'):
        HoleTableEntry.create('A1', 10.0, 20.0 * mm, 6.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        HoleTableEntry.create('A1', 10.0 * mm, 20.0 * degree, 6.0 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        HoleTableEntry.create('A1', 10.0 * mm, 20.0 * mm, 6.0)
    with pytest.raises(TypeError, match='length Quantity'):
        HoleTableEntry.create('A1', 10.0 * mm, 20.0 * mm, 6.0 * mm, depth=12.0)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.drawing.tables import BOMRow, BOMTable, RevisionEntry, RevisionTable, HoleTableEntry, HoleTable\n'
        'from kenforma.drawing import BOMTable as BT, RevisionTable as RT, HoleTable as HT\n'
        'assert BT is BOMTable and RT is RevisionTable and HT is HoleTable\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
