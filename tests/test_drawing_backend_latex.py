"""
tests/test_drawing_backend_latex.py
===================================
Phase D5.7 — ``LaTeXBackend``, the release path.

What this file is for, given how much is already covered elsewhere:

  * ``tests/test_drawing_export_skips.py`` runs the skip-semantics
    suite over all three backends, so the ABC contract is proved there
    and not repeated here.
  * ``tests/test_drawing_gdt_pdf.py::TestPlacementParity`` proves the
    three backends place a frame identically.
  * ``tests/test_drawings_sweep.py`` proves every shipped drawing
    renders to ``.tex`` with nothing dropped.
  * ``tests/test_drawing_tikz_library.py`` proves the symbol library
    typesets.

What is left, and what is here: the document this backend writes. Its
preamble, its escaping, its title block, the two files it leaves on
disk, and the compile step — the parts that are LaTeX's rather than
kenforma's, and where a mistake is a released drawing that will not
build on the machine it is sent to.

The `latex` tier
----------------
Most of this needs no TeX: a ``.tex`` is text, and text can be read.
The four tests that actually run ``latexmk`` are marked ``latex`` and
guarded by ``tests/_latex.py``, so they skip where there is no
toolchain and run on Andrew's laptop. They are the only ones that can
answer "does this compile", which is a different question from "does
this look right", and the D5 spike is the reason the project does not
treat the two as the same.
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import pytest

from kenforma.drawing import DrawingMetadata
from kenforma.drawing.annotation._latex_helpers import (
    UNMAPPED_REPLACEMENT,
    tex_escape,
)
from kenforma.drawing.backend import LaTeXBackend, get_backend
from kenforma.drawing.backend.latex import (
    LaTeXCompileFailed,
    LaTeXNotAvailable,
    TITLE_BLOCK_DIVIDERS,
    TITLE_BLOCK_LABELS,
    compile_tex,
)
from kenforma.drawing.document import (
    Drawing,
    RELEASE_BACKEND,
)
from kenforma.drawing.sheet import Sheet


def _drawing(*annotations, **metadata) -> Drawing:
    md = dict(title='Test Sheet', drawing_number='T-001',
              author='A. Duggleby', date=date(2026, 9, 7))
    md.update(metadata)
    d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(**md))
    d.annotations.extend(annotations)
    return d


def _render(drawing, tmp_path, name='out.tex') -> Path:
    out = tmp_path / name
    get_backend(RELEASE_BACKEND).render(drawing, out)
    return out


# ── Registration ──────────────────────────────────────────────────────────────

class TestItIsRegistered:

    def test_get_backend_builds_one(self):
        assert isinstance(get_backend('latex'), LaTeXBackend)

    def test_it_is_the_release_backend(self):
        # D5.5 set RELEASE_BACKEND to 'latex' before the backend
        # existed, so that no drawing could ever be released through
        # one that cannot typeset it. This is the day that name
        # resolves.
        assert RELEASE_BACKEND == 'latex'
        assert isinstance(get_backend(RELEASE_BACKEND), LaTeXBackend)

    def test_it_asks_for_ascii_glyphs(self):
        """One step stronger than the PDF backend's reason.

        PDF's font draws a box where a missing glyph should be; pdfLaTeX
        stops with "Unicode character not set up for use with LaTeX"
        and produces no document. Design doc §11.7.
        """
        assert get_backend('latex').ascii_glyphs is True

    def test_its_registry_key_is_svg(self):
        """A glyph-registry key, not an identity — as on PDF.

        Reading the registry's ``'latex'`` entries here would put raw
        TeX inside a string that then has to be escaped, and
        ``\\diameter`` would print as ``\\textbackslash{}diameter``.
        Asking for the Unicode glyph lets ``tex_escape`` translate at
        the one chokepoint that has to exist anyway, because authors
        type ⌀ into notes where no registry is consulted.
        """
        assert get_backend('latex').name == 'svg'


# ── The document ──────────────────────────────────────────────────────────────

class TestTheDocument:

    def test_it_is_a_complete_latex_document(self, tmp_path):
        text = _render(_drawing(), tmp_path).read_text(encoding='utf-8')
        assert r'\documentclass{article}' in text
        assert r'\begin{document}' in text
        assert r'\end{document}' in text
        assert text.index(r'\begin{document}') < text.index(r'\end{document}')

    def test_the_page_is_the_sheet(self, tmp_path):
        """A drawing sheet is a fixed-size page.

        ``geometry`` at the sheet's exact dimensions with zero margin,
        rather than the ``standalone`` class the spike used —
        ``standalone`` sizes the page to its content plus a border,
        which is not what a B-size sheet is, and it lives in
        texlive-latex-extra.
        """
        text = _render(_drawing(), tmp_path).read_text(encoding='utf-8')
        assert 'papersize={431.8mm,279.4mm}' in text
        assert 'margin=0pt' in text

    def test_one_tikzpicture_in_sheet_millimetres(self, tmp_path):
        text = _render(_drawing(), tmp_path).read_text(encoding='utf-8')
        assert text.count(r'\begin{tikzpicture}') == 1
        assert r'\begin{tikzpicture}[x=1mm,y=1mm]' in text

    def test_it_inputs_the_symbol_library_by_bare_filename(self, tmp_path):
        text = _render(_drawing(), tmp_path).read_text(encoding='utf-8')
        assert r'\input{_tikz_y14_5.tex}' in text
        assert '/' not in [line for line in text.splitlines()
                           if line.startswith(r'\input')][0]

    def test_the_library_lands_beside_the_tex(self, tmp_path):
        """The two travel together or the .tex cannot compile.

        A released drawing emailed to a vendor is this pair. An
        absolute ``\\input`` path was the alternative and it breaks the
        moment the file leaves this machine.
        """
        out = _render(_drawing(), tmp_path)
        library = out.parent / '_tikz_y14_5.tex'
        assert library.is_file()

        from kenforma.drawing.backend import _tikz_symbols
        assert library.read_text(encoding='utf-8') == _tikz_symbols.library_source()

    def test_the_preamble_loads_what_the_escaper_emits(self, tmp_path):
        # tex_escape produces \diameter (wasysym), \textdegree and
        # \textpm (textcomp), and passes accented Latin through (T1).
        # A preamble missing any of the three is a compile failure on
        # an ordinary drawing.
        text = _render(_drawing(), tmp_path).read_text(encoding='utf-8')
        for package in (r'\usepackage[T1]{fontenc}',
                        r'\usepackage{textcomp}',
                        r'\usepackage{wasysym}'):
            assert package in text

    def test_the_header_says_how_to_compile_it(self, tmp_path):
        out = _render(_drawing(), tmp_path, name='bracket.tex')
        text = out.read_text(encoding='utf-8')
        assert 'latexmk -pdf bracket.tex' in text
        assert '_tikz_y14_5.tex' in text.splitlines()[5]

    def test_a_title_with_a_newline_does_not_break_the_header_comment(
            self, tmp_path):
        # A newline inside a TeX comment ends it, and the tail would
        # land in the document as body text.
        d = _drawing(title='Two\nLines')
        text = _render(d, tmp_path).read_text(encoding='utf-8')
        header = [line for line in text.splitlines()
                  if line.startswith('% Drawing:')]
        assert header == ['% Drawing: Two Lines']


# ── Escaping ──────────────────────────────────────────────────────────────────

class TestEscaping:
    """The LaTeX analogue of SVG's ``_xml_escape``, and stricter.

    An unescaped ``%`` comments out the rest of the line — so a note
    reading "50% fill, tapped through" would silently lose everything
    after the percent sign, which is the worst failure mode on this
    list because the document still compiles.
    """

    @pytest.mark.parametrize('raw,expected', [
        ('a & b',   r'a \& b'),
        ('50%',     r'50\%'),
        ('$5',      r'\$5'),
        ('#4',      r'\#4'),
        ('a_b',     r'a\_b'),
        ('{x}',     r'\{x\}'),
        ('a~b',     r'a\textasciitilde{}b'),
        ('2^3',     r'2\textasciicircum{}3'),
        ('C:\\x',   r'C:\textbackslash{}x'),
    ])
    def test_the_ten_specials(self, raw, expected):
        assert tex_escape(raw) == expected

    def test_a_replacement_is_not_re_escaped(self):
        # The backslash is substituted first and its replacement
        # contains no other special, so \textbackslash{} survives
        # rather than having its own braces escaped.
        assert tex_escape('\\') == r'\textbackslash{}'

    @pytest.mark.parametrize('raw,expected', [
        ('⌀9.5',  r'\diameter{}9.5'),
        ('45°',   r'45\textdegree{}'),
        ('±0.1',  r'\textpm{}0.1'),
        ('4×2',   r'4\texttimes{}2'),
    ])
    def test_the_engineering_glyphs_kenforma_emits(self, raw, expected):
        assert tex_escape(raw) == expected

    def test_the_diameter_spelling_comes_from_the_symbol_registry(self):
        # One spelling of \diameter, not two. The registry's docstring
        # anticipated the LaTeX backend reading its 'latex' entries;
        # this is where it reads them.
        from kenforma.drawing.annotation._symbols import DIAMETER_SYMBOL
        assert DIAMETER_SYMBOL['latex'] in tex_escape(DIAMETER_SYMBOL['svg'])

    def test_accented_latin_passes_through(self):
        """Measured: pdfLaTeX sets these under T1 + textcomp.

        The distinction that matters is between characters kenforma
        *generates*, whose TeX spelling is pinned above, and characters
        an author types in a customer name — which are not kenforma's
        to enumerate and should simply work.
        """
        assert tex_escape('naïve café Müller señor') == 'naïve café Müller señor'

    def test_a_y14_5_glyph_degrades_to_its_ascii_form(self):
        # Reaching the escaper means an annotation put a glyph in a
        # text run. On a released sheet these are *drawn* by the symbol
        # library and must never be set as text, so the ASCII form is
        # the honest thing to print while that is fixed.
        assert tex_escape('⌖') == 'POS'
        assert tex_escape('Ⓜ') == '(M)'

    def test_an_unmappable_character_is_replaced_and_logged(self, caplog):
        with caplog.at_level(logging.WARNING, logger='kenforma'):
            out = tex_escape('日本')
        assert out == UNMAPPED_REPLACEMENT * 2
        assert 'U+65E5' in caplog.text

    def test_none_is_empty(self):
        # A missing metadata slot is blank, not the word "None" —
        # matching _xml_escape on the SVG side.
        assert tex_escape(None) == ''

    def test_a_note_full_of_specials_survives_into_the_document(
            self, tmp_path):
        # Short enough to stay on one of the NOTES cell's wrapped lines:
        # this is a test of the escaper, and a note split across two
        # nodes would prove the wrap rather than the escaping. The
        # wrapped case has its own test in
        # tests/test_drawing_title_block.py::TestNotesWrapParity.
        d = _drawing(notes='50% & 4 x ⌀.375 ±0.1 — see A_1')
        text = _render(d, tmp_path).read_text(encoding='utf-8')
        assert r'50\% \& 4 x \diameter{}.375 \textpm{}0.1 --- see A\_1' in text


# ── The title block ───────────────────────────────────────────────────────────

class TestTheTitleBlock:

    def test_the_slots_reach_the_sheet(self, tmp_path):
        text = _render(_drawing(customer='Example Customer'),
                       tmp_path).read_text(encoding='utf-8')
        for value in ('Test Sheet', 'T-001', 'A. Duggleby',
                      '2026-09-07', 'Example Customer'):
            assert value in text

    def test_it_carries_no_draft_marking(self, tmp_path):
        """The whole point of the release backend.

        Every non-TikZ backend stamps DRAFT — GD&T NOT RELEASE-TYPESET
        on a drawing carrying GD&T (design doc §6). This one must not,
        and it passes 'latex' literally rather than ``self.name``,
        which is the glyph-registry key.
        """
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
        )
        from kenforma.drawing.document import DRAFT_GDT_MARKING

        d = _drawing(FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05), pos=(150.0, 150.0)))
        text = _render(d, tmp_path).read_text(encoding='utf-8')
        assert d.has_gdt() is True
        assert 'DRAFT' not in text
        assert DRAFT_GDT_MARKING not in text

    def test_the_layout_matches_the_pdf_backend(self):
        """The Y14.1 numbers; none may drift.

        SVG substitutes them into a template; PDF, LaTeX and DXF loop
        ``TITLE_BLOCK_LABELS``. The two looped backends are still
        compared by what they *draw*, not by reading each other's
        source: the PDF backend renders its title block into a spy
        canvas, this one into its line buffer, and the
        title-block-local coordinates must be the same set.
        """
        import re

        # Every slot filled: an empty one draws nothing in TikZ (a node
        # with no text is noise) while reportlab still calls drawString
        # with the empty string, and that difference is not a layout
        # disagreement.
        # The note is long enough to fill every row of the NOTES cell,
        # so the wrapped lines are compared too rather than agreeing by
        # being absent from both.
        drawing = _drawing(
            customer='Example Customer',
            notes='Aluminum 6061-T6, 0.25 in plate. Break all sharp '
                  'edges. Finish 63 microinch. Datums A/B/C per part.')

        # ── PDF, through a spy canvas ────────────────────────────────
        class _SpyCanvas:
            def __init__(self):
                self.lines, self.strings = [], []

            def saveState(self): pass
            def restoreState(self): pass
            def translate(self, x, y): pass
            def setLineWidth(self, w): pass
            def setStrokeColorRGB(self, *a): pass
            def setFillColorRGB(self, *a): pass
            def setFont(self, *a): pass
            def rect(self, *a, **kw): pass

            def line(self, x1, y1, x2, y2):
                self.lines.append((x1, y1, x2, y2))

            def drawString(self, x, y, text):
                self.strings.append((round(x, 3), round(y, 3)))

        pdf_backend = get_backend('pdf')
        pdf_backend._sheet_width_mm = drawing.sheet.width_mm
        pdf_backend._sheet_height_mm = drawing.sheet.height_mm
        spy = _SpyCanvas()
        pdf_backend._canvas = spy
        pdf_backend.render_title_block(drawing)

        # ── LaTeX, out of its own buffer ─────────────────────────────
        latex_backend = get_backend('latex')
        latex_backend._lines = []
        latex_backend._sheet_width_mm = drawing.sheet.width_mm
        latex_backend._sheet_height_mm = drawing.sheet.height_mm
        latex_backend.render_title_block(drawing)
        emitted = '\n'.join(latex_backend._lines)

        number = r'(-?\d+(?:\.\d+)?)'
        tex_lines = {
            tuple(round(float(v), 3) for v in match)
            for match in re.findall(
                rf'\\draw\[line width=0.3mm[^\]]*\] '
                rf'\({number},{number}\) -- \({number},{number}\);',
                emitted)
        }
        tex_nodes = {
            tuple(round(float(v), 3) for v in match)
            for match in re.findall(rf'\] at \({number},{number}\)', emitted)
        }

        assert tex_lines == {tuple(float(v) for v in line)
                             for line in spy.lines}, (
            'the two backends draw the title block dividers in different '
            'places')
        assert tex_nodes == set(spy.strings), (
            'the two backends place the title-block text in different '
            'positions')

    def test_every_label_row_is_well_formed(self):
        # A caption has a literal and no key; a slot has a key and no
        # literal; a formatted slot has both and a {value} placeholder.
        for x, y, key, size, bold, literal in TITLE_BLOCK_LABELS:
            assert key is not None or literal is not None
            if key is not None and literal is not None:
                assert '{value}' in literal
            assert size > 0


# ── The skip marker ───────────────────────────────────────────────────────────

class TestTheSkipMarker:
    """D5-9: ``% skipped <Type>: <reason>``, SVG's placeholder's twin."""

    class _Undrawable:
        """No ``render_latex``, so the backend records it as a skip."""

    def test_the_comment_lands_in_the_file(self, tmp_path):
        text = _render(_drawing(self._Undrawable()), tmp_path).read_text(encoding='utf-8')
        assert '% skipped _Undrawable:' in text
        assert 'render_latex' in text

    def test_a_clean_render_leaves_no_marker(self, tmp_path):
        assert '% skipped' not in _render(_drawing(), tmp_path).read_text(encoding='utf-8')

    def test_a_multiline_reason_is_flattened(self, tmp_path):
        """A newline inside a TeX comment ends it.

        The rest of the reason would land in the document as body text
        — so a skipped annotation would put its own error message on
        the sheet, mid-drawing, in the middle of a tikzpicture.

        ``NotImplementedError`` rather than ``UnboundFaceError``: the
        latter inherits ``KeyError``, whose ``__str__`` is ``repr`` of
        its argument, so its message never contains a real newline in
        the first place and would test nothing. That is worth knowing
        for its own sake — every ``UnboundFaceError`` reason reaching a
        log or a marker arrives wrapped in quotes with its escapes
        already spelled out.
        """
        class _Multiline:
            def uses_default_tolerance(self):
                return False

            def render_latex(self, backend, drawing):
                raise NotImplementedError('first line\n  second line')

        text = _render(_drawing(_Multiline()), tmp_path).read_text(encoding='utf-8')
        comment = [line for line in text.splitlines()
                   if '% skipped' in line]
        assert len(comment) == 1
        assert comment[0].endswith('first line second line')


# ── The compile step ──────────────────────────────────────────────────────────

class TestCompileErrors:
    """D5-9: a caller without TeX Live gets the .tex and a clear error.

    Not a traceback from a missing binary, and not a silent success
    that produced no PDF. These two need no toolchain to test, which is
    the point of separating the render from the compile.
    """

    def test_a_missing_toolchain_names_itself(self, tmp_path):
        out = _render(_drawing(), tmp_path)
        with pytest.raises(LaTeXNotAvailable) as exc:
            compile_tex(out, binary='definitely-not-latexmk')
        message = str(exc.value)
        assert 'definitely-not-latexmk' in message
        # The .tex is the release artifact and still exists; the error
        # says so rather than leaving the caller to wonder.
        assert str(out) in message
        assert out.is_file()

    def test_the_error_says_what_to_install(self, tmp_path):
        out = _render(_drawing(), tmp_path)
        with pytest.raises(LaTeXNotAvailable) as exc:
            compile_tex(out, binary='definitely-not-latexmk')
        assert 'texlive' in str(exc.value)

    def test_a_missing_file_is_a_file_error(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            compile_tex(tmp_path / 'nope.tex')

    def test_compile_true_is_refused_for_other_backends(self, tmp_path):
        """Silently ignoring it would mean a caller who asked for a PDF
        and got none had no way to find out."""
        with pytest.raises(ValueError, match='compile=True'):
            _drawing().export(tmp_path / 'x.pdf', backend='pdf', compile=True)


@pytest.mark.latex
class TestItCompiles:
    """The question reading the .tex cannot answer."""

    def _latexmk(self):
        from ._latex import require_latex
        return require_latex(allow_module_level=False)

    def test_an_empty_sheet_compiles(self, tmp_path):
        self._latexmk()
        out = _render(_drawing(), tmp_path)
        pdf = compile_tex(out)
        assert pdf.is_file() and pdf.stat().st_size > 0
        assert pdf == out.with_suffix('.pdf')

    def test_a_sheet_with_gdt_compiles(self, tmp_path):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, DatumReference, FeatureControlFrame, Modifier,
            ToleranceZone,
        )

        self._latexmk()
        d = _drawing(FeatureControlFrame(
            characteristic=Characteristic.POSITION,
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(DatumReference('A'), DatumReference('B', Modifier.MMC),
                    DatumReference('C')),
            pos=(150.0, 150.0)))
        assert compile_tex(_render(d, tmp_path)).is_file()

    def test_metadata_full_of_specials_compiles(self, tmp_path):
        """The escaper's contract, proved by the only authority.

        Every character an author might reasonably type into a title or
        a note, in one document. If any of them needed escaping and did
        not get it, this is where TeX says so.
        """
        self._latexmk()
        d = _drawing(
            title='Bracket & Plate — 50% #4 {rev} A_1 ~ 2^3 $ \\ ⌀ ° ±',
            customer='Société Générale Müller & Fils',
            notes='naïve café; 4 × ⌀.375 ±0.1; “quoted” and ‘single’',
        )
        assert compile_tex(_render(d, tmp_path)).is_file()

    def test_a_broken_document_raises_with_the_log(self, tmp_path):
        """The other half of D5-9's "clear error".

        An exit status alone is never enough to act on, so the
        exception carries the tail of the .log, which is where TeX says
        what it objected to.
        """
        self._latexmk()
        broken = tmp_path / 'broken.tex'
        broken.write_text(
            '\\documentclass{article}\n\\begin{document}\n'
            '\\thiscommanddoesnotexist\n\\end{document}\n', encoding='utf-8')
        with pytest.raises(LaTeXCompileFailed) as exc:
            compile_tex(broken)
        assert 'Undefined control sequence' in str(exc.value)

    def test_export_with_compile_produces_the_pdf_beside_the_tex(
            self, tmp_path):
        self._latexmk()
        out = _drawing().export(tmp_path / 'sheet.tex',
                                backend='latex', compile=True)
        # export returns the .tex, because that is the file this
        # drawing *is*; the PDF sits beside it.
        assert out == (tmp_path / 'sheet.tex').resolve()
        assert (tmp_path / 'sheet.pdf').is_file()

    def test_the_cli_can_release_a_drawing(self, tmp_path):
        """``kenforma draw --backend latex --compile``.

        The API being reachable is not the same as the feature being
        usable: drawings are produced from the command line, so the
        flag has to be threaded through ``draw_kendraw_file`` and
        ``draw_drawing`` to the parser. This drives the real subcommand
        rather than the function under it.
        """
        import argparse

        from kenforma.drawing._runner import (
            add_draw_subparser, run_draw_subcommand,
        )

        self._latexmk()
        kendraw = tmp_path / 'sheet.kendraw'
        kendraw.write_text(
            'from datetime import date\n'
            'from kenforma.drawing import Drawing, Sheet, DrawingMetadata\n'
            "d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(\n"
            "    title='CLI Sheet', drawing_number='T-002',\n"
            "    author='A. Duggleby', date=date(2026, 9, 7)))\n",
            encoding='utf-8')

        parser = argparse.ArgumentParser()
        add_draw_subparser(parser.add_subparsers(dest='command'))
        args = parser.parse_args([
            'draw', str(kendraw), '--backend', 'latex', '--compile',
            '-o', str(tmp_path / 'sheet.tex'),
        ])
        assert run_draw_subcommand(args) == 0
        assert (tmp_path / 'sheet.tex').is_file()
        assert (tmp_path / 'sheet.pdf').is_file()
        assert (tmp_path / '_tikz_y14_5.tex').is_file()

    def test_a_compile_failure_reaches_the_result_rather_than_crashing(
            self, tmp_path):
        """A run that could not compile is unsuccessful, not a crash.

        ``draw_drawing`` catches around ``export``, and ``compile``
        happens inside it, so a LaTeX failure lands in the result's
        errors like any other — which is what lets a machine without
        TeX Live still get its .tex and a run that says why.
        """
        from kenforma.drawing._runner import draw_drawing

        self._latexmk()
        result = draw_drawing(_drawing(), tmp_path / 'x.pdf',
                              backend='pdf', compile=True)
        assert result.success is False
        assert any('compile=True' in e for e in result.errors)
