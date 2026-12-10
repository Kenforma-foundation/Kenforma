"""
kenforma.drawing.layout.sheet_format
=====================================
The sheet format as data: border, zones, centring marks, the revision
block, the general-tolerance block, the sign-off rows, the standard
notes, the projection symbol, and the margin drawing number.

A company swaps the format by putting a :class:`SheetFormat` on
``Sheet.sheet_format``. ``None`` selects the ASME inch default for
that sheet size. SVG, PDF, DXF and LaTeX draw the geometry this
module builds, so they cannot drift.

The zone pitches and the 0.50 in margin are taken from a public
transcription of an ASME Y14.1 zone table, not from the purchased
standard. ``docs/drawing-standards-conformance.md`` says so. The
title block itself stays the existing Y14.1 block; this module only
moves its origin onto the inside of the border.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from kenforma.drawing.layout.lead_rulings import (
    CAPTION_HEIGHT_MM,
    CENTRELINE_RULES,
    LETTERING_TABLE,
    TITLE_BLOCK_PADDING,
    lettering_floor_mm,
)
from kenforma.drawing.layout.title_block import (
    TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM,
    TITLE_BLOCK_HEIGHT_MM,
    TITLE_BLOCK_LABELS,
    TITLE_BLOCK_WIDTH_MM,
)

#: 0.50 in. The secondary zone table this module follows lists that as
#: the minimum format margin for sizes A through F.
DEFAULT_MARGIN_MM: float = 0.50 * 25.4

#: Note and zone lettering. Zone letters and numbers use the lettering
#: table. Title-block values are a separate row of that table.
NOTE_CAPITAL_MM: float = LETTERING_TABLE.zone_mm

_INCH = 25.4
#: Pitches the secondary table uses, in inches. An edge whose length
#: is an integer multiple of one of these is zoned that way.
_ZONE_PITCHES_IN = (4.25, 5.50)


@dataclass(frozen=True)
class SheetFormat:
    """One company's sheet format.

    ``zone_count_x`` / ``zone_count_y`` of ``None`` means "divide the
    sheet the way the ASME inch table divides this edge". A set count
    divides the edge equally, which is how a company overrides the
    grid without rewriting the border code.
    """

    margin_mm: float = DEFAULT_MARGIN_MM
    border_width_mm: float = CENTRELINE_RULES.visible_width_mm
    thin_width_mm: float = CENTRELINE_RULES.thin_width_mm
    note_capital_mm: float = NOTE_CAPITAL_MM
    zone_count_x: int | None = None
    zone_count_y: int | None = None
    linear_unit: str = 'MM'
    #: ``None`` selects the ruled block (ISO 2768-m, or a blank inch
    #: block). A tuple is a document override and is printed as given.
    decimal_places: tuple | None = None
    angle_tolerance_deg: float = 0.5
    include_drawing_default: bool = False
    #: Replaces the whole tolerance block when set, from the document
    #: or the format. Lead ruling 2026-09-26.
    general_tolerance_note: str | None = None
    draw_border: bool = True
    draw_zones: bool = True
    draw_centering_marks: bool = True
    draw_revision_block: bool = True
    draw_tolerance_block: bool = True
    draw_notes: bool = True
    draw_signatures: bool = True
    draw_projection_symbol: bool = True
    draw_margin_number: bool = True


def format_for(sheet) -> SheetFormat:
    """The format ``sheet`` draws. ``None`` is the ASME default."""
    chosen = getattr(sheet, 'sheet_format', None)
    if isinstance(chosen, SheetFormat):
        return chosen
    return SheetFormat()


def format_margin_mm(sheet) -> float:
    """Inset of the border, and of the title block that sits on it."""
    return float(format_for(sheet).margin_mm)


def title_block_origin(sheet) -> tuple:
    """Lower-left of the title block, on the inside of the border."""
    margin = format_margin_mm(sheet)
    return (
        sheet.width_mm - TITLE_BLOCK_WIDTH_MM - margin,
        margin,
    )


def zone_grid(length_mm: float, count: int | None = None) -> tuple:
    """``(count, pitch_mm)`` along an edge of ``length_mm``.

    With ``count`` omitted, an edge that is an integer number of
    4.25 in or 5.50 in zones uses that pitch. Anything else is split
    into equal zones near 4.25 in.
    """
    if count is not None:
        n = max(1, int(count))
        return n, float(length_mm) / n
    length_in = float(length_mm) / _INCH
    for pitch in _ZONE_PITCHES_IN:
        n = length_in / pitch
        nearest = round(n)
        if nearest >= 1 and abs(length_in - nearest * pitch) < 0.02:
            return nearest, pitch * _INCH
    n = max(1, round(length_in / 4.25))
    return n, float(length_mm) / n


def _letters(n: int) -> tuple:
    """Zone letters. I and O are skipped; past Z comes AA, BB, …"""
    from kenforma.drawing.layout.lead_rulings import zone_letters

    return zone_letters(n)


# ── Geometry ──────────────────────────────────────────────────────────────────

@dataclass
class _Ink:
    lines: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    polys: list = field(default_factory=list)

    def line(self, x0, y0, x1, y1, width):
        self.lines.append((float(x0), float(y0), float(x1), float(y1),
                           float(width)))

    def rect(self, x, y, w, h, width):
        self.line(x, y, x + w, y, width)
        self.line(x + w, y, x + w, y + h, width)
        self.line(x + w, y + h, x, y + h, width)
        self.line(x, y + h, x, y, width)

    def text(self, x, y, text, capital, anchor='start', role='note'):
        if text is None:
            return
        raw = str(text)
        if not raw:
            return
        self.texts.append((float(x), float(y), raw, float(capital),
                           anchor, role))

    def poly(self, points, width, close=True):
        self.polys.append((tuple((float(p[0]), float(p[1])) for p in points),
                           float(width), bool(close)))


def _material_name(drawing) -> str:
    for ref in getattr(drawing, 'part_refs', None) or []:
        part = getattr(ref, 'part', None)
        material = getattr(part, 'material', None)
        name = getattr(material, 'name', None)
        if name:
            return str(name)
    meta = getattr(drawing, 'metadata', None)
    name = getattr(meta, 'material', None) if meta is not None else None
    return str(name) if name else '—'


def _standard_note_lines(drawing) -> tuple:
    """Edge, material and finish, each once.

    A missing finish is omitted. ``FINISH: —`` is not a value.
    """
    lines = ['BREAK SHARP EDGES']
    material = _material_name(drawing)
    if material and material != '—':
        lines.append(f'MATERIAL: {material}')
    finish = _finish_name(drawing)
    if finish and finish != '—':
        lines.append(f'FINISH: {finish}')
    return tuple(lines)


def notes_for_title_block(drawing) -> str:
    """What the NOTES cell shows.

    An author's note wins. When that field is empty, the standard
    lines go in the cell so they are not also stacked in the margin.
    """
    meta = getattr(drawing, 'metadata', None)
    user = str(getattr(meta, 'notes', '') or '').strip()
    if user:
        return user
    return '\n'.join(_standard_note_lines(drawing))


def _margin_note_lines(drawing) -> tuple:
    """Margin stack, only when the NOTES cell already has an author note.

    Empty metadata notes are printed in the NOTES cell instead, once.
    """
    meta = getattr(drawing, 'metadata', None)
    user = str(getattr(meta, 'notes', '') or '').strip()
    if not user:
        return ()
    standard = _standard_note_lines(drawing)
    # The NOTES cell already carries these lines, parenthetical and
    # all. Stacking them again in the margin prints the material twice.
    if standard and all(line in user for line in standard):
        return ()
    return standard


def _finish_name(drawing) -> str:
    meta = getattr(drawing, 'metadata', None)
    for owner in (
        meta,
        *(getattr(ref, 'part', None)
          for ref in (getattr(drawing, 'part_refs', None) or [])),
    ):
        if owner is None:
            continue
        finish = getattr(owner, 'finish', None)
        if finish:
            return str(finish)
    return '—'


def _person(meta, *names) -> str:
    for name in names:
        value = getattr(meta, name, None) if meta is not None else None
        if value:
            return str(value)
    return ''


def _date_text(value) -> str:
    if value is None or value == '':
        return '—'
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return str(value)


def _unit_name(fmt: SheetFormat) -> str:
    return (fmt.linear_unit or 'MM').strip().upper()


def _is_inch_unit(unit: str) -> bool:
    return unit in ('IN', 'INCH', 'INCHES')


def _title_block_unit_word(drawing, fmt: SheetFormat) -> str:
    """The word after ``DIMENSIONS ARE IN``.

    ``Drawing.units`` wins when set (``INCH`` / ``MM`` from the
    primary). Otherwise the sheet format's ``linear_unit`` spelling
    is kept so a default millimetre sheet stays ``MM`` and an ``IN``
    sheet stays ``IN``.
    """
    owned = getattr(drawing, 'units', None)
    primary = getattr(owned, 'primary', None)
    if primary == 'inch':
        return 'INCH'
    if primary == 'mm':
        return 'MM'
    return _unit_name(fmt)


def _title_block_is_inch(drawing, fmt: SheetFormat) -> bool:
    """True when the title-block tolerance block is the inch form.

    Driven from ``Drawing.effective_units()`` so a DimUnits inch
    primary on an MM sheet letters the inch counterpart, and a
    millimetre DimUnits on an INCH sheet letters ISO 2768-m.
    """
    getter = getattr(drawing, 'effective_units', None)
    if callable(getter):
        sheet = getattr(drawing, 'sheet', None)
        try:
            units = getter(sheet)
        except TypeError:
            units = getter()
        primary = getattr(units, 'primary', None)
        if primary in ('mm', 'inch'):
            return primary == 'inch'
    return _is_inch_unit(_unit_name(fmt))


def tolerance_override(drawing, fmt: SheetFormat) -> str | None:
    """A document or format note that replaces the ruled block."""
    if fmt.general_tolerance_note:
        return str(fmt.general_tolerance_note)
    meta = getattr(drawing, 'metadata', None)
    note = getattr(meta, 'general_tolerance_note', None) if meta else None
    if note:
        return str(note)
    return None


def inch_tolerance_is_blank(drawing) -> bool:
    """Inch display units, blank tolerance fields, no user override.

    ``check()`` records this as an info finding, not a warning.
    Follows ``effective_units()`` so a DimUnits millimetre drawing on
    an INCH sheet is not reported as a blank inch block.
    """
    fmt = format_for(getattr(drawing, 'sheet', None))
    if tolerance_override(drawing, fmt) or fmt.decimal_places:
        return False
    return _title_block_is_inch(drawing, fmt)


def _tolerance_lines(drawing, fmt: SheetFormat) -> tuple:
    """The general-tolerance block.

    Metric default is a reference to ISO 2768-m, not a table of
    values. An inch sheet gets ``UNLESS OTHERWISE SPECIFIED`` and
    blank tolerance fields. A note on the format or the metadata,
    or an explicit ``decimal_places`` tuple, replaces that.
    Lead ruling 2026-09-26.
    """
    from kenforma.drawing.layout.lead_rulings import METRIC_GENERAL_TOLERANCE

    override = tolerance_override(drawing, fmt)
    if override:
        return tuple(line for line in override.splitlines() if line.strip())
    unit = _title_block_unit_word(drawing, fmt)
    if fmt.decimal_places:
        lines = [
            'UNLESS OTHERWISE SPECIFIED:',
            f'DIMENSIONS ARE IN {unit}',
        ]
        places = [
            f'{label} ±{amount:g}' for label, amount in fmt.decimal_places
        ]
        if places:
            lines.append('  '.join(places))
        if fmt.angle_tolerance_deg:
            lines.append(f'ANGLES ±{fmt.angle_tolerance_deg:g}°')
        if fmt.include_drawing_default:
            default = getattr(drawing, 'default_tolerance', None)
            if default is not None and hasattr(default, 'render_suffix'):
                suffix = default.render_suffix(0.0, 3)
                if suffix:
                    lines.append(f'DRAWING DEFAULT: {suffix.strip()}')
        return tuple(lines)
    if _title_block_is_inch(drawing, fmt):
        return (
            'UNLESS OTHERWISE SPECIFIED:',
            f'DIMENSIONS ARE IN {unit}',
            '.X',
            '.XX',
            'ANGLES',
        )
    return (
        METRIC_GENERAL_TOLERANCE,
        f'DIMENSIONS ARE IN {unit}',
    )


def _circle(cx, cy, r, n=24) -> tuple:
    return tuple(
        (cx + r * math.cos(2 * math.pi * i / n),
         cy + r * math.sin(2 * math.pi * i / n))
        for i in range(n)
    )


def _projection_symbol(ink: _Ink, x, y, fmt: SheetFormat, third: bool,
                       scale: float = 1.0):
    """The truncated-cone symbol.

    The cone keeps one orientation: wide end on its left, small end
    on its right, outer radius 4 and inner radius 2. Third angle
    puts the circles on the right of that cone. First angle moves
    only the circles to the left. Lead / UX ruling 2026-09-26.
    """
    w = fmt.thin_width_mm
    trap = ((10.0, 2.0), (10.0, 10.0), (18.0, 8.0), (18.0, 4.0))
    centre = 24.0 if third else 4.0
    rings = (
        _circle(centre, 6.0, 4.0),
        _circle(centre, 6.0, 2.0),
    )

    def place(px, py):
        return (x + px * scale, y + py * scale)

    ink.poly(tuple(place(*p) for p in trap), w, close=True)
    for ring in rings:
        ink.poly(tuple(place(*p) for p in ring), w, close=True)


def _has_revision_block(drawing) -> bool:
    from kenforma.drawing.annotation.revision_block import RevisionBlock
    return any(isinstance(item, RevisionBlock)
               for item in (getattr(drawing, 'annotations', None) or []))


@dataclass
class _BlankRow:
    letter: str = ''
    description: str = ''
    date: str = ''
    author: str = ''


def sheet_format_geometry(drawing):
    """Lines, texts and polygons for ``drawing``'s format, in sheet mm.

    The title block is not in here. Each backend still draws that
    from ``layout/title_block.py``, at :func:`title_block_origin`.
    """
    sheet = drawing.sheet
    fmt = format_for(sheet)
    ink = _Ink()
    margin = fmt.margin_mm
    w, h = sheet.width_mm, sheet.height_mm
    thick = fmt.border_width_mm
    thin = fmt.thin_width_mm
    cap = fmt.note_capital_mm

    if fmt.draw_border:
        ink.rect(margin, margin, w - 2 * margin, h - 2 * margin, thick)

    nx, pitch_x = zone_grid(w, fmt.zone_count_x)
    ny, pitch_y = zone_grid(h, fmt.zone_count_y)
    if fmt.draw_zones:
        for i in range(1, nx):
            x = i * pitch_x
            ink.line(x, 0.0, x, margin, thin)
            ink.line(x, h - margin, x, h, thin)
        for j in range(1, ny):
            y = j * pitch_y
            ink.line(0.0, y, margin, y, thin)
            ink.line(w - margin, y, w, y, thin)
        # Numbers along the horizontal edges, letters along the vertical.
        # Baseline sits in the middle of the margin band with the
        # capital clear of both the paper edge and the border.
        baseline = (margin - cap) / 2.0
        for i in range(nx):
            label = str(i + 1)
            cx = (i + 0.5) * pitch_x
            ink.text(cx, h - margin + baseline, label, cap,
                     anchor='middle', role='note')
            ink.text(cx, baseline, label, cap, anchor='middle', role='note')
        for j, letter in enumerate(_letters(ny)):
            cy = (j + 0.5) * pitch_y
            ink.text(margin / 2.0, cy - cap / 2.0, letter, cap,
                     anchor='middle', role='note')
            ink.text(w - margin / 2.0, cy - cap / 2.0, letter, cap,
                     anchor='middle', role='note')

    if fmt.draw_centering_marks:
        mid_x, mid_y = w / 2.0, h / 2.0
        arm = 4.0
        ink.line(mid_x, 0.0, mid_x, margin + arm, thick)
        ink.line(mid_x, h, mid_x, h - margin - arm, thick)
        ink.line(0.0, mid_y, margin + arm, mid_y, thick)
        ink.line(w, mid_y, w - margin - arm, mid_y, thick)

    meta = getattr(drawing, 'metadata', None)
    number = ''
    if meta is not None and getattr(meta, 'drawing_number', None):
        number = str(meta.drawing_number)
    if fmt.draw_margin_number:
        shown = number or ''
        # At least half the format margin in from the paper edge, so a
        # 1:1 print does not clip the last character.
        ink.text(w - margin / 2.0, baseline if fmt.draw_zones else 3.0,
                 shown, cap, anchor='end', role='note')

    # Lower-left stack, inside the border, clear of the title block.
    # A portrait sheet's title block leaves only a few millimetres
    # beside it, so the stack moves up into the open band. The
    # centring mark crosses 4 mm of that band; the raised stack
    # starts past the mark.
    stack_w = 110.0
    row = 5.6
    tb_x, tb_y = title_block_origin(sheet)
    beside = tb_x - 4.0 - (margin + 2.0)
    if beside >= stack_w:
        stack_x = margin + 2.0
        stack_y = margin + 2.0
    else:
        stack_x = margin + 6.0
        stack_y = tb_y + TITLE_BLOCK_HEIGHT_MM + 4.0
    y = stack_y
    if fmt.draw_signatures:
        # DRAWN lives in the title block. CHECKED and APPROVED sit
        # together here, once each. A blank cell is where a signature
        # goes.
        rows = (
            ('CHECKED', _person(meta, 'checked', 'checked_by'),
             _date_text(getattr(meta, 'checked_date', None))),
            ('APPROVED', _person(meta, 'approved', 'approved_by'),
             _date_text(getattr(meta, 'approved_date', None))),
        )
        sig_h = len(rows) * row
        ink.rect(stack_x, y, stack_w, sig_h, thin)
        cols = (28.0, 50.0, 32.0)
        x = stack_x
        for col in cols[:-1]:
            x += col
            ink.line(x, y, x, y + sig_h, thin)
        for index, (role, name, when) in enumerate(rows):
            top = y + sig_h - index * row
            if index:
                ink.line(stack_x, top, stack_x + stack_w, top, thin)
            base = top - row + 1.6
            ink.text(stack_x + 1.5, base, role, cap, role='note')
            ink.text(stack_x + cols[0] + 1.5, base, name, cap, role='note')
            ink.text(stack_x + cols[0] + cols[1] + 1.5, base, when, cap,
                     role='note')
        y += sig_h + 3.0

    if fmt.draw_tolerance_block:
        lines = _tolerance_lines(drawing, fmt)
        block_h = len(lines) * row + 1.0
        ink.rect(stack_x, y, stack_w, block_h, thin)
        for index, line in enumerate(reversed(lines)):
            ink.text(stack_x + 1.5, y + 1.4 + index * row, line, cap,
                     role='note')
        y += block_h + 3.0

    if fmt.draw_notes:
        notes = _margin_note_lines(drawing)
        for index, line in enumerate(notes):
            ink.text(stack_x, y + 1.4 + index * row, line, cap, role='note')
        y += len(notes) * row

    # The symbol is part of the geometry (callers measure it here) but
    # it is painted after the title block, or the block's white fill
    # covers the PROJECTION cell.
    if fmt.draw_projection_symbol:
        _add_projection_symbol(ink, drawing, fmt)

    return ink, fmt


# View name → (pos axis, sign that is third-angle). Top above the
# front view is third angle. Right of the front view is third angle.
# First angle is the other side of each.
_LAYOUT_PAIRS = {
    'top': (1, 1.0),
    'bottom': (1, -1.0),
    'right': (0, 1.0),
    'left': (0, -1.0),
}


def layout_projection(drawing) -> str:
    """``third_angle`` or ``first_angle`` from where the views sit.

    A top view above the front view, or a right view to its right, is
    third angle. The opposite placement is first angle. With no pair
    to read, the sheet's own projection. ``mixed`` when the pairs
    disagree.
    """
    sheet = getattr(drawing, 'sheet', None)
    fallback = getattr(sheet, 'projection', 'third_angle') or 'third_angle'
    views = [
        view for view in (getattr(drawing, 'views', None) or [])
        if getattr(view, 'projection', None) in ('front',) + tuple(_LAYOUT_PAIRS)
        and getattr(view, 'pos', None)
    ]
    front = next((view for view in views if view.projection == 'front'), None)
    if front is None:
        return fallback
    votes = []
    for view in views:
        # A second front (a section that keeps the front name) is
        # not a pair. Only top, bottom, left and right vote.
        pair = _LAYOUT_PAIRS.get(view.projection)
        if pair is None:
            continue
        axis, third_sign = pair
        delta = float(view.pos[axis]) - float(front.pos[axis])
        if abs(delta) < 1.0:
            continue
        votes.append('third_angle' if delta * third_sign > 0.0 else 'first_angle')
    if not votes:
        return fallback
    if len(set(votes)) > 1:
        return 'mixed'
    return votes[0]


def _symbol_is_third_angle(drawing) -> bool:
    """The cone the cell draws. The layout wins over the sheet flag."""
    layout = layout_projection(drawing)
    if layout == 'first_angle':
        return False
    if layout == 'third_angle':
        return True
    return getattr(drawing.sheet, 'projection', 'third_angle') != 'first_angle'


def _classify_projection_symbol(ink: _Ink):
    """``third_angle`` or ``first_angle`` from the circles, or ``None``."""
    cone = None
    centres = []
    for points, _width, _close in ink.polys:
        xs = [point[0] for point in points]
        if len(points) <= 6:
            cone = (min(xs), max(xs))
        elif len(points) >= 12:
            centres.append(sum(xs) / len(xs))
    if cone is None or not centres:
        return None
    centre = sum(centres) / len(centres)
    if centre > cone[1]:
        return 'third_angle'
    if centre < cone[0]:
        return 'first_angle'
    return None


def projection_symbol_findings(drawing) -> list:
    """The cell's symbol against the layout the views actually use.

    Each item is ``missing``, ``mixed``, or ``first_angle vs
    third_angle`` (shown, then layout). An empty sheet with no view
    pair follows the sheet flag and is not a finding.
    """
    fmt = format_for(getattr(drawing, 'sheet', None))
    if not fmt.draw_projection_symbol:
        return []
    layout = layout_projection(drawing)
    if layout == 'mixed':
        return ['mixed']
    shown = _classify_projection_symbol(projection_symbol_ink(drawing))
    if shown is None:
        return ['missing']
    if shown != layout:
        return [f'{shown} vs {layout}']
    return []


#: Local y of `_projection_symbol` at scale 1. The figure is 8 mm tall.
_CONE_LOCAL_Y = (2.0, 10.0)
#: DejaVu descender, in em. The collision gate uses the same ratio.
_DESCENDER_PER_EM = 0.21
#: PROJECTION / SCALE captions sit 4 mm to the right of their cell rule.
_CAPTION_RULE_INSET_MM = 4.0


def _projection_caption():
    """``(x, y, capital mm)`` of the PROJECTION caption, title-block local."""
    for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS:
        if key is None and literal == 'PROJECTION':
            return float(x), float(y), float(size)
    raise RuntimeError('PROJECTION caption missing from the title block')


def _projection_value():
    """``(x, y, capital mm)`` of the projection value, title-block local."""
    for x, y, key, size, _bold, _literal in TITLE_BLOCK_LABELS:
        if key == 'projection':
            return float(x), float(y), float(size)
    raise RuntimeError('projection value missing from the title block')


def _projection_figure_span(third: bool) -> tuple:
    """Local ``(x0, x1, y0, y1)`` of the cone figure at scale 1."""
    x0, x1 = (10.0, 28.0) if third else (0.0, 18.0)
    y0, y1 = _CONE_LOCAL_Y
    return x0, x1, y0, y1


def projection_symbol_placement(sheet, third: bool) -> tuple:
    """``(scale, local_x, local_y)`` that fills the PROJECTION band.

    The identifying lettering floor and the caption height are the
    floors in ``lead_rulings``. The band under the caption is taller
    than either, so the cone fills that band and stays at least the
    floor. A scale that only met the 5 mm floor is the unreadable
    figure a sheet PNG could not read. Third angle and first angle
    have different figure centres, so the origin shifts to keep the
    ink in the cell. The cone sits to the right of the ``Third
    Angle`` / ``First Angle`` value so the two do not overlap.
    """
    from kenforma.drawing.backend._styles import CAPITAL_HEIGHT_PER_EM
    from kenforma.drawing.layout.title_block import (
        _projection_label,
        title_block_text_extent,
    )

    caption_x, caption_y, caption_size = _projection_caption()
    descender = _DESCENDER_PER_EM * (caption_size / CAPITAL_HEIGHT_PER_EM)
    clearance = TITLE_BLOCK_PADDING.value_inset_mm
    left = caption_x - _CAPTION_RULE_INSET_MM + clearance
    right = TITLE_BLOCK_WIDTH_MM - clearance
    bottom = TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM + clearance
    top = caption_y - descender - clearance
    value_x, value_y, value_size = _projection_value()
    value = _projection_label(
        getattr(sheet, 'projection', None) or 'third_angle')
    _xmin, _ymin, value_right, _ymax = title_block_text_extent(
        value_x, value_y, value, value_size, capital=True)
    left = max(left, value_right + clearance)
    x0, x1, y0, y1 = _projection_figure_span(third)
    figure_w = x1 - x0
    figure_h = y1 - y0
    floor = max(
        lettering_floor_mm(sheet, role='identifying'),
        CAPTION_HEIGHT_MM,
    )
    scale = min((right - left) / figure_w, (top - bottom) / figure_h)
    if scale * figure_h + 1e-9 < floor:
        scale = floor / figure_h
    local_x = (left + right) / 2.0 - ((x0 + x1) / 2.0) * scale
    local_y = (bottom + top) / 2.0 - ((y0 + y1) / 2.0) * scale
    return scale, local_x, local_y


def _add_projection_symbol(ink: _Ink, drawing, fmt: SheetFormat) -> None:
    """The cone for the projection the views use. No words."""
    sheet = drawing.sheet
    third = _symbol_is_third_angle(drawing)
    ox, oy = title_block_origin(sheet)
    scale, local_x, local_y = projection_symbol_placement(sheet, third)
    _projection_symbol(ink, ox + local_x, oy + local_y, fmt, third, scale=scale)


def projection_symbol_ink(drawing) -> _Ink:
    """The symbol alone, in sheet millimetres."""
    ink = _Ink()
    fmt = format_for(drawing.sheet)
    if fmt.draw_projection_symbol:
        _add_projection_symbol(ink, drawing, fmt)
    return ink


def revision_block_for(drawing):
    """The upper-right revision table, or ``None`` when the sheet has one.

    History rows when the drawing has any, otherwise one empty row.
    """
    if _has_revision_block(drawing):
        return None
    fmt = format_for(drawing.sheet)
    if not fmt.draw_revision_block:
        return None
    from kenforma.drawing.annotation.revision_block import (
        REVISION_COLUMNS,
        RevisionBlock,
    )

    margin = fmt.margin_mm
    rows = list(getattr(drawing, 'revisions', None) or [])
    if not rows:
        rows = [_BlankRow()]
    width = sum(column[1] for column in REVISION_COLUMNS)
    x = drawing.sheet.width_mm - margin - width
    y_top = drawing.sheet.height_mm - margin
    return RevisionBlock(revisions=rows, pos=(x, y_top))


# ── Emitters ──────────────────────────────────────────────────────────────────

def draw_sheet_format(backend, drawing) -> None:
    """Draw the format on ``backend``. The title block is separate.

    Projection-symbol polygons are not in this pass. The title block
    fills white over this layer; ``draw_projection_symbol`` paints the
    cone afterwards, once, inside the PROJECTION cell.
    """
    ink, _fmt = sheet_format_geometry(drawing)
    ink.polys.clear()
    _emit_format(backend, ink)
    block = revision_block_for(drawing)
    if block is None:
        return
    _emit_revision_block(backend, block, drawing)


def draw_projection_symbol(backend, drawing) -> None:
    """The third-angle symbol, after the title block has filled."""
    ink = projection_symbol_ink(drawing)
    if not ink.polys:
        return
    _emit_format(backend, ink, css_class='projection-symbol')


def _emit_revision_block(backend, block, drawing) -> None:
    kind = type(backend).__name__
    from kenforma.drawing.annotation.revision_block import (
        compute_revision_block_geometry,
    )
    geom = compute_revision_block_geometry(block, drawing.sheet)
    if kind == 'PDFBackend':
        from kenforma.drawing.annotation.revision_block import (
            _emit_revision_block_pdf,
        )
        _emit_revision_block_pdf(backend, geom)
    elif kind == 'LaTeXBackend':
        from kenforma.drawing.annotation.revision_block import (
            _emit_revision_block_latex,
        )
        _emit_revision_block_latex(backend, geom)
    elif kind in ('DXFBackend', 'DWGBackend', 'DXFR2013Backend'):
        from kenforma.drawing.annotation.revision_block import (
            _emit_revision_block_dxf,
        )
        _emit_revision_block_dxf(backend, geom)
    else:
        from kenforma.drawing.annotation.revision_block import (
            _emit_revision_block_svg,
        )
        _emit_revision_block_svg(backend, geom)


def _sheet_font_family() -> str:
    """The SVG stack the title block and the format share.

    DejaVu Sans is the face the PDF backend embeds. The title-block
    fitter measures that face, so the SVG names it first.
    """
    from kenforma.drawing.backend._styles import SHEET_FONT_FAMILY
    return SHEET_FONT_FAMILY


def _emit_format(backend, ink: _Ink, css_class: str = 'sheet-format') -> None:
    kind = type(backend).__name__
    if kind == 'PDFBackend':
        _emit_pdf(backend, ink)
    elif kind == 'LaTeXBackend':
        _emit_latex(backend, ink)
    elif kind in ('DXFBackend', 'DWGBackend', 'DXFR2013Backend'):
        _emit_dxf(backend, ink)
    else:
        _emit_svg(backend, ink, css_class=css_class)


def _emit_svg(backend, ink: _Ink, css_class: str = 'sheet-format') -> None:
    from kenforma.drawing.backend._styles import fmt, lettering_em_size
    from kenforma.drawing.backend.svg import _xml_escape

    backend.emit_line(
        f'    <g class="{css_class}" fill="none" stroke="#000000">')
    for x0, y0, x1, y1, width in ink.lines:
        backend.emit_line(
            f'      <line x1="{fmt(x0)}" y1="{fmt(y0)}" '
            f'x2="{fmt(x1)}" y2="{fmt(y1)}" '
            f'stroke-width="{fmt(width)}"/>')
    for points, width, close in ink.polys:
        pts = ' '.join(f'{fmt(x)},{fmt(y)}' for x, y in points)
        tag = 'polygon' if close else 'polyline'
        backend.emit_line(
            f'      <{tag} points="{pts}" stroke-width="{fmt(width)}"/>')
    for x, y, text, capital, anchor, role in ink.texts:
        em = lettering_em_size(capital)
        backend.emit_line(
            f'      <g transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">'
            f'<text x="0" y="0" font-size="{fmt(em)}" '
            f'font-family="{_sheet_font_family()}" text-anchor="{anchor}" '
            f'stroke="none" fill="#000000" data-role="{role}">'
            f'{_xml_escape(text)}</text></g>')
    backend.emit_line('    </g>')


def _emit_pdf(backend, ink: _Ink) -> None:
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_line, pdf_draw_text,
    )

    canvas = backend._canvas
    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    for x0, y0, x1, y1, width in ink.lines:
        canvas.setLineWidth(width)
        pdf_draw_line(canvas, (x0, y0), (x1, y1))
    for points, width, close in ink.polys:
        canvas.setLineWidth(width)
        seq = list(points)
        if close and seq:
            seq = seq + [seq[0]]
        for a, b in zip(seq, seq[1:]):
            pdf_draw_line(canvas, a, b)
    canvas.restoreState()
    for x, y, text, capital, anchor, _role in ink.texts:
        pdf_draw_text(canvas, x, y, text, size=capital, anchor=anchor)


def _emit_latex(backend, ink: _Ink) -> None:
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_line, tex_draw_text,
    )

    for x0, y0, x1, y1, width in ink.lines:
        tex_draw_line(backend, (x0, y0), (x1, y1), width_mm=width)
    for points, width, close in ink.polys:
        seq = list(points)
        if close and seq:
            seq = seq + [seq[0]]
        for a, b in zip(seq, seq[1:]):
            tex_draw_line(backend, a, b, width_mm=width)
    for x, y, text, capital, anchor, _role in ink.texts:
        tex_draw_text(backend, x, y, text, size=capital, anchor=anchor,
                      capital_height=True)


def _emit_dxf(backend, ink: _Ink) -> None:
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_line, dxf_draw_text,
    )

    for x0, y0, x1, y1, width in ink.lines:
        dxf_draw_line(backend, (x0, y0), (x1, y1), width_mm=width)
    for points, width, close in ink.polys:
        seq = list(points)
        if close and seq:
            seq = seq + [seq[0]]
        for a, b in zip(seq, seq[1:]):
            dxf_draw_line(backend, a, b, width_mm=width)
    for x, y, text, capital, anchor, _role in ink.texts:
        dxf_draw_text(backend, x, y, text, size=capital, anchor=anchor)
