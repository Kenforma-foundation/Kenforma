"""Lead rulings of 2026-09-25, as the one place those numbers live.

No clause numbers. ``docs/drawing-standards-conformance.md`` lists each
of these as a project rule, standard citation pending.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LetteringTable:
    """Minimum capital heights, millimetres.

    Labels may sit below the value floor. Drawing number and title are
    not ordinary values. Zone letters and numbers are their own row.
    """

    label_mm: float = 2.0
    value_ab_mm: float = 2.5
    value_cde_mm: float = 3.0
    drawing_number_abc_mm: float = 5.0
    drawing_number_de_mm: float = 6.0
    title_abc_mm: float = 5.0
    title_de_mm: float = 6.0
    zone_mm: float = 3.0


# Lead ruling 2026-09-25; verify against Y14.1/Y14.2 text
LETTERING_TABLE = LetteringTable()


@dataclass(frozen=True)
class TitleBlockPadding:
    """Insets, millimetres, measured to the ink box."""

    value_inset_mm: float = 1.0
    label_top_mm: float = 0.75
    label_left_mm: float = 0.75
    label_to_value_mm: float = 0.5


# Lead ruling 2026-09-25; verify against Y14.1/Y14.2 text
TITLE_BLOCK_PADDING = TitleBlockPadding()


@dataclass(frozen=True)
class CentrelineRules:
    """Revolved-axis ink, and the only two line weights on a sheet.

    ``overshoot_mm`` is past the outline in sheet millimetres, not
    model units. ``chain_dash`` is a long dash, a gap, a short dash,
    a gap. ``mark_gap_mm`` is the blank at the centre of a centre mark.
    Visible and outline use ``visible_width_mm``. Centre, dimension,
    extension, hatch and hidden use ``thin_width_mm``.
    """

    overshoot_mm: float = 3.0
    mark_gap_mm: float = 1.5
    chain_dash: str = '8 1.2 1.5 1.2'
    visible_width_mm: float = 0.6
    thin_width_mm: float = 0.3


# Lead ruling 2026-09-25; verify against Y14.1/Y14.2 text
CENTRELINE_RULES = CentrelineRules()


def _named_areas() -> tuple:
    """``(name, area mm²)`` for the inch sizes the table switches on."""
    inch = 25.4
    pairs = (
        ('A', 8.5 * inch, 11.0 * inch),
        ('B', 17.0 * inch, 11.0 * inch),
        ('C', 22.0 * inch, 17.0 * inch),
        ('D', 34.0 * inch, 22.0 * inch),
        ('E', 44.0 * inch, 34.0 * inch),
    )
    return tuple((name, w * h) for name, w, h in pairs)


def sheet_lettering_size(sheet) -> str:
    """``'A'`` … ``'E'`` for the lettering table.

    A named inch sheet is itself. ISO sizes fall in the same area
    bands (A4 with A, A3 with B, A2 with C, A1 with D, A0 with E)
    because a ``Sheet`` may not carry a name. The boundaries are the
    geometric means of the neighbouring inch areas.
    """
    if sheet is None:
        return 'B'
    area = float(sheet.width_mm) * float(sheet.height_mm)
    named = _named_areas()
    edges = [
        math.sqrt(named[i][1] * named[i + 1][1])
        for i in range(len(named) - 1)
    ]
    for (name, _area), edge in zip(named, edges):
        if area <= edge:
            return name
    return 'E'


# Lead ruling 2026-09-26
#: Title-block captions. Black, and the 3 mm floor that applies to
#: every title-block text. Not the 2.0 mm label row of the 2026-09-25
#: table, and not 2.5 mm.
CAPTION_HEIGHT_MM: float = 3.0


@dataclass(frozen=True)
class DimensionMargins:
    """Sheet millimetres, applied after the scale is chosen.

    The first dimension line stays at least ``first_line_mm`` off the
    object. Stacked dimension lines are ``stack_mm`` apart. An
    extension line starts ``extension_gap_mm`` from the object and
    runs ``extension_overshoot_mm`` past the dimension line. Text
    clears the dimension line's break, and other ink, by
    ``text_clearance_mm``. Measurements use ``tolerance_mm``.
    """

    first_line_mm: float = 10.0
    stack_mm: float = 6.0
    extension_gap_mm: float = 1.5
    extension_overshoot_mm: float = 3.0
    text_clearance_mm: float = 1.5
    tolerance_mm: float = 0.1


# Lead ruling 2026-09-26
DIMENSION_MARGINS = DimensionMargins()


# Lead ruling 2026-09-26
#: ISO 5455 preferred scales, ``(numerator, denominator)``, largest
#: first. Auto-scale uses the reductions and 1:1. Inch sheets also
#: allow 1:4 and 1:8, which are not on the preferred list.
ISO_5455_PREFERRED: tuple = (
    (50, 1), (20, 1), (10, 1), (5, 1), (2, 1),
    (1, 1),
    (1, 2), (1, 5), (1, 10), (1, 20), (1, 50),
    (1, 100), (1, 200), (1, 500), (1, 1000),
    (1, 2000), (1, 5000), (1, 10000),
)
INCH_SHEET_EXTRA_SCALES: tuple = ((1, 4), (1, 8))


# Lead ruling 2026-09-26
#: Zone letters skip I and O. Past Z the series is AA, BB, … and
#: those skip I and O as well.
ZONE_LETTER_SKIP: frozenset = frozenset('IO')


# Lead ruling 2026-09-26
METRIC_GENERAL_TOLERANCE: str = 'GENERAL TOLERANCES ISO 2768-m'
INCH_TOLERANCE_HEADING: str = 'UNLESS OTHERWISE SPECIFIED'


@dataclass(frozen=True)
class CuttingPlaneStyle:
    """The cutting-plane line for one sheet standard.

    Metric sheets use ISO 128: a thin long-dash-dot chain, thickened
    at the ends. Inch sheets use ASME Y14.2: a thick phantom chain
    (long-short-short) for the whole line. ``dash`` is an SVG
    dasharray in millimetres. ``end_length_mm`` of 0 means the whole
    line is the one weight; a positive length is the thick solid
    cap at each end.
    """

    standard: str
    width_mm: float
    dash: str
    end_width_mm: float
    end_length_mm: float
    dxf_linetype: str


# Lead ruling 2026-09-26. Long, gap, dot, gap.
ISO_128_CUTTING_PLANE = CuttingPlaneStyle(
    standard='ISO 128',
    width_mm=0.3,
    dash='10 2 0.6 2',
    end_width_mm=0.6,
    end_length_mm=8.0,
    dxf_linetype='DASHDOT',
)

# Lead ruling 2026-09-26. Long, gap, short, gap, short, gap.
ASME_Y14_2_CUTTING_PLANE = CuttingPlaneStyle(
    standard='ASME Y14.2',
    width_mm=0.6,
    dash='12 1.5 3 1.5 3 1.5',
    end_width_mm=0.6,
    end_length_mm=0.0,
    dxf_linetype='PHANTOM',
)


def cutting_plane_style_for(sheet) -> CuttingPlaneStyle:
    """ISO 128 on a metric sheet, ASME Y14.2 on an inch sheet.

    The same switch as the tolerance block: ``linear_unit`` IN, not
    the paper size. An ANSI B sheet that dimensions in millimetres
    is ISO.
    """
    from kenforma.drawing.layout.sheet_format import format_for

    unit = (format_for(sheet).linear_unit or 'MM').strip().upper()
    if unit in ('IN', 'INCH', 'INCHES'):
        return ASME_Y14_2_CUTTING_PLANE
    return ISO_128_CUTTING_PLANE


def _zone_alphabet() -> tuple:
    return tuple(
        ch for ch in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        if ch not in ZONE_LETTER_SKIP
    )


def zone_letters(n: int) -> tuple:
    """``n`` zone letters, A at the bottom.

    Single letters skip I and O. After the last of those, the next
    rows are AA, BB, and so on, still skipping I and O.
    """
    alphabet = _zone_alphabet()
    if not alphabet:
        return tuple('' for _ in range(max(0, n)))
    out = []
    count = max(0, int(n))
    width = 1
    index = 0
    while len(out) < count:
        if index >= len(alphabet):
            index = 0
            width += 1
        out.append(alphabet[index] * width)
        index += 1
    return tuple(out)


def sheet_is_inch(sheet) -> bool:
    """True for an ANSI A–E sheet (either orientation)."""
    if sheet is None:
        return True
    inch = 25.4
    named = (
        (8.5, 11.0), (17.0, 11.0), (22.0, 17.0),
        (34.0, 22.0), (44.0, 34.0),
    )
    w = float(sheet.width_mm)
    h = float(sheet.height_mm)
    for a, b in named:
        aw, bh = a * inch, b * inch
        if ((abs(w - aw) < 0.2 and abs(h - bh) < 0.2)
                or (abs(w - bh) < 0.2 and abs(h - aw) < 0.2)):
            return True
    return False


def scale_choices(sheet) -> tuple:
    """``(numerator, denominator)`` auto-scale may pick, largest first.

    Preferred ISO 5455 ratios at 1:1 and smaller. An inch sheet also
    allows 1:4 and 1:8.
    """
    pairs = [
        pair for pair in ISO_5455_PREFERRED
        if pair[0] / pair[1] <= 1.0 + 1e-12
    ]
    if sheet_is_inch(sheet):
        pairs.extend(INCH_SHEET_EXTRA_SCALES)
    pairs.sort(key=lambda pair: pair[0] / pair[1], reverse=True)
    # Equal ratios keep the preferred spelling (1:2 before a duplicate).
    seen = set()
    unique = []
    for pair in pairs:
        ratio = round(pair[0] / pair[1], 12)
        if ratio in seen:
            continue
        seen.add(ratio)
        unique.append(pair)
    return tuple(unique)


def format_scale_pair(numerator: int, denominator: int) -> str:
    """``'1:2'`` from ``(1, 2)``."""
    return f'{int(numerator)}:{int(denominator)}'


def scale_string_for_ratio(ratio: float, sheet=None) -> str:
    """The scale label whose multiplier is ``ratio``.

    A listed choice keeps that spelling. Any other positive ratio is
    its own reduced ``n:d``. A value that is not a scale raises
    ``ValueError``.
    """
    from fractions import Fraction

    value = float(ratio)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(
            f'scale ratio must be positive and finite, got {ratio!r}')
    for numerator, denominator in scale_choices(sheet):
        if abs((numerator / denominator) - value) < 1e-9:
            return format_scale_pair(numerator, denominator)
    frac = Fraction(value).limit_denominator(10000)
    if abs(float(frac) - value) > 1e-6:
        raise ValueError(f'scale ratio {ratio!r} is not a ratio')
    return format_scale_pair(frac.numerator, frac.denominator)


#: From this side length up a scale side is printed as a whole
#: number: ``:g`` and ``.4g`` would switch to exponent form
#: (``1e+06``) at a million and at ten thousand.
_SCALE_SIDE_WHOLE_FROM = 1e4


def _scale_side(side: float, spec: str) -> str:
    """One side of a sheet scale, ``side`` formatted with ``spec``
    below :data:`_SCALE_SIDE_WHOLE_FROM` and as a whole number from
    there up.

    A non-finite side (a reciprocal that overflowed to ``inf``) keeps
    ``format(side, spec)``, so ``5e-324`` still prints ``1:inf``. A
    formatted side that would print in exponent form (``.4g`` of
    ``9999.567`` is ``1e+04``) is rounded to a whole number instead.
    """
    if math.isfinite(side) and side >= _SCALE_SIDE_WHOLE_FROM:
        return f'{round(side):d}'
    text = format(side, spec)
    if math.isfinite(side) and 'e' in text.lower():
        return f'{round(side):d}'
    return text


def scale_value(scale) -> float:
    """``float(scale)``, with a float16 / float32 read as its own text.

    ``np.float32(0.1)`` is ``0.1``, not its float64 widening
    ``0.10000000149011612`` (#4433). The stored ratio
    (:func:`kenforma.drawing.sheet.parse_scale_ratio`) and the printed
    words (:func:`sheet_scale_words`) both read this one value, so
    ``np.float16(65504)`` stores, draws and prints ``65500`` rather than
    storing 65500 and printing ``65504:1`` (#4443 Drawings LOW-1).
    """
    value = float(scale)
    itemsize = getattr(getattr(scale, 'dtype', None), 'itemsize', 8)
    if itemsize < 8:
        value = float(str(scale))
    return value


def sheet_scale_words(scale, sheet=None) -> str:
    """The sheet scale as the title block and the fit warning print it.

    A string is the author's own spelling and is returned as written.
    A number follows ISO 5455 / ASME Y14.1 style and puts 1 on one
    side wherever that reads cleanly (Lead 2 Q1, #4348): ``0.8`` is
    ``1:1.25``, ``0.4`` is ``1:2.5``, ``2.5`` is ``2.5:1``. ``n == 1``
    is ``1:1``. A reduced integer pair is used only when neither side
    is a two-decimal 1-scale and the pair is not longer than the
    ``1:x`` / ``x:1`` ``.4g`` fallback (``0.75`` is ``3:4``; ``0.0123``
    stays ``1:81.3``, not ``123:10000``). A number that is not a
    scale, or whose reduced ratio is off by more than a millionth of
    itself, keeps that fallback. A string is stripped of surrounding
    blanks, so ``' 1:2 '`` prints ``1:2`` in the title block as it
    does in the fit warning. A side of 10000 or more is a whole
    number, never exponent form (``1e-6`` is ``1:1000000``, not
    ``1:1e+06``; a ``.4g`` side of ``9999.567`` is ``10000:1``, not
    ``1e+04:1``; #4354 UXC LOWs). A positive scale whose reciprocal
    is inf keeps the pre-#4358 ``1:inf`` spelling and does not raise.
    """
    if isinstance(scale, str):
        return scale.strip()
    try:
        value = scale_value(scale)
    except (TypeError, ValueError):
        return str(scale)
    if not math.isfinite(value) or value <= 0.0:
        return str(scale)
    if abs(value - 1.0) < 1e-9:
        return '1:1'
    if value < 1.0:
        inverse = 1.0 / value
        if not math.isfinite(inverse):
            return f'1:{inverse:g}'
        if abs(inverse - round(inverse, 2)) < 1e-9:
            return f'1:{_scale_side(inverse, "g")}'
    elif abs(value - round(value, 2)) < 1e-9:
        return f'{_scale_side(value, "g")}:1'
    side = 1.0 / value if value < 1.0 else value
    text = _scale_side(side, '.4g')
    fallback = f'1:{text}' if value < 1.0 else f'{text}:1'
    try:
        words = scale_string_for_ratio(value, sheet)
    except ValueError:
        words = ''
    if words:
        numerator, denominator = (int(part) for part in words.split(':'))
        if (numerator > 0 and denominator > 0
                and abs(numerator / denominator - value) <= 1e-6 * value
                and len(words) <= len(fallback)):
            return words
    return fallback


def view_scale_caption(view) -> str | None:
    """``SCALE 4:1`` when this view is not at the sheet scale, else ``None``.

    A view that inherits the sheet scale, or an unregistered view
    left at 1, has no second line. A multiplier that
    ``scale_string_for_ratio`` cannot spell also returns ``None``,
    so the view draws with no second line. ``scale_string_for_ratio``
    is the same formatter the title-block SCALE cell uses.
    """
    if view.scale is None:
        return None
    ratio = float(view.scale)
    if not math.isfinite(ratio) or ratio <= 0.0:
        return None
    sheet_scale = getattr(view, '_sheet_scale', None)
    if sheet_scale is not None:
        if abs(ratio - float(sheet_scale)) < 1e-9:
            return None
    elif abs(ratio - 1.0) < 1e-9:
        return None
    try:
        spelled = scale_string_for_ratio(
            ratio, getattr(view, '_sheet', None))
    except ValueError:
        return None
    return f'SCALE {spelled}'


def caption_emit_lines(view) -> list:
    """``(x, y, text, size)`` tuples the four backends emit.

    The title from ``label_draw_args``, then ``scale_caption`` one
    text-height below when that accessor returns a line. Empty when
    the view has no caption.
    """
    args = view.label_draw_args()
    if args is None:
        return []
    x, y, text, size = args
    lines = [(x, y, text, size)]
    extra = getattr(view, 'scale_caption', None)
    if callable(extra):
        scale = extra()
        if scale:
            lines.append((x, y - float(size), scale, size))
    return lines


def lettering_floor_mm(sheet, *, role: str, key: str | None = None) -> float:
    """The capital this row may not shrink below.

    ``role`` is ``'label'``, ``'value'``, ``'identifying'`` or
    ``'zone'``. ``key`` selects drawing number versus title when both
    are identifying; they share a height in the table.
    """
    table = LETTERING_TABLE
    if role == 'label':
        return table.label_mm
    if role == 'zone':
        return table.zone_mm
    size = sheet_lettering_size(sheet)
    if role == 'identifying' or key in ('drawing_number', 'title'):
        if key == 'title':
            small, large = table.title_abc_mm, table.title_de_mm
        else:
            small, large = (
                table.drawing_number_abc_mm, table.drawing_number_de_mm)
        if size in ('D', 'E'):
            return large
        return small
    if size in ('C', 'D', 'E'):
        return table.value_cde_mm
    return table.value_ab_mm
