"""
kenforma.drawing.annotation.detail_callout
==========================================
``DetailCallout`` — the magnification circle + leader + "DETAIL A"
label that sits on a parent orthographic view to indicate the region
shown in a ``DetailView``.

Y14.3 says a detail view is **always** paired with a callout on its
parent showing where the magnified region came from. This module
implements the callout. Following the B2 design discussion's
"hatching as SectionView attribute, not auto-created annotation"
precedent: callout creation is explicit on the user's side — they
construct a ``DetailCallout`` and add it via ``drawing.annotate(...)``
themselves. This keeps the document model decoupled from view
subtypes and lets the user skip the callout in the rare cases where
they don't want one (a standalone detail view in a non-Y14.3 layout,
for example).

Future tooling: a ``kenforma check-drawing`` linter could flag any
``DetailView`` in a drawing that doesn't have a matching
``DetailCallout``, since Y14.3 mandates the pairing.

Geometry
--------
The callout draws on the parent view, in the parent's sheet-mm frame:

  1. **Magnification circle** — a thin circle at the projection of
     ``detail_view.center_3d`` through the parent view's projector,
     with radius = ``detail_view.radius_3d × parent_scale`` (so the
     circle in sheet coords is the size of the magnified region as
     it appears at the parent view's scale).
  2. **Leader line** — a short line from the circle's edge outward
     toward the label position.
  3. **Label** — text "DETAIL A" (the ``label`` argument controls the
     letter; "A" is conventional for the first detail).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import Annotation

if TYPE_CHECKING:
    from kenforma.drawing.view.detail import DetailView
    from kenforma.drawing.view.orthographic import OrthographicView
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


# ── Constants ─────────────────────────────────────────────────────────────────

#: Leader-line length from circle edge to label anchor, in sheet mm.
_LEADER_LENGTH_MM: float = 8.0

#: Gap between the leader-line endpoint and the label text, in sheet mm.
_LABEL_GAP_MM: float = 2.0

#: Label font size in mm (matches the title-block convention).
_LABEL_FONT_MM: float = 4.0

#: Circle stroke width in mm.
_CIRCLE_STROKE_MM: float = 0.35


# ── DetailCallout ─────────────────────────────────────────────────────────────

@dataclass
class DetailCallout(Annotation):
    """Magnification circle + leader + label on a parent view.

    Parameters
    ----------
    detail_view
        The ``DetailView`` this callout points to. Supplies the 3D
        centre and radius of the magnified region.
    parent_view
        The ``OrthographicView`` to draw the callout on. Typically
        a sibling view that shows the same part at full scale.
        Supplies the projector (look direction) for converting the
        detail's ``center_3d`` to a 2D point on this view's sheet
        position.
    label
        Short label drawn next to the circle. Conventionally a single
        capital letter — "A" for the first detail, "B" for the
        second, etc. Default ``'A'``.
    leader_direction
        Direction of the leader line from the circle's edge, as a 2D
        unit vector in parent-view-frame mm. Default ``(1.0, 1.0)`` —
        the leader points to the upper-right of the circle. The
        renderer normalizes; non-unit vectors are accepted.

    Notes
    -----
    The callout's position on the sheet is fully derived from the
    detail's ``center_3d``, the parent view's projector, and the
    parent view's ``pos``/``scale``. There's no explicit ``pos``
    field. If the user wants the callout in a specific spot, they
    move the detail view (changes ``center_3d`` is the wrong move —
    that changes the part of the model that's shown) or accept
    that the callout sits where the part says it sits.
    """

    detail_view:      'DetailView'
    parent_view:      'OrthographicView'
    label:            str = 'A'
    leader_direction: tuple = (1.0, 1.0)

    def uses_default_tolerance(self) -> bool:
        """A callout has no tolerance concept."""
        return False

    # ── Render ──────────────────────────────────────────────────────────────

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        """Emit the circle + leader + label on the parent view.

        Called by ``SVGBackend.render_annotation`` via duck typing.
        Coordinates are computed at render time so the callout follows
        the detail view's 3D centre wherever the part edits move it.
        """
        # ── Compute 2D circle centre on the parent view's projection ────
        # Project detail_view.center_3d through the parent's look_dir.
        # The result is in parent-view-frame mm (pre-scale).
        cx_view, cy_view = self._project_centre_through_parent()

        # Translate from parent-view-frame mm to sheet mm. The parent
        # view group is positioned via:
        #   translate(parent.pos) · scale(parent.scale) · translate(-bbox_centre)
        # which is exactly what `OrthographicView.to_sheet` applies —
        # this used to spell it out a second time.
        if self.parent_view.hidden_line_data().bbox is None:
            # Parent has no visible geometry to anchor against — skip.
            # Checked here rather than caught from `to_sheet`, because
            # returning quietly is this caller's policy and the view's
            # is to raise.
            return
        scale = self.parent_view.effective_scale
        sheet_cx, sheet_cy = self.parent_view.to_sheet((cx_view, cy_view))

        # Circle radius in sheet mm: detail's 3D radius × parent's scale.
        # (3D radius is already in mm; scale is dimensionless.)
        sheet_r = self.detail_view.radius_3d * scale

        # ── Compute leader endpoint and label position ──────────────────
        # Normalize leader_direction.
        import math
        ldx, ldy = self.leader_direction
        lmag = math.sqrt(ldx * ldx + ldy * ldy)
        if lmag < 1e-12:
            ldx, ldy = 1.0, 1.0
            lmag = math.sqrt(2.0)
        ldx, ldy = ldx / lmag, ldy / lmag

        # Leader start: on the circle's edge, in the leader direction.
        leader_x0 = sheet_cx + sheet_r * ldx
        leader_y0 = sheet_cy + sheet_r * ldy
        # Leader end: _LEADER_LENGTH_MM further along the direction.
        leader_x1 = leader_x0 + _LEADER_LENGTH_MM * ldx
        leader_y1 = leader_y0 + _LEADER_LENGTH_MM * ldy
        # Label anchor: _LABEL_GAP_MM past the leader endpoint.
        label_x = leader_x1 + _LABEL_GAP_MM * ldx
        label_y = leader_y1 + _LABEL_GAP_MM * ldy

        # ── Emit SVG ────────────────────────────────────────────────────
        from kenforma.drawing.annotation._svg_helpers import svg_font_size
        from kenforma.drawing.backend._styles import fmt
        backend._lines.append(
            '    <g class="detail-callout">'
        )
        # Circle: thin, dashed-looking convention varies (Y14.3 says
        # "thin solid circle"; ISO 128 says "chain-thin line"). We go
        # with thin solid black, which matches both as a reasonable
        # default.
        backend._lines.append(
            f'      <circle cx="{fmt(sheet_cx)}" cy="{fmt(sheet_cy)}" '
            f'r="{fmt(sheet_r)}" fill="none" stroke="black" '
            f'stroke-width="{fmt(_CIRCLE_STROKE_MM)}"/>'
        )
        # Leader line.
        backend._lines.append(
            f'      <line x1="{fmt(leader_x0)}" y1="{fmt(leader_y0)}" '
            f'x2="{fmt(leader_x1)}" y2="{fmt(leader_y1)}" '
            f'stroke="black" stroke-width="{fmt(_CIRCLE_STROKE_MM)}"/>'
        )
        # Label text. The outer SVG uses a Y-flip transform; text needs
        # a local re-flip (scale(1, -1)) so it reads upright. This
        # matches the title-block template's text-handling pattern.
        from kenforma.drawing.backend.svg import _xml_escape
        backend._lines.append(
            f'      <g transform="translate({fmt(label_x)},{fmt(label_y)}) '
            f'scale(1,-1)">'
        )
        backend._lines.append(
            f'        <text x="0" y="0" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" '
            f'font-size="{svg_font_size(_LABEL_FONT_MM)}" '
            f'font-weight="bold">'
            f'DETAIL {_xml_escape(self.label)}</text>'
        )
        backend._lines.append('      </g>')
        backend._lines.append('    </g>')

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """PDF parallel to ``render``. Draws the magnification circle,
        leader line, and bold ``DETAIL X`` label."""
        geom = self._compute_geometry()
        if geom is None:
            return
        from kenforma.drawing.annotation._pdf_helpers import (
            pdf_draw_line, pdf_draw_text,
        )

        sheet_cx, sheet_cy, sheet_r = geom['circle']
        leader_xy = geom['leader']
        label_xy  = geom['label']

        c = backend._canvas
        c.saveState()
        c.setStrokeColorRGB(0, 0, 0)
        c.setLineWidth(_CIRCLE_STROKE_MM)
        c.setFillColorRGB(0, 0, 0)
        # Circle.
        c.circle(sheet_cx, sheet_cy, sheet_r, stroke=1, fill=0)
        # Leader.
        pdf_draw_line(c, leader_xy[0], leader_xy[1])
        # Label.
        pdf_draw_text(c, label_xy[0], label_xy[1],
                      f'DETAIL {self.label}',
                      size=_LABEL_FONT_MM, anchor='start', bold=True)
        c.restoreState()

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """TikZ parallel to ``render`` — same geometry, TikZ emit."""
        from kenforma.drawing.annotation._latex_helpers import (
            tex_draw_circle, tex_draw_line, tex_draw_text,
        )

        geom = self._compute_geometry()
        if geom is None:
            return

        sheet_cx, sheet_cy, sheet_r = geom['circle']
        leader_xy = geom['leader']
        label_xy = geom['label']

        tex_draw_circle(backend, sheet_cx, sheet_cy, sheet_r,
                        width_mm=_CIRCLE_STROKE_MM)
        tex_draw_line(backend, leader_xy[0], leader_xy[1],
                      width_mm=_CIRCLE_STROKE_MM)
        tex_draw_text(backend, label_xy[0], label_xy[1],
                      f'DETAIL {self.label}',
                      size=_LABEL_FONT_MM, anchor='start', bold=True)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """R12 parallel to ``render`` — same geometry, DXF emit.

        The callout circle is a true ``CIRCLE``, which is what a CAM
        package would need if it ever cared where the detail was taken
        from."""
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_circle, dxf_draw_line, dxf_draw_text,
        )

        geom = self._compute_geometry()
        if geom is None:
            return

        sheet_cx, sheet_cy, sheet_r = geom['circle']
        leader_xy = geom['leader']
        label_xy = geom['label']

        dxf_draw_circle(backend, sheet_cx, sheet_cy, sheet_r)
        dxf_draw_line(backend, leader_xy[0], leader_xy[1],
                      width_mm=_CIRCLE_STROKE_MM)
        dxf_draw_text(backend, label_xy[0], label_xy[1],
                      f'DETAIL {self.label}',
                      size=_LABEL_FONT_MM, anchor='start', bold=True)

    def _compute_geometry(self):
        """Shared between SVG ``render`` and PDF ``render_pdf`` — would
        be a refactor of the SVG path too, but for now just used by
        the PDF render. Returns dict of {'circle': (cx, cy, r),
        'leader': (p0, p1), 'label': (lx, ly)} or None if parent has
        no HLR data."""
        cx_view, cy_view = self._project_centre_through_parent()

        if self.parent_view.hidden_line_data().bbox is None:
            return None
        scale = self.parent_view.effective_scale
        sheet_cx, sheet_cy = self.parent_view.to_sheet((cx_view, cy_view))
        sheet_r  = self.detail_view.radius_3d * scale

        import math
        ldx, ldy = self.leader_direction
        lmag = math.sqrt(ldx * ldx + ldy * ldy)
        if lmag < 1e-12:
            ldx, ldy = 1.0, 1.0
            lmag = math.sqrt(2.0)
        ldx, ldy = ldx / lmag, ldy / lmag

        leader_x0 = sheet_cx + sheet_r * ldx
        leader_y0 = sheet_cy + sheet_r * ldy
        leader_x1 = leader_x0 + _LEADER_LENGTH_MM * ldx
        leader_y1 = leader_y0 + _LEADER_LENGTH_MM * ldy
        label_x = leader_x1 + _LABEL_GAP_MM * ldx
        label_y = leader_y1 + _LABEL_GAP_MM * ldy

        return {
            'circle': (sheet_cx, sheet_cy, sheet_r),
            'leader': ((leader_x0, leader_y0), (leader_x1, leader_y1)),
            'label':  (label_x, label_y),
        }

    # ── Internals ───────────────────────────────────────────────────────────

    def _project_centre_through_parent(self) -> tuple:
        """Project the detail view's 3D centre through the parent view's
        projector to a 2D point in parent-view-frame mm.

        Returns ``(x, y)`` in the parent's view-frame (pre-scale,
        pre-sheet-translation) coordinates. The render method then
        applies the parent's bbox-centre + scale + pos to land it on
        the sheet.

        Triggers OCC import; raises ``HLRUnavailableError`` if pythonocc
        isn't installed.
        """
        from kenforma.drawing.view._hidden_line import (
            _occ_available, HLRUnavailableError, _project_point,
            projector_for,
        )
        if not _occ_available():
            raise HLRUnavailableError(
                'pythonocc-core is required to render DetailCallout '
                '(needs the projector for the parent view).'
            )
        from OCC.Core.gp import gp_Pnt

        # ``projector_for``, and not a projector built here.
        #
        # This site used to build its own from the two-argument
        # ``gp_Ax2``, with a comment saying it matched the parent's HLR
        # run. It did not, and had not since the run gained a screen
        # frame: the two-argument form lets OCC pick the rotation about
        # the look direction, and the sign of the main direction is the
        # one #387 corrected. Measured on ``bracket``'s first bolt hole
        # at (19.05, 19.05, 6.35), the callout circle landed 17.961 to
        # 38.100 mm from the feature it points at, on a part 152.4 mm
        # across -- six of seven views before #387 and **all seven**
        # after, because that PR moved ``projector_for`` and this site
        # stayed where it was.
        #
        # ``docs/drawing-view-frame-2026-09-07.md`` 4c said the
        # projector had one home. It named four sites and merged them;
        # this was a fifth, in ``annotation/`` rather than ``view/``,
        # and the guard test that exists to catch exactly this scanned
        # only ``view/``. It scans both now.
        cx, cy, cz = self.detail_view.center_3d
        return _project_point(
            projector_for(self.parent_view.effective_look_dir),
            gp_Pnt(cx, cy, cz))
