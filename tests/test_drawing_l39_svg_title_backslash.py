"""
tests/test_drawing_l39_svg_title_backslash.py
=============================================
L39 #52: SVG export keeps a typed backslash in a title-block value that
the fit shortens. A long title, customer or author is ellipsised by the
shared title-block placement, and the SVG backend wrote the shortened
text with ``re.sub`` using the text as the replacement template, so a
path-like value (``C:\\parts\\...``) raised ``re.error: bad escape \\p``
and ``\\1`` raised ``invalid group reference``: no SVG at all. PDF, DXF
and LaTeX export the same drawing. Literal pins on the written file.

#4072 FU: the shortened line is also pinned exactly. The SVG must draw
the very lines the shared placement (``title_block_placed_runs``, which
PDF, LaTeX and DXF also draw) chose, including the wrapped second line
of a customer or author, not just some prefix of the value.

#4169 QA2 N1: the drawn lines are taken from the field's own template
slot (its x and placed baseline), not from every text containing the filler
word, so another title-block value with that word cannot leak in.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from html import unescape

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet

LONG = ' word' * 16
TYPED = [
    r'C:\parts\bracket',
    r'BRACKET \1 REV',
    r'A\B',
    r'TAB \t AND \g<0>',
]


def _drawing(**over):
    fields = dict(title='Bracket', drawing_number='T-001', author='A. Duggleby',
                  date=date(2026, 9, 26), customer='HELIX CO')
    fields.update(over)
    return Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(**fields))


def _texts(svg):
    return [unescape(body) for body in re.findall(r'<text[^>]*>(.*?)</text>',
                                                  svg, flags=re.DOTALL)]


_GROUP = re.compile(
    r'<g transform="translate\((-?[\d.]+), *(-?[\d.]+)\) '
    r'scale\(1, *-1\)">(.*?)</g>', re.DOTALL)
_LINE = re.compile(r'<text x="0" y="(-?[\d.]+)"[^>]*>(.*?)</text>', re.DOTALL)


def _slot_lines(svg, runs):
    """(text, baseline) of the lines drawn where ``runs`` are placed.

    Selected by position (slot x and placed baseline; a group's local y
    is measured down from its translate), not by content, so another
    title-block value cannot leak in (#4169 QA2 N1). Document order.
    """
    points = [(float(run.nominal_x), float(run.baseline)) for run in runs]
    drawn = []
    for group in _GROUP.finditer(svg):
        gx, gy = float(group.group(1)), float(group.group(2))
        for line in _LINE.finditer(group.group(3)):
            baseline = gy - float(line.group(1))
            if any(abs(gx - x) < 1e-3 and abs(baseline - b) < 1e-2
                   for x, b in points):
                drawn.append((unescape(line.group(2)), baseline))
    return drawn


@pytest.mark.parametrize('field', ['title', 'customer', 'author'])
@pytest.mark.parametrize('typed', TYPED, ids=['path', 'group', 'escape', 'gref'])
def test_shortened_value_with_a_backslash_exports_as_typed(tmp_path, field,
                                                           typed):
    value = typed + LONG
    path = _drawing(**{field: value}).export(tmp_path / 'sheet.svg',
                                             backend='svg')
    svg = path.read_text(encoding='utf-8')
    ET.fromstring(svg.split('?>', 1)[1])
    drawn = [text for text in _texts(svg) if text.startswith(typed)]
    assert drawn, _texts(svg)
    # The fit shortened it: this is the path that wrote the text back.
    assert all(text != value for text in drawn)
    assert all(value.startswith(text.rstrip('.…').rstrip()) for text in drawn)


def test_short_value_with_a_backslash_is_unchanged(tmp_path):
    typed = r'SHORT \1 TITLE'
    path = _drawing(title=typed).export(tmp_path / 'sheet.svg', backend='svg')
    assert typed in _texts(path.read_text(encoding='utf-8'))


# Other title-block values that share the filler word (#4169 QA2 N1).
NEIGHBOURS = dict(title='Sword word', customer='WORDS word CO',
                  author='A. Wordsworth word', drawing_number='T-word-1')


@pytest.mark.parametrize('neighbours', [False, True],
                         ids=['plain', 'word_neighbours'])
@pytest.mark.parametrize('field', ['title', 'customer', 'author'])
@pytest.mark.parametrize('typed', TYPED, ids=['path', 'group', 'escape', 'gref'])
def test_shortened_value_is_the_shared_placement_text(tmp_path, field, typed,
                                                      neighbours):
    from kenforma.drawing.layout.title_block import title_block_placed_runs

    value = typed + LONG
    over = {k: v for k, v in NEIGHBOURS.items() if k != field} if (
        neighbours) else {}
    over[field] = value
    drawing = _drawing(**over)
    runs = [run for run in title_block_placed_runs(
        drawing, backend_name='svg') if run.key == field]
    placed = [run.text for run in runs]
    assert placed and placed[-1] != value
    path = drawing.export(tmp_path / 'sheet.svg', backend='svg')
    svg = path.read_text(encoding='utf-8')
    # The field's own slot, found by x and placed baseline; a wrapped
    # customer or author has two lines there.
    drawn = _slot_lines(svg, runs)
    assert [text for text, _ in drawn] == placed, (placed, _texts(svg))
    # Each line at its own placed baseline (a wrapped line is not
    # stacked on the first one).
    for (_, baseline), run in zip(drawn, runs):
        assert abs(baseline - float(run.baseline)) < 1e-2, (
            drawn, [run.baseline for run in runs])
