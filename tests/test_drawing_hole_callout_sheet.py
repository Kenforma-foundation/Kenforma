"""
tests/test_drawing_hole_callout_sheet.py
========================================
``drawings/hole_plate.kendraw`` — the first shipped sheet whose hole
callouts read ``Part.hole`` wizard metadata.

The drawings sweep already renders every ``.kendraw`` through all
four backends and fails on a skip. This file is the *words*: the
clearance callout is ⌀9 THRU (the ISO 273 medium drill, not
"M8") and the tap is M8 THRU (the thread spec, not the tap drill).

A cylindrical ``.wall`` *is* bindable in a top HLR view (axis
parallel to the look direction — see the radial OCC fixture).
The first laptop render skipped both callouts because HLR's invert
kept ``.bore`` (identifier sort) and dropped ``.wall``. That is a
binding-index miss, not an intentional skip, and not a reason to
weaken ``DrawResult.success``.

Marked ``occ``: loading the sheet runs HLR.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ
pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing._runner import draw_kendraw_file  # noqa: E402
from kenforma.drawing.annotation._symbols import (      # noqa: E402
    DIAMETER_SYMBOL,
    THRU_TEXT,
)


SHEET = Path(__file__).parent.parent / 'drawings' / 'hole_plate.kendraw'
DIA = DIAMETER_SYMBOL['svg']
THRU = THRU_TEXT['svg']


def _svg(tmp_path: Path) -> str:
    out = tmp_path / 'hole_plate.svg'
    result = draw_kendraw_file(SHEET, out=out, backend='svg')
    assert result.success, (
        f'hole_plate.kendraw failed: {result.errors}\n{result.exception}'
    )
    return out.read_text(encoding='utf-8')


def _text_nodes(svg: str) -> list[str]:
    """Visible ``<text>`` contents. Path ``d`` values are not text."""
    return re.findall(r'<text[^>]*>([^<]*)</text>', svg)


def _tap_drill_callout_needles() -> tuple[str, ...]:
    """Dimension-style spellings of the M8 tap drill (~6.8 mm).

    A bare ``'6.8' in svg`` is the wrong test: HLR path data on this
    sheet includes coordinates like ``-16.818``. Only a diameter or
    THRU callout would mean the formatter measured the cylinder.
    """
    return (
        f'{DIA}6.8',
        '&#8960;6.8',
        f'6.8 {THRU}',
        '6.800',
    )


class TestTheShippedSheetPrintsTheWizardStamps:

    def test_the_sheet_is_shipped(self):
        assert SHEET.is_file()

    def test_clearance_is_the_drilled_size(self, tmp_path):
        svg = _svg(tmp_path)
        drilled = f'{DIA}9 {THRU}'
        escaped = f'&#8960;9 {THRU}'
        assert drilled in svg or escaped in svg, (
            'VAS-0006-01 must print the ISO 273 medium clearance '
            f'({drilled!r}), not the fastener name. SVG excerpt '
            'should contain that callout text.'
        )
        # The clearance hole is M8 on the part. Printing "M8 THRU"
        # twice would hide a formatter that used hole_size for both.
        # The tap is the one M8 THRU; the clearance callout stays
        # the drilled size asserted above.
        assert svg.count(f'M8 {THRU}') == 1

    def test_tap_is_the_thread_spec(self, tmp_path):
        texts = _text_nodes(_svg(tmp_path))
        assert any(f'M8 {THRU}' in t for t in texts), (
            'VAS-0006-01 must print the tapped hole as the thread '
            'spec, not the tap-drill diameter.'
        )
        leaked = [t for t in texts
                  if any(n in t for n in _tap_drill_callout_needles())]
        assert leaked == [], (
            'A ⌀6.8 / 6.8 THRU callout would be the tap-drill '
            f'diameter, not the thread spec. Text nodes: {leaked}'
        )
        # Default right-hand: Y14.6 omits LH. This sheet
        # is the RH pin — a left-hand tap is its own stamp.
        assert not any('LH' in t for t in texts)

    def test_title_block_names_the_sheet(self, tmp_path):
        svg = _svg(tmp_path)
        assert 'VAS-0006-01' in svg
        assert 'Hole Callouts' in svg
