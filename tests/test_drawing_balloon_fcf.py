"""Tests for BOM balloon auto-layout, title-block rev-sync & ASME Y14.5 FCF validator."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.auto_balloon_fcf import (
    ALL_GDT_CHARACTERISTICS,
    BalloonAnchor,
    RevisionRow,
    TitleBlockMeta,
    layout_bom_balloons,
    parse_and_validate_fcf,
    validate_title_block_rev_sync,
)


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.drawing.auto_balloon_fcf import layout_bom_balloons, '
        'validate_title_block_rev_sync, parse_and_validate_fcf\n'
        'assert callable(layout_bom_balloons)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_collision_free_balloon_layout_zero_crossings_and_valid_svg():
    anchors = [
        BalloonAnchor(1, 20.0, 20.0),
        BalloonAnchor(2, 22.0, 21.0),
        BalloonAnchor(3, 80.0, 25.0),
        BalloonAnchor(4, 82.0, 75.0),
        BalloonAnchor(5, 50.0, 85.0),
        BalloonAnchor(6, 15.0, 70.0),
    ]
    res = layout_bom_balloons(anchors, view_bbox_mm=(0.0, 0.0, 100.0, 100.0), balloon_radius_mm=5.0, standoff_mm=15.0)
    assert len(res.balloons) == 6
    assert res.crossing_count == 0
    assert res.min_clearance_mm >= 0.0
    assert res.to_dict()['crossing_count'] == 0

    root = ET.fromstring(res.svg_group)
    assert root.tag == 'g'
    assert root.attrib['id'] == 'bom-balloons'


def test_title_block_revision_sync_validator():
    rows = [
        RevisionRow('A', '2026-10-01', 'ECO-100', 'A. Duggleby', 'Initial release'),
        RevisionRow('B', '2026-11-15', 'ECO-142', 'A. Duggleby', 'Updated fillet radius'),
    ]
    tb_ok = TitleBlockMeta('KF-1001', 'B', eco_id='ECO-142', approver='A. Duggleby', date_iso='2026-11-15')
    ok_rep = validate_title_block_rev_sync(tb_ok, rows)
    assert ok_rep.valid is True
    assert ok_rep.latest_table_revision == 'B'
    assert ok_rep.issues == ()

    tb_stale = TitleBlockMeta('KF-1001', 'A', eco_id='ECO-100')
    bad_rep = validate_title_block_rev_sync(tb_stale, rows)
    assert bad_rep.valid is False
    assert any('Stale title-block revision' in msg for msg in bad_rep.issues)
    assert any('Mismatched ECO ID' in msg for msg in bad_rep.issues)

    bad_rows = [RevisionRow('A', 'not-a-date', '', '')]
    row_rep = validate_title_block_rev_sync(TitleBlockMeta('KF-1001', 'A'), bad_rows)
    assert row_rep.valid is False
    assert len(row_rep.issues) >= 3


def test_asme_y14_5_fcf_parser_and_semantic_rules():
    assert len(ALL_GDT_CHARACTERISTICS) == 14

    r_pos = parse_and_validate_fcf('position | ⌀0.25 M | A | B M | C')
    assert r_pos.valid is True
    assert r_pos.parsed is not None
    assert r_pos.parsed.characteristic == 'position'
    assert r_pos.parsed.diameter_zone is True
    assert r_pos.parsed.material_modifier == 'MMC'
    assert r_pos.parsed.datums == (('A', 'RFS'), ('B', 'MMC'), ('C', 'RFS'))

    r_flat = parse_and_validate_fcf({'characteristic': 'flatness', 'tolerance_mm': 0.05})
    assert r_flat.valid is True

    # Form cannot reference datum
    r_bad_form = parse_and_validate_fcf('flatness | 0.05 | A')
    assert r_bad_form.valid is False
    assert any('cannot reference datums' in e for e in r_bad_form.errors)

    # Orientation/location/runout require datum
    r_no_datum = parse_and_validate_fcf('perpendicularity | 0.1')
    assert r_no_datum.valid is False
    assert any('requires at least a primary datum' in e for e in r_no_datum.errors)

    # Runout cannot use MMC, and forbidden datum letter 'O' refused
    r_bad_runout = parse_and_validate_fcf('total_runout | 0.08 M | O | O')
    assert r_bad_runout.valid is False
    assert any('cannot use MMC' in e for e in r_bad_runout.errors)
    assert any('forbidden character' in e for e in r_bad_runout.errors)
    assert any('Duplicate datum' in e for e in r_bad_runout.errors)

    with pytest.raises(ValueError, match='non-empty'):
        layout_bom_balloons([], (0.0, 0.0, 100.0, 100.0))
