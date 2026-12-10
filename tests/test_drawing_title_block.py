"""
tests/test_drawing_title_block.py
==================================
Tests for ``kenforma.drawing.layout.title_block`` — slot substitution,
file loading, drawing → slots mapping, comment stripping.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from kenforma.drawing import Drawing, Sheet, DrawingMetadata
from kenforma.drawing.document import DRAFT_GDT_MARKING
from kenforma.drawing.revision import ORIGINAL_ISSUE
from kenforma.drawing.layout.title_block import (
    REVISION_BASELINE_CLEARANCE_MM,
    REVISION_BASELINE_MM,
    REVISION_CELL_WIDTH_MM,
    REVISION_FIELD_PREFIX,
    REVISION_TEXT_SIZE_MM,
    SHEET_FIELD_BASELINE_MM,
    SHEET_FIELD_CAPITAL_MM,
    TITLE_BLOCK_CAPTION_KEYS,
    TITLE_BLOCK_DIVIDERS,
    TITLE_BLOCK_FIVE_MM_KEYS,
    TITLE_BLOCK_HEIGHT_MM,
    TITLE_BLOCK_IDENTIFYING_HEIGHT_MM,
    TITLE_BLOCK_IDENTIFYING_KEYS,
    TITLE_BLOCK_LABELS,
    TITLE_BLOCK_LEFTOVER_VALUE_KEYS,
    TITLE_BLOCK_NOTES_BAND_MM,
    TITLE_BLOCK_NOTES_DIVIDER_MM,
    TITLE_BLOCK_NOTES_KEYS,
    TITLE_BLOCK_SCALE_COL_MM,
    TITLE_BLOCK_SECONDARY_KEYS,
    TITLE_BLOCK_SECONDARY_LIFT_MM,
    TITLE_BLOCK_TOP_LIFT_MM,
    TITLE_BLOCK_TOP_ROW_DIVIDER_MM,
    TITLE_BLOCK_WIDTH_MM,
    CONTINUATION_BLOCK_DIVIDERS,
    CONTINUATION_BLOCK_HEIGHT_MM,
    CONTINUATION_BLOCK_LABELS,
    LEAD_Y14_1_READING,
    NOTES_CAPTION_Y_MM,
    NOTES_CELL_WIDTH_MM,
    NOTES_CHARS_PER_LINE,
    NOTES_ELLIPSIS,
    NOTES_LINE_ROWS,
    NOTES_MAX_LINES,
    NOTES_TEXT_SIZE_MM,
    NOTES_TEXT_X_MM,
    render,
    load_template,
    slots_for_drawing,
    title_block_em_size,
    title_block_size_is_capital_height,
    wrap_notes,
    _sheet_size_label,
    _projection_label,
)


# ── render() ──────────────────────────────────────────────────────────────────

class TestRender:
    def test_simple_substitution(self):
        result = render('Hello {{name}}', {'name': 'world'})
        assert result == 'Hello world'

    def test_multiple_slots(self):
        result = render('{{a}} and {{b}}', {'a': 'foo', 'b': 'bar'})
        assert result == 'foo and bar'

    def test_whitespace_in_braces(self):
        # All three forms should work.
        assert render('{{name}}',     {'name': 'x'}) == 'x'
        assert render('{{ name }}',   {'name': 'x'}) == 'x'
        assert render('{{  name  }}', {'name': 'x'}) == 'x'

    def test_missing_slot_renders_empty(self):
        # The architecture-doc-defined behavior: silently strip
        # unfilled slots so a None author doesn't print "Author: {{author}}".
        result = render('TITLE: {{title}}', {})
        assert result == 'TITLE: '

    def test_none_slot_renders_empty(self):
        result = render('{{x}}', {'x': None})
        assert result == ''

    def test_numeric_slot(self):
        # Slot values are str()'d.
        result = render('{{n}}', {'n': 42})
        assert result == '42'

    def test_unknown_slot_no_error(self):
        # Templates can add slots without the code knowing about them.
        result = render('{{unrecognized_slot}}', {'other': 'x'})
        assert result == ''

    def test_repeated_slot(self):
        result = render('{{x}} {{x}} {{x}}', {'x': 'A'})
        assert result == 'A A A'

    def test_no_slots_passthrough(self):
        text = '<svg>content with no slots</svg>'
        assert render(text, {}) == text

    def test_strips_xml_comments(self):
        text = '<!-- author comment -->visible'
        assert render(text, {}) == 'visible'

    def test_strips_multiline_comments(self):
        text = '''<!--
            long template-author
            documentation here
        -->
        visible'''
        result = render(text, {})
        assert 'long template-author' not in result
        assert 'visible' in result

    def test_does_not_strip_slot_inside_comment(self):
        # If the user put a slot inside a comment, both go.
        text = '<!-- {{x}} -->after'
        result = render(text, {'x': 'foo'})
        assert result == 'after'


# ── load_template() ──────────────────────────────────────────────────────────

class TestLoadTemplate:
    def test_loads_file(self, tmp_path):
        p = tmp_path / 'tmpl.txt'
        p.write_text('Hello {{x}}', encoding='utf-8')
        assert load_template(p) == 'Hello {{x}}'

    def test_accepts_string_path(self, tmp_path):
        p = tmp_path / 'tmpl.txt'
        p.write_text('foo', encoding='utf-8')
        assert load_template(str(p)) == 'foo'

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_template(tmp_path / 'does_not_exist')


# ── slots_for_drawing() ──────────────────────────────────────────────────────

class TestSlotsForDrawing:
    def test_minimal_drawing(self):
        d = Drawing(sheet=Sheet.B())
        slots = slots_for_drawing(d)
        from kenforma.config import organisation_name
        assert slots['customer'] == organisation_name()
        assert slots['sheet_size'] == 'B'
        assert slots['scale'] == '1:1'
        assert slots['projection'] == 'Third Angle'
        # Unfilled metadata fields are None
        assert slots['title'] is None
        assert slots['drawing_number'] is None
        # D6 item 5: the revision field is wired to the declared
        # history, and an undeclared one is the Y14.35 dash rather than
        # blank — a sheet at its original issue has to read differently
        # from one whose revision field was forgotten.
        assert slots['revision'] == ORIGINAL_ISSUE
        assert slots['author'] is None
        # CAGE is optional. An existing drawing leaves the cell blank.
        assert slots['cage'] is None

    def test_the_revision_field_follows_the_declared_history(self):
        d = Drawing(sheet=Sheet.B())
        d.revise('A', 'Initial release')
        d.revise('B', 'Hole pattern moved 2 mm aft')

        assert slots_for_drawing(d)['revision'] == 'B'

    def test_a_hand_set_revision_still_wins(self):
        """A sheet that documents a revision other than the live
        part's is a real case, and the metadata field predates the
        history."""
        d = Drawing(sheet=Sheet.B(),
                    metadata=DrawingMetadata(revision='C'))
        d.revise('A', 'Initial release')

        assert slots_for_drawing(d)['revision'] == 'C'

    def test_with_metadata(self):
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='Mounting Plate',
                drawing_number='VAS-0001-01',
                author='Andrew Duggleby',
                date=date(2026, 5, 15),
                notes='See VAS-0001-99 for assembly.',
            ),
        )
        slots = slots_for_drawing(d)
        assert slots['title'] == 'Mounting Plate'
        assert slots['drawing_number'] == 'VAS-0001-01'
        assert slots['author'] == 'Andrew Duggleby'
        assert slots['date'] == '2026-05-15'
        assert slots['notes'] == 'See VAS-0001-99 for assembly.'

    def test_overrides_take_precedence(self):
        # Sheet.title_block_slot_overrides is the user's escape hatch
        # for adding custom slots (or overriding canonical ones).
        d = Drawing(
            sheet=Sheet.B(title_block_slot_overrides={
                'classification': 'ITAR',
                'customer': 'Override Co',
            }),
        )
        slots = slots_for_drawing(d)
        assert slots['classification'] == 'ITAR'
        # Override beats the DrawingMetadata default. Short enough to
        # sit inside the customer budget; the overflow case is its own
        # test.
        assert slots['customer'] == 'Override Co'

    def test_today_used_when_metadata_date_missing(self):
        d = Drawing(sheet=Sheet.B())
        slots = slots_for_drawing(d)
        # ISO-format string; we just check the shape, not the exact value
        assert slots['date'].count('-') == 2
        assert len(slots['date']) == 10


# ── Sheet size + projection labels ────────────────────────────────────────────

class TestSheetSizeLabel:
    def test_known_inch_sizes(self):
        # Inch factories return mm-converted dimensions; the label
        # function reverses-matches.
        assert _sheet_size_label(Sheet.A()) == 'A'
        assert _sheet_size_label(Sheet.B()) == 'B'
        assert _sheet_size_label(Sheet.C()) == 'C'
        assert _sheet_size_label(Sheet.D()) == 'D'
        assert _sheet_size_label(Sheet.E()) == 'E'

    def test_known_metric_sizes(self):
        assert _sheet_size_label(Sheet.A4()) == 'A4'
        assert _sheet_size_label(Sheet.A3()) == 'A3'
        assert _sheet_size_label(Sheet.A0()) == 'A0'

    def test_custom_sheet(self):
        # Non-standard size gets a "WxH mm" label
        s = Sheet.custom(width_mm=500, height_mm=750)
        assert _sheet_size_label(s) == '500×750 mm'


class TestProjectionLabel:
    def test_third_angle(self):
        assert _projection_label('third_angle') == 'Third Angle'

    def test_first_angle(self):
        assert _projection_label('first_angle') == 'First Angle'

    def test_unknown_passthrough(self):
        # Defensive — unknown values fall back to themselves.
        assert _projection_label('something_else') == 'something_else'


# ── The NOTES cell ────────────────────────────────────────────────────────────
#
# STATUS §4 item 17: the NOTES slot had been drawn as one unwrapped line
# since the title block existed, so a note longer than the cell ran
# through the sheet border and off the paper — in all three backends,
# identically, which is why the parity test agreed with it. Andrew's
# call was to wrap onto further lines rather than shrink or truncate.

class TestWrapNotes:
    """The wrap itself. Pure text, no backend."""

    def test_nothing_wraps_to_nothing(self):
        assert wrap_notes(None) == []
        assert wrap_notes('') == []
        assert wrap_notes('   \n  ') == []

    def test_a_short_note_is_one_line_unchanged(self):
        assert wrap_notes('Aluminum 6061-T6') == ['Aluminum 6061-T6']

    def test_the_shipped_note_wraps_rather_than_overflowing(self):
        """drawings/bracket_gdt.kendraw's note, which is what found this.

        64 characters against a cell that held 34 — one line short of
        two, and every character past the 34th used to be drawn outside
        the sheet border. The leftover-4 band still wraps this note
        (41 characters at 5.0 mm capitals); it must not become one
        unwrapped line again.
        """
        note = ('Aluminum, 0.25 in plate. 4 x ⌀.375 holes. '
                'Datums A/B/C per part.')
        lines = wrap_notes(note)
        assert len(lines) == 2
        # Nothing lost: the words come back in order.
        assert ' '.join(lines).split() == note.split()

    def test_no_line_exceeds_the_cell(self):
        note = ('Finish 63 microinch. Break all sharp edges 0.010 R max. '
                'Heat treat per AMS 2759/3. Passivate per AMS 2700.')
        for line in wrap_notes(note):
            assert len(line) <= NOTES_CHARS_PER_LINE

    def test_a_word_longer_than_the_line_is_split(self):
        """An unbroken part number is the input that started this.

        A word that cannot fit is broken rather than allowed to
        overhang — overhanging is the bug.
        """
        word = 'X' * (NOTES_CHARS_PER_LINE + 5)
        lines = wrap_notes(word)
        assert lines[0] == 'X' * NOTES_CHARS_PER_LINE
        assert lines[1] == 'XXXXX'

    def test_an_explicit_newline_is_a_hard_break(self):
        assert wrap_notes('First line\nSecond line') == ['First line',
                                                        'Second line']

    def test_no_line_ever_contains_a_newline(self):
        """A newline reaching a backend is not a cosmetic problem.

        In SVG it breaks the text node's content, and in TeX it ends the
        comment or the node argument and drops the tail into the
        document body. The wrap is where they stop.
        """
        for line in wrap_notes('a\nb\tc\r\nd  e'):
            assert '\n' not in line and '\r' not in line and '\t' not in line

    def test_an_overlong_note_is_elided_not_overflowed(self):
        lines = wrap_notes('word ' * 60)
        assert len(lines) == NOTES_MAX_LINES
        assert lines[-1].endswith(NOTES_ELLIPSIS)
        assert all(len(line) <= NOTES_CHARS_PER_LINE for line in lines)

    def test_a_note_that_exactly_fits_is_not_elided(self):
        lines = wrap_notes('\n'.join(['x' * NOTES_CHARS_PER_LINE]
                                     * NOTES_MAX_LINES))
        assert len(lines) == NOTES_MAX_LINES
        assert not lines[-1].endswith(NOTES_ELLIPSIS)

    def test_the_ellipsis_is_ascii(self):
        """The LaTeX backend renders with ``ascii_glyphs``.

        U+2026 is outside the escaper's passthrough range, so a real
        ellipsis would reach the sheet as ``?`` — or, before the
        escaper's Unicode map existed, as a compile failure.
        """
        assert NOTES_ELLIPSIS.isascii()

    def test_the_width_comes_from_the_cell_and_the_shared_factor(self):
        """Deterministic, not measured.

        ``FCF_CHAR_WIDTH_FACTOR`` is an estimate of average glyph width,
        and every feature control frame's cell sizing already uses it.
        Reusing it here is what makes the three backends — whose real
        font metrics differ — break a note in the same places.
        """
        from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR
        from kenforma.drawing.backend._styles import lettering_em_size

        char = lettering_em_size(NOTES_TEXT_SIZE_MM) * FCF_CHAR_WIDTH_FACTOR
        assert NOTES_CHARS_PER_LINE == int(NOTES_CELL_WIDTH_MM // char)
        assert NOTES_CHARS_PER_LINE >= 34
        # The whole point: a full line's estimated ink fits the cell.
        ink = NOTES_CHARS_PER_LINE * char
        assert ink <= NOTES_CELL_WIDTH_MM


class TestTheNotesSlots:
    """``slots_for_drawing`` publishes the lines, so the backends don't
    each wrap their own."""

    def test_the_lines_are_published(self):
        note = ('Aluminum, 0.25 in plate. 4 x ⌀.375 holes. '
                'Datums A/B/C per part.')
        d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(notes=note))
        slots = slots_for_drawing(d)
        lines = wrap_notes(note)
        assert len(lines) == 2
        assert slots['notes_1'] == lines[0]
        assert slots['notes_2'] == lines[1]
        assert ' '.join(lines).split() == note.split()

    def test_every_line_slot_exists_even_when_unused(self):
        # A template substitutes a missing slot as empty anyway, but an
        # absent slot and an empty one are different things to a caller
        # inspecting the dict — and the PDF backend reads them by key.
        slots = slots_for_drawing(Drawing(sheet=Sheet.B()))
        for i in range(1, NOTES_MAX_LINES + 1):
            assert slots[f'notes_{i}'] == ''

    def test_the_raw_note_is_still_there(self):
        """``{{notes}}`` stays, unwrapped.

        The module docstring promises custom templates may use any
        subset of the slots, and a template written before this change
        uses ``{{notes}}``. Removing it would break those silently.
        """
        note = 'Heat treat per AMS 2759/3 and passivate per AMS 2700.'
        d = Drawing(sheet=Sheet.B(),
                    metadata=DrawingMetadata(notes=note))
        slots = slots_for_drawing(d)
        assert slots['notes'] == note

    def test_an_overridden_note_is_wrapped_too(self):
        """The wrap runs after the overrides, or the escape hatch would
        be the one way left to put a note through the border."""
        note = 'x' * (NOTES_CHARS_PER_LINE + 4)
        d = Drawing(sheet=Sheet.B(title_block_slot_overrides={'notes': note}))
        slots = slots_for_drawing(d)
        assert slots['notes_1'] == 'x' * NOTES_CHARS_PER_LINE
        assert slots['notes_2'] == 'xxxx'

    def test_an_overridden_line_still_wins(self):
        d = Drawing(
            sheet=Sheet.B(title_block_slot_overrides={'notes_2': 'BY HAND'}),
            metadata=DrawingMetadata(notes='one two three'))
        slots = slots_for_drawing(d)
        assert slots['notes_1'] == 'one two three'
        assert slots['notes_2'] == 'BY HAND'


class TestTheNotesRowsFitTheCell:
    """Geometry. The leftover-4 band is the full width of the
    190 × 92 block, y=0…30."""

    def test_there_is_a_row_per_line(self):
        assert len(NOTES_LINE_ROWS) == NOTES_MAX_LINES

    def test_the_rows_are_the_line_slots_in_order(self):
        assert [key for _, key in NOTES_LINE_ROWS] == [
            f'notes_{i + 1}' for i in range(NOTES_MAX_LINES)]

    def test_the_rows_descend_and_do_not_collide(self):
        ys = [y for y, _ in NOTES_LINE_ROWS]
        assert ys == sorted(ys, reverse=True)
        for upper, lower in zip(ys, ys[1:]):
            # A 5.0 mm capital needs its own height between baselines.
            assert upper - lower >= NOTES_TEXT_SIZE_MM

    def test_the_bottom_line_clears_the_cell_floor(self):
        """Descenders included.

        Helvetica's descender is 0.212 em; a baseline any lower would
        put the tail of a 'p' through the divider at y=0 — which is a
        smaller version of exactly the bug being fixed. NOTES letters
        at a capital height, so the em is the converted one.
        """
        from kenforma.drawing.backend._styles import lettering_em_size

        assert min(y for y, _ in NOTES_LINE_ROWS) >= (
            0.212 * lettering_em_size(NOTES_TEXT_SIZE_MM))

    def test_a_full_line_stays_inside_the_cell(self):
        cell_right = TITLE_BLOCK_WIDTH_MM
        assert NOTES_TEXT_X_MM + NOTES_CELL_WIDTH_MM <= cell_right

    def test_every_shipped_note_fits_the_cell_when_measured(self):
        """The test that would have caught the original bug.

        Everywhere else here counts characters, because a deterministic
        count is what makes the three backends break a note in the same
        places. This one measures reportlab's advance for the DejaVu
        face the PDF backend registers. A line of unusually wide glyphs
        is wider than the character estimate, and the drawings the
        project actually ships are where that matters.

        Sweeping ``drawings/`` rather than naming the files: a drawing
        added tomorrow with a wide note is exactly the case this is here
        for. Text-only, so no OCC and no render — the note is read out of
        the .kendraw source.
        """
        import re

        from reportlab.pdfbase.pdfmetrics import stringWidth

        from kenforma.drawing.annotation._pdf_helpers import _FONT_NAME

        source_dir = Path(__file__).parent.parent / 'drawings'
        sources = sorted(
            path for path in source_dir.glob('*.kendraw')
            if not path.name.startswith('.'))
        assert sources, f'no .kendraw files in {source_dir}'

        # notes = '...' [ '...' ]* — the shipped drawings write the
        # value as adjacent string literals, so the pieces are joined
        # back together the way Python would.
        assignment = re.compile(r"notes\s*=\s*((?:(?:'[^']*'|\"[^\"]*\")\s*)+)")
        literal = re.compile(r"'([^']*)'|\"([^\"]*)\"")

        seen = 0
        for path in sources:
            text = path.read_text(encoding='utf-8')
            for match in assignment.finditer(text):
                note = ''.join(single or double
                               for single, double in literal.findall(
                                   match.group(1)))
                seen += 1
                from kenforma.drawing.backend._styles import lettering_em_size

                em = lettering_em_size(NOTES_TEXT_SIZE_MM)
                for line in wrap_notes(note):
                    assert _FONT_NAME.startswith('DejaVu'), _FONT_NAME
                    width = stringWidth(line, _FONT_NAME, em)
                    assert width <= NOTES_CELL_WIDTH_MM, (
                        f'{path.name}: the wrapped line {line!r} measures '
                        f'{width:.1f} mm against a {NOTES_CELL_WIDTH_MM} mm '
                        f'cell — it would be drawn past the cell border.')
        assert seen, 'no notes found in drawings/*.kendraw'


class TestNotesWrapParity:
    """All three backends, the same note, the same breaks.

    Not three implementations that agree — one wrap, consumed three
    times. This asserts the consumption, which is the part that could
    still drift.
    """

    #: Long enough to fill every row, so an empty-row difference cannot
    #: hide a real disagreement.
    NOTE = ('Aluminum 6061-T6, 0.25 in plate. Break all sharp edges. '
            'Finish 63 microinch. Datums A/B/C per part drawing.')

    def _drawing(self):
        return Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
            title='Test Sheet', drawing_number='T-001',
            author='A. Duggleby', date=date(2026, 9, 7),
            notes=self.NOTE))

    def test_the_note_needs_every_row(self):
        assert len(wrap_notes(self.NOTE)) == NOTES_MAX_LINES

    def test_svg_draws_the_wrapped_lines_at_the_row_heights(self, tmp_path):
        import re

        from kenforma.drawing.backend import get_backend

        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')

        # The template's notes group is translated to the caption row
        # and steps *down* by (row - y) in its flipped local frame, so
        # a rendered y offset of (top - row) is the row's baseline.
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        top = NOTES_CAPTION_Y_MM
        wanted = fmt(lettering_em_size(NOTES_TEXT_SIZE_MM))
        for row_y, key in NOTES_LINE_ROWS:
            line = wrap_notes(self.NOTE)[int(key[-1]) - 1]
            offset = top - row_y
            assert re.search(
                rf'<text x="0" y="{offset:g}" font-size="{re.escape(wanted)}">'
                rf'{re.escape(line)}</text>', text), (
                f'{key} missing from the SVG at y offset {offset:g}')

    def test_latex_draws_the_same_lines_at_the_same_heights(self, tmp_path):
        from kenforma.drawing.backend import get_backend

        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        for row_y, key in NOTES_LINE_ROWS:
            line = wrap_notes(self.NOTE)[int(key[-1]) - 1]
            assert f'at ({NOTES_TEXT_X_MM:g},{row_y:g}) {{{line}}};' in text, (
                f'{key} missing from the .tex at y={row_y:g}')

    def test_pdf_draws_the_same_lines_at_the_same_heights(self):
        from kenforma.drawing.backend import get_backend

        class _SpyCanvas:
            def __init__(self):
                self.strings = []

            def saveState(self): pass
            def restoreState(self): pass
            def translate(self, x, y): pass
            def setLineWidth(self, w): pass
            def setStrokeColorRGB(self, *a): pass
            def setFillColorRGB(self, *a): pass
            def setFont(self, *a): pass
            def rect(self, *a, **kw): pass
            def line(self, *a): pass

            def drawString(self, x, y, text):
                self.strings.append((round(x, 3), round(y, 3), text))

        drawing = self._drawing()
        backend = get_backend('pdf')
        backend._sheet_width_mm = drawing.sheet.width_mm
        backend._sheet_height_mm = drawing.sheet.height_mm
        spy = _SpyCanvas()
        backend._canvas = spy
        backend.render_title_block(drawing)

        for row_y, key in NOTES_LINE_ROWS:
            line = wrap_notes(self.NOTE)[int(key[-1]) - 1]
            assert (NOTES_TEXT_X_MM, row_y, line) in spy.strings, (
                f'{key} missing from the PDF at y={row_y:g}')

    def test_an_empty_row_draws_nothing_in_either_raster_backend(self,
                                                                tmp_path):
        """Parity holds for a short note too.

        A TikZ node with no text is not emitted, so the PDF backend must
        skip its empty rows as well — otherwise the two backends differ
        by an invisible string, and the next person to read the parity
        test has to work out that it does not matter.
        """
        from kenforma.drawing.backend import get_backend

        d = Drawing(sheet=Sheet.B(),
                    metadata=DrawingMetadata(notes='Short note.'))
        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(d, out)
        text = out.read_text(encoding='utf-8')
        for row_y, key in NOTES_LINE_ROWS[1:]:
            assert f'at ({NOTES_TEXT_X_MM:g},{row_y:g})' not in text


# ── The organisation name ─────────────────────────────────────────────────────
#
# `kenforma.toml` (PR #90) says the organisation is "found the way git
# finds .git: by walking up from the file being run", and that "two
# people working on the same repository stamp identical output". Neither
# was true for a drawing: `DrawingMetadata` resolves the name at
# construction, and a bare dataclass has nothing to walk up from but the
# working directory. Measured before the fix — one .kendraw, three
# directories, two different organisations on the sheet.

class TestTheOrganisationComesFromTheProject:

    ORG = 'Probe Aerospace'

    @staticmethod
    def _project(tmp_path, name):
        """A directory with its own ``kenforma.toml``."""
        project = tmp_path / 'proj'
        (project / 'drawings').mkdir(parents=True)
        (project / 'kenforma.toml').write_text(
            f'[organisation]\nname = "{name}"\n', encoding='utf-8')
        return project

    def _drawing_in(self, project):
        from kenforma.drawing import Drawing, Sheet

        drawing = Drawing(sheet=Sheet.B())
        drawing.source_path = project / 'drawings' / 'sheet.kendraw'
        return drawing

    def test_it_follows_the_drawing_not_the_working_directory(
            self, tmp_path, monkeypatch):
        """The bug, stated as the thing that was wrong.

        Three working directories, one drawing, one answer. Before the
        fix the first gave the configured name and the other two gave
        the ``<org name>`` placeholder — the same sheet, stamped two
        different ways depending on where the tool was invoked.
        """
        project = self._project(tmp_path, self.ORG)
        elsewhere = tmp_path / 'elsewhere'
        elsewhere.mkdir()

        seen = set()
        for cwd in (project, elsewhere, tmp_path):
            monkeypatch.chdir(cwd)
            seen.add(slots_for_drawing(self._drawing_in(project))['customer'])
        assert seen == {self.ORG}

    def test_an_author_who_named_a_customer_wins(self, tmp_path, monkeypatch):
        """The per-drawing override, and it beats the project by
        construction rather than by string comparison — an author who
        happens to type the project's own name is still an author."""
        from kenforma.drawing import Drawing, DrawingMetadata, Sheet

        project = self._project(tmp_path, self.ORG)
        monkeypatch.chdir(project)

        drawing = Drawing(sheet=Sheet.B(),
                          metadata=DrawingMetadata(customer='A Customer Ltd'))
        drawing.source_path = project / 'drawings' / 'sheet.kendraw'
        assert slots_for_drawing(drawing)['customer'] == 'A Customer Ltd'

    def test_the_override_is_recorded_as_an_override(self, tmp_path,
                                                     monkeypatch):
        from kenforma.drawing import DrawingMetadata

        monkeypatch.chdir(self._project(tmp_path, self.ORG))
        assert DrawingMetadata().customer_from_config is True
        assert DrawingMetadata(customer='X').customer_from_config is False

    def test_the_unset_default_still_reads_the_config(self, tmp_path,
                                                      monkeypatch):
        """What PR #90 wired, unchanged: a metadata built inside a
        project carries that project's name."""
        from kenforma.drawing import DrawingMetadata

        monkeypatch.chdir(self._project(tmp_path, self.ORG))
        assert DrawingMetadata().customer == self.ORG

    def test_a_drawing_that_knows_nothing_falls_back_to_the_directory(
            self, tmp_path, monkeypatch):
        """``source_path is None`` is not an error — it is every Drawing
        built in a test or a notebook, and the working directory is the
        only thing left to ask."""
        from kenforma.drawing import Drawing, Sheet

        monkeypatch.chdir(self._project(tmp_path, self.ORG))
        drawing = Drawing(sheet=Sheet.B())
        assert drawing.source_path is None
        assert slots_for_drawing(drawing)['customer'] == self.ORG

    def test_the_runner_tells_the_drawing_where_it_came_from(
            self, tmp_path, monkeypatch):
        """The drawing loads no part, so nothing else could have.

        Run from outside the project, which is the case that used to
        stamp the placeholder.
        """
        from kenforma.drawing._runner import draw_kendraw_file

        project = self._project(tmp_path, self.ORG)
        kendraw = project / 'drawings' / 'sheet.kendraw'
        kendraw.write_text(
            'from kenforma.drawing import Drawing, Sheet\n'
            'd = Drawing(sheet=Sheet.B())\n', encoding='utf-8')

        elsewhere = tmp_path / 'elsewhere'
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)

        out = tmp_path / 'sheet.svg'
        result = draw_kendraw_file(kendraw, out=out, backend='svg')
        assert result.success, result.errors
        assert result.drawing.source_path == kendraw.resolve()
        assert self.ORG in out.read_text(encoding='utf-8')

    @pytest.mark.occ
    def test_load_part_records_the_kendraw_that_called_it(self, tmp_path,
                                                          monkeypatch):
        """``load_part`` is handed ``__file__`` and is the first thing
        most .kendraw files do, so it is where the path usually arrives.

        Marked ``occ``: loading a part builds it.
        """
        pytest.importorskip('OCC.Core')

        from kenforma.drawing import Drawing, Sheet

        project = self._project(tmp_path, self.ORG)
        part_src = (Path(__file__).parent.parent / 'examples'
                    / 'bracket.kenforma')
        (project / 'bracket.kenforma').write_text(
            part_src.read_text(encoding='utf-8'), encoding='utf-8')
        kendraw = project / 'drawings' / 'sheet.kendraw'
        kendraw.touch()

        monkeypatch.chdir(tmp_path)
        drawing = Drawing(sheet=Sheet.B())
        drawing.load_part(str(kendraw), '../bracket.kenforma')

        assert drawing.source_path == kendraw.resolve()
        assert slots_for_drawing(drawing)['customer'] == self.ORG


# ── The revision field fits its cell ─────────────────────────────────────────

class TestTheRevisionFieldFitsItsCell:
    """The overflow that survived a phase and a half, pinned.

    ``DRAFT — GD&T NOT RELEASE-TYPESET`` was 32 characters, which with
    ``REV `` makes 36 against a cell that holds 34 — so the draft
    marking ran off the right edge of the sheet on every GD&T render
    through SVG, PDF or DXF from D5 until D6. It survived because two
    characters is not enough to look wrong in a thumbnail, and because
    until D6 item 5 wired the revision letter up there was nothing else
    in the field to crowd. It was found by reading a render at 3× and
    then measuring, and Andrew's answer was to shorten the wording.

    Measured with the DejaVu advance table at the placed em (the 3 mm
    floor on an ASME B sheet, above the 2.5 mm nominal). The right
    edge is :data:`REVISION_CELL_WIDTH_MM`, the inset of the 190 mm
    frame. DXF ``txt`` advance is not this width.
    """

    #: The longest revision level a sheet is plausibly at. Twenty legal
    #: single letters come before ``AA``, so a drawing that reaches a
    #: two-letter level has been revised twenty times.
    LONGEST_REVISION = 'AA'

    def _line(self, revision):
        """The whole field as the template renders it."""
        drawing = Drawing(sheet=Sheet.B())
        if revision != ORIGINAL_ISSUE:
            drawing.revise(revision, 'x')
        drawing.annotations.append(_gdt_frame())
        slots = slots_for_drawing(drawing, backend_name='pdf')
        return REVISION_FIELD_PREFIX + str(slots['revision'])

    def _ink_width(self, line):
        """DejaVu width at the placed em, mm."""
        from kenforma.drawing.layout.title_block import (
            title_block_letter_floor_mm,
            title_block_text_width_mm,
        )

        size = max(
            REVISION_TEXT_SIZE_MM,
            title_block_letter_floor_mm(Sheet.B(), 'revision'),
        )
        assert size == 3.0
        return title_block_text_width_mm(
            line, size, capital=False, bold=False)

    def test_the_marking_alone_fits(self):
        line = self._line(ORIGINAL_ISSUE)

        assert DRAFT_GDT_MARKING in line
        width = self._ink_width(line)
        assert width <= REVISION_CELL_WIDTH_MM, (
            f'{line!r} is {width:.2f} mm in a {REVISION_CELL_WIDTH_MM} mm '
            f'budget')

    def test_the_marking_and_the_longest_revision_fit_together(self):
        line = self._line(self.LONGEST_REVISION)

        assert self.LONGEST_REVISION in line
        assert DRAFT_GDT_MARKING in line
        width = self._ink_width(line)
        assert width <= REVISION_CELL_WIDTH_MM, (
            f'{line!r} is {width:.2f} mm in a {REVISION_CELL_WIDTH_MM} mm '
            f'budget. The 180 mm frame\'s 52 mm budget did not hold this '
            f'ink; the frame is 190 mm so this one does.')

    def test_the_letter_is_not_dropped_to_make_room(self):
        """The reason the marking was shortened rather than elided: a
        reader came to this field for the revision level."""
        assert self.LONGEST_REVISION in self._line(self.LONGEST_REVISION)

    def test_the_combined_form_carries_one_em_dash(self):
        """``A — DRAFT — GD&T NOT TYPESET`` reads as two separate
        remarks. The marking uses a colon so the separator can be the
        only dash."""
        assert self._line(self.LONGEST_REVISION).count('—') == 1

    def test_a_plain_revision_leaves_the_field_room_to_spare(self):
        drawing = Drawing(sheet=Sheet.B())
        drawing.revise('A', 'Initial release')

        line = REVISION_FIELD_PREFIX + str(
            slots_for_drawing(drawing, backend_name='pdf')['revision'])

        assert self._ink_width(line) < REVISION_CELL_WIDTH_MM / 2


# ── The rows the four backends share ──────────────────────────────────────────

class TestTheTemplateRowsAreTheSharedRows:
    """The comparison whose absence was the defect.

    Four backends draw this block. LaTeX, DXF and PDF loop over
    ``TITLE_BLOCK_LABELS``; PDF is still pinned against LaTeX by
    ``test_drawing_backend_latex.py``; the SVG template is a text
    file and is compared here. So the two
    readings drifted apart, and nobody could see it from inside either
    one: the template has put the revision line at y=36 — *below* the
    y=37 divider — since it was written (``b74e7c9``, Phase D2), and
    PDF introduced 37.5 at ``22b0d45`` (Phase D3). They disagreed by
    1.5 mm from that day until this test.

    The note's three rows were the exception and are the precedent:
    ``NOTES_LINE_ROWS`` is compared across backends by
    ``TestNotesWrapParity``, which is exactly why that cell was right.
    This does the same for every other row.

    Parsed rather than eyeballed. The template's text sits in groups
    that are translated to the cell top and then Y-flipped, so a row
    written ``y="4"`` inside ``translate(124, 46)`` has its baseline at
    46 − 4 = 42 in title-block-local mm.
    """

    #: ``<g transform="translate(x, top) scale(1, -1)">`` … ``</g>``
    _GROUP = re.compile(
        r'<g transform="translate\((-?[\d.]+), *(-?[\d.]+)\) '
        r'scale\(1, *-1\)">(.*?)</g>', re.DOTALL)
    _TEXT = re.compile(
        r'<text x="0" y="(-?[\d.]+)" font-size="([\d.]+)"[^>]*>')

    def _template_rows(self):
        """``{(x, baseline y, size mm)}`` read out of the shipped file."""
        from kenforma.drawing.sheet import DEFAULT_TITLE_BLOCK

        text = Path(DEFAULT_TITLE_BLOCK).read_text(encoding='utf-8')
        rows = set()
        for x, top, body in self._GROUP.findall(text):
            for y, size in self._TEXT.findall(body):
                rows.add((float(x), round(float(top) - float(y), 3),
                          float(size)))
        return rows

    def _table_rows(self):
        # Identifying fields store a capital height; the template writes
        # the em SVG ``font-size`` needs. Compare those, not the nominal.
        from kenforma.drawing.backend._styles import fmt

        return {(float(x), round(float(y), 3),
                 float(fmt(title_block_em_size(key, size, _literal))))
                for x, y, key, size, _bold, _literal in TITLE_BLOCK_LABELS}

    def test_the_template_was_actually_parsed(self):
        """So a regex that stops matching cannot pass this vacuously."""
        assert len(self._template_rows()) == len(TITLE_BLOCK_LABELS)

    def test_every_shared_row_is_in_the_template(self):
        missing = self._table_rows() - self._template_rows()

        assert not missing, (
            f'TITLE_BLOCK_LABELS rows the SVG template does not draw at the '
            f'same place: {sorted(missing)}. LaTeX and DXF read the table, '
            f'so the sheets would disagree.')

    def test_the_template_draws_no_row_the_table_does_not(self):
        extra = self._template_rows() - self._table_rows()

        assert not extra, (
            f'SVG template rows with no counterpart in TITLE_BLOCK_LABELS: '
            f'{sorted(extra)}')


class TestTheRevisionLineClearsTheDivider:
    """STATUS: the REV line was struck through by the divider below it.

    Measured on a 20 px/mm crop of ``bracket_gdt`` before anyone
    changed a number: struck through in SVG, and 0.5 mm clear in PDF,
    LaTeX and DXF — two readings of one row, 1.5 mm apart, neither
    chosen on purpose. Crops in ``docs/rev-divider-2026-09-08/``. Now
    one derived constant, ``REVISION_BASELINE_MM``, and these
    assertions on what it has to satisfy.

    Arithmetic rather than rendering, deliberately: the four backends
    agree structurally now (LaTeX and DXF loop the table, PDF reads the
    constant, the template is pinned by the class above), so the thing
    still worth asserting is the *rule*, not four copies of the answer.
    """

    #: Fraction of an em a sans descender reaches below the baseline.
    #: Only used to state the margin the clearance has over the worst
    #: glyph the field could ever hold; nothing here depends on the
    #: exact value.
    DESCENDER_EM = 0.21

    def test_the_divider_is_where_the_dividers_table_says(self):
        """The constant and the drawn rule are the same line."""
        horizontals = {p0[1] for p0, p1 in TITLE_BLOCK_DIVIDERS
                       if p0[1] == p1[1]}

        assert TITLE_BLOCK_TOP_ROW_DIVIDER_MM in horizontals

    def test_the_baseline_clears_the_divider(self):
        assert (REVISION_BASELINE_MM - TITLE_BLOCK_TOP_ROW_DIVIDER_MM
                >= REVISION_BASELINE_CLEARANCE_MM)

    def test_the_clearance_swallows_a_descender(self):
        """The field cannot produce one — a revision level is uppercase
        and the draft marking is a constant — but the clearance should
        not depend on that holding somewhere else."""
        assert (REVISION_BASELINE_CLEARANCE_MM
                > self.DESCENDER_EM * REVISION_TEXT_SIZE_MM)

    def test_the_shared_table_puts_the_revision_row_there(self):
        rows = [y for _x, y, key, *_ in TITLE_BLOCK_LABELS
                if key == 'revision']

        assert rows == [REVISION_BASELINE_MM]

    def test_the_svg_backend_draws_it_there(self, tmp_path):
        """One render, because the template is a text file and a typo in
        it is not a Python error."""
        from kenforma.drawing.backend import get_backend

        drawing = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
            title='Test Sheet', drawing_number='T-001'))
        drawing.revise('A', 'Initial release')
        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(drawing, out)

        # The template's group is translated to the cell's top row and
        # steps down from it, so the rendered y is (top - baseline).
        # Read the top out of the shared table rather than typing it.
        top = next(y for x, y, key, _size, _bold, literal in TITLE_BLOCK_LABELS
                   if x == 124 and literal == 'DRAWING NO.')
        offset = top - REVISION_BASELINE_MM
        assert re.search(
            rf'<text x="0" y="{offset:g}" font-size="3"[^>]*>REV A</text>',
            out.read_text(encoding='utf-8')), (
            f'the REV line is not at y offset {offset:g} in the rendered SVG')

    def test_the_pdf_backend_draws_it_there(self):
        from kenforma.drawing.backend import get_backend

        class _SpyCanvas:
            def __init__(self):
                self.strings = []

            def saveState(self): pass
            def restoreState(self): pass
            def translate(self, x, y): pass
            def scale(self, *a): pass
            def setLineWidth(self, w): pass
            def setStrokeColorRGB(self, *a): pass
            def setFillColorRGB(self, *a): pass
            def setFont(self, *a): pass
            def rect(self, *a, **k): pass
            def line(self, *a): pass

            def drawString(self, x, y, text):
                self.strings.append((round(x, 3), round(y, 3), text))

        drawing = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
            title='Test Sheet', drawing_number='T-001'))
        drawing.revise('A', 'Initial release')

        backend = get_backend('pdf')
        spy = _SpyCanvas()
        backend._canvas = spy
        backend._sheet_width_mm = drawing.sheet.width_mm
        backend._sheet_height_mm = drawing.sheet.height_mm
        backend.render_title_block(drawing)

        assert (124.0, REVISION_BASELINE_MM, 'REV A') in spy.strings, (
            f'PDF drew {[s for s in spy.strings if s[2].startswith("REV")]}')


class TestEveryRowStaysInsideItsCell:
    """The general rule the REV line broke, asserted for every row.

    A title-block row must not cross the rule below it, must not
    collide with the row above it, and must stay inside the block. The
    revision line broke the first of those in SVG and came within
    0.14 mm of breaking the second in the other three once it was
    lifted clear — which is what made this a re-pitch of the whole top
    row rather than a one-number fix.

    Metrics are **nominal, not measured**, on exactly the argument
    ``FCF_CHAR_WIDTH_FACTOR`` is written down for: four backends have
    four sets of real font metrics, and a layout that fitted by
    measurement would fit differently in each. These two fractions are
    conservative for the sans faces all four backends actually use.
    """

    #: Fractions of the lettering height that ink reaches above the
    #: baseline (capital height) and below it (descender depth).
    #: Identifying fields store a capital height, so their cap ink is
    #: the size itself and the descender is a fraction of the em.
    CAP_EM = 0.72
    DESCENDER_EM = 0.21

    #: Minimum ink-to-ink gap between two stacked rows, mm. Small,
    #: because the block is dense by design — the assertion that
    #: matters is that it is *positive*.
    MIN_GAP_MM = 0.5

    def _ink(self, y, size, key=None, literal=None):
        if title_block_size_is_capital_height(key, literal):
            from kenforma.drawing.backend._styles import lettering_em_size
            return (y - self.DESCENDER_EM * lettering_em_size(size),
                    y + size)
        return (y - self.DESCENDER_EM * size, y + self.CAP_EM * size)

    def _cells(self):
        """Rows grouped by column, top-down, as they are drawn."""
        cells = {}
        for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS:
            cells.setdefault(x, []).append(
                (y, size, key or literal, key, literal))
        return {x: sorted(rows, reverse=True) for x, rows in cells.items()}

    def _horizontal_rules(self):
        return sorted({p0[1] for p0, p1 in TITLE_BLOCK_DIVIDERS
                       if p0[1] == p1[1]} | {0.0, TITLE_BLOCK_HEIGHT_MM})

    def test_there_is_something_to_check(self):
        assert set(self._cells()) == {4, 64, 76, 94, 124}
        assert len(self._horizontal_rules()) == 5   # floor, 30, 56, 70, top

    def test_no_row_crosses_a_horizontal_rule(self):
        rules = self._horizontal_rules()
        crossings = []
        for x, rows in self._cells().items():
            for y, size, name, key, literal in rows:
                bottom, top = self._ink(y, size, key, literal)
                for rule in rules:
                    if bottom < rule < top:
                        crossings.append((x, name, y, rule))

        assert not crossings, (
            f'rows whose ink crosses a rule: {crossings}. This is the '
            f'strike-through defect; REVISION_BASELINE_CLEARANCE_MM and the '
            f'top row\'s pitch are what keep the revision line off y=37.')

    def test_stacked_rows_do_not_collide(self):
        collisions = []
        for x, rows in self._cells().items():
            for (upper_y, upper_size, upper, upper_key, upper_lit), (
                    lower_y, lower_size, lower, lower_key, lower_lit) in zip(
                        rows, rows[1:]):
                gap = (self._ink(upper_y, upper_size, upper_key, upper_lit)[0]
                       - self._ink(lower_y, lower_size, lower_key, lower_lit)[1])
                if gap < self.MIN_GAP_MM:
                    collisions.append((x, upper, lower, round(gap, 3)))

        assert not collisions, (
            f'stacked rows closer than {self.MIN_GAP_MM} mm of ink: '
            f'{collisions}')

    def test_sheet_letters_at_three_millimetre_capitals(self):
        """``SHEET n OF m`` is a 3.0 mm capital, and it stays in its cell.

        Baseline 37 mm, cap top 40 mm, size-value baseline 44 mm.
        The block is 190 × 92: the extra 10 mm is the revision
        floor's ink, see ``TITLE_BLOCK_WIDTH_MM``.
        """
        rows = [row for row in TITLE_BLOCK_LABELS if row[2] == 'sheet']
        assert rows == [(
            124.0, SHEET_FIELD_BASELINE_MM, 'sheet',
            SHEET_FIELD_CAPITAL_MM, False, None,
        )]
        assert SHEET_FIELD_CAPITAL_MM == 3.0
        assert title_block_size_is_capital_height('sheet')
        assert SHEET_FIELD_BASELINE_MM == 37.0
        assert SHEET_FIELD_BASELINE_MM + SHEET_FIELD_CAPITAL_MM == 40.0
        size_y = next(y for _x, y, key, *_rest in TITLE_BLOCK_LABELS
                      if key == 'sheet_size')
        assert size_y == 44.0
        y, size, key, literal = 37.0, 3.0, 'sheet', None
        bottom, top = self._ink(y, size, key, literal)
        assert top == 40.0
        assert bottom > TITLE_BLOCK_NOTES_DIVIDER_MM
        assert TITLE_BLOCK_WIDTH_MM == 190.0
        assert TITLE_BLOCK_HEIGHT_MM == 92.0


class TestReducedContinuationCellFit(TestEveryRowStaysInsideItsCell):
    """The same ink-in-cell rule, on the reduced continuation block.

    SIZE and SCALE are 5.0 mm capitals whose tops sit on the 14 mm
    band rule. See ``LEAD_Y14_1_READING``.
    """

    def _cells(self):
        cells = {}
        for x, y, key, size, _bold, literal in CONTINUATION_BLOCK_LABELS:
            cells.setdefault(x, []).append(
                (y, size, key or literal, key, literal))
        return {x: sorted(rows, reverse=True) for x, rows in cells.items()}

    def _horizontal_rules(self):
        rules = {p0[1] for p0, p1 in CONTINUATION_BLOCK_DIVIDERS
                 if p0[1] == p1[1]}
        return sorted(rules | {0.0, CONTINUATION_BLOCK_HEIGHT_MM})

    def test_there_is_something_to_check(self):
        assert set(self._cells()) == {4.0, 64.0, 76.0, 124.0}
        assert self._horizontal_rules() == [0.0, 14.0, 36.0]

    def test_size_and_scale_caption_tops_sit_on_the_14_mm_rule(self):
        """SIZE and SCALE caption tops sit on the 14 mm rule."""
        tops = []
        for _x, rows in self._cells().items():
            for y, size, _name, key, literal in rows:
                if literal in ('SIZE', 'SCALE'):
                    _bottom, top = self._ink(y, size, key, literal)
                    tops.append((literal, top))
        assert [name for name, _top in tops] == ['SIZE', 'SCALE']
        for name, top in tops:
            assert top == pytest.approx(14.0, abs=0.01), name


class TestTheLeadReadingIsOneConstant:
    def test_the_phrase_is_the_constant_and_nothing_else(self):
        phrase = (
            'per Lead reading of ASME Y14.1 / Y14.2, clause to be confirmed'
        )
        assert LEAD_Y14_1_READING == phrase
        repo = Path(__file__).resolve().parents[1]
        hits = []
        for root in (repo / 'kenforma' / 'drawing', repo / 'tests'):
            for path in root.rglob('*'):
                if path.suffix not in {'.py', '.template'}:
                    continue
                count = path.read_text(encoding='utf-8').count(phrase)
                if count:
                    hits.append((str(path.relative_to(repo)), count))
        assert hits == [
            ('kenforma/drawing/layout/title_block.py', 1),
            ('tests/test_drawing_title_block.py', 1),
        ]


class TestIdentifyingFieldsLetterAtFiveMillimetreCapitals:
    """Decision 8 / Y14.2: title, drawing number, customer at 5.0 mm.

    The size in the table is a capital height. SVG and LaTeX write the
    converted em; DXF writes the nominal into group 40. PDF is measured
    as ink, the same way ``test_drawing_lettering_height`` pins
    annotation lettering.
    """

    VALUE = {
        'title': 'HELIX TITLE',
        'drawing_number': 'HELIX-1',
        'customer': 'HELIX CO',
    }

    def _drawing(self):
        return Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title=self.VALUE['title'],
                drawing_number=self.VALUE['drawing_number'],
                author='test',
                date=date(2026, 9, 14),
                customer=self.VALUE['customer'],
            ),
        )

    def test_the_table_names_exactly_those_three_at_five(self):
        keyed = {key: size for _x, _y, key, size, _bold, _lit
                 in TITLE_BLOCK_LABELS if key is not None}
        for key in TITLE_BLOCK_IDENTIFYING_KEYS:
            assert keyed[key] == TITLE_BLOCK_IDENTIFYING_HEIGHT_MM
        assert TITLE_BLOCK_IDENTIFYING_KEYS == {
            'title', 'drawing_number', 'customer'}
        assert TITLE_BLOCK_IDENTIFYING_KEYS.isdisjoint(
            TITLE_BLOCK_SECONDARY_KEYS)

    def test_svg_writes_the_capital_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        wanted = fmt(lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        for value in self.VALUE.values():
            assert re.search(
                rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>'
                rf'{re.escape(value)}</text>',
                text), (
                f'{value!r} is not at font-size={wanted} in the SVG')

    def test_latex_writes_the_capital_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        wanted = fmt(lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        for value in self.VALUE.values():
            found = [m for line in text.splitlines() if value in line
                     for m in re.findall(r'\\fontsize\{([0-9.]+)mm\}', line)]
            assert wanted in found, (
                f'{value!r} letters at {found}, wanted {wanted}')

    def test_dxf_writes_five_into_group_40(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        from kenforma.drawing.backend import get_backend

        out = tmp_path / 'sheet.dxf'
        get_backend('dxf').render(self._drawing(), out)
        found = {t.dxf.text: t.dxf.height
                 for t in ezdxf.readfile(out).modelspace().query('TEXT')
                 if t.dxf.text in self.VALUE.values()}
        assert found, 'no identifying TEXT entities'
        for value, height in found.items():
            assert height == pytest.approx(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM), (
                f'{value!r} letters at {height} mm, wanted '
                f'{TITLE_BLOCK_IDENTIFYING_HEIGHT_MM}')

    def test_pdf_capitals_measure_five(self, tmp_path):
        """Rasterised ink of a flat-topped identifying field.

        Goes through ``render_title_block``, not a raw ``setFont``, so
        the conversion is what a sheet actually draws.
        """
        pdfium = pytest.importorskip('pypdfium2')
        pytest.importorskip('reportlab')
        import numpy as np

        from kenforma.drawing.annotation._pdf_helpers import pdf_draw_text
        from kenforma.drawing.backend.pdf import MM_TO_PT
        from reportlab.pdfgen.canvas import Canvas

        # Same measurement as test_drawing_lettering_height: one word,
        # the identifying conversion, crop the ink.
        from kenforma.drawing.backend._styles import lettering_em_size
        from kenforma.drawing.layout.title_block import (
            title_block_em_size,
        )

        path = tmp_path / 'cap.pdf'
        canvas = Canvas(str(path), pagesize=(80 * MM_TO_PT, 30 * MM_TO_PT))
        canvas.scale(MM_TO_PT, MM_TO_PT)
        em = title_block_em_size('drawing_number',
                                 TITLE_BLOCK_IDENTIFYING_HEIGHT_MM)
        assert em == pytest.approx(lettering_em_size(
            TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        pdf_draw_text(canvas, 5, 10, 'HELIX',
                      size=TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, anchor='start')
        canvas.showPage()
        canvas.save()

        page = pdfium.PdfDocument(str(path))[0]
        scale = 40
        grey = np.asarray(page.render(scale=scale).to_numpy())
        if grey.ndim == 3:
            grey = grey[..., :3].mean(axis=2)
        inked = np.where((grey < 40).any(axis=1))[0]
        assert inked.size, 'nothing was drawn'
        measured = (inked[-1] - inked[0] + 1) / (scale * MM_TO_PT)
        assert measured == pytest.approx(
            TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, rel=0.02)


class TestSecondaryValuesLetterAtFiveMillimetreCapitals:
    """The leftover #593 named: grow the block, put 5.0 mm on the
    secondary values. SCALE / PROJECTION captions moved to the
    title row with the leftover-caption subset; REV stays
    em-sized."""

    VALUE = {
        'author': 'HELIX DRAFTER',
        'date': date(2026, 9, 14),
        'scale': '1:1',
        'projection': 'Third Angle',
    }

    def _drawing(self):
        return Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='HELIX TITLE',
                drawing_number='HELIX-1',
                author=self.VALUE['author'],
                date=self.VALUE['date'],
            ),
        )

    def test_the_table_names_exactly_those_four_at_five(self):
        keyed = {key: size for _x, _y, key, size, _bold, _lit
                 in TITLE_BLOCK_LABELS if key is not None}
        assert TITLE_BLOCK_SECONDARY_KEYS == {
            'author', 'date', 'scale', 'projection'}
        for key in TITLE_BLOCK_SECONDARY_KEYS:
            assert keyed[key] == TITLE_BLOCK_IDENTIFYING_HEIGHT_MM
        from kenforma.drawing.layout.title_block import TITLE_BLOCK_CAGE_KEYS
        assert TITLE_BLOCK_FIVE_MM_KEYS == (
            TITLE_BLOCK_IDENTIFYING_KEYS
            | TITLE_BLOCK_SECONDARY_KEYS
            | TITLE_BLOCK_LEFTOVER_VALUE_KEYS
            | TITLE_BLOCK_CAGE_KEYS)

    def test_the_block_grew_six_millimetres(self):
        assert TITLE_BLOCK_SECONDARY_LIFT_MM == 6.0
        assert TITLE_BLOCK_HEIGHT_MM == (
            50.0 + TITLE_BLOCK_SECONDARY_LIFT_MM + TITLE_BLOCK_TOP_LIFT_MM
            + TITLE_BLOCK_NOTES_BAND_MM)
        assert TITLE_BLOCK_HEIGHT_MM == 92.0
        from kenforma.drawing.backend.svg import (
            TITLE_BLOCK_HEIGHT_MM as svg_height,
        )
        from kenforma.drawing.layout.auto import TITLE_BLOCK_H_MM
        assert svg_height == TITLE_BLOCK_HEIGHT_MM
        assert TITLE_BLOCK_H_MM == TITLE_BLOCK_HEIGHT_MM

    def _placed(self, drawing):
        from kenforma.drawing.layout.title_block import title_block_placed_runs

        return {
            run.text: run
            for run in title_block_placed_runs(drawing, backend_name='svg')
        }

    def test_svg_writes_the_placed_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt
        from kenforma.drawing.layout.title_block import (
            title_block_drawn_em,
            title_block_letter_floor_mm,
        )

        drawing = self._drawing()
        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(drawing, out)
        text = out.read_text(encoding='utf-8')
        placed = self._placed(drawing)
        floor = title_block_letter_floor_mm(drawing.sheet, 'author')
        for value in ('HELIX DRAFTER', '2026-09-14', '1:1', 'Third Angle'):
            run = placed[value]
            wanted = fmt(title_block_drawn_em(
                run.size_mm, capital=run.capital))
            assert re.search(
                rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>'
                rf'{re.escape(value)}</text>',
                text), (
                f'{value!r} is not at font-size={wanted} in the SVG')
            assert run.size_mm >= floor
            if value == 'HELIX DRAFTER':
                assert run.nominal_size_mm > run.size_mm
            else:
                assert run.size_mm == pytest.approx(
                    TITLE_BLOCK_IDENTIFYING_HEIGHT_MM)

    def test_latex_writes_the_placed_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt
        from kenforma.drawing.layout.title_block import title_block_drawn_em

        drawing = self._drawing()
        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(drawing, out)
        text = out.read_text(encoding='utf-8')
        placed = self._placed(drawing)
        for value in ('HELIX DRAFTER', '2026-09-14', '1:1', 'Third Angle'):
            run = placed[value]
            wanted = fmt(title_block_drawn_em(
                run.size_mm, capital=run.capital))
            found = [m for line in text.splitlines() if value in line
                     for m in re.findall(r'\\fontsize\{([0-9.]+)mm\}', line)]
            assert wanted in found, (
                f'{value!r} letters at {found}, wanted {wanted}')

    def test_dxf_writes_the_placed_capital_into_group_40(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        from kenforma.drawing.backend import get_backend

        drawing = self._drawing()
        out = tmp_path / 'sheet.dxf'
        get_backend('dxf').render(drawing, out)
        placed = self._placed(drawing)
        wanted = {'HELIX DRAFTER', '2026-09-14', '1:1', 'Third Angle'}
        found = {t.dxf.text: t.dxf.height
                 for t in ezdxf.readfile(out).modelspace().query('TEXT')
                 if t.dxf.text in wanted}
        assert found.keys() == wanted
        for value, height in found.items():
            assert height == pytest.approx(placed[value].size_mm), (
                f'{value!r} letters at {height} mm, placed '
                f'{placed[value].size_mm}')


class TestLeftoverCaptionsLetterAtFiveMillimetreCapitals:
    """The leftover-caption subset that packs at 5.0 mm: CUSTOMER,
    TITLE, DRAWN, DATE, SHEET SIZE, plus SCALE / PROJECTION after
    the title-row move, plus DRAWING NO. after the top-row lift,
    plus NOTES after the leftover-4 band, plus CAGE CODE in the
    identification row."""

    CAPTIONS = ('CUSTOMER', 'TITLE', 'DRAWN', 'DATE', 'SHEET SIZE',
                'SCALE', 'PROJECTION', 'DRAWING NO.', 'NOTES', 'CAGE CODE')

    def _drawing(self):
        return Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='HELIX TITLE',
                drawing_number='HELIX-1',
                author='HELIX DRAFTER',
                date=date(2026, 9, 14),
                customer='HELIX CO',
            ),
        )

    def test_the_table_names_exactly_those_eight_at_five(self):
        captions = {literal: size for _x, _y, key, size, _bold, literal
                    in TITLE_BLOCK_LABELS if key is None}
        assert TITLE_BLOCK_CAPTION_KEYS == set(self.CAPTIONS)
        for name in self.CAPTIONS:
            assert captions[name] == TITLE_BLOCK_IDENTIFYING_HEIGHT_MM
        leftover_captions = set(captions) - TITLE_BLOCK_CAPTION_KEYS
        assert leftover_captions == set()
        assert TITLE_BLOCK_CAPTION_KEYS.isdisjoint(
            TITLE_BLOCK_IDENTIFYING_KEYS
            | TITLE_BLOCK_SECONDARY_KEYS
            | TITLE_BLOCK_LEFTOVER_VALUE_KEYS)
        from kenforma.drawing.layout.title_block import TITLE_BLOCK_CAGE_KEYS
        assert TITLE_BLOCK_FIVE_MM_KEYS == (
            TITLE_BLOCK_IDENTIFYING_KEYS
            | TITLE_BLOCK_SECONDARY_KEYS
            | TITLE_BLOCK_LEFTOVER_VALUE_KEYS
            | TITLE_BLOCK_CAGE_KEYS)
        assert TITLE_BLOCK_HEIGHT_MM == 92.0

    def test_scale_and_projection_sit_in_the_title_row(self):
        """Four 5.0 mm rows cannot pack in the 26 mm cell, so these
        two share TITLE's pitch rather than DRAWN / DATE's."""
        rows = {(literal or key): (x, y)
                for x, y, key, _size, _bold, literal in TITLE_BLOCK_LABELS}
        assert rows['TITLE'][1] == rows['SCALE'][1] == rows['PROJECTION'][1]
        assert rows['title'][1] == rows['scale'][1] == rows['projection'][1]
        assert rows['SCALE'] == (
            TITLE_BLOCK_SCALE_COL_MM + 4.0, 35.0 + TITLE_BLOCK_NOTES_BAND_MM)
        assert rows['PROJECTION'] == (124.0, 35.0 + TITLE_BLOCK_NOTES_BAND_MM)
        assert rows['DRAWN'][1] == rows['DATE'][1] == (
            21.0 + TITLE_BLOCK_NOTES_BAND_MM)

    def test_the_title_row_cells_hold_the_longest_strings(self):
        """SCALE and PROJECTION, measured with DejaVu ink.

        The right edge is the inset of the 190 mm frame, not 180 mm
        and not ``len * em * 0.6``.
        """
        from kenforma.drawing.layout.title_block import (
            title_block_ink_right,
            title_block_text_width_mm,
        )

        def width(text):
            return title_block_text_width_mm(
                text, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM,
                capital=True, bold=False)

        scale_limit = title_block_ink_right(120.0) - (
            TITLE_BLOCK_SCALE_COL_MM + 4.0)
        assert width('SCALE') <= scale_limit
        projection_limit = title_block_ink_right(TITLE_BLOCK_WIDTH_MM) - 124.0
        assert width('PROJECTION') <= projection_limit
        assert width('Third Angle') <= projection_limit

    def _placed(self, drawing):
        from kenforma.drawing.layout.title_block import title_block_placed_runs

        return {
            run.text: run
            for run in title_block_placed_runs(drawing, backend_name='svg')
        }

    def test_svg_writes_the_placed_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt
        from kenforma.drawing.layout.title_block import (
            title_block_drawn_em,
            title_block_letter_floor_mm,
        )

        drawing = self._drawing()
        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(drawing, out)
        text = out.read_text(encoding='utf-8')
        placed = self._placed(drawing)
        floor = title_block_letter_floor_mm(drawing.sheet, None)
        for caption in self.CAPTIONS:
            run = placed[caption]
            wanted = fmt(title_block_drawn_em(
                run.size_mm, capital=run.capital))
            assert re.search(
                rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>'
                rf'{re.escape(caption)}</text>',
                text), (
                f'{caption!r} is not at font-size={wanted} in the SVG')
            assert run.size_mm >= floor
            if caption == 'CAGE CODE':
                assert run.nominal_size_mm > run.size_mm
            else:
                assert run.size_mm == pytest.approx(
                    TITLE_BLOCK_IDENTIFYING_HEIGHT_MM)

    def test_latex_writes_the_placed_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt
        from kenforma.drawing.layout.title_block import title_block_drawn_em

        drawing = self._drawing()
        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(drawing, out)
        text = out.read_text(encoding='utf-8')
        placed = self._placed(drawing)
        for caption in self.CAPTIONS:
            run = placed[caption]
            wanted = fmt(title_block_drawn_em(
                run.size_mm, capital=run.capital))
            # Node body, not a substring — TITLE is also in HELIX TITLE.
            found = [m for line in text.splitlines()
                     if f'{{{caption}}}' in line
                     for m in re.findall(r'\\fontsize\{([0-9.]+)mm\}', line)]
            assert wanted in found, (
                f'{caption!r} letters at {found}, wanted {wanted}')

    def test_dxf_writes_the_placed_capital_into_group_40(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        from kenforma.drawing.backend import get_backend

        drawing = self._drawing()
        out = tmp_path / 'sheet.dxf'
        get_backend('dxf').render(drawing, out)
        placed = self._placed(drawing)
        wanted = set(self.CAPTIONS)
        found = {t.dxf.text: t.dxf.height
                 for t in ezdxf.readfile(out).modelspace().query('TEXT')
                 if t.dxf.text in wanted}
        assert found.keys() == wanted
        for value, height in found.items():
            assert height == pytest.approx(placed[value].size_mm), (
                f'{value!r} letters at {height} mm, placed '
                f'{placed[value].size_mm}')


class TestLeftover7DrawingNoAndSheetSizeLetterAtFive:
    """Leftover 7: DRAWING NO. and sheet_size at 5.0 mm capitals.

    The 16 mm top cell could not hold DRAWING NO. + drawing_number
    + REV at a 5.0 mm pitch, so the frame grew 56 → 62 mm on the
    top only. Leftover 4 then added a 30 mm NOTES band underneath;
    the 22 mm top cell and the 26 mm DRAWN / DATE / SHEET SIZE
    cell keep that pitch. DRAWING NO. shares CUSTOMER's pitch;
    sheet_size shares the DRAWN / DATE value pitch. REV stays
    em-sized so the 34-character wrap still holds the draft
    marking. No field was dropped.
    """

    def _drawing(self):
        return Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='HELIX TITLE',
                drawing_number='HELIX-1',
                author='HELIX DRAFTER',
                date=date(2026, 9, 14),
                customer='HELIX CO',
            ),
        )

    def test_the_top_row_grew_six_millimetres(self):
        assert TITLE_BLOCK_TOP_LIFT_MM == 6.0
        assert (TITLE_BLOCK_HEIGHT_MM - TITLE_BLOCK_TOP_ROW_DIVIDER_MM
                == 22.0)
        # Title row and DRAWN cell keep the #614 / #629 pitch; leftover
        # 4 sits underneath as its own band.
        from kenforma.drawing.layout.title_block import (
            TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM,
        )
        assert TITLE_BLOCK_TOP_ROW_DIVIDER_MM == (
            40.0 + TITLE_BLOCK_NOTES_BAND_MM)
        assert TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM == (
            26.0 + TITLE_BLOCK_NOTES_BAND_MM)

    def test_drawing_no_shares_the_customer_pitch(self):
        rows = {(literal or key): (x, y, size)
                for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS}
        assert rows['DRAWING NO.'][1] == rows['CUSTOMER'][1] == (
            51.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM)
        assert rows['drawing_number'][1] == rows['customer'][1] == (
            44.0 + TITLE_BLOCK_TOP_LIFT_MM + TITLE_BLOCK_NOTES_BAND_MM)
        assert rows['DRAWING NO.'][2] == TITLE_BLOCK_IDENTIFYING_HEIGHT_MM
        rev = next((y, size) for _x, y, key, size, _bold, _lit
                   in TITLE_BLOCK_LABELS if key == 'revision')
        assert rev == (REVISION_BASELINE_MM, 2.5)

    def test_sheet_size_shares_the_drawn_value_pitch(self):
        rows = {(literal or key): (x, y, size)
                for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS}
        assert rows['sheet_size'][1] == rows['author'][1] == (
            14.0 + TITLE_BLOCK_NOTES_BAND_MM)
        assert rows['sheet_size'][2] == TITLE_BLOCK_IDENTIFYING_HEIGHT_MM
        assert 'sheet_size' in TITLE_BLOCK_LEFTOVER_VALUE_KEYS
        assert 'sheet_size' in TITLE_BLOCK_FIVE_MM_KEYS

    def test_drawing_no_caption_fits_the_cell(self):
        """'DRAWING NO.' and the longest size string fit the inset."""
        from kenforma.drawing.layout.title_block import (
            title_block_ink_right,
            title_block_text_width_mm,
        )

        budget = title_block_ink_right(TITLE_BLOCK_WIDTH_MM) - 124.0
        for text in ('DRAWING NO.', '1189×841 mm'):
            width = title_block_text_width_mm(
                text, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM,
                capital=True, bold=False)
            assert width <= budget, (text, width, budget)

    def test_svg_writes_the_capital_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        wanted = fmt(lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        assert re.search(
            rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>'
            rf'DRAWING NO\.</text>',
            text), (
            f'DRAWING NO. is not at font-size={wanted} in the SVG')
        assert re.search(
            rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>B</text>',
            text), (
            f'sheet_size is not at font-size={wanted} in the SVG')

    def test_latex_writes_the_capital_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        wanted = fmt(lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        for caption in ('DRAWING NO.', 'B'):
            found = [m for line in text.splitlines()
                     if f'{{{caption}}}' in line
                     for m in re.findall(r'\\fontsize\{([0-9.]+)mm\}', line)]
            assert wanted in found, (
                f'{caption!r} letters at {found}, wanted {wanted}')

    def test_dxf_writes_five_into_group_40(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        from kenforma.drawing.backend import get_backend

        out = tmp_path / 'sheet.dxf'
        get_backend('dxf').render(self._drawing(), out)
        wanted = {'DRAWING NO.', 'B'}
        found = {t.dxf.text: t.dxf.height
                 for t in ezdxf.readfile(out).modelspace().query('TEXT')
                 if t.dxf.text in wanted}
        assert found.keys() == wanted
        for value, height in found.items():
            assert height == pytest.approx(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM), (
                f'{value!r} letters at {height} mm, wanted '
                f'{TITLE_BLOCK_IDENTIFYING_HEIGHT_MM}')


class TestLeftover4NotesBandLetterAtFive:
    """Leftover 4: NOTES + notes_1..3 at 5.0 mm capitals.

    Four 5.0 mm rows cannot share the 26 mm SHEET SIZE column, and
    52 mm at 5.0 mm capitals cannot hold 34 characters. The frame
    grows 62 → 92 mm on the bottom only: a 30 mm full-width band
    under the #614 / #629 cell. NOTES shares TITLE's 7 mm
    caption/value pitch; the wrap is counted at the capital em so
    the 34-character floor still holds. REV stays em-sized in the
    52 mm DRAWING NO. column. No field was dropped.
    """

    def _drawing(self):
        return Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='HELIX TITLE',
                drawing_number='HELIX-1',
                author='HELIX DRAFTER',
                date=date(2026, 9, 14),
                customer='HELIX CO',
                notes='Aluminum 6061-T6, 0.25 in plate.',
            ),
        )

    def test_the_notes_band_is_thirty_millimetres(self):
        assert TITLE_BLOCK_NOTES_BAND_MM == 30.0
        assert TITLE_BLOCK_NOTES_DIVIDER_MM == 30.0
        assert TITLE_BLOCK_HEIGHT_MM == 92.0
        from kenforma.drawing.layout.title_block import (
            TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM,
        )
        assert TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM == 56.0
        assert TITLE_BLOCK_TOP_ROW_DIVIDER_MM == 70.0
        # Existing cells keep the leftover-7 pitch.
        assert (TITLE_BLOCK_HEIGHT_MM - TITLE_BLOCK_TOP_ROW_DIVIDER_MM
                == 22.0)
        assert (TITLE_BLOCK_TOP_ROW_DIVIDER_MM
                - TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM == 14.0)
        assert (TITLE_BLOCK_BOTTOM_ROW_DIVIDER_MM
                - TITLE_BLOCK_NOTES_DIVIDER_MM == 26.0)

    def test_notes_sits_in_the_full_width_band(self):
        rows = {(literal or key): (x, y, size)
                for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS}
        assert rows['NOTES'] == (
            NOTES_TEXT_X_MM, NOTES_CAPTION_Y_MM,
            TITLE_BLOCK_IDENTIFYING_HEIGHT_MM)
        assert [rows[key] for key in ('notes_1', 'notes_2', 'notes_3')] == [
            (NOTES_TEXT_X_MM, y, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM)
            for y, _ in NOTES_LINE_ROWS]
        assert TITLE_BLOCK_NOTES_KEYS == {'notes_1', 'notes_2', 'notes_3'}
        assert TITLE_BLOCK_NOTES_KEYS <= TITLE_BLOCK_LEFTOVER_VALUE_KEYS
        assert TITLE_BLOCK_NOTES_KEYS <= TITLE_BLOCK_FIVE_MM_KEYS
        assert 'NOTES' in TITLE_BLOCK_CAPTION_KEYS

    def test_the_wide_band_holds_thirty_four_characters(self):
        """Thirty-four capitals fit the wide band and not a 52 mm column.

        Width is the DejaVu advance of ``N``, not ``em * 0.6``.
        """
        from kenforma.drawing.layout.title_block import (
            title_block_text_width_mm,
        )

        assert NOTES_CELL_WIDTH_MM == (
            TITLE_BLOCK_WIDTH_MM - NOTES_TEXT_X_MM - 4.0)
        assert NOTES_CELL_WIDTH_MM == 182.0
        assert NOTES_CHARS_PER_LINE >= 34
        width = title_block_text_width_mm(
            'N' * 34, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM,
            capital=True, bold=False)
        assert width <= NOTES_CELL_WIDTH_MM
        assert width > 52.0

    def test_svg_writes_the_capital_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        out = tmp_path / 'sheet.svg'
        get_backend('svg').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        wanted = fmt(lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        assert re.search(
            rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>'
            rf'NOTES</text>',
            text), (
            f'NOTES is not at font-size={wanted} in the SVG')
        assert re.search(
            rf'<text[^>]*font-size="{re.escape(wanted)}"[^>]*>'
            rf'Aluminum 6061-T6, 0.25 in plate\.</text>',
            text), (
            f'notes_1 is not at font-size={wanted} in the SVG')

    def test_latex_writes_the_capital_em(self, tmp_path):
        from kenforma.drawing.backend import get_backend
        from kenforma.drawing.backend._styles import fmt, lettering_em_size

        out = tmp_path / 'sheet.tex'
        get_backend('latex').render(self._drawing(), out)
        text = out.read_text(encoding='utf-8')
        wanted = fmt(lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM))
        for caption in ('NOTES', 'Aluminum 6061-T6, 0.25 in plate.'):
            found = [m for line in text.splitlines()
                     if f'{{{caption}}}' in line
                     for m in re.findall(r'\\fontsize\{([0-9.]+)mm\}', line)]
            assert wanted in found, (
                f'{caption!r} letters at {found}, wanted {wanted}')

    def test_dxf_writes_five_into_group_40(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        from kenforma.drawing.backend import get_backend

        out = tmp_path / 'sheet.dxf'
        get_backend('dxf').render(self._drawing(), out)
        wanted = {'NOTES', 'Aluminum 6061-T6, 0.25 in plate.'}
        found = {t.dxf.text: t.dxf.height
                 for t in ezdxf.readfile(out).modelspace().query('TEXT')
                 if t.dxf.text in wanted}
        assert found.keys() == wanted
        for value, height in found.items():
            assert height == pytest.approx(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM), (
                f'{value!r} letters at {height} mm, wanted '
                f'{TITLE_BLOCK_IDENTIFYING_HEIGHT_MM}')


class TestFiveMillimetreCapitalsOnTheOtherRowsStillCollide:
    """The leftover rows, measured, so a later PR cannot guess.

    #432 named 11 of 21 at the old pitch. Identifying fields shipped
    at 5.0 mm in #593. Growing the block 50 → 56 mm cleared the four
    secondary values (author, date, scale, projection). The leftover
    captions that pack at 56 mm (CUSTOMER, TITLE, DRAWN, DATE,
    SHEET SIZE) lettered at 5.0 mm in #619. SCALE / PROJECTION
    moved into the title row so those captions pack too. Leftover
    7 grew the top 56 → 62 mm so DRAWING NO. and sheet_size letter
    at 5.0 mm and REV's hypothetical 5.0 mm pitch clears the
    drawing-number. Leftover 4 grew the bottom 62 → 92 mm so NOTES
    and the three note lines letter at 5.0 mm in a full-width band.
    The leftover rows are measured against every neighbour at
    5.0 mm, including the ones that already ship there, so
    converting a value cannot hide its caption. That names 0
    collisions. REV stays em-sized so the 34-character cell still
    holds the draft marking. ``sheet`` letters at 3.0 mm capital
    and is no longer in this leftover set. No field was dropped.
    """

    #: Em-sized rows. REV stays em-sized so the 34-character cell
    #: still holds the draft marking. ``sheet`` (``SHEET n OF m``)
    #: letters at 3.0 mm capital, which fits the 52 mm column, so
    #: it is not waiting on a taller block. The full block does
    #: not grow for either row.
    LEFTOVER_EM = (
        'revision',
    )

    #: Named so a silent layout change cannot hide a new collision
    #: by shrinking the count. Empty after leftover 4.
    REMAINING = ()

    CAP_EM = TestEveryRowStaysInsideItsCell.CAP_EM
    DESCENDER_EM = TestEveryRowStaysInsideItsCell.DESCENDER_EM
    MIN_GAP_MM = TestEveryRowStaysInsideItsCell.MIN_GAP_MM

    #: The rows that do not yet letter at 5.0 mm capitals. REV
    #: stays em-sized. Neighbours that already ship at 5.0 mm
    #: still count as 5.0 mm siblings, so converting a value cannot
    #: hide its leftover caption.
    def _leftover_rows(self):
        return [(x, y, key, size, key or literal)
                for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS
                if not title_block_size_is_capital_height(key, literal)]

    def _column_rows(self):
        cells = {}
        for x, y, key, size, _bold, literal in TITLE_BLOCK_LABELS:
            cells.setdefault(x, []).append((y, key or literal))
        return {x: sorted(rows, reverse=True) for x, rows in cells.items()}

    def _ink_at_five(self, y):
        from kenforma.drawing.backend._styles import lettering_em_size
        size = TITLE_BLOCK_IDENTIFYING_HEIGHT_MM
        return (y - self.DESCENDER_EM * lettering_em_size(size), y + size)

    def _rules(self):
        return sorted({p0[1] for p0, p1 in TITLE_BLOCK_DIVIDERS
                       if p0[1] == p1[1]} | {0.0, TITLE_BLOCK_HEIGHT_MM})

    def test_no_named_rows_still_collide_at_five(self):
        """Re-measured after leftover 4 grew the NOTES band. A
        change that silently re-introduces a collision, or that
        converts REV without keeping the 34-character wrap, would
        hide the leftover."""
        rules = self._rules()
        cells = self._column_rows()

        colliding = []
        leftover_names = {name for *_rest, name in self._leftover_rows()}
        for x, y, key, size, name in self._leftover_rows():
            bottom, top = self._ink_at_five(y)
            for rule in rules:
                if bottom < rule < top:
                    colliding.append(name)
                    break
            else:
                siblings = cells[x]
                idx = [n for _, n in siblings].index(name)
                if idx > 0:
                    upper_y, _ = siblings[idx - 1]
                    gap = self._ink_at_five(upper_y)[0] - top
                    if gap < self.MIN_GAP_MM:
                        colliding.append(name)
                if idx + 1 < len(siblings):
                    lower_y, _ = siblings[idx + 1]
                    gap = bottom - self._ink_at_five(lower_y)[1]
                    if gap < self.MIN_GAP_MM:
                        colliding.append(name)

        # Unique names: a row can fail both a rule and a neighbour.
        colliding = list(dict.fromkeys(colliding))
        assert leftover_names == set(self.LEFTOVER_EM), (
            'a leftover row was added or renamed without updating '
            f'LEFTOVER_EM: {sorted(leftover_names)}')
        assert colliding == list(self.REMAINING), (
            f'remaining 5.0 mm collisions moved: {colliding}')
        assert 'revision' in leftover_names
        assert 'revision' not in colliding
        assert 'sheet' not in leftover_names

    def test_the_revision_em_fits_and_a_capital_does_not(self):
        """The row stores an em. The AA draft marking fits at the
        3 mm floor in the 190 mm frame and does not fit as a 5 mm
        capital. NOTES still holds 34 characters in the wide band."""
        from kenforma.drawing.layout.title_block import (
            title_block_text_width_mm,
        )

        drawing = Drawing(sheet=Sheet.B())
        drawing.revise('AA', 'x')
        drawing.annotations.append(_gdt_frame())
        line = REVISION_FIELD_PREFIX + str(
            slots_for_drawing(drawing, backend_name='pdf')['revision'])
        em_width = title_block_text_width_mm(
            line, 3.0, capital=False, bold=False)
        capital_width = title_block_text_width_mm(
            line, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM, capital=True, bold=False)
        assert em_width <= REVISION_CELL_WIDTH_MM
        assert capital_width > REVISION_CELL_WIDTH_MM
        assert NOTES_CHARS_PER_LINE >= 34


_CAGE = '9KEN1'

#: Caption text, then the value element that follows it in the template.
_CAGE_CELL = re.compile(
    r'<text[^>]*>CAGE CODE</text>\s*<text[^>]*>([^<]*)</text>'
)


def _cage_cell_values(svg: str) -> list:
    return _CAGE_CELL.findall(svg)


def _pdf_page_texts(path: Path) -> list:
    """Decoded page content streams, in file order.

    reportlab writes each page as ASCII85 then Flate. An uncompressed
    file is returned as one string so a one-page render still asserts.
    """
    import base64
    import zlib

    data = Path(path).read_bytes()
    pattern = re.compile(
        br'/Filter\s*\[\s*/ASCII85Decode\s*/FlateDecode\s*\]'
        br'\s*/Length\s+(\d+)\s*>>\s*stream\r?\n'
    )
    pages = []
    for match in pattern.finditer(data):
        raw = data[match.end():match.end() + int(match.group(1))]
        inflated = zlib.decompress(base64.a85decode(raw, adobe=True))
        pages.append(inflated.decode('latin-1'))
    if pages:
        return pages
    return [data.decode('latin-1', errors='replace')]


class TestCageCode:
    """Backlog 11b-6. An optional CAGE code in both Y14.1 blocks.

    The cell sits in the identification row, immediately left of
    DRAWING NO. Sheet 1 and the reduced continuation block share it.
    Unset prints the label and an empty value — never the characters
    ``None``. Adding the cell does not move the rows that were
    already there. The frame width is ``TITLE_BLOCK_WIDTH_MM``.
    """

    def _sheet(self, cage=_CAGE):
        return Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='Bracket',
                drawing_number='VAS-0001',
                author='A. Duggleby',
                date=date(2026, 9, 24),
                cage=cage,
            ),
        )

    def test_the_field_is_optional(self):
        bare = DrawingMetadata()
        assert bare.cage is None
        # A blank string is the same as omitting it.
        assert slots_for_drawing(self._sheet(cage=''))['cage'] is None
        assert slots_for_drawing(self._sheet(cage='   '))['cage'] is None
        assert slots_for_drawing(self._sheet())['cage'] == _CAGE

    def test_the_cell_does_not_move_the_block(self):
        from kenforma.drawing.layout.title_block import (
            TITLE_BLOCK_CAGE_COL_MM,
            title_block_ink_right,
            title_block_text_width_mm,
        )

        rows = {(literal or key): (x, y)
                for x, y, key, _size, _bold, literal in TITLE_BLOCK_LABELS}
        assert TITLE_BLOCK_CAGE_COL_MM == 72.0
        assert rows['CAGE CODE'] == (76.0, rows['CUSTOMER'][1])
        assert rows['cage'] == (76.0, rows['customer'][1])
        assert rows['CUSTOMER'][0] == 4
        assert rows['DRAWING NO.'][0] == 124
        assert rows['NOTES'][0] == 4
        assert TITLE_BLOCK_HEIGHT_MM == 92.0
        assert CONTINUATION_BLOCK_HEIGHT_MM == 36.0
        cont = {(literal or key): (x, y)
                for x, y, key, _size, _bold, literal
                in CONTINUATION_BLOCK_LABELS}
        assert cont['CAGE CODE'][0] == 76.0
        assert cont['CAGE CODE'][1] == cont['DRAWING NO.'][1]
        assert cont['cage'][1] == cont['drawing_number'][1]
        assert cont['DRAWING NO.'][0] == 4.0
        assert cont['SIZE'][0] == 4.0

        def ink(text, *, bold):
            return title_block_text_width_mm(
                text, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM,
                capital=True, bold=bold)

        # Caption starts at x=76. At the nominal capital it crosses the
        # inset, which is why the placed caption shrinks.
        cage_budget = title_block_ink_right(120.0) - 76.0
        assert ink('CAGE CODE', bold=False) > cage_budget
        assert ink(_CAGE, bold=True) <= cage_budget
        # Continuation drawing number: x=4, inset of the CAGE rule.
        assert ink('DRAWING NO.', bold=False) <= (
            title_block_ink_right(TITLE_BLOCK_CAGE_COL_MM) - 4.0)
        from kenforma.drawing.layout.title_block import (
            CONTINUATION_DRAWING_NUMBER_CELL_WIDTH_MM,
            DRAWING_NUMBER_CELL_WIDTH_MM,
        )
        # Continuation (x=4 to the CAGE rule) stays wider than sheet 1
        # (x=124 to the block edge), so a number that fits sheet 1
        # fits the reduced block.
        assert DRAWING_NUMBER_CELL_WIDTH_MM == 66.0
        assert CONTINUATION_DRAWING_NUMBER_CELL_WIDTH_MM == 68.0
        assert (CONTINUATION_DRAWING_NUMBER_CELL_WIDTH_MM
                > DRAWING_NUMBER_CELL_WIDTH_MM)

    def test_sheet_one_and_the_continuation_print_the_code(self, tmp_path):
        from kenforma.drawing.backend import get_backend

        drawing = self._sheet()
        second = drawing.add_sheet(continuation_block=True)
        svg = get_backend('svg')
        sheet1 = svg.render(drawing, tmp_path / 'sh1.svg').read_text(encoding='utf-8')
        sheet2 = svg.render(second, tmp_path / 'sh2.svg').read_text(encoding='utf-8')
        assert _cage_cell_values(sheet1) == [_CAGE]
        assert _cage_cell_values(sheet2) == [_CAGE]
        assert 'height="92"' in sheet1
        assert 'height="36"' in sheet2
        assert slots_for_drawing(second)['cage'] == _CAGE

    def test_an_unset_code_leaves_the_labelled_cell_blank(self, tmp_path):
        from kenforma.drawing.backend import get_backend

        drawing = self._sheet(cage=None)
        second = drawing.add_sheet(continuation_block=True)
        svg = get_backend('svg')
        for face, name in ((drawing, 'sh1.svg'), (second, 'sh2.svg')):
            text = svg.render(face, tmp_path / name).read_text(encoding='utf-8')
            assert _cage_cell_values(text) == ['']
            assert 'CAGE CODE' in text
            assert 'None' not in text
            assert _CAGE not in text

    def test_pdf_and_latex_print_the_code_on_both_blocks(self, tmp_path):
        pytest.importorskip('reportlab')
        from kenforma.drawing.backend import get_backend

        drawing = self._sheet()
        second = drawing.add_sheet(continuation_block=True)
        pdf = get_backend('pdf')
        latex = get_backend('latex')
        for face, name in ((drawing, 'sh1'), (second, 'sh2')):
            pdf_path = pdf.render(face, tmp_path / f'{name}.pdf')
            pages = _pdf_page_texts(pdf_path)
            assert len(pages) == 1
            assert 'CAGE CODE' in pages[0]
            assert _CAGE in pages[0]
            assert 'None' not in pages[0]
            tex = latex.render(face, tmp_path / f'{name}.tex').read_text(encoding='utf-8')
            assert '{CAGE CODE}' in tex
            assert f'{{{_CAGE}}}' in tex
            assert '{None}' not in tex
            assert 'None' not in tex

    def test_pdf_and_latex_leave_an_unset_code_blank(self, tmp_path):
        pytest.importorskip('reportlab')
        from kenforma.drawing.backend import get_backend

        drawing = self._sheet(cage=None)
        second = drawing.add_sheet(continuation_block=True)
        pdf = get_backend('pdf')
        latex = get_backend('latex')
        for face, name in ((drawing, 'sh1'), (second, 'sh2')):
            pages = _pdf_page_texts(pdf.render(face, tmp_path / f'{name}.pdf'))
            assert 'CAGE CODE' in pages[0]
            assert _CAGE not in pages[0]
            assert 'None' not in pages[0]
            tex = latex.render(face, tmp_path / f'{name}.tex').read_text(encoding='utf-8')
            assert '{CAGE CODE}' in tex
            assert f'{{{_CAGE}}}' not in tex
            assert '{None}' not in tex
            assert 'None' not in tex


class TestCustomerAndCageStayInsideTheRule:
    """The CAGE rule at x=72 cut the customer cell from 116 mm to 68 mm.

    The budget is the notes budget: cell width, 5.0 mm capital em,
    shared character factor, floored. A name past that budget shrinks
    (then wraps, then the ellipsis) instead of being cut at the first
    extra character. The rendered value's measured extent stays inside
    the rule.
    """

    def _placed_ink(self, drawing, key):
        """``(run, xmax, inset)`` from the DejaVu advance of the placed run."""
        from kenforma.drawing.layout.title_block import (
            title_block_ink_right,
            title_block_placed_runs,
            title_block_text_width_mm,
        )

        run = next(
            item for item in title_block_placed_runs(
                drawing, backend_name='svg')
            if item.key == key)
        width = title_block_text_width_mm(
            run.text, run.size_mm, capital=run.capital, bold=run.bold)
        return run, run.x + width, title_block_ink_right(run.cell[2])

    def _customer_text(self, svg: str) -> str:
        match = re.search(
            r'translate\(4, 87\) scale\(1, -1\)">\s*'
            r'<text[^>]*>CUSTOMER</text>\s*'
            r'<text[^>]*>([^<]*)</text>',
            svg,
        )
        assert match, 'customer value is not in the sheet-1 title block'
        return match.group(1)

    def _drawing(self, **metadata):
        fields = dict(title='Bracket', drawing_number='VAS-0001',
                      author='A. Duggleby', date=date(2026, 9, 24))
        fields.update(metadata)
        return Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(**fields))

    def test_the_budgets_match_the_notes_estimate(self):
        from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR
        from kenforma.drawing.backend._styles import lettering_em_size
        from kenforma.drawing.layout.title_block import (
            CAGE_CELL_WIDTH_MM,
            CAGE_CHARS,
            CUSTOMER_CELL_WIDTH_MM,
            CUSTOMER_CHARS,
        )

        char = (lettering_em_size(TITLE_BLOCK_IDENTIFYING_HEIGHT_MM)
                * FCF_CHAR_WIDTH_FACTOR)
        assert CUSTOMER_CELL_WIDTH_MM == 68.0
        assert CAGE_CELL_WIDTH_MM == 44.0
        assert CUSTOMER_CHARS == int(CUSTOMER_CELL_WIDTH_MM // char)
        assert CUSTOMER_CHARS == 16
        # Five characters is the CAGE format rule. The cell's
        # character estimate is a separate, wider budget.
        assert CAGE_CHARS == 5
        assert int(CAGE_CELL_WIDTH_MM // char) == 10
        assert CUSTOMER_CHARS * char <= CUSTOMER_CELL_WIDTH_MM
        assert CAGE_CHARS * char <= CAGE_CELL_WIDTH_MM
        # The character factor is not the ink. Sixteen bold N's at the
        # nominal capital cross the customer inset; the fit shrinks them.
        from kenforma.drawing.layout.title_block import (
            title_block_ink_right,
            title_block_text_width_mm,
        )
        ink = title_block_text_width_mm(
            'N' * CUSTOMER_CHARS, TITLE_BLOCK_IDENTIFYING_HEIGHT_MM,
            capital=True, bold=True)
        assert ink > title_block_ink_right(72.0) - 4.0

    def test_a_name_at_the_budget_renders_whole(self, tmp_path, caplog):
        import logging

        from kenforma.drawing.layout.title_block import CUSTOMER_CHARS

        name = 'N' * CUSTOMER_CHARS
        drawing = self._drawing(customer=name)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            out = drawing.export(tmp_path / 'sheet.svg', backend='svg')
        text = self._customer_text(out.read_text(encoding='utf-8'))
        assert text == name
        assert NOTES_ELLIPSIS not in text
        run, xmax, limit = self._placed_ink(drawing, 'customer')
        assert run.text == name
        assert xmax <= limit
        assert run.size_mm < run.nominal_size_mm
        assert not any(
            'truncated' in r.getMessage() for r in caplog.records)

    def test_one_character_over_shrinks_inside_the_rule(self, tmp_path, caplog):
        import logging

        from kenforma.drawing.layout.title_block import (
            CUSTOMER_CHARS,
            title_block_cell_rect,
            title_block_placed_runs,
            title_block_spec,
            title_block_text_extent,
            _extent_inside,
        )

        name = 'N' * (CUSTOMER_CHARS + 1)
        drawing = self._drawing(customer=name)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            out = drawing.export(tmp_path / 'sheet.svg', backend='svg')
        text = self._customer_text(out.read_text(encoding='utf-8'))
        assert text == name
        assert NOTES_ELLIPSIS not in text
        assert not any('truncated' in r.getMessage() for r in caplog.records)
        runs = [run for run in title_block_placed_runs(drawing, backend_name='svg')
                if run.key == 'customer']
        assert len(runs) == 1
        assert runs[0].size_mm < runs[0].nominal_size_mm
        width, height, dividers, _labels = title_block_spec(drawing.sheet)
        cell = title_block_cell_rect(
            runs[0].nominal_x, runs[0].nominal_baseline,
            dividers, width, height)
        extent = title_block_text_extent(
            runs[0].x, runs[0].baseline, runs[0].text,
            runs[0].size_mm, capital=runs[0].capital, bold=runs[0].bold)
        assert _extent_inside(extent, cell)

    def test_an_overlong_cage_code_is_a_check_finding(self, tmp_path, caplog):
        """A CAGE code is five characters. Six are drawn whole.

        The cell holds them at the nominal 5 mm capital, so the
        field does not shrink and does not take an ellipsis. Export
        warns, and ``check()`` names the field.
        """
        import logging

        from kenforma.drawing.commands import check
        from kenforma.drawing.layout.title_block import (
            CAGE_CHARS,
            title_block_placed_runs,
        )

        code = 'C' * (CAGE_CHARS + 1)
        drawing = self._drawing(cage=code)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            out = drawing.export(tmp_path / 'sheet.svg', backend='svg')
        svg = out.read_text(encoding='utf-8')
        assert _cage_cell_values(svg) == [code]
        assert NOTES_ELLIPSIS not in code
        assert any(
            'cage' in record.getMessage() and '5' in record.getMessage()
            for record in caplog.records)
        runs = [run for run in title_block_placed_runs(
            drawing, backend_name='svg') if run.key == 'cage']
        assert len(runs) == 1
        assert runs[0].text == code
        assert runs[0].size_mm == pytest.approx(runs[0].nominal_size_mm)
        assert runs[0].truncated is False
        assert runs[0].overflow is False
        assert ('title_block_cage', 'cage') in [
            (item.kind, item.item) for item in check(drawing)]


def _gdt_frame():
    """A frame, so ``Drawing.has_gdt`` says yes.

    A real one rather than a duck-typed stand-in: ``has_gdt`` asks
    ``isinstance`` against the three Y14.5 annotation types, which is
    the right question for it to ask and means a stand-in silently does
    not count. Nothing renders it — the field only cares whether the
    sheet carries GD&T at all — so a bare ``pos`` is anchor enough.
    """
    from kenforma.drawing.annotation import (
        Characteristic, FeatureControlFrame, ToleranceZone,
    )

    return FeatureControlFrame(
        characteristic=Characteristic.FLATNESS,
        zone=ToleranceZone(0.05),
        pos=(150.0, 150.0),
    )
