"""
kenforma.drawing.annotation.parts_list
=======================================
The parts list: the table a balloon's number points into.

``docs/phase-d6-assembly-drawing-design.md`` §4. ``drawing/bom.py`` does
the roll-up and decides the item numbers; this draws them. Keeping the
two apart is deliberate — the numbering is a contract worth testing
without a sheet, and the table is a layout worth changing without
touching it.

Layout
------
The block sits above the title block by convention, 180 mm wide to match
it, with a header row and one row per item. **Item 1 is at the top and
the list reads downward.** ASME practice for a list that grows in place
is the other way up — items ascend from a header at the bottom, so a new
line can be added without moving anything — and that is a real
convention this does not implement. It is a layout choice here, not a
standards claim: the seat has not checked it against Y14.34 and says so
rather than implying otherwise.

Column text that does not fit is elided rather than allowed to run into
the next column, using the same deterministic character-width estimate
the title block's NOTES cell wraps with. Same reason as there: three
backends have three sets of real font metrics, and a table that fitted
by measurement would be a different table in each.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from kenforma.drawing._abc import Annotation

if TYPE_CHECKING:
    from kenforma.drawing.backend.svg import SVGBackend
    from kenforma.drawing.document import Drawing


#: Total width, mm — the title block's, so the two edges line up when
#: the list sits above it.
PARTS_LIST_WIDTH_MM: float = 180.0

#: Row height, mm. Tall enough for 2.5 mm lettering with air.
PARTS_LIST_ROW_HEIGHT_MM: float = 6.0

#: Lettering height, mm. The Y14.2 floor, as everywhere else here.
PARTS_LIST_TEXT_HEIGHT_MM: float = 2.5

#: Header lettering, mm.
PARTS_LIST_HEADER_HEIGHT_MM: float = 2.5

#: Stroke widths, mm: the outer frame and the row rules.
PARTS_LIST_FRAME_WIDTH_MM: float = 0.5
PARTS_LIST_RULE_WIDTH_MM: float = 0.25

#: Text inset from a column's left edge, mm.
PARTS_LIST_PADDING_MM: float = 1.5

#: ``(heading, width mm, field)``. ``field`` names the :class:`BOMRow`
#: attribute, except ``part`` which falls back to the part's name until
#: the kernel seat lands Andrew's Q3 columns — see ``drawing/bom.py``.
PARTS_LIST_COLUMNS: tuple = (
    ('ITEM',        14.0, 'item'),
    ('QTY',         14.0, 'quantity'),
    ('PART NO.',    46.0, 'part'),
    ('DESCRIPTION', 66.0, 'description'),
    ('MATERIAL',    40.0, 'material'),
)


@dataclass(frozen=True)
class PartsListGeometry:
    """A laid-out table in sheet mm.

    Deliberately just lines and texts: every decision is made here, and
    the three emitters draw what they are given. The same shape as every
    other geometry object in this package, for the same reason.
    """

    lines: tuple = ()      # ((x0, y0), (x1, y1), width_mm)
    texts: tuple = ()      # (x, y, text, height_mm, bold)

    @property
    def bbox(self) -> tuple:
        xs = [c for line in self.lines for c in (line[0][0], line[1][0])]
        ys = [c for line in self.lines for c in (line[0][1], line[1][1])]
        return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


@dataclass
class PartsList(Annotation):
    """The bill of materials, drawn as a table.

    Parameters
    ----------
    bom
        A :class:`kenforma.drawing.bom.BillOfMaterials`.
    pos
        Sheet-mm **lower-left** corner of the block.
    columns
        ``(heading, width mm, field)`` triples. Defaults to
        :data:`PARTS_LIST_COLUMNS`.
    """

    bom:     object = None
    pos:     tuple = (0.0, 0.0)
    columns: tuple = field(default=PARTS_LIST_COLUMNS)

    def __post_init__(self):
        if self.bom is None:
            raise ValueError(
                'PartsList needs a bom. Build one with '
                'kenforma.drawing.bom.bill_of_materials(assembly) — the '
                'item numbers have to come from one place or a balloon '
                'and the list can disagree.')
        self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        """False: a parts list carries no tolerance."""
        return False

    def as_text(self, *, ascii_only: bool = False) -> str:
        return f'<parts list, {len(self.bom.rows)} rows>'

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        _emit_parts_list_svg(backend, compute_parts_list_geometry(self))

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        _emit_parts_list_pdf(backend, compute_parts_list_geometry(self))

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        _emit_parts_list_latex(backend, compute_parts_list_geometry(self))


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        _emit_parts_list_dxf(backend, compute_parts_list_geometry(self))


def compute_parts_list_geometry(parts_list: PartsList) -> PartsListGeometry:
    """Lay the table out in sheet mm. Pure arithmetic, no backend."""
    x0, y0 = parts_list.pos
    columns = tuple(parts_list.columns)
    width = sum(c[1] for c in columns)
    rows = list(parts_list.bom.rows)
    height = (len(rows) + 1) * PARTS_LIST_ROW_HEIGHT_MM

    lines: list = []
    texts: list = []

    # Outer frame.
    corners = [(x0, y0), (x0 + width, y0),
               (x0 + width, y0 + height), (x0, y0 + height)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        lines.append((a, b, PARTS_LIST_FRAME_WIDTH_MM))

    # Column rules, skipping the two that are the frame.
    x = x0
    for heading, col_width, _field in columns[:-1]:
        x += col_width
        lines.append(((x, y0), (x, y0 + height), PARTS_LIST_RULE_WIDTH_MM))

    # Row rules and cell text, top down: the header, then item 1 below it.
    for index in range(len(rows) + 1):
        top = y0 + height - index * PARTS_LIST_ROW_HEIGHT_MM
        if index:
            lines.append(((x0, top), (x0 + width, top),
                          PARTS_LIST_RULE_WIDTH_MM))

        baseline = top - PARTS_LIST_ROW_HEIGHT_MM + 1.8
        cell_x = x0
        for heading, col_width, field_name in columns:
            if index == 0:
                value, height_mm, bold = heading, PARTS_LIST_HEADER_HEIGHT_MM, True
            else:
                value = _cell_value(rows[index - 1], field_name)
                height_mm, bold = PARTS_LIST_TEXT_HEIGHT_MM, False
            text = _fit(value, col_width, height_mm)
            if text:
                texts.append((cell_x + PARTS_LIST_PADDING_MM, baseline,
                              text, height_mm, bold))
            cell_x += col_width

    return PartsListGeometry(lines=tuple(lines), texts=tuple(texts))


def _cell_value(row, field_name: str) -> str:
    """One cell's text.

    ``part`` is the column a vendor reads first, and until the kernel
    seat lands Andrew's Q3 ``Part.part_number`` there is nothing to put
    in it — so it falls back to the part's name rather than printing an
    empty column. The fallback goes away on its own the day the field
    arrives.
    """
    if field_name == 'part':
        return str(getattr(row, 'part_number', None) or row.name)
    value = getattr(row, field_name, None)
    return '' if value is None else str(value)


def _fit(text: str, column_width: float, height_mm: float) -> str:
    """``text``, elided to what the column holds.

    Counted rather than measured, with the same
    ``FCF_CHAR_WIDTH_FACTOR`` the title block's NOTES cell wraps by: an
    estimate, but a deterministic one, so the table is the same table in
    SVG, PDF and TikZ. See ``docs/phase-d5-gdt-design.md`` §11.11 for
    the same argument at more length.
    """
    from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR
    from kenforma.drawing.backend._styles import lettering_em_size

    text = '' if text is None else str(text)
    usable = column_width - 2 * PARTS_LIST_PADDING_MM
    chars = int(usable // (lettering_em_size(height_mm) * FCF_CHAR_WIDTH_FACTOR))
    if chars <= 0:
        return ''
    if len(text) <= chars:
        return text
    if chars <= 3:
        return text[:chars]
    return text[:chars - 3].rstrip() + '...'


# ── Emitters ──────────────────────────────────────────────────────────────────

def _emit_parts_list_svg(backend, geom: PartsListGeometry) -> None:
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    backend.emit_line('    <g class="parts-list" stroke="black" fill="none">')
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


def _emit_parts_list_pdf(backend, geom: PartsListGeometry) -> None:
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


def _emit_parts_list_latex(backend, geom: PartsListGeometry) -> None:
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_line, tex_draw_text,
    )

    for (x0, y0), (x1, y1), width in geom.lines:
        tex_draw_line(backend, (x0, y0), (x1, y1), width_mm=width)
    for x, y, text, height, bold in geom.texts:
        tex_draw_text(backend, x, y, text, size=height, anchor='start',
                      bold=bold)


def _emit_parts_list_dxf(backend, geom: PartsListGeometry) -> None:
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_line, dxf_draw_text,
    )

    for (x0, y0), (x1, y1), width in geom.lines:
        dxf_draw_line(backend, (x0, y0), (x1, y1), width_mm=width)
    for x, y, text, height, bold in geom.texts:
        dxf_draw_text(backend, x, y, text, size=height, anchor='start',
                      bold=bold)
