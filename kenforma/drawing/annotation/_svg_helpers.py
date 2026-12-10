"""
kenforma.drawing.annotation._svg_helpers
=========================================
SVG drawing primitives — the one backend that had no helper module.

The other three have had one since D5 (``_pdf_helpers``,
``_latex_helpers``, ``_dxf_helpers``) and SVG did not, because SVG is
the backend an annotation can emit into with an f-string and no
library. That is true right up until the primitive needs arithmetic,
and then the arithmetic gets written wherever it is first needed —
which is how ``angular.py`` came to carry the only SVG arc in the
package inline, complete with its own derivation of the sweep flag.

So this module exists for the primitives that are *computed* rather
than merely formatted. It is deliberately not a general SVG emitter:
a polyline is still an f-string at the call site, because writing one
here would buy nothing.

``angular.py`` **was** the second copy and is not any more. The
migration was deferred by the change that introduced this module —
its arc was defined by two endpoints and a rendered sweep direction
rather than by centre and angles, so it was a rewrite of the geometry
object rather than a substitution — and it landed in PR #243, which
gave ``_AngGeometry`` an ``arc_angles`` property and routed all four
backends through the shared primitives. There is one SVG arc in the
package again.
"""

from __future__ import annotations

import math

from kenforma.drawing.backend._styles import fmt


def svg_arc_path(cx: float, cy: float, radius: float,
                 start_deg: float, end_deg: float,
                 *, orientation: float = -1.0) -> str:
    """The ``d`` attribute of a path drawing one arc.

    Same contract as :func:`~kenforma.drawing.annotation._dxf_helpers.dxf_draw_arc`
    and its LaTeX and PDF counterparts: angles in degrees, sweeping
    **counter-clockwise from start to end** in sheet space. One
    convention across four backends, so an arc handed to all four
    cannot come out as its own complement in one of them.

    ``orientation`` is the sign of det of the linear map from sheet
    millimetres into the user space the path is emitted in. The SVG
    backend wraps the page in ``scale(1,-1)``, so that space is Y-up
    and the default is −1. In that user space the ellipse formula's
    positive angle is counter-clockwise in sheet millimetres, which
    is sweep-flag 1. An orientation-preserving map (Y-down SVG
    without the flip) keeps flag 0.

    Hardcoding flag 0 regardless of orientation made every angular
    dim, under the sheet Y-flip, bulge about the centre reflected
    across the chord (#4210).

    Returns the empty string for a degenerate arc — a non-positive
    radius, or a sweep of zero. A full circle is ``<circle>``; it
    cannot be one elliptical-arc command, and silently drawing 0° of
    it is better than silently drawing 360°.
    """
    span = (end_deg - start_deg) % 360.0
    if radius <= 0 or span == 0.0:
        return ''
    x0 = cx + radius * math.cos(math.radians(start_deg))
    y0 = cy + radius * math.sin(math.radians(start_deg))
    x1 = cx + radius * math.cos(math.radians(end_deg))
    y1 = cy + radius * math.sin(math.radians(end_deg))
    large_arc = 1 if span > 180.0 else 0
    sweep_flag = 1 if orientation < 0.0 else 0
    return (f'M {fmt(x0)} {fmt(y0)} '
            f'A {fmt(radius)} {fmt(radius)} 0 {large_arc} {sweep_flag} '
            f'{fmt(x1)} {fmt(y1)}')


def svg_font_size(capital_height_mm: float) -> str:
    """``font-size`` attribute for a capital height in sheet mm.

    SVG ``font-size`` is an em. Decision 8 made every lettering
    nominal a capital-letter height, so the attribute is the converted
    em rather than the nominal. ``DETAIL`` / ``SECTION`` captions use
    the same helper — they are sheet-mm sizes too.
    """
    from kenforma.drawing.backend._styles import lettering_em_size
    return fmt(lettering_em_size(capital_height_mm))
