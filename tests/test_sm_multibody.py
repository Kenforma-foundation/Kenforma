"""Tests for multi-body sheet metal container & cut-list (Sprint 95 Track 1)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.sheet_metal.multibody_sheet_metal import (
    BodyFlangeDef,
    SheetMetalBodySpec,
    build_multibody_sheet_metal_report,
    export_cut_list_csv,
    export_cut_list_json,
)
from kenforma.units import mm


def test_multibody_sheet_metal_independent_gauges_and_cutlist() -> None:
    bodies = [
        SheetMetalBodySpec(
            body_id='Chassis_Base',
            material='AL5052',
            thickness=2.0 * mm,
            bend_radius=3.0 * mm,
            k_factor=0.40,
            base_width=200.0 * mm,
            base_depth=150.0 * mm,
            density_kg_m3=2680.0,
            flanges=(
                BodyFlangeDef('front', 30.0 * mm, 90.0),
                BodyFlangeDef('back', 30.0 * mm, 90.0),
            ),
        ),
        SheetMetalBodySpec(
            body_id='Bracket_L',
            material='CRS_1008',
            thickness=1.5 * mm,
            bend_radius=2.0 * mm,
            k_factor=0.44,
            base_width=60.0 * mm,
            base_depth=40.0 * mm,
            quantity=1,
            flanges=(BodyFlangeDef('left', 25.0 * mm, 90.0),),
        ),
        SheetMetalBodySpec(
            body_id='Bracket_R',
            material='CRS_1008',
            thickness=1.5 * mm,
            bend_radius=2.0 * mm,
            k_factor=0.44,
            base_width=60.0 * mm,
            base_depth=40.0 * mm,
            quantity=1,
            flanges=(BodyFlangeDef('left', 25.0 * mm, 90.0),),
        ),
    ]
    rep = build_multibody_sheet_metal_report('Electronics_Chassis', bodies)
    assert rep.n_bodies == 3
    assert rep.total_quantity == 3
    assert rep.total_bends == 4
    assert rep.distinct_gauges_mm == (1.5, 2.0)
    assert rep.distinct_materials == ('AL5052', 'CRS_1008')
    # Bracket_L and Bracket_R group into one cut-list item with quantity=2
    assert len(rep.cut_list) == 2
    bracket_row = [c for c in rep.cut_list if c.material == 'CRS_1008'][0]
    assert bracket_row.quantity == 2
    assert bracket_row.body_ids == ('Bracket_L', 'Bracket_R')

    csv_text = export_cut_list_csv(rep)
    assert 'Chassis_Base' in csv_text
    assert 'Bracket_L;Bracket_R' in csv_text

    jdata = json.loads(export_cut_list_json(rep))
    assert jdata['total_bends'] == 4
    assert len(jdata['cut_list']) == 2


def test_multibody_sheet_metal_validation_and_zero_occ_probe() -> None:
    with pytest.raises(ValueError, match='Duplicate'):
        build_multibody_sheet_metal_report('dup', [SheetMetalBodySpec('B1'), SheetMetalBodySpec('B1')])

    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.sheet_metal.multibody_sheet_metal import SheetMetalBodySpec, build_multibody_sheet_metal_report\n'
        'r = build_multibody_sheet_metal_report("box", [SheetMetalBodySpec("B1")])\n'
        'assert r.n_bodies == 1\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
