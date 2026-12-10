"""
kenforma.drawing.backend.pdf
============================
PDF output backend — Phase D3 Thread C.

Built on reportlab. Mirrors ``SVGBackend``'s structure: ``begin_drawing``
opens a ``reportlab.pdfgen.canvas.Canvas``, ``render_sheet`` draws the
sheet outline, ``finalize`` calls ``canvas.save()`` to write the PDF.

C1 (this commit) ships the lifecycle: open → sheet → save. The
``render_view`` / ``render_annotation`` / ``render_title_block`` hooks
are no-op stubs, so a Drawing exported to PDF at this point produces
a blank-page-with-outline. C2 fills the hooks with the same Y14.2
styling as the SVG backend.

Coordinate frame
----------------
reportlab's native unit is **points** (1 inch = 72 pt). The kenforma
drawing pipeline works in millimetres throughout. We open the canvas
at point dimensions but immediately apply a transform that lets us
think and draw in mm:

    canvas.scale(MM_TO_PT, MM_TO_PT)

After this scale, all subsequent ``canvas.line(x1, y1, x2, y2)`` calls
use mm directly. The sheet's lower-left corner is at (0, 0) in mm.

Y-flip
------
reportlab's coordinate origin is **bottom-left** with Y growing upward
— the engineering convention kenforma uses. No Y-flip transform needed
(unlike SVG, which has top-left origin and needs the outer
``scale(1, -1)`` wrapper). Annotation text in PDF is right-side-up by
default.

Coordinate-frame note for C2
----------------------------
SVG's render_view applies multiple transforms (Y-flip + translate +
scale + bbox-centre) to position view geometry on the sheet. The PDF
equivalent uses ``canvas.saveState()`` + ``canvas.translate()`` +
``canvas.scale()`` then ``canvas.restoreState()``. The math is the
same — view-frame mm get scaled by ``view.scale`` and translated to
``view.pos`` minus the bbox centre — but PDF doesn't need the Y-flip.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from kenforma.drawing.backend._backend_base import Backend
from kenforma.drawing.backend._styles import (
    SHEET_OUTLINE_STYLE,
    fmt,
)

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing, Annotation
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view.orthographic import OrthographicView


# ── Unit conversion ───────────────────────────────────────────────────────────

#: Conversion factor from millimetres to PostScript points.
#: 1 inch = 25.4 mm = 72 pt → 1 mm = 72/25.4 pt ≈ 2.83464567 pt.
MM_TO_PT: float = 72.0 / 25.4


# ── The skipped-annotation notice ─────────────────────────────────────────────
#
# SVG's answer to a skipped annotation is a comment in the file. PDF cannot
# copy that literally — nobody opens a PDF in a text editor — and a PDF is
# the artefact that actually gets printed and handed to a machinist, so the
# loss has to be legible on the sheet as well as in the file. Both channels,
# for the reason the SVG placeholder gives: logging can be reconfigured out
# from under a caller, the file on disk cannot.

#: Heading of the on-sheet notice. Deliberately shaped like
#: ``DRAFT_GDT_MARKING``: a drawing that lost an annotation must not be
#: mistakable for a complete one, and that is a statement about the sheet,
#: not about the log.
SKIP_NOTICE_HEADING: str = 'INCOMPLETE — {n} ANNOTATION{s} NOT DRAWN'

#: Inset from the sheet's top-left corner, matching the title block's own
#: margin so the two read as the same furniture.
SKIP_NOTICE_MARGIN_MM: float = 5.0

#: Heading and body text heights in mm. The body matches the title block's
#: label size; the heading is the frame text height, so the notice reads at
#: the same weight as an annotation rather than as fine print.
SKIP_NOTICE_HEADING_HEIGHT_MM: float = 3.5
SKIP_NOTICE_LINE_HEIGHT_MM: float = 2.5

#: Vertical pitch between body lines, and padding inside the box.
SKIP_NOTICE_LINE_PITCH_MM: float = 3.4
SKIP_NOTICE_PADDING_MM: float = 2.0

#: Longest reason text carried onto the sheet before it is elided. A
#: reason is a sentence written for a log; the sheet needs enough of it to
#: identify which annotation went missing, and the full text is in the
#: export warnings and in the document keywords either way.
SKIP_NOTICE_REASON_CHARS: int = 68

#: How many skips are listed individually before the notice summarises the
#: rest. A sheet that lost twenty annotations has a different problem than
#: a legible list would help with.
SKIP_NOTICE_MAX_LINES: int = 6

#: Width of the notice box, in mm. Wide enough for a full elided reason at
#: the body text size, and narrower than the sheet's smallest supported
#: width so it never runs off the left edge of an A-size portrait sheet.
SKIP_NOTICE_WIDTH_MM: float = 150.0

#: On-sheet draft mark after a part edit. Fixed string, no format fields.
#: Drawn with the same white box as ``SKIP_NOTICE_HEADING``. When both
#: notices exist, the skip notice keeps the top-left corner and this one
#: sits below it, separated by ``SKIP_NOTICE_MARGIN_MM``.
REBUILD_DRAFT_NOTICE: str = 'DRAFT — REBUILT FROM A CHANGED PART'


# ── PDFBackend ────────────────────────────────────────────────────────────────

class PDFBackend(Backend):
    """Render a Drawing to a single PDF file using reportlab.

    Lifecycle matches ``Backend.render``'s canonical order: open
    canvas → sheet outline → views → annotations → title block →
    save. C1 implements the lifecycle plus the sheet-outline layer;
    C2 adds view, annotation, and title-block rendering.
    """

    #: Backend identifier consumed by the cross-backend symbol
    #: registry. PDF uses the same SVG glyphs (unicode characters)
    #: rather than LaTeX macros — reportlab handles unicode directly
    #: when the font supports it. We point at the SVG entries to
    #: reuse the existing unicode glyphs for ⌀ / ° / etc.
    name: str = 'svg'

    #: Draw GD&T with the ASCII text form of D5-6 rather than the
    #: Unicode glyphs, because the font this backend actually has
    #: cannot draw them.
    #:
    #: Measured, not assumed. ``_pdf_helpers`` registers DejaVu Sans
    #: when present precisely so that ⌀, ° and ± render — and they do,
    #: which is why ``name`` stays ``'svg'`` and dimensions keep their
    #: Unicode prefixes. But DejaVu's notdef width is 6.00 at 10 pt,
    #: and at that width sit ⌖ position, Ⓜ MMC, Ⓛ LMC, ⌭ cylindricity,
    #: ⌰ total runout, ⌯ symmetry, ⌒ and ⌓ profile, and ⏤
    #: straightness: nine of the fourteen characteristics and both
    #: material modifiers. Half a frame would come out as boxes, and
    #: on a fallback to Helvetica all fourteen would.
    #:
    #: So PDF is geometrically correct and typographically plain, which
    #: is exactly what design doc §6 specifies — and why a GD&T drawing
    #: rendered here carries the draft marking and cannot be released.
    #: Constructed vector glyphs are TikZ's job (D5-8), and this
    #: measurement is the direct evidence for that decision.
    ascii_glyphs: bool = True

    def __init__(self):
        self._canvas = None
        self._sheet_width_mm: float = 0.0
        self._sheet_height_mm: float = 0.0
        #: Skips collected by ``note_skipped_annotation``, drawn by
        #: ``finalize``. Separate from ``Backend.skipped`` so the hook
        #: the ABC offers is the one that feeds the output, rather than
        #: this backend reaching around it into the base class's list.
        self._skip_notices: list = []
        self._document_skips: list = []

    # ── begin_drawing ────────────────────────────────────────────────────────

    def begin_drawing(self, drawing: 'Drawing', out_path: Path) -> None:
        """Open a reportlab Canvas at the sheet's dimensions in points,
        then apply a mm-scale transform so the rest of the backend
        thinks in millimetres."""
        # Local import: reportlab is a hard dep but importing it at
        # module load means every kenforma import pays the cost, even
        # for users who never export PDF. Lazy import keeps the
        # cold-start light.
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import portrait

        sheet = drawing.sheet
        self._sheet_width_mm  = sheet.width_mm
        self._sheet_height_mm = sheet.height_mm
        # Reset per render, the way Backend.render resets self.skipped —
        # a backend instance reused for a second drawing must not stamp
        # the first drawing's losses onto it.
        self._skip_notices = []
        self._drawing = drawing
        self._notice_boxes = []
        # Multi-page export accumulates every sheet's skips here so the
        # document keywords name all of them. Empty on a one-sheet
        # render, which keeps ``_set_skip_keywords`` on ``_skip_notices``.
        self._document_skips = []

        # Canvas opened directly at the output path — reportlab
        # streams to disk. The pagesize is in points.
        page_w_pt = sheet.width_mm * MM_TO_PT
        page_h_pt = sheet.height_mm * MM_TO_PT

        self._canvas = canvas.Canvas(
            str(out_path),
            pagesize=(page_w_pt, page_h_pt),
        )

        # Metadata for the PDF document properties.
        title = drawing.metadata.title or '(untitled drawing)'
        self._canvas.setTitle(title)
        author = drawing.metadata.author
        if author:
            self._canvas.setAuthor(author)
        # Subject = sheet info, matches the SVG ``<desc>`` content.
        self._canvas.setSubject(
            f'Kenforma drawing — {sheet.scale} {sheet.projection}'
        )
        self._canvas.setCreator('kenforma')

        # Switch to mm coordinates for the rest of the backend's
        # drawing calls. After this, canvas.line(0, 0, 100, 50) draws
        # a line from (0mm, 0mm) to (100mm, 50mm).
        self._canvas.scale(MM_TO_PT, MM_TO_PT)

    # ── render_sheet ─────────────────────────────────────────────────────────

    def render_sheet(self, sheet: 'Sheet') -> None:
        """Sheet outline as a thin rectangle, matching SVG's
        ``SHEET_OUTLINE_STYLE``.

        Implementation note: the rect is drawn **inset by half the
        stroke width** so the stroke's outer edge sits exactly on the
        page boundary rather than half-outside it. PDF viewers clip
        strictly to the mediabox, so an edge-on stroke (the natural
        "rect at (0,0) with size = page-size" idiom) gets half its
        width clipped, plus a white fill over a white page is
        invisible anyway. SVG renderers don't clip to viewBox, which
        is why ``SVGBackend.render_sheet`` can be edge-on without
        showing this issue.
        """
        style = SHEET_OUTLINE_STYLE
        stroke_w_mm = style['stroke_width']
        # Inset = half the stroke width. After insetting, the stroke's
        # outer edge sits at (0, 0) → (width_mm, height_mm) and its
        # inner edge at (stroke_w_mm, stroke_w_mm) →
        # (width_mm - stroke_w_mm, height_mm - stroke_w_mm). The full
        # stroke is inside the mediabox; nothing clipped.
        inset = stroke_w_mm / 2.0

        self._canvas.setStrokeColorRGB(*_hex_to_rgb(style['stroke']))
        # stroke-width is in mm (the canvas is in mm-scale).
        self._canvas.setLineWidth(stroke_w_mm)

        # White fill matches SVG. reportlab needs an explicit fill
        # colour even when not painting fill.
        self._canvas.setFillColorRGB(*_hex_to_rgb_or_white(style.get('fill')))

        # rect(x, y, width, height, stroke=1, fill=1)
        # The fill paints first (white), then the stroke (black) on top.
        self._canvas.rect(
            inset, inset,
            sheet.width_mm  - 2 * inset,
            sheet.height_mm - 2 * inset,
            stroke=1, fill=1,
        )

    # ── render_view ──────────────────────────────────────────────────────────

    def render_view(self, view: 'OrthographicView') -> None:
        """Emit one orthographic view's projected geometry.

        Mirrors ``SVGBackend.render_view``'s structure: triggers HLR
        (lazy, cached on the view), then walks the polyline categories
        in Y14.2 paint order, applying the per-category stroke style.

        Coordinate transform (matches SVG's nested-group transform):

          1. translate to view.pos on the sheet
          2. scale by view.scale (or 1.0 default)
          3. translate the bbox centre to the origin

        Applied right-to-left under reportlab's pre-multiplication
        convention via ``saveState()`` + transform calls; restored
        at the end of this method so the next view/annotation starts
        from a clean coordinate frame.
        """
        from kenforma.drawing.backend._styles import (
            categories_for_view,
            category_style,
            DASH_SOLID,
            view_group_style,
        )

        data = view.hidden_line_data()
        if data.bbox is None:
            return    # no visible geometry

        xmin, ymin, xmax, ymax = data.bbox
        bx = (xmin + xmax) / 2.0
        by = (ymin + ymax) / 2.0
        px, py = view.pos
        scale = view.effective_scale

        c = self._canvas
        c.saveState()
        # Right-to-left application of the SVG group transform:
        #   translate(-bx,-by) then scale(s) then translate(px,py)
        # In reportlab's post-multiplied stack we call them in
        # readable order: translate, scale, translate.
        c.translate(px, py)
        c.scale(scale, scale)
        c.translate(-bx, -by)

        for category in categories_for_view(view):
            polylines = getattr(data, category, None)
            if not polylines:
                continue
            style = view_group_style(
                category_style(
                    category,
                    getattr(getattr(self, '_drawing', None), 'sheet', None),
                ),
                scale,
            )
            c.setStrokeColorRGB(*_hex_to_rgb(style['stroke']))
            # Sheet-mm weight, divided by the view scale so the
            # canvas ``scale(s)`` leaves the paper stroke unchanged.
            c.setLineWidth(style['stroke_width'])

            # Dash pattern. SVG's stroke-dasharray "2 1" means
            # 2-on-1-off pattern; reportlab takes a tuple of dash
            # lengths and uses the same alternation.
            dash = style.get('dasharray')
            if dash and dash != DASH_SOLID:
                # Parse "a b c d" string into a list of floats.
                pattern = [float(x) for x in dash.split()]
                c.setDash(pattern)
            else:
                c.setDash([])     # solid

            for polyline in polylines:
                _draw_polyline(c, polyline)

        from kenforma.drawing.view.section import SectionView
        if isinstance(view, SectionView) and view.hatch_enabled:
            self._render_section_hatching(view, scale)

        c.restoreState()

        # Caption in sheet mm, after the view transform is gone, so
        # the lettering height does not inherit the view scale.
        from kenforma.drawing.view.detail import DetailView
        if isinstance(view, SectionView):
            self._render_section_label(view)
        if isinstance(view, DetailView):
            self._render_detail_label(view)

    def _render_section_hatching(self, view, scale: float) -> None:
        """Hatch the cut faces, at a scale-invariant density.

        The third copy of arithmetic the SVG and LaTeX backends already
        do, and for the same reason: hatching spacing is a drawing-mm
        quantity and the view is drawn inside a ``scale(s)``, so the
        spacing asked of the generator is divided by ``s`` to come out
        at the requested density on paper.

        Called with the canvas transform still applied, so the segments
        go out in view-frame mm exactly as the projected geometry above
        does.

        Style: thin black solid lines per Y14.2 §6.3.4, matching SVG.
        """
        from kenforma.drawing.view._hatching import (
            HATCH_LINE_WIDTH_MM, generate_hatch_segments,
        )

        if scale <= 0:
            return
        cut_regions = view.cut_face_regions_2d()
        if not cut_regions:
            return

        c = self._canvas
        c.setStrokeColorRGB(0, 0, 0)
        c.setDash([])
        c.setLineWidth(HATCH_LINE_WIDTH_MM / scale)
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
                c.line(p0[0], p0[1], p1[0], p1[1])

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
        from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text
        from kenforma.drawing.layout.lead_rulings import caption_emit_lines

        for x, y, text, size in caption_emit_lines(view):
            pdf_draw_text(self._canvas, x, y, text,
                          size=size, anchor='middle', bold=True)

    # ── render_annotation ────────────────────────────────────────────────────

    def render_annotation(
        self, annotation: 'Annotation', drawing: 'Drawing',
    ) -> None:
        """Dispatch an annotation to its PDF-specific renderer.

        Each annotation class that needs PDF support implements a
        ``render_pdf(backend, drawing)`` method alongside its existing
        ``render`` (SVG) method. PDF and SVG render code paths share
        the geometry-computation code (factored into module-level
        helpers in C2) but emit through different primitives.

        An annotation without ``render_pdf`` raises
        ``AnnotationUnsupported`` so ``Backend.render`` records it as a
        skip. It used to return quietly, which meant a PDF could come
        back missing a dimension with nothing in the log, the file or
        the result to say so — the same silent-loss trap the SVG
        backend had, one level down.
        """
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported

        render_pdf = getattr(annotation, 'render_pdf', None)
        if render_pdf is None:
            raise AnnotationUnsupported(
                f'{type(annotation).__name__} has no render_pdf() method, so '
                f'the PDF backend cannot draw it.'
            )
        render_pdf(self, drawing)

    # ── note_skipped_annotation ──────────────────────────────────────────────

    def note_skipped_annotation(self, skip) -> None:
        """Record a skip for the notice ``finalize`` stamps on the sheet.

        The base class's default is a no-op, and until this override the
        PDF backend took it: a PDF that had lost an annotation came out
        byte-identical to one that had lost nothing. Every parity test
        passed, because they all assert against the backend object
        rather than against the file, and the person holding the sheet
        had no way to tell a dimension was missing. QA characterised
        that in ``tests/test_drawing_export_skips.py`` and handed it
        here.

        Collected rather than drawn immediately: this hook fires inside
        the annotation loop, so drawing here would either stack notices
        on top of each other or land under later annotations. ``finalize``
        draws the accumulated set once, last, on top of everything.
        """
        self._skip_notices.append(skip)

    def _draw_skip_notice(self) -> tuple | None:
        """Stamp the skipped-annotation notice, if there is one.

        Nothing is emitted when nothing was skipped, so a complete
        drawing's PDF is byte-for-byte what it was before this existed
        and every golden-file test over a clean render still holds.

        Monochrome and boxed rather than coloured. A drawing sheet is
        black on white throughout, prints that way, and photocopies that
        way; a red stamp that survives none of those would be a worse
        warning than a boxed one that survives all of them.
        """
        from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text

        if not self._skip_notices:
            return None

        n = len(self._skip_notices)
        heading = SKIP_NOTICE_HEADING.format(n=n, s='' if n == 1 else 'S')
        lines = [_skip_notice_line(s)
                 for s in self._skip_notices[:SKIP_NOTICE_MAX_LINES]]
        remainder = n - len(lines)
        if remainder:
            lines.append(f'... and {remainder} more — see the export warnings.')

        box_h = (SKIP_NOTICE_PADDING_MM * 2
                 + SKIP_NOTICE_HEADING_HEIGHT_MM
                 + SKIP_NOTICE_LINE_PITCH_MM * len(lines))
        left = SKIP_NOTICE_MARGIN_MM
        top = self._sheet_height_mm - SKIP_NOTICE_MARGIN_MM

        c = self._canvas
        c.saveState()
        # White fill so the notice stays legible over view geometry it
        # may overlap — the same reason a dimension value sits on a
        # white background (Y14.2).
        c.setStrokeColorRGB(0, 0, 0)
        c.setFillColorRGB(1, 1, 1)
        from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES
        c.setLineWidth(CENTRELINE_RULES.thin_width_mm)
        c.rect(left, top - box_h, SKIP_NOTICE_WIDTH_MM, box_h,
               stroke=1, fill=1)
        c.restoreState()

        text_left = left + SKIP_NOTICE_PADDING_MM
        y = top - SKIP_NOTICE_PADDING_MM - SKIP_NOTICE_HEADING_HEIGHT_MM
        pdf_draw_text(c, text_left, y, heading,
                      size=SKIP_NOTICE_HEADING_HEIGHT_MM,
                      anchor='start', bold=True)
        for line in lines:
            y -= SKIP_NOTICE_LINE_PITCH_MM
            pdf_draw_text(c, text_left, y, line,
                          size=SKIP_NOTICE_LINE_HEIGHT_MM, anchor='start')
        return (left, top - box_h, SKIP_NOTICE_WIDTH_MM, box_h)

    def _rebuild_notice_active(self) -> bool:
        from kenforma.drawing.rebuild_report import active_rebuild_report

        return active_rebuild_report(getattr(self, '_drawing', None)) is not None

    def _draw_rebuild_notice(self, top: float) -> tuple:
        """White box for ``REBUILD_DRAFT_NOTICE``, top edge at ``top`` mm."""
        from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text

        box_h = (SKIP_NOTICE_PADDING_MM * 2
                 + SKIP_NOTICE_HEADING_HEIGHT_MM)
        left = SKIP_NOTICE_MARGIN_MM
        c = self._canvas
        c.saveState()
        c.setStrokeColorRGB(0, 0, 0)
        c.setFillColorRGB(1, 1, 1)
        c.setLineWidth(0.35)
        c.rect(left, top - box_h, SKIP_NOTICE_WIDTH_MM, box_h,
               stroke=1, fill=1)
        c.restoreState()
        text_left = left + SKIP_NOTICE_PADDING_MM
        y = top - SKIP_NOTICE_PADDING_MM - SKIP_NOTICE_HEADING_HEIGHT_MM
        pdf_draw_text(c, text_left, y, REBUILD_DRAFT_NOTICE,
                      size=SKIP_NOTICE_HEADING_HEIGHT_MM,
                      anchor='start', bold=True)
        return (left, top - box_h, SKIP_NOTICE_WIDTH_MM, box_h)

    def _draw_margin_notices(self) -> None:
        """Skip notice in the corner; rebuild notice stacked under it.

        A skip-only sheet takes the same box ``_draw_skip_notice`` has
        always drawn. A rebuild-only sheet uses that same corner. Both
        boxes are recorded as ``(name, x, y, w, h)`` in PDF millimetres,
        y up, on the drawing (or its owner, for a continuation sheet).
        """
        self._notice_boxes = []
        skip_box = self._draw_skip_notice()
        if skip_box is not None:
            self._notice_boxes.append(('skip',) + tuple(skip_box))
        if self._rebuild_notice_active():
            if skip_box is not None:
                top = skip_box[1] - SKIP_NOTICE_MARGIN_MM
            else:
                top = self._sheet_height_mm - SKIP_NOTICE_MARGIN_MM
            rebuild_box = self._draw_rebuild_notice(top)
            self._notice_boxes.append(('rebuild',) + tuple(rebuild_box))
        self._publish_notice_boxes()

    def _publish_notice_boxes(self) -> None:
        """Record this page's notice boxes on the drawing.

        A multi-page export overwrites ``last_notice_boxes`` as each
        page is closed, so the attribute keeps the last page. A
        one-sheet export has one page, and that page is the record.
        """
        drawing = getattr(self, '_drawing', None)
        if drawing is None:
            return
        boxes = tuple(getattr(self, '_notice_boxes', ()))
        target = drawing
        owner = getattr(drawing, 'owner', None)
        if owner is not None and owner is not drawing:
            target = owner
        target.last_notice_boxes = boxes

    def _set_skip_keywords(self) -> None:
        """Put the losses in the document's ``/Keywords`` field.

        The machine-readable half, and the direct analogue of SVG's
        ``<!-- skipped ... -->`` comment: a diff, a QA sweep or a future
        importer can read what went missing without rasterising the page
        or parsing the drawn notice back out of it. Untruncated, unlike
        the on-sheet text — metadata has no layout to respect.

        A one-sheet render leaves ``_document_skips`` empty, so the
        keywords are this page's notices — the same list as before.
        A multi-page render fills ``_document_skips`` with every sheet.
        """
        notices = self._document_skips or self._skip_notices
        if not notices:
            return
        self._canvas.setKeywords(
            [str(skip) for skip in notices]
        )

    def render_pages(self, faces, out_path: Path, *, strict: bool = False) -> Path:
        """One PDF, one page per face, in order.

        A single face goes through :meth:`Backend.render`, so that file
        is the one-sheet PDF this backend has always written. Several
        faces share one canvas. Each page calls
        :meth:`Backend._render_face`, the same hook sequence ``render``
        runs. ``showPage`` closes a
        page at its own size before the next sheet's page size is
        applied — reportlab reads ``_pagesize`` when the page is closed,
        not when it is opened.
        """
        faces = tuple(faces)
        if len(faces) <= 1:
            return self.render(faces[0], out_path, strict=strict)

        from kenforma.drawing.backend._styles import dim_text_height_for

        out_path = Path(out_path).resolve()
        self.skipped = []
        self.skipped_by_sheet = []

        def draw_face(face) -> None:
            start = len(self.skipped)
            self.dim_text_height = dim_text_height_for(face.sheet)
            self._render_face(face, strict=strict)
            self.skipped_by_sheet.append(tuple(self.skipped[start:]))

        # Same placement as Backend.render: the height is chosen before
        # the canvas exists. begin_drawing does not read it.
        self.dim_text_height = dim_text_height_for(faces[0].sheet)
        self.begin_drawing(faces[0], out_path)
        self._note_rebuild_report(faces[0])
        draw_face(faces[0])
        for face in faces[1:]:
            self._turn_page(face)
            draw_face(face)
        # The last page's notice is drawn by finalize. Keywords name
        # every sheet, including this one.
        self._document_skips.extend(self._skip_notices)
        self.finalize(out_path)
        return out_path

    def _turn_page(self, next_face) -> None:
        """Close the page just drawn and open the next sheet's page."""
        self._document_skips.extend(self._skip_notices)
        self._draw_margin_notices()
        self._canvas.showPage()
        sheet = next_face.sheet
        self._sheet_width_mm = sheet.width_mm
        self._sheet_height_mm = sheet.height_mm
        # After showPage the closed page already captured the previous
        # size. This size applies to the page about to be drawn.
        self._canvas.setPageSize((
            sheet.width_mm * MM_TO_PT,
            sheet.height_mm * MM_TO_PT,
        ))
        # showPage resets the CTM. The same mm scale begin_drawing set.
        self._canvas.scale(MM_TO_PT, MM_TO_PT)
        self._skip_notices = []

    # ── render_title_block ───────────────────────────────────────────────────

    def render_title_block(self, drawing: 'Drawing') -> None:
        """Draw a Y14.1-style title block in the lower-right corner.

        Replicates the layout from
        ``kenforma/drawing/layout/title_block_y14_1.svg.template``
        using direct reportlab calls. The SVG template is consumed
        by SVGBackend via slot substitution; PDF doesn't have an
        equivalent fragment substitution path so we hard-code the
        same coordinates here.

        Title block dimensions come from ``layout/title_block.py``.
        The block sits on the inside of the format border.
        """
        # Imports inside the method to keep cold-start light.
        from kenforma.drawing.layout.sheet_format import title_block_origin
        from kenforma.drawing.layout.title_block import (
            slots_for_drawing,
            title_block_drawn_em,
            title_block_placed_runs,
            title_block_spec,
        )

        sheet = drawing.sheet
        block_w, block_h, dividers, _labels = title_block_spec(sheet)
        # Lower-right, on the inside of the format border. Width is
        # 180 mm for both the full block and the reduced continuation
        # block, so this anchor does not move when the template changes.
        tx, ty = title_block_origin(sheet)

        # A literal rather than ``self.name``: this backend's ``name``
        # is 'svg' on purpose, because it points at the symbol
        # registry's Unicode entries for ⌀ / ° / ±, which its font can
        # draw. That is a glyph-lookup key, not this backend's
        # identity, and the draft marking wants the identity.
        slots = slots_for_drawing(drawing, backend_name='pdf')
        runs = title_block_placed_runs(
            drawing, backend_name='pdf', slots=slots)

        c = self._canvas
        c.saveState()
        c.translate(tx, ty)

        # ── Frame and internal dividers ─────────────────────────────────
        c.setStrokeColorRGB(0, 0, 0)
        c.setFillColorRGB(1, 1, 1)

        # Outer frame. The visible weight (matches the SVG template).
        # Inset by half stroke so the full stroke renders inside the
        # title-block bounds (matches the sheet-outline convention).
        from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES
        outer_stroke = CENTRELINE_RULES.visible_width_mm
        c.setLineWidth(outer_stroke)
        inset = outer_stroke / 2.0
        c.rect(
            inset, inset,
            block_w - 2 * inset,
            block_h - 2 * inset,
            stroke=1, fill=1,
        )

        # Internal dividers — the same table LaTeX and DXF stroke.
        c.setLineWidth(0.3)
        for (x0, y0), (x1, y1) in dividers:
            c.line(x0, y0, x1, y1)

        # ── Text labels and values ──────────────────────────────────────
        # PDF's coordinate origin is bottom-left, Y up — same as the
        # title block's local frame. Text renders right-side-up by
        # default in reportlab (no scale(1,-1) wrapper needed, unlike
        # SVG). drawString(x, y, text) places text with its baseline
        # at y. Rows and sizes come from TITLE_BLOCK_LABELS, so a
        # 5.0 mm capital-height field cannot drift from the other
        # three backends the way a second handwritten table did.
        c.setFillColorRGB(0, 0, 0)

        def label(x, y, text, size=2.5, bold=False, grey=False,
                  em=None):
            """Helper to place a label-style text at (x, y) mm."""
            from kenforma.drawing.annotation._pdf_helpers import (
                _FONT_NAME, _BOLD_FONT_NAME,
            )
            font = _BOLD_FONT_NAME if bold else _FONT_NAME
            c.setFont(font, size if em is None else em)
            if grey:
                c.setFillColorRGB(0.4, 0.4, 0.4)
            else:
                c.setFillColorRGB(0, 0, 0)
            c.drawString(x, y, text)

        # An empty line draws nothing, which is also what a TikZ
        # node with no text does — so the two backends stay
        # comparable whatever the note's length. The lines are the
        # shared placement, not a second reading of the label table.
        for run in runs:
            if not run.text:
                continue
            label(run.x, run.baseline, run.text, size=run.size_mm,
                  bold=run.bold, grey=run.grey,
                  em=title_block_drawn_em(
                      run.size_mm, capital=run.capital))

        c.restoreState()

    # ── finalize ─────────────────────────────────────────────────────────────

    def finalize(self, out_path: Path) -> None:
        """Save the canvas. reportlab writes the PDF to ``out_path``
        as a side effect — the path was supplied at Canvas-creation
        time in ``begin_drawing``."""
        if self._canvas is None:
            raise RuntimeError(
                'PDFBackend.finalize called before begin_drawing.'
            )
        # Last, so the notice sits over everything including the title
        # block. A warning a view can be drawn on top of is not one.
        self._draw_margin_notices()
        self._set_skip_keywords()
        self._canvas.showPage()       # finalize current page
        self._canvas.save()           # write to disk
        self._canvas = None


# ── Internal helpers ──────────────────────────────────────────────────────────

def _skip_notice_line(skip) -> str:
    """One line of the on-sheet notice: ``<Type>: <reason>``.

    A reason is written for a log, so it can run to several sentences
    and can carry newlines from a multi-line exception message. Both
    would wreck the notice's layout — reportlab's ``drawString`` does
    not wrap and treats a newline as a glyph — so whitespace is
    collapsed and the tail elided. The untruncated text stays available
    in the export warnings and in the PDF's ``/Keywords``.
    """
    reason = ' '.join(str(skip.reason).split())
    if len(reason) > SKIP_NOTICE_REASON_CHARS:
        reason = reason[:SKIP_NOTICE_REASON_CHARS - 1].rstrip() + '…'
    return f'{skip.annotation_type}: {reason}'

def _hex_to_rgb(hex_color: str) -> tuple:
    """Convert ``'#RRGGBB'`` to a ``(r, g, b)`` tuple of 0.0–1.0
    floats, the format reportlab accepts."""
    s = hex_color.lstrip('#')
    if len(s) != 6:
        raise ValueError(f'Invalid hex color {hex_color!r} — expected #RRGGBB')
    r = int(s[0:2], 16) / 255.0
    g = int(s[2:4], 16) / 255.0
    b = int(s[4:6], 16) / 255.0
    return (r, g, b)


def _draw_polyline(canvas, polyline: list) -> None:
    """Emit a polyline as a reportlab path (open, stroked).

    ``polyline`` is a list of ``(x, y)`` tuples in the current
    coordinate frame. Short-circuits on fewer than 2 points.
    """
    if not polyline or len(polyline) < 2:
        return
    p = canvas.beginPath()
    x0, y0 = polyline[0]
    p.moveTo(x0, y0)
    for x, y in polyline[1:]:
        p.lineTo(x, y)
    canvas.drawPath(p, stroke=1, fill=0)


def _draw_filled_polygon(canvas, points: list) -> None:
    """Emit a closed, filled polygon — used for arrowheads etc.

    ``points`` is a list of ``(x, y)`` tuples. The polygon closes
    automatically (last segment from points[-1] to points[0]).
    Filled with the current fill colour, no stroke.
    """
    if not points or len(points) < 3:
        return
    p = canvas.beginPath()
    x0, y0 = points[0]
    p.moveTo(x0, y0)
    for x, y in points[1:]:
        p.lineTo(x, y)
    p.close()
    canvas.drawPath(p, stroke=0, fill=1)


def _hex_to_rgb_or_white(value) -> tuple:
    """Handle the ``'white'`` string fill on the sheet style, plus
    any standard hex value. Returns ``(r, g, b)`` for reportlab."""
    if value is None or value == 'white':
        return (1.0, 1.0, 1.0)
    if value == 'none' or value == 'transparent':
        # reportlab doesn't support transparent fill on rect directly
        # without RGBA; "white" is the same visual result on a white
        # PDF page background.
        return (1.0, 1.0, 1.0)
    if isinstance(value, str) and value.startswith('#'):
        return _hex_to_rgb(value)
    raise ValueError(f'Unsupported fill colour {value!r} for PDF backend')


def export(drawing, path, *, strict: bool = False, compile: bool = False):
    """Write ``drawing`` as PDF.

    Same signature as the SVG, DXF and DWG entry points: ``path`` plus
    ``strict`` and ``compile``. ``compile`` is only meaningful for the
    LaTeX backend; passing it here raises the same ``ValueError``
    ``Drawing.export`` raises.
    """
    return drawing.export(path, backend='pdf', strict=strict, compile=compile)
