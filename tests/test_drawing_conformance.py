"""Measurable sheet-format rules, on every shipped sheet.

The map from each rule to a standard — and the rows we do not claim —
is ``docs/drawing-standards-conformance.md``. This file is the checker.
It is an ordinary pytest module: no ``occ`` mark, so the not-occ CI
job runs it.

``coffee_mug`` and ``starfighter_wing`` must be clean. Any other sheet
that still fails is named in ``CONFORMANCE_ALLOWLIST`` with the exact
failure strings. An entry that the sheet no longer produces has to be
deleted.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.backend._styles import (
    CAPITAL_HEIGHT_PER_EM,
    DIM_ARROWHEAD_HALF_WIDTH,
    DIM_ARROWHEAD_LENGTH,
    DIM_EXTENSION_GAP,
    DIM_TEXT_HEIGHT,
    DIM_TEXT_HEIGHT_SMALL_SHEET,
    LINE_WIDTH_CENTER,
    LINE_WIDTH_DIMENSION,
    LINE_WIDTH_HIDDEN_SHARP,
    LINE_WIDTH_SHEET_OUTLINE,
    LINE_WIDTH_VISIBLE_SHARP,
    dim_text_height_for,
    lettering_em_size,
)
from kenforma.drawing.layout.sheet_format import (
    NOTE_CAPITAL_MM,
    SheetFormat,
    format_for,
    sheet_format_geometry,
    title_block_origin,
    zone_grid,
)
from kenforma.drawing.layout.lead_rulings import (
    CENTRELINE_RULES,
    LETTERING_TABLE,
    lettering_floor_mm,
)
from kenforma.drawing.layout.title_block import (
    SHEET_FIELD_CAPITAL_MM,
    title_block_letter_floor_mm,
    title_block_size_is_capital_height,
)

from tests.test_drawing_sheet_collisions import (
    load_drawing,
    render_sheet_svg,
    _sheet_paths,
)

INCH = 25.4

#: Sheets that must fully pass. Not allowlistable.
MUST_BE_CLEAN = frozenset({'coffee_mug', 'starfighter_wing'})

#: stem -> failure strings still accepted. Empty: every sheet is clean.
CONFORMANCE_ALLOWLIST: dict = {}

_NS = '{http://www.w3.org/2000/svg}'
_VISIBLE_MM = CENTRELINE_RULES.visible_width_mm
_THIN_MM = CENTRELINE_RULES.thin_width_mm
_TITLE_LABELS = frozenset({
    'CUSTOMER', 'CAGE CODE', 'DRAWING NO.', 'TITLE', 'SCALE',
    'PROJECTION', 'DRAWN', 'DATE', 'SHEET SIZE', 'NOTES', 'SIZE',
})


def _local(tag):
    if tag.startswith(_NS):
        return tag[len(_NS):]
    return tag


def _ink(svg_text: str):
    """Texts and format strokes from one SVG."""
    root = ET.fromstring(svg_text)
    texts = []
    strokes = []

    def walk(element, group):
        name = _local(element.tag)
        if name == 'g' and element.get('class'):
            group = element.get('class')
        if name == 'text':
            raw = ' '.join((element.text or '').split())
            size = element.get('font-size')
            texts.append({
                'text': raw,
                'size': float(size) if size else 0.0,
                'role': element.get('data-role') or '',
                'group': group,
            })
        if name in ('line', 'polygon', 'polyline', 'rect', 'path'):
            width = element.get('stroke-width')
            if width and group in ('sheet-format', 'revision-block'):
                strokes.append(float(width))
        for child in list(element):
            walk(child, group)

    walk(root, '')
    polygons = sum(
        1 for el in root.iter()
        if _local(el.tag) == 'polygon'
    )
    return texts, strokes, polygons


def _is_weight(value, target) -> bool:
    return abs(value - target) <= 1e-6


def _matches_field(shown: str, full: str) -> bool:
    if not shown or not full:
        return False
    if shown == full:
        return True
    if shown.endswith('...') and full.startswith(shown[:-3].rstrip()):
        return True
    return False


def title_block_height_failures(texts, drawing) -> list:
    """Text-height misses, using the lettering table.

    B-size values at 2.5 mm pass. Drawing number and title are checked
    at 5 mm on A/B/C and 6 mm on D/E. Labels may be 2.0 mm. Zone and
    note text use the zone row. ``SHEET n OF m`` stays at 3 mm.
    """
    failures = []
    meta = drawing.metadata
    number = str(getattr(meta, 'drawing_number', '') or '')
    title = str(getattr(meta, 'title', '') or '')
    for item in texts:
        if not item['text'] or item['size'] <= 0:
            continue
        capital = item['size'] * CAPITAL_HEIGHT_PER_EM
        if item['role'] == 'note' and capital < LETTERING_TABLE.zone_mm - 0.02:
            failures.append(
                f'note {item["text"]!r} capital {capital:.3f} mm'
            )
        if not item['group'].startswith('title-block'):
            continue
        text = item['text']
        if _matches_field(text, number):
            key, kind = 'drawing_number', 'drawing number'
        elif _matches_field(text, title):
            key, kind = 'title', 'title'
        elif text.startswith('REV '):
            key, kind = 'revision', 'value'
        elif text.startswith('SHEET '):
            key, kind = 'sheet', 'sheet field'
        elif text in _TITLE_LABELS:
            key, kind = None, 'label'
        else:
            key, kind = None, 'value'
        if kind == 'label':
            floor = LETTERING_TABLE.label_mm
            measured = capital
        elif key is not None:
            floor = title_block_letter_floor_mm(drawing.sheet, key)
            measured = (
                capital if title_block_size_is_capital_height(key)
                else item['size'])
        else:
            floor = lettering_floor_mm(drawing.sheet, role='value')
            measured = capital
        if measured < floor - 0.02:
            failures.append(
                f'{kind} {text!r} capital {capital:.3f} mm'
            )
    return failures


def _title_shown(texts, title: str) -> bool:
    """The title field is non-empty and is the title or its ellipsis."""
    if not title:
        return False
    for item in texts:
        if not item['group'].startswith('title-block'):
            continue
        shown = item['text']
        if not shown or shown == title:
            if shown == title:
                return True
            continue
        if shown.endswith('...') and title.startswith(shown[:-3].rstrip()):
            return True
        if len(shown) >= 8 and (shown in title or title in shown):
            return True
    return False


def sheet_failures(drawing, svg_text: str) -> list:
    """Measurable misses on one rendered sheet. Empty means it passes."""
    texts, strokes, polygons = _ink(svg_text)
    failures = []
    blob = '\n'.join(item['text'] for item in texts)
    meta = drawing.metadata

    for phrase in (
        'GENERAL TOLERANCES ISO 2768-m',
        'DIMENSIONS ARE IN MM',
        'BREAK SHARP EDGES',
        'MATERIAL:',
        'DRAWN',
        'CHECKED',
        'APPROVED',
        'DESCRIPTION',
    ):
        if phrase not in blob:
            failures.append(f'missing {phrase!r}')
    for phrase in (
        'THIRD ANGLE',
        'FIRST ANGLE',
        '.X ±0.5',
        '.XX ±0.25',
        'UNLESS OTHERWISE SPECIFIED:',
        'DRAWING DEFAULT',
    ):
        if phrase in blob:
            failures.append(f'unexpected {phrase!r}')
    from kenforma.drawing.layout.sheet_format import _finish_name
    finish = _finish_name(drawing)
    if finish and finish != '—':
        if f'FINISH: {finish}' not in blob:
            failures.append(f'missing finish {finish!r}')
    if 'FINISH: —' in blob or 'FINISH: -' in blob:
        failures.append('placeholder FINISH')
    if blob.count('DRAWN') != 1:
        failures.append(f'DRAWN appears {blob.count("DRAWN")} times')
    if blob.count('CHECKED') != 1:
        failures.append(f'CHECKED appears {blob.count("CHECKED")} times')
    if blob.count('APPROVED') != 1:
        failures.append(f'APPROVED appears {blob.count("APPROVED")} times')

    number = str(getattr(meta, 'drawing_number', '') or '')
    if not number:
        failures.append('drawing number empty')
    elif blob.count(number) < 2:
        failures.append(
            f'drawing number {number!r} appears {blob.count(number)} times'
        )

    title = str(getattr(meta, 'title', '') or '')
    if not _title_shown(texts, title):
        failures.append(f'title field missing for {title!r}')

    author = str(getattr(meta, 'author', '') or '')
    if author and author not in blob:
        failures.append(f'author {author!r} missing')
    when = getattr(meta, 'date', None)
    if when is not None and when.isoformat() not in blob:
        failures.append(f'date {when.isoformat()} missing')

    zone_letters = [t['text'] for t in texts if t['text'] == 'A']
    zone_numbers = [t['text'] for t in texts if t['text'] == '1']
    if not zone_letters:
        failures.append('zone letter A missing')
    if not zone_numbers:
        failures.append('zone number 1 missing')
    if polygons < 3:
        failures.append(f'projection symbol polygons {polygons} < 3')

    failures.extend(title_block_height_failures(texts, drawing))

    if dim_text_height_for(drawing.sheet) < 3.0 - 1e-9:
        failures.append('dimension lettering below 3 mm')

    if not strokes:
        failures.append('format strokes missing')
    else:
        if not any(_is_weight(w, _VISIBLE_MM) for w in strokes):
            failures.append('no 0.6 mm outline stroke')
        if not any(_is_weight(w, _THIN_MM) for w in strokes):
            failures.append('no 0.3 mm thin stroke')
        for width in strokes:
            if not (_is_weight(width, _VISIBLE_MM) or _is_weight(width, _THIN_MM)):
                failures.append(
                    f'format stroke {width} mm is not 0.6 or 0.3'
                )

    # Collisions are the shrink-only gate in
    # tests/test_drawing_sheet_collisions.py. This checker stays on
    # the format rules, which do not need the kernel.
    return failures


def test_lettering_and_line_classes():
    """The constants the emitters use, independent of any one sheet."""
    assert DIM_TEXT_HEIGHT >= 3.0
    assert DIM_TEXT_HEIGHT_SMALL_SHEET >= 3.0
    assert NOTE_CAPITAL_MM == pytest.approx(LETTERING_TABLE.zone_mm)
    assert LINE_WIDTH_VISIBLE_SHARP == pytest.approx(_VISIBLE_MM)
    assert LINE_WIDTH_SHEET_OUTLINE == pytest.approx(_VISIBLE_MM)
    assert LINE_WIDTH_DIMENSION == pytest.approx(_THIN_MM)
    assert LINE_WIDTH_CENTER == pytest.approx(_THIN_MM)
    assert LINE_WIDTH_HIDDEN_SHARP == pytest.approx(_THIN_MM)
    assert DIM_EXTENSION_GAP == pytest.approx(1.5)
    assert DIM_EXTENSION_GAP > 0
    assert DIM_ARROWHEAD_LENGTH == pytest.approx(3.0)
    assert DIM_ARROWHEAD_HALF_WIDTH == pytest.approx(0.8)
    assert DIM_ARROWHEAD_LENGTH / DIM_ARROWHEAD_HALF_WIDTH == pytest.approx(
        3.75)
    # 3 mm capital is an em above 3, which is what SVG font-size stores.
    assert lettering_em_size(3.0) > 3.0


def test_zone_counts_follow_the_inch_edge():
    """A, B, C and D divide on the same 4.25 / 5.50 in pitches."""
    expected = {
        'A': (2, 2),   # 8.5 and 11
        'B': (4, 2),   # 17 and 11
        'C': (4, 4),   # 22 and 17
        'D': (8, 4),   # 34 and 22
    }
    for name, (nx, ny) in expected.items():
        sheet = getattr(Sheet, name)()
        assert zone_grid(sheet.width_mm)[0] == nx, name
        assert zone_grid(sheet.height_mm)[0] == ny, name
        assert isinstance(format_for(sheet), SheetFormat)


def test_a_custom_template_replaces_the_default(tmp_path):
    """A company's SheetFormat is what the sheet draws."""
    custom = SheetFormat(
        margin_mm=20.0,
        zone_count_x=6,
        zone_count_y=4,
        linear_unit='IN',
        decimal_places=(('.XXX', 0.05),),
        angle_tolerance_deg=1.0,
        include_drawing_default=False,
        note_capital_mm=3.5,
    )
    drawing = Drawing(
        sheet=Sheet.B(sheet_format=custom),
        metadata=DrawingMetadata(
            title='Custom',
            drawing_number='CO-1',
            author='A. Person',
            date=date(2026, 9, 26),
        ),
    )
    out = tmp_path / 'custom.svg'
    render_sheet_svg(drawing, out)
    svg = out.read_text(encoding='utf-8')
    assert 'DIMENSIONS ARE IN IN' in svg
    assert 'DIMENSIONS ARE IN MM' not in svg
    assert '.XXX ±0.05' in svg
    assert 'ANGLES ±1°' in svg
    assert 'DRAWING DEFAULT' not in svg
    texts, _strokes, _polygons = _ink(svg)
    numbers = sorted({
        t['text'] for t in texts
        if t['role'] == 'note' and t['text'].isdigit()
    })
    letters = sorted({
        t['text'] for t in texts
        if t['role'] == 'note' and t['text'].isalpha() and len(t['text']) == 1
    })
    assert numbers == ['1', '2', '3', '4', '5', '6']
    assert letters == ['A', 'B', 'C', 'D']
    tx, ty = title_block_origin(drawing.sheet)
    assert tx == pytest.approx(431.8 - 190.0 - 20.0)
    assert ty == pytest.approx(20.0)
    assert f'translate({tx:g}' in svg or 'translate(221.8' in svg

    # None is the ASME default again.
    plain = Drawing(
        sheet=Sheet.B(),
        metadata=drawing.metadata,
    )
    render_sheet_svg(plain, tmp_path / 'plain.svg')
    plain_svg = (tmp_path / 'plain.svg').read_text(encoding='utf-8')
    assert 'DIMENSIONS ARE IN MM' in plain_svg
    assert 'DIMENSIONS ARE IN IN' not in plain_svg


def test_third_angle_puts_the_circles_on_the_right():
    drawing = Drawing(
        sheet=Sheet.B(),
        metadata=DrawingMetadata(
            title='Symbol', drawing_number='S', date=date(2026, 9, 26)),
    )
    ink, _fmt = sheet_format_geometry(drawing)
    # Three closed shapes: trapezoid and two circles. The circles are
    # the ones with more than four vertices.
    rings = [pts for pts, _w, _c in ink.polys if len(pts) > 4]
    trap = [pts for pts, _w, _c in ink.polys if len(pts) == 4]
    assert len(rings) == 2 and len(trap) == 1
    ring_x = min(p[0] for pts in rings for p in pts)
    trap_x = max(p[0] for p in trap[0])
    assert ring_x > trap_x

    flipped = Drawing(
        sheet=Sheet.B(projection='first_angle'),
        metadata=drawing.metadata,
    )
    ink_f, _fmt = sheet_format_geometry(flipped)
    rings_f = [pts for pts, _w, _c in ink_f.polys if len(pts) > 4]
    trap_f = next(pts for pts, _w, _c in ink_f.polys if len(pts) == 4)
    assert max(p[0] for pts in rings_f for p in pts) < min(
        p[0] for p in trap_f)


def test_b_sheet_pdf_mediabox_is_exactly_11_by_17(tmp_path):
    """True 1:1 B. 17×72 by 11×72 points, no fit-to-page scale."""
    pytest.importorskip('reportlab')
    drawing = load_drawing(
        Path(__file__).parent.parent / 'drawings' / 'coffee_mug.kendraw')
    assert drawing.sheet.width_mm == pytest.approx(17 * INCH)
    assert drawing.sheet.height_mm == pytest.approx(11 * INCH)
    # Views need pythonocc. The page size is chosen before they draw.
    drawing.views.clear()
    drawing.annotations.clear()
    from kenforma.drawing.backend.pdf import PDFBackend
    out = PDFBackend().render(drawing, tmp_path / 'coffee_mug.pdf')
    raw = out.read_bytes()
    boxes = re.findall(rb'/MediaBox\s*\[\s*([^\]]+)\]', raw)
    assert boxes, raw[:200]
    nums = [float(n) for n in boxes[0].split()]
    assert nums[0] == pytest.approx(0, abs=0.2)
    assert nums[1] == pytest.approx(0, abs=0.2)
    assert nums[2] == pytest.approx(17 * 72, abs=0.2)
    assert nums[3] == pytest.approx(11 * 72, abs=0.2)
    # The content transform is mm→pt, not a scale that fits another page.
    assert b'/Fit' not in raw.split(b'endobj', 1)[0]


def test_every_sheet_meets_the_measurable_rules(tmp_path):
    paths = _sheet_paths()
    assert paths
    rows = {}
    for path in paths:
        drawing = load_drawing(path)
        svg_path = tmp_path / f'{path.stem}.svg'
        render_sheet_svg(drawing, svg_path)
        rows[path.stem] = sheet_failures(
            drawing, svg_path.read_text(encoding='utf-8'))

    for stem in MUST_BE_CLEAN:
        assert stem in rows, stem
        assert stem not in CONFORMANCE_ALLOWLIST
        assert rows[stem] == [], rows[stem]

    for stem, failures in sorted(rows.items()):
        allowed = tuple(CONFORMANCE_ALLOWLIST.get(stem, ()))
        unexpected = [item for item in failures if item not in allowed]
        stale = [item for item in allowed if item not in failures]
        assert unexpected == [], f'{stem}: {unexpected}'
        assert stale == [], f'{stem}: allowlist stale {stale}'
