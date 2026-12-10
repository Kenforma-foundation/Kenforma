"""
kenforma.drawing.annotation._latex_helpers
==========================================
TikZ drawing primitives — Phase D5.7. The twin of ``_pdf_helpers``.

Deliberately the same shape as that module, argument for argument, so
that an ``_emit_*_latex`` reads as a transliteration of its
``_emit_*_pdf`` and a reviewer can diff the two by eye. Where the two
differ, the difference is a fact about the format rather than a choice:
reportlab has a stateful canvas and TikZ has per-path options, so the
style that ``pdf_setup_dimension_style`` sets once is passed to each
call here instead.

Coordinates are sheet millimetres throughout, and the document sets
``x=1mm, y=1mm`` on its ``tikzpicture``, so a coordinate written here is
a millimetre on the sheet. No Y-flip: TikZ's origin is bottom-left with
Y up, the same engineering convention reportlab uses, which is why the
PDF backend needs no flip either and the SVG backend does.

Text
----
``tex_draw_text`` places the **baseline** at ``(x, y)`` and anchors
horizontally, matching ``pdf_draw_text`` and SVG's ``text-anchor``. That
is ``anchor=base`` / ``base west`` / ``base east`` on a node with zero
inner separation — TikZ node anchors otherwise position a bounding box,
which would put text a hair off from where the other two backends put
it, and the placement-parity test would be measuring the wrong thing.

Font size is given in millimetres as a **capital-letter height**
(Decision 8 / Y14.2) and converted to the em ``\\fontsize`` wants, so a
caller asking for ``DIM_TEXT_HEIGHT`` gets the same physical letter the
other three backends set. Identifying title-block fields (title,
drawing number, customer), the secondary values (author, date,
scale, projection), the leftover captions that pack at 5.0 mm
(CUSTOMER, TITLE, DRAWN, DATE, SHEET SIZE, SCALE, PROJECTION,
DRAWING NO., NOTES), and the leftover-4 note lines pass
``capital_height=True`` at 5.0 mm. REV still passes False — that
row stays em-sized because the wrap is budgeted as em. ``SHEET n OF m``
passes True at 3.0 mm capital (about 4.10 mm em): the phrase does not
fit the sheet-size column at 5.0 mm capitals, and the block does not
grow to make it. See
``kenforma.drawing.layout.title_block.LEAD_Y14_1_READING``.

Escaping
--------
Everything user-authored goes through ``tex_escape``. A drawing title
containing ``&``, a note containing ``%``, a part identifier containing
``_`` — each is ordinary in kenforma and each is a syntax error or a
silent truncation in TeX. This is the LaTeX analogue of SVG's
``_xml_escape``, and it is not optional anywhere text reaches the page.
"""

from __future__ import annotations

import logging
import math
import re

from kenforma.drawing.backend._styles import fmt


logger = logging.getLogger(__name__)


#: TeX's ten special characters, and what each becomes in text mode.
#:
#: Three of them cannot be escaped with a backslash — ``\\`` is a line
#: break, ``\~`` and ``\^`` are accents needing an argument — so they go
#: through ``\textbackslash`` and the two ``\textasciiX`` commands.
#: ``%`` is the one that bites hardest: unescaped it comments out the
#: rest of the line, so a note containing one would silently swallow
#: whatever followed it rather than failing — and the document still
#: compiles.
_TEX_ESCAPES = {
    '\\': r'\textbackslash{}',
    '&':  r'\&',
    '%':  r'\%',
    '$':  r'\$',
    '#':  r'\#',
    '_':  r'\_',
    '{':  r'\{',
    '}':  r'\}',
    '~':  r'\textasciitilde{}',
    '^':  r'\textasciicircum{}',
}

#: One pass over all ten, rather than ten sequential ``str.replace``
#: calls.
#:
#: Sequential replacement is wrong here and not subtly: three of the
#: replacements above *contain* ``{`` and ``}``, so by the time the
#: loop reached the brace entries it would escape the braces its own
#: earlier substitutions had just inserted, and ``C:\x`` came out as
#: ``C:\textbackslash\{\}x`` — which prints the literal text
#: "textbackslash{}" on the sheet. Caught by
#: ``tests/test_drawing_backend_latex.py::TestEscaping``, which is why
#: that class enumerates all ten rather than spot-checking.
_SPECIALS_RE = re.compile('[' + re.escape(''.join(_TEX_ESCAPES)) + ']')


#: Non-ASCII characters pdfLaTeX cannot set as themselves, and what to
#: set instead.
#:
#: This is the second half of the escaping problem and the harder one.
#: TeX's ten specials are a syntax issue; these are a *coverage* issue,
#: and pdfLaTeX's answer to an uncovered character is not a box in the
#: output — it is
#:
#:     LaTeX Error: Unicode character ⌀ (U+2300) not set up for use
#:     with LaTeX.
#:
#: and no document at all. Design doc §11.7. A drawing whose notes say
#: "4 x ⌀.375 holes" — which `drawings/bracket_gdt.kendraw` does say —
#: would otherwise be unreleasable, and the author would have no way to
#: know why.
#:
#: The diameter entry is taken from the symbol registry rather than
#: written out, so the two cannot disagree about how a diameter sign is
#: spelled in TeX. The registry's own docstring anticipated the LaTeX
#: backend reading its `'latex'` entries; it reads them here, at the
#: one chokepoint every string on the sheet passes through, rather than
#: at each of the dozen places a glyph could enter.
def _unicode_map() -> dict:
    from kenforma.drawing.annotation._symbols import DIAMETER_SYMBOL

    mapping = {
        DIAMETER_SYMBOL['svg']: DIAMETER_SYMBOL['latex'] + '{}',
        '°': r'\textdegree{}',
        '±': r'\textpm{}',
        '×': r'\texttimes{}',
        '–': '--',
        '—': '---',
        '‘': "`", '’': "'",
        '“': "``", '”': "''",
        ' ': '~',
        '…': r'\ldots{}',
    }
    # The fourteen Y14.5 characteristic glyphs and the two material
    # modifiers degrade to their ASCII abbreviations rather than to a
    # LaTeX command, because on a released sheet they are *drawn* by
    # the symbol library and must never be set as text at all. Reaching
    # one here means an annotation put a glyph in a text run, and the
    # ASCII form is the honest thing to print while that is fixed.
    from kenforma.drawing.annotation.gdt import (
        CHARACTERISTIC_GLYPHS, Modifier,
    )
    for characteristic, glyph in CHARACTERISTIC_GLYPHS.items():
        mapping[glyph] = characteristic.value
    for modifier in (Modifier.MMC, Modifier.LMC):
        mapping[modifier.glyph] = modifier.ascii
    return mapping


#: Built once, lazily, because it reads two sibling modules.
_UNICODE_TO_TEX: dict = {}

#: Characters outside ASCII that pdfLaTeX sets natively under
#: ``T1`` + ``textcomp``, so the escaper leaves them alone: Latin-1
#: Supplement through Latin Extended-B, U+00A0–U+024F.
#:
#: Measured, not assumed — "naïve café Müller señor Łódź Ångström ß æ
#: œ" compiles clean under the preamble ``LaTeXBackend`` emits. The
#: distinction that matters is between characters kenforma *generates*
#: (⌀, °, ±, the Y14.5 glyphs), which are mapped above so their TeX
#: spelling is pinned and tested, and characters an *author types* in a
#: customer name or a note, which are not kenforma's to enumerate and
#: should simply work.
_PASSTHROUGH_RANGE = (0x00A0, 0x024F)

#: What a non-ASCII character outside both the map and the range
#: becomes. Visible on the sheet rather than silently dropped, and
#: logged, because a character that vanished from a vendor drawing
#: without a trace is worse than one that shows up as a question mark
#: and gets asked about.
UNMAPPED_REPLACEMENT: str = '?'


def tex_escape(text) -> str:
    """Make ``text`` safe to place in a TeX document.

    Two passes, in this order:

    1. **TeX's ten special characters**, which are a syntax problem.
       One regex pass, so a replacement cannot be re-escaped by a
       later one — see ``_SPECIALS_RE``.
    2. **Non-ASCII**, which is a coverage problem — see
       ``_UNICODE_TO_TEX``. Mapped characters become their LaTeX
       command; Latin letters in ``_PASSTHROUGH_RANGE`` are left alone
       because pdfLaTeX sets them; anything else becomes
       ``UNMAPPED_REPLACEMENT`` and is logged at WARNING with its code
       point, because the alternative is a compile that fails with
       TeX's error instead of the drawing's.

    ``None`` becomes the empty string, matching ``_xml_escape``'s
    handling on the SVG side — a missing metadata slot is blank, not
    the word "None".
    """
    if text is None:
        return ''
    out = _SPECIALS_RE.sub(lambda m: _TEX_ESCAPES[m.group()], str(text))

    if out.isascii():
        return out

    if not _UNICODE_TO_TEX:
        _UNICODE_TO_TEX.update(_unicode_map())

    pieces = []
    for char in out:
        if char.isascii():
            pieces.append(char)
        elif char in _UNICODE_TO_TEX:
            pieces.append(_UNICODE_TO_TEX[char])
        elif _PASSTHROUGH_RANGE[0] <= ord(char) <= _PASSTHROUGH_RANGE[1]:
            pieces.append(char)
        else:
            logger.warning(
                'No LaTeX spelling for %r (U+%04X) in drawing text %r; '
                'it is drawn as %r. Add it to _latex_helpers._unicode_map '
                'if it should be typeset.',
                char, ord(char), text, UNMAPPED_REPLACEMENT,
            )
            pieces.append(UNMAPPED_REPLACEMENT)
    return ''.join(pieces)


# ── Line and arrowhead primitives ─────────────────────────────────────────────

def tex_draw_line(backend, p1: tuple, p2: tuple, *,
                  width_mm: float | None = None,
                  dash: str | None = None) -> None:
    """Stroke a line from ``p1`` to ``p2``.

    ``width_mm`` defaults to the dimension-line weight, which is what
    almost every caller wants; ``dash`` takes a TikZ dash pattern.
    """
    backend.emit_line(f'  \\draw[{_stroke_options(width_mm, dash)}] '
                      f'{_point(p1)} -- {_point(p2)};')


def tex_draw_polyline(backend, points, *,
                      width_mm: float | None = None,
                      dash: str | None = None) -> None:
    """Stroke a connected run of points. Fewer than two is a no-op."""
    points = list(points)
    if len(points) < 2:
        return
    path = ' -- '.join(_point(p) for p in points)
    backend.emit_line(
        f'  \\draw[{_stroke_options(width_mm, dash)}] {path};')


def tex_draw_arrowhead(backend, *, tip: tuple,
                       u_inward: tuple, u_perp: tuple,
                       length: float, half_width: float) -> None:
    """Draw a filled triangular arrowhead.

    Same construction as ``pdf_draw_arrowhead`` — apex at ``tip``, base
    centred ``length`` back along ``u_inward`` and running
    ``±half_width`` along ``u_perp`` — and deliberately not TikZ's own
    arrow tips. An ``arrows.meta`` tip is sized in its own units and
    placed by its own rules, so it would land in a slightly different
    place than the other two backends put theirs, and the difference
    would show up as a mysterious failure in the placement-parity test
    rather than as a decision anybody made.
    """
    tx, ty = tip
    ux, uy = u_inward
    px, py = u_perp

    bx = tx - length * ux
    by = ty - length * uy
    c1 = (bx + half_width * px, by + half_width * py)
    c2 = (bx - half_width * px, by - half_width * py)

    backend.emit_line(
        f'  \\fill[black] {_point(tip)} -- {_point(c1)} -- '
        f'{_point(c2)} -- cycle;')


def tex_draw_circle(backend, cx: float, cy: float, radius: float, *,
                    width_mm: float | None = None,
                    fill_white: bool = False) -> None:
    """Stroke a circle. Zero or negative radius is a no-op.

    ``fill_white`` fills before stroking, for a circle that has to hide
    what is behind it — a balloon's number over its own leader. SVG and
    PDF get that from draw order and an explicit fill; TikZ needs it
    said, the same asymmetry ``tex_draw_text``'s ``fill_background``
    exists for.
    """
    if radius <= 0:
        return
    command = '\\filldraw[fill=white, ' if fill_white else '\\draw['
    backend.emit_line(
        f'  {command}{_stroke_options(width_mm, None)}] '
        f'({fmt(cx)},{fmt(cy)}) circle ({fmt(radius)});')


def tex_draw_arc(backend, cx: float, cy: float, radius: float,
                 start_deg: float, end_deg: float, *,
                 width_mm: float | None = None) -> None:
    """Stroke one arc, sweeping **counter-clockwise from start to end**.

    The same contract as ``dxf_draw_arc``, ``pdf_draw_arc`` and
    ``svg_arc_path``: one convention across four backends, so an arc
    handed to all four cannot come out as its own complement in one of
    them. TikZ's own ``arc`` operation wants a start point and a pair
    of angles, so the start point is computed here rather than asked
    for — a caller that had to supply both would be a caller that
    could supply a point off the circle.

    Zero or negative radius is a no-op, as ``tex_draw_circle``. A zero
    sweep is a no-op too; a full circle is ``tex_draw_circle``.

    ``angular.py`` writes this same ``arc[...]`` line inline and is not
    migrated here — see ``_svg_helpers`` for why.
    """
    span = (end_deg - start_deg) % 360.0
    if radius <= 0 or span == 0.0:
        return
    x0 = cx + radius * math.cos(math.radians(start_deg))
    y0 = cy + radius * math.sin(math.radians(start_deg))
    backend.emit_line(
        f'  \\draw[{_stroke_options(width_mm, None)}] '
        f'({fmt(x0)},{fmt(y0)}) '
        f'arc[start angle={fmt(start_deg)}, '
        f'end angle={fmt(start_deg + span)}, radius={fmt(radius)}];')


def tex_draw_polygon(backend, points, *, fill: bool = True,
                     width_mm: float | None = None) -> None:
    """Draw a closed polygon, filled black by default."""
    points = list(points)
    if len(points) < 3:
        return
    path = ' -- '.join(_point(p) for p in points)
    if fill:
        backend.emit_line(f'  \\fill[black] {path} -- cycle;')
    else:
        backend.emit_line(
            f'  \\draw[{_stroke_options(width_mm, None)}] '
            f'{path} -- cycle;')


# ── Text emission ─────────────────────────────────────────────────────────────

#: TikZ node anchors for the three SVG ``text-anchor`` values. ``base``
#: rather than ``center`` / ``west`` / ``east`` because the other two
#: backends place the text's *baseline* at the given point.
_ANCHORS = {
    'middle': 'base',
    'start':  'base west',
    'end':    'base east',
}


def tex_draw_text(backend, x: float, y: float, text: str, *,
                  size: float, anchor: str = 'middle',
                  angle_deg: float = 0.0, bold: bool = False,
                  escape: bool = True,
                  fill_background: bool = False,
                  capital_height: bool = True) -> None:
    """Draw a text string with its baseline at ``(x, y)`` mm.

    Parameters mirror ``pdf_draw_text``. Two are new:

    ``escape``
        On by default. Pass False only for a string this module's caller
        built out of TeX itself, which in practice means nothing — every
        text on a sheet is authored by a person or formatted from a
        number.
    ``fill_background``
        A white box behind the glyphs, for a dimension value sitting on
        its own dimension line (Y14.2 breaks the line for the value).
        SVG and PDF get this from draw order; TikZ needs it said.

    ``capital_height``
        On by default. ``size`` is then a Y14.2 capital height and is
        converted to the em ``\\fontsize`` wants. Identifying
        title-block fields, secondary values, leftover values, and
        the leftover captions that pack at 5.0 mm pass True at
        5.0 mm. ``SHEET n OF m`` passes True at 3.0 mm capital.
        REV still passes False so its em-budgeted wrap holds the
        draft marking.

    The baseline skip is 1.2× the (possibly converted) size, which is
    TeX's own default ratio. Nothing here sets more than one line, so
    it only has to be a legal value rather than a considered one.
    """
    from kenforma.drawing.backend._styles import lettering_em_size

    body = tex_escape(text) if escape else str(text)
    if not body:
        return

    em = lettering_em_size(size) if capital_height else size
    options = [
        f'font=\\fontsize{{{fmt(em)}mm}}{{{fmt(em * 1.2)}mm}}'
        f'\\selectfont' + (r'\bfseries' if bold else '') + r'\sffamily',
        f'anchor={_ANCHORS.get(anchor, "base")}',
        'inner sep=0pt',
        'outer sep=0pt',
        'text=black',
    ]
    if angle_deg:
        options.append(f'rotate={fmt(angle_deg)}')
    if fill_background:
        # A little padding, or the glyphs touch the line they are
        # covering. 0.3 mm matches what the SVG value box leaves.
        options.append('fill=white')
        options.append('inner xsep=0.3mm')

    backend.emit_line(
        f'  \\node[{", ".join(options)}] at ({fmt(x)},{fmt(y)}) {{{body}}};')


# ── Style ─────────────────────────────────────────────────────────────────────

def dimension_stroke_mm() -> float:
    """The Y14.2 thin weight, shared with the other two backends.

    ``pdf_setup_dimension_style`` sets this on a stateful canvas once
    per annotation. TikZ has no such state to set, so callers pass it
    per path — and get it from here rather than from a literal, so the
    three backends cannot drift.
    """
    from kenforma.drawing.backend._styles import DIMENSION_LINE_STYLE
    return DIMENSION_LINE_STYLE['stroke_width']


def _stroke_options(width_mm: float | None, dash: str | None) -> str:
    width = dimension_stroke_mm() if width_mm is None else width_mm
    options = [f'line width={fmt(width)}mm', 'black']
    if dash:
        options.append(dash)
    return ', '.join(options)


def _point(p: tuple) -> str:
    return f'({fmt(p[0])},{fmt(p[1])})'


def dash_pattern(dasharray) -> str | None:
    """Turn an SVG ``stroke-dasharray`` into a TikZ ``dash pattern``.

    ``_styles`` states hidden-line dashes once, in millimetres, as an
    SVG dasharray. Rather than adding a parallel TikZ spelling of the
    same numbers — which is how the two would come to disagree about
    what a hidden line looks like — this reads that one.

    Returns None for a solid line, and for anything with an odd number
    of entries: SVG cycles an odd dasharray so on and off swap each
    pass, which TikZ has no equivalent for, and quietly drawing
    something else would be worse than drawing it solid.
    """
    if not dasharray:
        return None
    parts = str(dasharray).replace(',', ' ').split()
    if len(parts) < 2 or len(parts) % 2 != 0:
        return None
    pairs = []
    for index in range(0, len(parts), 2):
        pairs.append(f'on {parts[index]}mm off {parts[index + 1]}mm')
    return 'dash pattern=' + ' '.join(pairs)
