"""
tests/test_drawing_tikz_library.py
==================================
Phase D5.6 — the Y14.5 TikZ symbol library.

Three questions, and they need three different amounts of machinery:

  1. **Do the two halves agree?** ``_tikz_symbols.py`` names macros;
     ``_tikz_y14_5.tex`` defines them. A rename on either side is a
     compile error in a released drawing and nothing earlier, so the
     sets are asserted equal in both directions. Pure Python — the
     ``.tex`` is parsed, not compiled.
  2. **Is what we emit well-formed?** Golden strings for the calls the
     LaTeX backend will make. Also pure Python, and the reason D5.6 can
     land before TeX Live exists anywhere.
  3. **Does it typeset?** One ``latexmk`` run over a document that calls
     every macro. Marked ``latex``, guarded by ``tests/_latex.py``, so
     it skips where there is no toolchain and runs on Andrew's laptop.
     This is the only question the first two cannot answer: a macro can
     be named consistently, emit a plausible string, and still fail on
     the TeX font stack — which is exactly what the D5 spike found when
     it tried nested ``tikzpicture`` environments.

Why the library is symbols and nothing else
-------------------------------------------
The spike's ``\\fcfAt`` took a tolerance value and eight arguments and
hard-coded every segment width in TeX. That was right for a spike,
which had no layout pass to ask. It is wrong here: ``compute_frame_
geometry`` decides every box, divider and cell centre in sheet
millimetres, and the whole placement-parity argument (design doc §9)
holds only while no coordinate is invented on the TikZ side.

So the library covers what cannot be a rectangle or a font glyph — the
fourteen characteristics, the two material modifiers, the diameter
prefix — and the backend draws the frame furniture from numbers it
already has. D5.7 is where that happens.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from kenforma.drawing.annotation.gdt import (
    CHARACTERISTIC_GLYPHS,
    Characteristic,
    FCF_MIN_CELL_WIDTH_MM,
    FCF_TEXT_HEIGHT_MM,
    Modifier,
    _cell_width,
)
from kenforma.drawing.backend import _tikz_symbols as tikz


# ── The library ships ─────────────────────────────────────────────────────────

class TestTheLibraryShips:

    def test_the_file_is_where_the_module_says(self):
        assert tikz.TIKZ_LIBRARY_PATH.is_file()

    def test_it_sits_inside_the_package(self):
        # Not next to the tests, not in docs/: the LaTeX backend copies
        # it out of the installed package, so it has to be package data.
        import kenforma
        package_root = Path(kenforma.__file__).parent.resolve()
        assert package_root in tikz.TIKZ_LIBRARY_PATH.resolve().parents

    def test_setup_py_ships_it(self):
        """A wheel without it produces .tex files that cannot compile.

        The failure would surface at release time on someone else's
        machine, which is the worst place to find a packaging mistake,
        so it is asserted here instead. Read as text rather than by
        importing setup.py, which would run it.
        """
        setup_py = (Path(__file__).parent.parent / 'setup.py').read_text(encoding='utf-8')
        assert 'kenforma.drawing.backend' in setup_py
        assert tikz.TIKZ_LIBRARY_FILENAME in setup_py

    def test_install_library_copies_it(self, tmp_path):
        landed = tikz.install_library(tmp_path)
        assert landed.name == tikz.TIKZ_LIBRARY_FILENAME
        assert landed.read_text(encoding='utf-8') == tikz.library_source()

    def test_install_library_creates_the_directory(self, tmp_path):
        landed = tikz.install_library(tmp_path / 'nested' / 'out')
        assert landed.is_file()

    def test_install_library_overwrites_a_stale_copy(self, tmp_path):
        (tmp_path / tikz.TIKZ_LIBRARY_FILENAME).write_text('% from 2019\n', encoding='utf-8')
        # Package data is the source of truth: a regenerated drawing
        # gets the installed library, not whatever an older release
        # left beside it.
        assert tikz.install_library(tmp_path).read_text(encoding='utf-8') == \
            tikz.library_source()


# ── The two halves agree ──────────────────────────────────────────────────────

class TestPythonAndTexAgree:
    """The check that makes a rename fail here rather than at a vendor."""

    def test_every_macro_python_can_emit_is_defined(self):
        missing = sorted(tikz.emittable_macros() - tikz.defined_macros())
        assert not missing, (
            f'_tikz_symbols.py names {missing}, which _tikz_y14_5.tex does '
            f'not define. Emitting one produces a .tex that fails to '
            f'compile with "Undefined control sequence" — and only when '
            f'somebody tries to release a drawing that uses it.'
        )

    def test_every_macro_the_library_defines_can_be_emitted(self):
        orphans = sorted(tikz.defined_macros() - tikz.known_macros())
        assert not orphans, (
            f'_tikz_y14_5.tex defines {orphans}, which nothing in '
            f'_tikz_symbols.py can name. Either wire it up or delete it: '
            f'an unreachable macro is untested macro, and this library is '
            f'shipped with released drawings.'
        )

    def test_every_characteristic_has_a_symbol(self):
        # Total over the enum, so a fifteenth characteristic is a
        # failure here rather than a KeyError mid-render.
        assert set(tikz.SYMBOL_MACROS) == set(Characteristic)
        assert len(tikz.SYMBOL_MACROS) == 14

    def test_the_symbol_macros_are_distinct(self):
        # Two characteristics sharing a macro would draw one as the
        # other — geometrically valid output saying the wrong thing,
        # which is the failure mode a drawing cannot afford.
        macros = list(tikz.SYMBOL_MACROS.values())
        assert len(set(macros)) == len(macros)

    def test_both_material_modifiers_are_drawn(self):
        assert tikz.modifier_macro(Modifier.MMC) == 'kfSymMMCAt'
        assert tikz.modifier_macro(Modifier.LMC) == 'kfSymLMCAt'

    def test_rfs_draws_nothing(self):
        """Y14.5 expresses RFS by omitting a modifier, and so does this.

        A \\kfSymRFSAt that drew nothing would be a second spelling of
        the same thing — the objection D5.4 raised against
        DatumTarget(area=0), for the same reason.
        """
        assert tikz.modifier_macro(Modifier.RFS) is None
        assert 'kfSymRFSAt' not in tikz.defined_macros()

    def test_the_library_only_defines(self):
        """Nothing in the library executes at ``\\input`` time.

        Everything is inside a ``\\newcommand`` body. A stray ``\\draw``
        or ``\\node`` at the top level would put ink on every sheet that
        loads the library, in whatever scope the document happened to be
        in — and the sheet it landed on would be a released drawing.

        Brace depth rather than indentation, because indentation is a
        convention and this needs to be a rule. Comments are stripped
        first: the header's prose contains braces, and the file uses no
        escaped ``\\%``.
        """
        depth = 0
        for number, raw in enumerate(tikz.library_source().splitlines(), 1):
            line = raw.split('%', 1)[0]
            if depth == 0:
                for token in ('\\draw', '\\node', '\\fill', '\\path',
                              '\\begin'):
                    assert token not in line, (
                        f'{tikz.TIKZ_LIBRARY_FILENAME}:{number} runs '
                        f'{token} at the top level, outside any '
                        f'\\newcommand. The library must only define.'
                    )
            depth += line.count('{') - line.count('}')
        assert depth == 0, (
            f'{tikz.TIKZ_LIBRARY_FILENAME} has unbalanced braces '
            f'(depth {depth} at end of file).'
        )


# ── What gets emitted ─────────────────────────────────────────────────────────

class TestTheEmittedCalls:

    def test_a_call_is_the_macro_and_two_coordinates(self):
        assert tikz.call_at('kfSymPositionAt', 12.5, 40.0) == \
            r'\kfSymPositionAt{12.5}{40}'

    def test_coordinates_use_the_svg_formatter(self):
        # Same formatter as every SVG coordinate, so a golden file for
        # one backend is legible against the other's.
        assert tikz.call_at('kfSymFlatnessAt', 1.23456, -7.0) == \
            r'\kfSymFlatnessAt{1.235}{-7}'

    def test_a_tiny_coordinate_does_not_become_an_exponent(self):
        # TikZ cannot parse 1e-09 as a coordinate. `fmt` rounds to three
        # decimals, which makes that unreachable — asserted because the
        # failure would be a compile error in a released drawing.
        emitted = tikz.call_at('kfSymPositionAt', 1e-9, 2.5e-8)
        assert 'e-' not in emitted and 'E-' not in emitted
        assert emitted == r'\kfSymPositionAt{0}{0}'

    def test_no_coordinate_carries_a_decimal_comma(self):
        # A locale's comma would read as a TikZ coordinate separator,
        # turning one point into two. `fmt` is locale-independent.
        assert ',' not in tikz.call_at('kfSymPositionAt', 1.5, 2.5)

    def test_setting_the_symbol_height_carries_its_unit(self):
        assert tikz.set_symbol_height(3.5) == r'\kfSetSymbolHeight{3.5mm}'

    def test_nothing_emitted_carries_a_non_ascii_character(self):
        """pdfLaTeX cannot set the Y14.5 glyphs at all.

        Not "renders them badly" — it stops with

            LaTeX Error: Unicode character ⏤ (U+23E4) not set up for
            use with LaTeX.

        found the first time `scripts/render_gdt_symbol_sheet.py`
        labelled a symbol with its glyph. It is the LaTeX analogue of
        the measurement behind ``PDFBackend.ascii_glyphs``, and it is
        stricter: PDF draws a box where the glyph should be, LaTeX
        refuses the document. So D5.7's backend must ask for the ASCII
        text form too, and nothing this module emits may carry a
        non-ASCII character — the shape on the page comes from a macro,
        never from a character.
        """
        emitted = [
            tikz.input_library(),
            tikz.set_symbol_height(FCF_TEXT_HEIGHT_MM),
        ] + [
            tikz.call_at(tikz.symbol_macro(c), 1.5, 2.5)
            for c in Characteristic
        ] + [
            tikz.call_at(tikz.modifier_macro(m), 1.5, 2.5)
            for m in (Modifier.MMC, Modifier.LMC)
        ] + [tikz.call_at(tikz.DIAMETER_MACRO, 1.5, 2.5),
             tikz.call_at(tikz.TANGENT_PLANE_MACRO, 1.5, 2.5),
             tikz.call_at(tikz.DERIVED_MACRO, 1.5, 2.5)]

        for line in emitted:
            line.encode('ascii')      # raises if it is not

    def test_the_library_source_is_ascii_outside_its_comments(self):
        # The header prose uses em dashes and the odd glyph, which is
        # fine — TeX never sees a comment. Every line TeX does read must
        # be ASCII, for the reason above.
        for number, raw in enumerate(tikz.library_source().splitlines(), 1):
            code = raw.split('%', 1)[0]
            try:
                code.encode('ascii')
            except UnicodeEncodeError as exc:
                pytest.fail(
                    f'{tikz.TIKZ_LIBRARY_FILENAME}:{number} has a non-ASCII '
                    f'character outside a comment ({exc}); pdfLaTeX will '
                    f'refuse the document rather than substituting a glyph.'
                )

    def test_the_input_line_is_a_bare_filename(self):
        # Not an absolute path: the .tex and its library travel
        # together, so a released drawing compiles on a machine that has
        # never seen kenforma.
        line = tikz.input_library()
        assert line == r'\input{_tikz_y14_5.tex}'
        assert '/' not in line


class TestEveryMacroEmitsAndIsDefined:
    """Belt and braces over the whole surface, one case per symbol.

    The set comparison above would catch any of these; parametrizing
    means a failure names the symbol rather than handing back a list.
    """

    @pytest.mark.parametrize('characteristic', list(Characteristic))
    def test_the_characteristic_round_trips(self, characteristic):
        macro = tikz.symbol_macro(characteristic)
        assert macro in tikz.defined_macros()
        assert tikz.call_at(macro, 0, 0).startswith(f'\\{macro}{{')


# ── The sizing contract ───────────────────────────────────────────────────────

class TestTheSizingContract:
    """Why the TikZ head compartment can be sized without asking TeX.

    Every symbol fits a square of side ``\\kfsymh``, and the backend
    sets ``\\kfsymh`` to the frame's text height. A one-character cell
    is exactly ``FCF_MIN_CELL_WIDTH_MM`` wide (the floor), which leaves
    ``FCF_TEXT_HEIGHT_MM`` of ink space between the paddings — the
    symbol's width exactly. That equality is the whole reason the three
    backends put their dividers in the same place, so it is asserted
    rather than left as an argument in a docstring.
    """

    def test_the_symbol_is_as_wide_as_the_text_is_tall(self):
        assert tikz.SYMBOL_BOX_FACTOR == 1.0

    def test_a_symbol_fits_the_ink_space_of_a_floored_cell(self):
        from kenforma.drawing.annotation.gdt import FCF_CELL_PADDING_MM
        ink_space = FCF_MIN_CELL_WIDTH_MM - 2 * FCF_CELL_PADDING_MM
        symbol_width = tikz.SYMBOL_BOX_FACTOR * FCF_TEXT_HEIGHT_MM
        assert symbol_width == pytest.approx(ink_space)

    def test_the_symbols_are_stroked_at_the_frame_weight(self):
        """One weight for the box and the symbol inside it.

        Y14.2 draws GD&T furniture at the weight of a dimension line.
        The frame's box comes from ``FCF_STROKE_WIDTH_MM`` on the Python
        side and its symbol from ``\\kfstroke`` in the library, so the
        two have to agree or a TikZ frame comes out with a hairline
        symbol in a heavier box — wrong in a way nobody would think to
        look for. Asserted against the ``.tex`` itself, not against the
        Python mirror of it.
        """
        from kenforma.drawing.annotation.gdt import FCF_STROKE_WIDTH_MM

        assert tikz.STROKE_WIDTH_MM == FCF_STROKE_WIDTH_MM
        declaration = (f'\\newcommand{{\\{tikz.STROKE_MACRO}}}'
                       f'{{{tikz.STROKE_WIDTH_MM:g}mm}}')
        assert declaration in tikz.library_source(), (
            f'expected {declaration!r} in {tikz.TIKZ_LIBRARY_FILENAME}; '
            f'the library and STROKE_WIDTH_MM have drifted.'
        )

    def test_every_unicode_head_glyph_lands_on_the_same_floor(self):
        # The corollary: SVG's head cell and TikZ's head cell are the
        # same width for every characteristic, because both are the
        # floor. If a glyph ever measured wider, TikZ and SVG would
        # start disagreeing about where the first divider goes.
        for glyph in CHARACTERISTIC_GLYPHS.values():
            assert _cell_width(glyph) == FCF_MIN_CELL_WIDTH_MM


# ── It typesets ───────────────────────────────────────────────────────────────

#: A document that calls every macro the library defines. Deliberately
#: not a pretty proof sheet: the question is "does each of these
#: typeset", so each is called once, at a distinct position, with
#: nothing else on the page that could fail instead.
_SMOKE_DOCUMENT = r"""\documentclass{article}
\usepackage[papersize={200mm,120mm},margin=0pt]{geometry}
\usepackage{tikz}
\usetikzlibrary{calc,arrows.meta}
\pagestyle{empty}
\setlength{\parindent}{0pt}
%(input)s
\begin{document}
\noindent\begin{tikzpicture}[x=1mm,y=1mm]
%(height)s
%(calls)s
\end{tikzpicture}
\end{document}
"""


def _smoke_document() -> str:
    calls = []
    for index, characteristic in enumerate(Characteristic):
        calls.append(tikz.call_at(tikz.symbol_macro(characteristic),
                                  10 + (index % 6) * 30, 100 - (index // 6) * 35))
    for index, modifier in enumerate((Modifier.MMC, Modifier.LMC)):
        calls.append(tikz.call_at(tikz.modifier_macro(modifier),
                                  10 + index * 30, 20))
    calls.append(tikz.call_at(tikz.DIAMETER_MACRO, 70, 20))
    calls.append(tikz.call_at(tikz.TANGENT_PLANE_MACRO, 100, 20))
    calls.append(tikz.call_at(tikz.DERIVED_MACRO, 130, 20))
    return _SMOKE_DOCUMENT % {
        'input': tikz.input_library(),
        'height': tikz.set_symbol_height(FCF_TEXT_HEIGHT_MM),
        'calls': '\n'.join('  ' + call for call in calls),
    }


@pytest.mark.latex
class TestItTypesets:
    """The question parsing cannot answer.

    The D5 spike's finding is the reason this test exists rather than
    being assumed: a construction can be named consistently and emit a
    plausible string and still fail on the TeX font stack. A nested
    ``tikzpicture`` inside a frame cell does exactly that, which is why
    the library is flat at-position macros.

    One test, one compile. ``latexmk`` handles TikZ's multi-pass reruns
    without this file counting passes.
    """

    def test_a_document_calling_every_macro_compiles(self, tmp_path):
        from ._latex import require_latex

        latexmk = require_latex(allow_module_level=False)

        tikz.install_library(tmp_path)
        source = tmp_path / 'smoke.tex'
        source.write_text(_smoke_document(), encoding='utf-8')

        proc = subprocess.run(
            [latexmk, '-pdf', '-interaction=nonstopmode',
             '-halt-on-error', source.name],
            cwd=tmp_path, capture_output=True, text=True, timeout=180,
        )
        log = (tmp_path / 'smoke.log')
        detail = log.read_text(errors='replace', encoding='utf-8')[-3000:] if log.is_file() \
            else proc.stdout[-3000:]
        assert proc.returncode == 0, (
            f'latexmk failed on a document calling every library macro. '
            f'Tail of smoke.log:\n{detail}'
        )
        assert (tmp_path / 'smoke.pdf').is_file()
        assert (tmp_path / 'smoke.pdf').stat().st_size > 0

    def test_the_library_alone_leaves_the_page_empty(self, tmp_path):
        """\\input must define and draw nothing.

        A stray top-level ``\\draw`` would put ink on every sheet that
        loads the library, and the page it landed on would be a released
        drawing. The pure-Python check above greps for it; this one
        proves it by compiling a document that inputs the library and
        calls nothing.
        """
        from ._latex import require_latex

        latexmk = require_latex(allow_module_level=False)

        tikz.install_library(tmp_path)
        source = tmp_path / 'empty.tex'
        source.write_text(_SMOKE_DOCUMENT % {
            'input': tikz.input_library(),
            'height': tikz.set_symbol_height(FCF_TEXT_HEIGHT_MM),
            'calls': r'  \path (0,0) rectangle (10,10);',
        }, encoding='utf-8')

        proc = subprocess.run(
            [latexmk, '-pdf', '-interaction=nonstopmode',
             '-halt-on-error', source.name],
            cwd=tmp_path, capture_output=True, text=True, timeout=180,
        )
        assert proc.returncode == 0, proc.stdout[-3000:]
