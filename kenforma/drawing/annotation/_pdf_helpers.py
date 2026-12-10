"""
kenforma.drawing.annotation._pdf_helpers
========================================
Shared primitives for PDF rendering of annotations. Parallel to the
SVG ``_line_svg`` / ``_arrowhead_svg`` helpers in
``annotation/dimension.py``, but emitting through reportlab Canvas
calls instead of SVG fragment strings.

The geometry-computation code (``_compute_geometry``,
``_compute_leader_geometry``, etc.) is shared between backends —
this module only owns the emission step.

Coordinate frame
----------------
All these helpers assume the canvas is already in **sheet-mm scale**
(``canvas.scale(MM_TO_PT, MM_TO_PT)`` applied by ``PDFBackend.begin_drawing``).
Coordinates are interpreted directly as mm; line widths are mm.

Text rendering
--------------
PDF has bottom-left, Y-up origin natively — same as engineering
convention. No Y-flip transform around text (unlike SVG). Text reads
right-side-up by default. The only complication is angled text:
reportlab's ``Canvas.rotate(degrees)`` rotates the current transform
in mathematical CCW direction, matching SVG's ``rotate()`` semantics
in the engineering-Y-up frame.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


# ── Font registration ─────────────────────────────────────────────────────────

#: Default font name used for all PDF annotation text. Resolves at
#: import time to a TTF font with broad Unicode coverage if available
#: (DejaVu Sans on most Linux distros), or falls back to Helvetica.
#:
#: Why this matters: reportlab's built-in Helvetica uses WinAnsiEncoding
#: which lacks the diameter sign U+2300 (renders as a black square).
#: DejaVu Sans is freely-licensed and ships with most Linux + macOS;
#: Windows users typically have it via LibreOffice or can install
#: separately. On systems missing DejaVu, kenforma falls back to
#: Helvetica and the ⌀ symbol won't render correctly — a known
#: limitation, flagged in C2 followup work.
_FONT_NAME: str = 'Helvetica'
_BOLD_FONT_NAME: str = 'Helvetica-Bold'


def _register_default_font() -> None:
    """Try to register DejaVu Sans (broad Unicode support).
    Falls back to Helvetica's defaults if DejaVu isn't installed."""
    global _FONT_NAME, _BOLD_FONT_NAME
    import os
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont, TTFError

    # Common locations for DejaVu Sans across platforms.
    candidates = [
        ('DejaVuSans',     '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
        ('DejaVuSans-Bold','/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
        ('DejaVuSans',     '/usr/share/fonts/TTF/DejaVuSans.ttf'),
        ('DejaVuSans-Bold','/usr/share/fonts/TTF/DejaVuSans-Bold.ttf'),
        # macOS — Helvetica.ttc has wide unicode but is system-only
        # and the ttc format isn't reportlab-friendly.
        ('DejaVuSans',     '/Library/Fonts/DejaVuSans.ttf'),
        ('DejaVuSans-Bold','/Library/Fonts/DejaVuSans-Bold.ttf'),
        # Windows
        ('DejaVuSans',     'C:/Windows/Fonts/DejaVuSans.ttf'),
        ('DejaVuSans-Bold','C:/Windows/Fonts/DejaVuSans-Bold.ttf'),
    ]
    found_regular = False
    found_bold = False
    for name, path in candidates:
        if os.path.isfile(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                if name == 'DejaVuSans' and not found_regular:
                    _FONT_NAME = 'DejaVuSans'
                    found_regular = True
                elif name == 'DejaVuSans-Bold' and not found_bold:
                    _BOLD_FONT_NAME = 'DejaVuSans-Bold'
                    found_bold = True
            except TTFError:
                continue
    # If only regular found, use it for bold too (Helvetica fallback
    # for bold would mismatch styling more jarringly than a non-bold
    # rendering of bold-intended text).
    if found_regular and not found_bold:
        _BOLD_FONT_NAME = 'DejaVuSans'


_register_default_font()


# ── Line and arrowhead primitives ─────────────────────────────────────────────

def pdf_draw_line(canvas, p1: tuple, p2: tuple) -> None:
    """Stroke a line from p1 to p2 with the canvas's current settings."""
    canvas.line(p1[0], p1[1], p2[0], p2[1])


def pdf_draw_circle(canvas, cx: float, cy: float, radius: float) -> None:
    """Stroke a circle. Zero or negative radius is a no-op.

    Wave 229 leftover: the Y14.5 §1.8.12 origin
    symbol on a shop-sheet ``OriginDimension``.
    Overlay origin stays #846.
    """
    if radius <= 0:
        return
    canvas.circle(cx, cy, radius, stroke=1, fill=0)


def pdf_draw_arc(canvas, cx: float, cy: float, radius: float,
                 start_deg: float, end_deg: float) -> None:
    """Stroke one arc, sweeping **counter-clockwise from start to end**.

    The same contract as ``dxf_draw_arc``, ``tex_draw_arc`` and
    ``svg_arc_path``: one convention across four backends, so an arc
    handed to all four cannot come out as its own complement in one of
    them.

    reportlab wants the bounding box of the whole circle the arc
    belongs to, a start angle, and a signed *extent* — so the span is
    computed here and handed over as a positive extent, which is
    reportlab's counter-clockwise direction in the PDF's own Y-up
    frame. The canvas is already in that frame (the backend does not
    flip it, unlike SVG), so counter-clockwise means the same thing on
    both sides of this call.

    Zero or negative radius is a no-op, as is a zero sweep; a full
    circle is ``canvas.circle``.

    ``angular.py`` builds this same path inline and is not migrated
    here — see ``_svg_helpers`` for why.
    """
    span = (end_deg - start_deg) % 360.0
    if radius <= 0 or span == 0.0:
        return
    path = canvas.beginPath()
    path.arc(cx - radius, cy - radius, cx + radius, cy + radius,
             startAng=start_deg, extent=span)
    canvas.drawPath(path, stroke=1, fill=0)


def pdf_draw_arrowhead(canvas, *, tip: tuple,
                       u_inward: tuple, u_perp: tuple,
                       length: float, half_width: float) -> None:
    """Draw a filled triangular arrowhead.

    The arrowhead is a triangle with:
      - apex at ``tip``
      - base centred at ``tip + length * u_inward``
      - base running ``±half_width`` along ``u_perp``

    ``u_inward`` is a unit vector from the arrowhead's tip toward its
    base. ``u_perp`` is perpendicular to it.

    Filled with the current fill colour (callers typically set black);
    no stroke (the triangle's edges are sharp lines that anti-alias
    cleanly without an outline).

    The sign
    --------
    It used to be ``tip - length * u_inward``, contradicting the line
    above it, and every arrowhead in every PDF kenforma has produced
    since D3 was drawn on the wrong side of its tip — mirrored through
    the point it was supposed to be marking, ``2 * length`` away from
    where its SVG twin sits. Y14.2 puts an arrowhead's apex *on* the
    extension line with its body extending inward along the dimension
    line; PDF put the body outside, past the extension line.

    It survived because ``u_inward`` is spelled the same at every call
    site on both sides, so nothing disagreed in the source, and because
    the parity tests compare where an annotation is *placed* rather
    than what it draws. See ``TestArrowheadsPointTheSameWay`` in
    ``tests/test_drawing_backend_pdf.py``, which now compares the
    triangles themselves.
    """
    tx, ty = tip
    ux, uy = u_inward
    px, py = u_perp

    # Base centre, `length` along u_inward — which points tip → base.
    bx = tx + length * ux
    by = ty + length * uy
    # Base corners.
    c1x = bx + half_width * px
    c1y = by + half_width * py
    c2x = bx - half_width * px
    c2y = by - half_width * py

    p = canvas.beginPath()
    p.moveTo(tx, ty)
    p.lineTo(c1x, c1y)
    p.lineTo(c2x, c2y)
    p.close()
    canvas.drawPath(p, stroke=0, fill=1)


# ── Text emission ─────────────────────────────────────────────────────────────

def pdf_draw_text(canvas, x: float, y: float, text: str, *,
                  size: float, anchor: str = 'middle',
                  angle_deg: float = 0.0, bold: bool = False) -> None:
    """Draw a text string at ``(x, y)`` mm.

    Parameters
    ----------
    x, y
        Anchor position in mm.
    text
        Display string (already unicode; reportlab handles unicode
        directly with Helvetica for common glyphs including ⌀, °, ±).
    size
        Capital-letter height in mm (Decision 8 / Y14.2). Converted to
        the face's em at the ``setFont`` call so a 3.5 mm nominal is
        3.5 mm of capital, matching DXF TEXT group 40.
    anchor
        Horizontal anchor: ``'start'`` (left-edge), ``'middle'``
        (centred), or ``'end'`` (right-edge). Matches SVG's
        ``text-anchor`` attribute names.
    angle_deg
        Rotation in degrees (CCW positive, math convention) around
        the anchor point.
    bold
        Use Helvetica-Bold instead of Helvetica.

    Implementation note: reportlab's ``Canvas.drawString`` always uses
    'start' anchoring (left edge at x). For 'middle' and 'end' we
    measure the string width and shift the x position. Saves and
    restores canvas state to scope the rotation.
    """
    from kenforma.drawing.backend._styles import lettering_em_size

    font = _BOLD_FONT_NAME if bold else _FONT_NAME
    em = lettering_em_size(size)
    canvas.saveState()
    canvas.translate(x, y)
    if angle_deg != 0.0:
        canvas.rotate(angle_deg)
    canvas.setFont(font, em)
    canvas.setFillColorRGB(0, 0, 0)

    if anchor == 'middle':
        width = canvas.stringWidth(text, font, em)
        canvas.drawString(-width / 2.0, 0, text)
    elif anchor == 'end':
        width = canvas.stringWidth(text, font, em)
        canvas.drawString(-width, 0, text)
    else:
        canvas.drawString(0, 0, text)

    canvas.restoreState()


# ── Dimension-line style setup ────────────────────────────────────────────────

def pdf_setup_dimension_style(canvas) -> None:
    """Apply the standard dimension-line style (Y14.2 thin black) to
    the canvas. Subsequent stroke calls render at this style until
    the next state change."""
    from kenforma.drawing.backend._styles import (
        DIMENSION_LINE_STYLE,
    )
    from kenforma.drawing.backend.pdf import _hex_to_rgb

    canvas.setStrokeColorRGB(*_hex_to_rgb(DIMENSION_LINE_STYLE['stroke']))
    canvas.setLineWidth(DIMENSION_LINE_STYLE['stroke_width'])
    canvas.setFillColorRGB(0, 0, 0)    # for arrowheads
    canvas.setDash([])                  # solid
