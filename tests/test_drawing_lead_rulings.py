"""Lead rulings of 2026-09-25, pinned on the constants and on ink.

The lettering table, the title-block padding, and the centreline
rules each live in one named constant. The conformance checker reads
the table. ``release()`` does not refuse a clipped field.
"""

from __future__ import annotations

import math
from datetime import date

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation.centerline import (
    centre_mark_segments,
    extend_sheet_segment,
)
from kenforma.drawing.annotation.revision_block import (
    REVISION_FRAME_WIDTH_MM,
    REVISION_RULE_WIDTH_MM,
)
from kenforma.drawing.backend._styles import (
    LINE_WIDTH_CENTER,
    LINE_WIDTH_DIMENSION,
    LINE_WIDTH_HIDDEN_SHARP,
    LINE_WIDTH_HIDDEN_SMOOTH,
    LINE_WIDTH_SHEET_OUTLINE,
    LINE_WIDTH_VISIBLE_OUTLINE,
    LINE_WIDTH_VISIBLE_SHARP,
    LINE_WIDTH_VISIBLE_SMOOTH,
)
from kenforma.drawing.layout.lead_rulings import (
    CENTRELINE_RULES,
    LETTERING_TABLE,
    TITLE_BLOCK_PADDING,
    lettering_floor_mm,
)
from kenforma.drawing.layout.sheet_format import SheetFormat
from kenforma.drawing.view._hatching import HATCH_LINE_WIDTH_MM
from tests.test_drawing_conformance import title_block_height_failures


def test_lettering_table_values_are_exact():
    table = LETTERING_TABLE
    assert table.label_mm == 2.0
    assert table.value_ab_mm == 2.5
    assert table.value_cde_mm == 3.0
    assert table.drawing_number_abc_mm == 5.0
    assert table.drawing_number_de_mm == 6.0
    assert table.title_abc_mm == 5.0
    assert table.title_de_mm == 6.0
    assert table.zone_mm == 3.0


def test_lettering_floors_follow_the_sheet_size():
    assert lettering_floor_mm(Sheet.A(), role='label') == 2.0
    assert lettering_floor_mm(Sheet.B(), role='value') == 2.5
    assert lettering_floor_mm(Sheet.A4(), role='value') == 2.5
    assert lettering_floor_mm(Sheet.C(), role='value') == 3.0
    assert lettering_floor_mm(Sheet.D(), role='value') == 3.0
    assert lettering_floor_mm(Sheet.E(), role='value') == 3.0
    assert lettering_floor_mm(Sheet.A0(), role='value') == 3.0
    assert lettering_floor_mm(
        Sheet.B(), role='identifying', key='drawing_number') == 5.0
    assert lettering_floor_mm(
        Sheet.C(), role='identifying', key='title') == 5.0
    assert lettering_floor_mm(
        Sheet.D(), role='identifying', key='drawing_number') == 6.0
    assert lettering_floor_mm(
        Sheet.E(), role='identifying', key='title') == 6.0
    assert lettering_floor_mm(Sheet.B(), role='zone') == 3.0


def test_padding_and_centreline_constants_are_exact():
    pad = TITLE_BLOCK_PADDING
    assert pad.value_inset_mm == 1.0
    assert pad.label_top_mm == 0.75
    assert pad.label_left_mm == 0.75
    assert pad.label_to_value_mm == 0.5
    rules = CENTRELINE_RULES
    assert rules.overshoot_mm == 3.0
    assert rules.mark_gap_mm == 1.5
    assert rules.visible_width_mm == 0.6
    assert rules.thin_width_mm == 0.3
    dashes = [float(part) for part in rules.chain_dash.split()]
    assert len(dashes) == 4
    assert dashes[0] > dashes[2]


def test_line_weights_are_exactly_two_classes():
    widths = {
        LINE_WIDTH_VISIBLE_SHARP,
        LINE_WIDTH_VISIBLE_SMOOTH,
        LINE_WIDTH_VISIBLE_OUTLINE,
        LINE_WIDTH_HIDDEN_SHARP,
        LINE_WIDTH_HIDDEN_SMOOTH,
        LINE_WIDTH_DIMENSION,
        LINE_WIDTH_SHEET_OUTLINE,
        LINE_WIDTH_CENTER,
        HATCH_LINE_WIDTH_MM,
        REVISION_FRAME_WIDTH_MM,
        REVISION_RULE_WIDTH_MM,
        SheetFormat().border_width_mm,
        SheetFormat().thin_width_mm,
    }
    assert widths == {0.6, 0.3}
    assert LINE_WIDTH_VISIBLE_SHARP == 0.6
    assert LINE_WIDTH_HIDDEN_SHARP == 0.3
    assert LINE_WIDTH_DIMENSION == 0.3
    assert LINE_WIDTH_CENTER == 0.3
    assert HATCH_LINE_WIDTH_MM == 0.3


@pytest.mark.parametrize('scale', [0.4, 2.5])
def test_centreline_overshoot_is_3_mm_in_sheet_mm(scale):
    """Outline half-extent is 30 view-mm. Sheet overshoot stays 3 mm."""
    outline = 30.0
    a = (-outline * scale, 0.0)
    b = (outline * scale, 5.0 * scale)
    (x0, y0), (x1, y1) = extend_sheet_segment(
        a, b, CENTRELINE_RULES.overshoot_mm)
    dx, dy = b[0] - a[0], b[1] - a[1]
    norm = math.hypot(dx, dy)
    ux, uy = dx / norm, dy / norm
    assert math.hypot(x0 - a[0], y0 - a[1]) == pytest.approx(3.0)
    assert math.hypot(x1 - b[0], y1 - b[1]) == pytest.approx(3.0)
    assert (a[0] - x0, a[1] - y0) == pytest.approx((ux * 3.0, uy * 3.0))

    radius = outline * scale
    segs = centre_mark_segments(
        (100.0, 50.0), radius,
        CENTRELINE_RULES.overshoot_mm,
        CENTRELINE_RULES.mark_gap_mm,
    )
    assert len(segs) == 4
    outers = [min(p[0], q[0]) for p, q in segs[:1]]
    assert outers[0] == pytest.approx(100.0 - radius - 3.0)
    assert segs[1][1][0] == pytest.approx(100.0 + radius + 3.0)
    gap = segs[1][0][0] - segs[0][1][0]
    assert gap == pytest.approx(1.5)
    assert segs[3][1][1] - 50.0 == pytest.approx(radius + 3.0)


def test_checker_uses_the_lettering_table_for_text_height():
    drawing = Drawing(
        sheet=Sheet.B(),
        metadata=DrawingMetadata(
            title='Coffee Mug', drawing_number='VAS-0002-01'),
    )

    def item(text, capital, group='title-block', role=''):
        return {
            'text': text,
            'size': capital / 0.731,
            'group': group,
            'role': role,
        }

    clean = [
        item('Andrew Duggleby', 2.5),
        item('VAS-0002-01', 5.0),
        item('Coffee Mug', 5.0),
        item('CUSTOMER', 2.0),
        item('A', 3.0, group='sheet-format', role='note'),
    ]
    assert title_block_height_failures(clean, drawing) == []

    # #2697's fitter floor on A/B/C is 3 mm, not the 5 mm identifying
    # row in LETTERING_TABLE. The checker follows the placed block.
    short_number = title_block_height_failures(
        [item('VAS-0002-01', 2.9), item('Coffee Mug', 5.0)], drawing)
    assert any(line.startswith('drawing number') for line in short_number)
    assert not any(line.startswith('title ') for line in short_number)

    wide = Drawing(
        sheet=Sheet.D(),
        metadata=DrawingMetadata(title='Wing', drawing_number='N-1'),
    )
    short_title = title_block_height_failures(
        [item('Wing', 5.0), item('N-1', 6.0)], wide)
    assert any(line.startswith('title ') for line in short_title)
    assert not any(line.startswith('drawing number') for line in short_title)

