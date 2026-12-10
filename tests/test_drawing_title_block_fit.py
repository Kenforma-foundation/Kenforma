"""Title-block text stays inside its cell.

One placement, four backends. A value that fits is drawn at
``max(nominal, floor)``. One that does not shrinks toward that
field's floor. Title, customer, author and material may then wrap
onto a second line, then keep what still fits and log a warning.
Identifier fields shrink only to the floor; if they still do not
fit, ``check()`` names the field and the text is drawn unwrapped.

The rectangle below is the ink of the text that was actually drawn.
Width is the DejaVu advance table at the em written into the file.
The right edge of the cell in these tests is the inset rectangle
(``cell_right - TITLE_BLOCK_RIGHT_INSET_MM``), with a rounding
epsilon only. DXF group 40 is the placed capital height (the em on
the revision row). These tests do not treat ``txt`` advance as the
DejaVu width.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from html import unescape
from pathlib import Path

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.backend.svg import TITLE_BLOCK_MARGIN_MM
from kenforma.drawing.backend._styles import CAPITAL_HEIGHT_PER_EM
from kenforma.drawing.layout.title_block import (
    NOTES_ELLIPSIS,
    TITLE_BLOCK_HEIGHT_MM,
    TITLE_BLOCK_LABELS,
    TITLE_BLOCK_WIDTH_MM,
    title_block_size_is_capital_height,
    title_block_spec,
)
from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR as _FCF

# The fit lives on this branch. ``main`` still letters every value at
# its nominal size, and the per-sheet test below is written so it
# collects there and fails on the overflow.
try:
    from kenforma.drawing.layout.title_block import (
        TITLE_BLOCK_MIN_LETTER_MM,
        title_block_cell_rect,
        title_block_drawn_em,
        title_block_ink_right,
        title_block_letter_floor_mm,
        title_block_placed_runs,
        title_block_text_extent_at_em,
        title_block_text_width_mm,
    )
except ImportError:  # pragma: no cover - main, before this fit
    TITLE_BLOCK_MIN_LETTER_MM = None
    title_block_cell_rect = None
    title_block_drawn_em = None
    title_block_ink_right = None
    title_block_letter_floor_mm = None
    title_block_placed_runs = None
    title_block_text_extent_at_em = None
    title_block_text_width_mm = None

_EPS_MM = 0.05

_GROUP = re.compile(
    r'<g transform="translate\((-?[\d.]+), *(-?[\d.]+)\) '
    r'scale\(1, *-1\)">(.*?)</g>',
    re.DOTALL,
)
_TEXT = re.compile(
    r'<text x="(-?[\d.]+)" y="(-?[\d.]+)" font-size="([\d.]+)"'
    r'([^>]*)>(.*?)</text>',
    re.DOTALL,
)
_TEX_NODE = re.compile(
    r'\\fontsize\{([0-9.]+)mm\}.*?at \(([0-9.-]+),([0-9.-]+)\) \{([^}]*)\}',
)


def _extent_inside(extent, cell) -> bool:
    """The drawn rectangle lies inside the inset rectangle.

    The right edge is ``cell_right`` minus the named right inset.
    ``_EPS_MM`` is rounding slack for a rendered coordinate. The fit
    itself has no epsilon.
    """
    x0, y0, x1, y1 = extent
    c0, d0, c1, d1 = cell
    right = c1 if title_block_ink_right is None else title_block_ink_right(c1)
    return (
        x0 >= c0 - _EPS_MM
        and y0 >= d0 - _EPS_MM
        and x1 <= right + _EPS_MM
        and y1 <= d1 + _EPS_MM
    )


def _drawing(title, **metadata):
    fields = dict(
        title=title,
        drawing_number='T-001',
        author='A. Duggleby',
        date=date(2026, 9, 26),
        customer='HELIX CO',
    )
    fields.update(metadata)
    return Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(**fields))


def _title_cell(drawing):
    width, height, dividers, labels = title_block_spec(drawing.sheet)
    row = next(row for row in labels if row[2] == 'title')
    return title_block_cell_rect(row[0], row[1], dividers, width, height)


def _title_budget(drawing):
    cell = _title_cell(drawing)
    x = next(row[0] for row in title_block_spec(drawing.sheet)[3]
             if row[2] == 'title')
    if title_block_ink_right is None:
        return cell[2] - x
    return title_block_ink_right(cell[2]) - x


def _runs(drawing, key='title'):
    return tuple(
        run for run in title_block_placed_runs(drawing, backend_name='svg')
        if run.key == key
    )


class _SpyCanvas:
    def __init__(self):
        self._font = None
        self.strings = []

    def saveState(self):
        pass

    def restoreState(self):
        pass

    def translate(self, x, y):
        pass

    def scale(self, *args):
        pass

    def setLineWidth(self, w):
        pass

    def setStrokeColorRGB(self, *args):
        pass

    def setFillColorRGB(self, *args):
        pass

    def setFont(self, _name, size):
        self._font = size

    def rect(self, *args, **kwargs):
        pass

    def line(self, *args):
        pass

    def drawString(self, x, y, text):
        self.strings.append((x, y, text, self._font))


def _title_block_svg(svg):
    """The title-block fragment, in the block's own coordinates.

    The sheet's outer ``scale(1, -1)`` group wraps the block. Reading
    text against that origin puts CUSTOMER at the top of the sheet,
    which is not the cell it was drawn in.
    """
    marker = '<g class="title-block-wrapper"'
    start = svg.find(marker)
    return svg[start:] if start >= 0 else svg


def _svg_groups(svg):
    """``(origin_x, origin_baseline, [(x, baseline, em, text), ...])``.

    One lettering group is one cell: the caption and its value share
    the group's translate, and a wrapped second line is inserted in
    that same group. The cell is the group's origin, not wherever a
    wrapped baseline ended up.
    """
    groups = []
    for gx, gy, body in _GROUP.findall(_title_block_svg(svg)):
        gx, gy = float(gx), float(gy)
        rows = []
        for tx, ty, font, attrs, raw in _TEXT.findall(body):
            text = unescape(raw)
            if not text:
                continue
            rows.append((
                gx + float(tx),
                gy - float(ty),
                float(font),
                text,
                'font-weight="bold"' in attrs,
            ))
        if rows:
            groups.append((gx, gy, rows))
    return groups


def _svg_texts(svg):
    found = []
    for _gx, _gy, rows in _svg_groups(svg):
        found.extend(rows)
    return found


def _cell_of(x, baseline, dividers, width, height):
    """Divider rectangle containing ``(x, baseline)``.

    The same probe ``title_block_cell_rect`` uses, inlined so this
    file still collects on a tree that has no fit helper. When that
    helper is present the two answers are the same rectangle.
    """
    if title_block_cell_rect is not None:
        return title_block_cell_rect(x, baseline, dividers, width, height)
    probe_x = x + 1e-6
    probe_y = baseline
    xs = [0.0, float(width)]
    ys = [0.0, float(height)]
    for (x0, y0), (x1, y1) in dividers:
        if abs(x0 - x1) < 1e-9:
            lo, hi = (y0, y1) if y0 <= y1 else (y1, y0)
            if lo < probe_y < hi:
                xs.append(x0)
        elif abs(y0 - y1) < 1e-9:
            lo, hi = (x0, x1) if x0 <= x1 else (x1, x0)
            if lo < probe_x < hi:
                ys.append(y0)
    left = max(value for value in xs if value <= probe_x)
    right = min(value for value in xs if value >= probe_x)
    bottom = max(value for value in ys if value <= probe_y)
    top = min(value for value in ys if value >= probe_y)
    return (left, bottom, right, top)


def _capital_of(x, baseline):
    """Whether this glyph's row stores a capital height.

    A wrapped line is not in the label table. It belongs to the
    nearest row at the same x, which is the row whose cell it was
    wrapped inside.
    """
    best = None
    best_d = 1e9
    for lx, ly, key, _size, _bold, literal in TITLE_BLOCK_LABELS:
        if abs(lx - x) > 0.2:
            continue
        distance = abs(ly - baseline)
        if distance < best_d:
            best_d = distance
            best = (key, literal)
    if best is None:
        return True
    return title_block_size_is_capital_height(*best)


def _ink_extent(x, baseline, text, em, capital, bold=False):
    """The rectangle the shared DejaVu rule charges this drawn em."""
    if title_block_text_extent_at_em is not None:
        return title_block_text_extent_at_em(
            x, baseline, text, em, capital=capital, bold=bold)
    em = float(em)
    width = len(text) * em * _FCF
    cap = em * CAPITAL_HEIGHT_PER_EM if capital else 0.72 * em
    return (x, baseline - 0.21 * em, x + width, baseline + cap)


def _pdf_texts(drawing):
    from kenforma.drawing.backend import get_backend

    backend = get_backend('pdf')
    spy = _SpyCanvas()
    backend._canvas = spy
    backend._sheet_width_mm = drawing.sheet.width_mm
    backend._sheet_height_mm = drawing.sheet.height_mm
    backend.render_title_block(drawing)
    return [(x, y, font, text) for x, y, text, font in spy.strings]


def _latex_texts(drawing, tmp_path):
    from kenforma.drawing.backend import get_backend

    out = tmp_path / 'sheet.tex'
    get_backend('latex').render(drawing, out)
    found = []
    for font, x, y, text in _TEX_NODE.findall(out.read_text(encoding='utf-8')):
        fx, fy = float(x), float(y)
        if (0.0 <= fx <= TITLE_BLOCK_WIDTH_MM + 1.0
                and 0.0 <= fy <= TITLE_BLOCK_HEIGHT_MM + 1.0):
            found.append((fx, fy, float(font), text))
    return found


def _dxf_texts(drawing, tmp_path):
    ezdxf = pytest.importorskip('ezdxf')
    from kenforma.drawing.backend import get_backend

    out = tmp_path / 'sheet.dxf'
    get_backend('dxf').render(drawing, out)
    tx = (drawing.sheet.width_mm - TITLE_BLOCK_WIDTH_MM
          - TITLE_BLOCK_MARGIN_MM)
    ty = TITLE_BLOCK_MARGIN_MM
    found = []
    for entity in ezdxf.readfile(out).modelspace().query('TEXT'):
        x, y, *_rest = entity.dxf.insert
        found.append((
            x - tx,
            y - ty,
            title_block_drawn_em(entity.dxf.height, capital=True),
            entity.dxf.text,
        ))
    return found


def _matching(drawn, texts):
    """The drawn rows whose text is one of ``texts``, in text order."""
    out = []
    for text in texts:
        hits = [row for row in drawn if row[3] == text]
        assert hits, f'{text!r} was not drawn; got {[row[3] for row in drawn]!r}'
        out.append(hits[0])
    return out


def _assert_backends_inside(drawing, tmp_path, cell):
    """Every backend's title lines, measured, lie inside ``cell``."""
    runs = _runs(drawing)
    assert runs, 'the title was not placed'
    texts = [run.text for run in runs]
    capital = runs[0].capital
    bold = runs[0].bold

    svg = drawing.export(tmp_path / 'sheet.svg', backend='svg').read_text(
        encoding='utf-8')
    measured = {
        'svg': _matching(_svg_texts(svg), texts),
        'pdf': _matching(_pdf_texts(drawing), texts),
        'latex': _matching(_latex_texts(drawing, tmp_path), texts),
    }
    extents = {}
    for name, rows in measured.items():
        extents[name] = []
        for x, baseline, em, text, *rest in rows:
            row_bold = rest[0] if rest else bold
            extent = title_block_text_extent_at_em(
                x, baseline, text, em, capital=capital, bold=row_bold)
            assert _extent_inside(extent, cell), (
                f'{name} drew {text!r} at extent {extent}, '
                f'outside the inset of cell {cell}')
            extents[name].append(extent)
    first = extents['svg']
    for name, rows in extents.items():
        assert len(rows) == len(first)
        for got, want in zip(rows, first):
            assert got == pytest.approx(want, abs=_EPS_MM), (
                f'{name} extent {got} does not match svg {want}')
    # DXF group 40 is the capital height in the default txt style.
    # The placement (text, position, group 40) is the shared run.
    # txt's advance is not the DejaVu width.
    for (x, baseline, em, text), run in zip(
            _matching(_dxf_texts(drawing, tmp_path), texts), runs):
        assert text == run.text
        assert x == pytest.approx(run.x, abs=_EPS_MM)
        assert baseline == pytest.approx(run.baseline, abs=_EPS_MM)
        assert em == pytest.approx(
            title_block_drawn_em(run.size_mm, capital=True), abs=_EPS_MM)
    return runs


@pytest.mark.skipif(
    title_block_placed_runs is None,
    reason='title-block fit is not in this tree',
)
class TestTitleBlockFitRules:
    """One test per step. Each one measures the drawn rectangle."""

    def test_a_short_title_fits_as_is(self, tmp_path):
        drawing = _drawing('Bracket')
        budget = _title_budget(drawing)
        text = 'Bracket'
        assert title_block_text_width_mm(
            text, 5.0, capital=True, bold=True) <= budget
        runs = _assert_backends_inside(drawing, tmp_path, _title_cell(drawing))
        assert len(runs) == 1
        assert runs[0].size_mm == pytest.approx(runs[0].nominal_size_mm)
        assert runs[0].baseline == pytest.approx(runs[0].nominal_baseline)
        assert runs[0].truncated is False

    def test_a_long_title_shrinks_and_stays_inside(self, tmp_path):
        # 16 bold N at 5 mm is wider than the inset budget. At the
        # 3 mm title floor it is one line, so the field shrinks.
        text = 'N' * 16
        drawing = _drawing(text)
        budget = _title_budget(drawing)
        nominal = title_block_text_width_mm(
            text, 5.0, capital=True, bold=True)
        floor_width = title_block_text_width_mm(
            text, TITLE_BLOCK_MIN_LETTER_MM, capital=True, bold=True)
        assert nominal > budget
        assert floor_width <= budget
        runs = _assert_backends_inside(drawing, tmp_path, _title_cell(drawing))
        assert len(runs) == 1
        floor = title_block_letter_floor_mm(drawing.sheet, 'title')
        assert runs[0].nominal_size_mm > runs[0].size_mm >= floor
        assert floor == 3.0
        assert runs[0].baseline == pytest.approx(runs[0].nominal_baseline)
        assert runs[0].truncated is False

    def test_a_title_that_cannot_shrink_wraps_inside_a_tall_cell(self):
        """Two lines, when the cell is tall enough to hold them.

        The real title row is 14 mm with a 5 mm caption. Two lines at
        the 3 mm title floor do not fit under that caption, so a long
        title on a shipped sheet ellipsises (the next test). This one
        calls the shared placement on a cell that does have the room.
        """
        from kenforma.drawing.layout.title_block import _fit_field

        text = 'alpha beta gamma delta epsilon zeta eta theta'
        item = {
            'text': text,
            'x': 4.0,
            'y': 40.0,
            'size': 5.0,
            'capital': True,
            'bold': True,
            'cell': (0.0, 0.0, 70.0, 80.0),
            'key': 'title',
            'name': 'title',
            'grey': False,
        }
        floor = 3.0
        budget = title_block_ink_right(item['cell'][2]) - item['x']
        assert title_block_text_width_mm(
            text, floor, capital=True, bold=True) > budget
        runs = _fit_field(item, [], floor)
        assert len(runs) == 2
        assert all(run.size_mm == pytest.approx(floor) for run in runs)
        assert all(run.truncated is False for run in runs)
        assert runs[0].baseline != pytest.approx(runs[1].baseline)
        assert ' '.join(run.text for run in runs) == text

    def test_a_real_title_row_ellipsises_when_two_lines_do_not_fit(
            self, tmp_path, caplog):
        """N2: the 14 mm title row cannot hold two 3 mm lines."""
        text = 'word ' * 16
        text = text.strip()
        drawing = _drawing(text)
        budget = _title_budget(drawing)
        floor = title_block_letter_floor_mm(drawing.sheet, 'title')
        assert title_block_text_width_mm(
            text, floor, capital=True, bold=True) > budget
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            runs = _assert_backends_inside(
                drawing, tmp_path, _title_cell(drawing))
        assert len(runs) == 1
        assert runs[0].size_mm == pytest.approx(floor)
        assert runs[0].truncated is True
        assert NOTES_ELLIPSIS in runs[0].text
        assert any(
            'title' in record.getMessage() and 'truncated' in record.getMessage()
            for record in caplog.records)

    def test_a_title_that_cannot_wrap_truncates_and_warns(self, tmp_path, caplog):
        text = 'N' * 120
        drawing = _drawing(text)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            runs = _assert_backends_inside(
                drawing, tmp_path, _title_cell(drawing))
        assert runs
        assert any(run.truncated for run in runs)
        assert any(NOTES_ELLIPSIS in run.text for run in runs)
        messages = [record.getMessage() for record in caplog.records]
        assert any(
            'title' in message and 'truncated' in message
            for message in messages), messages


def _assigned(source, name):
    assignment = re.compile(
        rf"{name}\s*=\s*\(?\s*((?:(?:'[^']*'|\"[^\"]*\")\s*)+)"
    )
    literal = re.compile(r"'([^']*)'|\"([^\"]*)\"")
    match = assignment.search(source)
    if match is None:
        return None
    return ''.join(single or double
                   for single, double in literal.findall(match.group(1)))


def _golden_sheet_paths():
    """The files ``rg --files | rg 'golden|kendraw'`` lists."""
    root = Path(__file__).resolve().parents[1]
    found = []
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix().lower()
        if 'golden' in relative or 'kendraw' in path.name.lower():
            found.append(path)
    return tuple(sorted(found))


def _drawing_from_golden(path):
    from kenforma.drawing.annotation import (
        Characteristic, FeatureControlFrame, ToleranceZone,
    )

    source = path.read_text(encoding='utf-8')
    size = re.search(r'sheet\s*=\s*Sheet\.([A-E]|A[0-4])\(', source)
    factory = getattr(Sheet, size.group(1) if size else 'B')
    scale = re.search(r"scale\s*=\s*'([^']+)'", source)
    sheet = factory(scale=scale.group(1) if scale else '1:1')
    dated = re.search(
        r'date\s*=\s*date\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)', source)
    fields = dict(
        title=_assigned(source, 'title'),
        drawing_number=_assigned(source, 'drawing_number'),
        author=_assigned(source, 'author'),
        notes=_assigned(source, 'notes') or '',
    )
    if dated:
        fields['date'] = date(
            int(dated.group(1)), int(dated.group(2)), int(dated.group(3)))
    customer = _assigned(source, 'customer')
    if customer is not None:
        fields['customer'] = customer
    drawing = Drawing(sheet=sheet, metadata=DrawingMetadata(**fields))
    drawing.source_path = path
    revised = re.search(r"\.revise\(\s*'([^']+)'", source)
    if revised:
        drawing.revise(revised.group(1), 'golden')
    if re.search(
            r'\b(?:FeatureControlFrame|CompositeFrame|'
            r'DatumFeatureSymbol|DatumTarget)\s*\(',
            source):
        drawing.annotations.append(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            pos=(10.0, 10.0),
        ))
    return drawing


def test_every_golden_sheet_title_block_text_stays_in_its_cell(tmp_path):
    """Every shipped sheet, not the unit fixture.

    The rectangle is read off the SVG the backend wrote: font-size,
    baseline, bold, and the characters between the tags. Width is the
    DejaVu advance at that em. The right edge is the inset, not the
    rule centreline. A shrink that is skipped leaves those glyphs at
    the nominal em, and the rectangle crosses the inset.
    """
    paths = _golden_sheet_paths()
    assert len(paths) >= 10, paths
    assert any(path.name == 'bracket.kendraw' for path in paths)
    assert any(path.name == 'first_hour.kendraw' for path in paths)

    overflows = []
    for path in paths:
        if path.suffix != '.kendraw':
            overflows.append(f'{path}: not a sheet this test can place')
            continue
        drawing = _drawing_from_golden(path)
        svg_path = tmp_path / f'{path.stem}.svg'
        svg = drawing.export(svg_path, backend='svg').read_text(
            encoding='utf-8')
        width, height, dividers, _labels = title_block_spec(drawing.sheet)
        for origin_x, origin_y, rows in _svg_groups(svg):
            cell = _cell_of(origin_x, origin_y, dividers, width, height)
            for x, baseline, em, text, bold in rows:
                extent = _ink_extent(
                    x, baseline, text, em, _capital_of(x, baseline), bold)
                if not _extent_inside(extent, cell):
                    overflows.append(
                        f'{path.name} text={text!r} '
                        f'extent={tuple(round(v, 2) for v in extent)} '
                        f'cell={tuple(round(v, 2) for v in cell)}')
    assert not overflows, (
        'title-block text crosses its inset:\n'
        + '\n'.join(overflows))


def _pdf_ink_width(text, em, bold):
    """reportlab's advance for the font the PDF backend registered."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from kenforma.drawing.annotation._pdf_helpers import (
        _BOLD_FONT_NAME,
        _FONT_NAME,
    )

    font = _BOLD_FONT_NAME if bold else _FONT_NAME
    assert font.startswith('DejaVu'), font
    return stringWidth(text, font, em)


def _run_on_backends(drawing, key, tmp_path):
    """``(run, {backend: written size})`` for one field.

    SVG, PDF and LaTeX write the em. DXF group 40 writes the placed
    ``size_mm`` when the row stores a capital, and the em when it
    does not. The sheet standard is the same placement on all four.
    """
    from kenforma.drawing.backend._styles import fmt

    runs = [
        run for run in title_block_placed_runs(drawing, backend_name='svg')
        if run.key == key
    ]
    assert len(runs) == 1, runs
    run = runs[0]
    em = title_block_drawn_em(run.size_mm, capital=run.capital)
    svg = drawing.export(tmp_path / f'{key}.svg', backend='svg').read_text(
        encoding='utf-8')
    assert re.search(
        rf'font-size="{re.escape(fmt(em))}"[^>]*>{re.escape(run.text)}</text>',
        svg), run.text
    pdf_hit = [row for row in _pdf_texts(drawing) if row[3] == run.text]
    assert pdf_hit, run.text
    assert pdf_hit[0][2] == pytest.approx(em)
    latex_hit = [
        row for row in _latex_texts(drawing, tmp_path) if row[3] == run.text]
    assert latex_hit, run.text
    latex_em = [row for row in latex_hit if row[2] == pytest.approx(em)]
    assert latex_em, (em, latex_hit)
    dxf_hit = [row for row in _dxf_texts(drawing, tmp_path) if row[3] == run.text]
    assert dxf_hit, run.text
    # ``_dxf_texts`` converts group 40 through ``title_block_drawn_em``
    # with ``capital=True``. For a capital-height row that is the em.
    # For the revision row group 40 is already the em, and this helper
    # is not used on that row. Sheet-format text can repeat the same
    # string at the note em; the placed row is the matching size.
    assert run.capital
    dxf_em = [row for row in dxf_hit if row[2] == pytest.approx(em)]
    assert dxf_em, (em, dxf_hit)
    return run


def test_real_ink_on_every_sheet_stays_inside_the_inset(tmp_path):
    """PDF ink, measured by reportlab, on all ten sheets.

    ``stringWidth`` uses the font name and the em the PDF backend
    passes to ``setFont``. The limit is the inset, not the rule.
    """
    paths = [path for path in _golden_sheet_paths() if path.suffix == '.kendraw']
    assert len(paths) >= 10
    overflows = []
    for path in paths:
        drawing = _drawing_from_golden(path)
        drawing.export(tmp_path / f'{path.stem}.pdf', backend='pdf')
        for run in title_block_placed_runs(drawing, backend_name='pdf'):
            em = title_block_drawn_em(run.size_mm, capital=run.capital)
            width = _pdf_ink_width(run.text, em, run.bold)
            xmax = run.x + width
            limit = title_block_ink_right(run.cell[2])
            if xmax > limit + _EPS_MM:
                overflows.append(
                    f'{path.name} {run.key} xmax={xmax:.2f} '
                    f'limit={limit:.2f} text={run.text!r}')
    assert not overflows, '\n'.join(overflows)


def test_the_old_width_estimate_fails_real_ink(monkeypatch):
    """The 0.6-em estimate lets real DejaVu ink cross the inset.

    Reverting the shared width to ``len * em * 0.6`` and measuring
    the placed text with reportlab must fail at least the first-hour
    drawing number and the gusset title.
    """
    import kenforma.drawing.layout.title_block as title_block

    def _estimate(text, size_mm, *, capital, bold=False):
        em = title_block_drawn_em(size_mm, capital=capital)
        return len(str(text)) * em * _FCF

    monkeypatch.setattr(title_block, 'title_block_text_width_mm', _estimate)
    wanted = {
        'first_hour.kendraw': 'drawing_number',
        'gusset_weldment.kendraw': 'title',
    }
    seen = set()
    for path in _golden_sheet_paths():
        if path.name not in wanted:
            continue
        drawing = _drawing_from_golden(path)
        key = wanted[path.name]
        run = next(
            run for run in title_block_placed_runs(
                drawing, backend_name='pdf')
            if run.key == key)
        em = title_block_drawn_em(run.size_mm, capital=run.capital)
        xmax = run.x + _pdf_ink_width(run.text, em, run.bold)
        limit = title_block_ink_right(run.cell[2])
        assert xmax > limit + _EPS_MM, (
            f'{path.name} {key} xmax={xmax:.2f} limit={limit:.2f} '
            f'size={run.size_mm:.3f} text={run.text!r}')
        seen.add(path.name)
    assert seen == set(wanted)


def test_notes_lines_keep_the_nominal_size():
    """N1: a note line is not shrunk on its own."""
    from kenforma.drawing.layout.title_block import _fit_field

    item = {
        'text': 'N' * 80,
        'x': 4.0,
        'y': 16.0,
        'size': 5.0,
        'capital': True,
        'bold': False,
        'cell': (0.0, 0.0, 190.0, 30.0),
        'key': 'notes_1',
        'name': 'notes_1',
        'grey': False,
    }
    runs = _fit_field(item, [], 2.5)
    assert len(runs) == 1
    assert runs[0].text == item['text']
    assert runs[0].size_mm == pytest.approx(item['size'])
    assert runs[0].truncated is False
    for path in _golden_sheet_paths():
        if path.suffix != '.kendraw':
            continue
        drawing = _drawing_from_golden(path)
        for run in title_block_placed_runs(drawing, backend_name='svg'):
            if run.key in ('notes_1', 'notes_2', 'notes_3'):
                assert run.size_mm == pytest.approx(run.nominal_size_mm), (
                    path.name, run.key, run.size_mm)


def test_an_identifier_that_cannot_fit_is_drawn_unwrapped(tmp_path):
    """B2: no wrap, no ellipsis, ``check()`` names the field."""
    from kenforma.drawing.commands import check

    number = 'C' * 22
    drawing = _drawing('Bracket', drawing_number=number)
    runs = _runs(drawing, 'drawing_number')
    assert len(runs) == 1
    assert runs[0].text == number
    assert NOTES_ELLIPSIS not in runs[0].text
    assert runs[0].overflow is True
    assert runs[0].truncated is False
    floor = title_block_letter_floor_mm(drawing.sheet, 'drawing_number')
    assert floor == 3.0
    assert runs[0].size_mm == pytest.approx(floor)
    findings = [(item.kind, item.item) for item in check(drawing)]
    assert ('title_block_identifier', 'drawing_number') in findings
    _run_on_backends(drawing, 'drawing_number', tmp_path)


def test_a_budget_narrower_than_the_ellipsis_warns(caplog):
    """S2: the fallthrough draws the whole string and warns."""
    from kenforma.drawing.layout.title_block import _fit_field

    item = {
        'text': 'Bracket',
        'x': 4.0,
        'y': 62.0,
        'size': 5.0,
        'capital': True,
        'bold': True,
        'cell': (0.0, 56.0, 9.0, 70.0),
        'key': 'title',
        'name': 'title',
        'grey': False,
    }
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        runs = _fit_field(item, [], 3.0)
    assert len(runs) == 1
    assert runs[0].text == 'Bracket'
    assert runs[0].truncated is False
    assert runs[0].size_mm == pytest.approx(5.0)
    assert any(
        'title' in record.getMessage() and 'unwrapped' in record.getMessage()
        for record in caplog.records)


def test_a_custom_template_with_no_matching_node_is_reported(tmp_path, caplog):
    """S1: SVG logs a run whose nominal point is not in the template."""
    template = tmp_path / 'custom.svg'
    template.write_text(
        '<g class="title-block">\n'
        '  <g transform="translate(1, 1) scale(1, -1)">\n'
        '    <text x="0" y="0" font-size="6.84">{{title}}</text>\n'
        '  </g>\n'
        '</g>\n',
        encoding='utf-8',
    )
    drawing = Drawing(
        sheet=Sheet.B(title_block=template),
        metadata=DrawingMetadata(
            title='Bracket',
            drawing_number='T-001',
            author='Ada',
            date=date(2026, 9, 26),
        ),
    )
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        drawing.export(tmp_path / 'sheet.svg', backend='svg')
    messages = [record.getMessage() for record in caplog.records]
    assert any(
        'title' in message and 'no SVG text node' in message
        for message in messages), messages


def test_a_d_size_drawing_number_letters_at_six_millimetres(tmp_path):
    """ASME D/E floor is 6 mm, above the 5 mm nominal."""
    from kenforma.drawing.layout.title_block import title_block_standard

    sheet = Sheet.D()
    assert title_block_standard(sheet) == 'asme'
    assert title_block_letter_floor_mm(sheet, 'drawing_number') == 6.0
    assert title_block_letter_floor_mm(sheet, 'author') == 2.5
    drawing = _drawing('Bracket', drawing_number='T-1', author='Ada')
    drawing.sheet = sheet
    run = _run_on_backends(drawing, 'drawing_number', tmp_path)
    assert run.nominal_size_mm == pytest.approx(5.0)
    assert run.size_mm == pytest.approx(6.0)
    title = _runs(drawing, 'title')
    assert len(title) == 1
    assert title[0].size_mm == pytest.approx(6.0)
    svg = (tmp_path / 'drawing_number.svg').read_text(encoding='utf-8')
    assert 'Third Angle' in svg


def test_a_d_size_draft_marking_does_not_fit_at_six_millimetres():
    """The 6 mm revision floor does not hold the GD&T draft marking.

    ``check()`` names ``revision``. The text is the whole marking,
    one line, with no ellipsis. The 190 mm frame is the A/B/C cell;
    it is not grown again for this D/E case.
    """
    from kenforma.drawing.annotation import (
        Characteristic, FeatureControlFrame, ToleranceZone,
    )
    from kenforma.drawing.commands import check
    from kenforma.drawing.document import DRAFT_GDT_MARKING
    from kenforma.drawing.layout.title_block import REVISION_MARKING_SEPARATOR

    drawing = _drawing('Bracket', drawing_number='T-1', author='Ada')
    drawing.sheet = Sheet.D()
    drawing.annotations.append(FeatureControlFrame(
        characteristic=Characteristic.FLATNESS,
        zone=ToleranceZone(0.05),
        pos=(10.0, 10.0),
    ))
    drawing.revise('A', 'initial')
    runs = _runs(drawing, 'revision')
    assert len(runs) == 1
    assert runs[0].text == (
        f'REV A{REVISION_MARKING_SEPARATOR}{DRAFT_GDT_MARKING}')
    assert NOTES_ELLIPSIS not in runs[0].text
    assert runs[0].size_mm == pytest.approx(6.0)
    assert runs[0].overflow is True
    assert runs[0].truncated is False
    assert ('title_block_identifier', 'revision') in [
        (item.kind, item.item) for item in check(drawing)]
    # The same marking on an ASME B sheet fits the 190 mm frame.
    fitted = _drawing('Bracket', drawing_number='T-1', author='Ada')
    fitted.annotations.append(FeatureControlFrame(
        characteristic=Characteristic.FLATNESS,
        zone=ToleranceZone(0.05),
        pos=(10.0, 10.0),
    ))
    fitted.revise('A', 'initial')
    brevs = [
        run for run in title_block_placed_runs(fitted, backend_name='svg')
        if run.key == 'revision']
    assert len(brevs) == 1
    assert brevs[0].overflow is False
    assert [
        (item.kind, item.item) for item in check(fitted)
        if str(item.kind).startswith('title_block')
    ] == []


def test_an_iso_title_floor_is_three_point_five(tmp_path):
    """ISO drawing number and title floor is 3.5 mm, from the 3098 series."""
    from kenforma.drawing.layout.title_block import title_block_standard

    sheet = Sheet.A4(projection='first_angle')
    assert title_block_standard(sheet) == 'iso'
    assert title_block_letter_floor_mm(sheet, 'title') == 3.5
    assert title_block_letter_floor_mm(sheet, 'drawing_number') == 3.5
    assert title_block_letter_floor_mm(sheet, 'author') == 2.5
    drawing = _drawing('N' * 30, drawing_number='T-1', author='Ada')
    drawing.sheet = sheet
    run = _run_on_backends(drawing, 'title', tmp_path)
    assert run.size_mm == pytest.approx(3.5)
    assert run.nominal_size_mm == pytest.approx(5.0)
    assert NOTES_ELLIPSIS in run.text
    svg = (tmp_path / 'title.svg').read_text(encoding='utf-8')
    assert 'First Angle' in svg


def test_an_a_size_drawing_number_floor_is_three(tmp_path):
    """ASME A/B/C drawing-number floor is 3 mm."""
    from kenforma.drawing.commands import check
    from kenforma.drawing.layout.title_block import title_block_standard

    sheet = Sheet.A()
    assert title_block_standard(sheet) == 'asme'
    assert title_block_letter_floor_mm(sheet, 'drawing_number') == 3.0
    short = _drawing('Bracket', drawing_number='T-1', author='Ada')
    short.sheet = sheet
    run = _run_on_backends(short, 'drawing_number', tmp_path)
    assert run.size_mm == pytest.approx(5.0)
    assert run.nominal_size_mm == pytest.approx(5.0)
    number = 'C' * 22
    long = _drawing('Bracket', drawing_number=number, author='Ada')
    long.sheet = sheet
    placed = _runs(long, 'drawing_number')
    assert len(placed) == 1
    assert placed[0].text == number
    assert placed[0].size_mm == pytest.approx(3.0)
    assert placed[0].overflow is True
    assert ('title_block_identifier', 'drawing_number') in [
        (item.kind, item.item) for item in check(long)]
    svg = (tmp_path / 'drawing_number.svg').read_text(encoding='utf-8')
    assert 'Third Angle' in svg
