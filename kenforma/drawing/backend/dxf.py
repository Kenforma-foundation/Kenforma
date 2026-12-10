"""
kenforma.drawing.backend.dxf
============================
DXF output backend — Phase D6 item 3.

Andrew's three answers (``docs/phase-d6-dxf-design.md`` §5) are what this
is shaped by:

* **R12, and ASCII glyphs.** R12 is what every CAM package reads. R12
  *can* carry ⌖ and Ⓜ — ezdxf writes the ``\\U+2300`` escapes correctly
  — but a classic SHX font on the receiving end has no glyph for them
  and draws a box, so this degrades exactly as the PDF backend does.
* **True ``CIRCLE`` and ``ARC``.** The reason the HLR seam changed
  first. A ⌀9.525 hole used to arrive as a 32-gon inscribed in the true
  circle, 0.02293 mm of chord sagitta against a ±0.025 tolerance —
  invisible on a sheet, 32 straight moves to a CAM package. It is now a
  ``CIRCLE`` entity of the dimensioned radius.
* **Draft-only.** A DXF cannot be released; ``RELEASE_BACKEND`` stays
  ``'latex'``.

Why every stroke is a POLYLINE
------------------------------
Y14.2 wants a visible outline heavier than a dimension line, and **R12
has no lineweight attribute** — group 370 is R2000+ and is dropped on
write, measured in the written file. ``POLYLINE`` constant width (groups
40/41) is what survives, so ``dxf_draw_line`` emits a two-vertex
polyline rather than a ``LINE``.

``CIRCLE`` and ``ARC`` cannot carry width at all, so they come out at
the default weight. That is a real, small loss against the other three
backends, and it is the price of the entity being a circle — which is
the whole point.

No transform stack
------------------
SVG nests ``<g transform>``, PDF pushes canvas state, TikZ opens a
scope. R12 modelspace has none of that short of ``BLOCK`` definitions,
which are out of scope here. So the view transform — position, scale,
and the bbox centring — is applied in Python before anything is
emitted, including to a circle's centre and radius. Uniform scale with
no rotation and no reflection, so angles pass through untouched.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from kenforma.drawing.backend._backend_base import Backend
from kenforma.drawing.backend._styles import (
    DASH_HIDDEN,
    categories_for_view,
    category_style,
    SHEET_OUTLINE_STYLE,
)

if TYPE_CHECKING:
    from kenforma.drawing.document import Annotation, Drawing
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view.orthographic import OrthographicView


#: The DXF version. R12 per Andrew's Q2 — see the module docstring.
DXF_VERSION: str = 'R12'

#: Dash patterns from ``_styles`` mapped onto R12 linetype names. Only
#: the distinction between solid and hidden reaches DXF, because R12
#: linetypes are named rather than described at the point of use.
#:
#: This comment used to say these were the linetypes
#: ``ezdxf.new(setup=True)`` installs. It installs ``Continuous``,
#: ``CENTER``, ``DASHED``, ``DASHDOT``, ``DOT``, ``PHANTOM`` and
#: ``DIVIDE`` — **not** ``HIDDEN**. Every hidden line this backend has
#: ever written therefore named a linetype its own file did not define,
#: and a reader falls back to continuous: hidden geometry drawn solid
#: and indistinguishable from visible, on the format that goes to the
#: vendor. ``begin_drawing`` defines it now, from ``_styles``' own dash
#: pattern rather than by borrowing ``DASHED``, whose dashes are a
#: different length — so all four backends draw the same hidden line.
_LINETYPE_FOR_CATEGORY = {
    'visible_sharp':   None,
    'visible_smooth':  None,
    'visible_outline': None,
    'hidden_sharp':    'HIDDEN',
    'hidden_smooth':   'HIDDEN',
}

def _dxf_pattern(dasharray: str) -> list:
    """A ``_styles`` dash string as an R12 linetype pattern.

    ``_styles`` writes a dash as SVG does — ``'2.1 1.05'``, alternating
    on and off lengths in mm. DXF wants ``[total, dash, -gap, ...]``
    with gaps negative. Converted rather than re-typed so the hidden
    line in a DXF is the same length as the one in the SVG beside it;
    two hand-written copies of 2.1 would be one edit away from not
    being.
    """
    lengths = [float(v) for v in dasharray.split()]
    return [sum(lengths)] + [
        length if index % 2 == 0 else -length
        for index, length in enumerate(lengths)
    ]


#: Where the skipped-annotation notice starts, sheet mm from the
#: lower-left, and how tall its lines are.
_SKIP_NOTICE_ORIGIN: tuple = (5.0, 5.0)
_SKIP_NOTICE_HEIGHT_MM: float = 3.0


class DXFBackend(Backend):
    """Render a Drawing to a single R12 DXF file using ezdxf."""

    #: The symbol-registry key, not this backend's identity — the same
    #: borrowing the PDF backend does, and for the same reason: the
    #: registry's ``'svg'`` entries are the Unicode ones, and
    #: ``ascii_glyphs`` below is what actually selects the degradation.
    name: str = 'svg'

    #: Andrew's Q1. R12 encodes the Y14.5 glyphs correctly and a
    #: receiving SHX font still cannot draw them, so a frame arrives as
    #: ``POS ⌀0.254 M | A | B M`` in ASCII rather than as a row of
    #: boxes.
    ascii_glyphs: bool = True

    def __init__(self):
        self.doc = None
        self.modelspace = None
        self._skip_notices: list = []

    # ── begin_drawing ────────────────────────────────────────────────────────

    def begin_drawing(self, drawing: 'Drawing', out_path: Path) -> None:
        """Open an R12 document with the linetypes this backend names."""
        import ezdxf

        from kenforma.drawing.annotation._dxf_helpers import (
            DXF_LAYER, DXF_LINETYPE_HIDDEN,
        )

        self.doc = ezdxf.new(DXF_VERSION, setup=True)
        self.modelspace = self.doc.modelspace()
        self._drawing = drawing
        self._skip_notices = []
        if DXF_LAYER not in self.doc.layers:
            self.doc.layers.add(DXF_LAYER)
        if DXF_LINETYPE_HIDDEN not in self.doc.linetypes:
            self.doc.linetypes.add(
                DXF_LINETYPE_HIDDEN,
                pattern=_dxf_pattern(DASH_HIDDEN),
                description='Hidden line (kenforma _styles DASH_HIDDEN)')

    # ── render_sheet ─────────────────────────────────────────────────────────

    def render_sheet(self, sheet: 'Sheet') -> None:
        """The sheet border, as a closed width-carrying polyline.

        Drawn edge-on rather than inset. PDF insets by half a stroke
        because a viewer clips to the mediabox; a DXF has no page to be
        clipped by, so the border sits exactly on the nominal sheet
        rectangle where a CAM operator measuring from it expects it.
        """
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_polyline

        w, h = sheet.width_mm, sheet.height_mm
        dxf_draw_polyline(
            self, [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)],
            width_mm=SHEET_OUTLINE_STYLE['stroke_width'], close=True)

    # ── render_view ──────────────────────────────────────────────────────────

    def render_view(self, view: 'OrthographicView') -> None:
        """One view's projected geometry, curves kept as curves.

        Everything here is the SVG backend's positioning arithmetic done
        in Python instead of in a transform attribute: ``view.pos`` is
        where the projected bbox centre lands, and the geometry is
        scaled about that centre.
        """
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_arc, dxf_draw_circle, dxf_draw_polyline,
        )

        data = view.hidden_line_data()
        if data.bbox is None:
            return

        scale = view.effective_scale
        # DXF has no group transform, so unlike SVG, PDF and TikZ this
        # backend maps every point itself. It used to do that with a
        # local closure spelling out the same arithmetic the view owns;
        # this is an alias, so the call sites below are unchanged.
        to_sheet = view.to_sheet

        for category in categories_for_view(view):
            polylines = getattr(data, category, None)
            if not polylines:
                continue
            width = category_style(
                category,
                getattr(getattr(self, '_drawing', None), 'sheet', None),
            )['stroke_width']
            linetype = _LINETYPE_FOR_CATEGORY.get(category)

            for polyline in polylines:
                curve = getattr(polyline, 'curve', None)
                kind = getattr(curve, 'kind', None)

                if kind == 'circle':
                    centre = to_sheet(curve.center)
                    dxf_draw_circle(self, centre[0], centre[1],
                                    curve.radius * scale, linetype=linetype)
                    continue
                if kind == 'arc':
                    centre = to_sheet(curve.center)
                    dxf_draw_arc(self, centre[0], centre[1],
                                 curve.radius * scale,
                                 curve.start_angle, curve.end_angle,
                                 linetype=linetype)
                    continue

                if kind == 'line':
                    # Two vertices, not thirty-three. HLR samples every
                    # edge at ``EDGE_SAMPLES`` regardless of what it is,
                    # so a straight edge arrives as 33 collinear points
                    # — invisible on a sheet, and 32 moves to the CAM
                    # package reading this. The curve says which two
                    # points are the edge.
                    dxf_draw_polyline(
                        self, [to_sheet(curve.start), to_sheet(curve.end)],
                        width_mm=width, linetype=linetype)
                    continue

                # No identity: HLR gave a B-spline or something else it
                # could not name, and the samples are all there is.
                dxf_draw_polyline(self, [to_sheet(p) for p in polyline],
                                  width_mm=width, linetype=linetype)

        from kenforma.drawing.view.section import SectionView
        from kenforma.drawing.view.detail import DetailView
        if isinstance(view, SectionView) and view.hatch_enabled:
            self._render_section_hatching(view, scale, to_sheet)
        if isinstance(view, SectionView):
            self._render_section_label(view)
        if isinstance(view, DetailView):
            self._render_detail_label(view)

    def _render_section_hatching(self, view, scale: float, to_sheet) -> None:
        """Hatch the cut faces, at a scale-invariant density.

        R12 has no ``HATCH`` entity — group 370 and everything else
        R2000+ is unavailable here (§1 of the design note) — so the
        hatching goes out as what the other three backends emit anyway:
        line segments. Nothing is lost by it; a CAM package reading this
        gets the same geometry either way.

        The spacing arithmetic is the SVG and LaTeX backends' own:
        hatching spacing is a drawing-mm quantity, so the generator is
        asked for ``hatch_spacing_mm / scale`` in view-frame mm and
        ``to_sheet`` multiplies it back. Unlike the other three this
        backend has no transform stack, so each endpoint is mapped
        here — the same trade ``render_view`` above makes.
        """
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_polyline
        from kenforma.drawing.view._hatching import (
            HATCH_LINE_WIDTH_MM, generate_hatch_segments,
        )

        if scale <= 0:
            return
        cut_regions = view.cut_face_regions_2d()
        if not cut_regions:
            return

        effective_spacing = view.hatch_spacing_mm / scale
        for polygon, holes in cut_regions:
            try:
                segments = generate_hatch_segments(
                    polygon,
                    holes=holes,
                    angle_deg=view.hatch_angle_deg,
                    spacing_mm=effective_spacing,
                )
            except ValueError:
                # Degenerate polygon; the cut-face identifier filters
                # these upstream, so this should not happen in practice.
                continue
            for (p0, p1) in segments:
                dxf_draw_polyline(self, [to_sheet(p0), to_sheet(p1)],
                                  width_mm=HATCH_LINE_WIDTH_MM)

    def _render_section_label(self, view) -> None:
        """Emit the cutting plane and ``SECTION A-A``, or neither."""
        from kenforma.drawing.view.section import draw_cutting_plane
        draw_cutting_plane(self, view)
        self._render_view_caption(view)

    def _render_detail_label(self, view) -> None:
        """Emit ``DETAIL A`` under the view, in sheet millimetres."""
        self._render_view_caption(view)

    def _render_view_caption(self, view) -> None:
        """Emit a view title under the view, in sheet millimetres."""
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_text
        from kenforma.drawing.layout.lead_rulings import caption_emit_lines

        for x, y, text, size in caption_emit_lines(view):
            dxf_draw_text(self, x, y, text,
                          size=size, anchor='middle', bold=True)

    # ── render_annotation ────────────────────────────────────────────────────

    def render_annotation(self, annotation: 'Annotation',
                          drawing: 'Drawing') -> None:
        """Dispatch to the annotation's ``render_dxf``.

        An annotation without one raises ``AnnotationUnsupported`` so
        ``Backend.render`` records it as a skip — the same contract the
        PDF backend has, and for the same reason: a DXF that came back
        missing a dimension with nothing anywhere to say so is the
        silent-loss trap this package keeps closing.
        """
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported

        render_dxf = getattr(annotation, 'render_dxf', None)
        if render_dxf is None:
            raise AnnotationUnsupported(
                f'{type(annotation).__name__} has no render_dxf() method, so '
                f'the DXF backend cannot draw it.')
        render_dxf(self, drawing)

    def note_skipped_annotation(self, skip) -> None:
        """Remember a skip so ``finalize`` can put it on the sheet."""
        self._skip_notices.append(skip)

    # ── render_title_block ───────────────────────────────────────────────────

    def render_title_block(self, drawing: 'Drawing') -> None:
        """The Y14.1 title block, from the shared layout tables.

        Not a fourth transcription of the same millimetres: the
        dividers and labels are the ones ``layout/title_block.py``
        holds, which the TikZ backend already draws from.
        """
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_polyline, dxf_draw_text,
        )
        from kenforma.drawing.layout.sheet_format import title_block_origin
        from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES
        from kenforma.drawing.layout.title_block import (
            slots_for_drawing,
            title_block_placed_runs,
            title_block_spec,
        )

        sheet = drawing.sheet
        block_w, block_h, dividers, _labels = title_block_spec(sheet)
        tx, ty = title_block_origin(sheet)
        slots = slots_for_drawing(drawing, backend_name='dxf')
        runs = title_block_placed_runs(
            drawing, backend_name='dxf', slots=slots)

        dxf_draw_polyline(
            self,
            [(tx, ty), (tx + block_w, ty),
             (tx + block_w, ty + block_h),
             (tx, ty + block_h)],
            width_mm=CENTRELINE_RULES.visible_width_mm, close=True)

        for (x0, y0), (x1, y1) in dividers:
            dxf_draw_polyline(self, [(tx + x0, ty + y0), (tx + x1, ty + y1)],
                              width_mm=0.3)

        for run in runs:
            if not run.text:
                continue
            # Group 40 is the capital height (the em, on the revision
            # row) in the default STANDARD txt style. The placement
            # size is the shared run. txt's advance per capital is
            # not the DejaVu table, so this does not claim the ink
            # width matches SVG, PDF or LaTeX within 0.05 mm.
            dxf_draw_text(self, tx + run.x, ty + run.baseline, run.text,
                          size=run.size_mm, anchor='start', bold=run.bold)

    # ── finalize ─────────────────────────────────────────────────────────────

    def finalize(self, out_path: Path) -> None:
        """Write the document.

        ``saveas`` rather than writing to a text stream: the byte
        encoder is what turns ⌀ into the R12 ``\\U+2300`` escape, and a
        text stream bypasses it and emits raw UTF-8 under a header that
        declares ANSI_1252. Measured, and the reason this says so.
        """
        if self.doc is None:
            raise RuntimeError('DXFBackend.finalize called before '
                               'begin_drawing.')
        self._draw_skip_notice()
        self.doc.saveas(str(out_path))
        self.doc = None
        self.modelspace = None

    def _draw_skip_notice(self) -> None:
        """Put every skipped annotation on the sheet as text.

        A DXF has no comment a CAM package will show anyone, so the
        notice is drawn. Last, so nothing covers it.
        """
        if not self._skip_notices:
            return

        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_text

        x, y = _SKIP_NOTICE_ORIGIN
        lines = [f'{len(self._skip_notices)} ANNOTATION(S) NOT DRAWN:']
        lines += [f'  {s.annotation_type}: {s.reason}'
                  for s in self._skip_notices]
        for index, line in enumerate(reversed(lines)):
            dxf_draw_text(self, x, y + index * _SKIP_NOTICE_HEIGHT_MM * 1.4,
                          line, size=_SKIP_NOTICE_HEIGHT_MM, anchor='start')


def export(drawing, path, *, strict: bool = False, compile: bool = False):
    """Write ``drawing`` as DXF.

    Same signature as the SVG and PDF entry points: ``path`` plus
    ``strict`` and ``compile``. The bytes are ``Drawing.export(...,
    backend='dxf')``. ``compile`` is only meaningful for the LaTeX
    backend; passing it here raises the same ``ValueError``.
    """
    return drawing.export(path, backend='dxf', strict=strict, compile=compile)
