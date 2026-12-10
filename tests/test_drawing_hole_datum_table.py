"""Tests for Drawing v5 XY hole-chart table & ASME Y14.5 datum-target map SVG."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.hole_datum_table import (
    DatumTargetInput,
    HoleFeatureInput,
    build_datum_target_map,
    build_hole_chart_table,
)
from kenforma.units import inch, mm


def test_hole_chart_grouping_sorting_and_xml_valid_svg() -> None:
    holes = [
        HoleFeatureInput(50.0 * mm, 20.0 * mm, 10.0 * mm, depth=12.0 * mm, feature_id='H_b2'),
        HoleFeatureInput(30.0 * mm, 40.0 * mm, 6.0 * mm, feature_id='H_a2'),
        HoleFeatureInput(10.0 * mm, 20.0 * mm, 6.0 * mm, feature_id='H_a1'),
        HoleFeatureInput(10.0 * mm, 50.0 * mm, 10.0 * mm, depth=12.0 * mm, feature_id='H_b1'),
        HoleFeatureInput(30.0 * mm, 10.0 * mm, 6.0 * mm, feature_id='H_a3'),
    ]
    res = build_hole_chart_table(
        holes, origin_x=10.0 * mm, origin_y=10.0 * mm, title='PLATE HOLE CHART'
    )
    assert res.total_holes == 5
    assert len(res.groups) == 2
    assert res.groups[0].group == 'A' and res.groups[0].count == 3
    assert res.groups[1].group == 'B' and res.groups[1].count == 2

    # Group A sorted deterministically by relative (X, Y)
    a_entries = [e for e in res.entries if e.group == 'A']
    assert [e.tag for e in a_entries] == ['A1', 'A2', 'A3']
    assert [(e.x_mm, e.y_mm) for e in a_entries] == [
        (0.0, 10.0),
        (20.0, 0.0),
        (20.0, 30.0),
    ]

    # XML-valid SVG with id="hole-chart-table"
    root = ET.fromstring(res.svg)
    assert root.tag == 'g'
    assert root.attrib['id'] == 'hole-chart-table'
    assert root.attrib['data-rows'] == '5'
    assert 'A1' in res.markdown and 'B2' in res.markdown and 'THRU' in res.markdown


def test_datum_target_map_321_completeness_and_xml_valid_svg() -> None:
    targets = [
        DatumTargetInput('A', 1, 'circular_area', 10.0 * mm, 10.0 * mm, diameter=12.0 * mm),
        DatumTargetInput('A', 2, 'circular_area', 90.0 * mm, 10.0 * mm, diameter=12.0 * mm),
        DatumTargetInput('A', 3, 'circular_area', 50.0 * mm, 80.0 * mm, diameter=12.0 * mm),
        DatumTargetInput('B', 1, 'line', 0.0 * mm, 20.0 * mm, line_length=15.0 * mm),
        DatumTargetInput('B', 2, 'point', 0.0 * mm, 70.0 * mm),
        DatumTargetInput('C', 1, 'rectangular_area', 40.0 * mm, 0.0 * mm, width=10.0 * mm, height=6.0 * mm),
    ]
    res = build_datum_target_map(targets)
    assert res.is_321_complete
    assert res.counts_by_datum == {'A': 3, 'B': 2, 'C': 1}
    assert not res.missing_321_items
    assert not res.warnings
    assert [t.label for t in res.targets] == ['A1', 'A2', 'A3', 'B1', 'B2', 'C1']

    root = ET.fromstring(res.svg)
    assert root.tag == 'g'
    assert root.attrib['id'] == 'datum-target-symbols'
    assert root.attrib['data-count'] == '6'
    assert 'A1' in res.markdown and 'C1' in res.markdown

    # Incomplete 3-2-1 + collinear primary datum A warning
    collinear = [
        DatumTargetInput('A', 1, 'point', 0.0 * mm, 0.0 * mm),
        DatumTargetInput('A', 2, 'point', 50.0 * mm, 0.0 * mm),
        DatumTargetInput('A', 3, 'point', 100.0 * mm, 0.0 * mm),
        DatumTargetInput('B', 1, 'point', 0.0 * mm, 20.0 * mm),
    ]
    res_bad = build_datum_target_map(collinear)
    assert not res_bad.is_321_complete
    assert any('Datum B requires' in m for m in res_bad.missing_321_items)
    assert any('Datum C requires' in m for m in res_bad.missing_321_items)
    assert any('collinear' in w for w in res_bad.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    h_mm = build_hole_chart_table([HoleFeatureInput(25.4 * mm, 50.8 * mm, 6.35 * mm)])
    h_in = build_hole_chart_table([HoleFeatureInput(1.0 * inch, 2.0 * inch, 0.25 * inch)])
    assert h_mm.entries[0].x_mm == pytest.approx(h_in.entries[0].x_mm, rel=1e-9)
    assert h_mm.entries[0].diameter_mm == pytest.approx(h_in.entries[0].diameter_mm, rel=1e-9)

    d_mm = build_datum_target_map(
        [DatumTargetInput('A', 1, 'circular_area', 25.4 * mm, 0.0 * mm, diameter=12.7 * mm)]
    )
    d_in = build_datum_target_map(
        [DatumTargetInput('A', 1, 'circular_area', 1.0 * inch, 0.0 * inch, diameter=0.5 * inch)]
    )
    assert d_mm.targets[0].x_mm == pytest.approx(d_in.targets[0].x_mm, rel=1e-9)

    for obj in (h_mm, d_mm):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert 'svg' in payload and 'markdown' in payload

    # Bare float -> TypeError; empty / duplicate / missing area size -> ValueError
    with pytest.raises(TypeError):
        build_hole_chart_table([HoleFeatureInput(10.0, 20.0 * mm, 6.0 * mm)])
    with pytest.raises(ValueError):
        build_hole_chart_table([])
    with pytest.raises(TypeError):
        build_datum_target_map([DatumTargetInput('A', 1, 'circular_area', 0.0 * mm, 0.0 * mm)])
    with pytest.raises(ValueError):
        build_datum_target_map(
            [
                DatumTargetInput('A', 1, 'point', 0.0 * mm, 0.0 * mm),
                DatumTargetInput('A', 1, 'point', 10.0 * mm, 0.0 * mm),
            ]
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.drawing.hole_datum_table\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
