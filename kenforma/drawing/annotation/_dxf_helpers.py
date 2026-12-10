"""
kenforma.drawing.annotation._dxf_helpers
=========================================
DXF R12 drawing primitives — the fourth backend's vocabulary, alongside
``_pdf_helpers`` and ``_latex_helpers``.

R12, and what it cannot do
--------------------------
Andrew's D6 Q2: R12 first, dimensions exploded to lines and text. R12 is
what every CAM package reads, and R2013 with true ``DIMENSION`` entities
stays available later — the backend ABC does not constrain the document
type. Measured against ezdxf 1.4.4
(``docs/phase-d6-dxf-design.md`` §1): ``LWPOLYLINE``, ``MTEXT``,
``SPLINE``, ``ELLIPSE`` and ``HATCH`` are all R2000+ and unavailable;
``SOLID`` takes three or four points and no more.

**Line weight is the one that shapes this module.** Y14.2 wants a
visible outline heavier than a dimension line, and R12 has no lineweight
attribute — group 370 is R2000+ and ezdxf drops it on write, verified in
the written file. What survives is ``POLYLINE`` constant width (groups
40/41). So every stroked primitive here is a width-carrying
``POLYLINE``, including the ones that would more naturally be a ``LINE``:
one decision, made once, rather than a weight quietly lost per caller.

The exception is ``CIRCLE`` and ``ARC``, which cannot carry width at
all. They are drawn at the default weight and that is a real, small loss
against SVG and LaTeX — recorded here rather than left for a reader of
the output to wonder about.

Text
----
``ascii_glyphs`` is True on this backend (Andrew's Q1), so a feature
control frame arrives here already degraded to ``POS`` and ``M`` rather
than ⌖ and Ⓜ. R12 *can* carry the Unicode — ezdxf writes the
``\\U+2300`` escapes correctly on ``saveas`` — but a classic SHX font on
the receiving end has no glyph for U+2300 and draws a box, which is the
same reason the PDF backend degrades.

``MTEXT`` does not exist in R12, so a multi-line string becomes one
``TEXT`` per line, pitched by the caller. Nothing in the drawing package
hands a newline down today; the split is here so that the day something
does, it does not silently emit a literal ``\\n``.
"""

from __future__ import annotations

import math

#: Layer every entity lands on. One layer, deliberately: R12 layers are
#: available and useful, but which layers a vendor's CAM expects is a
#: question nobody has asked yet, and a guess would be a convention to
#: unpick later rather than a feature.
DXF_LAYER: str = 'KENFORMA'

#: Linetype names ezdxf's ``setup=True`` provides, mapped from the
#: dash patterns ``_styles`` names.
DXF_LINETYPE_SOLID: str = 'Continuous'
DXF_LINETYPE_HIDDEN: str = 'HIDDEN'
DXF_LINETYPE_CENTER: str = 'CENTER'

#: The three glyphs DXF has had a native control code for since R12,
#: mapped to it. ``%%c`` is what an AutoCAD-lineage reader turns into ⌀
#: with whatever its own font uses; the alternative is the R12
#: ``\U+2300`` escape, which is correct — ezdxf writes and decodes it —
#: and which a classic SHX font has no glyph for. Measured: ezdxf's own
#: matplotlib viewer draws the escape as the literal text ``\U+2300``,
#: which is what a naive reader does with it.
#:
#: This is Andrew's Q1 answered one better rather than differently. He
#: settled that DXF degrades like PDF; the Y14.5 characteristics and
#: modifiers have no control code and do degrade to ASCII, through
#: ``ascii_glyphs``. These three have one, so they keep their meaning
#: instead of losing it.
_CONTROL_CODES = {
    '\u2300': '%%c',      # ⌀ diameter
    '\u00b0': '%%d',      # ° degree
    '\u00b1': '%%p',      # ± plus/minus
}

#: Y14.5 hole-callout marks that have no DXF control code. Mapped to
#: the lettered abbreviations a shop drawing already letters when the
#: glyph is unavailable (ASME Y14.5 practice). These four are absent
#: from the pinned R12 fixtures, so the shared encoder may rewrite
#: them without moving ``R12_SHA256``. The times glyph ``×`` (U+00D7)
#: stays unmapped here: ``bracket.kendraw`` prints it, and rewriting
#: it would move that pin.
_Y14_5_ASCII = {
    '\u2334': 'CBORE',    # ⌴ counterbore
    '\u2335': 'CSK',      # ⌵ countersink
    '\u21A7': 'DP',       # ↧ depth
    '\u2332': 'TPR',      # ⌲ conical taper (Y14.5 §2.13)
}


def dxf_text_encode(text) -> str:
    """``text`` with DXF control codes and Y14.5 lettered abbreviations.

    Applied to every string this backend draws, author-written notes
    included: a note reading ``4 x ⌀.375 holes`` is the author's, not
    the symbol registry's, and it has the same problem.
    """
    out = str(text)
    for glyph, code in _CONTROL_CODES.items():
        out = out.replace(glyph, code)
    for glyph, letters in _Y14_5_ASCII.items():
        out = out.replace(glyph, letters)
    return out


def dxf2013_text_encode(text) -> str:
    """R2013 text: the shared encoder, plus glyphs that stay on R12.

    ``×`` and the title-block em dash are left on the R12 path so the
    pinned fixture bytes do not move. R2013 readers get ASCII.
    """
    return (
        dxf_text_encode(text)
        .replace('\u00d7', 'X')
        .replace('\u2014', '-')
    )


#: Text height is given in mm like everywhere else in this package.
#: R12 ``TEXT`` takes a height and a rotation and places by an alignment
#: point, which is enough for all three anchors the other backends use.
_ALIGNMENT = {
    'start':  'LEFT',
    'middle': 'CENTER',
    'end':    'RIGHT',
}


def _msp(backend):
    """The modelspace every primitive draws into."""
    return backend.modelspace


def _attribs(backend, *, linetype: str = None) -> dict:
    out = {'layer': getattr(backend, 'dxf_layer', DXF_LAYER)}
    if linetype:
        out['linetype'] = linetype
    lineweight = getattr(backend, 'dxf_lineweight', None)
    if lineweight is not None:
        out['lineweight'] = int(lineweight)
    return out


def dxf_draw_line(backend, p1: tuple, p2: tuple, *,
                  width_mm: float = None,
                  linetype: str = None) -> None:
    """Stroke a line from ``p1`` to ``p2``.

    A two-vertex ``POLYLINE`` rather than a ``LINE``, because only
    ``POLYLINE`` carries the width R12 otherwise drops. See the module
    docstring.
    """
    dxf_draw_polyline(backend, (p1, p2), width_mm=width_mm,
                      linetype=linetype)


def dxf_draw_polyline(backend, points, *,
                      width_mm: float = None,
                      linetype: str = None,
                      close: bool = False) -> None:
    """Stroke a connected run of points. Fewer than two is a no-op."""
    points = [(float(x), float(y)) for x, y in points]
    if len(points) < 2:
        return

    if width_mm is None:
        from kenforma.drawing.annotation._latex_helpers import (
            dimension_stroke_mm,
        )
        width_mm = dimension_stroke_mm()

    attribs = _attribs(backend, linetype=linetype)
    attribs['default_start_width'] = float(width_mm)
    attribs['default_end_width'] = float(width_mm)
    _msp(backend).add_polyline2d(points, close=close, dxfattribs=attribs)


def dxf_draw_circle(backend, cx: float, cy: float, radius: float, *,
                    linetype: str = None) -> None:
    """A true ``CIRCLE`` entity. Zero or negative radius is a no-op.

    No width: R12's ``CIRCLE`` has no way to carry one. The entity is
    the point of the exercise — a circle here is a drill cycle to the
    CAM package reading it, where a 32-vertex polyline is 32 moves.
    """
    if radius <= 0:
        return
    _msp(backend).add_circle((float(cx), float(cy)), float(radius),
                             dxfattribs=_attribs(backend, linetype=linetype))


def dxf_draw_arc(backend, cx: float, cy: float, radius: float,
                 start_angle: float, end_angle: float, *,
                 linetype: str = None) -> None:
    """A true ``ARC`` entity, angles in degrees CCW.

    R12's ``ARC`` sweeps counter-clockwise from start to end, which is
    the convention :class:`~kenforma.drawing.view._hidden_line.ProjectedCurve`
    already normalises to — so the angles pass straight through.
    """
    if radius <= 0:
        return
    _msp(backend).add_arc(
        (float(cx), float(cy)), float(radius),
        float(start_angle), float(end_angle),
        dxfattribs=_attribs(backend, linetype=linetype))


def dxf_draw_arrowhead(backend, *, tip: tuple,
                       u_inward: tuple, u_perp: tuple,
                       length: float, half_width: float) -> None:
    """A filled triangular arrowhead, as a ``SOLID``.

    The same construction as ``pdf_draw_arrowhead`` and
    ``tex_draw_arrowhead``: apex at ``tip``, base centred ``length``
    back along ``u_inward`` and running ``±half_width`` along
    ``u_perp``. Kept identical rather than delegated to a DXF arrow
    convention, for the reason the TikZ one gives — an arrow tip sized
    by its own rules lands somewhere slightly different, and three
    backends drawing the same sheet differently is the thing this
    package spends most of its care avoiding.
    """
    tx, ty = tip
    ux, uy = u_inward
    px, py = u_perp
    bx, by = tx + length * ux, ty + length * uy
    dxf_draw_solid(backend, [
        (tx, ty),
        (bx + half_width * px, by + half_width * py),
        (bx - half_width * px, by - half_width * py),
    ])


def dxf_draw_solid(backend, points) -> None:
    """A filled triangle or quadrilateral.

    R12's ``SOLID`` takes three or four points and refuses more, so
    anything larger is fanned into triangles from its first vertex. The
    fan is correct for a convex polygon and wrong for a concave one —
    and every filled shape this package draws is a triangle, so the fan
    is a guard rather than a general polygon filler. A caller that needs
    a concave fill needs a real triangulation, and should be told so
    rather than handed a plausible wrong picture.
    """
    points = [(float(x), float(y)) for x, y in points]
    if len(points) < 3:
        return
    if len(points) <= 4:
        _msp(backend).add_solid(points, dxfattribs=_attribs(backend))
        return
    if not _is_convex(points):
        raise ValueError(
            f'dxf_draw_solid was given a {len(points)}-point concave '
            f'polygon. R12 SOLID holds four points, and fanning a concave '
            f'outline from one vertex fills outside it — a wrong picture '
            f'that looks right. Triangulate before calling.')
    first = points[0]
    for i in range(1, len(points) - 1):
        _msp(backend).add_solid([first, points[i], points[i + 1]],
                                dxfattribs=_attribs(backend))


def _is_convex(points) -> bool:
    """True if the polygon turns the same way at every vertex."""
    sign = 0
    n = len(points)
    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        cx, cy = points[(i + 2) % n]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) < 1e-12:
            continue
        turn = 1 if cross > 0 else -1
        if sign == 0:
            sign = turn
        elif turn != sign:
            return False
    return True


def dxf_draw_polygon(backend, points, *, fill: bool = True,
                     width_mm: float = None) -> None:
    """A closed polygon, filled black by default."""
    points = list(points)
    if len(points) < 3:
        return
    if fill:
        dxf_draw_solid(backend, points)
    else:
        dxf_draw_polyline(backend, points, width_mm=width_mm, close=True)


def dxf_draw_text(backend, x: float, y: float, text: str, *,
                  size: float, anchor: str = 'middle',
                  angle_deg: float = 0.0, bold: bool = False) -> None:
    """Draw text with its baseline at ``(x, y)`` mm.

    ``bold`` is accepted and ignored: R12 has one text style, and
    faking weight by drawing the string twice at an offset is the kind
    of trick that looks fine on screen and cuts twice in CAM. The other
    three backends keep the emphasis; DXF's consumer does not read it.
    """
    if text is None or not str(text):
        return

    from ezdxf.enums import TextEntityAlignment

    alignment = getattr(TextEntityAlignment,
                        _ALIGNMENT.get(anchor, 'LEFT'))
    encode = getattr(backend, 'encode_text', None) or dxf_text_encode
    # Every Unicode line break, not only \n: a pasted U+2028 / U+2029
    # would be written as the literal escape \U+2028 on one line, and a
    # lone CR would run two lines together.
    for index, line in enumerate(encode(text).splitlines()):
        if not line:
            continue
        # Successive lines drop by one line height, along the text's own
        # baseline direction so a rotated block stays a block.
        radians = math.radians(angle_deg)
        drop = index * size * 1.4
        ox = drop * math.sin(radians)
        oy = -drop * math.cos(radians)
        entity = _msp(backend).add_text(
            line,
            height=float(size),
            dxfattribs=dict(_attribs(backend), rotation=float(angle_deg)))
        entity.set_placement((float(x + ox), float(y + oy)),
                             align=alignment)
