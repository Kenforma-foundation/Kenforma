"""
kenforma.drawing.backend._styles
================================
Y14.2 line-style constants for the drawing backends. Lifted from
Spike 2's ``LINE_STYLES`` dict, recalibrated to **millimeter** units
since production drawings work in mm throughout (no DPI math).

Two line weights, from ``CENTRELINE_RULES`` (Lead ruling 2026-09-25;
project rule, standard citation pending — see
``docs/drawing-standards-conformance.md``). Visible and outline are
0.6 mm. Thin (centre, dimension, extension, hatch, hidden, and the
smooth visible edge) is 0.3 mm. Tangent edges are the thin weight
(Lead ruling 2026-09-26). Hidden-line dash stays ``'2.1 1.05'``.
"""

from __future__ import annotations

from kenforma.drawing.layout.lead_rulings import (
    CENTRELINE_RULES,
    DIMENSION_MARGINS,
)


# ── Line widths in millimeters ────────────────────────────────────────────────

#: Visible-sharp lines. The visible weight in ``CENTRELINE_RULES``.
LINE_WIDTH_VISIBLE_SHARP    = CENTRELINE_RULES.visible_width_mm

#: Visible-smooth lines (G1 tangent edges). The thin weight (Lead
#: ruling 2026-09-26): a smooth transition is not an outline. Still
#: one of the two weights, not a third.
LINE_WIDTH_VISIBLE_SMOOTH   = CENTRELINE_RULES.thin_width_mm

#: Visible outline (silhouettes). Same visible weight.
LINE_WIDTH_VISIBLE_OUTLINE  = CENTRELINE_RULES.visible_width_mm

#: Hidden-sharp lines. The thin weight.
LINE_WIDTH_HIDDEN_SHARP     = CENTRELINE_RULES.thin_width_mm

#: Hidden-smooth lines. The thin weight.
LINE_WIDTH_HIDDEN_SMOOTH    = CENTRELINE_RULES.thin_width_mm

#: Dimension and extension lines. The thin weight.
LINE_WIDTH_DIMENSION        = CENTRELINE_RULES.thin_width_mm

#: Sheet outline. The visible weight.
LINE_WIDTH_SHEET_OUTLINE    = CENTRELINE_RULES.visible_width_mm


# ── Dimension geometry (Y14.2 conventions, in mm) ────────────────────────────

#: Gap between the feature endpoint and where the extension line begins.
#: Sheet millimetres, from ``DIMENSION_MARGINS`` (Lead ruling 2026-09-26).
DIM_EXTENSION_GAP           = DIMENSION_MARGINS.extension_gap_mm

#: How far the extension line extends past the dimension line.
DIM_EXTENSION_OVERSHOOT     = DIMENSION_MARGINS.extension_overshoot_mm

#: Sheet millimetres from the object to the first dimension line, and
#: between stacked dimension lines. Read from the same ruling.
DIM_FIRST_LINE_OFFSET       = DIMENSION_MARGINS.first_line_mm
DIM_STACK_GAP               = DIMENSION_MARGINS.stack_mm
DIM_TEXT_CLEARANCE          = DIMENSION_MARGINS.text_clearance_mm

#: Arrowhead length (tip to base).
DIM_ARROWHEAD_LENGTH        = 3.0

#: Arrowhead half-width at the base. The full angle of the arrowhead
#: is approximately 30° (atan(0.8/3.0) ≈ 14.9° per side, ≈ 30° total),
#: matching Y14.2's "narrow filled arrowhead" recommendation.
DIM_ARROWHEAD_HALF_WIDTH    = 0.8

#: Gap between the dimension line and the text baseline. Y14.5 places
#: text above the dimension line with a small gap so the two don't touch.
DIM_TEXT_GAP                = 1.0

#: Default text height for dimension values (Y14.2 inch-sheet default
#: when scale is 1:1).
#:
#: **A fallback since 2026-09-09, not the answer.** Andrew's decision
#: made dimension lettering a function of sheet size — see
#: :func:`dim_text_height_for` — and every emitter now asks the backend
#: for the sheet's own height. This constant is what they get when
#: there is no backend to ask, which happens in a geometry test that
#: calls an emitter directly. It is the larger of the two, so a test
#: written against it stays the B-size case it always was.
#:
#: The number is a **capital-letter height** (Decision 8 / Y14.2). The
#: three em-based backends convert it at the text path; see
#: :func:`lettering_em_size`.
DIM_TEXT_HEIGHT             = 3.5

#: Capital-letter height as a fraction of font em.
#:
#: Measured on DejaVu Sans — the face the PDF backend registers when it
#: is installed — from ink of flat-topped capitals, not from the TTF
#: ``capHeight`` table. reportlab reports that table as the *ascender*
#: (759.77 for DejaVu, whose capitals are 729) and a lookup there is
#: quietly wrong by 4%. The number here is 2.558 / 3.5 from
#: ``docs/phase-d6-dxf-design.md`` §8, the same measurement
#: ``tests/test_drawing_lettering_height.py`` used to pin the
#: disagreement.
#:
#: Helvetica's ratio is 0.718. The 2% comparison in that test covers
#: the fallback; the conversion does not try to chase the face.
#:
#: Decision 2026-09-13: Y14.2 minima are capital heights. SVG, PDF and
#: LaTeX take an em, so they ask for ``capital / this``. DXF TEXT group
#: 40 is already a capital height and is not converted.
CAPITAL_HEIGHT_PER_EM = 0.731

#: SVG ``font-family``. DejaVu Sans is the face the PDF backend embeds
#: (it carries the diameter sign). Helvetica, Arial and Liberation Sans
#: follow it so a machine without DejaVu still has a metric-compatible
#: sans. The title-block fitter measures DejaVu, the face that is drawn.
SHEET_FONT_FAMILY = (
    'DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif'
)


def lettering_em_size(capital_height_mm: float) -> float:
    """Font em that draws capitals at ``capital_height_mm``.

    A ``size`` argument in this package is a capital-letter height
    (Decision 8 / Y14.2). The three em-based backends — SVG
    ``font-size``, reportlab ``setFont``, TikZ ``\\fontsize`` — call
    this at the text path so a 3.5 mm nominal is 3.5 mm of capital on
    every sheet, matching DXF.
    """
    return capital_height_mm / CAPITAL_HEIGHT_PER_EM


#: Dimension lettering on a sheet at or below this area, mm². Andrew's
#: decision, 2026-09-09: **3.0 mm on A and A4, 3.5 mm on B, A3 and
#: larger.**
DIM_TEXT_HEIGHT_SMALL_SHEET = 3.0

#: Where the two sizes divide, in mm² of sheet area.
#:
#: **Area, because a ``Sheet`` has no name to switch on** — it carries
#: width and height and nothing else, and ``custom()`` means a sheet
#: need not be a named size at all. The Y14.1 and ISO series both double
#: in area at each step, so any threshold inside one doubling separates
#: the whole series; this one is the geometric mean of A4 and A3, which
#: is where a doubling series wants its boundary.
#:
#: Measured against the four sizes the decision names — A 60,322 mm²,
#: A4 62,370, B 120,645, A3 124,740 — the nearest sheet sits 29% away,
#: so a rounding or a millimetre of paper cannot move a sheet across it.
DIM_TEXT_SHEET_AREA_THRESHOLD_MM2 = 88_000.0


def dim_text_height_for(sheet) -> float:
    """Dimension lettering height for ``sheet``, in mm.

    Andrew's 2026-09-09 decision. ``None`` gives
    :data:`DIM_TEXT_HEIGHT`, which is the large-sheet value — the same
    answer the constant gave before this function existed, so a caller
    without a sheet is unchanged rather than silently shrunk.
    """
    if sheet is None:
        return DIM_TEXT_HEIGHT
    area = sheet.width_mm * sheet.height_mm
    if area <= DIM_TEXT_SHEET_AREA_THRESHOLD_MM2:
        return DIM_TEXT_HEIGHT_SMALL_SHEET
    return DIM_TEXT_HEIGHT


def dim_text_height(backend) -> float:
    """The dimension lettering height the backend is rendering at.

    Every ``_emit_*`` helper asks this rather than reading
    :data:`DIM_TEXT_HEIGHT` directly. The height is a property of the
    sheet, the backend is the object that has one, and the emitters are
    module-level functions that are handed a backend and a geometry —
    so this is the seam that already exists rather than a new argument
    on forty call sites.

    Falls back to :data:`DIM_TEXT_HEIGHT` for a backend that never saw a
    drawing, which is what a geometry test constructs.
    """
    return getattr(backend, 'dim_text_height', DIM_TEXT_HEIGHT)

#: Vertical spacing between rows in a stacked baseline dimension set.
#: Y14.5 §1.8.15 says "uniform spacing" without a hard number; the
#: standard practice is ~8-12 mm between adjacent rows. We use 10 mm
#: as the kenforma default — wide enough that adjacent values don't
#: visually crowd, tight enough that 5 dimensions stack within ~50 mm.
BASELINE_LEVEL_STEP_MM      = 10.0

#: Default arc radius for an angular dimension when ``pos`` isn't
#: explicitly placed outside the vertex. The user can override by
#: placing ``pos`` further from the vertex.
ANGULAR_DEFAULT_ARC_MM      = 25.0

#: Length of the perpendicular leader on an ordinate dimension —
#: the short tick that points from the feature to the value text.
ORDINATE_LEADER_MM          = 8.0


# ── Stroke colors ────────────────────────────────────────────────────────────

#: All standard drafting lines render in black. Color is a D3+ feature for
#: highlighting (e.g. selected dimensions in a GUI preview).
COLOR_BLACK = '#000000'


# ── Dash patterns (in millimeters) ───────────────────────────────────────────

#: Hidden-line dash. ~2 mm on, ~1 mm off — readable as dashes at print sizes
#: and on screen at default zoom. Y14.2 doesn't mandate exact dash sizing.
DASH_HIDDEN = '2.1 1.05'

#: Centreline. Long dash, short dash. Thin. The centre mark uses the
#: same weight, solid, and extends past the circle by the same
#: sheet-mm overshoot as the axis line.
LINE_WIDTH_CENTER = CENTRELINE_RULES.thin_width_mm
DASH_CENTER = CENTRELINE_RULES.chain_dash
CENTERLINE_EXTENSION_MM = CENTRELINE_RULES.overshoot_mm

#: Stroke of an auxiliary fold line. ASME Y14.2 phantom lines are thin.
#: ISO 128-2 type 05.1 is the narrow line of type 05. 0.18 mm is in the
#: ISO 128-20 width series and at the bottom of this file's thin range.
FOLD_LINE_WIDTH_MM = 0.18

#: ASME Y14.2 clause 4.12 (phantom lines). Raw AutoCAD ``acad.lin``
#: ``PHANTOM`` element lengths, in inches: 1.25 in long dash, then
#: 0.25 in gap, 0.25 in short dash, twice.
_ACAD_LIN_PHANTOM_IN = (1.25, 0.25, 0.25, 0.25, 0.25, 0.25)

#: LTSCALE that turns those inch elements into sheet millimetres.
#: R12 has one ``$LTSCALE`` for the whole file. Hidden lines are already
#: stored in millimetres, so the header scale stays 1 and this factor
#: is applied to the phantom pattern itself. Applying it again in
#: ``$LTSCALE`` would stretch every other dash in the file.
_ACAD_LTSCALE_MM = 25.4

#: ASME Y14.2 phantom, the thin fold line on a third-angle sheet.
#: :data:`_ACAD_LIN_PHANTOM_IN` multiplied by :data:`_ACAD_LTSCALE_MM`.
#: Thin is :data:`FOLD_LINE_WIDTH_MM`, not a second pattern.
DASH_PHANTOM_ASME = ' '.join(
    f'{value * _ACAD_LTSCALE_MM:.2f}' for value in _ACAD_LIN_PHANTOM_IN
)

#: No dash (solid line).
DASH_SOLID = None

def r2013_lineweight_visible() -> int:
    """Group 370 for visible / outline, from ``CENTRELINE_RULES``."""
    from kenforma.drawing.layout import lead_rulings

    return int(round(lead_rulings.CENTRELINE_RULES.visible_width_mm * 100))


def r2013_lineweight_thin() -> int:
    """Group 370 for hidden, centre, dimension, extension and hatch."""
    from kenforma.drawing.layout import lead_rulings

    return int(round(lead_rulings.CENTRELINE_RULES.thin_width_mm * 100))


def _dxf2013_signed_pattern(lengths) -> tuple:
    """On/off lengths as a DXF linetype pattern (dash +, gap −)."""
    return tuple(
        float(value) if index % 2 == 0 else -float(value)
        for index, value in enumerate(lengths)
    )


def _sheet_linear_unit(sheet) -> str:
    from kenforma.drawing.layout.sheet_format import format_for

    return (format_for(sheet).linear_unit or 'MM').strip().upper()


def dxf2013_center_pattern(sheet) -> tuple:
    """R2013 ``CENTER`` pattern — signed ``CENTRELINE_RULES.chain_dash``.

    The same dash SVG/PDF ``Centerline`` draws (``DASH_CENTER``). Both
    ``MM`` and ``IN`` sheets use the ruling; there is no second table.
    ``sheet`` is accepted so the call matches ``dxf2013_phantom_pattern``.
    """
    from kenforma.drawing.layout import lead_rulings

    _ = sheet
    return dxf2013_pattern_from_dash(lead_rulings.CENTRELINE_RULES.chain_dash)


def dxf2013_phantom_pattern(sheet) -> tuple:
    """R2013 ``PHANTOM`` pattern for ``sheet``.

    Metric is ISO 128-2:2022 line type 05.1: 24d, −3d, 0, −3d, 0, −3d.
    The Table 4 dot value is not verified against the text, so each
    dot is encoded as length 0. Inch is the ASME Y14.2 clause 4.12
    transcription in :data:`_ACAD_LIN_PHANTOM_IN`.
    """
    unit = _sheet_linear_unit(sheet)
    if unit in ('IN', 'INCH', 'INCHES'):
        return _dxf2013_signed_pattern(
            value * _ACAD_LTSCALE_MM for value in _ACAD_LIN_PHANTOM_IN)
    d = float(LINE_WIDTH_DIMENSION)
    return (24.0 * d, -3.0 * d, 0.0, -3.0 * d, 0.0, -3.0 * d)


def dxf2013_pattern_from_dash(dash: str) -> tuple:
    """An SVG dasharray as a signed DXF linetype pattern."""
    lengths = [float(part) for part in str(dash).split()]
    return _dxf2013_signed_pattern(lengths)


# ── Per-category style bundles ────────────────────────────────────────────────

#: Master lookup: HiddenLineData category name → style dict consumed by
#: backends. Keys mirror the five HLR categories plus the optional
#: break / crop overlays.
CATEGORY_STYLES = {
    'visible_sharp': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_VISIBLE_SHARP,
        'dasharray':    DASH_SOLID,
    },
    'visible_smooth': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_VISIBLE_SMOOTH,
        'dasharray':    DASH_SOLID,
    },
    'visible_outline': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_VISIBLE_OUTLINE,
        'dasharray':    DASH_SOLID,
    },
    'hidden_sharp': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_HIDDEN_SHARP,
        'dasharray':    DASH_HIDDEN,
    },
    'hidden_smooth': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_HIDDEN_SMOOTH,
        'dasharray':    DASH_HIDDEN,
    },
    'break_marks': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_DIMENSION,
        'dasharray':    DASH_SOLID,
    },
    'break_marks_short': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_DIMENSION,
        'dasharray':    DASH_SOLID,
    },
    'crop_outline': {
        'stroke':       COLOR_BLACK,
        'stroke_width': LINE_WIDTH_DIMENSION,
        'dasharray':    DASH_SOLID,
    },
}


def short_break_width_mm(sheet) -> float:
    """Freehand short-break width for ``sheet``.

    Projection is the proxy for the drawing standard, the same way
    :func:`fold_dasharray` keys the fold dash: ``third_angle`` is
    ASME Y14.2 (thick), ``first_angle`` is ISO 128-2 (thin). A
    first-angle ASME sheet is misfiled until ``Sheet`` grows a
    standard field.
    """
    if sheet is None:
        return LINE_WIDTH_DIMENSION
    projection = getattr(sheet, 'projection', None)
    if projection == 'third_angle':
        return LINE_WIDTH_VISIBLE_SHARP
    return LINE_WIDTH_DIMENSION


def category_style(category: str, sheet=None) -> dict:
    """``CATEGORY_STYLES[category]`` with standard-aware short-break width."""
    style = dict(CATEGORY_STYLES[category])
    if category in ('break_marks_short', 'crop_outline'):
        style['stroke_width'] = short_break_width_mm(sheet)
    return style


def view_group_style(style: dict, scale: float) -> dict:
    """Sheet-mm stroke (and dash) as view-local numbers inside ``scale(s)``.

    Visible-edge weight is a drawing-standard sheet millimetre. A
    2:1 view must not paint that stroke twice as thick.
    """
    if scale <= 0:
        scale = 1.0
    out = dict(style)
    out['stroke_width'] = float(style['stroke_width']) / scale
    dash = style.get('dasharray')
    if dash:
        out['dasharray'] = ' '.join(
            fmt(float(part) / scale) for part in str(dash).split()
        )
    return out


# ── Draw order ───────────────────────────────────────────────────────────────

#: Hidden behind visible so visible paints on top. Among visible, smooth
#: paints first (thinnest) then outline then sharp — most important edges
#: paint last so they sit on top in case of co-located lines.
DRAW_ORDER = [
    'hidden_smooth',
    'hidden_sharp',
    'visible_smooth',
    'visible_outline',
    'visible_sharp',
    'break_marks',
    'break_marks_short',
    'crop_outline',
]


def categories_for_view(view):
    """Draw order for one view.

    A section view omits hidden lines. The cut is the view; a hidden
    edge behind the plane is not part of it.
    """
    from kenforma.drawing.view.section import SectionView

    skip_hidden = isinstance(view, SectionView)
    for category in DRAW_ORDER:
        if skip_hidden and str(category).startswith('hidden_'):
            continue
        yield category


# ── Sheet and title block ────────────────────────────────────────────────────

#: Stroke around the sheet boundary.
SHEET_OUTLINE_STYLE = {
    'stroke':       COLOR_BLACK,
    'stroke_width': LINE_WIDTH_SHEET_OUTLINE,
    'fill':         'white',
}

#: Dimension lines, extension lines, arrowhead strokes. Y14.2 "thin."
DIMENSION_LINE_STYLE = {
    'stroke':       COLOR_BLACK,
    'stroke_width': LINE_WIDTH_DIMENSION,
}

#: Arrowhead fill. Y14.2 specifies filled arrowheads for the
#: "narrow filled" form used in most modern drawings.
ARROWHEAD_FILL = COLOR_BLACK


# ── Numeric formatting ───────────────────────────────────────────────────────

def fmt(x: float, precision: int = 3) -> str:
    """Format a number for SVG output: ``precision`` decimal places,
    trailing zeros trimmed, decimal point trimmed if no fractional part.
    Matches the formatting used in the Commit 2 minimal-SVG export so
    visual-regression tests stay simple."""
    s = f'{x:.{precision}f}'
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return s if s != '-0' else '0'


def fold_dasharray(projection: str) -> str:
    """The auxiliary fold line's dash, from the sheet standard.

    Projection is the proxy for the drawing standard: ``third_angle``
    means ASME, ``first_angle`` means ISO. A first-angle ASME sheet
    is misfiled until ``Sheet`` grows a standard field. This function
    does not add that field.

    ``third_angle`` is ASME: :data:`DASH_PHANTOM_ASME`, a thin phantom.
    ``first_angle`` is ISO 128-2 line type 05.1, the narrow long-dashed
    double-dotted line. Element lengths follow ISO 128-20 at the line
    width d = :data:`FOLD_LINE_WIDTH_MM`: long dash 24d, gap 3d, and a
    dot of 0.5d. ISO 128-20 calls a mark of at most half the line
    width a dot; 0.5d is that length. At d = 0.18 the string is
    ``24d 3d 0.5d 3d 0.5d 3d``.

    SVG, PDF, DXF and TikZ read this one string, the same way they
    read :data:`DASH_HIDDEN`. The fold is optional and off unless a
    view asks for it, so the string is not written into an export
    that has no fold line.
    """
    if projection == 'third_angle':
        return DASH_PHANTOM_ASME
    if projection == 'first_angle':
        d = FOLD_LINE_WIDTH_MM
        # ISO 128-20: long dash 24d, gap 3d, dot 0.5d. Twice, for 05.1.
        dot = 0.5 * d
        return ' '.join(
            fmt(value) for value in (24.0 * d, 3.0 * d, dot, 3.0 * d, dot, 3.0 * d))
    raise ValueError(
        f'Sheet projection must be third_angle or first_angle, '
        f'got {projection!r}.')
