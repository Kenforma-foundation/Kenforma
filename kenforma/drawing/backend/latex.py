"""
kenforma.drawing.backend.latex
==============================
The LaTeX/TikZ release backend — Phase D5.7, design decision D5-9.

This is the backend a drawing is *released* through. SVG answers "is
this the frame I meant, in the right place" in under a second; PDF is
the fast non-TeX draft; this one produces the controlled document, with
the Y14.5 symbols drawn as vectors rather than substituted from a font.
``Drawing.release()`` has refused every other backend for a drawing
carrying GD&T since D5.5, and this is the backend that refusal was
waiting for.

Two files, not one
------------------
``render`` writes a ``.tex`` and copies ``_tikz_y14_5.tex`` next to it.
The document ``\\input``s the library by bare filename, so the pair is
self-contained: it compiles on any machine with TeX Live, with no
kenforma install and no absolute path baked into the source. Absolute
paths were the alternative and they break the moment the drawing is
emailed to a vendor.

Producing the PDF is a separate step — ``compile_tex`` below, which
``Drawing.export(..., compile=True)`` calls. Splitting it is D5-9: a
caller without TeX Live still gets the ``.tex`` and a clear error
rather than a stack trace, and the ``.tex`` is the release artifact in
any case.

Coordinate frame
----------------
The document's ``tikzpicture`` sets ``x=1mm, y=1mm``, so every
coordinate this backend writes is a sheet millimetre. TikZ's origin is
bottom-left with Y up — kenforma's own convention, and reportlab's —
so there is no Y-flip. SVG needs one; these two do not.

ASCII only
----------
``ascii_glyphs = True``, for a reason one step stronger than the PDF
backend's. PDF's font lacks nine of the fourteen characteristic glyphs
and draws a box in their place. pdfLaTeX does not draw a box: it stops
with "Unicode character ⏤ (U+23E4) not set up for use with LaTeX" and
produces no document at all. Design doc §11.7.

That is the design working rather than a limitation. The shape on a
released sheet comes from a constructed macro (D5-8); the text beside
it is the ASCII reading of D5-6. A Unicode glyph in the output would
mean a symbol had been set in a font, which is the thing D5-8 rules
out.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from kenforma.drawing.backend._backend_base import Backend
from kenforma.drawing.layout.lead_rulings import sheet_scale_words
from kenforma.drawing.backend._styles import (
    categories_for_view,
    category_style,
    SHEET_OUTLINE_STYLE,
    fmt,
    view_group_style,
)
from kenforma.drawing.layout.title_block import (  # noqa: F401
    TITLE_BLOCK_DIVIDERS,
    TITLE_BLOCK_LABELS,
    NOTES_LINE_ROWS,
    NOTES_TEXT_SIZE_MM,
    title_block_size_is_capital_height,
    title_block_spec,
)

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing, Annotation
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view.orthographic import OrthographicView


logger = logging.getLogger(__name__)


# ── The compile step ──────────────────────────────────────────────────────────

#: The driver. Preferred over calling pdflatex directly because TikZ
#: needs multiple passes and latexmk counts them so this module does
#: not have to.
LATEXMK: str = 'latexmk'

#: How long a compile may take. A first run on a cold TeX Live is slow;
#: three minutes is generous and still bounded, which matters because
#: latexmk left waiting on a prompt would otherwise hang a release.
COMPILE_TIMEOUT_S: int = 180


class LaTeXNotAvailable(Exception):
    """No usable LaTeX toolchain, asked for a compile.

    Its own exception rather than letting ``FileNotFoundError`` escape,
    because "you do not have TeX Live" and "your drawing is broken" are
    different problems for the caller and should not arrive as the same
    traceback. D5-9 asks for a clear error; this is it.
    """


class LaTeXCompileFailed(Exception):
    """latexmk ran and rejected the document.

    Carries the tail of the ``.log``, which is where TeX says what it
    actually objected to. The exit status alone is never enough to act
    on.
    """


def compile_tex(tex_path: 'str | Path', *,
                binary: str = LATEXMK,
                timeout_s: int = COMPILE_TIMEOUT_S) -> Path:
    """Compile ``tex_path`` to a PDF beside it, and return that path.

    Runs in the ``.tex``'s own directory so the ``\\input`` of the
    symbol library resolves, and so latexmk's auxiliary files land
    beside the source rather than in the caller's working directory.

    Raises ``LaTeXNotAvailable`` when there is no toolchain and
    ``LaTeXCompileFailed`` when there is one and it said no.
    """
    tex_path = Path(tex_path).resolve()
    if not tex_path.is_file():
        raise FileNotFoundError(f'No such .tex file: {tex_path}')

    resolved = shutil.which(binary)
    if resolved is None:
        raise LaTeXNotAvailable(
            f'{binary!r} is not on PATH, so the .tex cannot be compiled '
            f'here. The source is written and complete at {tex_path} — '
            f'compile it on a machine with TeX Live, or install one '
            f'(texlive-latex-base, -latex-recommended and -pictures are '
            f'enough for kenforma drawings).'
        )

    proc = subprocess.run(
        [resolved, '-pdf', '-interaction=nonstopmode', '-halt-on-error',
         tex_path.name],
        cwd=tex_path.parent, capture_output=True, text=True,
        timeout=timeout_s,
    )
    pdf_path = tex_path.with_suffix('.pdf')
    if proc.returncode != 0 or not pdf_path.is_file():
        log_path = tex_path.with_suffix('.log')
        detail = (log_path.read_text(encoding='utf-8', errors='replace')[-4000:]
                  if log_path.is_file() else (proc.stdout or '')[-4000:])
        raise LaTeXCompileFailed(
            f'{binary} rejected {tex_path.name} (exit {proc.returncode}). '
            f'Tail of the TeX log:\n{detail}'
        )
    return pdf_path


# ── LaTeXBackend ──────────────────────────────────────────────────────────────

class LaTeXBackend(Backend):
    """Render a Drawing to a TikZ document."""

    #: Glyph-registry key, not this backend's identity — the same
    #: deliberate ``'svg'`` the PDF backend carries, and for a related
    #: reason.
    #:
    #: ``_symbols`` has a ``'latex'`` entry per glyph holding a TeX
    #: macro, and reading it here would put raw TeX inside a string
    #: that then has to go through ``tex_escape`` — which would turn
    #: ``\diameter`` into ``\textbackslash{}diameter`` and print it.
    #: Asking the registry for the Unicode glyph instead lets
    #: ``tex_escape`` do the translation at the single chokepoint every
    #: string on the sheet already passes through, and that chokepoint
    #: has to exist regardless, because authors type ⌀ and ° into
    #: titles and notes where no registry is consulted at all.
    #:
    #: The registry's ``'latex'`` entries are still what is emitted —
    #: ``_latex_helpers._unicode_map`` reads them — so there is one
    #: spelling of ``\diameter`` and not two.
    #:
    #: ``render_title_block`` passes ``'latex'`` literally rather than
    #: ``self.name``, exactly as the PDF backend passes ``'pdf'``: the
    #: draft marking wants the identity, and a document rendered here
    #: is not a draft.
    name: str = 'svg'

    #: See the module docstring. Stronger than PDF's reason: a Unicode
    #: glyph here is not a box on the page, it is a document that does
    #: not exist.
    ascii_glyphs: bool = True

    def __init__(self):
        self._lines: list = []
        self._sheet_width_mm: float = 0.0
        self._sheet_height_mm: float = 0.0
        self._sheet = None

    # ── begin_drawing ────────────────────────────────────────────────────────

    def begin_drawing(self, drawing: 'Drawing', out_path: Path) -> None:
        """Open the document and its one ``tikzpicture``.

        ``article`` plus ``geometry`` at the sheet's exact dimensions,
        rather than the ``standalone`` class the D5 spike used. Two
        reasons, and the second is the one that decided it: a drawing
        sheet *is* a fixed-size page, which is what ``geometry`` gives
        and what ``standalone``'s content-plus-border model does not;
        and ``standalone`` lives in ``texlive-latex-extra``, an order of
        magnitude larger a dependency than the base, recommended and
        pictures collections everything else here needs.

        A one-sheet render is this method plus :meth:`finalize`. The
        bytes are the same list they have always been.
        :meth:`render_pages` uses the same preamble and picture open
        for a multi-page document.
        """
        self._lines = []
        self._remember_sheet(drawing)
        self._lines += self._preamble_lines(drawing, out_path)
        self._lines += self._open_picture_lines()

    def _remember_sheet(self, drawing: 'Drawing') -> None:
        sheet = drawing.sheet
        self._sheet = sheet
        self._sheet_width_mm = sheet.width_mm
        self._sheet_height_mm = sheet.height_mm

    def _preamble_lines(self, drawing: 'Drawing', out_path: Path) -> list:
        """Document prologue, through ``\\begin{document}``.

        Not the ``tikzpicture``. One-sheet :meth:`begin_drawing`
        appends :meth:`_open_picture_lines` immediately after, which
        is the file a one-sheet export has always written.
        """
        from kenforma.drawing.backend._tikz_symbols import input_library

        sheet = drawing.sheet
        title = drawing.metadata.title or '(untitled drawing)'
        return [
            '% Generated by kenforma. Do not edit by hand — regenerate '
            'from the .kendraw.',
            f'% Drawing: {_tex_comment(title)}',
            f'% Sheet:   {_tex_comment(sheet_scale_words(sheet.scale, sheet))} '
            f'{_tex_comment(sheet.projection)}',
            '%',
            f'% Compile with: latexmk -pdf {out_path.name}',
            f'% {_LIBRARY_NOTE}',
            '',
            r'\documentclass{article}',
            f'\\usepackage[papersize={{{fmt(sheet.width_mm)}mm,'
            f'{fmt(sheet.height_mm)}mm}},margin=0pt]{{geometry}}',
            # fontenc + textcomp so an author's accented name and the
            # degree, plus-minus and multiplication signs kenforma
            # emits all set; wasysym for \diameter. All four are in
            # texlive-latex-base / -recommended / -fonts-recommended,
            # so the release path needs no TeX collection the symbol
            # library did not already need.
            r'\usepackage[T1]{fontenc}',
            r'\usepackage{textcomp}',
            r'\usepackage{wasysym}',
            r'\usepackage{tikz}',
            r'\usetikzlibrary{calc,arrows.meta}',
            r'\pagestyle{empty}',
            r'\setlength{\parindent}{0pt}',
            # A sheet-sized picture plus TeX's 10 pt \topskip does not
            # fit the page. The format's edge ticks then grow the TikZ
            # box by half a stroke and latexmk ships a blank page
            # before every sheet.
            r'\setlength{\topskip}{0pt}',
            input_library(),
            '',
            r'\begin{document}%',
        ]

    def _open_picture_lines(self) -> list:
        """Start one sheet's ``tikzpicture``, in millimetres.

        The bounding box is the sheet, not the ink. Zone ticks sit on
        the paper edge; their stroke would otherwise make the picture
        0.6 mm larger than the page and TeX would eject a blank page
        in front of it.
        """
        from kenforma.drawing.annotation.gdt import FCF_TEXT_HEIGHT_MM
        from kenforma.drawing.backend._tikz_symbols import set_symbol_height

        return [
            r'\noindent\begin{tikzpicture}[x=1mm,y=1mm]',
            f'  \\path[use as bounding box] (0,0) rectangle '
            f'({fmt(self._sheet_width_mm)},{fmt(self._sheet_height_mm)});',
            f'  {set_symbol_height(FCF_TEXT_HEIGHT_MM)}',
        ]

    def render_pages(self, faces, out_path: Path, *, strict: bool = False) -> Path:
        """One ``.tex``, one page per face, in order.

        A single face goes through :meth:`Backend.render`, so that file
        is the one-sheet ``.tex`` this backend has always written.
        Several faces share one preamble and therefore one paper size.
        Each page is its own ``tikzpicture``, closed before
        ``\\clearpage``. ``compile_tex`` of this file is one PDF.

        The geometry package cannot change the paper size
        mid-document, so a later sheet of a different size raises
        before this method writes anything. Export that drawing as a
        draft with ``backend='pdf'``, which can size each page.
        """
        faces = tuple(faces)
        if len(faces) <= 1:
            return self.render(faces[0], out_path, strict=strict)

        _refuse_mixed_paper_sizes(faces)

        from kenforma.drawing.backend._styles import dim_text_height_for

        out_path = Path(out_path).resolve()
        self.skipped = []
        self.skipped_by_sheet = []
        count = len(faces)

        def draw_face(face, index: int) -> None:
            start = len(self.skipped)
            self.dim_text_height = dim_text_height_for(face.sheet)
            self._remember_sheet(face)
            self._lines.append(f'% sheet {index} of {count}')
            self._lines += self._open_picture_lines()
            self._render_face(face, strict=strict)
            self._lines.append(r'\end{tikzpicture}')
            self.skipped_by_sheet.append(tuple(self.skipped[start:]))

        self.dim_text_height = dim_text_height_for(faces[0].sheet)
        self._lines = []
        self._remember_sheet(faces[0])
        self._lines += self._preamble_lines(faces[0], out_path)
        draw_face(faces[0], 1)
        for index, face in enumerate(faces[1:], start=2):
            self._lines.append(r'\clearpage')
            draw_face(face, index)
        self._lines.append(r'\end{document}')
        self._write_document(out_path)
        return out_path

    # ── render_sheet ─────────────────────────────────────────────────────────

    def render_sheet(self, sheet: 'Sheet') -> None:
        """Sheet outline, inset by half its stroke.

        The same inset the PDF backend applies, and for the same
        reason: a stroke is centred on its path, so an edge-on
        rectangle loses half its width off the page. TikZ does not clip
        to the paper the way a PDF viewer does, but the drawn result
        should be the same rectangle in all three backends, not the
        same intent.
        """
        stroke = SHEET_OUTLINE_STYLE['stroke_width']
        inset = stroke / 2.0
        self._lines.append(
            f'  \\draw[line width={fmt(stroke)}mm, black] '
            f'({fmt(inset)},{fmt(inset)}) rectangle '
            f'({fmt(sheet.width_mm - inset)},'
            f'{fmt(sheet.height_mm - inset)});'
        )

    # ── render_view ──────────────────────────────────────────────────────────

    def render_view(self, view: 'OrthographicView') -> None:
        """One view's projected geometry, inside a shifted scope.

        The transform stack matches SVG's and PDF's exactly — translate
        to ``view.pos``, scale, then centre the view-local bbox on the
        origin — because a view drawn a millimetre off in one backend
        and not the others is a bug nobody would find by looking at
        either file alone.
        """
        from kenforma.drawing.annotation._latex_helpers import (
            dash_pattern, tex_draw_polyline,
        )

        data = view.hidden_line_data()
        if data.bbox is None:
            return

        xmin, ymin, xmax, ymax = data.bbox
        bx = (xmin + xmax) / 2.0
        by = (ymin + ymax) / 2.0
        px, py = view.pos
        scale = view.effective_scale

        self._lines.append(
            f'  \\begin{{scope}}[shift={{({fmt(px)},{fmt(py)})}}, '
            f'scale={fmt(scale)}, '
            f'shift={{({fmt(-bx)},{fmt(-by)})}}]'
        )
        for category in categories_for_view(view):
            polylines = getattr(data, category, None)
            if not polylines:
                continue
            style = view_group_style(
                category_style(category, getattr(self, '_sheet', None)),
                scale,
            )
            dash = dash_pattern(style['dasharray'])
            for polyline in polylines:
                tex_draw_polyline(self, polyline,
                                  width_mm=style['stroke_width'], dash=dash)

        from kenforma.drawing.view.section import SectionView
        if isinstance(view, SectionView) and view.hatch_enabled:
            self._render_section_hatching(view, scale)

        self._lines.append('  \\end{scope}')

        # Caption in sheet mm, outside the view scope, so lettering
        # height does not inherit the view scale.
        from kenforma.drawing.view.detail import DetailView
        if isinstance(view, SectionView):
            self._render_section_label(view)
        if isinstance(view, DetailView):
            self._render_detail_label(view)

    def _render_section_hatching(self, view, scale: float) -> None:
        """Hatch the cut faces, at a scale-invariant density.

        The same arithmetic the SVG backend does, and the same reason
        for it: hatching spacing is a drawing-mm quantity, the view is
        inside a ``scale(s)``, so the spacing asked of the generator is
        divided by ``s`` to come out at the requested density on paper.
        """
        from kenforma.drawing.annotation._latex_helpers import tex_draw_line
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
                tex_draw_line(self, p0, p1, width_mm=HATCH_LINE_WIDTH_MM / scale)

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
        from kenforma.drawing.annotation._latex_helpers import tex_draw_text
        from kenforma.drawing.layout.lead_rulings import caption_emit_lines

        for x, y, text, size in caption_emit_lines(view):
            tex_draw_text(self, x, y, text,
                          size=size, anchor='middle', bold=True)

    # ── render_annotation ────────────────────────────────────────────────────

    def render_annotation(self, annotation, drawing: 'Drawing') -> None:
        """Dispatch to the annotation's ``render_latex``.

        Third member of the ``render`` / ``render_pdf`` family. An
        annotation without one raises ``AnnotationUnsupported`` rather
        than returning quietly, so ``Backend.render`` records it as a
        skip like any other — the same contract, inherited rather than
        reimplemented.
        """
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported

        render_latex = getattr(annotation, 'render_latex', None)
        if render_latex is None or not callable(render_latex):
            raise AnnotationUnsupported(
                f'{type(annotation).__name__} has no render_latex() method, '
                f'so the LaTeX backend cannot draw it.'
            )
        render_latex(self, drawing)

    def note_skipped_annotation(self, skip) -> None:
        """Leave a comment where the annotation would have been.

        The direct analogue of SVG's placeholder, and possible here for
        the same reason: this is a text format, so the file itself can
        carry the loss. D5-9 specifies the wording, and QA's drawings
        sweep watches for it by prefix.

        The reason is flattened to one line — a newline inside a TeX
        comment would end the comment and put the rest of the message
        into the document as text.
        """
        reason = ' '.join(str(skip.reason).split())
        self.emit_line(f'  % skipped {skip.annotation_type}: {reason}')

    # ── render_title_block ───────────────────────────────────────────────────

    def render_title_block(self, drawing: 'Drawing') -> None:
        """The Y14.1 title block, at the same coordinates as PDF's.

        Same 180 × 92 mm block in the lower-right corner, same
        dividers, same cell positions. Written out rather than
        substituted into the SVG template, exactly as the PDF backend
        does — there is no fragment-substitution path for TikZ either,
        and a third spelling of the same numbers is the honest cost of
        that. ``tests/test_drawing_backend_latex.py`` pins them against
        the PDF backend's so the two cannot drift.
        """
        from kenforma.drawing.annotation._latex_helpers import tex_draw_text
        from kenforma.drawing.layout.sheet_format import title_block_origin
        from kenforma.drawing.layout.title_block import (
            slots_for_drawing,
            title_block_placed_runs,
        )

        sheet = drawing.sheet
        block_w, block_h, dividers, _labels = title_block_spec(sheet)
        tx, ty = title_block_origin(sheet)
        slots = slots_for_drawing(drawing, backend_name='latex')
        runs = title_block_placed_runs(
            drawing, backend_name='latex', slots=slots)

        self._lines.append(
            f'  \\begin{{scope}}[shift={{({fmt(tx)},{fmt(ty)})}}]')

        from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES
        outer_stroke = CENTRELINE_RULES.visible_width_mm
        inset = outer_stroke / 2.0
        self._lines.append(
            f'  \\filldraw[line width={fmt(outer_stroke)}mm, black, '
            f'fill=white] ({fmt(inset)},{fmt(inset)}) rectangle '
            f'({fmt(block_w - inset)},'
            f'{fmt(block_h - inset)});'
        )
        for p0, p1 in dividers:
            self._lines.append(
                f'  \\draw[line width=0.3mm, black] '
                f'({fmt(p0[0])},{fmt(p0[1])}) -- ({fmt(p1[0])},{fmt(p1[1])});'
            )

        for run in runs:
            if not run.text:
                continue
            tex_draw_text(self, run.x, run.baseline, run.text,
                          size=run.size_mm, anchor='start', bold=run.bold,
                          capital_height=run.capital)

        self._lines.append('  \\end{scope}')

    # ── finalize ─────────────────────────────────────────────────────────────

    def finalize(self, out_path: Path) -> None:
        """Close the document, write it, and install the symbol library.

        The library goes beside the ``.tex`` rather than being inlined,
        so a regenerated drawing diffs as the drawing rather than as
        three hundred lines of unchanged preamble.
        """
        self._lines += [
            r'\end{tikzpicture}',
            r'\end{document}',
        ]
        self._write_document(out_path)

    def _write_document(self, out_path: Path) -> None:
        """Write ``self._lines`` and install the symbol library beside it."""
        from kenforma.drawing.backend._tikz_symbols import install_library

        out_path.write_text('\n'.join(self._lines) + '\n', encoding='utf-8')
        install_library(out_path.parent)

    # ── Helper shared with annotation renderers ──────────────────────────────

    def emit_line(self, line: str) -> None:
        """Append a raw line to the document body.

        The twin of ``SVGBackend.emit_line``, and the reason an
        ``_emit_*_latex`` can be written as a transliteration of its
        ``_emit_*_pdf``: both take the backend and push primitives at
        it.
        """
        self._lines.append(line)


def _latex_paper_label(sheet) -> str:
    """``ANSI B`` for a letter size, else the title-block size label."""
    from kenforma.drawing.layout.title_block import _sheet_size_label

    label = _sheet_size_label(sheet)
    if len(label) == 1 and label in 'ABCDE':
        return f'ANSI {label}'
    return label


def _refuse_mixed_paper_sizes(faces) -> None:
    """Raise before any write when the sheets are not one paper size.

    geometry's manual says the paper size cannot change mid-document,
    including through ``\\newgeometry``. A mixed-size drawing exported
    as one ``.tex`` would otherwise come out with every page at sheet
    1's size.
    """
    sizes = {
        (face.sheet.width_mm, face.sheet.height_mm) for face in faces
    }
    if len(sizes) <= 1:
        return
    count = len(faces)
    labels = [_latex_paper_label(face.sheet) for face in faces]
    # Portrait and landscape of one named size share a label and are
    # still different paper. Say which dimensions when the names collide.
    ambiguous = len(set(labels)) < len(sizes)
    parts = []
    for index, (face, label) in enumerate(zip(faces, labels), start=1):
        if ambiguous:
            label = (
                f'{label} ({face.sheet.width_mm:.1f}'
                f'×{face.sheet.height_mm:.1f} mm)'
            )
        parts.append(f'sheet {index} of {count} is {label}')
    raise ValueError(
        ', '.join(parts)
        + ': the latex backend needs one paper size per document; '
        + 'export a draft with backend="pdf"'
    )


_LIBRARY_NOTE = (
    'The _tikz_y14_5.tex beside this file is the Y14.5 symbol library '
    'and is required to compile. Keep the two together.'
)


def _tex_comment(text) -> str:
    """One line of a TeX comment, from arbitrary text.

    Newlines are collapsed rather than escaped: a newline inside a
    comment ends it, and the tail would land in the document as body
    text. No other escaping — nothing after a ``%`` is read by TeX at
    all, which is exactly why the newline is the whole problem.
    """
    return ' '.join(str(text or '').split())
