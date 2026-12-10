"""
kenforma.drawing.annotation.revision_block
===========================================
The revision history block — D6 item 5, the drawn half.

``kenforma/drawing/revision.py`` holds what a revision *is* and the
Y14.35 letter rules; this draws the table. The split is the same one
``bom.py`` and ``parts_list.py`` make, for the same reason: the letter
rules are a contract worth testing without a sheet, and the table is a
layout worth changing without touching them.

Where it sits, and which way it grows
-------------------------------------
Y14.35 puts the revision block in the **upper right** of the sheet, and
:data:`REVISION_BLOCK_ANCHOR` records that ``pos`` is its **upper-left**
corner rather than the lower-left every other block on the sheet uses.

That inversion is the point rather than an inconsistency. A revision
block gains a row every time the drawing is revised. Anchored at the
top, the header and every row already on the sheet stay exactly where
they were and the new row appears below — so revision C's sheet is
revision B's sheet plus a line, and a diff of the two shows the change
rather than a whole block shifted up by 6 mm. Anchored at the bottom,
every existing row moves.

Rows print in **declaration order**, earliest first, reading downward.
Latest-at-top is also in use in industry; this does not implement it,
and that is a layout choice rather than a standards claim — the same
disclosure ``parts_list.py`` makes about its own row order.

Column text that does not fit is elided rather than allowed to run into
the next column. The width is the title block's DejaVu ``stringWidth``,
so SVG, PDF and TikZ share one measurement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from kenforma.drawing._abc import Annotation
from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES

if TYPE_CHECKING:
    from kenforma.drawing.backend.svg import SVGBackend
    from kenforma.drawing.document import Drawing


#: Which corner of the block ``pos`` names. See the module docstring —
#: it is the top-left so that adding a revision does not move the rows
#: already on the sheet.
REVISION_BLOCK_ANCHOR: str = 'upper-left'

#: Row height, mm. The parts list's, so the two tables on one sheet
#: have the same rhythm.
REVISION_ROW_HEIGHT_MM: float = 6.0

#: Lettering heights, mm. The Y14.2 floor, as everywhere else here.
REVISION_TEXT_HEIGHT_MM: float = 2.5
REVISION_HEADER_HEIGHT_MM: float = 2.5

#: Stroke widths, mm: the outer frame (visible) and the row rules (thin).
REVISION_FRAME_WIDTH_MM: float = CENTRELINE_RULES.visible_width_mm
REVISION_RULE_WIDTH_MM: float = CENTRELINE_RULES.thin_width_mm

#: Text inset from a column's left edge, mm.
REVISION_PADDING_MM: float = 1.5

#: ``(heading, width mm, field)``. ``field`` names the
#: :class:`~kenforma.drawing.revision.Revision` attribute. 120 mm total,
#: two thirds of the title block's 180, which is what fits beside a
#: C-size sheet's right border without crowding the views.
#:
#: DATE is 28 mm. An ISO date at the 3 mm C/D/E capital is about
#: 23.85 mm of DejaVu ink, and a 24 mm column leaves 21 mm usable.
#: DESCRIPTION is 54 mm. REV is 13 mm: bold ``REV`` at that same
#: 3 mm capital is 9.14 mm, and a 12 mm column leaves 9 mm usable,
#: so the heading would elide. BY is 25 mm. The four columns still
#: total 120 mm.
REVISION_COLUMNS: tuple = (
    ('REV',         13.0, 'letter'),
    ('DESCRIPTION', 54.0, 'description'),
    ('DATE',        28.0, 'date'),
    ('BY',          25.0, 'author'),
)


@dataclass(frozen=True)
class RevisionBlockGeometry:
    """A laid-out table in sheet mm.

    Lines and texts and nothing else: every decision is made in
    :func:`compute_revision_block_geometry` and the three emitters draw
    what they are given. The same shape as every other geometry object
    in this package, for the same reason — it is what makes the three
    backends agree by construction rather than by three careful edits.
    """

    lines: tuple = ()      # ((x0, y0), (x1, y1), width_mm)
    texts: tuple = ()      # (x, y, text, height_mm, bold)

    @property
    def bbox(self) -> tuple:
        xs = [c for line in self.lines for c in (line[0][0], line[1][0])]
        ys = [c for line in self.lines for c in (line[0][1], line[1][1])]
        return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


@dataclass
class RevisionBlock(Annotation):
    """The revision history, drawn as a table.

    Parameters
    ----------
    revisions
        A sequence of :class:`~kenforma.drawing.revision.Revision`.
        Normally ``drawing.revisions`` — pass the drawing's own list and
        every ``d.revise(...)`` reaches the sheet without a second step.
    pos
        Sheet-mm **upper-left** corner. See
        :data:`REVISION_BLOCK_ANCHOR` and the module docstring: the top
        is anchored so a new revision adds a row downward instead of
        moving the ones already there.
    columns
        ``(heading, width mm, field)`` triples. Defaults to
        :data:`REVISION_COLUMNS`.
    """

    revisions: object = None
    pos:       tuple = (0.0, 0.0)
    columns:   tuple = field(default=REVISION_COLUMNS)

    def __post_init__(self):
        if self.revisions is None:
            raise ValueError(
                'RevisionBlock needs revisions. Pass the drawing its own '
                'list — RevisionBlock(revisions=d.revisions, pos=...) — so '
                'that a later d.revise(...) reaches the sheet without '
                'rebuilding the block.')
        self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        """False: a revision block carries no tolerance."""
        return False

    def as_text(self, *, ascii_only: bool = False) -> str:
        return f'<revision block, {len(list(self.revisions))} rows>'

    def _geometry(self, drawing):
        return compute_revision_block_geometry(
            self, getattr(drawing, 'sheet', None))

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        _emit_revision_block_svg(backend, self._geometry(drawing))

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        _emit_revision_block_pdf(backend, self._geometry(drawing))

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        _emit_revision_block_latex(backend, self._geometry(drawing))

    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        _emit_revision_block_dxf(backend, self._geometry(drawing))



def _revision_header_height(sheet) -> float:
    """Header capitals, the same height as the values under them.

    On C, D and E that is at least 3 mm, so ``REV`` / ``DESCRIPTION``
    / ``DATE`` / ``BY`` are not smaller than the row and not under
    the 3 mm caption rule.
    """
    return _revision_value_height(sheet)


def _revision_value_height(sheet) -> float:
    """Value capitals in the revision table.

    A and B stay on the 2.5 mm lettering-table floor. C, D and E are
    at least 3 mm (Lead ruling 2026-09-26). ``None`` keeps the
    historical 2.5 mm so a geometry call without a sheet is unchanged.
    """
    if sheet is None:
        return REVISION_TEXT_HEIGHT_MM
    from kenforma.drawing.layout.lead_rulings import (
        lettering_floor_mm,
        sheet_lettering_size,
    )
    height = lettering_floor_mm(sheet, role='value')
    if sheet_lettering_size(sheet) in ('C', 'D', 'E'):
        return max(3.0, height)
    return height


def compute_revision_block_geometry(block: RevisionBlock,
                                    sheet=None,
                                    ) -> RevisionBlockGeometry:
    """Lay the table out in sheet mm. Pure arithmetic, no backend."""
    x0, y_top = block.pos
    columns = tuple(block.columns)
    width = sum(c[1] for c in columns)
    rows = list(block.revisions)
    height = (len(rows) + 1) * REVISION_ROW_HEIGHT_MM
    y0 = y_top - height                     # the anchor is the TOP edge

    lines: list = []
    texts: list = []

    corners = [(x0, y0), (x0 + width, y0),
               (x0 + width, y_top), (x0, y_top)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        lines.append((a, b, REVISION_FRAME_WIDTH_MM))

    # Column rules, skipping the two that are already the frame.
    x = x0
    for _heading, col_width, _field in columns[:-1]:
        x += col_width
        lines.append(((x, y0), (x, y_top), REVISION_RULE_WIDTH_MM))

    # Header first, then the revisions in declaration order, downward.
    for index in range(len(rows) + 1):
        top = y_top - index * REVISION_ROW_HEIGHT_MM
        if index:
            lines.append(((x0, top), (x0 + width, top),
                          REVISION_RULE_WIDTH_MM))

        baseline = top - REVISION_ROW_HEIGHT_MM + 1.8
        cell_x = x0
        for heading, col_width, field_name in columns:
            if index == 0:
                value = heading
                height_mm, bold = _revision_header_height(sheet), True
            else:
                value = _cell_value(rows[index - 1], field_name)
                height_mm, bold = _revision_value_height(sheet), False
            text = _fit(value, col_width, height_mm, bold=bold)
            if text:
                texts.append((cell_x + REVISION_PADDING_MM, baseline,
                              text, height_mm, bold))
            cell_x += col_width

    return RevisionBlockGeometry(lines=tuple(lines), texts=tuple(texts))


def _cell_value(revision, field_name: str) -> str:
    """One cell's text.

    Dates go out ISO. A revision block is read by a shop that may be on
    the other side of an ocean from whoever drew it, and ``03/04/26`` is
    two different days depending on which side that is.
    """
    value = getattr(revision, field_name, None)
    if value is None:
        return ''
    if field_name == 'date':
        return value.isoformat() if hasattr(value, 'isoformat') else str(value)
    return str(value)


def _fit(text: str, column_width: float, height_mm: float,
         *, bold: bool = False) -> str:
    """``text``, elided to the ink that fits the column.

    Measured with the title block's ``title_block_text_width_mm``
    (DejaVu advances), so an ISO date is not cut by a character count.
    """
    from kenforma.drawing.layout.title_block import title_block_text_width_mm

    def _ink_width(text, capital_mm, *, bold=False):
        return title_block_text_width_mm(
            text, capital_mm, capital=True, bold=bold)

    text = '' if text is None else str(text)
    usable = column_width - 2.0 * REVISION_PADDING_MM
    if not text or usable <= 0 or height_mm <= 0:
        return ''
    if _ink_width(text, height_mm, bold=bold) <= usable + 1e-6:
        return text
    ellipsis = '...'
    mark = _ink_width(ellipsis, height_mm, bold=bold)
    if mark > usable + 1e-6:
        return ''
    room = usable - mark
    kept = ''
    for char in text:
        trial = kept + char
        if _ink_width(trial, height_mm, bold=bold) <= room + 1e-6:
            kept = trial
        else:
            break
    kept = kept.rstrip()
    if not kept:
        return ellipsis
    return kept + ellipsis


# ── Emitters ──────────────────────────────────────────────────────────────────

def _emit_revision_block_svg(backend, geom: RevisionBlockGeometry) -> None:
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    backend.emit_line(
        '    <g class="revision-block" stroke="black" fill="none">')
    for (x0, y0), (x1, y1), width in geom.lines:
        backend.emit_line(
            f'      <line x1="{fmt(x0)}" y1="{fmt(y0)}" '
            f'x2="{fmt(x1)}" y2="{fmt(y1)}" stroke-width="{fmt(width)}"/>')
    for x, y, text, height, bold in geom.texts:
        weight = ' font-weight="bold"' if bold else ''
        backend.emit_line(
            f'      <g transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">'
            f'<text x="0" y="0" font-size="{svg_font_size(height)}" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" text-anchor="start" stroke="none" '
            f'fill="black"{weight}>{_xml_escape(text)}</text></g>')
    backend.emit_line('    </g>')


def _emit_revision_block_pdf(backend, geom: RevisionBlockGeometry) -> None:
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_line, pdf_draw_text,
    )

    canvas = backend._canvas
    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    for (x0, y0), (x1, y1), width in geom.lines:
        # pdf_draw_line strokes with the canvas's current settings, so
        # the width is set here rather than passed.
        canvas.setLineWidth(width)
        pdf_draw_line(canvas, (x0, y0), (x1, y1))
    canvas.restoreState()

    # Outside the saved state: pdf_draw_text manages its own.
    for x, y, text, height, bold in geom.texts:
        pdf_draw_text(canvas, x, y, text, size=height, anchor='start',
                      bold=bold)


def _emit_revision_block_latex(backend, geom: RevisionBlockGeometry) -> None:
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_line, tex_draw_text,
    )

    for (x0, y0), (x1, y1), width in geom.lines:
        tex_draw_line(backend, (x0, y0), (x1, y1), width_mm=width)
    for x, y, text, height, bold in geom.texts:
        tex_draw_text(backend, x, y, text, size=height, anchor='start',
                      bold=bold)


def _emit_revision_block_dxf(backend, geom: RevisionBlockGeometry) -> None:
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_line, dxf_draw_text,
    )

    for (x0, y0), (x1, y1), width in geom.lines:
        dxf_draw_line(backend, (x0, y0), (x1, y1), width_mm=width)
    for x, y, text, height, bold in geom.texts:
        dxf_draw_text(backend, x, y, text, size=height, anchor='start',
                      bold=bold)
