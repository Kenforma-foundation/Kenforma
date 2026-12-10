"""Tests for Drawing v6 harness wire cut-list, from-to netlist & revision-cloud SVG."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.wire_cutlist_cloud import (
    AWG_TABLE,
    RevisionCloudSpec,
    WireConnectionInput,
    compile_wire_cutlist,
    render_revision_cloud_svg,
)
from kenforma.units import inch, mm


def test_wire_cutlist_compilation_rollup_and_xml_valid_svg() -> None:
    wires = [
        WireConnectionInput('W02', 'J1-2', 'J2-2', 400.0 * mm, awg=18, color='BLK', signal_name='GND'),
        WireConnectionInput('W01', 'J1-1', 'J2-1', 400.0 * mm, awg=18, color='RED', signal_name='+24V'),
        WireConnectionInput('W03', 'J1-3', 'J3-1', 600.0 * mm, awg=18, color='BLK', signal_name='GND_SHD'),
        WireConnectionInput('W04', 'J4-1', 'M1-U', 500.0 * mm, awg=None, area_mm2=2.5, color='ORN', signal_name='PH_U'),
    ]
    res = compile_wire_cutlist(wires)
    assert res.total_wires == 4
    assert [r.wire_id for r in res.rows] == ['W01', 'W02', 'W03', 'W04']

    # W01: 400 * 1.05 + 6 + 6 = 432.0 mm
    assert res.rows[0].cut_length_mm == pytest.approx(432.0, rel=1e-9)
    assert res.total_mass_g == pytest.approx(res.total_copper_mass_g + res.total_insulation_mass_g, rel=1e-9)

    # 3 rollup groups: (None, 2.5, ORN), (18, 0.823, BLK [2 wires]), (18, 0.823, RED [1 wire])
    assert len(res.gauge_color_rollup) == 3
    blk_grp = [g for g in res.gauge_color_rollup if g.color == 'BLK'][0]
    assert blk_grp.wire_count == 2

    root = ET.fromstring(res.svg)
    assert root.tag == 'g'
    assert root.attrib['id'] == 'wire-cutlist-table'
    assert root.attrib['data-wires'] == '4'
    assert 'W01' in res.markdown and 'J1-1' in res.markdown


def test_revision_cloud_svg_xml_validity_and_geometry() -> None:
    cloud = render_revision_cloud_svg(
        RevisionCloudSpec(
            x=20.0 * mm,
            y=30.0 * mm,
            width=60.0 * mm,
            height=40.0 * mm,
            rev_label='C',
            note='ADDED BOSS FILLET',
            arc_pitch=10.0 * mm,
        )
    )
    assert cloud.scallop_count == 2 * (6 + 4)
    root = ET.fromstring(cloud.svg)
    assert root.tag == 'g'
    assert root.attrib['id'] == 'revision-cloud'
    assert root.attrib['data-rev'] == 'C'
    assert root.find('path') is not None
    assert root.find('polygon') is not None
    assert 'ADDED BOSS FILLET' in cloud.svg


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    c_mm = compile_wire_cutlist(
        [WireConnectionInput('W1', 'A1', 'B1', 254.0 * mm, strip_from=6.35 * mm, strip_to=6.35 * mm)]
    )
    c_in = compile_wire_cutlist(
        [WireConnectionInput('W1', 'A1', 'B1', 10.0 * inch, strip_from=0.25 * inch, strip_to=0.25 * inch)]
    )
    assert c_mm.rows[0].cut_length_mm == pytest.approx(c_in.rows[0].cut_length_mm, rel=1e-9)

    rc_mm = render_revision_cloud_svg(RevisionCloudSpec(0.0 * mm, 0.0 * mm, 50.8 * mm, 25.4 * mm))
    rc_in = render_revision_cloud_svg(RevisionCloudSpec(0.0 * inch, 0.0 * inch, 2.0 * inch, 1.0 * inch))
    assert rc_mm.width_mm == pytest.approx(rc_in.width_mm, rel=1e-9)

    for obj in (c_mm, rc_mm):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert 'svg' in payload
    assert len(AWG_TABLE) >= 12

    with pytest.raises(TypeError):
        compile_wire_cutlist([WireConnectionInput('W1', 'A1', 'B1', 100.0)])
    with pytest.raises(ValueError):
        compile_wire_cutlist([])
    with pytest.raises(ValueError):
        compile_wire_cutlist(
            [
                WireConnectionInput('W1', 'A1', 'B1', 100.0 * mm),
                WireConnectionInput('W1', 'A2', 'B2', 100.0 * mm),
            ]
        )
    with pytest.raises(ValueError):
        render_revision_cloud_svg(RevisionCloudSpec(0.0 * mm, 0.0 * mm, 50.0 * mm, 20.0 * mm, rev_label=''))


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.drawing.wire_cutlist_cloud\n'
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
