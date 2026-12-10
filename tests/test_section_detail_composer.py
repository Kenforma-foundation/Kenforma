"""Tests for stepped/aligned section views, ANSI/ISO hatching & detail bubbles (Sprint 117 Track 1)."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from kenforma.drawing.section_detail_composer import (
    BreakoutMaskSpec,
    DetailBubbleSpec,
    SectionCutSpec,
    compose_section_detail_svg,
)


@pytest.mark.parametrize('pattern', ['ansi31_steel', 'ansi32_cast_iron', 'iso_aluminum', 'iso_polymer'])
def test_section_detail_breakout_svg_composer(pattern: str) -> None:
    sec = SectionCutSpec(label='A', mode='stepped', hatch_pattern=pattern, hatch_spacing_mm=3.0)
    det = DetailBubbleSpec(label='B', scale_factor=3.0)
    bo = BreakoutMaskSpec(mask_id='BO_1', depth_mm=14.0)

    res = compose_section_detail_svg(sec, details=[det], breakouts=[bo])
    assert res.n_hatch_lines > 20
    assert res.n_detail_bubbles == 1
    assert res.n_breakout_masks == 1
    assert res.breakout_area_mm2 > 400.0
    assert 'SECTION A-A (STEPPED)' in res.svg_text
    assert 'DETAIL B (3:1)' in res.svg_text

    # Valid XML SVG document
    root = ET.fromstring(res.svg_text)
    assert root.tag.endswith('svg')


def test_section_detail_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.drawing.section_detail_composer import SectionCutSpec, compose_section_detail_svg\n'
        'r = compose_section_detail_svg(SectionCutSpec())\n'
        'assert r.n_hatch_lines > 10\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
