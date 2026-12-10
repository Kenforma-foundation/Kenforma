"""
kenforma.drawing.annotation.surface_finish
===========================================
Surface texture symbols — ASME Y14.36M, the D5 tail the D6 outline §5
recommended moving out of D6.

Annotation work on the D5.2–D5.5 pattern and nothing else: a frozen
geometry object computed once in sheet mm, four thin emitters that only
format it, four render methods. That is why the outline sized it as
needing no new machinery, and it is why a fourth backend arriving
between the design and the build cost one function rather than a
rewrite.

The symbol
----------
A tick whose apex sits **on** the surface, its two legs at 60° to that
surface, symmetric about the vertical through the apex — short leg up
and to the left, long leg twice as tall up and to the right. Three
kinds, which is the first thing a shop reads:

``ANY``
    The bare tick. The surface may be produced by any method.
``REMOVE``
    A horizontal bar closing the vee at the short leg's height, making
    an equilateral triangle. Material **removal is required**.
``NO_REMOVE``
    A circle inscribed in the vee, tangent to both legs. Material
    removal is **prohibited** — the surface must come off the process
    that made it.

Getting the kind wrong is not a typographic error. ``NO_REMOVE`` on a
face somebody then machines is scrap, and ``REMOVE`` on a cast face
that was meant to stay as cast is a part that costs more than it
should. So the kind is required rather than defaulted: an author has to
say which one they mean.

Where the fields go
-------------------
``roughness`` alone sits in the crook of the vee, left of the long leg,
which is how a bare Ra callout is drawn and by far the commonest case.
Anything that hangs off the extension line brings that line out of the
long leg's top, and then::

                      waviness height-spacing
                      roughness  process
        allowance ___/‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾
                 \\ /  lay  cutoff  other roughness
                  V

with ``allowance`` staying beside the vee and the all-around circle, if
asked for, at the kink where the long leg meets the extension line.

**Position is the field name here, and that is what makes this
section's disclaimer matter.** Nothing on this symbol is labelled: a
reader knows ``0.8`` is a sampling length rather than a roughness
because of where it sits. So a value in the wrong position is not
untidy, it is a different requirement — which is the one thing this
package is most careful not to put on a drawing.

**Settled by Andrew, 2026-09-09**, and the disclaimer that stood here
is retired with it: *the fields sit in their standard positions always,
and an unused field is left blank rather than collapsed toward the
check mark.*

The placement is now one table, ``FINISH_FIELD_COLUMNS``, and nothing
else in this module decides where a value goes — which is what makes it
checkable against the standard by reading a tuple rather than by
tracing a cursor through a loop. Each field's x is its column index
times ``FINISH_FIELD_COLUMN_MM``, so a blank field leaves a gap.

**What that replaced, and why it mattered.** The rows used to be laid
out with a running cursor over whichever values were present, so an
absent ``roughness`` slid ``process`` into roughness's place and an
absent ``lay`` slid ``cutoff`` into the lay position. On a symbol where
position *is* the field name, a sampling length sitting where a lay
symbol belongs is not untidy — it is a different requirement.

**The bare Ra callout moved with it.** A lone roughness used to be
drawn in the crook of the vee; it now sits in the roughness slot with
the extension line under it. The crook is the one position whose x
depends on nothing, which is precisely what makes it a collapse toward
the check mark. ``drawings/bracket.kendraw`` is the one shipped sheet
this changes.

Two consequences follow, and both are deliberate. A value that would be
ambiguous carries its own name — ``other_roughness='Rz 6.3'`` rather
than ``'6.3'`` — because writing the parameter into the string is the
author's call and this module will not add one for them. And
``waviness_height`` and ``waviness_spacing`` are two fields rather than
one string, because they are two quantities; they are joined by the
standard's own hyphen, and only when there are two of them, since a
lone height followed by a dash reads as a range whose other end went
missing.

Anchoring
---------
``applies_to`` a ``ViewFace`` and the symbol attaches to that surface,
resolved by the same ``_resolve_attachment`` the datum symbols use — a
surface texture requirement applies to a *surface*, so that is the same
question and deserves the same answer rather than a second one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Optional

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.datum_symbol import _resolve_attachment
from kenforma.drawing.annotation.gdt import (
    FCF_TEXT_HEIGHT_MM,
    _backend_wants_ascii,
)

if TYPE_CHECKING:
    from kenforma.drawing.backend.svg import SVGBackend
    from kenforma.drawing.document import Drawing


class SurfaceKind(Enum):
    """What the symbol says about how the surface may be produced.

    The values are the ASCII forms a backend without the glyphs would
    fall back to; nothing in the drawn symbol depends on them, because
    all three are drawn rather than set.
    """

    ANY = 'ANY'
    REMOVE = 'REMOVE'
    NO_REMOVE = 'NO REMOVAL'


#: The Y14.36M lay symbols, and what a backend that cannot draw them
#: puts there instead.
#:
#: Six of the seven are already ASCII and pass straight through. Only
#: perpendicular is not, and it is the one an author reaches for most —
#: it came out of the first render as a notdef box, which is what a
#: glyph nobody checked does. ``PERP`` is the fallback rather than a
#: near-miss like ``T``: a wrong symbol on a shop drawing is worse than
#: a spelled-out one, and lay is not something to guess at.
LAY_ASCII: dict = {
    '\u22a5': 'PERP',      # ⊥ perpendicular to the projection plane
    '\u2225': 'PARALLEL',  # ∥ parallel to it
    '=':       '=',         # parallel, the ASCII spelling of the same
    'X':       'X',         # angular in both directions
    'M':       'M',         # multidirectional
    'C':       'C',         # circular about the centre
    'R':       'R',         # radial from the centre
    'P':       'P',         # particulate, non-directional
}


#: Lettering height, matching a frame's cell text so a finish symbol and
#: the frames beside it print alike.
FINISH_TEXT_HEIGHT_MM: float = FCF_TEXT_HEIGHT_MM

#: Rise of the short leg. 1.5× the lettering height, so the symbol reads
#: at the same size as the text it carries.
FINISH_SHORT_LEG_RISE_MM: float = 1.5 * FINISH_TEXT_HEIGHT_MM

#: The long leg is twice the short one. That ratio is what distinguishes
#: the symbol from a stray tick at a glance, so it is a constant rather
#: than a number written twice.
FINISH_LEG_RATIO: float = 2.0

#: Angle of both legs to the surface. Symmetric about the vertical, so
#: each is this far from horizontal on its own side.
FINISH_LEG_ANGLE_DEG: float = 60.0

#: Stroke width — the thin line Y14.2 gives a symbol of this class, the
#: same one the datum symbols use.
FINISH_STROKE_WIDTH_MM: float = 0.25

#: Gap between the symbol and the text hung off it.
FINISH_TEXT_GAP_MM: float = 0.8

#: How far the extension line runs past the text it carries.
FINISH_EXTENSION_PAD_MM: float = 1.5

#: Where a symbol sits relative to its feature when the author gave no
#: ``pos``. The datum symbols' offset, for the same reason: it belongs
#: against its feature rather than floating off it.
FINISH_DEFAULT_OFFSET_MM: tuple = (12.0, 8.0)

#: Radius of the all-around circle at the kink — where the long leg
#: meets the extension line. The weld symbol's circle at its own kink,
#: scaled to this symbol's lettering rather than copied as a number, so
#: the two stay in proportion if either lettering height moves.
FINISH_ALL_AROUND_RADIUS_MM: float = 0.34 * FINISH_TEXT_HEIGHT_MM

#: Pitch of the field columns hung off the extension line, mm.
#:
#: **Andrew's decision, 2026-09-09: the fields sit in their standard
#: positions always, and an unused one is left blank rather than
#: collapsed toward the check mark.** So a field's x is its column
#: index times this, and never a running cursor over whichever
#: neighbours happen to be present.
#:
#: Four lettering heights. Sized from the values that actually appear
#: rather than picked round: ``GROUND`` and ``Rz 6.3`` are the longest
#: this package has drawn, at six characters — 12.6 mm by the shared
#: width estimate — and this leaves 1.4 mm of gap after them. A longer
#: value overruns into the next column rather than pushing it, which is
#: the trade the decision asks for: a field that moved would be a
#: different requirement, and a field that touches its neighbour is
#: merely tight.
FINISH_FIELD_COLUMN_MM: float = 4.0 * FINISH_TEXT_HEIGHT_MM

#: Which column each field occupies, per row, reading left to right.
#: The rows are the Y14.36M arrangement the module docstring draws.
#:
#: This table *is* the placement. Nothing else in this module decides
#: where a value goes, which is what makes the placement checkable
#: against the standard by reading one tuple rather than by tracing a
#: cursor through a loop.
FINISH_FIELD_COLUMNS: dict = {
    'roughness':       0,   # above the line
    'process':         1,   # above the line
    'lay':             0,   # below the line
    'cutoff':          1,   # below the line
    'other_roughness': 2,   # below the line
}


@dataclass(frozen=True)
class SurfaceFinishGeometry:
    """A laid-out surface texture symbol, in sheet mm.

    ``apex`` is the point on the surface. Everything else is derived
    from it, so a renderer never decides where anything goes.
    """

    kind:       SurfaceKind
    apex:       tuple
    short_end:  tuple
    long_end:   tuple
    bar:        Optional[tuple] = None      # (left, right) for REMOVE
    circle:     Optional[tuple] = None      # (centre, radius) NO_REMOVE
    extension:  Optional[tuple] = None      # (left, right) horizontal
    all_around: Optional[tuple] = None      # (centre, radius) at the kink
    texts:      tuple = ()                  # (x, y, text, anchor)
    leader:     Optional[tuple] = None      # (symbol side, attach point)

    @property
    def bbox(self) -> tuple:
        xs = [self.apex[0], self.short_end[0], self.long_end[0]]
        ys = [self.apex[1], self.short_end[1], self.long_end[1]]
        if self.extension:
            xs += [self.extension[0][0], self.extension[1][0]]
            ys += [self.extension[0][1], self.extension[1][1]]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass
class SurfaceFinish(Annotation):
    """A surface texture requirement, drawn on the surface it applies to.

    Parameters
    ----------
    kind
        A :class:`SurfaceKind`. Required — see the module docstring on
        why it is not defaulted.
    roughness
        The Ra value, as the author wrote it: ``'1.6'``, ``'0.8 / 3.2'``.
        A string rather than a number because a callout carries a range
        and a unit convention this module has no business reformatting.
    process
        Production method, treatment or coating — ``'GROUND'``,
        ``'ANODIZE'``. Brings out the extension line.
    lay
        The lay symbol, as text: ``'⊥'``, ``'∥'``, ``'X'``, ``'M'``.
        Brings out the extension line.
    allowance
        Machining allowance in mm, drawn to the left of the vee.
    cutoff
        Roughness sampling length — the cutoff, in mm: ``'0.8'``. Below
        the extension line, right of the lay symbol. Brings out the
        extension line.
    other_roughness
        A roughness value that is not Ra — an Rz or an Rmax, written the
        way the author needs it read: ``'Rz 6.3'``. Below the extension
        line, right of the cutoff. Brings out the extension line.

        A bare number here is a number in a position, and the position
        is the only thing saying which parameter it is; writing the
        parameter's name into the string is the author's call and this
        module does not add one.
    waviness_height, waviness_spacing
        Waviness, above the roughness. Two fields rather than one string
        because they are two quantities, and drawn joined by the
        standard's own hyphen when both are given.
    all_around
        The circle at the kink where the long leg meets the extension
        line: this requirement applies all around the outline, not only
        to the surface the leader touches.
    applies_to
        A ``ViewFace``, or an annotation with a ``pos``.
    pos
        Where the symbol's apex sits, sheet mm. Defaults to an offset
        from the attachment point.
    """

    kind:             SurfaceKind = None
    roughness:        Optional[str] = None
    process:          Optional[str] = None
    lay:              Optional[str] = None
    allowance:        Optional[str] = None
    cutoff:           Optional[str] = None
    other_roughness:  Optional[str] = None
    waviness_height:  Optional[str] = None
    waviness_spacing: Optional[str] = None
    all_around:       bool = False
    applies_to:       object = None
    pos:              Optional[tuple] = None

    def __post_init__(self):
        if self.kind is None:
            raise ValueError(
                'SurfaceFinish needs a kind. SurfaceKind.NO_REMOVE on a '
                'face somebody then machines is scrap, and '
                'SurfaceKind.REMOVE on a face meant to stay as cast is a '
                'part that costs more than it should — so an author says '
                'which one they mean rather than getting a default.')
        if not isinstance(self.kind, SurfaceKind):
            raise ValueError(
                f'SurfaceFinish kind must be a SurfaceKind, got '
                f'{self.kind!r}.')
        if self.pos is not None:
            self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        """False: a surface texture requirement carries no tolerance in
        the plus/minus sense the drawing's default is about."""
        return False

    def as_text(self, *, ascii_only: bool = False) -> str:
        parts = [self.kind.value]
        for value in (self.roughness, self.process, self.lay):
            if value:
                parts.append(str(value))
        return f'<surface finish {" ".join(parts)}>'

    def _geometry(self, backend, drawing):
        return compute_surface_finish_geometry(
            self, drawing, ascii_only=_backend_wants_ascii(backend))

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        _emit_surface_finish_svg(backend, self._geometry(backend, drawing))

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        _emit_surface_finish_pdf(backend, self._geometry(backend, drawing))

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        _emit_surface_finish_latex(backend, self._geometry(backend, drawing))

    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        _emit_surface_finish_dxf(backend, self._geometry(backend, drawing))


def compute_surface_finish_geometry(finish: SurfaceFinish, drawing, *,
                                    ascii_only: bool = False
                                    ) -> SurfaceFinishGeometry:
    """Lay the symbol out in sheet mm. Pure arithmetic, no backend.

    ``ascii_only`` degrades the lay symbol through :data:`LAY_ASCII`,
    for a backend whose font cannot draw ⊥. The backend declares it and
    the annotation asks — the same arrangement ``gdt.py`` uses, and for
    the same reason: only the backend knows what its output can draw.
    """
    if finish.applies_to is None and finish.pos is not None:
        # A placed symbol with nothing to point at. Unlike a datum
        # symbol — which asserts that *this face* is datum A and is
        # meaningless without one — a texture requirement is often a
        # general one: a symbol in the corner of a sheet standing for
        # every surface not otherwise marked. So an explicit pos is
        # enough, and no leader is drawn.
        attach = pos = finish.pos
    else:
        attach, pos = _resolve_attachment(
            finish, drawing,
            default_offset=FINISH_DEFAULT_OFFSET_MM,
            needs='A surface texture requirement applies to a surface '
                  '(Y14.36M) — pass applies_to=view.face(<named face>), '
                  'or a bare pos for a general requirement covering the '
                  'whole sheet.')
    apex = tuple(pos)

    rise = FINISH_SHORT_LEG_RISE_MM
    run = rise / math.tan(math.radians(FINISH_LEG_ANGLE_DEG))
    short_end = (apex[0] - run, apex[1] + rise)
    long_end = (apex[0] + run * FINISH_LEG_RATIO,
                apex[1] + rise * FINISH_LEG_RATIO)

    bar = circle = None
    if finish.kind is SurfaceKind.REMOVE:
        # Closes the vee at the short leg's height, which is where the
        # long leg is exactly as far to the right — an equilateral
        # triangle, and the reason the two legs share an angle.
        bar = (short_end, (apex[0] + run, apex[1] + rise))
    elif finish.kind is SurfaceKind.NO_REMOVE:
        # Tangent to both legs, centred on the vertical through the
        # apex. Half-angle from that vertical is 90° − the leg angle, so
        # r = yc·sin(half-angle); yc is chosen to put the circle's top
        # at the short leg's height.
        half = math.radians(90.0 - FINISH_LEG_ANGLE_DEG)
        centre_y = rise / (1.0 + math.sin(half))
        circle = ((apex[0], apex[1] + centre_y), centre_y * math.sin(half))

    texts: list = []
    extension = None

    # Two rows hang off the extension line. Above it, the roughness and
    # the production method; below it, everything that is read as
    # sitting under the line — the lay symbol, the sampling length, and
    # a roughness parameter that is not Ra. Any one of them is enough to
    # bring the line out, because each of them is *positioned* under it
    # and a field under a line that is not there has no position.
    # **Fixed slots, Andrew's decision of 2026-09-09.** Each field is
    # placed at its own column in ``FINISH_FIELD_COLUMNS``, whether or
    # not its neighbours are there. The layout used to run a cursor
    # along each row, so an absent ``roughness`` slid ``process`` into
    # roughness's place — and on this symbol nothing is labelled, so a
    # value that moves into another field's position is read as that
    # other field. Which is to say it stops being untidy and becomes a
    # different requirement.
    fields = {
        'roughness':       finish.roughness,
        'process':         finish.process,
        'lay':             _lay_text(finish.lay, ascii_only),
        'cutoff':          finish.cutoff,
        'other_roughness': finish.other_roughness,
    }
    present = {name: str(value) for name, value in fields.items() if value}

    # The standard's own separator, and only when there are two things
    # to separate: a lone height followed by a dash reads as a range
    # whose other end went missing.
    waviness = '-'.join(str(v) for v in (finish.waviness_height,
                                         finish.waviness_spacing) if v)

    if present or waviness:
        # The all-around circle sits *on* the kink, so everything hung
        # off the line starts clear of it. Without this the circle is
        # drawn through the roughness value — which the first render
        # showed, and which reads as a struck-through number rather than
        # as two symbols that happen to overlap.
        clear = (FINISH_ALL_AROUND_RADIUS_MM if finish.all_around else 0.0)
        left = long_end[0] + clear + FINISH_TEXT_GAP_MM
        above = long_end[1] + FINISH_TEXT_GAP_MM
        below = long_end[1] - FINISH_TEXT_HEIGHT_MM - FINISH_TEXT_GAP_MM

        def column_x(name: str) -> float:
            return left + FINISH_FIELD_COLUMNS[name] * FINISH_FIELD_COLUMN_MM

        for name in ('roughness', 'process'):
            if name in present:
                texts.append((column_x(name), above, present[name], 'start'))
        for name in ('lay', 'cutoff', 'other_roughness'):
            if name in present:
                texts.append((column_x(name), below, present[name], 'start'))
        if waviness:
            texts.append((left, above + FINISH_TEXT_HEIGHT_MM
                          + FINISH_TEXT_GAP_MM, waviness, 'start'))

        # The line runs under everything hung off it. Sized from where
        # the rightmost value actually *ends* rather than from a row's
        # joined width, because a value may overrun its own column: the
        # columns are fixed, so a long one grows the line instead of
        # pushing its neighbour.
        rightmost = max(x + _text_width(text) for x, _y, text, _a in texts)
        extension = (long_end,
                     (max(rightmost + FINISH_EXTENSION_PAD_MM,
                          long_end[0] + clear + FINISH_EXTENSION_PAD_MM),
                      long_end[1]))

    if finish.allowance:
        texts.append((short_end[0] - FINISH_TEXT_GAP_MM,
                      apex[1] + FINISH_TEXT_GAP_MM,
                      str(finish.allowance), 'end'))

    return SurfaceFinishGeometry(
        kind=finish.kind, apex=apex, short_end=short_end, long_end=long_end,
        bar=bar, circle=circle, extension=extension,
        all_around=((long_end, FINISH_ALL_AROUND_RADIUS_MM)
                    if finish.all_around else None),
        texts=tuple(texts), leader=(apex, tuple(attach)),
    )


def _lay_text(lay, ascii_only: bool) -> str:
    """The lay symbol as this backend can draw it.

    An author's own string that is not one of the seven passes through
    untouched: the standard's set is what :data:`LAY_ASCII` covers, and
    a module that silently rewrote anything else would be editing the
    drawing.
    """
    if not lay:
        return ''
    lay = str(lay)
    return LAY_ASCII.get(lay, lay) if ascii_only else lay


def _text_width(text: str) -> float:
    """Width of ``text`` at the symbol's lettering height.

    The same deterministic estimate the title block wraps by and the
    parts list elides by. Four backends have four sets of real metrics,
    and a symbol laid out by measurement would be a different symbol in
    each.
    """
    from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR
    from kenforma.drawing.backend._styles import lettering_em_size

    return (len(text or '') * lettering_em_size(FINISH_TEXT_HEIGHT_MM)
            * FCF_CHAR_WIDTH_FACTOR)


# ── Emitters ──────────────────────────────────────────────────────────────────

def _strokes(geom: SurfaceFinishGeometry) -> list:
    """Every straight run the symbol draws, as (p0, p1) pairs.

    Shared by the four emitters so the symbol cannot come out with a
    different number of lines in one of them.
    """
    runs = [(geom.short_end, geom.apex), (geom.apex, geom.long_end)]
    if geom.bar:
        runs.append(geom.bar)
    if geom.extension:
        runs.append(geom.extension)
    return runs


def _circles(geom: SurfaceFinishGeometry) -> list:
    """Every circle the symbol draws, as ``(centre, radius)``.

    There are two, and they say different things. The one in the vee is
    ``NO_REMOVE``: this surface must be produced without material
    removal. The one at the kink is *all around*: the requirement
    follows the whole outline rather than the one surface the leader
    touches. A symbol can carry both.

    They are collected here for the same reason ``_strokes`` exists —
    four backends draw them, and a circle added to three of them is a
    requirement that quietly disappears from the fourth.
    """
    return [c for c in (geom.circle, geom.all_around) if c]


def _has_leader(geom: SurfaceFinishGeometry) -> bool:
    """Whether there is a surface to point at.

    A general requirement placed by ``pos`` alone points at nothing, and
    a leader to itself would be a dot.
    """
    return bool(geom.leader) and geom.leader[0] != geom.leader[1]


def _emit_surface_finish_svg(backend, geom: SurfaceFinishGeometry) -> None:
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.annotation.datum_symbol import _emit_leader_svg
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    backend.emit_line(
        f'    <g class="surface-finish" stroke="black" fill="none" '
        f'stroke-width="{fmt(FINISH_STROKE_WIDTH_MM)}">')
    for (x0, y0), (x1, y1) in _strokes(geom):
        backend.emit_line(
            f'      <line x1="{fmt(x0)}" y1="{fmt(y0)}" '
            f'x2="{fmt(x1)}" y2="{fmt(y1)}"/>')
    for (cx, cy), r in _circles(geom):
        backend.emit_line(
            f'      <circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}"/>')
    for x, y, text, anchor in geom.texts:
        backend.emit_line(
            f'      <g transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">'
            f'<text x="0" y="0" font-size="{svg_font_size(FINISH_TEXT_HEIGHT_MM)}" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" text-anchor="{anchor}" stroke="none" '
            f'fill="black">{_xml_escape(text)}</text></g>')
    # Inside the group — see the note in ``weld.py``'s emitter. Two of
    # the four annotations that draw a leader had it after ``</g>``,
    # where the line has no stroke and does not draw; the datum symbol
    # and the balloon had it inside, which is why theirs were visible
    # and these two were not.
    if _has_leader(geom):
        _emit_leader_svg(backend, geom.leader[0], geom.leader[1])
    backend.emit_line('    </g>')


def _emit_surface_finish_pdf(backend, geom: SurfaceFinishGeometry) -> None:
    from kenforma.drawing.annotation.datum_symbol import _pdf_leader
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_line, pdf_draw_text,
    )

    canvas = backend._canvas
    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(FINISH_STROKE_WIDTH_MM)
    for p0, p1 in _strokes(geom):
        pdf_draw_line(canvas, p0, p1)
    for (cx, cy), r in _circles(geom):
        canvas.circle(cx, cy, r, stroke=1, fill=0)
    canvas.restoreState()

    for x, y, text, anchor in geom.texts:
        pdf_draw_text(canvas, x, y, text, size=FINISH_TEXT_HEIGHT_MM,
                      anchor=anchor)
    if _has_leader(geom):
        _pdf_leader(canvas, geom.leader[0], geom.leader[1])


def _emit_surface_finish_latex(backend, geom: SurfaceFinishGeometry) -> None:
    from kenforma.drawing.annotation.datum_symbol import _latex_leader
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_circle, tex_draw_line, tex_draw_text,
    )

    for p0, p1 in _strokes(geom):
        tex_draw_line(backend, p0, p1, width_mm=FINISH_STROKE_WIDTH_MM)
    for (cx, cy), r in _circles(geom):
        tex_draw_circle(backend, cx, cy, r, width_mm=FINISH_STROKE_WIDTH_MM)
    for x, y, text, anchor in geom.texts:
        tex_draw_text(backend, x, y, text, size=FINISH_TEXT_HEIGHT_MM,
                      anchor=anchor)
    if _has_leader(geom):
        _latex_leader(backend, geom.leader[0], geom.leader[1])


def _emit_surface_finish_dxf(backend, geom: SurfaceFinishGeometry) -> None:
    from kenforma.drawing.annotation.datum_symbol import _dxf_leader
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_circle, dxf_draw_line, dxf_draw_text,
    )

    for p0, p1 in _strokes(geom):
        dxf_draw_line(backend, p0, p1, width_mm=FINISH_STROKE_WIDTH_MM)
    for (cx, cy), r in _circles(geom):
        dxf_draw_circle(backend, cx, cy, r)
    for x, y, text, anchor in geom.texts:
        dxf_draw_text(backend, x, y, text, size=FINISH_TEXT_HEIGHT_MM,
                      anchor=anchor)
    if _has_leader(geom):
        _dxf_leader(backend, geom.leader[0], geom.leader[1])
