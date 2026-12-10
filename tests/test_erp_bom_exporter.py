"""Tests for Export v11 ERP/MRP indented BOM exporter (Sprint 88 Track 1)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from kenforma.export.erp_bom_exporter import (
    BOMNode,
    export_erp_bom_package,
    rollup_erp_bom,
)


def _sample_bom() -> BOMNode:
    return BOMNode(
        part_number='ASM-1000',
        description='Cryogenic Thruster Assembly',
        revision='B',
        quantity=1,
        make_or_buy='MAKE',
        unit_cost_usd=250.0,
        lead_time_days=5,
        unit_mass_kg=0.5,
        children=(
            BOMNode(
                part_number='SUB-1100',
                description='Chamber Subassembly',
                make_or_buy='MAKE',
                quantity=1,
                unit_cost_usd=120.0,
                lead_time_days=10,
                unit_mass_kg=0.2,
                children=(
                    BOMNode(
                        part_number='PRT-1110',
                        description='Inconel 718 Nozzle Bell',
                        make_or_buy='MAKE',
                        quantity=1,
                        unit_cost_usd=1400.0,
                        lead_time_days=28,
                        unit_mass_kg=6.4,
                        material='INCONEL-718',
                    ),
                    BOMNode(
                        part_number='KIT-1120',
                        description='Fastener Phantom Kit',
                        make_or_buy='PHANTOM',
                        quantity=2,
                        lead_time_days=99,  # ignored for PHANTOM
                        children=(
                            BOMNode(
                                part_number='BUY-1121',
                                description='M8x25 A286 Socket Bolt',
                                make_or_buy='BUY',
                                quantity=6,
                                unit_cost_usd=4.5,
                                lead_time_days=7,
                                unit_mass_kg=0.015,
                                supplier='ACME-AERO',
                            ),
                        ),
                    ),
                ),
            ),
            BOMNode(
                part_number='BUY-1200',
                description='Cryo Proportional Valve',
                make_or_buy='BUY',
                quantity=2,
                unit_cost_usd=650.0,
                lead_time_days=21,
                unit_mass_kg=1.8,
                supplier='CRYOFLOW',
            ),
        ),
    )


def test_erp_bom_rollup_and_critical_path() -> None:
    summary = rollup_erp_bom(_sample_bom())
    assert summary.total_line_items == 6
    assert summary.unique_part_count == 6
    assert summary.make_part_count == 3
    assert summary.buy_part_count == 2
    assert summary.phantom_part_count == 1
    # Extended qty for BUY-1121 = 1 * 1 * 2 * 6 = 12
    bolt_row = [r for r in summary.rows if r.part_number == 'BUY-1121'][0]
    assert bolt_row.extended_qty == 12
    assert bolt_row.find_number == '1.1.2.1'
    assert bolt_row.extended_cost_usd == pytest.approx(54.0)
    # Total make cost = 250 + 120 + 1400 = 1770; buy cost = 54 + 2*650 = 1354
    assert summary.total_make_cost_usd == pytest.approx(1770.0)
    assert summary.total_buy_cost_usd == pytest.approx(1354.0)
    assert summary.total_bom_cost_usd == pytest.approx(3124.0)
    # Critical path: ASM-1000 (5) -> SUB-1100 (10) -> PRT-1110 (28) = 43 days
    assert summary.critical_path_days == 43
    assert summary.critical_path_parts == ('ASM-1000', 'SUB-1100', 'PRT-1110')


def test_erp_bom_export_csv_json_xml_and_sha256_manifest(tmp_path: Path) -> None:
    pkg = export_erp_bom_package(_sample_bom(), tmp_path, stem='thruster_bom')
    assert pkg.csv_path.exists()
    assert pkg.json_path.exists()
    assert pkg.xml_path.exists()
    assert pkg.manifest_path.exists()

    # Verify SHA-256 digests match actual written bytes
    manifest = json.loads(pkg.manifest_path.read_text(encoding='utf-8'))
    assert manifest['critical_path_days'] == 43
    for fname, expected_hash in manifest['files'].items():
        actual_hash = hashlib.sha256((tmp_path / fname).read_bytes()).hexdigest()
        assert actual_hash == expected_hash

    # Verify JSON & XML structure
    jdata = json.loads(pkg.json_path.read_text(encoding='utf-8'))
    assert jdata['rollup']['total_bom_cost_usd'] == pytest.approx(3124.0)
    assert len(jdata['rows']) == 6

    xml_root = ET.fromstring(pkg.xml_path.read_text(encoding='utf-8'))
    assert xml_root.tag == 'IndentedBOM'
    assert len(xml_root.findall('./Items/Item')) == 6


def test_erp_bom_validation_and_zero_occ_probe() -> None:
    with pytest.raises(ValueError, match='make_or_buy'):
        rollup_erp_bom(BOMNode(part_number='BAD-1', description='bad', make_or_buy='INVALID'))

    code = (
        'import sys\n'
        'from kenforma.export.erp_bom_exporter import BOMNode, rollup_erp_bom\n'
        's = rollup_erp_bom(BOMNode(part_number="P-1", description="Plate", unit_cost_usd=10.0, lead_time_days=3))\n'
        'assert s.critical_path_days == 3\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
