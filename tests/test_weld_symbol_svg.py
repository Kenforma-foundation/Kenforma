"""Tests for AWS A2.4 / ISO 2553 weld-symbol & weld-map SVG generator."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.weld_symbol_svg import WeldCalloutSpec, build_weld_map_svg
from kenforma.units import inch, mm


def test_aws_a24_and_iso_2553_weld_map_svg_and_schedule() -> None:
    callouts = [
        WeldCalloutSpec(
            'W02', 'v_groove', 8.0 * mm, 120.0 * mm, side='arrow',
            field_weld=True, contour='flat', process='GTAW', x=80.0 * mm, y=90.0 * mm,
        ),
        WeldCalloutSpec(
            'W01', 'fillet', 6.0 * mm, 50.0 * mm, side='both',
            pitch=100.0 * mm, segment_count=3, all_around=True, process='GMAW', x=40.0 * mm, y=50.0 * mm,
        ),
    ]
    aws = build_weld_map_svg(callouts, standard='AWS_A24')
    assert aws.total_callouts == 2
    assert [r.weld_id for r in aws.rows] == ['W01', 'W02']
    # W01: 3 segments * 50 mm * 2 (both sides) = 300 mm; throat = 0.7071 * 6
    assert aws.rows[0].total_weld_length_mm == pytest.approx(300.0, rel=1e-9)
    assert aws.rows[0].effective_throat_mm == pytest.approx(6.0 * 0.70710678, rel=1e-6)
    assert aws.total_weld_length_mm == pytest.approx(420.0, rel=1e-9)
    assert aws.total_filler_mass_g > 0.0

    # XML-valid SVG for both AWS A2.4 and ISO 2553
    root_aws = ET.fromstring(aws.map_svg)
    assert root_aws.attrib['id'] == 'weld-map'
    assert root_aws.attrib['data-standard'] == 'AWS_A24'
    assert 'W01' in aws.markdown and 'GMAW' in aws.markdown

    iso = build_weld_map_svg(callouts, standard='ISO_2553')
    root_iso = ET.fromstring(iso.map_svg)
    assert root_iso.attrib['data-standard'] == 'ISO_2553'
    assert 'stroke-dasharray="3,2"' in iso.map_svg


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    r_mm = build_weld_map_svg([WeldCalloutSpec('W1', 'fillet', 6.35 * mm, 254.0 * mm)])
    r_in = build_weld_map_svg([WeldCalloutSpec('W1', 'fillet', 0.25 * inch, 10.0 * inch)])
    assert r_mm.total_weld_length_mm == pytest.approx(r_in.total_weld_length_mm, rel=1e-9)
    assert r_mm.total_filler_mass_g == pytest.approx(r_in.total_filler_mass_g, rel=1e-9)

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert payload['standard'] == 'AWS_A24'

    with pytest.raises(TypeError):
        build_weld_map_svg([WeldCalloutSpec('W1', 'fillet', 6.0, 100.0 * mm)])
    with pytest.raises(ValueError):
        build_weld_map_svg([])
    with pytest.raises(ValueError):
        build_weld_map_svg([WeldCalloutSpec('W1', 'fillet', 6.0 * mm, 100.0 * mm, pitch=50.0 * mm)])
    with pytest.raises(ValueError):
        build_weld_map_svg([WeldCalloutSpec('W1', 'fillet', 6.0 * mm, 100.0 * mm)], standard='DIN_OLD')


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.drawing.weld_symbol_svg\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
