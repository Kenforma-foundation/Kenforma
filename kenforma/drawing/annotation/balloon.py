"""
kenforma.drawing.annotation.balloon
====================================
The find number on an assembly sheet: a circled item number with a
leader to the part it names.

``docs/phase-d6-assembly-drawing-design.md`` §4, and Andrew's Q4 answer
— **one balloon per BOM row**, with the author able to balloon a second
instance where the sheet reads better for it. Four wings are one row
with QTY 4 and one balloon.

The contract, and the only thing here worth being strict about
----------------------------------------------------------------
**One balloon ↔ one BOM row ↔ one item number, and the number comes
from the list.** ``Balloon.for_instance`` is the constructor to use: it
takes an instance name, looks the row up, and puts that row's number in
the circle. The number can be passed literally, because a sheet
sometimes needs one the list cannot supply, but hand-numbering is how a
sheet and its parts list come to disagree — and it is the failure a
reader cannot catch. A wrong quantity is arithmetic anyone can check
against the picture; a balloon reading 3 where it meant 4 looks exactly
like a balloon reading 3.

Drawn the way every other annotation here is: ``compute_balloon_geometry``
decides every coordinate in sheet mm and three emitters format it, so
the SVG, the PDF and the TikZ agree by construction rather than by three
people being careful. See ``tests/test_drawing_gdt_pdf.py``'s placement
parity for the argument.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from kenforma.drawing._abc import Annotation

if TYPE_CHECKING:
    from kenforma.drawing.backend.svg import SVGBackend
    from kenforma.drawing.document import Drawing


#: Circle radius, mm. Y14.34 leaves the size to the sheet; this is
#: sized so a two-digit number sits inside it at the height below.
BALLOON_RADIUS_MM: float = 4.0

#: Item-number height, mm. The same 2.5 mm floor the title block's
#: NOTES cell uses, for the same Y14.2 reason.
BALLOON_TEXT_HEIGHT_MM: float = 3.0

#: Stroke width, mm. Matches the datum symbol's, so the two read as the
#: same weight of annotation on one sheet.
BALLOON_STROKE_WIDTH_MM: float = 0.25

#: Where a balloon goes when the author does not say: up and to the
#: right of what it points at, far enough that the circle clears it.
BALLOON_DEFAULT_OFFSET_MM: tuple = (18.0, 18.0)


@dataclass(frozen=True)
class BalloonGeometry:
    """A laid-out balloon in sheet mm. Pure arithmetic, no backend."""

    text:   str
    centre: tuple
    radius: float
    leader: tuple        # (tail on the circle, tip on the feature)

    @property
    def bbox(self) -> tuple:
        cx, cy = self.centre
        return (cx - self.radius, cy - self.radius,
                cx + self.radius, cy + self.radius)


@dataclass
class Balloon(Annotation):
    """A find number pointing at a part.

    Parameters
    ----------
    item
        The BOM item number. Prefer :meth:`for_instance`, which reads it
        from the list rather than from the author.
    applies_to
        A ``ViewFace`` on the instance being called out — the same
        anchor every other annotation takes, so it resolves through the
        same path and lands in the same place.
    pos
        Sheet-mm centre of the circle. ``None`` offsets it from the
        feature.
    """

    item:       object = None
    applies_to: object = None
    pos:        Optional[tuple] = None

    def __post_init__(self):
        if self.item is None:
            raise ValueError(
                'Balloon needs an item number. Balloon.for_instance('
                'bom, "wing_0", applies_to=...) takes it from the parts '
                'list, which is where it should come from.')
        if self.pos is not None:
            self.pos = tuple(self.pos)

    @classmethod
    def for_instance(cls, bom, instance_name: str, *, applies_to,
                     pos: Optional[tuple] = None) -> 'Balloon':
        """The balloon for whichever row ``instance_name`` belongs to.

        The constructor that keeps a sheet and its list in agreement:
        the number is looked up, not typed. Raises rather than guessing
        when the instance is in no row — a balloon with no row behind it
        is the thing this class exists to prevent.
        """
        row = bom.row_for(instance_name)
        if row is None:
            known = ', '.join(sorted(
                name for r in bom.rows for name in r.instances))
            raise KeyError(
                f'no BOM row contains instance {instance_name!r}, so there '
                f'is no item number for it. Known instances: {known}')
        return cls(item=row.item, applies_to=applies_to, pos=pos)

    def uses_default_tolerance(self) -> bool:
        """False: a balloon carries no tolerance."""
        return False

    def as_text(self, *, ascii_only: bool = False) -> str:
        return f'({self.item})'

    def __str__(self) -> str:
        return self.as_text()

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        _emit_balloon_svg(backend, compute_balloon_geometry(self, drawing))

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        _emit_balloon_pdf(backend, compute_balloon_geometry(self, drawing))

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        _emit_balloon_latex(backend, compute_balloon_geometry(self, drawing))


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        _emit_balloon_dxf(backend, compute_balloon_geometry(self, drawing))


def compute_balloon_geometry(balloon: Balloon, drawing) -> BalloonGeometry:
    """Lay a balloon out in sheet mm.

    The leader starts **on the circle**, not at its centre, so the line
    does not run through the number. Its direction is the line from the
    feature to the circle, which is the only direction that cannot cross
    the circle on the way out.
    """
    from kenforma.drawing.annotation.datum_symbol import _resolve_attachment

    attach, pos = _resolve_attachment_for(balloon, drawing, _resolve_attachment)

    dx, dy = pos[0] - attach[0], pos[1] - attach[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-9:
        # Circle centred on the feature: no leader direction exists, so
        # draw no leader rather than divide by zero or pick a direction
        # the author did not ask for.
        tail = tuple(pos)
    else:
        ux, uy = dx / norm, dy / norm
        tail = (pos[0] - BALLOON_RADIUS_MM * ux,
                pos[1] - BALLOON_RADIUS_MM * uy)

    return BalloonGeometry(
        text=str(balloon.item),
        centre=tuple(pos),
        radius=BALLOON_RADIUS_MM,
        leader=(tail, tuple(attach)),
    )


def _resolve_attachment_for(balloon, drawing, resolver) -> tuple:
    """``(attach, pos)``, borrowing the datum symbol's resolver.

    Same rules, one implementation: a ``ViewFace`` attaches to the
    surface, an ``Annotation`` to its ``pos``, and neither raises the
    same clear error. Only the default offset differs, because a balloon
    sits further out than a datum box.
    """
    attach, pos = resolver(balloon, drawing)
    if balloon.pos is None:
        pos = (attach[0] + BALLOON_DEFAULT_OFFSET_MM[0],
               attach[1] + BALLOON_DEFAULT_OFFSET_MM[1])
    return tuple(attach), tuple(pos)


# ── Emitters ──────────────────────────────────────────────────────────────────
#
# Three formattings of one layout. None of them decides anything.

def _emit_balloon_svg(backend, geom: BalloonGeometry) -> None:
    from kenforma.drawing.annotation.datum_symbol import (
        _emit_leader_svg,
        _emit_text_svg,
    )
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    cx, cy = geom.centre
    backend.emit_line(
        f'    <g class="balloon" stroke="black" '
        f'stroke-width="{fmt(BALLOON_STROKE_WIDTH_MM)}" fill="none">')
    backend.emit_line(f'      <desc>({_xml_escape(geom.text)})</desc>')
    if geom.leader[0] != geom.leader[1]:
        _emit_leader_svg(backend, geom.leader[0], geom.leader[1])
    backend.emit_line(
        f'      <circle cx="{fmt(cx)}" cy="{fmt(cy)}" '
        f'r="{fmt(geom.radius)}" fill="white"/>')
    _emit_text_svg(backend, geom.centre, geom.text, BALLOON_TEXT_HEIGHT_MM)
    backend.emit_line('    </g>')


def _emit_balloon_pdf(backend, geom: BalloonGeometry) -> None:
    from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text
    from kenforma.drawing.annotation.datum_symbol import _pdf_leader

    canvas = backend._canvas
    cx, cy = geom.centre

    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(BALLOON_STROKE_WIDTH_MM)
    if geom.leader[0] != geom.leader[1]:
        _pdf_leader(canvas, geom.leader[0], geom.leader[1])
    # Filled white, then stroked: the circle has to hide the leader
    # behind it or the line shows through the number.
    canvas.setFillColorRGB(1, 1, 1)
    canvas.circle(cx, cy, geom.radius, stroke=1, fill=1)
    canvas.restoreState()

    # Outside the saved state, like the datum symbol's letter:
    # pdf_draw_text takes the *canvas* and manages its own, and nesting
    # the two loses the font it sets.
    pdf_draw_text(canvas, cx, cy - BALLOON_TEXT_HEIGHT_MM / 3.0, geom.text,
                  size=BALLOON_TEXT_HEIGHT_MM, anchor='middle')


def _emit_balloon_latex(backend, geom: BalloonGeometry) -> None:
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_circle,
        tex_draw_text,
    )
    from kenforma.drawing.annotation.datum_symbol import _latex_leader

    cx, cy = geom.centre
    if geom.leader[0] != geom.leader[1]:
        _latex_leader(backend, geom.leader[0], geom.leader[1])
    tex_draw_circle(backend, cx, cy, geom.radius,
                    width_mm=BALLOON_STROKE_WIDTH_MM, fill_white=True)
    tex_draw_text(backend, cx, cy - BALLOON_TEXT_HEIGHT_MM / 3.0, geom.text,
                  size=BALLOON_TEXT_HEIGHT_MM, anchor='middle')


def _emit_balloon_dxf(backend, geom: BalloonGeometry) -> None:
    """R12 parallel to ``_emit_balloon_pdf``.

    The circle is a true ``CIRCLE``. It cannot be filled white — R12
    has no fill for one, and a ``SOLID`` behind it would be a
    four-point approximation of a disc — so the leader runs behind the
    number instead of stopping at its edge. That is a typographic
    nicety on a sheet and nothing at all to a CAM package.
    """
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_circle, dxf_draw_text,
    )
    from kenforma.drawing.annotation.datum_symbol import _dxf_leader

    cx, cy = geom.centre
    if geom.leader[0] != geom.leader[1]:
        _dxf_leader(backend, geom.leader[0], geom.leader[1])
    dxf_draw_circle(backend, cx, cy, geom.radius)
    dxf_draw_text(backend, cx, cy - BALLOON_TEXT_HEIGHT_MM / 3.0, geom.text,
                  size=BALLOON_TEXT_HEIGHT_MM, anchor='middle')
